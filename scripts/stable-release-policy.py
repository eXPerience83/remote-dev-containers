#!/usr/bin/env python3
"""Identity and finalization gates for the owner-dispatched Stable publisher (#380)."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from urllib.parse import quote

REPOSITORY = "experience83/remote-dev-containers"
OWNER_ID = "16572400"
SHA = r"[0-9a-f]{40}"
DIGEST = r"sha256:[0-9a-f]{64}"
EDGE_WORKFLOW = 318911668
VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"


class ReleasePolicyError(ValueError):
    """The requested release identity is not authorized."""


def validate_release_ref(ref, selected):
    """Optional explicit ref must identify the already trusted current-main commit."""
    if not ref:
        return
    if re.fullmatch(r"[0-9a-fA-F]{40}", ref):
        resolved = ref.lower()
    else:
        # Accept ordinary branch/tag names, including explicit namespaces.
        # Do not interpret revision expressions or arbitrary API paths.
        if ref.startswith("refs/") and not ref.startswith(("refs/heads/", "refs/tags/")):
            raise ReleasePolicyError("Unsupported release_ref namespace")
        if re.fullmatch(r"[0-9a-fA-F]{4,39}", ref):
            raise ReleasePolicyError("Use a full commit SHA for release_ref")
        name = ref.removeprefix("refs/heads/").removeprefix("refs/tags/")
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", name):
            raise ReleasePolicyError("Invalid release_ref")
        if subprocess.run(["git", "check-ref-format", "refs/heads/" + name],
                          capture_output=True, timeout=15).returncode != 0:
            raise ReleasePolicyError("Invalid release_ref")
        resolved = api("commits/" + quote(ref, safe="")).get("sha")
    if resolved != selected:
        raise ReleasePolicyError("release_ref must resolve to the current reviewed main commit")


def validate_dispatch(env, versions, current_main, checkout_sha):
    """Require a fresh owner dispatch of the exact current reviewed main SHA."""
    if env.get("GITHUB_REPOSITORY", "").lower() != REPOSITORY:
        raise ReleasePolicyError("Unexpected repository")
    if env.get("GITHUB_EVENT_NAME") != "workflow_dispatch" or env.get("GITHUB_REF") != "refs/heads/main":
        raise ReleasePolicyError("Stable requires a manual dispatch from main")
    if env.get("GITHUB_ACTOR_ID") != OWNER_ID or env.get("GITHUB_RUN_ATTEMPT") != "1":
        raise ReleasePolicyError("Stable requires a fresh owner dispatch; reruns are forbidden")
    if env.get("DRY_RUN") not in {"true", "false"}:
        raise ReleasePolicyError("dry_run must be an explicit boolean")
    selected = env.get("RELEASE_SHA", "")
    if not re.fullmatch(SHA, selected):
        raise ReleasePolicyError("Expected the full lowercase reviewed commit SHA")
    if any(sha != selected for sha in (
        env.get("GITHUB_SHA"), env.get("GITHUB_WORKFLOW_SHA"), current_main, checkout_sha
    )):
        raise ReleasePolicyError("Reviewed SHA, workflow, checkout and current main must agree")
    tag = env.get("RELEASE_TAG", "")
    if not re.fullmatch("v" + VERSION, tag):
        raise ReleasePolicyError("Expected exact vMAJOR.MINOR.PATCH")
    pins = [line for line in versions.splitlines() if re.match(r"^\s*(?:export\s+)?BASE_VERSION\b", line)]
    if pins != ["BASE_VERSION=" + tag[1:]]:
        raise ReleasePolicyError("Tag must match one canonical literal BASE_VERSION pin")
    return tag, selected


# Use the exact repository workflow identities, not human-editable check names.
# Gitleaks is a required PR check; on main the post-merge gates are these three.
REQUIRED_WORKFLOWS = {
    318438490: (".github/workflows/build-amd64.yml", {"push", "workflow_dispatch"}, {"build"}),
    318911668: (".github/workflows/publish-edge-amd64.yml", {"workflow_dispatch"}, {"publish-edge"}),
    431908137: ("dynamic/github-code-scanning/codeql", {"dynamic"}, {
        "Analyze (actions)", "Analyze (python)", "Analyze (javascript-typescript)"
    }),
}


def validate_runs(pages, selected, required=REQUIRED_WORKFLOWS):
    """Return latest exact-main run per required workflow; never fall back to old success."""
    latest = {}
    for page in pages:
        for run in page["workflow_runs"]:
            workflow = run["workflow_id"]
            if workflow not in required:
                continue
            if run["head_sha"] != selected or run["head_branch"] != "main":
                continue
            path, events, _ = required[workflow]
            if run["path"].split("@", 1)[0] != path or run["event"] not in events:
                continue
            if workflow not in latest or run["id"] > latest[workflow]["id"]:
                latest[workflow] = run
    for workflow, (path, _, _) in required.items():
        run = latest.get(workflow, {})
        if run.get("status") != "completed" or run.get("conclusion") != "success":
            raise ReleasePolicyError(f"Required exact-main workflow missing or not successful: {path}")
    return latest


def validate_jobs(pages, workflow, required=REQUIRED_WORKFLOWS):
    """A successful aggregate cannot substitute for a required successful job."""
    expected = required[workflow][2]
    jobs = [job for page in pages for job in page["jobs"]]
    for name in expected:
        matches = [job for job in jobs if job["name"] == name]
        if len(matches) != 1 or matches[0]["status"] != "completed" or matches[0]["conclusion"] != "success":
            raise ReleasePolicyError(f"Required job missing, ambiguous or unsuccessful: {name}")


def api(endpoint, *, paginate=False):
    command = ["gh", "api", "--method", "GET"]
    if paginate:
        command.extend(["--paginate", "--slurp"])
    command.append(f"repos/{REPOSITORY}/{endpoint}")
    return json.loads(subprocess.check_output(command, text=True, timeout=60))


def validate_edge_receipt(receipt, selected, edge_run, accepted_digest):
    """Bind the owner's acceptance to the successful exact Edge run attempt."""
    if not re.fullmatch(DIGEST, accepted_digest):
        raise ReleasePolicyError("Expected the owner-accepted immutable Edge runtime index digest")
    expected = {
        "source_sha": selected,
        "run_id": str(edge_run["id"]),
        "run_attempt": str(edge_run["run_attempt"]),
        "runtime_digest": accepted_digest,
    }
    if not isinstance(receipt, dict) or set(receipt) not in (
            {*expected, "base_digest"}, {*expected, "schema"}):
        raise ReleasePolicyError("Malformed Edge promotion receipt")
    if any(receipt[key] != value for key, value in expected.items()):
        raise ReleasePolicyError("Edge promotion receipt differs from accepted source, run or digest")
    if "schema" in receipt:
        if type(receipt["schema"]) is not int or receipt["schema"] != 2:
            raise ReleasePolicyError("Unrecognized Edge promotion receipt schema")
        return None, receipt["runtime_digest"]
    if not isinstance(receipt["base_digest"], str) or not re.fullmatch(DIGEST, receipt["base_digest"]):
        raise ReleasePolicyError("Malformed Edge base index digest")
    return receipt["base_digest"], receipt["runtime_digest"]


