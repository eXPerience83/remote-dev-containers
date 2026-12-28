#!/usr/bin/env python3
"""GHCR inventory, bounded OCI review and explicitly approved root-only retirement."""

import argparse
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from ghcr_lifecycle import (
    classify_lifecycle,
    CURRENT,
    CHANNEL_REVIEW,
    REMOTE_PROPOSAL,
    parse_inventory_details,
    PR_CANDIDATE_TAG_RE,
    _inspect_package_manifests,
    write_plan_artifacts,
)
from ghcr_retirement import (
    MAIN_SHA, check_live_refs, check_window,
    apply_lifecycle_batch, owner_context, quiet, verify_preview, verify_protected, wait_for_request_budget,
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



# The original manual workflow keeps its six fixed references until reconciled.
# #269 receipts 7647679860 and 7802014576 are publication evidence only.
# Channel review and weekly simulation resolve their own roots from the inventory.
PRESERVED_RUNTIME_PINS = {
    "sha256:a329a8ad96f2bdcb1411ebc8bbcdbd2479b4f69c9656a0d3acc96bec8009e5eb",
    "sha256:e8eae8a47844627f800c750bc0c5414e282d28d1f79de5dc485b43896b338e2f",
    "sha256:4c55be5e06a747102bc7dbb86596db460b8e2922639bebc72d0a0d8dc4f888c6",
    "sha256:b0969a9f8efdcae41378f18bf11f36f281fd556b56e99c69bd145c46141ad8f5",
    "sha256:d850210e5a1c3f61024e140d276a56f14a71f0dbafde2b113721f8b81316c1f5",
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
    require(isinstance(pages, list) and pages and all(
        isinstance(page, dict) and isinstance(page.get("workflow_runs"), list) for page in pages),
        "invalid Edge publication history")
    runs = [run for page in pages for run in page["workflow_runs"]]
    require(len(runs) < 1000 and all(page.get("total_count") == len(runs) for page in pages)
            and len({run["id"] for run in runs}) == len(runs)
            and all(run.get("status") == "completed" and run.get("head_branch") == "main"
                    and run.get("path", "").split("@")[0] == ".github/workflows/publish-edge-amd64.yml"
                    and re.fullmatch(r"[a-f0-9]{40}", run.get("head_sha", "")) and run.get("created_at")
                    for run in runs), "incomplete or inconsistent Edge publication history")
    return runs


def fetch_open_prs():
    pages = read_json([
        "gh", "api", "--method", "GET", "--paginate", "--slurp",
        "repos/eXPerience83/remote-dev-containers/pulls?state=open&per_page=100",
    ], 60, "open PR listing")
    require(isinstance(pages, list) and pages and all(isinstance(page, list) for page in pages),
            "invalid open PR listing")
    rows = _flatten_pages(pages)
    require(all(isinstance(row, dict) and type(row.get("number")) is int
                and row.get("state") == "open" for row in rows), "invalid open PR identity")
    prs = {row["number"]: row for row in rows}
    require(len(prs) == len(rows), "open PR listing changed")
    return prs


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
    if not numbers:
        return True
    try:
        return not numbers.intersection(fetch_open_prs())
    except ValueError:
        return False


def select_lifecycle_candidates(plan, package, approved_base):
    return [row["version_id"] for row in plan["candidates"]
            if row["package"] == package and (package != "remote-dev-base"
                or (row["version_id"], row["digest"]) in approved_base)]


def latest_published_main(tags_by_pkg):
    """Stop at the newest successful main build with a published SHA tag."""
    published = {tag[4:] for tags in tags_by_pkg.values() for tag in tags
                 if re.fullmatch(r"sha-[0-9a-f]{40}", tag)}
    if not published:
        return None
    endpoint = ("repos/eXPerience83/remote-dev-containers/actions/workflows/"
                "build-amd64.yml/runs?branch=main&status=success&per_page=100")
    seen = set()
    total = None
    # GitHub limits filtered workflow-run listings to 1,000 results.
    for page in range(1, 11):
        data = read_json(["gh", "api", "--method", "GET", f"{endpoint}&page={page}"],
                         30, "latest main build GET")
        require(isinstance(data, dict) and type(data.get("total_count")) is int
                and isinstance(data.get("workflow_runs"), list), "invalid main build listing")
        if total is None:
            total = data["total_count"]
        runs = data["workflow_runs"]
        require(data["total_count"] == total and len(runs) <= 100
                and len(seen) + len(runs) <= total, "main build listing changed")
        for run in runs:
            require(isinstance(run, dict) and type(run.get("id")) is int
                    and run["id"] not in seen and isinstance(run.get("head_sha"), str)
                    and re.fullmatch(r"[0-9a-f]{40}", run["head_sha"]), "invalid main build identity")
            seen.add(run["id"])
            if run["head_sha"] in published:
                return run["head_sha"]
        if len(seen) == total and total < 1000:
            return None
        require(len(runs) == 100, "incomplete main build listing")
    raise ValueError("main build history truncated before a published image was found")


def confirmed_missing_subjects(package, records, docs, auth):
    """Only a direct manifest 404 proves that a subject outside the inventory is absent."""
    repo = "experience83/" + package
    subjects = {graph.manifest_details(doc)["subject"] for doc in docs.values() if "__error__" not in doc}
    absent = set()
    for subject in sorted(subjects - records.keys() - {None}):
        require(graph.is_digest(subject), "invalid subject")
        try:
            status, _, _ = graph.get(f"/v2/{repo}/manifests/{subject}", auth, graph.ACCEPT, repo=repo)
        except ValueError as exc:
            if str(exc).startswith("registry auth HTTP"):
                raise
            continue
        if status == 404:
            absent.add(subject)
    return absent


def run_lifecycle_plan(pages_by_pkg, revision="", now=None, include_evidence=False,
                       all_runtime_retained=False, simulation=False, *, channel_review=False):
    inventories = {}
    tags_by_pkg = {}
    for package in PACKAGES:
        records, tags = parse_inventory_details(pages_by_pkg[package])
        inventories[package] = records
        tags_by_pkg[package] = tags

    require(not (simulation and channel_review), "Choose only one review mode")
    additional_pins = extra_pins()
    if channel_review:
        require(not any(additional_pins.values()), "Channel review does not accept external pins")
    elif not simulation:
        require(PRESERVED_RUNTIME_PINS <= inventories["remote-dev"].keys(),
                "recorded Runtime pin missing; reconcile references before planning")
    for package in PACKAGES:
        require(additional_pins[package] <= inventories[package].keys(), "extra pin missing from inventory")
    releases = fetch_releases()
    edge_runs = fetch_edge_runs()
    latest_main_sha = None if channel_review else latest_published_main(tags_by_pkg)
    prs = fetch_open_prs()
    if channel_review or simulation:
        for tag in sorted(set().union(*tags_by_pkg.values())):
            match = PR_CANDIDATE_TAG_RE.fullmatch(tag)
            if match and int(match[1]) not in prs:
                try:
                    pr = read_json(["gh", "api", "--method", "GET",
                                    f"repos/eXPerience83/remote-dev-containers/pulls/{match[1]}"], 30, "PR GET")
                except ValueError:
                    continue
                if pr.get("number") == int(match[1]) and pr.get("state") == "closed" and pr.get("closed_at"):
                    prs[pr["number"]] = pr

    manifests = {}
    referrers = {}
    graph_complete = {}
    missing_subjects = {}
    for package in PACKAGES:
        pkg_manifests, auth = inspect_package_manifests(package, inventories[package].keys())
        manifests[package] = pkg_manifests
        graph_complete[package] = not any(
            isinstance(doc, dict) and "__error__" in doc for doc in pkg_manifests.values()
        )
        referrers[package] = fetch_referrers_for_package(
            package, inventories[package].keys(), tags_by_pkg[package], auth
        )
        if simulation or channel_review:
            missing_subjects[package] = confirmed_missing_subjects(
                package, inventories[package], pkg_manifests, auth)

    plan = classify_lifecycle(
        inventories=inventories,
        manifests=manifests,
        referrers=referrers,
        graph_complete=graph_complete,
        releases=releases,
        edge_runs=edge_runs,
        prs=prs,
        pins=additional_pins["remote-dev"] | (set() if simulation or channel_review else PRESERVED_RUNTIME_PINS),
        base_pins=additional_pins["remote-dev-base"],
        all_runtime_retained=all_runtime_retained,
        latest_main_sha=latest_main_sha,
        now=now or datetime.now(timezone.utc),
        revision=revision,
        policy=CHANNEL_REVIEW if channel_review else REMOTE_PROPOSAL if simulation else CURRENT,
        missing_subjects=missing_subjects,
    )
    if include_evidence:
        return plan, inventories, manifests, referrers, tags_by_pkg
    return plan, inventories


def maintenance_plan(pages, revision, *, all_runtime_retained=False):
    """Commit this manual operation to the exact channel selection and both revisions."""
    require(re.fullmatch(r"[a-f0-9]{40}", revision), "Exact maintenance revision required")
    plan, inventories, manifests, referrers, tags = run_lifecycle_plan(
        pages, revision=revision, include_evidence=True, channel_review=True,
        all_runtime_retained=all_runtime_retained)
    require(plan["simulation_only"] and plan["revision"] == revision and not plan["base_retirement_scope"]
            and plan["retention_policy"] == {"grace_hours": None, "edge_count": 2}
            and all(s["graph_complete"] for s in plan["summary"].values()), "Incomplete channel evidence")
    plan.pop("simulation_only")
    plan.pop("hypothetical_external_confirmation")
    plan["retention_policy"].update(mode="one-off-channels", main=MAIN_SHA, decision=8157888013)
    plan["base_retirement_scope"] = sorted(
        ({"version_id": row["version_id"], "digest": row["digest"]}
         for row in plan["candidates"] if row["package"] == "remote-dev-base"),
        key=lambda row: row["version_id"])
    payload = {k: v for k, v in plan.items() if k != "generated_at"}
    plan["plan_sha256"] = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return plan, inventories, manifests, referrers, tags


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-reference-review", action="store_true",
                        help="also review Runtime graph, Base dependencies and lifecycle policy (read-only)")
    parser.add_argument("--evidence-revision", default="", help="revision for a matching local read-only plan")
    parser.add_argument("--output-dir", default="",
                        help="optional directory to write retirement-plan.json and CSV exports")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--weekly-simulation", action="store_true")
    mode.add_argument("--channel-review", action="store_true", help="One-off read-only channel selection")
    mode.add_argument("--maintenance-evidence", action="store_true",
                      help="Privately reproduce the exact manual preview, read-only")
    mode.add_argument("--retirement-preview", action="store_true")
    mode.add_argument("--retirement-apply", action="store_true")
    args = parser.parse_args()
    retirement = args.retirement_preview or args.retirement_apply
    if args.maintenance_evidence:
        if not (args.runtime_reference_review and args.evidence_revision and args.output_dir):
            parser.error("maintenance evidence requires full review, exact revision and private output")
        os.umask(0o077)
        out = Path(args.output_dir)
        if out.exists() or out.is_symlink():
            parser.error("use a new private output directory")
    if (args.weekly_simulation or args.channel_review) and not (args.runtime_reference_review and args.evidence_revision):
        parser.error("read-only simulation requires a full review and an exact local revision")
    revision = ""
    if args.evidence_revision:
        if retirement or not re.fullmatch(r"[0-9a-f]{40}", args.evidence_revision):
            parser.error("evidence revision is valid only for a read-only diagnostic")
        actual = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        if actual != args.evidence_revision:
            parser.error("evidence revision does not match local checkout")
        revision = actual
    if retirement:
        if not args.runtime_reference_review:
            parser.error("retirement requires full Runtime reference review")
        try:
            revision = owner_context(os.environ, args.retirement_apply)
        except ValueError as exc:
            print(f"retirement: {exc}", file=sys.stderr)
            return 1
    pages_by_pkg = {}
    for package in PACKAGES:
        print(f"{package}: collecting active version metadata", flush=True)
        try:
            pages = inventory(package)
            pages_by_pkg[package] = pages
            if not args.runtime_reference_review:
                summary = plan_package(pages, lambda digest, pkg=package: read_json([
                    "docker", "buildx", "imagetools", "inspect",
                    f"ghcr.io/experience83/{pkg}@{digest}", "--raw",
                ], 30, "immutable manifest inspection"), historical=package == "remote-dev")
                print(f"{package}: {json.dumps(summary, sort_keys=True)}", flush=True)
        except ValueError as exc:
            print(f"{package}: {exc}", file=sys.stderr)
            return 1

    if args.runtime_reference_review:
        try:
            if args.maintenance_evidence:
                quiet(read_json, revision, 0)
            elif retirement:
                run_id = os.environ.get("GITHUB_RUN_ID", "")
                if not run_id.isdigit():
                    raise ValueError("invalid run identity")
                quiet(read_json, revision, int(run_id))
            if args.retirement_apply:
                check_window(read_json)
                plan, inventories, manifests, referrers, tags = maintenance_plan(pages_by_pkg, revision)
                verify_preview(read_json, revision, os.environ["GHCR_APPROVED_PLAN"],
                               os.environ.get("GHCR_PREVIEW_RUN", ""), run_id, lifecycle=True)
                if plan["plan_sha256"] != os.environ["GHCR_APPROVED_PLAN"]:
                    raise ValueError("inventory or plan changed since preview")
                approved_base_receipts = {
                    (row["version_id"], row["digest"]): position
                    for position, row in enumerate(plan["base_retirement_scope"], start=1)
                }
                approved_base = set(approved_base_receipts)
                extra = extra_pins()
                fresh = lambda: {pkg: parse_inventory_details(inventory(pkg))[0] for pkg in PACKAGES}
                def check_quiet():
                    check_window(read_json)
                    quiet(read_json, revision, int(run_id), check_refs=check_live_refs)
                runtime_auth = graph.pull_token()
                base_repo = "experience83/remote-dev-base"
                base_auth = graph.pull_token(repo=base_repo)
                pinned_rows = {(row["package"], row["digest"]) for row in plan["protected"]}
                if any((pkg, digest) not in pinned_rows for pkg in PACKAGES for digest in extra[pkg]):
                    raise ValueError("extra pins changed during planning")
                protected_runtime = {digest for pkg, digest in pinned_rows if pkg == "remote-dev"}
                protected_base = {digest for pkg, digest in pinned_rows if pkg == "remote-dev-base"}

                def check_pins():
                    if extra_pins() != extra:
                        raise ValueError("extra pins changed during retirement")
                    verify_protected(protected_runtime, lambda digest: graph.fetch_manifest(digest, runtime_auth))
                    verify_protected(protected_base,
                        lambda digest: graph.fetch_manifest(digest, base_auth, repo=base_repo))

                def wait_budget(current):
                    nonlocal runtime_auth, base_auth, auth
                    if wait_for_request_budget(read_json, current):
                        runtime_auth = graph.pull_token()
                        base_auth = graph.pull_token(repo=base_repo)
                        auth = graph.pull_token(repo=repo)
                for package in ("remote-dev", "remote-dev-base"):
                    if package == "remote-dev-base":
                        wait_budget(inventories)
                        check_quiet()
                        pages_by_pkg = {pkg: inventory(pkg) for pkg in PACKAGES}
                        plan, inventories, manifests, referrers, tags = maintenance_plan(
                            pages_by_pkg, revision, all_runtime_retained=True)
                        protected_base.update(row["digest"] for row in plan["protected"]
                                              if row["package"] == "remote-dev-base")
                    pkg_graph = _inspect_package_manifests(inventories[package], manifests[package])
                    selected = select_lifecycle_candidates(plan, package, approved_base)
                    repo = f"experience83/{package}"
                    auth = graph.pull_token(repo=repo)

                    def check_referrers(digest):
                        state = graph.referrer_state(digest, tags[package], auth, repo=repo)
                        return state == referrers[package].get(digest)

                    def check_identity(vid):
                        version = read_json(["gh", "api", "--method", "GET",
                                             f"users/eXPerience83/packages/container/{package}/versions/{vid}"],
                                            30, "version identity GET")
                        records, _ = parse_inventory_details([[version]])
                        return version["name"], records[version["name"]]

                    def report(phase, row):
                        if package == "remote-dev-base":
                            position = approved_base_receipts[(row["version_id"], row["digest"])]
                            identity = f"private preview Base scope row {position}"
                        else:
                            identity = f"version {row['version_id']}"
                        print(f"{package}: {identity} {phase}", flush=True)

                    result = apply_lifecycle_batch(plan, plan["plan_sha256"], selected, inventories,
                                          pkg_graph, fresh, check_quiet, check_pins, check_referrers,
                                          lambda method, vid: lifecycle_request(method, vid, package),
                                          lambda digest: graph.get(
                                              f"/v2/{repo}/manifests/{digest}", auth, graph.ACCEPT,
                                              repo=repo)[0] == 404, package=package,
                                          check_candidate=current_pr_is_closed,
                                          wait_budget=wait_budget, report=report,
                                          check_identity=check_identity, batch_size=10)
                    print(f"{package}: retired={result['deleted']} skipped={result['skipped']}", flush=True)
                check_quiet()
                final = {pkg: inventory(pkg) for pkg in PACKAGES}
                verified, *_ = maintenance_plan(final, revision, all_runtime_retained=True)
                check_pins()
                check_quiet()
                print("Verified final inventory: " + json.dumps(verified["summary"]), flush=True)
                return 0
            if args.weekly_simulation or args.channel_review:
                plan, inventories = run_lifecycle_plan(pages_by_pkg, revision=revision,
                                                      simulation=args.weekly_simulation, channel_review=args.channel_review,
                                                      all_runtime_retained=args.weekly_simulation)
                require(plan["simulation_only"] and "plan_sha256" not in plan
                        and not plan["base_retirement_scope"], "unexpected retirement scope")
                for package in PACKAGES:
                    fresh_records, _ = parse_inventory_details(inventory(package))
                    require(fresh_records == inventories[package], "inventory changed during simulation")
                    require(plan["summary"][package]["graph_complete"], "incomplete graph")
                runtime = plan["summary"]["remote-dev"]
                if args.channel_review and args.output_dir:
                    write_plan_artifacts(plan, args.output_dir)
                print("Runtime", {k: runtime[k] for k in ("versions", "protected", "candidate", "hold")})
                return 0
            if args.retirement_preview or args.maintenance_evidence:
                plan, inventories, *_ = maintenance_plan(pages_by_pkg, revision)
            else:
                plan, inventories = run_lifecycle_plan(pages_by_pkg, revision=revision)
            if args.output_dir:
                write_plan_artifacts(plan, args.output_dir)
                public_summary = {"schema": 1, "revision": revision, "summary": plan["summary"],
                                  "plan_sha256": plan["plan_sha256"]}
                Path(args.output_dir, "public-summary.json").write_text(
                    json.dumps(public_summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
                )
            for package in PACKAGES:
                print(f"{package}: {json.dumps(plan['summary'][package], sort_keys=True)}", flush=True)
            print("GHCR_LIFECYCLE_PLAN_SHA256=" + plan["plan_sha256"], flush=True)
            if args.retirement_preview or args.maintenance_evidence:
                for package in PACKAGES:
                    fresh_records, _ = parse_inventory_details(inventory(package))
                    if fresh_records != inventories[package]:
                        raise ValueError("inventory changed during preview; stop")
                quiet(read_json, revision, 0 if args.maintenance_evidence else int(run_id))
                print("Preview hash is evidence only; separate owner authorization is required.", flush=True)
                print("Preview only: owner must review the exact channels, candidates, holds and writer exclusion.", flush=True)
        except ValueError as exc:
            print(f"Lifecycle review stopped: {exc}", file=sys.stderr)
            return 1

    if not args.retirement_apply:
        print("Read-only evidence; no deletion performed or authorization granted.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
