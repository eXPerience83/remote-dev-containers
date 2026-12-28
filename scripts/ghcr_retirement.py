"""First, explicitly reviewed, root-only GHCR retirement batch.

This is not a general cleanup engine. All other versions remain protected.
A successful preview is evidence, not authorization.
"""
import hashlib
import hmac
import json
import os
import re
import subprocess
import time

import ghcr_runtime_graph as graph

REPOSITORY = "eXPerience83/remote-dev-containers"
OWNER = "eXPerience83"
PACKAGE = "remote-dev"
ENDPOINT = f"users/{OWNER}/packages/container/{PACKAGE}"
BATCH_IDS = (1225196851, 1283530770, 1524228192)
ABSENT_REFERRERS = {"api-empty", "fallback-empty", "api-and-fallback-unavailable"}
CHANNELS = {"stable", "stable-amd64", "latest", "edge", "edge-amd64", "dev", "dev-amd64"}
VERSION_TAG = re.compile(r"v?[0-9]+\.[0-9]+\.[0-9]+(?:[-.][A-Za-z0-9.-]+)?")
HEX = re.compile(r"[0-9a-f]{64}")
ACTIVE = ("queued", "in_progress", "requested", "waiting", "pending")
TEMP_REF = "refs/heads/maintenance/ghcr-channels-20261228"
MAIN_SHA = "b927cb848c234e5dfdd6f82fb4936e89ea04cedc"
EXPIRES = "2026-12-29T08:00:00Z"
ORPHANS = {
    47900148398: (431908137, "dynamic/github-code-scanning/codeql", "dynamic",
                  "refs/pull/454/head", "f3619c0a8e9d68ab0b849eaa99620e029c4181aa", "2026-12-07T19:20:57Z"),
    47900932471: (322975594, ".github/workflows/publish-pr-candidate-amd64.yml", "issue_comment",
                  "main", "cd40ca9fa09bf43fd4bc23e7027f8d751c0da0aa", "2026-12-07T19:31:11Z"),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def owner_context(env, apply=False):
    check_deadline()
    require(env.get("GITHUB_REPOSITORY") == REPOSITORY
            and env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and env.get("GITHUB_REF") == TEMP_REF
            and env.get("GITHUB_ACTOR_ID") == "16572400"
            and env.get("GITHUB_RUN_ATTEMPT") == "1"
            and env.get("GITHUB_WORKFLOW_SHA") == env.get("GITHUB_SHA")
            and env.get("GITHUB_WORKFLOW_REF") == f"{REPOSITORY}/.github/workflows/ghcr-cleanup.yml@{TEMP_REF}"
            and env.get("GITHUB_ACTOR") == OWNER
            and env.get("GHCR_TRIGGERING_ACTOR") == OWNER,
            "trusted first owner dispatch on the maintenance branch required")
    sha = env.get("GITHUB_SHA", "")
    require(re.fullmatch(r"[0-9a-f]{40}", sha), "invalid dispatch revision")
    if apply:
        require(env.get("GHCR_EXTERNAL_REFS_REVIEWED") == "true"
                and HEX.fullmatch(env.get("GHCR_APPROVED_PLAN", ""))
                and re.fullmatch(r"[1-9][0-9]*", env.get("GHCR_PREVIEW_RUN", "")),
                "owner confirmation, preview ID and reviewed plan required")
    return sha


def normalize(snapshots):
    return {package: {digest: (version_id, tuple(sorted(tags)))
                      for digest, (version_id, tags) in records.items()}
            for package, records in snapshots.items()}


def assert_snapshot(expected, fresh):
    require(normalize(expected) == normalize(fresh),
            "inventory changed; stop and obtain a new preview")


def check_deadline():
    require(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) < EXPIRES, "maintenance expired")


