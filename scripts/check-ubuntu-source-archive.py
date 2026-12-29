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
MAX_ARCHIVE = 1800 * 1024 * 1024
SAFE_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+~\-]*")
HASH = re.compile(r"[0-9a-f]{64}")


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


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pair(name, version):
    require(IDENTITY.fullmatch(f"{name}\t{version}"), "Invalid source identity")
    return name, version


# Keep the wire contract aligned with third-party-sources #12 (dd4c6dd).
def parse_file_manifest(raw):
    """Native source filenames, exact bytes and direct release asset locators."""
    records = {}
    locations = {}
    for line in raw.decode("utf-8").splitlines():
        name, version, filename, size, digest, tag = line.split("\t")
        identity = pair(name, version)
        require(SAFE_FILE.fullmatch(filename) and size.isascii() and size.isdecimal()
                and 0 < int(size) <= MAX_ARCHIVE and HASH.fullmatch(digest)
                and re.fullmatch(r"ubuntu-files-[0-9a-f]{12}", tag),
                "Invalid direct source file record")
        files = records.setdefault(identity, {})
        require(filename not in files, "Duplicate native source filename")
        files[filename] = (int(size), digest, tag)
        locator = (tag, digest)
        require(locations.setdefault(locator, int(size)) == int(size),
                "Conflicting direct source file size")
    require(records, "Empty direct source manifest")
    for files in records.values():
        require(len(files) >= 2 and sum(n.endswith(".dsc") for n in files) == 1,
                "Incomplete native source set")
        require(sum(size for size, _, _ in files.values()) <= MAX_ARCHIVE,
                "Direct source set exceeds size limit")
    return records


def direct_source_pairs(entry, retrieve, asset_checks, required):
    tag = entry["release_tag"]
    require(re.fullmatch(r"ubuntu-files-[0-9a-f]{12}", tag), "Invalid direct release tag")
    raw = retrieve(f"{RELEASES}/{tag}/source-files.tsv")
    require(hashlib.sha256(raw).hexdigest() == entry["manifest_sha256"],
            "Direct source manifest mismatch")
    records = parse_file_manifest(raw)
    # Validate the entire manifest before selecting the candidate's source files.
    records = {identity: files for identity, files in records.items() if identity in required}
    locators = {(tag, digest) for files in records.values()
                for _, digest, tag in files.values()}
    for release, digest in sorted(locators):
        locator = (release, digest)
        if locator not in asset_checks:
            try:
                retrieve(f"{RELEASES}/{release}/sha256-{digest}", head=True)
            except (OSError, HTTPException, ValueError, KeyError, TypeError):
                asset_checks[locator] = False
                raise
            asset_checks[locator] = True
        require(asset_checks[locator], "Previously unavailable direct source asset")
    return set(records)


