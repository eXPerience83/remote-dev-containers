import contextlib
import hashlib
import io
from http.client import IncompleteRead
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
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
    def test_inventory_delta_includes_terms_without_version_change(self):
        old = {"components": [{"id": "demo", "version": "1", "license": "MIT"}, {"id": "gone"}]}
        new = {"components": [{"id": "demo", "version": "1", "license": "GPL-2.0-only"}, {"id": "new"}]}
        self.assertEqual(module.inventory_delta(old, old), [])
        delta = module.inventory_delta(old, new)
        self.assertEqual([row["status"] for row in delta], ["changed", "removed", "added"])
        self.assertEqual(delta[0]["fields"], {"license": ["MIT", "GPL-2.0-only"]})
        with self.assertRaises(ValueError):
            module.inventory_delta(old, {"components": old["components"] * 2})

    def test_direct_sources_and_legacy_tar_share_catalog(self):
        old = "ubuntu-files-" + "a" * 12
        new = "ubuntu-files-" + "b" * 12
        shared, dsc1, dsc2 = ("1" * 64, "2" * 64, "3" * 64)
        first = (f"demo\t1.0-1\tdemo_1.0.orig.tar.gz\t100\t{shared}\t{old}\n"
                 f"demo\t1.0-1\tdemo_1.0-1.dsc\t20\t{dsc1}\t{old}\n").encode()
        second = (f"demo\t1.0-2\tdemo_1.0.orig.tar.gz\t100\t{shared}\t{old}\n"
                  f"demo\t1.0-2\tdemo_1.0-2.dsc\t21\t{dsc2}\t{new}\n").encode()
        legacy = b"bash\t1.0\n"
        rows = [entry("legacy", legacy),
                entry(old, first, scope="installed-source-files"),
                entry(new, second, scope="installed-source-files")]
        for row in rows[1:]:
            del row["archive"]
        original = retrieve(rows, {"legacy": legacy, old: first, new: second})
        calls = []

        def fetch(url, *, head=False):
            if head:
                calls.append(url)
            return original(url, head=head)

        wanted = {("bash", "1.0"), ("demo", "1.0-1"), ("demo", "1.0-2")}
        report = module.compare(wanted, fetch)
        self.assertEqual(report["status"], "matched")
        self.assertEqual(report["archived_pairs"], 3)
        self.assertEqual(len(calls), 4)
        self.assertEqual(set(calls), {
            f"{module.RELEASES}/legacy/sources.tar",
            f"{module.RELEASES}/{old}/sha256-{shared}",
            f"{module.RELEASES}/{old}/sha256-{dsc1}",
            f"{module.RELEASES}/{new}/sha256-{dsc2}"})
        self.assertFalse(report["source_access_verified"])

        for error in (OSError("Shared original unavailable"), IncompleteRead(b"partial")):
            with self.subTest(error=error):
                calls.clear()

                def missing(url, *, head=False):
                    if head:
                        calls.append(url)
                        if url.endswith(shared):
                            raise error
                    return original(url, head=head)

                report = module.compare(wanted, missing)
                self.assertEqual(report["status"], "unknown")
                self.assertEqual(report["unavailable_sets_or_catalog"], 2)
                self.assertEqual(report["archived_pairs"], 1)
                self.assertEqual(report["unmatched_pairs"], [["demo", "1.0-1"], ["demo", "1.0-2"]])
                self.assertEqual(calls.count(f"{module.RELEASES}/{old}/sha256-{shared}"), 1)

        # Failed probes are cached only for this comparison, never across runs.
        calls.clear()
        self.assertEqual(module.compare(wanted, fetch)["status"], "matched")
        self.assertEqual(calls.count(f"{module.RELEASES}/{old}/sha256-{shared}"), 1)

    def test_candidate_checks_only_required_payloads_but_all_public_manifests(self):
        tag = "ubuntu-files-" + "a" * 12
        old = "ubuntu-files-" + "b" * 12
        required = ("demo", "1.0-2")
        notice = ("expat", "2.7.4-1ubuntu0.6")
        shared, dsc, unused = ("1" * 64, "2" * 64, "3" * 64)
        direct = (f"demo\t1.0-2\tdemo.orig.tar.gz\t100\t{shared}\t{old}\n"
                  f"demo\t1.0-2\tdemo.dsc\t20\t{dsc}\t{tag}\n"
                  f"demo\t1.0-1\tdemo.orig.tar.gz\t100\t{shared}\t{old}\n"
                  f"demo\t1.0-1\tdemo.dsc\t19\t{unused}\t{old}\n").encode()
        legacy = b"bash\t1.0\n"
        rows = [entry("legacy", legacy), entry(tag, direct, scope="installed-source-files")]
        original = retrieve(rows, {"legacy": legacy, tag: direct})
        calls = []

        def fetch(url, *, head=False):
            calls.append((url, head))
            if head and (url.endswith("sources.tar") or url.endswith(unused)):
                raise OSError("Unrelated historical asset unavailable")
            return original(url, head=head)

        report = module.compare({required, notice}, fetch, notice_only={notice})
        self.assertEqual(report["status"], "matched")
        self.assertEqual(report["archived_pairs"], 1)
        self.assertEqual(report["checked_release_tags"], [tag])
        self.assertEqual({url for url, head in calls if not head}, {
            module.CATALOG, f"{module.RELEASES}/legacy/source-pairs.tsv",
            f"{module.RELEASES}/{tag}/source-files.tsv"})
        self.assertEqual({url for url, head in calls if head}, {
            f"{module.RELEASES}/{old}/sha256-{shared}", f"{module.RELEASES}/{tag}/sha256-{dsc}"})

        calls.clear()
        report = module.compare({("new", "1")}, fetch)
        self.assertEqual(report["status"], "unmatched")
        self.assertEqual(report["unmatched_pairs"], [["new", "1"]])
        self.assertFalse(any(head for _, head in calls))

        calls.clear()
        report = module.compare({notice}, fetch, notice_only={notice})
        self.assertEqual(report["status"], "matched")
        self.assertEqual(report["checked_release_tags"], [])
        self.assertFalse(any(head for _, head in calls))

        # A corrupt or inaccessible manifest cannot prove disjointness.
        for broken in (retrieve(rows, {"legacy": b"wrong", tag: direct}),
                       retrieve(rows, {"legacy": legacy, tag: direct}, unavailable=("legacy",))):
            self.assertEqual(module.compare({required}, broken)["status"], "unknown")

        self.assertEqual(module.compare({("bash", "1.0")}, fetch)["status"], "unknown")
        self.assertEqual(module.compare({("demo", "1.0-1")}, fetch)["status"], "unknown")

    def test_direct_manifest_invalid_or_unpublished(self):
        tag = "ubuntu-files-" + "a" * 12
        digest = "1" * 64
        raw = (f"demo\t1.0-1\tdemo.dsc\t20\t{'2' * 64}\t{tag}\n"
               f"demo\t1.0-1\tdemo.orig.tar.gz\t100\t{digest}\t{tag}\n").encode()
        wanted = {("demo", "1.0-1")}
        for bad in (b"", raw + raw, raw.splitlines()[0] + b"\n",
                    raw.replace(b"demo.orig.tar.gz", b"../orig.tar.gz"),
                    raw.replace(tag.encode(), b"https://outside.example"),
                    raw.replace(b"\t100\t", b"\t0\t"),
                    raw.replace(b"\t100\t", b"\t99999999999\t")):
            with self.subTest(bad=bad):
                row = entry(tag, bad, scope="installed-source-files")
                report = module.compare(wanted, retrieve([row], {tag: bad}))
                self.assertEqual(report["status"], "unknown")
                self.assertEqual(report["archived_pairs"], 0)
        row = entry(tag, raw, scope="installed-source-files")
        self.assertEqual(module.compare(wanted, retrieve([row], {tag: raw + b"\n"}))["status"], "unknown")
        draft = {**row, "state": "staged"}
        self.assertEqual(module.compare(wanted, retrieve([draft], {tag: raw}))["status"], "unknown")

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
                module.Path, "read_text", side_effect=[original, FileNotFoundError()]):
            self.assertEqual(module.native_installed_scope()[0], {("bash", "1.0"), ("bash", "2.0")})
        for rows in ("", "installed\t../bash\t1.0\n", "installed\tbash\t\n"):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                module.installed_pairs(rows)
        with mock.patch.object(module.subprocess, "check_output", return_value=original), mock.patch.object(
                module.Path, "read_text", side_effect=FileNotFoundError):
            with self.assertRaises(FileNotFoundError):
                module.native_installed_scope()[0]

    def test_candidate_images_source_union(self):
        original = "installed\tbash\t1.0\n"
        final = "installed\tbash\t2.0\n"
        with mock.patch.object(module.subprocess, "check_output",
                               side_effect=[final, original, "", final, original, ""]) as run:
            self.assertEqual(module.candidate_installed_scope()[0], {("bash", "1.0"), ("bash", "2.0")})
            for call in run.call_args_list:
                self.assertIn("--network", call.args[0])
                self.assertIn("--read-only", call.args[0])
        with mock.patch.object(module, "candidate_installed_scope", return_value=({("bash", "1.0")}, set())), mock.patch.object(
                module, "compare", return_value={"status": "unmatched", "matched_pairs": 0,
                                                "unmatched_pairs": [["bash", "1.0"]]}), mock.patch(
                "sys.argv", ["check-ubuntu-source-archive.py", "--candidate-images"]):
            self.assertEqual(module.main(), 1)

    def test_runtime_keeps_historical_source_coverage(self):
        original = "installed\tbash\t1.0\n"
        final = "installed\tbash\t2.0\n"
        with mock.patch.object(module.subprocess, "check_output",
                               side_effect=[final, original, ""]) as run:
            scope, _ = module.candidate_installed_scope(("remote-dev:local",))
            self.assertEqual(scope, {("bash", "1.0"), ("bash", "2.0")})
            self.assertTrue(all("remote-dev:local" in call.args[0] for call in run.call_args_list))

    def test_runtime_notice_comparison_requires_an_explicit_reviewed_base(self):
        native = "installed\tbash\t1.0\n"
        with TemporaryDirectory() as directory:
            index = Path(directory) / "index.json"
            index.write_text(json.dumps({"dpkg_source_records_verified": True,
                                         "sources": [{"name": "bash", "version": "1.0"}]}))
            report = Path(directory) / "report.json"
            args = ["check-ubuntu-source-archive.py", str(index), "--output", str(report),
                    "--image-ref", "remote-dev:local"]
            with mock.patch.object(module, "compare", return_value={"status": "matched", "matched_pairs": 1}), \
                    mock.patch.object(module.subprocess, "check_output",
                                      side_effect=[native, native, "", native, native, "", "wrong"]) as run:
                with mock.patch("sys.argv", args):
                    self.assertEqual(module.main(), 0)
                    self.assertEqual(run.call_count, 3)
                    self.assertNotIn("review_delta", json.loads(report.read_text()))
                with mock.patch("sys.argv", [*args, "--reviewed-base", "a" * 40]):
                    with self.assertRaisesRegex(ValueError, "notice content differs"):
                        module.main()

    def test_candidate_notice_hashes_require_both_exact_files_in_both_images(self):
        names = ("GO-NOTICES.txt", "RUST-NOTICES.txt")
        expected = {name: hashlib.sha256(name.encode()).hexdigest() for name in names}
        output = "".join(
            f"{expected[name]}  /usr/share/doc/remote-dev/third_party/components/native/{name}\n"
            for name in names
        )
        native = ["installed\tbash\t1.0\n", "installed\tbash\t1.0\n", ""]
        with mock.patch.object(module.Path, "read_bytes", lambda path: path.name.encode()):
            runtime = ("remote-dev:local",)
            runtime_hashes = {}
            with mock.patch.object(module.subprocess, "check_output", side_effect=[*native, output]):
                module.candidate_installed_scope(runtime, notice_hashes=runtime_hashes)
            self.assertEqual(runtime_hashes, {"remote-dev:local": expected})
            hashes = {}
            with mock.patch.object(module.subprocess, "check_output",
                                   side_effect=[*native, output] * 2) as run:
                module.candidate_installed_scope(notice_hashes=hashes)
                self.assertEqual(hashes, dict.fromkeys(module.LOCAL_IMAGES, expected))
                for call in run.call_args_list[3::4]:
                    self.assertIn("--read-only", call.args[0])
                    self.assertIn("none", call.args[0])
                    self.assertIn("/usr/bin/sha256sum", call.args[0])
            for invalid in (output.splitlines()[0], output.replace(expected[names[0]], "0" * 64)):
                with mock.patch.object(module.subprocess, "check_output", side_effect=[*native, invalid]):
                    with self.assertRaisesRegex(ValueError, "notice content differs"):
                        module.candidate_installed_scope(runtime, notice_hashes={})
                with mock.patch.object(module.subprocess, "check_output",
                                       side_effect=[*native, output, *native, invalid]):
                    with self.assertRaisesRegex(ValueError, "notice content differs"):
                        module.candidate_installed_scope(notice_hashes={})

    def test_historical_notice_sidecar_preserves_legacy_inventory(self):
        pair = ("expat", "2.7.4-1ubuntu0.5")
        legacy = "\t".join(("installed", *pair)) + "\n"
        evidence = "\t".join(("installed", *pair, "libexpat1", "amd64", "none",
                              module.EXPAT_NOTICE)) + "\n"
        # This is the existing trusted main parser's exact three-column contract.
        self.assertEqual(tuple(legacy.strip().split("\t")), ("installed", *pair))
        self.assertEqual(module.source_scope(module.historical_rows(legacy, evidence)),
                         ({pair}, {pair}))
        self.assertEqual(module.source_scope(module.historical_rows(legacy, "")),
                         ({pair}, set()))
        for invalid in (evidence.replace("0.5", "0.6"), evidence + evidence,
                        evidence.strip().rsplit("\t", 1)[0]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                module.historical_rows(legacy, invalid)
        with self.assertRaises(ValueError):
            module.historical_rows(legacy + legacy, evidence)
        with self.assertRaises(ValueError):
            module.historical_rows(evidence, evidence)

    def test_candidate_images_with_notice_sidecars(self):
        pair = ("expat", "2.7.4-1ubuntu0.5")
        legacy = "\t".join(("installed", *pair)) + "\n"
        evidence = "\t".join(("installed", *pair, "libexpat1", "amd64", "none",
                              module.EXPAT_NOTICE)) + "\n"
        with mock.patch.object(module.subprocess, "check_output",
                               side_effect=[evidence, legacy, evidence] * 2):
            self.assertEqual(module.candidate_installed_scope(), ({pair}, {pair}))
        with mock.patch.object(module.subprocess, "check_output",
                               side_effect=[evidence, legacy, evidence, evidence, legacy, ""]):
            self.assertEqual(module.candidate_installed_scope(), ({pair}, set()))

    def test_development_diagnostic_distinguishes_gap_from_unverified_catalog(self):
        pair = ("sqlite3", "3.46.1-9ubuntu0.7")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sources.json"
            path.write_text(json.dumps({"dpkg_source_records_verified": True,
                                        "sources": [{"name": pair[0], "version": pair[1]}]}))
            for status in ("unmatched", "unknown"):
                report = {"status": status, "matched_pairs": 0, "unmatched_pairs": [pair]}
                with self.subTest(status=status), mock.patch.object(
                        module, "compare", return_value=report), mock.patch(
                        "sys.argv", ["checker", str(path), "--output", str(Path(directory) / "report.json")]), \
                        contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(module.main(), 0)
                message = output.getvalue()
                self.assertIn("Publication requires complete coverage", message)
                if status == "unmatched":
                    self.assertIn("sqlite3 3.46.1-9ubuntu0.7", message)
                else:
                    self.assertIn("Coverage unverified", message)
                    self.assertNotIn("Missing Ubuntu sources", message)

    def test_native_publication_gate(self):
        required = {("bash", "1.0")}
        for status in ("matched", "unmatched", "unknown"):
            with self.subTest(status=status), mock.patch.object(
                    module, "native_installed_scope", return_value=(required, set())), mock.patch.object(
                    module, "compare", return_value={"status": status, "matched_pairs": 1 if status == "matched" else 0,
                                                    "unmatched_pairs": [] if status == "matched" else [["bash", "1.0"]]}), mock.patch(
                    "sys.argv", ["check-ubuntu-source-archive.py", "--native-installed"]):
                self.assertEqual(module.main(), 0 if status == "matched" else 1)

    def test_notice_only_requires_exact_reviewed_scope(self):
        pair = ("expat", "2.7.4-1ubuntu0.6")
        row = "\t".join(("installed", *pair, "libexpat1", "amd64", "none", module.EXPAT_NOTICE))
        self.assertEqual(module.source_scope(row), ({pair}, {pair}))
        for invalid in (
                row.replace("2.7.4", "2.7.5"),
                row.replace("libexpat1", "unknown"),
                row.replace("amd64", "arm64"),
                row.replace("\tnone\t", "\tpresent\t"),
                row.replace(module.EXPAT_NOTICE, "-"),
                "\t".join(("installed", *pair)),
                row.replace("expat", "other")):
            with self.subTest(invalid=invalid):
                self.assertEqual(module.source_scope(invalid)[1], set())

    def test_one_unreviewed_occurrence_preserves_archive_requirement(self):
        pair = ("expat", "2.7.4-1ubuntu0.5")
        row = "\t".join(("installed", *pair, "libexpat1", "amd64", "none", module.EXPAT_NOTICE))
        legacy = "\t".join(("installed", *pair))
        self.assertEqual(module.merge_scopes([row, row]), ({pair}, {pair}))
        self.assertEqual(module.merge_scopes([row, legacy]), ({pair}, set()))
        self.assertEqual(module.source_scope(row + "\n" + row.replace("none", "present"))[1], set())

    def test_notice_only_not_reported_as_archived_or_missing(self):
        raw = b"bash\t1.0\n"
        pair = ("expat", "2.7.4-1ubuntu0.6")
        report = module.compare({("bash", "1.0"), pair},
                                retrieve([entry("one", raw)], {"one": raw}), notice_only={pair})
        self.assertEqual(report["status"], "matched")
        self.assertEqual(report["matched_pairs"], 2)
        self.assertEqual(report["archived_pairs"], 1)
        self.assertEqual(report["notice_only_pairs"], [list(pair)])
        self.assertEqual(report["unmatched_pairs"], [])
        self.assertFalse(report["source_access_verified"])
        with self.assertRaises(ValueError):
            module.compare({("bash", "1.0")}, notice_only={pair})

    def test_grouped_native_rules_keep_unknown_binaries_and_versions_archived(self):
        for name, version, binary in (
                ("libmd", "1.1.0-2build4", "libmd0"),
                ("pcre2", "10.46-1ubuntu0.1", "libpcre2-8-0"),
                ("zlib", "1:1.3.dfsg+really1.3.1-1ubuntu3.2", "zlib1g"),
                ("zlib", "1:1.3.dfsg+really1.3.1-1ubuntu3.2", "zlib1g-dev"),
                ("brotli", "1.2.0-3ubuntu0.1", "libbrotli1"),
                ("jansson", "2.14-2build4", "libjansson4"),
                ("jemalloc", "5.3.0-4", "libjemalloc2"),
                ("libcbor", "0.10.2-2ubuntu3", "libcbor0.10"),
                ("libedit", "3.1-20251016-1", "libedit2"),
                ("libfido2", "1.16.0-2build1", "libfido2-1"),
                ("libssh2", "1.11.1-1ubuntu0.26.04.4", "libssh2-1t64"),
                ("libxdmcp", "1:1.1.5-2", "libxdmcp6"),
                ("netcat-openbsd", "1.234-1", "netcat-openbsd"),
                ("openssh", "1:10.2p1-2ubuntu3.8", "openssh-client"),
                ("pixman", "0.46.4-1", "libpixman-1-0"),
                ("tmux", "3.6a-2ubuntu0.2", "tmux"),
                ):
            pair = (name, version)
            _, _, digest = module.NOTICE_ONLY_RULES[name]
            row = "\t".join(("installed", name, version, binary, "amd64", "none", digest))
            with self.subTest(name=name):
                self.assertEqual(module.source_scope(row), ({pair}, {pair}))
                for bad in (row.replace(binary, "unknown-binary"),
                            row.replace(version, "9.0-1"),
                            row.replace("\tnone\t", "\tpresent\t"),
                            row.replace("\tamd64\t", "\tarm64\t"),
                            row.replace(digest, "-")):
                    self.assertEqual(module.source_scope(bad)[1], set())

    def test_bad_manifest(self):
        for raw in (b"", b"../bash\t1.0\n", b"bash\t1.0\nbash\t1.0\n"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                module.parse_pairs(raw)


if __name__ == "__main__":
    unittest.main()