def check_orphans(read_json, observed=None):
    check_deadline()
    for number, (workflow, path, event, branch, head, created) in ORPHANS.items():
        root = f"repos/{REPOSITORY}/actions/runs/{number}"
        run = read_json(["gh", "api", "--method", "GET", root], 30, "queued run GET")
        if run.get("status") == "completed" and run.get("conclusion") and (observed is not None and number not in observed):
            continue
        jobs = read_json(["gh", "api", "--method", "GET", root + "/jobs"], 30, "queued jobs GET")
        require(observed is None or number in observed, "queued run missing from inventory")
        require(run["id"] == number and run["workflow_id"] == workflow and run["path"] == path
                and run["event"] == event and run["head_branch"] == branch and run["head_sha"] == head
                and run["repository"]["full_name"] == run["head_repository"]["full_name"] == REPOSITORY
                and run["repository"]["id"] == run["head_repository"]["id"] == 1309214441
                and run["actor"]["id"] == run["triggering_actor"]["id"] == 16572400
                and run["actor"]["login"] == run["triggering_actor"]["login"] == OWNER
                and run["run_attempt"] == 1 and run["status"] == "queued" and run["conclusion"] is None
                and run["created_at"] == run["updated_at"] == created
                and jobs["total_count"] == 0 and jobs["jobs"] == [], "queued run changed")
    for workflow, path in ((322975594, "publish-pr-candidate-amd64.yml"),
                           (364977780, "publish-pr-candidate-worker-amd64.yml")):
        entry = read_json(["gh", "api", "--method", "GET",
                           f"repos/{REPOSITORY}/actions/workflows/{workflow}"], 30, "retired workflow GET")
        require(entry["id"] == workflow and entry["path"] == ".github/workflows/" + path
                and entry["state"] == "deleted", "historical dispatcher or worker is available")


def check_live_refs(revision):
    """Fetch both public refs together without spending the package job's REST quota."""
    refs = {"refs/heads/main": MAIN_SHA, TEMP_REF: revision}
    try:
        result = subprocess.run(["git", "ls-remote", "--refs", f"https://github.com/{REPOSITORY}.git", *refs],
                                capture_output=True, text=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("could not check live revisions") from exc
    expected = sorted(f"{sha}\t{ref}" for ref, sha in refs.items())
    require(sorted(result.stdout.splitlines()) == expected, "revision changed; new preview required")


def quiet(read_json, revision, run_id, *, check_refs=None):
    """No other observed active repository runs; not a global registry lock."""
    def check_main():
        if check_refs is not None:
            check_refs(revision)
            return
        for ref, sha in (("refs/heads/main", MAIN_SHA), (TEMP_REF, revision)):
            data = read_json(["gh", "api", "--hostname", "github.com", "--method", "GET",
                              f"repos/{REPOSITORY}/git/ref/{ref.removeprefix('refs/')}"], 30, "ref GET")
            require(data.get("ref") == ref and data.get("object", {}).get("sha") == sha,
                    "revision changed; new preview required")
    check_main()
    for status in ACTIVE:
        pages = read_json(["gh", "api", "--hostname", "github.com", "--method", "GET",
                           "--paginate", "--slurp",
                           f"repos/{REPOSITORY}/actions/runs?per_page=100&status={status}"],
                          60, "active workflow GET")
        require(isinstance(pages, list) and pages, "invalid active workflow pages")
        ids = []
        for page in pages:
            require(isinstance(page, dict) and isinstance(page.get("workflow_runs"), list)
                    and type(page.get("total_count")) is int, "invalid active workflow listing")
            for run in page["workflow_runs"]:
                require(isinstance(run, dict) and type(run.get("id")) is int,
                        "invalid active workflow identity")
                ids.append(run["id"])
        counts = [page["total_count"] for page in pages]
        blockers = sorted(set(ids) - {run_id})
        require(len(ids) == len(set(ids)) and all(count == len(ids) for count in counts),
                f"active workflow listing changed or incomplete: status={status}, "
                f"current={run_id}, returned={len(ids)}, unique={len(set(ids))}, totals={counts}, "
                f"observed_blocking_run_ids={blockers}")
        if status == "queued":
            require(set(blockers) <= set(ORPHANS), "unexpected queued runs")
            check_orphans(read_json, set(blockers))
            blockers = []
        require(not blockers, f"another repository workflow is active; stop: "
                f"status={status}, current={run_id}, blocking_run_ids={blockers}")
    check_main()


def check_window(read_json):
    """Recheck the recorded publisher states during the one-off maintenance window."""
    data = read_json(["gh", "api", "--method", "GET",
                      f"repos/{REPOSITORY}/actions/workflows?per_page=100"], 30, "publisher GET")
    rows = data.get("workflows")
    require(isinstance(rows, list) and len(rows) == data.get("total_count") <= 100,
            "incomplete workflow inventory")
    expected = {318911668: "publish-edge-amd64.yml", 436266769: "release-stable-amd64.yml",
                318438492: "publish-amd64.yml"}
    for workflow, path in expected.items():
        matches = [row for row in rows if row["id"] == workflow or row["path"] == ".github/workflows/" + path]
        require(len(matches) == 1 and matches[0]["id"] == workflow
                and matches[0]["path"] == ".github/workflows/" + path
                and matches[0]["state"] == "disabled_manually", "publisher is not paused")


def protected_roots(records, pins):
    tags = {tag: digest for digest, (_, names) in records.items() for tag in names}
    require(CHANNELS <= tags.keys(), "required protected channel missing")
    require(pins <= records.keys(), "preserved pin missing")
    return pins | {digest for tag, digest in tags.items()
                   if tag in CHANNELS or VERSION_TAG.fullmatch(tag)}


def verify_protected(roots, inspect):
    """Check selected live channel, deployment, release and child manifests."""
    result = graph.inspect_graph(roots, set(), inspect)
    require(result["complete_observed_graph"], "protected manifest closure unavailable")


def prepare_plan(snapshots, summary, identities, pins, revision, inspect_document):
    """Require the exact reviewed batch; no partial or automatic selection."""
    records = snapshots[PACKAGE]
    evidence = summary.get("runtime_reference_review", {})
    require(evidence.get("complete_observed_graph") is True
            and evidence.get("inventory_unchanged") is True
            and evidence.get("unverified") == 0
            and evidence.get("protected_pins_not_listed") == 0,
            "Runtime reference evidence incomplete")
    require(set(identities) == set(BATCH_IDS), "unexpected batch scope")
    history = summary["historical_review"]
    require(history.get("1555723498", {}).get("reason") == "retired-identity-not-in-active-inventory",
            "previously retired identity unexpectedly present")
    roots = protected_roots(records, pins)
    batch = []
    for version_id in BATCH_IDS:
        digest, sole_tag, children = identities[version_id]
        item = evidence.get("historical_roots", {}).get(str(version_id), {})
        require(history.get(str(version_id), {}).get("reason") == "identity-and-manifest-match"
                and records.get(digest) == (version_id, (sole_tag,))
                and digest not in roots and item.get("protected_pin") is False
                and item.get("incoming_manifest_count") == 0
                and item.get("referrers") in ABSENT_REFERRERS,
                f"historical root {version_id} not eligible")
        require(set(children) <= records.keys(), f"historical root {version_id} has unlisted children")
        doc = inspect_document(digest)
        require("subject" not in doc and "artifactType" not in doc,
                f"historical root {version_id} is an attachment")
        observed_children, _ = graph.manifest_refs(doc)
        require(observed_children == set(children), f"historical root {version_id} changed")
        roots.update(children)
        batch.append({"id": version_id, "digest": digest, "tag": sole_tag,
                      "children_retained": sorted(children), "referrers": item["referrers"]})
    require(not ({item["digest"] for item in batch} & roots), "batch intersects protected roots")
    payload = {"schema": 1, "revision": revision, "package": PACKAGE, "batch": batch,
               "protected": sorted(roots), "inventories": normalize(snapshots)}
    plan_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"package": PACKAGE, "revision": revision, "batch": batch, "approval_sha256": plan_hash}, roots


