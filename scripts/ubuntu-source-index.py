#!/usr/bin/env python3
"""Derive exact Ubuntu source *locators* from the existing Trivy SPDX.

This offline index does not establish source availability or license compliance.
"""
import argparse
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
        "sources": [
            {"name": name, "version": version,
             "source_release_url": f"https://launchpad.net/ubuntu/+source/{quote(name, safe='')}/{quote(version, safe='')}",
             "binary_spdx_ids": sorted(ids)}
            for (name, version), ids in sorted(sources.items())
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spdx", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = source_index(args.spdx.read_bytes())
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
