#!/usr/bin/env python3
"""Read-only checks for a Beta candidate from reviewed main."""

import argparse
import importlib
import os
import json
import subprocess
from pathlib import Path
import re
import sys

stable = importlib.import_module("stable-release-policy")
registry = importlib.import_module("guard-stable-promotion")
BETA_VERSION = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-beta\.([1-9][0-9]*)")


def version_parts(tag):
    match = BETA_VERSION.fullmatch(tag)
    registry.demand(len(tag) <= 128 and match is not None, "Expected vMAJOR.MINOR.PATCH-beta.N")
    return tuple(map(int, match.groups()))


def identity(number, versions):
    registry.demand(re.fullmatch(r"[1-9][0-9]*", number), "Beta number must be a positive decimal integer")
    pins = [line for line in versions.splitlines() if re.match(r"^\s*(?:export\s+)?BASE_VERSION\b", line)]
    registry.demand(len(pins) == 1 and pins[0].startswith("BASE_VERSION="),
                    "Expected a unique literal BASE_VERSION")
    tag = f"v{pins[0].removeprefix('BASE_VERSION=')}-beta.{number}"
    version_parts(tag)
    return tag


def verify_ci(sha):
    required = {key: value for key, value in stable.REQUIRED_WORKFLOWS.items() if key != stable.EDGE_WORKFLOW}
    required[446004506] = (".github/workflows/workflow-security.yml", {"push"}, {"zizmor"})

    def latest():
        return stable.validate_runs(stable.api(f"actions/runs?head_sha={sha}&per_page=100", paginate=True),
                                    sha, required)

    runs = latest()
    for workflow, run in runs.items():
        jobs = stable.api(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100",
                          paginate=True)
        stable.validate_jobs(jobs, workflow, required)
    fresh = latest()
    registry.demand(all((run["id"], run["run_attempt"]) == (fresh[key]["id"], fresh[key]["run_attempt"])
                        for key, run in runs.items()), "Required Beta CI changed during verification")


def published_versions():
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
            raise ValueError("GHCR Beta inventory unavailable or invalid") from None
        registry.demand(isinstance(rows, list) and len(rows) <= 100, "Invalid GHCR inventory page")
        if not rows:
            registry.demand(bool(ids), "Empty GHCR package inventory")
            betas = [version_parts(tag) for tag in tags if BETA_VERSION.fullmatch(tag)]
            releases = [tuple(map(int, match.groups())) for tag in tags
                        if (match := registry.VERSION.fullmatch(tag))]
            return betas, releases
        registry.demand(previous_size is None or previous_size == 100,
                        "Incomplete GHCR inventory pagination")
        previous_size = len(rows)
        for row in rows:
            registry.demand(isinstance(row, dict), "Invalid GHCR inventory record")
            identifier, digest = row.get("id"), row.get("name")
            metadata = row.get("metadata")
            container = metadata.get("container") if isinstance(metadata, dict) else None
            names = container.get("tags") if isinstance(container, dict) else None
            registry.demand(type(identifier) is int and identifier > 0 and identifier not in ids
                            and isinstance(digest, str) and registry.DIGEST.fullmatch(digest)
                            and digest not in digests and isinstance(names, list)
                            and all(isinstance(name, str) and name for name in names),
                            "Invalid or repeated GHCR inventory record")
            registry.demand(len(names) == len(set(names)) and not tags.intersection(names),
                            "Duplicate GHCR inventory tag")
            ids.add(identifier)
            digests.add(digest)
            tags.update(names)
    raise ValueError("GHCR inventory exceeded pagination limit")


def guard(tag):
    candidate = version_parts(tag)
    registry.demand(registry.read_tag("remote-dev", tag) is None, "The immutable Beta tag already exists")
    published, releases = published_versions()
    registry.demand(not releases or max(releases) < candidate[:3],
                    "Beta base version must exceed the latest published Stable version")
    registry.demand(not published or max(published) < candidate,
                    "Beta promotion must advance the prerelease version")
    beta = registry.read_tag("remote-dev", "beta")
    registry.demand(beta == registry.read_tag("remote-dev", "beta-amd64"), "Existing Beta aliases disagree")
    if beta is not None:
        current = registry.image_release(f"ghcr.io/experience83/remote-dev@{beta}", BETA_VERSION, channel="beta")
        registry.demand(version_parts(current) < candidate, "Beta promotion must advance the prerelease version")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "guard"))
    parser.add_argument("value", help="Beta number for preflight, exact Beta tag for guard")
    args = parser.parse_args()
    if args.mode == "guard":
        guard(args.value)
    else:
        tag = identity(args.value, Path("versions.env").read_text())
        verify_ci(os.environ["GITHUB_SHA"])
        print(tag)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as error:
        sys.exit(f"Beta publication blocked: {error}")
