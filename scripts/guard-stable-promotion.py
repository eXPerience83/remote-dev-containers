#!/usr/bin/env python3
"""Fail-closed preflight: immutable version tags and monotonic stable promotion.

The read-only preflight runs before Git tag creation; the candidate-bound guard
runs after image build/smoke/scans, immediately before any GHCR tag write.
Inspect all aliases without mutating them. This is NOT a registry transaction:
partial-promotion failures require documented human reconciliation.
"""
from __future__ import annotations
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

VERSION = re.compile(r"^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
IMAGE = re.compile(r"^ghcr\.io/experience83/remote-dev@sha256:[0-9a-f]{64}$")
NAMESPACE = "ghcr.io/experience83"


def demand(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def run(*argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, check=False, timeout=90)


def read_tag(image: str, tag: str) -> str | None:
    ref = f"{NAMESPACE}/{image}:{tag}"
    result = run("docker", "buildx", "imagetools", "inspect", ref,
                 "--format", "{{json .Manifest.Digest}}")
    if result.returncode != 0:
        # A substring is not proof of tag absence: gateways, auth servers
        # and registries may mention "manifest unknown" in a larger failure.
        # Accept ONLY one unambiguous, whole-line missing-manifest response.
        # Everything else (including 503 + manifest unknown) fails closed.
        message = result.stderr.strip()
        missing = (
            "manifest unknown",
            "manifest not found",
            ref + ": not found",
            ref + ": manifest unknown",
            ref + ": manifest not found",
        )
        normalized = re.sub(r"^(?:ERROR:\s*)", "", message, flags=re.I).strip()
        if result.returncode == 1 and result.stdout == "" and any(
            normalized.lower() == item.lower() for item in missing
        ):
            return None
        # Never print raw registry stderr: token, account and credential
        # context can be included by an upstream docker helper.
        raise ValueError("cannot inspect existing GHCR tag " + ref +
                         " (exit " + str(result.returncode) +
                         "); absence not established")
    try:
        value = json.loads(result.stdout.strip())
    except json.JSONDecodeError as exc:
        raise ValueError("malformed registry digest response for " + ref) from exc
    demand(isinstance(value, str) and bool(DIGEST.fullmatch(value)),
           "invalid registry digest of " + ref)
    return value


def inventory_tags() -> set[str]:
    """Read every active package version; an uncertain inventory blocks publication."""
    tags = set()
    ids = set()
    digests = set()
    previous_size = None
    for page in range(1, 1001):
        command = ["gh", "api", "--method", "GET",
                   f"users/eXPerience83/packages/container/remote-dev/versions?per_page=100&state=active&page={page}"]
        try:
            result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=90)
            rows = json.loads(result.stdout)
        except (OSError, subprocess.SubprocessError, ValueError):
            raise ValueError("GHCR Runtime inventory unavailable or invalid") from None
        demand(isinstance(rows, list) and len(rows) <= 100, "Invalid GHCR inventory page")
        if not rows:
            demand(bool(ids), "Empty GHCR package inventory")
            return tags
        demand(previous_size is None or previous_size == 100,
                        "Incomplete GHCR inventory pagination")
        previous_size = len(rows)
        for row in rows:
            demand(isinstance(row, dict), "Invalid GHCR inventory record")
            identifier, digest = row.get("id"), row.get("name")
            metadata = row.get("metadata")
            container = metadata.get("container") if isinstance(metadata, dict) else None
            names = container.get("tags") if isinstance(container, dict) else None
            demand(type(identifier) is int and identifier > 0 and identifier not in ids
                            and isinstance(digest, str) and DIGEST.fullmatch(digest)
                            and digest not in digests and isinstance(names, list)
                            and all(isinstance(name, str) and name for name in names),
                            "Invalid or repeated GHCR inventory record")
            demand(len(names) == len(set(names)) and not tags.intersection(names),
                            "Duplicate GHCR inventory tag")
            ids.add(identifier)
            digests.add(digest)
            tags.update(names)
    raise ValueError("GHCR inventory exceeded pagination limit")

def validate_inventory(tag: str, *, idempotent: bool = False) -> None:
    for published in inventory_tags():
        if VERSION.fullmatch(published) and not (idempotent and published == tag):
            demand(compare(published, tag),
                   f"Stable candidate must exceed published version {published}: {tag}")


def image_release(ref: str, pattern=VERSION, *, channel=None) -> str:
    resolver = Path(__file__).resolve().with_name("resolve-oci-platform-manifest.sh")
    child = run("bash", str(resolver), ref, "linux", "amd64")
    demand(child.returncode == 0, "old stable index has no unique linux/amd64 child")
    child_ref = child.stdout.strip()
    demand(bool(IMAGE.fullmatch(child_ref)), "invalid old stable AMD64 ref")
    # Buildx can read the immutable child's image configuration directly
    # from GHCR. Unlike 'docker pull', this does NOT download large image layers
    # to a cold Actions runner under the global 90-second metadata timeout.
    checked = run("docker", "buildx", "imagetools", "inspect", child_ref,
                  "--format", "{{json .Image}}")
    demand(checked.returncode == 0, "cannot inspect previous stable image config")
    try:
        config = json.loads(checked.stdout.strip())
    except json.JSONDecodeError as exc:
        raise ValueError("invalid previous stable OCI image config JSON") from exc
    demand(isinstance(config, dict) and
           config.get("os") == "linux" and config.get("architecture") == "amd64",
           "previous stable image config has invalid platform")
    labels = config.get("config", {}).get("Labels")
    demand(isinstance(labels, dict), "previous stable image config has no labels")
    version = labels.get("org.opencontainers.image.version")
    demand(isinstance(version, str) and pattern.fullmatch(version) is not None,
           "existing image has invalid version label")
    if channel is not None:
        demand(labels.get("io.github.experience83.remote-dev.channel") == channel,
               "existing image has wrong publication channel label")
    return version


def compare(old: str, new: str) -> bool:
    a, z = VERSION.fullmatch(old), VERSION.fullmatch(new)
    demand(a is not None and z is not None, "invalid SemVer release")
    return tuple(map(int, a.groups())) < tuple(map(int, z.groups()))


def read_aliases(tag: str) -> dict:
    # Read all tags *before* any write. A failed lookup is not permission to overwrite.
    return {
        "runtime-version": read_tag("remote-dev", tag),
        "runtime-stable": read_tag("remote-dev", "stable"),
        "runtime-stable-amd64": read_tag("remote-dev", "stable-amd64"),
        "runtime-latest": read_tag("remote-dev", "latest"),
    }


def validate_fresh_aliases(tag: str, tags: dict) -> str | None:
    demand(tags["runtime-version"] is None,
           "version tag already published; reconcile instead of rebuilding")
    alias_values = [tags[k] for k in (
        "runtime-stable", "runtime-stable-amd64", "runtime-latest")]
    demand(len(set(alias_values)) == 1, "existing stable aliases disagree")
    old_digest = alias_values[0]
    if old_digest is None:
        return None
    previous = image_release(f"{NAMESPACE}/remote-dev@{old_digest}")
    demand(compare(previous, tag),
           f"release rollback or same-version overwrite forbidden: {previous} -> {tag}")
    return previous


def preflight_only(tag: str) -> None:
    demand(VERSION.fullmatch(tag) is not None, "tag must be canonical vMAJOR.MINOR.PATCH")
    validate_inventory(tag)
    validate_fresh_aliases(tag, read_aliases(tag))


def check_content_aliases(runtime_ref: str) -> str:
    demand(bool(IMAGE.fullmatch(runtime_ref)), "invalid immutable runtime candidate")
    digest = runtime_ref.split("@")[1]
    # Keep the content alias distinct from the OCI referrers fallback tag.
    staged = read_tag("remote-dev", "index-" + digest.replace(":", "-"))
    demand(staged in (None, digest), "content tag points at another index")
    return digest


def validate(tag: str, runtime_ref: str) -> dict:
    demand(VERSION.fullmatch(tag) is not None, "tag must be canonical vMAJOR.MINOR.PATCH")
    runtime_digest = check_content_aliases(runtime_ref)
    tags = read_aliases(tag)
    validate_inventory(tag, idempotent=tags["runtime-version"] is not None)
    if tags["runtime-version"] is not None:
        demand(tags["runtime-version"] == runtime_digest,
               "immutable SemVer tag exists with another image digest: no overwrite")
        demand(all(tags[k] == runtime_digest for k in (
                   "runtime-stable", "runtime-stable-amd64", "runtime-latest")),
               "rerun is not idempotent: aliases changed; manual reconciliation needed")
        mode = "idempotent"
        previous = tag
    else:
        previous = validate_fresh_aliases(tag, tags)
        mode = "fresh"
    return {"mode": mode, "tag": tag, "runtime_candidate": runtime_ref, "before": tags,
            "previous_version": previous}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tag")
    p.add_argument("--runtime")
    p.add_argument("--journal", type=Path)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--preflight-only", action="store_true")
    modes.add_argument("--content-only", action="store_true")
    args = p.parse_args()
    if args.content_only:
        if not args.runtime or args.tag is not None or args.journal is not None:
            p.error("--content-only requires just --runtime")
    elif not args.tag:
        p.error("--tag is required for Stable")
    elif args.preflight_only:
        if any(value is not None for value in (args.runtime, args.journal)):
            p.error("--preflight-only takes no candidate or journal arguments")
    elif any(value is None for value in (args.runtime, args.journal)):
        p.error("--runtime and --journal are required for promotion")
    try:
        if args.content_only:
            check_content_aliases(args.runtime)
            return 0
        if args.preflight_only:
            preflight_only(args.tag)
            print("Stable publication preflight: fresh")
            return 0
        record = validate(args.tag, args.runtime)
    except (ValueError, subprocess.TimeoutExpired, OSError) as exc:
        print("ERROR: promotion preflight: " + str(exc))
        return 1
    args.journal.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as stream:
            stream.write("mode=" + record["mode"] + "\n")
    print("Stable promotion preflight: " + record["mode"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