def receipt(snapshots, plan):
    """Public Runtime baseline; private Base is committed by hash only."""
    data = normalize(snapshots)
    base = json.dumps(data["remote-dev-base"], sort_keys=True, separators=(",", ":"))
    return {"plan": plan, "runtime": data[PACKAGE],
            "base_sha256": hashlib.sha256(base.encode()).hexdigest()}


def verify_preview(read_json, revision, approved, preview_id, current_id, *, lifecycle=False):
    require(re.fullmatch(r"[1-9][0-9]*", preview_id or "") and preview_id != current_id,
            "separate successful preview run required")
    run = read_json(["gh", "api", "--method", "GET",
                     f"repos/{REPOSITORY}/actions/runs/{preview_id}"], 30, "preview run GET")
    require(run.get("id") == int(preview_id) and run.get("event") == "workflow_dispatch"
            and run.get("head_branch") == TEMP_REF.removeprefix("refs/heads/")
            and run.get("head_sha") == revision and run.get("workflow_id") == 454747644
            and (run.get("repository") or {}).get("full_name") == REPOSITORY
            and (run.get("head_repository") or {}).get("full_name") == REPOSITORY
            and run.get("path") == ".github/workflows/ghcr-cleanup.yml"
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and run.get("run_attempt") == 1
            and (run.get("actor") or {}).get("login") == OWNER
            and (run.get("actor") or {}).get("id") == 16572400
            and (run.get("triggering_actor") or {}).get("id") == 16572400
            and (run.get("triggering_actor") or {}).get("login") == OWNER,
            "preview run provenance or conclusion invalid")
    jobs = read_json(["gh", "api", "--method", "GET",
                      f"repos/{REPOSITORY}/actions/runs/{preview_id}/attempts/1/jobs"],
                     30, "preview jobs GET")
    require(isinstance(jobs.get("jobs"), list) and jobs.get("total_count") == len(jobs["jobs"]),
            "incomplete preview jobs")
    matches = [job for job in jobs["jobs"] if job.get("name") == "package-access"
               and job.get("conclusion") == "success"]
    require(len(matches) == 1 and any(step.get("name") == "Full read-only retirement preview"
            and step.get("conclusion") == "success" for step in matches[0].get("steps", [])),
            "successful full preview step required")
    try:
        proc = subprocess.run(["gh", "run", "view", preview_id, "--repo", REPOSITORY,
                               "--attempt", "1", "--log"], capture_output=True,
                              timeout=90, check=False, text=True)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("preview receipt unavailable") from None
    marker = ("GHCR_LIFECYCLE_PLAN_SHA256=" if lifecycle else "GHCR_PREVIEW_APPROVAL=") + approved
    # GitHub CLI may label a genuine step line UNKNOWN STEP. Validate the
    # successful full step independently through the Actions jobs API above.
    labels = {"Full read-only retirement preview", "UNKNOWN STEP"}
    receipts = []
    for line in proc.stdout.splitlines():
        fields = line.rstrip().split("\t", 2)
        if len(fields) != 3 or fields[0] != "package-access" or fields[1] not in labels:
            continue
        if re.fullmatch(r"\S+ " + re.escape(marker), fields[2]):
            receipts.append(fields[1])
    require(proc.returncode == 0 and len(receipts) == 1,
            "successful preview receipt mismatch")