def decode_promotion_receipt(archive, digest, size, filename):
    """Verify the immutable archive before parsing a single bounded data file."""
    if len(archive) != size or "sha256:" + hashlib.sha256(archive).hexdigest() != digest:
        raise ReleasePolicyError("promotion receipt archive size or digest mismatch")
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            files = bundle.infolist()
            if (len(files) != 1 or files[0].filename != filename
                    or files[0].is_dir() or files[0].file_size > 4096
                    or (files[0].external_attr >> 16) & 0o170000 not in (0, 0o100000)):
                raise ReleasePolicyError("Unexpected promotion receipt archive contents")
            with bundle.open(files[0]) as stream:
                data = stream.read(4097)
            if len(data) > 4096:
                raise ReleasePolicyError("promotion receipt exceeds size bound")
        return json.loads(data.decode("utf-8"))
    except (zipfile.BadZipFile, UnicodeError, json.JSONDecodeError, RuntimeError) as exc:
        raise ReleasePolicyError("Invalid promotion receipt archive") from exc


def read_promotion_receipt(promotion_run, channel):
    filename = f"{channel}-promotion-receipt.json"
    name = f"{channel}-promotion-receipt-{promotion_run['run_attempt']}"
    pages = api(f"actions/runs/{promotion_run['id']}/artifacts?per_page=100", paginate=True)
    matches = [artifact for page in pages for artifact in page["artifacts"]
               if artifact["name"] == name]
    if len(matches) != 1 or matches[0].get("expired") is not False:
        raise ReleasePolicyError("Exact promotion receipt missing, ambiguous or expired")
    artifact = matches[0]
    size, digest, artifact_id = (artifact.get(key) for key in ("size_in_bytes", "digest", "id"))
    if (type(size) is not int or not 0 < size <= 16384
            or not isinstance(digest, str) or not re.fullmatch(DIGEST, digest)
            or type(artifact_id) is not int or artifact_id <= 0):
        raise ReleasePolicyError("Unexpected promotion receipt artifact metadata")
    run = artifact.get("workflow_run") or {}
    if (run.get("id") != promotion_run["id"] or run.get("head_sha") != promotion_run["head_sha"]
            or run.get("head_branch") != "main" or run.get("repository_id") != 1309214441
            or run.get("head_repository_id") != 1309214441):
        raise ReleasePolicyError("promotion receipt artifact belongs to another run or repository")
    archive = subprocess.check_output(
        ["gh", "api", "--method", "GET", f"repos/{REPOSITORY}/actions/artifacts/{artifact_id}/zip"],
        timeout=60,
    )
    return decode_promotion_receipt(archive, digest, size, filename)


