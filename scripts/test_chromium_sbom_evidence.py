#!/usr/bin/env python3
"""Offline tests for optional Chromium evidence and layer absence."""
from __future__ import annotations

import copy
import gzip
import hashlib
import io
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile
import tarfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "scripts/chromium-sbom-evidence.py"
spec = importlib.util.spec_from_file_location("chromium_sbom_evidence", SOURCE)
assert spec is not None and spec.loader is not None
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
PINNED = json.loads((ROOT / "config/playwright-browser-archives.json").read_text())


def evidence(arch: str = "amd64") -> dict:
    entry = PINNED["archives"][arch]["chromium-headless-shell"]
    executable = entry["executable"]
    license_file = str(Path(executable).parent / "LICENSE.headless_shell")
    return {
        "arch": arch, "manifest": copy.deepcopy(PINNED),
        "image_id": "sha256:" + "c" * 64,
        "receipt": {"schema_version": 1, "architecture": arch,
                    "archive": copy.deepcopy(entry),
                    "tree": {executable: {"sha256": "a" * 64, "mode": 0o755},
                             license_file: {"sha256": "b" * 64, "mode": 0o644}}},
        "notice_sha256": "b" * 64,
    }


IMAGE = "ghcr.io/experience83/remote-dev-base@sha256:" + "a" * 64
OTHER_IMAGE = "ghcr.io/experience83/remote-dev@sha256:" + "b" * 64
LOCAL_IMAGE = "remote-dev-base:local"
LOCAL_IMAGE_ID = "sha256:" + "c" * 64


def sbom(image: str = IMAGE) -> dict:
    is_local = image.endswith(":local")
    name = ("codex-" + image.split(":")[0]) if is_local else image.split("@")[0].split("/")[-1]
    digest = LOCAL_IMAGE_ID if is_local else "sha256:" + image.split("@sha256:")[-1]
    repository = ("index.docker.io/library/" if is_local else
                  "ghcr.io/experience83/") + name
    purl = ("pkg:oci/" + name + "@" + digest +
            "?arch=amd64&repository_url=" + repository.replace("/", "%2F"))
    return {"spdxVersion": "SPDX-2.3", "SPDXID": "SPDXRef-DOCUMENT",
            "name": image,
            "documentNamespace": "http://trivy.dev/container_image/" + image + "-fixture",
            "packages": [{"SPDXID": "SPDXRef-ContainerImage-fixture", "name": image,
                          "externalRefs": [{"referenceCategory": "PACKAGE-MANAGER",
                                            "referenceType": "purl",
                                            "referenceLocator": purl}]}],
            "relationships": [{"spdxElementId": "SPDXRef-DOCUMENT",
                               "relatedSpdxElement": "SPDXRef-ContainerImage-fixture",
                               "relationshipType": "DESCRIBES"}]}


def tar_bytes(entries: list[tuple[str, bytes | None]]) -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name, payload in entries:
            member = tarfile.TarInfo(name)
            if payload is None:
                member.type = tarfile.DIRTYPE
                archive.addfile(member)
            else:
                member.size = len(payload)
                archive.addfile(member, io.BytesIO(payload))
    return stream.getvalue()


def saved_image(path: Path, layers: list[bytes], *, compressed: bool = False,
                declared_diff_ids: list[str] | None = None):
    diff_ids = (declared_diff_ids if declared_diff_ids is not None else
                ["sha256:" + hashlib.sha256(layer).hexdigest() for layer in layers])
    config = json.dumps({"rootfs": {"type": "layers", "diff_ids": diff_ids}}).encode()
    image_id = "sha256:" + hashlib.sha256(config).hexdigest()
    layer_paths = [f"layer-{i}.tar" for i in range(len(layers))]
    manifest = json.dumps([{"Config": "config.json", "Layers": layer_paths}]).encode()
    entries = [("manifest.json", manifest), ("config.json", config)]
    entries.extend((name, gzip.compress(data) if compressed else data)
                   for name, data in zip(layer_paths, layers))
    path.write_bytes(tar_bytes(entries))
    return image_id, diff_ids


