#!/usr/bin/env python3
"""Synchronize the declarative legal inventory with versions.env."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

from standalone_artifact_common import expected_report

ALLOWED_NOTICE_HOSTS = frozenset({"raw.githubusercontent.com"})
MAX_NOTICE_BYTES = 2 * 1024 * 1024
USER_AGENT = "remote-dev-containers legal inventory updater"


def fail(message: str) -> NoReturn:
    """Exit with a consistent validation error."""
    raise SystemExit(f"ERROR: {message}")


def parse_versions(path: Path) -> dict[str, str]:
    """Read simple KEY=VALUE pins without evaluating shell code."""
    versions: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        fail(f"cannot read {path}: {exc}")

    for number, raw in enumerate(lines, start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            fail(f"{path}:{number}: expected KEY=VALUE")
        key, value = line.split("=", 1)
        if not key or not value:
            fail(f"{path}:{number}: empty key or value")
        versions[key] = value
    return versions


def load_inventory(path: Path) -> dict[str, Any]:
    """Load the JSON inventory and require its component list."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot read valid JSON from {path}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("components"), list):
        fail(f"{path} has no components array")
    return data


def validate_download_url(url: str) -> None:
    """Require an approved HTTPS host without embedded credentials."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        fail(f"repository notice URL must use HTTPS: {url}")
    if parsed.username or parsed.password:
        fail(f"repository notice URL must not contain credentials: {url}")
    if parsed.hostname.lower() not in ALLOWED_NOTICE_HOSTS:
        fail(f"repository notice URL host is not approved: {url}")


def validate_notice_url(url: str, version: str) -> None:
    """Require an approved, version-specific repository notice URL."""
    validate_download_url(url)
    if url.count(version) != 1:
        fail(f"repository notice URL must contain component version exactly once: {url}")


def derive_notice_url(url: str, old_version: str, new_version: str) -> str:
    """Replace one exact version token in a reviewed source URL."""
    validate_notice_url(url, old_version)
    updated = url.replace(old_version, new_version, 1)
    validate_notice_url(updated, new_version)
    return updated


def download_notice(url: str) -> bytes:
    """Download one bounded legal document from its approved HTTPS source."""
    validate_download_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            final_url = response.geturl()
            validate_download_url(final_url)
            content = response.read(MAX_NOTICE_BYTES + 1)
    except OSError as exc:
        fail(f"cannot download {url}: {exc}")

    if not content:
        fail(f"downloaded notice is empty: {url}")
    if len(content) > MAX_NOTICE_BYTES:
        fail(f"downloaded notice exceeds {MAX_NOTICE_BYTES} bytes: {url}")
    return content


def resolve_notice_path(root: Path, relative: str, component_id: str) -> Path:
    """Resolve a repository notice and keep it inside third_party/."""
    base = (root / "third_party").resolve()
    candidate = (base / relative).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        fail(f"{component_id} repository notice path escapes third_party/: {relative}")
    if candidate == base:
        fail(f"{component_id} repository notice path must identify a file: {relative}")
    return candidate


def atomic_write_bytes(path: Path, content: bytes) -> None:
    """Replace a file atomically in its existing directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    """Serialize stable two-space JSON followed by a newline."""
    content = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()
    atomic_write_bytes(path, content)


