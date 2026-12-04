#!/usr/bin/env python3
"""Derive exact Ubuntu source *locators* from the existing Trivy SPDX.

This offline index does not establish source availability or license compliance.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote


def source_index(raw):
    doc = json.loads(raw)
    sources = {}
    count = 0
    for package in doc["packages"]:
        ubuntu = any(
            ref.get("referenceType") == "purl"
            and ref.get("referenceLocator", "").startswith("pkg:deb/ubuntu/")
            for ref in package.get("externalRefs", [])
        )
        if not ubuntu:
            if any(a.get("comment") == "PkgType: ubuntu" for a in package.get("annotations", [])):
                raise ValueError(f"Ubuntu package without purl: {package['name']}")
            continue
        match = re.fullmatch(
            r"built package from: ([a-z0-9][a-z0-9+.-]*) ([0-9][A-Za-z0-9.+:~\-]*)",
            package.get("sourceInfo", ""),
        )
        if not match:
            raise ValueError(f"Missing or invalid Ubuntu source identity: {package['name']}")
        name, version = match.groups()
        sources.setdefault((name, version), set()).add(package["SPDXID"])
        count += 1
    if not sources:
        raise ValueError("No Ubuntu packages in SPDX")
    return {
        "schema_version": 1,
        "image": doc["name"],
        "spdx_sha256": hashlib.sha256(raw).hexdigest(),
        "ubuntu_binary_records": count,
        "source_access_verified": False,
        "dpkg_source_records_verified": False,
        "sources": [
            {"name": name, "version": version,
             "source_release_url": f"https://launchpad.net/ubuntu/+source/{quote(name, safe='')}/{quote(version, safe='')}",
             "binary_spdx_ids": sorted(ids)}
            for (name, version), ids in sorted(sources.items())
        ],
    }


def verify_installed_sources(index, dpkg_status):
    """Compare installed source-version multiplicities, not historical layer files."""
    actual = Counter()
    for line in dpkg_status.splitlines():
        status, name, version = line.split("\t")
        if status == "installed":
            actual[name, version] += 1
    expected = Counter({
        (row["name"], row["version"]): len(row["binary_spdx_ids"])
        for row in index["sources"]
    })
    if (sum(expected.values()) != index["ubuntu_binary_records"]
            or actual != expected):
        raise ValueError(
            f"Ubuntu source records differ: missing={dict(expected - actual)}, "
            f"extra={dict(actual - expected)}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spdx", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dpkg", type=Path, help="dpkg-query status/source TSV from the exact image")
    args = parser.parse_args()
    result = source_index(args.spdx.read_bytes())
    if args.dpkg is not None:
        verify_installed_sources(result, args.dpkg.read_text(encoding="utf-8"))
        result["dpkg_source_records_verified"] = True
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