def read_edge_receipt(edge_run):
    return read_promotion_receipt(edge_run, "edge")


def read_registry_digest(image, selected):
    ref = f"ghcr.io/experience83/{image}:sha-{selected}"
    raw = subprocess.check_output(
        ["docker", "buildx", "imagetools", "inspect", ref,
         "--format", "{{json .Manifest.Digest}}"],
        text=True, timeout=90,
    )
    digest = json.loads(raw)
    if not isinstance(digest, str) or not re.fullmatch(DIGEST, digest):
        raise ReleasePolicyError("Malformed source-addressed Edge index digest")
    return digest


def verify_accepted_edge(selected, edge_run, accepted_digest):
    receipt = read_edge_receipt(edge_run)
    if accepted_digest is None:
        accepted_digest = receipt.get("runtime_digest", "") if isinstance(receipt, dict) else ""
    if not isinstance(accepted_digest, str) or not re.fullmatch(DIGEST, accepted_digest):
        raise ReleasePolicyError("Expected the immutable Edge runtime index digest")
    base, runtime = validate_edge_receipt(receipt, selected, edge_run, accepted_digest)
    # Historical receipts bind both packages. Runtime-only receipts never need Base access.
    if ((base is not None and read_registry_digest("remote-dev-base", selected) != base)
            or read_registry_digest("remote-dev", selected) != runtime
            or (base is not None and read_registry_digest("remote-dev-base", selected) != base)):
        raise ReleasePolicyError("Source-addressed Edge aliases differ from accepted promotion receipt")
    return runtime