class ChromiumSbomContract(unittest.TestCase):
    def test_optional_provenance_never_adds_image_package(self):
        for arch in ("amd64", "arm64"):
            with self.subTest(arch=arch):
                original = sbom()
                before = copy.deepcopy(original)
                result = mod.validate_optional_evidence(original, evidence(arch), PINNED, IMAGE)
                entry = PINNED["archives"][arch]["chromium-headless-shell"]
                self.assertEqual(original, before)
                self.assertFalse(result["browser_included"])
                self.assertEqual(result["browserVersion"], entry["browserVersion"])
                self.assertEqual(result["archive_sha256"], entry["sha256"])
                self.assertEqual(result["reviewed_executable_sha256"], "a" * 64)
                self.assertIn("not a Chromium CVE scan", result["scan_status"])

    def test_publication_preserves_browser_revision(self):
        source = "f" * 40
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            spdx = Path(tmp) / "sbom.json"
            spdx.write_text(json.dumps(sbom(LOCAL_IMAGE)))
            args = ["checker", "--image", LOCAL_IMAGE, "--publication-index", LOCAL_IMAGE_ID,
                    "--spdx", str(spdx), "--evidence", str(report)]
            with mock.patch.object(sys, "argv", args), \
                 mock.patch.object(mod, "inspect_image", return_value=evidence()), \
                 mock.patch.object(mod, "verify_layers", return_value=1), \
                 mock.patch.object(mod.subprocess, "check_output", return_value=source):
                mod.main()
            result = json.loads(report.read_text())
            self.assertEqual(result["source_revision"], source)
            self.assertEqual(result["revision"], PINNED["archives"]["amd64"]["chromium-headless-shell"]["revision"])

    def test_cross_image_spdx_substitution_rejected(self):
        with self.assertRaisesRegex(ValueError, "different scanned image"):
            mod.validate_optional_evidence(sbom(OTHER_IMAGE), evidence(), PINNED, IMAGE)
        wrong_primary = sbom()
        wrong_primary["packages"][0]["name"] = OTHER_IMAGE
        with self.assertRaisesRegex(ValueError, "primary container"):
            mod.validate_optional_evidence(wrong_primary, evidence(), PINNED, IMAGE)
        wrong_namespace = sbom()
        wrong_namespace["documentNamespace"] = "http://trivy.dev/container_image/other"
        with self.assertRaisesRegex(ValueError, "namespace"):
            mod.validate_optional_evidence(wrong_namespace, evidence(), PINNED, IMAGE)

    def test_oci_root_purl_disagrees_with_candidate(self):
        for original in (IMAGE, OTHER_IMAGE):
            with self.subTest(image=original):
                sb = sbom(original)
                sb["packages"][0]["externalRefs"] = copy.deepcopy(
                    sbom(OTHER_IMAGE if original == IMAGE else IMAGE)["packages"][0]["externalRefs"])
                with self.assertRaisesRegex(ValueError, "PURL"):
                    mod.validate_optional_evidence(sb, evidence(), PINNED, original)

    def test_local_spdx_requires_exact_docker_config_digest(self):
        mod.validate_optional_evidence(sbom(LOCAL_IMAGE), evidence(), PINNED, LOCAL_IMAGE)
        wrong = evidence()
        wrong["image_id"] = "sha256:" + "f" * 64
        with self.assertRaisesRegex(ValueError, "PURL"):
            mod.validate_optional_evidence(sbom(LOCAL_IMAGE), wrong, PINNED, LOCAL_IMAGE)

    def test_archive_or_receipt_mismatch_fails(self):
        item = evidence()
        item["manifest"]["archives"]["amd64"]["chromium-headless-shell"]["sha256"] = "c" * 64
        with self.assertRaisesRegex(ValueError, "manifest differs"):
            mod.validate_optional_evidence(sbom(), item, PINNED, IMAGE)
        item = evidence()
        item["receipt"]["archive"]["revision"] = "1"
        with self.assertRaisesRegex(ValueError, "receipt differs"):
            mod.validate_optional_evidence(sbom(), item, PINNED, IMAGE)

    def test_wrong_notice_or_unexpected_package_fails(self):
        item = evidence()
        item["notice_sha256"] = "c" * 64
        with self.assertRaisesRegex(ValueError, "notice differs"):
            mod.validate_optional_evidence(sbom(), item, PINNED, IMAGE)
        item = sbom()
        item["packages"].append({"name": "chromium-headless-shell"})
        with self.assertRaisesRegex(ValueError, "bundled Chromium"):
            mod.validate_optional_evidence(item, evidence(), PINNED, IMAGE)

    def test_every_saved_layer_is_checked(self):
        clean = tar_bytes([(mod.ASSETS, None), ("usr/bin/node", b"fixture")])
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "image.tar"
            for compressed in (False, True):
                image_id, layers = saved_image(archive, [clean, clean], compressed=compressed)
                self.assertEqual(mod.validate_saved_image(archive, layers), 2)
                with self.assertRaisesRegex(ValueError, "layer list"):
                    mod.validate_saved_image(archive, layers[:1])

    def test_containerd_index_id_is_not_assumed_to_be_config_digest(self):
        clean = tar_bytes([("usr/bin/node", b"fixture")])
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "fixture.tar"
            config_id, layers = saved_image(archive, [clean], compressed=True)
            index_id = "sha256:" + "a" * 64
            self.assertNotEqual(config_id, index_id)

            def save_by_id(command, **kwargs):
                self.assertEqual(command[-1], index_id)
                Path(command[command.index("--output") + 1]).write_bytes(archive.read_bytes())

            with mock.patch.object(mod.subprocess, "run", side_effect=save_by_id):
                self.assertEqual(mod.verify_layers({"image_id": index_id, "layers": layers}), 1)

    def test_publication_index_preserves_amd64_and_attestations(self):
        revision = "f" * 40
        guide = ("Remote Dev - sources and notices: https://github.com/eXPerience83/"
                 f"remote-dev-containers/blob/{revision}/third_party/README.md#obtaining-third-party-source-files")
        layers = ["sha256:" + "a" * 64]
        base = "sha256:" + "b" * 64
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "image.tar"
            for fault in ("", "architecture", "guide", "subject", "base", "missing", "corrupt"):
                files = []
                def blob(value):
                    raw = json.dumps(value).encode()
                    digest = hashlib.sha256(raw).hexdigest()
                    files.append(("blobs/sha256/" + digest, raw))
                    return {"digest": "sha256:" + digest}

                platform = {"os": "linux", "architecture": "amd64"}
                child = blob({"config": blob({**platform, "rootfs": {"diff_ids": layers}})})
                child["platform"] = platform if fault != "architecture" else {"architecture": "arm64"}
                subject = [{"digest": {"sha256": child["digest"][7:] if fault != "subject" else "wrong"}}]
                provenance = {"buildDefinition": {"resolvedDependencies": [
                    {"digest": {"sha256": base[7:] if fault != "base" else "wrong"}}]}}
                predicates = [blob({"subject": subject, "predicateType": "https://slsa.dev/provenance/v1",
                                    "predicate": provenance})]
                if fault != "missing":
                    predicates.append(blob({"subject": subject, "predicateType": "https://spdx.dev/Document"}))
                attestation = blob({"layers": predicates})
                attestation["annotations"] = {"vnd.docker.reference.type": "attestation-manifest",
                                              "vnd.docker.reference.digest": child["digest"]}
                attestation["platform"] = {"os": "unknown", "architecture": "unknown"}
                root = blob({"mediaType": "application/vnd.oci.image.index.v1+json",
                             "annotations": {"org.opencontainers.image.description": guide if fault != "guide" else ""},
                             "manifests": [child, attestation]})
                if fault == "corrupt":
                    files[-1] = (files[-1][0], b"{}")
                files.append(("index.json", json.dumps({"manifests": [root]}).encode()))
                archive.write_bytes(tar_bytes(files))
                args = (archive, root["digest"], "remote-dev:local", base, layers, revision)
                with self.subTest(fault=fault):
                    if fault:
                        with self.assertRaises((ValueError, KeyError)):
                            mod.verify_publication_index(*args)
                    else:
                        self.assertEqual(mod.verify_publication_index(*args)["amd64"], child["digest"])

    def test_substituted_layer_bytes_fail_even_with_matching_config(self):
        expected = tar_bytes([("usr/bin/node", b"expected")])
        substituted = tar_bytes([("usr/bin/node", b"substituted")])
        diff_ids = ["sha256:" + hashlib.sha256(expected).hexdigest()]
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "image.tar"
            for compressed in (False, True):
                saved_image(archive, [substituted], compressed=compressed,
                            declared_diff_ids=diff_ids)
                with self.assertRaisesRegex(ValueError, "layer bytes"):
                    mod.validate_saved_image(archive, diff_ids)

    def test_prior_payload_cannot_be_hidden_by_later_whiteout(self):
        for payload in (mod.ASSETS + "/chromium_headless_shell-1255/chrome-headless-shell",
                        "tmp/chrome-headless-shell-linux64.zip",
                        mod.ASSETS + "/payload.zip"):
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as tmp:
                archive = Path(tmp) / "image.tar"
                image_id, layers = saved_image(archive, [
                    tar_bytes([(payload, b"synthetic browser")]),
                    tar_bytes([(mod.ASSETS + "/.wh.chromium_headless_shell-1255", b"")]),
                ])
                with self.assertRaisesRegex(ValueError, rf": {re.escape(payload)}$"):
                    mod.validate_saved_image(archive, layers)


if __name__ == "__main__":
    unittest.main()
