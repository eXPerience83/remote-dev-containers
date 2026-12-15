import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock

spec = importlib.util.spec_from_file_location("planner", Path(__file__).with_name("ghcr-cleanup-plan.py"))
planner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planner)


def digest(n):
    return f"sha256:{n:064x}"


def version(n, tags=(), version_id=None):
    return {"id": n if version_id is None else version_id, "name": digest(n),
            "metadata": {"container": {"tags": list(tags)}}}


def index(*children):
    return {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json",
            "manifests": [{"digest": digest(n)} for n in children]}


class PlanTest(unittest.TestCase):
    def test_paginated_protection_and_hold(self):
        pages = [[version(1, ["stable-amd64"]), version(2, ["edge-amd64"]), version(3)],
                 [version(4), version(5, ["sha-old"]), version(6, version_id=1225196851)]]
        inspect = Mock(side_effect=[index(3, 7), index(3)])
        self.assertEqual(planner.plan_package(pages, inspect), {
            "versions": 6, "protected": 4, "hold": 2, "candidate": 0,
            "sampled_indexes": 2, "sampled_children": 2, "children_not_listed": 1,
            "historical_review_ids_present": 1,
        })
        self.assertEqual(inspect.call_count, 2)

    def test_shared_alias_only_one_inspection(self):
        inspect = Mock(return_value=index(2))
        result = planner.plan_package([[version(1, ["stable-amd64", "edge-amd64"]), version(2)]], inspect)
        self.assertEqual(result["protected"], 2)
        inspect.assert_called_once_with(digest(1))

    def test_unknown_untagged_stays_hold(self):
        result = planner.plan_package([[version(1, ["stable-amd64", "edge-amd64"]), version(2), version(3)]],
                                      lambda _: index(2))
        self.assertEqual((result["hold"], result["candidate"]), (1, 0))

    def test_missing_alias(self):
        with self.assertRaises(ValueError):
            planner.plan_package([[version(1, ["edge-amd64"])]], Mock())

    def test_bad_inventory(self):
        for pages in ([], [[]], {}, [[{"id": 1}]], [[version(1), version(1)]],
                      [[version(1, ["edge-amd64"]), version(2, ["edge-amd64"])]],
                      [[version(1, version_id=True)]], [[version(1, [None])]]):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                planner.parse_inventory(pages)

    def test_bad_index(self):
        for doc in ({}, index(), {**index(1), "manifests": [{"digest": "invalid"}]},
                    {**index(1), "mediaType": "application/vnd.oci.image.manifest.v1+json"}):
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                planner.index_children(doc)

    def test_docker_manifest_list(self):
        doc = {**index(1), "mediaType": "application/vnd.docker.distribution.manifest.list.v2+json"}
        self.assertEqual(planner.index_children(doc), {digest(1)})

    def test_inspection_failure(self):
        with self.assertRaises(ValueError):
            planner.plan_package([[version(1, ["stable-amd64", "edge-amd64"])]], Mock(side_effect=ValueError))


if __name__ == "__main__":
    unittest.main()