def compare(required, retrieve=fetch, *, notice_only=(), verified_manifests=None):
    notice_only = set(notice_only)
    if not notice_only <= required:
        raise ValueError("Notice-only evidence is outside the required source set")
    archive_required = required - notice_only
    available = set()
    evidence = {}
    checked = []
    manifest_checked = False
    asset_checks = {}
    unavailable = 0
    try:
        catalog = json.loads(retrieve(CATALOG))
        if catalog["schema_version"] != 1 or not isinstance(catalog["sets"], list):
            raise ValueError("Unsupported source catalog")
        for entry in catalog["sets"]:
            if entry.get("distribution") != "ubuntu" or entry.get("scope") not in (
                    "installed-source-pairs", "installed-source-files"):
                continue
            if entry.get("state") != "published" or not entry.get("public_download_verified_on"):
                continue
            try:
                tag = entry["release_tag"]
                if entry["scope"] == "installed-source-files":
                    pairs = direct_source_pairs(entry, retrieve, asset_checks, archive_required)
                else:
                    archive = entry["archive"]
                    if not TOKEN.fullmatch(tag) or not TOKEN.fullmatch(archive):
                        raise ValueError("Invalid release asset identity")
                    base = f"{RELEASES}/{tag}"
                    raw = retrieve(f"{base}/source-pairs.tsv")
                    if hashlib.sha256(raw).hexdigest() != entry["manifest_sha256"]:
                        raise ValueError("Source manifest hash mismatch")
                    pairs = parse_pairs(raw) & archive_required
                    if pairs:
                        retrieve(f"{base}/{archive}", head=True)
            except (OSError, HTTPException, ValueError, KeyError, TypeError):
                unavailable += 1
                continue
            manifest_checked = True
            available.update(pairs)
            if pairs:
                checked.append(tag)
                if verified_manifests is not None:
                    for identity in pairs:
                        if identity in evidence:
                            raise ValueError("Ambiguous published source identity")
                        evidence[identity] = entry["manifest_sha256"]
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
        unavailable += 1
    unmatched = archive_required - available
    status = "unknown" if unavailable or not manifest_checked else ("unmatched" if unmatched else "matched")
    archived = archive_required & available
    if verified_manifests is not None:
        verified_manifests.clear()
        if status != "unknown":
            verified_manifests.update(evidence)
    return {"scope": "installed Ubuntu source identity and reviewed notice-only comparison",
            "status": status, "checked_release_tags": sorted(checked),
            "unavailable_sets_or_catalog": unavailable,
            "required_pairs": len(required), "matched_pairs": len(archived | notice_only),
            "archived_pairs": len(archived),
            "notice_only_pairs": [list(pair) for pair in sorted(notice_only)],
            "unmatched_pairs": [list(pair) for pair in sorted(unmatched)],
            "source_access_verified": False}


LAYER_SOURCES = "/usr/share/remote-dev/ubuntu-layer-sources.tsv"
LAYER_NOTICES = "/usr/share/remote-dev/ubuntu-layer-notices.tsv"
CAPTURE = Path(__file__).with_name("capture-ubuntu-layer-sources.sh")
LOCAL_IMAGES = ("remote-dev-base:local", "remote-dev:local")

# Reviewed native notice-only families. Keep this small and grouped, not a
# universal license classifier. Evidence: #455, source review run 47931719026,
# official inherited Ubuntu image review run 47937036509, and exact CI image
# notice review run 47937661803. No inference from SPDX labels alone.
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
             {"zlib1g", "zlib1g-dev"},
             "9e5b96d63773a5d177ba264254390f792be07e41748ebd94730981c6cac31cc6"),
    # MIT.
    "brotli": (r"1\.2\.0-3ubuntu0\.[1-9][0-9]*",
                 {"libbrotli1"},
                 "24a64e5bb83d0960d1835696a1e23c0896ad6055b0ca47c66ab0eb9a766324b1"),
    # MIT/Expat.
    "jansson": (r"2\.14-2(?:build4|ubuntu0\.[1-9][0-9]*)",
                 {"libjansson4"},
                 "29347e2528ab31d20e8582b09aa89cd878d306c59a273541141c9aede1903cb8"),
    # BSD/MIT.
    "jemalloc": (r"5\.3\.0-4(?:ubuntu0\.[1-9][0-9]*)?",
                 {"libjemalloc2"},
                 "060472c73cb63869c0c4a2ed51c6e7c032931f4bdd4806ec595a3e7dce1acf3b"),
    # MIT/Expat.
    "libcbor": (r"0\.10\.2-2ubuntu3(?:\.[1-9][0-9]*)?",
                 {"libcbor0.10"},
                 "1745c3131e3594b3dab29db61e65b9efa0d654cbf2e4bad9f6b446caeb454b8f"),
    # BSD.
    "libedit": (r"3\.1-20251016-1(?:ubuntu0\.[1-9][0-9]*)?",
                 {"libedit2"},
                 "2b53671050f6319be6fcdcafa434e8ccb8af629359b4afc83185867204f3927d"),
    # BSD/ISC/public domain.
    "libfido2": (r"1\.16\.0-2(?:build1|ubuntu0\.[1-9][0-9]*)",
                 {"libfido2-1"},
                 "c05201a77c4ac0cab4b8abd8daded4dbaeb460b393d44fed45da7fd4e5ad8652"),
    # BSD/ISC.
    "libssh2": (r"1\.11\.1-1ubuntu0\.26\.04\.[1-9][0-9]*",
                 {"libssh2-1t64"},
                 "fb5d6b7a53710b6ba04e412a016d222a3e56b9d6e1a2572a8ffc2eae05e6acfb"),
    # OpenGroup-MIT.
    "libxdmcp": (r"1:1\.1\.5-2(?:ubuntu0\.[1-9][0-9]*)?",
                 {"libxdmcp6"},
                 "aceaa93ea2bb08890d7f91987ecf6a03814309470c819c56fe79f7698e45ef53"),
    # BSD.
    "netcat-openbsd": (r"1\.234-1(?:ubuntu0\.[1-9][0-9]*)?",
                 {"netcat-openbsd"},
                 "1ac997b4b7b8a8268e6b4e2e510de6c047efcb473971677ee6cfc1815aadb25e"),
    # OpenSSH/BSD/ISC/public domain; preserve naming and modification terms.
    "openssh": (r"1:10\.2p1-2ubuntu3\.[1-9][0-9]*",
                 {"openssh-client"},
                 "af946edbe423f2af7cb2297e68ed177748461b3c8ecee9884ea087bea7b06f92"),
    # MIT/Expat.
    "pixman": (r"0\.46\.4-1(?:ubuntu0\.[1-9][0-9]*)?",
                 {"libpixman-1-0"},
                 "fc01aa986f587d001f58acd312a4168bcc5e9f9ab6caccf3213f25133b0ffef5"),
    # BSD/ISC.
    "tmux": (r"3\.6a-2ubuntu0\.[1-9][0-9]*",
                 {"tmux"},
                 "2677eb557b42445c81a5ad087c6e7f97ba68f8c1d27bfed8a7b645b9a1f96238"),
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


