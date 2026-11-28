#!/usr/bin/env python3
"""Preserve legal metadata from the exact Python standalone distributions."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, NoReturn

API_ROOT = "https://api.github.com/repos/astral-sh/python-build-standalone"
ALLOWED_HOSTS = frozenset(
    {"api.github.com", "github.com", "objects.githubusercontent.com",
     "raw.githubusercontent.com", "release-assets.githubusercontent.com"}
)
FULL_BUILD_PREFERENCE = ("pgo+lto", "pgo", "lto", "noopt")
MAX_ARCHIVE_BYTES = 300 * 1024 * 1024
MAX_LICENSE_BYTES = 256 * 1024
USER_AGENT = "remote-dev-containers python runtime notice synchronizer"
URL_PATTERN = re.compile(
    r'url\s*=\s*"(?P<url>https://github\.com/astral-sh/python-build-standalone/'
    r'releases/download/(?P<release>[0-9]+)/'
    r'cpython-(?P<version>[^+\"]+)\+(?P=release)-'
    r'(?P<target>(?:x86_64|aarch64)-unknown-linux-gnu)-'
    r'install_only_stripped\.tar\.gz)"'
)
ARCH_NAMES = {"x86_64-unknown-linux-gnu": "amd64", "aarch64-unknown-linux-gnu": "arm64"}
SUPPLEMENTAL_LICENSES = {
    "licenses/LICENSE.zlib-ng.txt": {
        "url": "https://raw.githubusercontent.com/python/cpython-source-deps/zlib-ng-2.2.4/LICENSE.md",
        "sha256": "6c9f0d975b41afaa34d22f55bb8986ce69e5cb7ad327cb2b28820cd425edf5ee",
    },
    "licenses/LICENSE.zstd.txt": {
        "url": "https://raw.githubusercontent.com/python/cpython-source-deps/zstd-1.5.7/LICENSE",
        "sha256": "7055266497633c9025b777c78eb7235af13922117480ed5c674677adc381c9d8",
    },
}


def fail(message: str) -> NoReturn:
    """Exit with a consistent error."""
    raise SystemExit(f"ERROR: {message}")


def validate_url(url: str) -> None:
    """Restrict each network request to the exact reviewed HTTPS origins."""
    if any(ord(character) <= 32 or ord(character) == 127 for character in url) or "\\" in url:
        fail("download URL contains invalid characters")
    try:
        parsed = urllib.parse.urlsplit(url)
        port = parsed.port
    except ValueError:
        fail("download URL is malformed")
    if parsed.scheme != "https" or not parsed.hostname or port not in (None, 443):
        fail("download URL must use HTTPS on the standard port")
    if parsed.username is not None or parsed.password is not None:
        fail("download URL must not contain credentials")
    if parsed.hostname.lower() not in ALLOWED_HOSTS:
        fail("download URL host is not approved")


def is_github_api(url: str) -> bool:
    """Call only for a URL already validated by validate_url."""
    return urllib.parse.urlsplit(url).hostname == "api.github.com"


class ReviewedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validate the next hop before urllib can send it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is None:
            return None
        # Never inherit authentication across origins. Unredirected headers
        # are not copied by urllib's default redirect implementation.
        redirected.remove_header("Authorization")
        redirected.remove_header("X-github-api-version")
        if is_github_api(req.full_url) and is_github_api(newurl):
            for name in ("Authorization", "X-github-api-version"):
                value = req.get_header(name)
                if value is not None:
                    redirected.add_unredirected_header(name, value)
        return redirected


def request_bytes(url: str, token: str | None = None, limit: int | None = None) -> bytes:
    """Download a bounded response with an origin-scoped credential."""
    validate_url(url)
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
    request = urllib.request.Request(url, headers=headers)
    if token and is_github_api(url):
        request.add_unredirected_header("Authorization", f"Bearer {token}")
        request.add_unredirected_header("X-GitHub-Api-Version", "2022-11-28")
    opener = urllib.request.build_opener(ReviewedRedirectHandler())
    try:
        with opener.open(request, timeout=120) as response:
            validate_url(response.geturl())
            data = response.read(None if limit is None else limit + 1)
    except (OSError, urllib.error.HTTPError) as exc:
        # Exception text can contain a signed redirect URL; report only its type.
        fail(f"download failed: {type(exc).__name__}")
    if limit is not None and len(data) > limit:
        fail(f"download exceeds {limit} bytes")
    return data


def request_json(url: str, token: str | None = None) -> Any:
    """Download and parse one GitHub JSON response."""
    try:
        return json.loads(request_bytes(url, token=token, limit=20 * 1024 * 1024))
    except json.JSONDecodeError as exc:
        fail(f"invalid JSON from {url}: {exc}")


def parse_install_artifacts(
    lock_path: Path, python_version: str | None = None
) -> list[dict[str, str]]:
    """Read the two approved architecture artifacts for one exact Python line."""
    try:
        text = lock_path.read_text(encoding="utf-8")
    except OSError as exc:
        fail(f"cannot read {lock_path}: {exc}")

    candidates: dict[str, dict[str, dict[str, str]]] = {}
    for match in URL_PATTERN.finditer(text):
        arch = ARCH_NAMES[match.group("target")]
        version = match.group("version")
        record = {
            "arch": arch,
            "target": match.group("target"),
            "python_version": version,
            "release": match.group("release"),
            "install_asset_url": match.group("url"),
        }
        per_version = candidates.setdefault(version, {})
        if arch in per_version and per_version[arch] != record:
            fail(f"mise.lock contains conflicting Python {version} artifacts for {arch}")
        per_version[arch] = record

    if python_version is None:
        legacy = sorted(version for version in candidates if version.startswith("3.14."))
        if len(legacy) != 1:
            fail("cannot identify exactly one reviewed default Python 3.14 version")
        python_version = legacy[0]

    records = candidates.get(python_version)
    if records is None or set(records) != {"amd64", "arm64"}:
        fail(f"mise.lock must contain exact amd64 and arm64 Python {python_version} artifacts")
    releases = {record["release"] for record in records.values()}
    if len(releases) != 1:
        fail(f"Python {python_version} artifacts must use one standalone release")
    return [records["amd64"], records["arm64"]]


def list_release_assets(release: str, token: str | None) -> dict[str, dict[str, Any]]:
    """Return every asset from one immutable upstream release."""
    release_url = f"{API_ROOT}/releases/tags/{release}"
    release_data = request_json(release_url, token)
    if not isinstance(release_data, dict):
        fail(f"unexpected release response for {release}")
    assets_url = release_data.get("assets_url")
    if not isinstance(assets_url, str):
        fail(f"release {release} has no assets URL")

    assets: dict[str, dict[str, Any]] = {}
    page = 1
    while True:
        separator = "&" if "?" in assets_url else "?"
        page_url = f"{assets_url}{separator}per_page=100&page={page}"
        page_data = request_json(page_url, token)
        if not isinstance(page_data, list):
            fail(f"unexpected assets response for release {release}")
        for asset in page_data:
            if not isinstance(asset, dict) or not isinstance(asset.get("name"), str):
                fail(f"release {release} contains a malformed asset record")
            assets[asset["name"]] = asset
        if len(page_data) < 100:
            break
        page += 1
        if page > 20:
            fail(f"release {release} has unexpectedly many asset pages")
    return assets


def select_full_asset(record: dict[str, str], assets: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Select the full archive that upstream uses for install-only output."""
    prefix = (
        f"cpython-{record['python_version']}+{record['release']}-"
        f"{record['target']}-"
    )
    for build in FULL_BUILD_PREFERENCE:
        name = f"{prefix}{build}-full.tar.zst"
        asset = assets.get(name)
        if asset is not None:
            return asset
    fail(f"no supported full distribution found for {record['arch']}: {prefix}")


