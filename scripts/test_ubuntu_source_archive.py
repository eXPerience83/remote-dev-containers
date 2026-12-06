import hashlib
from http.client import IncompleteRead
import importlib.util
import json
from pathlib import Path
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location("archive", Path(__file__).with_name("check-ubuntu-source-archive.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def entry(tag, raw, **changes):
    row = {"distribution": "ubuntu", "scope": "installed-source-pairs", "state": "published",
           "public_download_verified_on": "2026-12-05", "release_tag": tag, "archive": "sources.tar",
           "manifest_sha256": hashlib.sha256(raw).hexdigest()}
    row.update(changes)
    return row


def retrieve(entries, manifests, *, unavailable=()):
    def fetch(url, *, head=False):
        if url == module.CATALOG:
            return json.dumps({"schema_version": 1, "sets": entries}).encode()
        tag = url.split("/")[-2]
        if tag in unavailable:
            raise OSError("unavailable")
        return None if head else manifests[tag]
    return fetch


class ArchiveTests(unittest.TestCase):
    def test_match_and_delta(self):
        raw = b"bash\t1.0\n"
        fetch = retrieve([entry("one", raw)], {"one": raw})
        self.assertEqual(module.compare({("bash", "1.0")}, fetch)["status"], "matched")
        report = module.compare({("bash", "1.0"), ("bash", "2.0")}, fetch)
        self.assertEqual(report["status"], "unmatched")
        self.assertEqual(report["unmatched_pairs"], [["bash", "2.0"]])
        self.assertFalse(report["source_access_verified"])

    def test_union_and_draft_wrong_distribution(self):
        old, new = b"bash\t1.0\n", b"bash\t2.0\n"
        other = b"bash\t3.0\n"
        rows = [entry("old", old), entry("new", new), entry("draft", other, state="staged"),
                entry("debian", other, distribution="debian")]
        report = module.compare({("bash", "1.0"), ("bash", "2.0"), ("bash", "3.0")},
                                retrieve(rows, {"old": old, "new": new}))
        self.assertEqual(report["matched_pairs"], 2)
        self.assertEqual(report["unmatched_pairs"], [["bash", "3.0"]])
        self.assertEqual(report["checked_release_tags"], ["new", "old"])

    def test_unavailable_and_bad_hash(self):
        raw = b"bash\t1.0\n"
        for fetch in (retrieve([entry("one", raw)], {}, unavailable=("one",)),
                      retrieve([entry("one", raw)], {"one": b"wrong"}),
                      retrieve([entry("one", raw, state="staged")], {}),
                      lambda url: b"{}"):
            with self.subTest(fetch=fetch):
                report = module.compare({("bash", "1.0")}, fetch)
                self.assertEqual(report["status"], "unknown")
                self.assertEqual(report["matched_pairs"], 0)

    def test_interrupted_metadata_read(self):
        raw = b"bash\t1.0\n"
        fetch = retrieve([entry("broken", raw), entry("good", raw)], {"good": raw})

        for interrupted in (module.CATALOG, f"{module.RELEASES}/broken/source-pairs.tsv"):
            def interrupted_fetch(url, *, head=False):
                if url == interrupted:
                    raise IncompleteRead(b"partial")
                return fetch(url, head=head)

            with self.subTest(url=interrupted):
                report = module.compare({("bash", "1.0")}, interrupted_fetch)
                self.assertEqual(report["status"], "unknown")
                self.assertEqual(report["unavailable_sets_or_catalog"], 1)
                self.assertEqual(report["checked_release_tags"], [] if interrupted == module.CATALOG else ["good"])
                self.assertFalse(report["source_access_verified"])

    def test_native_installed_pairs(self):
        rows = "installed\tbash\t2.0\ninstalled\tbash\t2.0\nconfig-files\told\t2.0\n"
        original = "installed\tbash\t1.0\n"
        with mock.patch.object(module.subprocess, "check_output", return_value=rows), mock.patch.object(
                module.Path, "read_text", return_value=original):
            self.assertEqual(module.native_installed_pairs(), {("bash", "1.0"), ("bash", "2.0")})
        for rows in ("", "installed\t../bash\t1.0\n", "installed\tbash\t\n"):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                module.installed_pairs(rows)
        with mock.patch.object(module.subprocess, "check_output", return_value=original), mock.patch.object(
                module.Path, "read_text", side_effect=FileNotFoundError):
            with self.assertRaises(FileNotFoundError):
                module.native_installed_pairs()

    def test_candidate_images_source_union(self):
        original = "installed\tbash\t1.0\n"
        final = "installed\tbash\t2.0\n"
        with mock.patch.object(module.subprocess, "check_output",
                               side_effect=[final, original, final, original]) as run:
            self.assertEqual(module.candidate_installed_pairs(), {("bash", "1.0"), ("bash", "2.0")})
            for call in run.call_args_list:
                self.assertIn("--network", call.args[0])
                self.assertIn("--read-only", call.args[0])
        with mock.patch.object(module, "candidate_installed_pairs", return_value={("bash", "1.0")}), mock.patch.object(
                module, "compare", return_value={"status": "unmatched", "matched_pairs": 0,
                                                "unmatched_pairs": [["bash", "1.0"]]}), mock.patch(
                "sys.argv", ["check-ubuntu-source-archive.py", "--candidate-images"]):
            self.assertEqual(module.main(), 1)

    def test_native_publication_gate(self):
        required = {("bash", "1.0")}
        for status in ("matched", "unmatched", "unknown"):
            with self.subTest(status=status), mock.patch.object(
                    module, "native_installed_pairs", return_value=required), mock.patch.object(
                    module, "compare", return_value={"status": status, "matched_pairs": 1 if status == "matched" else 0,
                                                    "unmatched_pairs": [] if status == "matched" else [["bash", "1.0"]]}), mock.patch(
                    "sys.argv", ["check-ubuntu-source-archive.py", "--native-installed"]):
                self.assertEqual(module.main(), 0 if status == "matched" else 1)

    def test_bad_manifest(self):
        for raw in (b"", b"../bash\t1.0\n", b"bash\t1.0\nbash\t1.0\n"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                module.parse_pairs(raw)


if __name__ == "__main__":
    unittest.main()
