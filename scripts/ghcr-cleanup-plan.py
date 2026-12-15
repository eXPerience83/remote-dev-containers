#!/usr/bin/env python3
"""Read-only GHCR inventory and bounded OCI graph sample; never a delete plan."""

import json
import re
import subprocess
import sys

PACKAGES = ("remote-dev-base", "remote-dev")
ALIASES = ("stable-amd64", "edge-amd64")
REVIEW_IDS = {1225196851, 1283530770, 1524228192, 1555723498}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
INDEX_TYPES = {
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
}


# Historical Runtime-only review identities from #269 comment 7635434253.
# #324 was retired in the separately accepted Chromium batch: absence check only.
RETIRED_ID = 1555723498
RETIRED_DIGEST = "sha256:bf5fdf052c86a90d2d08b3bbd3f674b1fb67d0a5ecef7a7fb8285e07c1b762d5"
HISTORICAL = {
    1225196851: (
        "sha256:a2cb3aab619fc6664b14ca30eac5e38d30d1f69c6c82d52ff874f2e6c14302d7",
        "candidate-pr-214-a4e33d43698f", (),
    ),
    1283530770: (
        "sha256:5543c2eeab56cd3ddbeb60cb8d9cc2a6fe7958a813cfbe321dd94cf90be6766d",
        "candidate-pr-235-ae245d9f9ec3", (),
    ),
    1524228192: (
        "sha256:242661ae152311b0c3b5e574b77d40ab7534f4c76e7701d73f782114001617dd",
        "candidate-pr-312-983078f8ed03", (
            "sha256:a38723bd290bb94b72720da78e55eb24e4a97b2dd0ef425ee4766a8a09c942e3",
            "sha256:60eb4c5dcd50b6ea3983c1727ae6968549aecb5f902d10ee00735c58986d88a3",
        ),
    ),
}
IMAGE_TYPES = {
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def is_digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def parse_inventory(pages):
    require(isinstance(pages, list) and pages, "invalid inventory pages")
    records, ids, tags = {}, set(), {}
    for page in pages:
        require(isinstance(page, list) and len(page) <= 100, "invalid inventory page")
        for row in page:
            require(isinstance(row, dict), "invalid version record")
            version_id, digest = row.get("id"), row.get("name")
            metadata = row.get("metadata")
            container = metadata.get("container") if isinstance(metadata, dict) else None
            aliases = container.get("tags") if isinstance(container, dict) else None
            require(type(version_id) is int and version_id > 0 and is_digest(digest),
                    "invalid version identity")
            require(isinstance(aliases, list) and all(isinstance(t, str) and t for t in aliases),
                    "invalid version tags")
            require(version_id not in ids and digest not in records, "duplicate version identity")
            ids.add(version_id)
            records[digest] = (version_id, tuple(aliases))
            for tag in aliases:
                require(tag not in tags, "duplicate tag in inventory")
                tags[tag] = digest
    require(records, "empty inventory")
    return records, tags


def index_children(document):
    require(isinstance(document, dict) and document.get("schemaVersion") == 2
            and isinstance(document.get("mediaType"), str) and document.get("mediaType") in INDEX_TYPES, "expected an OCI/Docker index")
    manifests = document.get("manifests")
    require(isinstance(manifests, list) and manifests, "index has no descriptors")
    children = set()
    for descriptor in manifests:
        require(isinstance(descriptor, dict) and is_digest(descriptor.get("digest")),
                "invalid index descriptor")
        # Preserve every child, including attestations and nested indexes.
        children.add(descriptor["digest"])
    return children


def image_manifest(document):
    """Recognize a schema-2 image manifest, without reading its blobs."""
    return (isinstance(document, dict) and document.get("schemaVersion") == 2
            and isinstance(document.get("mediaType"), str)
            and document["mediaType"] in IMAGE_TYPES
            and isinstance(document.get("config"), dict)
            and is_digest(document["config"].get("digest"))
            and isinstance(document.get("layers"), list)
            and all(isinstance(layer, dict) and is_digest(layer.get("digest"))
                    for layer in document["layers"])
            and "subject" not in document and "artifactType" not in document)


def review_historical(records, sampled_children, inspect_manifest):
    """Verify exact historical Runtime roots only. Never authorize retirement."""
    by_id = {version_id: digest for digest, (version_id, _) in records.items()}
    review = {}
    for version_id, (expected, sole_tag, expected_children) in HISTORICAL.items():
        actual = by_id.get(version_id)
        if actual is None and expected not in records:
            reason = "not-in-active-inventory"
        elif actual != expected:
            reason = "identity-mismatch"
        elif records[actual][1] != (sole_tag,) or actual in sampled_children:
            reason = "tag-or-protected-reference"
        else:
            document = inspect_manifest(actual)
            if expected_children:
                try:
                    matched = index_children(document) == set(expected_children)
                except ValueError:
                    matched = False
            else:
                matched = image_manifest(document)
            reason = "identity-and-manifest-match" if matched else "manifest-mismatch"
        review[str(version_id)] = {"status": "HOLD", "reason": reason}
    review[str(RETIRED_ID)] = {
        "status": "HOLD",
        "reason": "retired-identity-not-in-active-inventory"
        if RETIRED_ID not in by_id and RETIRED_DIGEST not in records
        else "unexpected-retired-identity-present",
    }
    return review


def plan_package(pages, inspect_index, historical=False):
    records, tags = parse_inventory(pages)
    require(all(tag in tags for tag in ALIASES), "required stable-amd64/edge-amd64 alias missing")
    roots = {tags[tag] for tag in ALIASES}
    children = set()
    for root in sorted(roots):
        children.update(index_children(inspect_index(root)))
    protected = set(tags.values()) | (children & records.keys())
    # No complete reverse-reference/deployment graph or authorized allowlist yet.
    # Everything else stays on HOLD, even if untagged or historically reviewed.
    hold = records.keys() - protected
    summary = {
        "versions": len(records),
        "protected": len(protected),
        "hold": len(hold),
        "candidate": 0,
        "sampled_indexes": len(roots),
        "sampled_children": len(children),
        "children_not_listed": len(children - records.keys()),
        "historical_review_ids_present": sum(v[0] in REVIEW_IDS for v in records.values()),
    }
    if historical:
        summary["historical_review"] = review_historical(records, children, inspect_index)
    return summary


def read_json(argv, timeout, label):
    try:
        result = subprocess.run(argv, capture_output=True, check=True, timeout=timeout)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        # Do not log raw API responses, private tags/digests or CLI diagnostics.
        raise ValueError(f"{label} failed; no retirement candidates authorized") from None


def main():
    for package in PACKAGES:
        print(f"{package}: collecting active version metadata", flush=True)
        try:
            pages = read_json([
                "gh", "api", "--method", "GET", "--paginate", "--slurp",
                f"users/eXPerience83/packages/container/{package}/versions?per_page=100&state=active",
            ], 90, "inventory GET")
            summary = plan_package(pages, lambda digest: read_json([
                "docker", "buildx", "imagetools", "inspect",
                f"ghcr.io/experience83/{package}@{digest}", "--raw",
            ], 30, "immutable manifest inspection"), historical=package == "remote-dev")
        except ValueError as exc:
            print(f"{package}: {exc}", file=sys.stderr)
            return 1
        print(f"{package}: {json.dumps(summary, sort_keys=True)}", flush=True)
    print("Read-only partial graph; no deletion candidates or authorization.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