def historical_rows(legacy, evidence):
    """Keep the original inventory authoritative and accept only a matching sidecar."""
    records = [line.split("\t") for line in legacy.splitlines()]
    if not records or any(len(fields) != 3 for fields in records):
        raise ValueError("Invalid historical source inventory")
    if not evidence:
        return legacy  # Old images still require archives for all historical pairs.
    reviewed = [line.split("\t") for line in evidence.splitlines()]
    if any(len(fields) != 7 for fields in reviewed) or [f[:3] for f in reviewed] != records:
        raise ValueError("Historical notice evidence differs from source inventory")
    return evidence


def native_installed_scope():
    """Cover the original base, first APT transaction and final installed state."""
    rows = subprocess.check_output(["/bin/bash", str(CAPTURE)], text=True, timeout=60)
    legacy = Path(LAYER_SOURCES).read_text(encoding="utf-8")
    try:
        evidence = Path(LAYER_NOTICES).read_text(encoding="utf-8")
    except FileNotFoundError:
        evidence = ""
    return merge_scopes([rows, historical_rows(legacy, evidence)])


def candidate_installed_scope(images=LOCAL_IMAGES, *, notice_changes=None, notice_hashes=None):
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
        legacy = subprocess.check_output(
            [*common, "--entrypoint", "/bin/cat", image, LAYER_SOURCES],
            text=True, timeout=60)
        evidence = subprocess.check_output(
            [*common, "--entrypoint", "/bin/bash", image, "-c",
             'if [ -e "$1" ]; then exec /bin/cat "$1"; fi', "notice", LAYER_NOTICES],
            text=True, timeout=60)
        states.append(historical_rows(legacy, evidence))
        if notice_hashes is not None:
            root = Path("third_party/components/native")
            directory = "/usr/share/doc/remote-dev/third_party/components/native"
            files = ("GO-NOTICES.txt", "RUST-NOTICES.txt")
            expected = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in files}
            paths = [f"{directory}/{name}" for name in files]
            actual = subprocess.check_output(
                [*common, "--entrypoint", "/usr/bin/sha256sum", image, *paths],
                text=True, timeout=60)
            if actual.splitlines() != [f"{expected[name]}  {path}" for name, path in zip(files, paths)]:
                raise ValueError(f"{image}: native notice content differs from the reviewed checkout")
            notice_hashes[image] = expected
    if notice_changes is not None:
        for state in states:
            for line in state.splitlines():
                fields = line.split("\t")
                if len(fields) != 7 or fields[0] != "installed" or fields[1] not in NOTICE_ONLY_RULES:
                    continue
                _, source, version, binary, arch, built, digest = fields
                if not notice_only_record(fields):
                    notice_changes.add((source, version, binary, arch, built, digest, NOTICE_ONLY_RULES[source][2]))
    return merge_scopes(states)


