#!/usr/bin/env python3
"""GHCR inventory, bounded OCI review and explicitly approved root-only retirement."""

import argparse
import json
import os
import re
import subprocess
import sys

from ghcr_runtime_graph import runtime_review
from ghcr_retirement import owner_context, retire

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



# Operator-confirmed deployed image and preserved publication/rollback references
# from #468 receipt 7765085015 and #269 receipt 7762220635. Review before each
# future retirement; these do not establish an exhaustive or selected rollback.
PRESERVED_RUNTIME_PINS = {
    "sha256:a329a8ad96f2bdcb1411ebc8bbcdbd2479b4f69c9656a0d3acc96bec8009e5eb",
    "sha256:e8eae8a47844627f800c750bc0c5414e282d28d1f79de5dc485b43896b338e2f",
    "sha256:4c55be5e06a747102bc7dbb86596db460b8e2922639bebc72d0a0d8dc4f888c6",
    "sha256:b0969a9f8efdcae41378f18bf11f36f281fd556b56e99c69bd145c46141ad8f5",
    "sha256:d850210e5a1c3f61024e140d276a56f14a71f0dbafde2b113721f8b81316c1f5",
    "sha256:67452561324c12a00b708818432ab149c2e1ac6b6bd5109ce2da8919938e2839",
    "sha256:3d979b7066dc4696bf6f4250c4add48058f176e7c7b29fd149546f2b21aba18a",
    "sha256:3e714079d1a82468cbd3ffd31ba85374e1f47f76ba172b724073873249ffe8ab",
    "sha256:76f26c70293624f060c02fae4888b61bbe1786c9d6293dbcec65a2c6d891ab14",
    "sha256:ee4ad5c56621936a65210bd50a9979d701768c6f6c529d2dc6dc52d29d9b9e4e",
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


def inventory(package):
    return read_json([
        "gh", "api", "--method", "GET", "--paginate", "--slurp",
        f"users/eXPerience83/packages/container/{package}/versions?per_page=100&state=active",
    ], 90, "inventory GET")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-reference-review", action="store_true",
                        help="also review Runtime graph and referrers (read-only by itself)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--retirement-preview", action="store_true")
    mode.add_argument("--retirement-apply", action="store_true")
    args = parser.parse_args()
    retirement = args.retirement_preview or args.retirement_apply
    if retirement:
        if not args.runtime_reference_review:
            parser.error("retirement requires full Runtime reference review")
        try:
            owner_context(os.environ, args.retirement_apply)
        except ValueError as exc:
            print(f"retirement: {exc}", file=sys.stderr)
            return 1
    snapshots = {}
    runtime_summary = None
    for package in PACKAGES:
        print(f"{package}: collecting active version metadata", flush=True)
        try:
            pages = inventory(package)
            if retirement:
                snapshots[package], _ = parse_inventory(pages)
            summary = plan_package(pages, lambda digest: read_json([
                "docker", "buildx", "imagetools", "inspect",
                f"ghcr.io/experience83/{package}@{digest}", "--raw",
            ], 30, "immutable manifest inspection"), historical=package == "remote-dev")
            if package == "remote-dev" and args.runtime_reference_review:
                records, tags = parse_inventory(pages)
                print("remote-dev: reviewing Runtime manifest references (read-only)", flush=True)
                summary["runtime_reference_review"] = runtime_review(
                    records, tags, summary["historical_review"], HISTORICAL,
                    lambda: parse_inventory(inventory(package)), PRESERVED_RUNTIME_PINS)
                runtime_summary = summary
        except ValueError as exc:
            print(f"{package}: {exc}", file=sys.stderr)
            return 1
        print(f"{package}: {json.dumps(summary, sort_keys=True)}", flush=True)
    if retirement:
        try:
            retire(snapshots, runtime_summary, HISTORICAL, PRESERVED_RUNTIME_PINS, read_json,
                   lambda: {package: parse_inventory(inventory(package))[0] for package in PACKAGES},
                   apply=args.retirement_apply)
        except ValueError as exc:
            print(f"Retirement stopped: {exc}", file=sys.stderr)
            return 1
    if not args.retirement_apply:
        print("Read-only evidence; no deletion performed or authorization granted.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
