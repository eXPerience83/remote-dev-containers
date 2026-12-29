#!/usr/bin/env python3
"""Verify browser-free image layers and record optional Chromium provenance.

No Chromium package is added to the image SPDX: the user downloads it directly.
The separate receipt identifies the reviewed optional payload, not a CVE scan.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "config/playwright-browser-archives.json"
ASSETS = "opt/remote-dev/playwright-browsers"
NOTICE = "/usr/share/doc/remote-dev/third_party/optional/chromium/LICENSE.headless_shell"

INSPECT_IMAGE = r"""
import hashlib, json, os
from pathlib import Path

arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(os.uname().machine)
if not arch:
    raise SystemExit("unsupported architecture")
root = Path("/opt/remote-dev/playwright-browsers")
if root.is_symlink() or not root.is_dir() or any(root.iterdir()):
    raise SystemExit("browser root is not empty")
manifest = json.loads(Path("/usr/share/remote-dev/browser-archives.json").read_text())
receipt = json.loads(Path("/usr/share/remote-dev/browser-integrity.json").read_text())
notice = Path("/usr/share/doc/remote-dev/third_party/optional/chromium/LICENSE.headless_shell")
if notice.is_symlink() or not notice.is_file() or notice.stat().st_size < 100_000:
    raise SystemExit("complete optional Chromium notice missing")
with notice.open("rb") as stream:
    notice_digest = hashlib.file_digest(stream, "sha256").hexdigest()
print(json.dumps({"arch": arch, "manifest": manifest, "receipt": receipt,
                  "notice_sha256": notice_digest}))