def download_verified_asset(asset: dict[str, Any], token: str | None, destination: Path) -> str:
    """Download a release asset and verify its GitHub-published SHA-256."""
    name = asset.get("name")
    url = asset.get("browser_download_url")
    digest = asset.get("digest")
    size = asset.get("size")
    if not isinstance(name, str) or not isinstance(url, str):
        fail("release asset lacks a name or download URL")
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        fail(f"release asset lacks a valid SHA-256 digest: {name}")
    if not isinstance(size, int) or size <= 0 or size > MAX_ARCHIVE_BYTES:
        fail(f"release asset has an unexpected size: {name}: {size}")

    data = request_bytes(url, token=token, limit=MAX_ARCHIVE_BYTES)
    actual = hashlib.sha256(data).hexdigest()
    expected = digest.removeprefix("sha256:")
    if actual != expected:
        fail(f"SHA-256 mismatch for {name}: expected {expected}, got {actual}")
    destination.write_bytes(data)
    return actual


def referenced_license_paths(metadata: Any) -> set[str]:
    """Collect every license path declared anywhere in PYTHON.json."""
    paths: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "license_path" and isinstance(child, str):
                    paths.add(child)
                elif key == "license_paths" and isinstance(child, list):
                    if not all(isinstance(item, str) for item in child):
                        fail("PYTHON.json contains a non-string license_paths entry")
                    paths.update(child)
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(metadata)
    for path in paths:
        if not path.startswith("licenses/") or ".." in Path(path).parts:
            fail(f"PYTHON.json contains an unsafe license path: {path}")
    return paths