def inventory_delta(baseline, candidate):
    """Compare all declared fields, including unchanged versions with changed terms."""
    def components(data):
        rows = data["components"]
        result = {row["id"]: row for row in rows}
        if len(result) != len(rows):
            raise ValueError("Duplicate inventory identity")
        return result

    before, after = components(baseline), components(candidate)
    changes = []
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key, {}), after.get(key, {})
        fields = {name: [old.get(name), new.get(name)] for name in sorted(old.keys() | new.keys())
                  if name not in old or name not in new or old[name] != new[name]}
        if fields:
            changes.append({"id": key, "status": "added" if not old else "removed" if not new else "changed",
                            "fields": fields})
    return changes


def reviewed_delta(base):
    if not re.fullmatch(r"[a-f0-9]{40}", base):
        raise ValueError("Expected exact reviewed base revision")
    path = "third_party/inventory.json"
    previous = subprocess.check_output(["git", "show", f"{base}:{path}"], timeout=30)
    current = Path(path).read_bytes()
    files = subprocess.check_output(["git", "diff", "--no-ext-diff", "--no-renames", "--raw",
                                     "--no-abbrev", base, "HEAD", "--", "third_party"], timeout=30)
    return {"base": base, "components": inventory_delta(json.loads(previous), json.loads(current)),
            "changed_files": files.decode().splitlines()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("indexes", nargs="*", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--reviewed-base", help="Exact advisory comparison base, never an admission override")
    parser.add_argument("--native-installed", action="store_true",
                        help="Require a complete match for the current dpkg database")
    parser.add_argument("--candidate-images", action="store_true",
                        help="Require a match for the exact local Dev candidate images")
    parser.add_argument("--image-ref", action="append", default=[],
                        help="Exact built image for native evidence alongside SPDX indexes")
    args = parser.parse_args()
    strict = args.native_installed or args.candidate_images
    notice_only = set()
    notice_changes = set()
    notice_hashes = {}
    if strict:
        if args.indexes or args.image_ref or args.reviewed_base or (args.native_installed and args.candidate_images):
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
            if tuple(args.image_ref) not in (LOCAL_IMAGES, ("remote-dev:local",)):
                parser.error("Expected Runtime or the exact local Base and Runtime pair")
            if len(args.indexes) != len(args.image_ref):
                parser.error("Expected one native-verified SPDX index per image")
            native, notice_only = candidate_installed_scope(
                args.image_ref, notice_changes=notice_changes if args.reviewed_base else None,
                notice_hashes=notice_hashes if args.reviewed_base else None)
            if not required <= native:
                raise ValueError("SPDX source identities differ from native image evidence")
            required = native
    if not required:
        raise ValueError("No source identities to compare")
    report = compare(required, notice_only=notice_only)
    if args.reviewed_base:
        report["review_delta"] = reviewed_delta(args.reviewed_base)
        report["review_delta"]["notice_rule_differences"] = sorted(notice_changes)
        report["review_delta"]["native_notice_sha256"] = notice_hashes
        report["review_delta"]["archive_required"] = sorted(required - notice_only)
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
    if report["status"] == "unmatched":
        missing = ", ".join(f"{name} {version}" for name, version in report["unmatched_pairs"])
        detail = f"Missing Ubuntu sources: {missing}. Verify recovery before publication."
    else:
        detail = "Coverage unverified. Check catalog and asset access before requesting recovery."
    print(f"::warning::{summary}. {detail} Development check only. Publication requires complete coverage.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
