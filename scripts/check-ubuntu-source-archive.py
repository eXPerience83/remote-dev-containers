#!/usr/bin/env python3
"""Advisory comparison of installed Ubuntu source identities with public archives."""
import argparse
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen

CATALOG = "https://raw.githubusercontent.com/eXPerience83/third-party-sources/main/catalog.json"
RELEASES = "https://github.com/eXPerience83/third-party-sources/releases/download"
IDENTITY = re.compile(r"[a-z0-9][a-z0-9+.-]*\t[0-9][A-Za-z0-9.+:~\-]*")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
LIMIT = 1024 * 1024


def fetch(url, *, head=False):
    with urlopen(Request(url, method="HEAD" if head else "GET"), timeout=15) as response:
        if head:
            return None
        data = response.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Source metadata exceeds size limit")
    return data


def parse_pairs(raw):
    lines = raw.decode("utf-8").splitlines()
    if not lines or any(not IDENTITY.fullmatch(line) for line in lines):
        raise ValueError("Invalid source-pair manifest")
    if len(set(lines)) != len(lines):
        raise ValueError("Duplicate source-pair records")
    return {tuple(line.split("\t")) for line in lines}


def compare(required, retrieve=fetch):
    available = set()
    checked = []
    unavailable = 0
    try:
        catalog = json.loads(retrieve(CATALOG))
        if catalog["schema_version"] != 1 or not isinstance(catalog["sets"], list):
            raise ValueError("Unsupported source catalog")
        for entry in catalog["sets"]:
            if entry.get("distribution") != "ubuntu" or entry.get("scope") != "installed-source-pairs":
                continue
            if entry.get("state") != "published" or not entry.get("public_download_verified_on"):
                continue
            try:
                tag, archive = entry["release_tag"], entry["archive"]
                if not TOKEN.fullmatch(tag) or not TOKEN.fullmatch(archive):
                    raise ValueError("Invalid release asset identity")
                base = f"{RELEASES}/{tag}"
                raw = retrieve(f"{base}/source-pairs.tsv")
                if hashlib.sha256(raw).hexdigest() != entry["manifest_sha256"]:
                    raise ValueError("Source manifest hash mismatch")
                pairs = parse_pairs(raw)
                retrieve(f"{base}/{archive}", head=True)
            except (OSError, HTTPException, ValueError, KeyError, TypeError):
                unavailable += 1
                continue
            available.update(pairs)
            checked.append(tag)
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
        unavailable += 1
    unmatched = required - available
    status = "unknown" if unavailable or not checked else ("unmatched" if unmatched else "matched")
    return {"scope": "installed Ubuntu source identity comparison only",
            "status": status, "checked_release_tags": sorted(checked),
            "unavailable_sets_or_catalog": unavailable,
            "required_pairs": len(required), "matched_pairs": len(required & available),
            "unmatched_pairs": [list(pair) for pair in sorted(unmatched)],
            "source_access_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("indexes", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    required = set()
    for path in args.indexes:
        index = json.loads(path.read_text(encoding="utf-8"))
        if index.get("dpkg_source_records_verified") is not True:
            raise ValueError("Expected native-verified source index")
        required.update((row["name"], row["version"]) for row in index["sources"])
    if not required:
        raise ValueError("No source identities to compare")
    report = compare(required)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = f"Ubuntu archive identity comparison: {report['status']} ({report['matched_pairs']}/{len(required)} matched)"
    print(summary if report["status"] == "matched" else f"::warning::{summary}; see {args.output.name}")


if __name__ == "__main__":
    main()