def supplement_missing_licenses(
    python_root: Path, metadata: dict[str, Any], token: str | None
) -> list[dict[str, str]]:
    """Fill known upstream omissions using exact reviewed dependency tags."""
    supplemented: list[dict[str, str]] = []
    for relative in sorted(referenced_license_paths(metadata)):
        destination = python_root / relative
        if destination.is_file() and destination.stat().st_size:
            continue
        source = SUPPLEMENTAL_LICENSES.get(relative)
        if source is None:
            fail(f"full distribution omits an unreviewed license path: {relative}")
        url = source["url"]
        expected = source["sha256"]
        content = request_bytes(url, token=token, limit=MAX_LICENSE_BYTES)
        actual = hashlib.sha256(content).hexdigest()
        if actual != expected:
            fail(f"supplemental license digest changed for {relative}: {actual}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        supplemented.append({"path": relative, "source_url": url, "sha256": actual})
    return supplemented


def extract_legal_metadata(
    archive: Path, destination: Path, token: str | None
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Extract and complete PYTHON.json legal metadata from a full archive."""
    if shutil.which("tar") is None or shutil.which("zstd") is None:
        fail("tar and zstd are required to extract Python full distributions")
    destination.mkdir(parents=True, exist_ok=True)
    command = [
        "tar",
        "--zstd",
        "-xf",
        str(archive),
        "-C",
        str(destination),
        "python/PYTHON.json",
        "python/licenses",
    ]
    completed = subprocess.run(command, check=False, text=True, capture_output=True)
    if completed.returncode != 0:
        fail(f"cannot extract legal metadata from {archive.name}: {completed.stderr.strip()}")

    python_root = destination / "python"
    metadata_path = python_root / "PYTHON.json"
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"full distribution contains invalid PYTHON.json: {exc}")
    if not isinstance(metadata, dict):
        fail(f"full distribution PYTHON.json is not an object: {archive.name}")
    supplemented = supplement_missing_licenses(python_root, metadata, token)
    for relative in referenced_license_paths(metadata):
        license_path = python_root / relative
        if not license_path.is_file() or license_path.stat().st_size == 0:
            fail(f"required Python license text is missing: {relative}")
    return metadata, supplemented


def compare_license_trees(first: Path, second: Path) -> None:
    """Require architecture-specific full archives to carry identical texts."""
    first_files = {path.relative_to(first) for path in first.rglob("*") if path.is_file()}
    second_files = {path.relative_to(second) for path in second.rglob("*") if path.is_file()}
    if first_files != second_files:
        fail("Python full distributions contain different license file sets by architecture")
    for relative in sorted(first_files):
        if (first / relative).read_bytes() != (second / relative).read_bytes():
            fail(f"Python license text differs by architecture: {relative}")


def atomic_replace_directory(source: Path, destination: Path) -> None:
    """Replace a generated directory without exposing a partial tree."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    backup = destination.with_name(f".{destination.name}.old")
    if backup.exists():
        shutil.rmtree(backup)
    if destination.exists():
        destination.replace(backup)
    source.replace(destination)
    if backup.exists():
        shutil.rmtree(backup)


def generate(root: Path, output: Path, token: str | None, python_version: str | None = None) -> None:
    """Download exact full distributions and preserve only their legal metadata."""
    records = parse_install_artifacts(root / "mise.lock", python_version)
    release = records[0]["release"]
    assets = list_release_assets(release, token)

    with tempfile.TemporaryDirectory(prefix="python-notices-") as temporary:
        temp_root = Path(temporary)
        generated = temp_root / "generated"
        generated.mkdir()
        manifest_records: list[dict[str, Any]] = []
        common_licenses: Path | None = None
        supplemental_records: list[dict[str, str]] | None = None

        for record in records:
            asset = select_full_asset(record, assets)
            archive = temp_root / str(asset["name"])
            sha256 = download_verified_asset(asset, token, archive)
            extracted = temp_root / f"extract-{record['arch']}"
            _, supplemented = extract_legal_metadata(archive, extracted, token)
            python_root = extracted / "python"
            arch_root = generated / record["arch"]
            arch_root.mkdir()
            shutil.copy2(python_root / "PYTHON.json", arch_root / "PYTHON.json")
            if common_licenses is None:
                shutil.copytree(python_root / "licenses", generated / "licenses")
                common_licenses = generated / "licenses"
                supplemental_records = supplemented
            else:
                compare_license_trees(common_licenses, python_root / "licenses")
                if supplemented != supplemental_records:
                    fail("supplemental Python license sources differ by architecture")
            manifest_records.append(
                {
                    **record,
                    "full_asset_name": asset["name"],
                    "full_asset_url": asset["browser_download_url"],
                    "full_asset_sha256": sha256,
                    "full_asset_size": asset["size"],
                }
            )

        manifest = {
            "schema_version": 1,
            "source": "astral-sh/python-build-standalone",
            "selection_policy": list(FULL_BUILD_PREFERENCE),
            "shared_license_texts": True,
            "supplemental_licenses": supplemental_records or [],
            "artifacts": manifest_records,
        }
        (generated / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        atomic_replace_directory(generated, output)


def check(root: Path, output: Path, python_version: str | None = None) -> None:
    """Validate committed legal metadata against the current mise.lock artifacts."""
    expected_records = parse_install_artifacts(root / "mise.lock", python_version)
    manifest_path = output / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot read valid {manifest_path}: {exc}")
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        fail(f"unsupported Python notice manifest: {manifest_path}")
    if manifest.get("shared_license_texts") is not True:
        fail("Python notice manifest must declare shared license texts")
    records = manifest.get("artifacts")
    if not isinstance(records, list):
        fail(f"Python notice manifest has no artifacts array: {manifest_path}")
    by_arch = {
        record.get("arch"): record
        for record in records
        if isinstance(record, dict) and isinstance(record.get("arch"), str)
    }
    if set(by_arch) != {"amd64", "arm64"}:
        fail("Python notice manifest must contain exactly amd64 and arm64")

    licenses_root = output / "licenses"
    for expected in expected_records:
        actual = by_arch[expected["arch"]]
        for key in ("target", "python_version", "release", "install_asset_url"):
            if actual.get(key) != expected[key]:
                fail(f"Python notice manifest mismatch for {expected['arch']} {key}")
        digest = actual.get("full_asset_sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            fail(f"Python notice manifest has no valid digest for {expected['arch']}")
        metadata_path = output / expected["arch"] / "PYTHON.json"
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            fail(f"invalid committed PYTHON.json for {expected['arch']}: {exc}")
        for relative in referenced_license_paths(metadata):
            name = Path(relative).name
            license_path = licenses_root / name
            if not license_path.is_file() or license_path.stat().st_size == 0:
                fail(f"no committed Python license text for {expected['arch']}: {relative}")

    supplemental = manifest.get("supplemental_licenses")
    if not isinstance(supplemental, list):
        fail("Python notice manifest has no supplemental_licenses array")
    expected_supplemental = {
        (entry["url"], entry["sha256"]) for entry in SUPPLEMENTAL_LICENSES.values()
    }
    if not all(isinstance(entry, dict) for entry in supplemental):
        fail("Python supplemental license records must be objects")
    actual_supplemental = {
        (entry.get("source_url"), entry.get("sha256"))
        for entry in supplemental
    }
    if not actual_supplemental.issubset(expected_supplemental):
        fail("Python supplemental license manifest contains an unreviewed source")

    print("Python standalone runtime notices: OK")



def validate_notice_target(
    root: Path, output: Path, python_version: str | None, parser: argparse.ArgumentParser
) -> None:
    """Reject ambiguous or mismatched legal-tree selections before any writes.

    The two in-repository trees are reserved for their respective CPython lines.
    Other output locations are supported for isolated regeneration, but the
    interpreter version must be supplied explicitly.
    """
    default = (root / "third_party/components/python-build-standalone").resolve()
    secondary = (root / "third_party/components/python-build-standalone-315").resolve()
    target = output.resolve()
    if target == default:
        if python_version is not None and not re.fullmatch(r"3\.14\.[0-9]+", python_version):
            parser.error("the default Python legal tree only accepts Python 3.14.x")
    elif target == secondary:
        if python_version is None or not re.fullmatch(r"3\.15\.[0-9]+", python_version):
            parser.error("the Python 3.15 legal tree requires --python-version 3.15.x")
    elif python_version is None:
        parser.error("--python-version is required when --output is not the default path")

def main() -> None:
    """Generate or validate exact Python standalone legal metadata."""
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--python-version", type=str)
    args = parser.parse_args()

    root = args.root.resolve()
    output = (
        args.output.resolve()
        if args.output
        else root / "third_party" / "components" / "python-build-standalone"
    )
    validate_notice_target(root, output, args.python_version, parser)
    if args.write:
        generate(root, output, os.environ.get("GH_TOKEN"), args.python_version)
        print(f"Python standalone runtime notices written to {output}")
    else:
        check(root, output, args.python_version)


if __name__ == "__main__":
    main()