def verify_required_workflows(selected, accepted_digest):
    pages = api(f"actions/runs?head_sha={selected}&per_page=100", paginate=True)
    runs = validate_runs(pages, selected)
    for workflow, run in runs.items():
        jobs = api(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100", paginate=True)
        validate_jobs(jobs, workflow)
    runtime = verify_accepted_edge(selected, runs[EDGE_WORKFLOW], accepted_digest)
    # Detect a changed latest run or rerun while inspecting jobs and Edge receipt.
    fresh = validate_runs(api(f"actions/runs?head_sha={selected}&per_page=100", paginate=True), selected)
    if any((run["id"], run["run_attempt"]) != (fresh[workflow]["id"], fresh[workflow]["run_attempt"])
           for workflow, run in runs.items()):
        raise ReleasePolicyError("Required workflow evidence changed; dispatch again")
    return runtime


LEGACY_WORKFLOW = 318438492
TAG_RULESET = 27843897


def require_retired_publisher():
    workflow = api(f"actions/workflows/{LEGACY_WORKFLOW}")
    if (workflow.get("id") != LEGACY_WORKFLOW
            or workflow.get("path") != ".github/workflows/publish-amd64.yml"
            or workflow.get("state") != "disabled_manually"):
        raise ReleasePolicyError("Legacy tag publisher must be explicitly disabled")
    for status in ("queued", "in_progress", "requested", "waiting", "pending"):
        pages = api(f"actions/workflows/{LEGACY_WORKFLOW}/runs?status={status}&per_page=100", paginate=True)
        if not pages or any(page["total_count"] != 0 or page["workflow_runs"] for page in pages):
            raise ReleasePolicyError("Legacy publisher has unfinished or unverified runs")


def validate_tag_ruleset(ruleset):
    """Check the known rule, not invisible bypass actors or package ACLs."""
    if (ruleset.get("id") != TAG_RULESET or ruleset.get("target") != "tag"
            or ruleset.get("enforcement") != "active"
            or ruleset.get("source_type") != "Repository"
            or ruleset.get("source", "").lower() != REPOSITORY
            or ruleset.get("conditions", {}).get("ref_name") != {
                "include": ["refs/tags/v*"], "exclude": []
            }):
        raise ReleasePolicyError("Expected active repository release-tag ruleset is missing or changed")
    rules = {rule["type"] for rule in ruleset["rules"]}
    if not {"update", "deletion", "non_fast_forward"}.issubset(rules):
        raise ReleasePolicyError("Release-tag immutability protections are incomplete")
    if "creation" in rules:
        raise ReleasePolicyError("Allow new release tags in the tag ruleset (keep update/deletion restrictions)")


def require_tag_ruleset():
    validate_tag_ruleset(api(f"rulesets/{TAG_RULESET}"))


def read_tag(tag, selected):
    """An absent tag is distinct from a conflicting tag or failed API read."""
    ref = f"refs/tags/{tag}"
    matches = [item for item in api(f"git/matching-refs/tags/{tag}")
               if item["ref"] == ref]
    if not matches:
        return False
    if (len(matches) != 1 or matches[0]["object"]["type"] != "commit"
            or matches[0]["object"]["sha"] != selected):
        raise ReleasePolicyError("Existing tag does not name the exact reviewed commit")
    return True


def write_api(endpoint, payload):
    return json.loads(subprocess.check_output(
        ["gh", "api", "--method", "POST", f"repos/{REPOSITORY}/{endpoint}", "--input", "-"],
        input=json.dumps(payload), text=True, timeout=60,
    ))


def require_current_main(selected):
    response = api("git/ref/heads/main")
    if (response["ref"] != "refs/heads/main"
            or response["object"]["type"] != "commit"
            or response["object"]["sha"] != selected):
        raise ReleasePolicyError("Reviewed main changed; dispatch again")


def require_fresh_release(tag, selected):
    # Use the same registry guard as promotion; no candidate or alias is written.
    if find_release(tag) is not None:
        raise ReleasePolicyError("Release already exists; no duplicate publication")
    read_tag(tag, selected)
    subprocess.run(
        [sys.executable, str(Path(__file__).with_name("guard-stable-promotion.py")),
         "--tag", tag, "--preflight-only"], check=True, timeout=900,
    )


def require_tag(tag, selected):
    require_tag_ruleset()
    require_current_main(selected)
    if not read_tag(tag, selected):
        raise ReleasePolicyError("Exact release tag must exist before publishing")
    require_current_main(selected)


def prepare_tag(tag, selected):
    """Create only an absent exact tag, after the draft-aware duplicate check."""
    require_tag_ruleset()
    require_current_main(selected)
    if find_release(tag) is not None:
        raise ReleasePolicyError("Release already exists; no duplicate publication")
    if not read_tag(tag, selected):
        require_current_main(selected)
        write_api("git/refs", {"ref": f"refs/tags/{tag}", "sha": selected})
    require_tag(tag, selected)


def read_image_tag_digest(image, tag):
    raw = subprocess.check_output(
        ["docker", "buildx", "imagetools", "inspect",
         f"ghcr.io/experience83/{image}:{tag}", "--format", "{{json .Manifest.Digest}}"],
        text=True, timeout=90,
    )
    digest = json.loads(raw)
    if not isinstance(digest, str) or not re.fullmatch(DIGEST, digest):
        raise ReleasePolicyError("Malformed Stable index digest")
    return digest


def verify_stable_aliases(tag, base, runtime):
    for digest in (runtime,) if base is None else (base, runtime):
        if not re.fullmatch(DIGEST, digest):
            raise ReleasePolicyError("Expected exact published Stable index digests")
    targets = [("remote-dev", (tag, "stable", "stable-amd64", "latest"), runtime)]
    if base is not None:
        targets.insert(0, ("remote-dev-base", (tag, "stable-amd64"), base))
    for image, aliases, expected in targets:
        for alias in aliases:
            if read_image_tag_digest(image, alias) != expected:
                raise ReleasePolicyError(f"Stable alias differs from published digest: {image}:{alias}")


STABLE_REPORTS = {
    "stable-publication-reports": {
        "sbom-publish-remote-dev.spdx.json", "ubuntu-sources-remote-dev.json",
        "ubuntu-source-archive-comparison.json", "chromium-evidence-publish-remote-dev.json",
        "trivy-publish-remote-dev.json",
    },
    "stable-promotion-journal": {"stable-promotion-preflight.json"},
}


def read_stable_reports(selected, run_id):
    """Preserve the exact ZIPs from this run, not reports from another build."""
    if type(run_id) is not int or run_id <= 0:
        raise ReleasePolicyError("Invalid Stable run identity")
    pages = api(f"actions/runs/{run_id}/artifacts?per_page=100", paginate=True)
    reports = {}
    for name, required in STABLE_REPORTS.items():
        matches = [item for page in pages for item in page["artifacts"] if item["name"] == name]
        if len(matches) != 1 or matches[0].get("expired") is not False:
            raise ReleasePolicyError(f"Exact Stable evidence missing, ambiguous or expired: {name}")
        artifact = matches[0]
        size, digest, artifact_id = (artifact.get(key) for key in ("size_in_bytes", "digest", "id"))
        run = artifact.get("workflow_run") or {}
        if (type(size) is not int or not 0 < size <= 64 * 1024 * 1024
                or not isinstance(digest, str) or not re.fullmatch(DIGEST, digest)
                or type(artifact_id) is not int or artifact_id <= 0
                or run.get("id") != run_id or run.get("head_sha") != selected
                or run.get("head_branch") != "main" or run.get("repository_id") != 1309214441
                or run.get("head_repository_id") != 1309214441):
            raise ReleasePolicyError(f"Invalid Stable evidence metadata: {name}")
        archive = subprocess.check_output(
            ["gh", "api", "--method", "GET", f"repos/{REPOSITORY}/actions/artifacts/{artifact_id}/zip"],
            timeout=120,
        )
        if len(archive) != size or "sha256:" + hashlib.sha256(archive).hexdigest() != digest:
            raise ReleasePolicyError(f"Stable evidence digest or size mismatch: {name}")
        try:
            with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
                names = bundle.namelist()
                actual = set(names)
                # Idempotent promotion records preflight only; fresh records the Runtime result.
                permitted = required | {"runtime-promotion.json"} \
                    if name == "stable-promotion-journal" else required
                if len(names) != len(actual) or actual not in (required, permitted):
                    raise ReleasePolicyError(f"Unexpected or incomplete Stable evidence: {name}")
        except zipfile.BadZipFile as exc:
            raise ReleasePolicyError(f"Invalid Stable evidence ZIP: {name}") from exc
        reports[name + ".zip"] = archive
    return reports


def attach_stable_reports(release, reports):
    """Upload to the already verified draft ID, with no overwrite."""
    if (release.get("draft") is not True or type(release.get("id")) is not int
            or release["id"] <= 0 or set(reports) != {name + ".zip" for name in STABLE_REPORTS}):
        raise ReleasePolicyError("Invalid Stable evidence attachment target")
    assets = release.get("assets", [])
    existing = {asset["name"]: asset for asset in assets}
    if len(assets) != len(existing):
        raise ReleasePolicyError("Duplicate draft assets")
    with tempfile.TemporaryDirectory() as tmp:
        for name, archive in reports.items():
            digest = "sha256:" + hashlib.sha256(archive).hexdigest()
            asset = existing.get(name)
            if asset is None:
                path = Path(tmp) / name
                path.write_bytes(archive)
                asset = json.loads(subprocess.check_output(
                    ["gh", "api", "--method", "POST",
                     f"https://uploads.github.com/repos/{REPOSITORY}/releases/{release['id']}/assets?name={name}",
                     "-H", "Content-Type: application/zip", "--input", str(path)],
                    text=True, timeout=180,
                ))
            if (asset.get("name") != name or asset.get("state") != "uploaded"
                    or asset.get("size") != len(archive)):
                raise ReleasePolicyError(f"Stable evidence asset differs; never overwrite: {name}")
            actual_digest = asset.get("digest")
            if actual_digest is None:
                # The API permits a null digest. Verify the stored bytes once
                # by numeric asset ID instead of accepting an unchecked upload.
                asset_id = asset.get("id")
                if type(asset_id) is not int or asset_id <= 0:
                    raise ReleasePolicyError(f"Invalid Stable evidence asset ID: {name}")
                stored = subprocess.check_output(
                    ["gh", "api", "--method", "GET",
                     f"repos/{REPOSITORY}/releases/assets/{asset_id}",
                     "-H", "Accept: application/octet-stream"],
                    timeout=120,
                )
                if len(stored) != len(archive):
                    raise ReleasePolicyError(f"Stable evidence asset size differs: {name}")
                actual_digest = "sha256:" + hashlib.sha256(stored).hexdigest()
            if actual_digest != digest:
                raise ReleasePolicyError(f"Stable evidence asset differs; never overwrite: {name}")
            print(f"Draft asset verified: {name} {digest}")


def release_fields(tag, selected, base, runtime, accepted_edge):
    historical_base = f"- Stable base: ghcr.io/experience83/remote-dev-base@{base}\n" if base else ""
    body = (
        f"Reviewed source: {selected}\n\n"
        f"[Changelog](https://github.com/{REPOSITORY}/blob/{selected}/CHANGELOG.md) · "
        f"[Third-party source guide](https://github.com/{REPOSITORY}/blob/{selected}/third_party/README.md) · "
        "[Source archives](https://github.com/eXPerience83/third-party-sources/releases)\n\n"
        f"- Verified Edge runtime: {accepted_edge}\n"
        f"{historical_base}"
        f"- Stable runtime: ghcr.io/experience83/remote-dev@{runtime}\n"
    )
    return {"tag_name": tag, "name": tag, "body": body, "draft": True, "prerelease": False}


def find_release(tag):
    matches = [item for page in api("releases?per_page=100", paginate=True)
               for item in page if item["tag_name"] == tag]
    if len(matches) > 1:
        raise ReleasePolicyError("Multiple GitHub Releases for exact tag")
    return matches[0] if matches else None


def verify_release_record(release, expected):
    if not isinstance(release, dict) or any(
        release.get(key) != value for key, value in expected.items()
    ):
        raise ReleasePolicyError("GitHub Release differs from exact expected publication")
    if type(release.get("id")) is not int:
        raise ReleasePolicyError("Invalid GitHub Release identity")


def finalize_release(tag, selected, base, runtime, accepted_edge):
    expected = release_fields(tag, selected, base, runtime, accepted_edge)
    existing = find_release(tag)
    require_tag(tag, selected)
    verify_stable_aliases(tag, base, runtime)
    if existing is None:
        require_current_main(selected)
        existing = write_api("releases", {**expected, "target_commitish": selected})
    verify_release_record(existing, expected)
    # GitHub's read endpoints can lag behind a successful creation. Retry
    # only readback, never creation or registry promotion.
    for attempt in range(3):
        try:
            actual = api(f"releases/{existing['id']}")
            verify_release_record(actual, expected)
            if actual["id"] != existing["id"]:
                raise ReleasePolicyError("GitHub draft Release identity differs; manual reconciliation required")
            break
        except (ReleasePolicyError, subprocess.CalledProcessError):
            if attempt == 2:
                raise
            time.sleep(2)
    require_current_main(selected)
    return actual


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("validate", "verify-release", "require-tag", "finalize"), default="validate")
    args = parser.parse_args(argv)
    if args.mode != "validate" and os.environ.get("DRY_RUN") != "false":
        raise ReleasePolicyError("Dry run cannot enter publication finalization")
    # Do not source versions.env; default mode is read-only.
    checkout_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True, timeout=15
    ).strip()
    response = api("git/ref/heads/main")
    if response["ref"] != "refs/heads/main" or response["object"]["type"] != "commit":
        raise ReleasePolicyError("Unexpected main ref response")
    versions = Path("versions.env").read_text(encoding="utf-8")
    env = dict(os.environ)
    if args.mode == "validate":
        pins = [line for line in versions.splitlines() if re.fullmatch("BASE_VERSION=" + VERSION, line)]
        if len(pins) != 1:
            raise ReleasePolicyError("Expected one canonical BASE_VERSION pin")
        env["RELEASE_TAG"] = "v" + pins[0].split("=", 1)[1]
    tag, selected = validate_dispatch(env, versions, response["object"]["sha"], checkout_sha)
    if args.mode == "validate":
        validate_release_ref(env.get("RELEASE_REF", ""), selected)
    accepted_edge = env.get("ACCEPTED_EDGE_DIGEST")
    if args.mode != "validate" and not re.fullmatch(DIGEST, accepted_edge or ""):
        raise ReleasePolicyError("Expected the verified immutable Edge runtime index digest")
    # Check live CI/Edge evidence at preflight and immediately before promotion,
    # not during Release finalization after successful publication.
    if args.mode in {"validate", "require-tag"}:
        accepted_edge = verify_required_workflows(selected, accepted_edge)
        require_current_main(selected)
        print(f"Stable dispatch identity, required workflows and Edge verified: {tag} at {selected}")
    if args.mode == "validate":
        require_retired_publisher()
        require_tag_ruleset()
        require_fresh_release(tag, selected)
        require_current_main(selected)
        print("Protected tag rules verified; a non-dry-run dispatch creates or verifies the exact tag")
        print("Read-only Stable release preflight passed for visible Releases; draft clearance remains pending")
        if output := os.environ.get("GITHUB_OUTPUT"):
            with Path(output).open("a", encoding="utf-8") as stream:
                stream.write(f"release_tag={tag}\nedge_digest={accepted_edge}\n")
        if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(summary).open("a", encoding="utf-8") as stream:
                stream.write(f"## Stable release\n\n- Tag: `{tag}`\n- Source: `{selected}`\n"
                             f"- Verified Edge index: `{accepted_edge}`\n- Dry run: {env['DRY_RUN']}\n")
    elif args.mode == "verify-release":
        prepare_tag(tag, selected)
    elif args.mode == "require-tag":
        require_retired_publisher()
        if find_release(tag) is not None:
            raise ReleasePolicyError("Release already exists; no duplicate publication")
        require_tag(tag, selected)
    else:
        reports = read_stable_reports(selected, int(os.environ["GITHUB_RUN_ID"]))
        release = finalize_release(tag, selected, None,
                                   os.environ["STABLE_RUNTIME_DIGEST"], accepted_edge)
        attach_stable_reports(release, reports)
        require_current_main(selected)
        print(f"Draft {tag} and both evidence ZIPs verified. "
              f"Review and publish manually: https://github.com/{REPOSITORY}/releases")


if __name__ == "__main__":
    main()