def playwright_archive_inventory(
    root: Path, inventory: dict[str, Any], versions: dict[str, str],
) -> tuple[dict[str, Any], str] | None:
    """Bind redistributed Chromium to the exact reviewed Playwright version."""
    version = versions.get("PLAYWRIGHT_MCP_VERSION")
    if not version or not any(c.get("id") == "playwright-mcp"
                              for c in inventory["components"]):
        return None
    by_id = {c.get("id"): c for c in inventory["components"]}
    chromium = by_id.get("chromium-headless-shell")
    if not isinstance(chromium, dict) or "playwright-ffmpeg" in by_id:
        fail("Playwright distribution requires Chromium-only inventory")
    try:
        metadata = json.loads(
            (root / "config/playwright-browser-archives.json").read_text(encoding="utf-8"))
        archives = metadata["archives"]
        if (set(archives) != {"amd64", "arm64"} or
                any(set(archives[arch]) != {"chromium-headless-shell"}
                    for arch in ("amd64", "arm64"))):
            fail("Playwright manifest includes an unshipped browser binary")
        a = archives["amd64"]["chromium-headless-shell"]
        b = archives["arm64"]["chromium-headless-shell"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        fail(f"cannot verify reviewed Chromium archive: {type(exc).__name__}")
    if (not isinstance(a["revision"], str) or not a["revision"].isdecimal()
            or a["revision"] != b["revision"]
            or a["browserVersion"] != b["browserVersion"]):
        fail("Playwright Chromium archive revisions or versions disagree")
    return chromium, version


def check_ttyd_native_notices(inventory: dict[str, Any], versions: dict[str, str]) -> None:
    """Require explicit native dependency notice review for a new ttyd release."""
    version = versions.get("TTYD_VERSION")
    if version is None:
        return
    records = [c for c in inventory["components"]
               if isinstance(c, dict) and c.get("id") == "ttyd-native-dependencies"]
    if len(records) != 1 or records[0].get("version") != version:
        fail(f"ttyd {version} native dependency notices require manual review")


def check_notice_blocks(path: Path, data: bytes) -> None:
    """Check original bytes, including CRLF and files without a final newline."""
    separator = b"\n" + b"=" * 70 + b"\n"
    _, marker, remaining = data.partition(separator)
    if not marker:
        fail(f"{path}: missing native notice blocks")
    while remaining:
        labels, marker, body = remaining.partition(b"\nSHA-256: ")
        header, _, payload = body.partition(b"\n\n")
        match = re.fullmatch(rb"([0-9a-f]{64}) \(([1-9][0-9]{0,8}) bytes\)", header)
        if not labels or not marker or not match:
            fail(f"{path}: malformed native notice block")
        size = int(match[2])
        if hashlib.sha256(payload[:size]).hexdigest().encode() != match[1]:
            fail(f"{path}: notice hash mismatch for {labels.splitlines()[0]!r}")
        tail = payload[size:]
        if tail == b"\n":
            return
        if not tail.startswith(b"\n" + separator):
            fail(f"{path}: incorrect native notice length")
        remaining = tail[1 + len(separator):]
    fail(f"{path}: incomplete native notice block")


def check_native_notices(root: Path, inventory: dict[str, Any], versions: dict[str, str]) -> None:
    """Use build pins before the upstream job refreshes the inspection report."""
    components = {c["id"]: c for c in inventory["components"] if isinstance(c, dict) and "id" in c}
    groups = {
        "GO": ("github-cli", "actionlint", "shfmt", "yq"),
        "RUST": ("mise", "uv", "codex-cli", "codex-code-mode-host"),
        "NPM": ("npm-cli",),
    }
    # Inventories without any native tools have no supplemental evidence to check.
    if not any(owner in components for ids in groups.values() for owner in ids) and "GH_VERSION" not in versions:
        return
    assets = expected_report(versions, root / "mise.lock")
    for group, ids in groups.items():
        relative = f"components/native/{group}-NOTICES.txt"
        path = root / "third_party" / relative
        for component_id in ids:
            owner = "codex-cli" if component_id == "codex-code-mode-host" else component_id
            notices = components.get(owner, {}).get("notices", [])
            matches = [n for n in notices if isinstance(n, dict)
                       and n.get("path") == relative and n.get("source") == "artifact"]
            if len(matches) != 1:
                fail(f"{owner}: missing artifact notice {relative}")
        if path.is_symlink() or not path.is_file():
            fail(f"missing native notices: {relative}")
        data = path.read_bytes()
        lines = data.split(b"\n", 8)
        if group == "NPM":
            version = versions.get("NPM_VERSION", "")
            sri = versions.get("NPM_SRI_SHA512", "")
            header = [
                f"Supplemental notices for npm {version}",
                f"https://registry.npmjs.org/npm/-/npm-{version}.tgz",
                sri,
            ]
            if (not re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", sri)
                    or lines[:3] != [line.encode() for line in header]):
                fail(f"npm-cli: stale {relative} for npm {version}; review the exact tarball")
            if matches[0].get("sha256") != hashlib.sha256(data).hexdigest():
                fail(f"npm-cli: changed {relative}; review the supplement and its SHA-256")
            continue
        for index, component_id in enumerate(ids, start=3):
            record = assets[component_id]
            asset = record["architectures"]["amd64"]
            identity = (f"{component_id} {record['version']}  sha256:{asset['asset_sha256']}"
                        f"  {asset['asset_url']}")
            if index >= len(lines) or lines[index] != identity.encode():
                fail(f"{component_id}: stale {relative}; review embedded dependencies for {identity}")
        check_notice_blocks(path, data)


def check_inventory(root: Path, inventory: dict[str, Any], versions: dict[str, str]) -> None:
    """Check version alignment and repository-document source contracts."""
    check_ttyd_native_notices(inventory, versions)
    check_native_notices(root, inventory, versions)
    seen_keys: set[str] = set()
    for component in inventory["components"]:
        if not isinstance(component, dict):
            fail("inventory component must be an object")
        component_id = component.get("id", "<unknown>")
        key = component.get("version_key")
        if key is None:
            continue
        if not isinstance(key, str) or not key:
            fail("component version_key must be a non-empty string")
        if key in seen_keys:
            fail(f"duplicate inventory version_key: {key}")
        seen_keys.add(key)

        expected = versions.get(key)
        actual = component.get("version")
        if expected is None:
            fail(f"inventory version key is absent from versions.env: {key}")
        if actual != expected:
            fail(f"{key} is {expected} in versions.env but {actual} in the inventory")

        notices = component.get("notices")
        if not isinstance(notices, list):
            fail(f"{component_id} has no notices array")
        for notice in notices:
            if not isinstance(notice, dict) or notice.get("source") != "repository":
                continue
            relative = notice.get("path")
            url = notice.get("reviewed_from")
            if not isinstance(relative, str) or not relative:
                fail(f"{component_id} has an invalid repository notice path")
            if not isinstance(url, str) or not url:
                fail(f"{component_id} repository notice lacks reviewed_from")
            validate_notice_url(url, expected)
            notice_path = resolve_notice_path(root, relative, str(component_id))
            if not notice_path.is_file() or notice_path.stat().st_size == 0:
                fail(f"repository notice is missing or empty: {notice_path}")


    # Standalone browser archives are not npm packages. Verify their legal
    # inventory identity against the same locked manifest used by the builder.
    playwright = playwright_archive_inventory(root, inventory, versions)
    if playwright is not None:
        chromium, version = playwright
        if (chromium.get("version") !=
                f"matching the installed Playwright version in @playwright/mcp {version}"):
            fail("stale Chromium version in legal inventory")


def update_inventory(root: Path, inventory: dict[str, Any], versions: dict[str, str]) -> bool:
    """Refresh changed versions and their repository-preserved legal documents."""
    check_ttyd_native_notices(inventory, versions)
    check_native_notices(root, inventory, versions)
    changed = False
    cli_manifest = root / "third_party/components/python-clis/manifest.json"
    if cli_manifest.exists():
        records = json.loads(cli_manifest.read_text())["packages"]
        refreshed = []
        for record in records.values():
            name, version = record["name"], record["version"]
            component = dict(id="python-cli-" + name, name=name, image_scope="both", version=version,
                source=f"https://pypi.org/project/{name}/{version}/", license=record["license"],
                notices=[dict(path=f"components/python-clis/{name}-{version}/", source="artifact")])
            if name == "virtualenv":
                component["distribution_notes"] = (
                    "MIT identifies virtualenv itself. Redistributed seed wheels and vendored "
                    "components retain their own terms, preserved with exact member labels in NOTICES.txt."
                )
            if name in ("ruff", "pytest", "pre-commit"):
                component["version_key"] = name.upper().replace("-", "_") + "_VERSION"
            refreshed.append(component)
        previous = [c for c in inventory["components"] if c["id"].startswith("python-cli-")]
        if previous != refreshed:
            inventory["components"] = [c for c in inventory["components"] if not c["id"].startswith("python-cli-")] + refreshed
            changed = True
    pending_files: list[tuple[Path, bytes]] = []
    seen_keys: set[str] = set()

    for component in inventory["components"]:
        if not isinstance(component, dict):
            fail("inventory component must be an object")
        component_id = component.get("id", "<unknown>")
        key = component.get("version_key")
        if key is None:
            continue
        if not isinstance(key, str) or not key:
            fail("component version_key must be a non-empty string")
        if key in seen_keys:
            fail(f"duplicate inventory version_key: {key}")
        seen_keys.add(key)

        new_version = versions.get(key)
        old_version = component.get("version")
        if new_version is None:
            fail(f"inventory version key is absent from versions.env: {key}")
        if not isinstance(old_version, str) or not old_version:
            fail(f"{component_id} has no valid version")
        if new_version == old_version:
            continue

        notices = component.get("notices")
        if not isinstance(notices, list):
            fail(f"{component_id} has no notices array")
        for notice in notices:
            if not isinstance(notice, dict) or notice.get("source") != "repository":
                continue
            relative = notice.get("path")
            old_url = notice.get("reviewed_from")
            if not isinstance(relative, str) or not relative:
                fail(f"{component_id} has an invalid repository notice path")
            if not isinstance(old_url, str) or not old_url:
                fail(f"{component_id} repository notice lacks reviewed_from")
            notice_path = resolve_notice_path(root, relative, str(component_id))
            new_url = derive_notice_url(old_url, old_version, new_version)
            pending_files.append((notice_path, download_notice(new_url)))
            notice["reviewed_from"] = new_url

        component["version"] = new_version
        changed = True

    playwright = playwright_archive_inventory(root, inventory, versions)
    if playwright is not None:
        chromium, version = playwright
        expected_chromium = (
            f"matching the installed Playwright version in @playwright/mcp {version}")
        if chromium.get("version") != expected_chromium:
            chromium["version"] = expected_chromium
            changed = True

    if not changed:
        return False

    for path, content in pending_files:
        atomic_write_bytes(path, content)

    inventory["refreshed_on"] = datetime.now(timezone.utc).date().isoformat()
    atomic_write_json(root / "third_party" / "inventory.json", inventory)
    return True


def main() -> None:
    """Run deterministic checks or update changed inventory entries."""
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="repository root",
    )
    args = parser.parse_args()

    root = args.root.resolve()
    versions = parse_versions(root / "versions.env")
    inventory = load_inventory(root / "third_party" / "inventory.json")

    if args.check:
        check_inventory(root, inventory, versions)
        print("Third-party inventory updater contract: OK")
        return

    changed = update_inventory(root, inventory, versions)
    refreshed = load_inventory(root / "third_party" / "inventory.json")
    check_inventory(root, refreshed, versions)
    if changed:
        print("Third-party inventory and repository notices refreshed for review.")
    else:
        print("Third-party inventory already current.")


if __name__ == "__main__":
    main()
