#!/usr/bin/env python3
"""Compare Ubuntu identities with public archives or reviewed notice-only scope."""
import argparse
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import re
import subprocess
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


def compare(required, retrieve=fetch, *, notice_only=()):
    notice_only = set(notice_only)
    if not notice_only <= required:
        raise ValueError("Notice-only evidence is outside the required source set")
    archive_required = required - notice_only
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
    unmatched = archive_required - available
    status = "unknown" if unavailable or not checked else ("unmatched" if unmatched else "matched")
    archived = archive_required & available
    return {"scope": "installed Ubuntu source identity and reviewed notice-only comparison",
            "status": status, "checked_release_tags": sorted(checked),
            "unavailable_sets_or_catalog": unavailable,
            "required_pairs": len(required), "matched_pairs": len(archived | notice_only),
            "archived_pairs": len(archived),
            "notice_only_pairs": [list(pair) for pair in sorted(notice_only)],
            "unmatched_pairs": [list(pair) for pair in sorted(unmatched)],
            "source_access_verified": False}


LAYER_SOURCES = "/usr/share/remote-dev/ubuntu-layer-sources.tsv"
CAPTURE = Path(__file__).with_name("capture-ubuntu-layer-sources.sh")
LOCAL_IMAGES = ("remote-dev-base:local", "remote-dev:local")

# Reviewed native notice-only families. Keep this small and grouped, not a
# universal license classifier. Evidence: #455, source review run 47931719026,
# official inherited Ubuntu image review run 47937036509.
EXPAT_NOTICE = "60919fe1a156395ff14511bb6ff79756c50ade2fff59ac60c9bae1d8a7fe6292"
NOTICE_ONLY_RULES = {
    # MIT, including Ubuntu packaging.
    "expat": (r"2\.7\.4-1ubuntu0\.[1-9][0-9]*",
              {"expat", "libexpat1", "libexpat1-dev"}, EXPAT_NOTICE),
    # BSD/ISC/Beerware/public-domain native digest library.
    "libmd": (r"1\.1\.0-2(?:build4|ubuntu0\.[1-9][0-9]*)",
              {"libmd0"},
              "4365ef6255ad553fce69dd4bc0e093472c5d0e41b8ea493a545cc926ce171aa6"),
    # BSD/X11/public-domain native regex library.
    "pcre2": (r"10\.46-1ubuntu0\.[1-9][0-9]*",
              {"libpcre2-8-0"},
              "e915cde4251f96ec6af107ecd2e194440a4e69440893b0c982802f8a1e4ae40a"),
    # zlib license, including packaging. Unknown binaries retain archive route.
    "zlib": (r"1:1\.3\.dfsg\+really1\.3\.1-1ubuntu3\.[1-9][0-9]*",
             {"zlib1g"},
             "9e5b96d63773a5d177ba264254390f792be07e41748ebd94730981c6cac31cc6"),
}


def notice_only_record(fields):
    if len(fields) != 7:
        return False  # Historical three-column evidence never qualifies.
    _, name, version, binary, arch, built, digest = fields
    rule = NOTICE_ONLY_RULES.get(name)
    if rule is None or arch != "amd64" or built != "none":
        return False
    version_pattern, binaries, reviewed_notice = rule
    return (re.fullmatch(version_pattern, version) is not None
            and binary in binaries and digest == reviewed_notice)

def source_scope(rows):
    required, archive_required = set(), set()
    for line in rows.splitlines():
        fields = line.split("\t")
        if len(fields) not in (3, 7):
            raise ValueError("Invalid source identity record")
        status, name, version = fields[:3]
        if status != "installed":
            continue
        if not IDENTITY.fullmatch(f"{name}\t{version}"):
            raise ValueError("Invalid installed Ubuntu source identity")
        pair = (name, version)
        required.add(pair)
        if not notice_only_record(fields):
            archive_required.add(pair)
    if not required:
        raise ValueError("No installed Ubuntu source identities")
    return required, required - archive_required


def installed_pairs(rows):
    return source_scope(rows)[0]


def merge_scopes(states):
    required, archive_required = set(), set()
    for rows in states:
        pairs, notice_only = source_scope(rows)
        required.update(pairs)
        archive_required.update(pairs - notice_only)
    return required, required - archive_required


def native_installed_scope():
    """Cover the original base, first APT transaction and final installed state."""
    rows = subprocess.check_output(["/bin/bash", str(CAPTURE)], text=True, timeout=60)
    return merge_scopes([rows, Path(LAYER_SOURCES).read_text(encoding="utf-8")])


def candidate_installed_scope(images=LOCAL_IMAGES):
    """Read exact images with the trusted capture script; no network or elevated capabilities."""
    states = []
    script = CAPTURE.read_text(encoding="utf-8")
    common = ["docker", "run", "--rm", "--network", "none", "--read-only",
              "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true"]
    for image in images:
        if not image or image.startswith("-"):
            raise ValueError("Invalid image reference")
        states.append(subprocess.check_output(
            [*common, "-i", "--entrypoint", "/bin/bash", image, "-s"],
            input=script, text=True, timeout=60))
        states.append(subprocess.check_output(
            [*common, "--entrypoint", "/bin/cat", image, LAYER_SOURCES],
            text=True, timeout=60))
    return merge_scopes(states)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("indexes", nargs="*", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--native-installed", action="store_true",
                        help="Require a complete match for the current dpkg database")
    parser.add_argument("--candidate-images", action="store_true",
                        help="Require a match for the exact local Dev candidate images")
    parser.add_argument("--image-ref", action="append", default=[],
                        help="Exact built image for native evidence alongside SPDX indexes (twice)")
    args = parser.parse_args()
    strict = args.native_installed or args.candidate_images
    notice_only = set()
    if strict:
        if args.indexes or args.image_ref or (args.native_installed and args.candidate_images):
            parser.error("Choose one publication check without SPDX indexes")
        required, notice_only = (native_installed_scope() if args.native_installed
                                 else candidate_installed_scope())
    else:
        if not args.indexes or args.output is None:
            parser.error("indexes and --output are required for advisory comparison")
        required = set()
        for path in args.indexes:
            index = json.loads(path.read_text(encoding="utf-8"))
            if index.get("dpkg_source_records_verified") is not True:
                raise ValueError("Expected native-verified source index")
            required.update((row["name"], row["version"]) for row in index["sources"])
        if args.image_ref:
            if len(args.image_ref) != 2:
                parser.error("Two exact image references are required")
            native, notice_only = candidate_installed_scope(args.image_ref)
            if not required <= native:
                raise ValueError("SPDX source identities differ from native image evidence")
            required = native
    if not required:
        raise ValueError("No source identities to compare")
    report = compare(required, notice_only=notice_only)
    if strict or args.image_ref:
        report["scope"] = "Ubuntu source identities and notice-only evidence at original, first APT and final installed states"
    if args.output is not None:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for name, version in sorted(notice_only):
        print(f"Reviewed notice-only source: {name}\t{version}")
    summary = f"Ubuntu archive identity comparison: {report['status']} ({report['matched_pairs']}/{len(required)} matched)"
    if report["status"] == "matched":
        print(summary)
        return 0
    if strict:
        print(f"ERROR: {summary}; public image export blocked")
        for name, version in report["unmatched_pairs"]:
            print(f"Unmatched source: {name}\t{version}")
        return 1
    print(f"::warning::{summary}; see {args.output.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
