#!/usr/bin/env python3
"""Read-only Chromium security triage signals, never a vulnerability verdict."""
from __future__ import annotations

import http.client
import json
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CFT = "https://googlechromelabs.github.io/chrome-for-testing/latest-patch-versions-per-build.json"
KEV = "https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.json"
MAX_BYTES = 8 * 1024 * 1024
ROOT = Path(__file__).resolve().parent.parent


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_json(url: str) -> dict:
    if url not in (CFT, KEV):
        raise ValueError("unapproved source")
    opener = urllib.request.build_opener(NoRedirect())
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with opener.open(request, timeout=20) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("oversized source")
    result = json.loads(data)
    if not isinstance(result, dict):
        raise ValueError("invalid source")
    return result


def version(value: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){3}", value):
        raise ValueError("invalid browser version")
    return tuple(map(int, value.split(".")))


def pinned_identity(manifest: dict) -> tuple[str, str, dict[str, str]]:
    if manifest["schema_version"] != 1 or set(manifest["archives"]) != {"amd64", "arm64"}:
        raise ValueError("invalid browser manifest")
    entries = [manifest["archives"][arch]["chromium-headless-shell"]
               for arch in ("amd64", "arm64")]
    pinned = entries[0]["browserVersion"]
    revision = entries[0]["revision"]
    version(pinned)
    if not re.fullmatch(r"[0-9]{1,12}", revision):
        raise ValueError("invalid revision")
    if any(entry["browserVersion"] != pinned or entry["revision"] != revision or
           not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]) for entry in entries):
        raise ValueError("inconsistent browser identities")
    return pinned, revision, dict(zip(("amd64", "arm64"), [e["sha256"] for e in entries]))


def source_date(value: str, today: date, max_age: int) -> date:
    result = datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    if not today - timedelta(days=max_age) <= result <= today:
        raise ValueError("stale or future source")
    return result


def latest_patch(data: dict, pinned: str, today: date) -> tuple[str, str]:
    checked = source_date(data["timestamp"], today, 7)
    build = pinned.rsplit(".", 1)[0]
    builds = data["builds"]
    if not isinstance(builds, dict) or not builds:
        raise ValueError("invalid CfT builds")
    if build not in builds:
        return "not listed", checked.isoformat()
    entry = builds[build]
    if not isinstance(entry, dict):
        raise ValueError("invalid CfT build entry")
    candidate = entry["version"]
    if version(candidate)[:3] != version(pinned)[:3]:
        raise ValueError("inconsistent build")
    return candidate, checked.isoformat()


def recent_kev(data: dict, today: date) -> tuple[list[tuple[str, str]], str]:
    checked = source_date(data["dateReleased"], today, 14)
    records = data["vulnerabilities"]
    if not isinstance(records, list) or not records or data["count"] != len(records):
        raise ValueError("incomplete KEV catalog")
    cutoff = today - timedelta(days=30)
    matches = set()
    for entry in records:
        if entry["vendorProject"].casefold() != "google" or not re.match(
                r"^(?:chrome|chromium)(?:$|\s)", entry["product"].casefold()):
            continue
        added = date.fromisoformat(entry["dateAdded"])
        cve = entry["cveID"]
        if not re.fullmatch(r"CVE-[0-9]{4}-[0-9]{4,12}", cve) or added > today:
            raise ValueError("invalid KEV entry")
        if added >= cutoff:
            matches.add((added.isoformat(), cve))
    return sorted(matches, reverse=True), checked.isoformat()


def main() -> int:
    today = datetime.now(timezone.utc).date()
    errors = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError,
              http.client.HTTPException)
    print("### Chromium security triage (advisory only)")
    print("No version comparison, KEV match, or absence of matches establishes affected/fixed status.")
    try:
        pinned, revision, hashes = pinned_identity(
            json.loads((ROOT / "config/playwright-browser-archives.json").read_text()))
    except errors:
        print("Browser identity: unknown (invalid manifest)")
        return 1
    print(f"\nReviewed Headless Shell: {pinned}, Playwright revision {revision}")
    for arch, digest in hashes.items():
        print(f"- {arch} archive SHA-256: `{digest}`")
    unknown = False
    try:
        patch, checked = latest_patch(fetch_json(CFT), pinned, today)
        print(f"\nCfT same-build catalog ({checked}): {patch}")
        if patch != "not listed" and version(patch) > version(pinned):
            print("Newer same-build candidate: review official fixes, both Linux assets and MCP compatibility.")
        else:
            print("No newer same-build candidate established; this is not a safety finding.")
    except errors:
        print("\nCfT same-build catalog: unknown (source unavailable or invalid)")
        unknown = True
    try:
        matches, checked = recent_kev(fetch_json(KEV), today)
        print(f"\nCISA KEV ({checked}), Google Chrome/Chromium entries added in last 30 days:")
        for added, cve in matches:
            print(f"- {added}: {cve} — applicability to exact Headless Shell requires review.")
        if not matches:
            print("- No matching recent entries; KEV is not a complete CVE list.")
    except errors:
        print("\nCISA KEV: unknown (source unavailable or invalid)")
        unknown = True
    print("\nOfficial vendor advisories: https://chromereleases.googleblog.com/")
    print("No browser downloaded, installed or selected. Existing matched-set policy unchanged.")
    return int(unknown)


if __name__ == "__main__":
    sys.exit(main())
