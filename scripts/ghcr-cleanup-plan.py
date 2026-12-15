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


def plan_package(pages, inspect_index):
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
    return {
        "versions": len(records),
        "protected": len(protected),
        "hold": len(hold),
        "candidate": 0,
        "sampled_indexes": len(roots),
        "sampled_children": len(children),
        "children_not_listed": len(children - records.keys()),
        "historical_review_ids_present": sum(v[0] in REVIEW_IDS for v in records.values()),
    }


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
            ], 30, "immutable index inspection"))
        except ValueError as exc:
            print(f"{package}: {exc}", file=sys.stderr)
            return 1
        print(f"{package}: {json.dumps(summary, sort_keys=True)}", flush=True)
    print("Read-only partial graph; no deletion candidates or authorization.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
