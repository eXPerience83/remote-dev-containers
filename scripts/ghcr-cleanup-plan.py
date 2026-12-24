#!/usr/bin/env python3
"""GHCR inventory, bounded OCI review and explicitly approved root-only retirement."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from ghcr_lifecycle import (
    classify_lifecycle,
    parse_inventory_details,
    PR_CANDIDATE_TAG_RE,
    _inspect_package_manifests,
    write_plan_artifacts,
)
from ghcr_retirement import (
    apply_lifecycle_batch, quiet, verify_protected, wait_for_request_budget,
    OWNER, REPOSITORY, TEMP_REF,
)
import ghcr_runtime_graph as graph

PACKAGES = ("remote-dev-base", "remote-dev")
ALIASES = ("stable-amd64", "edge-amd64")
REVIEW_IDS = {1225196851, 1283530770, 1524228192, 1555723498}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
INDEX_TYPES = {
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
}


# Historical Runtime-only review identities from #269 comment 7635434253.
# #324 was retired in the separately accepted Chromium batch: absence check only.
RETIRED_ID = 1555723498
RETIRED_DIGEST = "sha256:bf5fdf052c86a90d2d08b3bbd3f674b1fb67d0a5ecef7a7fb8285e07c1b762d5"
HISTORICAL = {
    1225196851: (
        "sha256:a2cb3aab619fc6664b14ca30eac5e38d30d1f69c6c82d52ff874f2e6c14302d7",
        "candidate-pr-214-a4e33d43698f", (),
    ),
    1283530770: (
        "sha256:5543c2eeab56cd3ddbeb60cb8d9cc2a6fe7958a813cfbe321dd94cf90be6766d",
        "candidate-pr-235-ae245d9f9ec3", (),
    ),
    1524228192: (
        "sha256:242661ae152311b0c3b5e574b77d40ab7534f4c76e7701d73f782114001617dd",
        "candidate-pr-312-983078f8ed03", (
            "sha256:a38723bd290bb94b72720da78e55eb24e4a97b2dd0ef425ee4766a8a09c942e3",
            "sha256:60eb4c5dcd50b6ea3983c1727ae6968549aecb5f902d10ee00735c58986d88a3",
        ),
    ),
}
IMAGE_TYPES = {
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
}



# Operator-confirmed deployed image and preserved publication/rollback references
# from #468 receipt 7765085015 and #269 receipt 7762220635. Review before each
# future retirement; these do not establish an exhaustive or selected rollback.
PRESERVED_RUNTIME_PINS = {
    "sha256:a329a8ad96f2bdcb1411ebc8bbcdbd2479b4f69c9656a0d3acc96bec8009e5eb",
    "sha256:e8eae8a47844627f800c750bc0c5414e282d28d1f79de5dc485b43896b338e2f",
    "sha256:4c55be5e06a747102bc7dbb86596db460b8e2922639bebc72d0a0d8dc4f888c6",
    "sha256:b0969a9f8efdcae41378f18bf11f36f281fd556b56e99c69bd145c46141ad8f5",
    "sha256:d850210e5a1c3f61024e140d276a56f14a71f0dbafde2b113721f8b81316c1f5",
    "sha256:67452561324c12a00b708818432ab149c2e1ac6b6bd5109ce2da8919938e2839",
    "sha256:3d979b7066dc4696bf6f4250c4add48058f176e7c7b29fd149546f2b21aba18a",
    "sha256:3e714079d1a82468cbd3ffd31ba85374e1f47f76ba172b724073873249ffe8ab",
    "sha256:76f26c70293624f060c02fae4888b61bbe1786c9d6293dbcec65a2c6d891ab14",
    "sha256:ee4ad5c56621936a65210bd50a9979d701768c6f6c529d2dc6dc52d29d9b9e4e",
}

def require(condition, message):
    if not condition:
        raise ValueError(message)


def is_digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def parse_inventory(pages):
    require(isinstance(pages, list) and pages, "invalid inventory pages")
    records, ids, tags = {}, set(), {}
    for page in pages:
        require(isinstance(page, list) and len(page) <= 100, "invalid inventory page")
        for row in page:
            require(isinstance(row, dict), "invalid version record")
            version_id, digest = row.get("id"), row.get("name")
            metadata = row.get("metadata")
            container = metadata.get("container") if isinstance(metadata, dict) else None
            aliases = container.get("tags") if isinstance(container, dict) else None
            require(type(version_id) is int and version_id > 0 and is_digest(digest),
                    "invalid version identity")
            require(isinstance(aliases, list) and all(isinstance(t, str) and t for t in aliases),
                    "invalid version tags")
            require(version_id not in ids and digest not in records, "duplicate version identity")
            ids.add(version_id)
            records[digest] = (version_id, tuple(aliases))
            for tag in aliases:
                require(tag not in tags, "duplicate tag in inventory")
                tags[tag] = digest
    require(records, "empty inventory")
    return records, tags


def index_children(document):
    require(isinstance(document, dict) and document.get("schemaVersion") == 2
            and isinstance(document.get("mediaType"), str) and document.get("mediaType") in INDEX_TYPES, "expected an OCI/Docker index")
    manifests = document.get("manifests")
    require(isinstance(manifests, list) and manifests, "index has no descriptors")
    children = set()
    for descriptor in manifests:
        require(isinstance(descriptor, dict) and is_digest(descriptor.get("digest")),
                "invalid index descriptor")
        # Preserve every child, including attestations and nested indexes.
        children.add(descriptor["digest"])
    return children


def image_manifest(document):
    """Recognize a schema-2 image manifest, without reading its blobs."""
    return (isinstance(document, dict) and document.get("schemaVersion") == 2
            and isinstance(document.get("mediaType"), str)
            and document["mediaType"] in IMAGE_TYPES
            and isinstance(document.get("config"), dict)
            and is_digest(document["config"].get("digest"))
            and isinstance(document.get("layers"), list)
            and all(isinstance(layer, dict) and is_digest(layer.get("digest"))
                    for layer in document["layers"])
            and "subject" not in document and "artifactType" not in document)


def review_historical(records, sampled_children, inspect_manifest):
    """Verify exact historical Runtime roots only. Never authorize retirement."""
    by_id = {version_id: digest for digest, (version_id, _) in records.items()}
    review = {}
    for version_id, (expected, sole_tag, expected_children) in HISTORICAL.items():
        actual = by_id.get(version_id)
        if actual is None and expected not in records:
            reason = "not-in-active-inventory"
        elif actual != expected:
            reason = "identity-mismatch"
        elif records[actual][1] != (sole_tag,) or actual in sampled_children:
            reason = "tag-or-protected-reference"
        else:
            document = inspect_manifest(actual)
            if expected_children:
                try:
                    matched = index_children(document) == set(expected_children)
                except ValueError:
                    matched = False
            else:
                matched = image_manifest(document)
            reason = "identity-and-manifest-match" if matched else "manifest-mismatch"
        review[str(version_id)] = {"status": "HOLD", "reason": reason}
    review[str(RETIRED_ID)] = {
        "status": "HOLD",
        "reason": "retired-identity-not-in-active-inventory"
        if RETIRED_ID not in by_id and RETIRED_DIGEST not in records
        else "unexpected-retired-identity-present",
    }
    return review


def plan_package(pages, inspect_index, historical=False):
    records, tags = parse_inventory(pages)
    require(all(tag in tags for tag in ALIASES), "required stable-amd64/edge-amd64 alias missing")
    roots = {tags[tag] for tag in ALIASES}
    children = set()
    for root in sorted(roots):
        children.update(index_children(inspect_index(root)))
    protected = set(tags.values()) | (children & records.keys())
    # No complete reverse-reference/deployment graph or authorized allowlist yet.
    # Everything else stays on HOLD, even if untagged or historically reviewed.
    hold = records.keys() - protected
    summary = {
        "versions": len(records),
        "protected": len(protected),
        "hold": len(hold),
        "candidate": 0,
        "sampled_indexes": len(roots),
        "sampled_children": len(children),
        "children_not_listed": len(children - records.keys()),
        "historical_review_ids_present": sum(v[0] in REVIEW_IDS for v in records.values()),
    }
    if historical:
        summary["historical_review"] = review_historical(records, children, inspect_index)
    return summary


def read_json(argv, timeout, label):
    try:
        result = subprocess.run(argv, capture_output=True, check=True, timeout=timeout)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        # Do not log raw API responses, private tags/digests or CLI diagnostics.
        raise ValueError(f"{label} failed; no retirement candidates authorized") from None


def inventory(package):
    return read_json([
        "gh", "api", "--method", "GET", "--paginate", "--slurp",
        f"users/eXPerience83/packages/container/{package}/versions?per_page=100&state=active",
    ], 90, "inventory GET")


def _flatten_pages(pages):
    items = []
    if isinstance(pages, list):
        for page in pages:
            if isinstance(page, list):
                items.extend(page)
            elif isinstance(page, dict):
                items.append(page)
    return items


def fetch_releases():
    pages = read_json([
        "gh", "api", "--method", "GET", "--paginate", "--slurp",
        "repos/eXPerience83/remote-dev-containers/releases?per_page=100",
    ], 60, "releases GET")
    return _flatten_pages(pages)


def fetch_edge_runs():
    pages = read_json([
        "gh", "api", "--method", "GET", "--paginate", "--slurp",
        "repos/eXPerience83/remote-dev-containers/actions/workflows/publish-edge-amd64.yml/runs?branch=main&status=completed&per_page=100",
    ], 60, "edge runs GET")
    runs = []
    for page in pages if isinstance(pages, list) else []:
        if isinstance(page, dict) and isinstance(page.get("workflow_runs"), list):
            runs.extend(page["workflow_runs"])
    return runs


def fetch_open_prs():
    pages = read_json([
        "gh", "api", "--method", "GET", "--paginate", "--slurp",
        f"repos/{REPOSITORY}/pulls?state=open&per_page=100",
    ], 60, "open PR listing")
    require(isinstance(pages, list) and pages and all(isinstance(page, list) for page in pages),
            "invalid open PR listing")
    rows = _flatten_pages(pages)
    require(all(isinstance(row, dict) and type(row.get("number")) is int
                and row.get("state") == "open" for row in rows), "invalid open PR identity")
    return {row["number"]: row for row in rows}


def inspect_package_manifests(package, digests):
    repo = f"experience83/{package}"
    auth = graph.pull_token(repo=repo)
    results = {}
    pending = set(digests)
    with ThreadPoolExecutor(max_workers=graph.WORKERS) as pool:
        while pending:
            if len(results) + len(pending) > graph.MAX_MANIFESTS:
                raise ValueError("manifest scan exceeds bound")
            futures = {digest: pool.submit(graph.fetch_manifest_document, digest, auth, repo)
                       for digest in sorted(pending)}
            pending = set()
            for digest, future in futures.items():
                try:
                    doc = future.result()
                    results[digest] = doc
                    children, _ = graph.manifest_refs(doc)
                    pending.update(children - results.keys() - futures.keys())
                except ValueError as exc:
                    if str(exc).startswith("registry auth HTTP"):
                        raise
                    results[digest] = {"__error__": str(exc)}
    return results, auth


def fetch_referrers_for_package(package, digests, tags, auth):
    repo = f"experience83/{package}"
    states = {}
    with ThreadPoolExecutor(max_workers=graph.WORKERS) as pool:
        futures = {digest: pool.submit(graph.referrer_state, digest, tags, auth, repo=repo)
                   for digest in sorted(digests)}
        for digest, future in futures.items():
            try:
                states[digest] = future.result()
            except ValueError as exc:
                if str(exc).startswith("registry auth HTTP"):
                    raise
                states[digest] = "referrers-unverified"
    return states


def extra_pins():
    """Load owner-supplied digest pins without logging private Base metadata."""
    filename = os.environ.get("GHCR_EXTRA_PINS_FILE", "")
    if not filename:
        return {package: set() for package in PACKAGES}
    try:
        data = json.loads(Path(filename).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("extra pin file unavailable or invalid") from None
    if not isinstance(data, dict) or set(data) - set(PACKAGES):
        raise ValueError("invalid extra pin file")
    result = {}
    for package in PACKAGES:
        values = data.get(package, [])
        if not isinstance(values, list) or not all(is_digest(value) for value in values):
            raise ValueError("invalid extra pin file")
        result[package] = set(values)
    return result


def current_pr_is_closed(row):
    numbers = {int(match.group(1)) for tag in row.get("tags", ())
               if (match := PR_CANDIDATE_TAG_RE.fullmatch(tag))}
    return not numbers or not numbers.intersection(fetch_open_prs())


def run_lifecycle_plan(pages_by_pkg, revision="", now=None, include_evidence=False,
                       all_runtime_retained=False):
    inventories = {}
    tags_by_pkg = {}
    for package in PACKAGES:
        records, tags = parse_inventory_details(pages_by_pkg[package])
        inventories[package] = records
        tags_by_pkg[package] = tags

    releases = fetch_releases()
    edge_runs = fetch_edge_runs()
    builds = read_json(["gh", "api", "--method", "GET",
        f"repos/{REPOSITORY}/actions/workflows/build-amd64.yml/runs?branch=main&status=success&per_page=100"],
        30, "latest main build GET")
    runs = builds.get("workflow_runs") if isinstance(builds, dict) else None
    require(isinstance(runs, list) and runs and all(
        isinstance(run, dict) and re.fullmatch(r"[0-9a-f]{40}", run.get("head_sha", ""))
        for run in runs), "latest successful main build unavailable")
    latest_main_sha = next((run["head_sha"] for run in runs
                            if any(f'sha-{run["head_sha"]}' in tags
                                   for tags in tags_by_pkg.values())), None)
    prs = fetch_open_prs()

    manifests = {}
    referrers = {}
    graph_complete = {}
    for package in PACKAGES:
        pkg_manifests, auth = inspect_package_manifests(package, inventories[package].keys())
        manifests[package] = pkg_manifests
        graph_complete[package] = not any(
            isinstance(doc, dict) and "__error__" in doc for doc in pkg_manifests.values()
        )
        referrers[package] = fetch_referrers_for_package(
            package, inventories[package].keys(), tags_by_pkg[package], auth
        )

    additional_pins = extra_pins()
    for package in PACKAGES:
        if not additional_pins[package] <= inventories[package].keys():
            raise ValueError("extra pin missing from inventory")
    plan = classify_lifecycle(
        inventories=inventories,
        manifests=manifests,
        referrers=referrers,
        graph_complete=graph_complete,
        releases=releases,
        edge_runs=edge_runs,
        prs=prs,
        pins=PRESERVED_RUNTIME_PINS | additional_pins["remote-dev"],
        base_pins=additional_pins["remote-dev-base"],
        all_runtime_retained=all_runtime_retained,
        latest_main_sha=latest_main_sha,
        now=now or datetime.now(timezone.utc),
        revision=revision,
    )
    if include_evidence:
        return plan, inventories, manifests, referrers, tags_by_pkg
    return plan, inventories


def lifecycle_request(method, version_id, package="remote-dev"):
    """Issue a package version request; never retry an uncertain DELETE."""
    if package not in PACKAGES or method not in {"GET", "DELETE"} or type(version_id) is not int or version_id <= 0:
        raise ValueError("invalid lifecycle operation")
    try:
        proc = subprocess.run(["gh", "api", "--hostname", "github.com", "--method", method,
                               "--include", f"users/eXPerience83/packages/container/{package}/versions/{version_id}"],
                              capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("package request outcome unknown; stop without retry") from None
    status = re.match(rb"HTTP/\S+\s+([0-9]{3})(?:\s|$)", proc.stdout)
    if status is None:
        raise ValueError("package HTTP status unavailable; stop without retry")
    code = int(status.group(1))
    if not ((proc.returncode == 0 and code in {200, 204}) or (proc.returncode != 0 and code == 404)):
        raise ValueError(f"package request rejected ({code}); stop without retry")
    return code


WRITERS = {
    "publish-edge-amd64.yml", "release-stable-amd64.yml", "publish-amd64.yml",
    "publish-pr-candidate-worker-amd64.yml", "publish-pr-candidate-amd64.yml",
}
EXPECTED_MAIN = "580471fa0d72fe798923e777a9a6a8a27aa7bbde"


class BatchDeadline(Exception):
    pass


def main():
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
            and os.environ.get("GITHUB_REF") == TEMP_REF
            and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and os.environ.get("GITHUB_ACTOR") == OWNER
            and os.environ.get("GHCR_TRIGGERING_ACTOR") == OWNER
            and os.environ.get("GITHUB_RUN_ATTEMPT") == "1", "untrusted dispatch")
    revision = os.environ["GITHUB_SHA"]
    run_id = int(os.environ["GITHUB_RUN_ID"])
    deadline = time.monotonic() + 4.5 * 3600

    def check_quiet():
        quiet(read_json, revision, run_id)
        main_ref = read_json(["gh", "api", f"repos/{REPOSITORY}/git/ref/heads/main"], 30, "main GET")
        require(main_ref.get("object", {}).get("sha") == EXPECTED_MAIN, "main changed; stop")
        pages = read_json(["gh", "api", "--paginate", "--slurp",
                          f"repos/{REPOSITORY}/actions/workflows?per_page=100"], 60, "writers GET")
        writers = {Path(row["path"]).name: row["state"] for page in pages for row in page["workflows"]}
        require(all(writers.get(writer) == "disabled_manually" for writer in WRITERS),
                "publisher reactivated; stop")

    def fresh():
        return {pkg: parse_inventory_details(inventory(pkg))[0] for pkg in PACKAGES}

    def wait_budget(current):
        def bounded_sleep(delay):
            if time.monotonic() + delay >= deadline:
                raise BatchDeadline
            time.sleep(delay)
        if time.monotonic() >= deadline:
            raise BatchDeadline
        wait_for_request_budget(read_json, current, sleep=bounded_sleep)

    check_quiet()
    extra = extra_pins()
    runtime_pins = PRESERVED_RUNTIME_PINS | extra["remote-dev"]
    runtime_auth = graph.pull_token()
    base_repo = "experience83/remote-dev-base"
    base_auth = graph.pull_token(repo=base_repo) if extra["remote-dev-base"] else None

    def check_pins():
        require(extra_pins() == extra, "extra pins changed during retirement")
        verify_protected(runtime_pins, lambda digest: graph.fetch_manifest(digest, runtime_auth))
        if base_auth:
            verify_protected(extra["remote-dev-base"],
                             lambda digest: graph.fetch_manifest(digest, base_auth, repo=base_repo))

    cutoff = datetime.now(timezone.utc)
    for package in ("remote-dev", "remote-dev-base"):
        check_quiet()
        pages = {pkg: inventory(pkg) for pkg in PACKAGES}
        plan, inventories, manifests, referrers, tags = run_lifecycle_plan(
            pages, revision=revision, now=cutoff, include_evidence=True,
            all_runtime_retained=package == "remote-dev-base")
        require(runtime_pins <= inventories["remote-dev"].keys(), "recorded Runtime pin missing")
        print("Initial " + json.dumps({package: plan["summary"][package]}), flush=True)
        print(f"Plan SHA256 {package}: {plan['plan_sha256']}", flush=True)
        pkg_graph = _inspect_package_manifests(inventories[package], manifests[package])
        selected = [row["version_id"] for row in plan["candidates"] if row["package"] == package]
        repo = f"experience83/{package}"
        auth = graph.pull_token(repo=repo)

        def check_referrers(digest):
            return graph.referrer_state(digest, tags[package], auth, repo=repo) == referrers[package].get(digest)

        verified = 0

        def request(method, vid):
            return lifecycle_request(method, vid, package)

        def registry_absent(digest):
            nonlocal verified
            if graph.get(f"/v2/{repo}/manifests/{digest}", auth, graph.ACCEPT, repo=repo)[0] != 404:
                return False
            verified += 1
            print(f"Verified absent {package}: {verified}", flush=True)
            return True

        def check_identity(vid):
            version = read_json(["gh", "api", "--method", "GET",
                                 f"users/{OWNER}/packages/container/{package}/versions/{vid}"],
                                30, "version identity GET")
            records, _ = parse_inventory_details([[version]])
            record = records.get(version.get("name"))
            require(version.get("id") == vid and record is not None, "version identity changed")
            return version["name"], record

        def refresh_budget(current):
            nonlocal runtime_auth, base_auth, auth
            wait_budget(current)
            runtime_auth = graph.pull_token()
            base_auth = graph.pull_token(repo=base_repo) if extra["remote-dev-base"] else None
            auth = runtime_auth if package == "remote-dev" else (
                base_auth or graph.pull_token(repo=base_repo))

        if selected:
            result = apply_lifecycle_batch(plan, plan["plan_sha256"], selected, inventories,
                                           pkg_graph, fresh, check_quiet, check_pins, check_referrers,
                                           request, registry_absent, package=package,
                                           check_candidate=current_pr_is_closed, wait_budget=refresh_budget,
                                           check_identity=check_identity, batch_size=10)
            print(f"{package}: retired={result['deleted']} skipped={result['skipped']}", flush=True)
        check_quiet()
        check_pins()

    pages = {pkg: inventory(pkg) for pkg in PACKAGES}
    plan, _ = run_lifecycle_plan(pages, revision=revision, now=cutoff, all_runtime_retained=True)
    check_quiet()
    check_pins()
    print("Final " + json.dumps(plan["summary"]), flush=True)
    print("GHCR_MAINTENANCE_COMPLETE", flush=True)


if __name__ == "__main__":
    try:
        main()
    except BatchDeadline:
        print("GHCR_MAINTENANCE_CONTINUE", flush=True)
    except ValueError as exc:
        print(f"GHCR maintenance stopped: {exc}", file=sys.stderr)
        sys.exit(1)