"""


def demand(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def inspect_image(image: str) -> dict:
    config = subprocess.run(
        ["docker", "image", "inspect", image],
        capture_output=True, text=True, timeout=30, check=True,
    )
    images = json.loads(config.stdout)
    demand(len(images) == 1, "expected exactly one image")
    image_id = images[0]["Id"]
    demand(isinstance(image_id, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", image_id),
           "invalid Docker image ID")
    inspected = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--read-only",
         "--entrypoint", "python", image_id, "-I", "-B", "-c", INSPECT_IMAGE],
        capture_output=True, text=True, timeout=90, check=True,
    )
    evidence = json.loads(inspected.stdout)
    evidence["image_id"] = image_id
    evidence["layers"] = images[0]["RootFS"]["Layers"]
    return evidence


def validate_sbom_image_binding(
    sbom: dict, expected_image: str, local_image_id: str | None = None
) -> None:
    """Bind name, primary package, namespace AND OCI PURL to one image."""
    local_build = expected_image in ("remote-dev-base:local", "remote-dev:local")
    image_ref = re.fullmatch(
        r"ghcr\.io/experience83/(remote-dev(?:-base)?)@sha256:([0-9a-f]{64})",
        expected_image)
    demand(local_build or image_ref is not None,
           "expected local Build or immutable release manifest reference missing")
    demand(sbom.get("name") == expected_image,
           "SPDX document describes a different scanned image")
    namespace = sbom.get("documentNamespace")
    demand(isinstance(namespace, str) and
           namespace.startswith("http://trivy.dev/container_image/" + expected_image + "-"),
           "SPDX namespace does not identify the expected image")
    root_images = [p for p in sbom.get("packages", [])
                   if p.get("name") == expected_image and
                   str(p.get("SPDXID", "")).startswith("SPDXRef-ContainerImage-")]
    demand(len(root_images) == 1, "SPDX primary container image differs from candidate")
    root = root_images[0]
    demand(any(r.get("spdxElementId") == sbom.get("SPDXID") and
               r.get("relatedSpdxElement") == root["SPDXID"] and
               r.get("relationshipType") == "DESCRIBES"
               for r in sbom.get("relationships", [])),
           "SPDX primary container is not described by the document")

    if local_build:
        demand(isinstance(local_image_id, str) and
               re.fullmatch(r"sha256:[0-9a-f]{64}", local_image_id) is not None,
               "local image config digest missing or malformed")
        base_name = "codex-" + expected_image.split(":")[0]
        expected_digest = local_image_id
        expected_repository = "index.docker.io/library/" + base_name
    else:
        base_name = image_ref.group(1)
        expected_digest = "sha256:" + image_ref.group(2)
        expected_repository = "ghcr.io/experience83/" + base_name

    refs = [r for r in root.get("externalRefs", [])
            if r.get("referenceCategory") == "PACKAGE-MANAGER" and
               r.get("referenceType") == "purl"]
    demand(len(refs) == 1, "SPDX primary image must have exactly one OCI PURL")
    locator = refs[0].get("referenceLocator")
    demand(isinstance(locator, str), "SPDX OCI PURL is malformed")
    uri = urlsplit(locator)
    query = parse_qs(uri.query, strict_parsing=True)
    demand(uri.scheme == "pkg" and uri.netloc == "" and
           uri.path == f"oci/{base_name}@{expected_digest}" and
           query == {"arch": ["amd64"],
                     "repository_url": [expected_repository]},
           "SPDX OCI PURL repository or digest differs from candidate image")



def validate_optional_evidence(sbom: dict, evidence: dict, pinned: dict,
                               image: str) -> dict:
    validate_sbom_image_binding(sbom, image, evidence["image_id"])
    demand(sbom.get("spdxVersion") == "SPDX-2.3", "unexpected SPDX version")
    demand(isinstance(sbom.get("packages"), list), "missing SPDX packages")
    for package in sbom["packages"]:
        name = str(package.get("name", "")).lower()
        demand(name not in {"chromium", "chromium-browser", "chromium-headless-shell",
                            "chrome-headless-shell", "google-chrome-stable"}
               and package.get("SPDXID") != "SPDXRef-Package-RemoteDevChromiumHeadlessShell",
               "unexpected bundled Chromium package")
    demand(evidence["manifest"] == pinned, "built image manifest differs from pin")
    arch = evidence["arch"]
    demand(arch in ("amd64", "arm64"), "unsupported image architecture")
    entry = pinned["archives"][arch]["chromium-headless-shell"]
    receipt = evidence["receipt"]
    demand(receipt.get("schema_version") == 1 and
           receipt.get("architecture") == arch and receipt.get("archive") == entry,
           "optional browser receipt differs from pin")
    tree = receipt["tree"]
    executable = entry["executable"]
    license_file = str(PurePosixPath(executable).parent / "LICENSE.headless_shell")
    binary_hash = tree[executable]["sha256"]
    notice_hash = tree[license_file]["sha256"]
    for digest in (binary_hash, notice_hash):
        demand(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest),
               "invalid receipt SHA-256")
    demand(evidence["notice_sha256"] == notice_hash,
           "optional notice differs from verified archive receipt")
    return {"schema_version": 2, "image": image, "image_id": evidence["image_id"],
            "arch": arch, "browserVersion": entry["browserVersion"],
            "revision": entry["revision"], "archive_url": entry["url"],
            "archive_sha256": entry["sha256"],
            "reviewed_executable_sha256": binary_hash,
            "notice_path": NOTICE, "notice_sha256": notice_hash,
            "browser_included": False,
            "scan_status": "optional browser provenance only; not a Chromium CVE scan"}


def validate_layer(layer: tarfile.TarFile) -> None:
    for member in layer:
        path = PurePosixPath(member.name.lstrip("/"))
        parts = path.parts
        demand(".." not in parts, "unexpected parent traversal in image layer")
        # Inspect every layer, not just the merged filesystem. A later
        # whiteout cannot make a previously distributed binary disappear.
        in_assets = str(path) == ASSETS or str(path).startswith(ASSETS + "/")
        named_payload = any(part.startswith(("chromium_headless_shell-",
                                            "chrome-headless-shell"))
                            for part in parts)
        demand(not named_payload and not (in_assets and not member.isdir()),
               "Chromium payload or archive found in image layer: " + str(path))


class HashingReader:
    """Hash the uncompressed layer tar while scanning it, without extraction."""

    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, size: int = -1) -> bytes:
        data = self.stream.read(size)
        self.digest.update(data)
        return data


def verify_layer_stream(stream, expected: str) -> None:
    # Docker save may contain uncompressed layer tars or gzip-compressed
    # OCI blobs. Other encodings fail closed in the tar reader.
    if stream.peek(2)[:2] == b"\x1f\x8b":
        reader = gzip.GzipFile(fileobj=stream, mode="rb")
    else:
        reader = stream
    try:
        hashed = HashingReader(reader)
        with tarfile.open(fileobj=hashed, mode="r|") as layer:
            validate_layer(layer)
        # tarfile can stop at the end marker before reading all tar padding.
        # DiffID covers the complete uncompressed byte stream.
        while hashed.read(1024 * 1024):
            pass
        demand("sha256:" + hashed.digest.hexdigest() == expected,
               "saved layer bytes do not match inspected DiffID")
    finally:
        if reader is not stream:
            reader.close()


def validate_saved_image(archive: Path, layers: list[str]) -> int:
    # The classic store's ID is a config digest, but Docker 29 containerd
    # can use an OCI index/manifest digest instead. The caller saves by
    # the exact inspected ID. Bind the absence check to its ordered
    # filesystem DiffIDs and verify each actual uncompressed tar hash.
    demand(isinstance(layers, list) and bool(layers) and all(
        isinstance(value, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", value)
        for value in layers), "invalid inspected layer list")
    with tarfile.open(archive, "r:*") as outer:
        manifest = json.load(outer.extractfile("manifest.json"))
        demand(isinstance(manifest, list) and len(manifest) == 1,
               "expected a single Docker image in layer archive")
        entry = manifest[0]
        config = json.load(outer.extractfile(entry["Config"]))
        demand(config["rootfs"]["diff_ids"] == layers,
               "saved image layer list does not match inspected image")
        paths = entry["Layers"]
        demand(len(paths) == len(layers),
               "saved image layer count differs")
        for path, expected in zip(paths, layers):
            with outer.extractfile(path) as stream:
                verify_layer_stream(stream, expected)
        return len(paths)


def verify_publication_index(archive: Path, index: str, image: str, base_index: str | None,
                             layers: list[str], revision: str) -> dict:
    """Bind the existing temporary layer export to the BuildKit index and its attestations."""
    with tarfile.open(archive, "r:") as outer:
        def blob(digest: str) -> dict:
            demand(re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is not None, "invalid OCI digest")
            raw = outer.extractfile("blobs/sha256/" + digest[7:]).read()
            demand("sha256:" + hashlib.sha256(raw).hexdigest() == digest, "OCI blob digest mismatch")
            return json.loads(raw)

        roots = json.load(outer.extractfile("index.json"))["manifests"]
        demand([item["digest"] for item in roots] == [index], "saved publication index differs")
        root = blob(index)
        demand(root["mediaType"] == "application/vnd.oci.image.index.v1+json",
               "expected a local OCI index")
        title = "Remote Dev Base" if image == "remote-dev-base:local" else "Remote Dev"
        guide = ("https://github.com/eXPerience83/remote-dev-containers/blob/"
                 f"{revision}/third_party/README.md#obtaining-third-party-source-files")
        demand(root["annotations"]["org.opencontainers.image.description"] ==
               f"{title} - sources and notices: {guide}", "publication source guide mismatch")
        entries = root["manifests"]
        demand(len(entries) == 2, "expected one runnable image and one attestation")
        child, = (item for item in entries if item["platform"] == {"os": "linux", "architecture": "amd64"})
        attestation, = (item for item in entries if item != child)
        annotations = attestation["annotations"]
        demand(attestation["platform"] == {"os": "unknown", "architecture": "unknown"} and
               annotations["vnd.docker.reference.type"] == "attestation-manifest" and
               annotations["vnd.docker.reference.digest"] == child["digest"],
               "attestation is not linked to the AMD64 manifest")
        manifest = blob(child["digest"])
        config = blob(manifest["config"]["digest"])
        demand(config["rootfs"]["diff_ids"] == layers and config["architecture"] == "amd64"
               and config["os"] == "linux", "local OCI configuration differs from the scanned image")
        predicates = set()
        for item in blob(attestation["digest"])["layers"]:
            statement = blob(item["digest"])
            demand(any(subject["digest"].get("sha256") == child["digest"][7:]
                       for subject in statement["subject"]), "attestation subject mismatch")
            kind = statement["predicateType"]
            demand(kind not in predicates, "duplicate attestation predicate")
            predicates.add(kind)
            if kind == "https://slsa.dev/provenance/v1" and base_index:
                dependencies = statement["predicate"]["buildDefinition"]["resolvedDependencies"]
                demand(any(dep.get("digest", {}).get("sha256") == base_index[7:] for dep in dependencies),
                       "Runtime provenance does not identify the expected input index")
                print("Runtime resolvedDependencies matched the expected input index", base_index)
        demand(predicates == {"https://slsa.dev/provenance/v1", "https://spdx.dev/Document"},
               "missing or unexpected OCI attestations")
        return {"index": index, "amd64": child["digest"], "attestation": attestation["digest"]}


def verify_layers(evidence: dict, publication: dict | None = None) -> int:
    # Docker's own save format supplies the exact local image and all layers.
    # No layer paths are extracted to the host. Temporary archive is removed.
    with tempfile.TemporaryDirectory(prefix="remote-dev-browser-layers-") as directory:
        archive = Path(directory) / "image.tar"
        subprocess.run(["docker", "image", "save", "--output", str(archive), evidence["image_id"]],
                       check=True, timeout=600)
        if publication is not None:
            publication["oci"] = verify_publication_index(
                archive, evidence["image_id"], publication["image"], publication["base_index"],
                evidence["layers"], publication["source_revision"])
        return validate_saved_image(archive, evidence["layers"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--spdx", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--publication-index")
    origin = parser.add_mutually_exclusive_group()
    origin.add_argument("--base-index")
    origin.add_argument("--internal-base", action="store_true")
    args = parser.parse_args()
    if args.internal_base:
        pins = re.findall(r"^UBUNTU_DIGEST=(sha256:[0-9a-f]{64})$",
                          (ROOT / "versions.env").read_text(), re.M)
        demand(len(pins) == 1, "Missing or ambiguous Ubuntu pin")
        args.base_index = pins[0]
    if args.publication_index:
        demand(args.image in ("remote-dev-base:local", "remote-dev:local") and
               (args.base_index is None or re.fullmatch(r"sha256:[0-9a-f]{64}", args.base_index)) and
               bool(args.base_index) == (args.image == "remote-dev:local"),
               "publication requires the local image and its exact input index for Runtime")
    elif args.base_index:
        parser.error("Input index requires --publication-index")
    pinned = json.loads(MANIFEST.read_text(encoding="utf-8"))
    evidence = inspect_image(args.image)
    result = validate_optional_evidence(
        json.loads(args.spdx.read_text(encoding="utf-8")), evidence, pinned, args.image)
    if args.publication_index:
        demand(evidence["image_id"] == args.publication_index, "BuildKit index differs from local ID")
        result["base_index"] = args.base_index
        result["source_revision"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True).strip()
    result["layers_checked"] = verify_layers(evidence, result if args.publication_index else None)
    args.evidence.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("Browser-free layers and optional Chromium receipt: PASS",
          args.image, result["layers_checked"])


if __name__ == "__main__":
    main()
