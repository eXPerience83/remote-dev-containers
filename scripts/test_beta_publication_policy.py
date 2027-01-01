#!/usr/bin/env python3
"""Exercise Beta's read-only publication boundary."""

import importlib
import json
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

beta = importlib.import_module("beta-publication-policy")


class BetaPolicyTests(unittest.TestCase):
    def test_identity_matches_unique_literal_base(self):
        self.assertEqual(beta.identity("12", "BASE_VERSION=0.5.0\n"), "v0.5.0-beta.12")
        for number in ("", "0", "01", "-1", "1.1", "1;exit", "1" * 130):
            with self.subTest(number=number), self.assertRaises(ValueError):
                beta.identity(number, "BASE_VERSION=0.5.0\n")
        for versions in ("", "BASE_VERSION=01.1.0", "BASE_VERSION=0.5.0\nBASE_VERSION=0.5.1\n"):
            with self.subTest(versions=versions), self.assertRaises(ValueError):
                beta.identity("1", versions)

    @patch.object(beta, "published_versions", return_value=([], []))
    def test_aliases_must_agree_and_never_downgrade(self, _inventory):
        for digests in (["digest", None, None], [None, "digest", None]):
            with self.subTest(digests=digests), patch.object(beta.registry, "read_tag", side_effect=digests):
                with self.assertRaises(ValueError):
                    beta.guard("v0.5.0-beta.2")
        with patch.object(beta.registry, "read_tag", return_value=None):
            beta.guard("v0.5.0-beta.1")
        with patch.object(beta.registry, "read_tag", side_effect=[None, "digest", "digest"]):
            with patch.object(beta.registry, "image_release", return_value="v0.5.0-beta.10"):
                with self.assertRaisesRegex(ValueError, "must advance"):
                    beta.guard("v0.5.0-beta.2")
        with patch.object(beta.registry, "read_tag", side_effect=[None, "digest", "digest"]):
            with patch.object(beta.registry, "image_release", return_value="v0.5.0-beta.2") as label:
                beta.guard("v0.5.0-beta.10")
                self.assertEqual(label.call_args.kwargs["channel"], "beta")

    def test_inventory_monotonic_even_after_interrupted_promotion(self):
        cases = [([], "v0.5.0-beta.1", True),
                 ([(0, 5, 0, 1)], "v0.5.0-beta.2", True),
                 ([(0, 5, 0, 2)], "v0.5.0-beta.2", False),
                 ([(0, 5, 0, 3)], "v0.5.0-beta.2", False),
                 ([(0, 5, 0, 9)], "v0.5.0-beta.10", True),
                 ([(0, 5, 0, 10)], "v0.5.0-beta.9", False),
                 ([(0, 6, 0, 1)], "v0.5.9-beta.100", False),
                 ([(0, 5, 9, 100)], "v0.6.0-beta.1", True)]
        for inventory, tag, allowed in cases:
            # Both missing and stale, mutually consistent aliases must be safe.
            for alias in ((None,) if not inventory else (None, "digest")):
                with self.subTest(inventory=inventory, tag=tag, alias=alias), \
                     patch.object(beta, "published_versions", return_value=(inventory, [])), \
                     patch.object(beta.registry, "read_tag", side_effect=[None, alias, alias]), \
                     patch.object(beta.registry, "image_release", return_value="v0.5.0-beta.1"):
                    if allowed:
                        beta.guard(tag)
                    else:
                        with self.assertRaises(ValueError):
                            beta.guard(tag)

    def test_beta_base_must_exceed_published_stable(self):
        for tag, allowed in (("v0.4.2-beta.1", False), ("v0.4.3-beta.1", False),
                             ("v0.4.4-beta.1", True), ("v0.5.0-beta.1", True)):
            with self.subTest(tag=tag), patch.object(beta, "published_versions", return_value=([], [(0, 4, 3)])), \
                 patch.object(beta.registry, "read_tag", return_value=None):
                if allowed:
                    beta.guard(tag)
                else:
                    with self.assertRaisesRegex(ValueError, "latest published Stable"):
                        beta.guard(tag)

    def test_inventory_pages_and_failure_are_closed(self):
        def row(i, tags):
            return {"id": i, "name": "sha256:" + f"{i:064x}",
                    "metadata": {"container": {"tags": tags}}}
        pages = [[row(1, ["edge", "v0.5.0-beta.9"])] +
                 [row(i, []) for i in range(2, 101)],
                 [row(101, ["v0.5.0-beta.10", "v0.4.3"])], []]
        responses = [SimpleNamespace(stdout=json.dumps(page)) for page in pages]
        with patch.object(beta.registry.subprocess, "run", side_effect=responses) as run:
            betas, releases = beta.published_versions()
            self.assertEqual(max(betas), (0, 5, 0, 10))
            self.assertEqual(releases, [(0, 4, 3)])
            self.assertEqual(run.call_count, 3)
        for pages in ([{"error": "denied"}], [[row(1, ["v0.5.0-beta.1"])], [row(1, [])]],
                      [[{"id": 1}]]):
            with self.subTest(pages=pages), patch.object(beta.registry.subprocess, "run", side_effect=[
                    SimpleNamespace(stdout=json.dumps(page)) for page in pages]):
                with self.assertRaises(ValueError):
                    beta.published_versions()
        with patch.object(beta.registry.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "gh")):
            with self.assertRaises(ValueError):
                beta.published_versions()

    def test_exact_main_ci_checks_with_no_edge_publication_required(self):
        sha = "a" * 40
        expected = dict(beta.stable.REQUIRED_WORKFLOWS)
        del expected[beta.stable.EDGE_WORKFLOW]
        expected[446004506] = (".github/workflows/workflow-security.yml", {"push"}, {"zizmor"})
        runs = []
        jobs = {}
        for workflow, (path, events, names) in expected.items():
            runs.append({"workflow_id": workflow, "head_sha": sha, "head_branch": "main", "path": path,
                         "event": sorted(events)[0], "id": workflow, "run_attempt": 1,
                         "status": "completed", "conclusion": "success"})
            jobs[workflow] = [{"name": name, "status": "completed", "conclusion": "success"} for name in names]

        def api(path, *, paginate):
            assert paginate
            if path.startswith("actions/runs?"):
                return [{"workflow_runs": runs}]
            return [{"jobs": jobs[int(path.split("/")[2])]}]

        with patch.object(beta.stable, "api", side_effect=api):
            beta.verify_ci(sha)
            runs[0]["head_sha"] = "b" * 40
            with self.assertRaisesRegex(ValueError, "exact-main"):
                beta.verify_ci(sha)


if __name__ == "__main__":
    unittest.main()