def api_status(method, version_id):
    require(method in {"GET", "DELETE"} and version_id in BATCH_IDS, "unapproved package operation")
    try:
        proc = subprocess.run(["gh", "api", "--hostname", "github.com", "--method", method,
                               "--include", f"{ENDPOINT}/versions/{version_id}"],
                              capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("package request outcome unknown; stop without retry") from None
    status = re.match(rb"HTTP/\S+\s+([0-9]{3})(?:\s|$)", proc.stdout)
    require(status is not None, "package HTTP status unavailable; stop without retry")
    code = int(status.group(1))
    require((proc.returncode == 0 and code in {200, 204})
            or (proc.returncode != 0 and code == 404),
            f"package request rejected ({code}); stop without retry")
    return code


def apply_plan(plan, approved, snapshots, protected, fresh, check_quiet,
               referrers, inspect, request, registry_absent):
    require(isinstance(approved, str) and HEX.fullmatch(approved)
            and hmac.compare_digest(approved, plan["approval_sha256"]),
            "preview hash differs; no retirement")
    expected = normalize(snapshots)
    require(plan["package"] == PACKAGE and tuple(x["id"] for x in plan["batch"]) == BATCH_IDS,
            "unapproved batch")
    for item in plan["batch"]:
        version_id, digest = item["id"], item["digest"]
        check_quiet()
        assert_snapshot(expected, fresh())
        require(expected[PACKAGE].get(digest) == (version_id, (item["tag"],))
                and digest not in protected, "target identity or protection changed")
        verify_protected(protected, inspect)
        check_quiet()
        assert_snapshot(expected, fresh())
        require(referrers(digest) == item["referrers"], "referrer evidence changed")
        require(request("DELETE", version_id) == 204, "deletion not confirmed; stop")
        print(f"Retirement HTTP 204: {version_id}; checking readback", flush=True)
        del expected[PACKAGE][digest]
        require(request("GET", version_id) == 404 and registry_absent(digest),
                "retired identity still accessible; stop without retry")
        assert_snapshot(expected, fresh())
        verify_protected(protected, inspect)
        print(f"Retirement verified: {version_id}", flush=True)
    check_quiet()
    assert_snapshot(expected, fresh())
    print("Approved root-only batch completed; all other inventory identities retained.", flush=True)


def retire(snapshots, summary, identities, pins, read_json, fresh, apply=False):
    revision = owner_context(os.environ, apply)
    require(os.environ.get("GITHUB_RUN_ATTEMPT") == "1",
            "start a new preview dispatch; reruns cannot issue approval")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    require(run_id.isdigit(), "invalid run identity")
    check_quiet = lambda: quiet(read_json, revision, int(run_id))
    history = summary["historical_review"]
    if not apply and set(identities) == set(BATCH_IDS) and all(
            history.get(str(vid), {}).get("reason") == "not-in-active-inventory"
            for vid in BATCH_IDS):
        assert_snapshot(snapshots, fresh())
        print("No active roots in the reviewed batch; no approval hash or retirement. "
              "Consult the original receipt; no new selection is automatic.", flush=True)
        return
    check_quiet()
    auth = graph.pull_token()
    inspect = lambda digest: graph.fetch_manifest(digest, auth)
    plan, protected = prepare_plan(snapshots, summary, identities, pins, revision,
                                   lambda digest: graph.fetch_manifest_document(digest, auth))
    verify_protected(protected, inspect)
    assert_snapshot(snapshots, fresh())
    check_quiet()
    print("Retirement preview: " + json.dumps(plan, sort_keys=True), flush=True)
    if not apply:
        print("GHCR_BASELINE=" + json.dumps(receipt(snapshots, plan), sort_keys=True), flush=True)
        print("GHCR_PREVIEW_APPROVAL=" + plan["approval_sha256"], flush=True)
        print("Preview only: owner must review exact roots, external references, rollback and holds.", flush=True)
        return
    verify_preview(read_json, revision, os.environ["GHCR_APPROVED_PLAN"],
                   os.environ.get("GHCR_PREVIEW_RUN", ""), run_id)
    print("GHCR_BASELINE=" + json.dumps(receipt(snapshots, plan), sort_keys=True), flush=True)
    tags = {tag: digest for digest, (_, names) in snapshots[PACKAGE].items() for tag in names}
    apply_plan(plan, os.environ["GHCR_APPROVED_PLAN"], snapshots, protected, fresh, check_quiet,
               lambda digest: graph.referrer_state(digest, tags, auth), inspect, api_status,
               lambda digest: graph.get(f"{graph.PREFIX}/manifests/{digest}", auth, graph.ACCEPT)[0] == 404)


def wait_for_request_budget(read_json, inventories, *, now=time.time, sleep=time.sleep):
    """Reserve a complete deletion and readback, including inventory pagination.

    Recheck the live budget after a reset: other jobs can share this quota.
    No DELETE is attempted while the budget is insufficient.
    """
    pages = sum(len(records) // 100 + 1 for records in inventories.values())
    # Reserve the writer checks, PR reads, one DELETE, all readback retries
    # and final reconciliation. Refresh this reserve before each candidate.
    required = 3 * pages + 350
    waited = False
    while True:
        data = read_json(["gh", "api", "--method", "GET", "rate_limit"], 30, "rate limit GET")
        core = data.get("resources", {}).get("core", {}) if isinstance(data, dict) else {}
        remaining, limit, reset = core.get("remaining"), core.get("limit"), core.get("reset")
        require(all(type(value) is int for value in (remaining, limit, reset))
                and 0 <= remaining <= limit and limit >= required, "invalid or insufficient API quota")
        if remaining >= required:
            return waited
        delay = max(1, reset - int(now()) + 2)
        require(delay <= 3700, "invalid API quota reset")
        print(f"API quota low; waiting {delay}s for reset before next batch", flush=True)
        sleep(delay)
        waited = True


def apply_lifecycle_batch(plan, approved, selection, inventories, runtime_graph,
                          fresh, check_quiet, check_pins, check_referrers,
                          request, registry_absent, package=PACKAGE,
                          check_candidate=lambda row: True, wait_budget=lambda inventories: None,
                          report=lambda phase, row: None, check_identity=None, batch_size=1):
    """Apply one package's ordered candidates against a freshly checked snapshot.

    The caller must enforce a maintenance window, verify external references and
    recompute the Base plan after Runtime. DELETE outcomes are never retried.
    """
    from copy import deepcopy

    require(package in {"remote-dev", "remote-dev-base"}, "invalid package")
    require(type(batch_size) is int and 1 <= batch_size <= 10, "invalid batch size")
    require(batch_size == 1 or check_identity is not None, "batched retirement needs identity readback")
    require(isinstance(plan, dict) and isinstance(approved, str) and HEX.fullmatch(approved),
            "invalid lifecycle plan hash")
    payload = {key: value for key, value in plan.items() if key not in {"generated_at", "plan_sha256"}}
    calculated = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(hmac.compare_digest(calculated, approved)
            and hmac.compare_digest(plan.get("plan_sha256", ""), approved), "lifecycle plan hash mismatch")
    require(isinstance(selection, list) and all(type(value) is int and value > 0 for value in selection)
            and len(set(selection)) == len(selection), "invalid lifecycle selection")
    require(plan.get("summary", {}).get(package, {}).get("graph_complete") is True,
            "package graph incomplete")
    candidates = {row["version_id"]: row for row in plan.get("candidates", [])
                  if row.get("package") == package}
    require(all(vid in candidates for vid in selection), "selection is not eligible")
    batch = sorted((candidates[vid] for vid in selection), key=lambda row: row["deletion_order"])
    selected_digests = {row["digest"] for row in batch if check_candidate(row)}
    # Remove the entire affected closure before the first DELETE. A subject
    # and its attestations must share the eligible selection at preflight.
    # A later PR-state change can leave an orphan attestation for a new plan.
    # A child cannot be removed while an inventory parent remains.
    while True:
        ineligible = set()
        for digest in selected_digests:
            incoming = runtime_graph["incoming_from"].get(digest, set()) & inventories[package].keys()
            artifacts = runtime_graph["artifacts_for"].get(digest, set()) & inventories[package].keys()
            subject = runtime_graph["subject_of"].get(digest)
            if not incoming <= selected_digests or not artifacts <= selected_digests:
                ineligible.add(digest)
            if subject in inventories[package] and subject not in selected_digests:
                ineligible.add(digest)
        if not ineligible:
            break
        selected_digests -= ineligible
    removed = set()
    expected = deepcopy(inventories)
    wait_budget(expected)
    check_quiet()
    require(fresh() == expected, "inventory changed before retirement")
    check_pins()

    def reconcile():
        # Check protected packages even when inventory propagation is delayed.
        try:
            require(fresh() == expected, "inventory changed after retirement")
        finally:
            check_pins()

    pending = 0
    try:
        for row in batch:
            digest = row.get("digest")
            require(row.get("status") == "CANDIDATE" and graph.is_digest(digest), "invalid candidate")
            record = expected[package].get(digest)
            require(record is not None and record["version_id"] == row["version_id"]
                    and list(record["tags"]) == row["tags"], "selection identity changed")
            incoming = runtime_graph["incoming_from"].get(digest, set())
            # A reopened or unverifiable PR is skipped; its children remain in
            # place while independent candidates can still proceed.
            if digest not in selected_digests or not incoming <= removed:
                continue
            artifacts = runtime_graph["artifacts_for"].get(digest, set())
            if not artifacts <= selected_digests:
                continue
            subject = runtime_graph["subject_of"].get(digest)
            if subject and subject not in removed and subject in inventories[package]:
                continue
            # Reconcile the complete inventory at each bounded batch boundary.
            # Each individual write still requires identity, referrer and absence checks.
            wait_budget(expected)
            if not check_candidate(row):
                continue
            if not pending:
                require(fresh() == expected, "inventory changed before retirement")
            require(check_referrers(digest), "referrer evidence changed")
            if check_identity is None:
                require(fresh() == expected, "inventory changed before retirement")
            else:
                require(check_identity(row["version_id"]) == (digest, record), "selection identity changed")
            # A PR may reopen without generating a workflow run. Check its current
            # eligibility after the blocking writer and revision reads.
            check_quiet()
            if not check_candidate(row):
                continue
            check_deadline()
            pending += 1
            require(request("DELETE", row["version_id"]) == 204, "retirement not confirmed; stop")
            report("DELETE HTTP 204", row)
            del expected[package][digest]
            removed.add(digest)
            # Both endpoints can lag a successful mutation. Read only until
            # absence is visible. The DELETE stays outside this bounded loop.
            for delay in (0, 2, 5, 10):
                if delay:
                    time.sleep(delay)
                if request("GET", row["version_id"]) == 404 and registry_absent(digest):
                    break
            else:
                raise ValueError("retired identity still accessible; stop without retry")
            report("verified absent", row)
            if pending == batch_size:
                reconcile()
                pending = 0
            else:
                check_pins()
        check_quiet()
        if pending:
            reconcile()
        else:
            require(fresh() == expected, "inventory changed after retirement")
    except Exception as failure:
        if pending:
            try:
                reconcile()
                print("Partial batch reconciled; stop and obtain a fresh preview.", flush=True)
            except Exception:
                raise ValueError("Partial batch requires manual reconciliation; stop without retry") from failure
        raise
    return {"deleted": len(removed), "skipped": len(batch) - len(removed)}
