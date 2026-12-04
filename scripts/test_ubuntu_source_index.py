import hashlib
import importlib.util
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("source_index", Path(__file__).with_name("ubuntu-source-index.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def package(id_, source="built package from: libfoo 1:2.3-4~ubuntu1"):
    return {"name": id_, "SPDXID": id_, "sourceInfo": source,
            "externalRefs": [{"referenceType": "purl", "referenceLocator": "pkg:deb/ubuntu/" + id_}]}


def document(*packages):
    return json.dumps({"name": "image@sha256:example", "packages": packages}).encode()


class SourceIndexTests(unittest.TestCase):
    def test_exact_versions_and_deduplication(self):
        raw = document(package("a"), package("b"), package("c", "built package from: libfoo 2.4-1"), {"name": "other"})
        result = module.source_index(raw)
        self.assertEqual(result["spdx_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["ubuntu_binary_records"], 3)
        self.assertFalse(result["source_access_verified"])
        self.assertFalse(result["dpkg_source_records_verified"])
        self.assertEqual(len(result["sources"]), 2)
        first = result["sources"][0]
        self.assertEqual(first["binary_spdx_ids"], ["a", "b"])
        self.assertEqual(first["source_release_url"], "https://launchpad.net/ubuntu/+source/libfoo/1%3A2.3-4~ubuntu1")

    def test_dpkg_installed_source_multiplicities(self):
        index = module.source_index(document(package("a"), package("b")))
        row = "installed\tlibfoo\t1:2.3-4~ubuntu1\n"
        module.verify_installed_sources(
            index, row * 2 + "config-files\told\t1.0\n"
        )
        for status in ("", row, row * 3, row + "installed\tlibfoo\t2.4-1\n"):
            with self.subTest(status=status), self.assertRaises(ValueError):
                module.verify_installed_sources(index, status)

    def test_missing_invalid_or_empty_source_fails(self):
        for raw in (document(package("a", "")), document(package("a", "built package from: ../foo 1")), document()):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                module.source_index(raw)

    def test_ubuntu_annotation_without_purl_fails(self):
        with self.assertRaises(ValueError):
            module.source_index(document(package("a"), {"name": "b", "annotations": [{"comment": "PkgType: ubuntu"}]}))


if __name__ == "__main__":
    unittest.main()
