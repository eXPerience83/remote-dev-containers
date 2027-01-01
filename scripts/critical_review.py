#!/usr/bin/env python3
"""Native review protocol shared by the synthetic pilot and image publishers."""
from datetime import datetime, timezone
import hashlib
import html
import http.client
import json
import os
from pathlib import Path
import re
import runpy
import sys
import time

from critical_admission import OWNER, OWNER_ID, fingerprint

REPO = "eXPerience83/remote-dev-containers"
ORIGIN = "critical-review-pilot.yml"
REVIEW = "critical-review-pilot-decision.yml"
ENVIRONMENT = "critical-review-pilot"
PUBLICATION_ENVIRONMENT = "critical-review-publication"
WORKFLOW_NAME = "CRITICAL review decision"
OPERATIONAL_PROBE = "validate-operational-review.yml"
PUBLICATION_WORKFLOWS = {
    "edge": "publish-edge-amd64.yml",
    "beta": "publish-beta-amd64.yml",
    "stable": "release-stable-amd64.yml",
}
BOT = ("github-actions[bot]", 41898282, "Bot")
OWNER_ACCOUNT = (OWNER, OWNER_ID, "User")
DECISION_SECONDS = 15 * 60
PROMOTION_SECONDS = 5 * 60
INTERVAL = 30
MAX_RESPONSE = 1024**2
CHECKS = ("licenses", "sources", "integrity", "sbom", "provenance")
# Fixed metadata for the simulation. The production digest and evidence must
# come from the publisher's existing trusted build and verification steps.
IMAGE = "remote-dev:local"
DIGEST = "sha256:" + "a" * 64
BASELINE = "sha256:" + "b" * 64
UBUNTU = "26.04"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def positive(value):
    return type(value) is int and value > 0


def account(user):
    return user["login"], user["id"], user["type"]


def timestamp(value):
    result = datetime.fromisoformat(value)
    require(result.tzinfo is not None, "GitHub timestamp lacks a time zone")
    return result.timestamp()


def utc(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


class API:
    def __init__(self, token):
        require(bool(token), "Missing GitHub Actions token")
        self.token = token

    def request(self, method, path, *, status=200, payload=None):
        connection = http.client.HTTPSConnection("api.github.com", timeout=10)
        try:
            headers = {"Authorization": f"Bearer {self.token}", "User-Agent": "remote-critical-review-pilot",
                       "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"}
            if payload is not None:
                headers["Content-Type"] = "application/json"
            connection.request(method, f"/repos/{REPO}/{path}",
                               body=json.dumps(payload) if payload is not None else None, headers=headers)
            response = connection.getresponse()
            require(response.status == status, f"GitHub API {method} {path}: HTTP {response.status}")
            require(not response.getheader("Link"), "Unexpected paginated GitHub response")
            raw = response.read(MAX_RESPONSE + 1)
            require(len(raw) <= MAX_RESPONSE, "Oversized GitHub response")
            return json.loads(raw) if status == 200 else None
        finally:
            connection.close()


def environment(api, name=ENVIRONMENT):
    path = f"environments/{name}"
    data = api.request("GET", path)
    rules = data["protection_rules"]
    require(data["name"] == name and positive(data["id"])
            and isinstance(rules, list) and len(rules) == 2, "Missing or unexpected Environment protection")
    by_type = {rule["type"]: rule for rule in rules}
    require(by_type.keys() == {"required_reviewers", "branch_policy"},
            "Expected one required-reviewer rule and one branch-policy rule")
    rule = by_type["required_reviewers"]
    branch_rule = by_type["branch_policy"]
    require(positive(branch_rule["id"]) and branch_rule["id"] != rule["id"], "Invalid branch-policy rule ID")
    reviewers = rule["reviewers"]
    require(positive(rule["id"]) and rule["prevent_self_review"] is True
            and isinstance(reviewers, list) and len(reviewers) == 1 and reviewers[0]["type"] == "User"
            and account(reviewers[0]["reviewer"]) == OWNER_ACCOUNT,
            "Expected the owner as sole required reviewer, with self-review blocked")
    # GitHub's documented REST response omits this switch. The operator must
    # disable bypass in Settings and verify its behavior before any rollout.
    require(data.get("can_admins_bypass", False if name == ENVIRONMENT else None) is False,
            "Administrator bypass is enabled or unverified")
    settings = data["deployment_branch_policy"]
    require(isinstance(settings, dict) and settings.keys() == {"protected_branches", "custom_branch_policies"}
            and settings["protected_branches"] is False and settings["custom_branch_policies"] is True,
            "Expected a custom Environment branch policy")
    policies = api.request("GET", f"{path}/deployment-branch-policies")
    branches = policies["branch_policies"]
    require(positive(policies["total_count"]) and policies["total_count"] == 1
            and isinstance(branches, list) and len(branches) == 1, "Unexpected Environment refs")
    branch = branches[0]
    # Older examples omit the type. Require explicit proof this is a branch.
    require(branch["name"] == "main" and branch.get("type") == "branch" and positive(branch["id"]),
            "Environment must allow only the main branch")
    timestamp(data["updated_at"])
    return {"id": data["id"], "rule_id": rule["id"], "branch_rule_id": branch_rule["id"],
            "branch_id": branch["id"], "updated_at": data["updated_at"]}


def run_identity(run, number, sha, workflow, actor):
    path = f".github/workflows/{workflow}"
    # The REST examples include a ref suffix and may qualify the path with the repository.
    main_paths = (path, f"{path}@main", f"{REPO}/{path}@main")
    require(run["id"] == number and run["head_sha"] == sha and run["run_attempt"] == 1
            and run["head_branch"] == "main" and run["event"] == "workflow_dispatch"
            and run["path"] in main_paths
            and run["repository"]["full_name"] == REPO and run["head_repository"]["full_name"] == REPO
            and account(run["actor"]) == actor and account(run["triggering_actor"]) == actor,
            "Workflow run identity or actor changed")


def review_environment(scope):
    if scope["simulation"] is True:
        require(scope["workflow"] == ORIGIN and scope["channel"] == "edge", "Invalid synthetic review scope")
        return ENVIRONMENT
    if scope["channel"] == "operational-probe":
        require(scope["workflow"] == OPERATIONAL_PROBE and scope["simulation"] is False
                and scope["digest"] == DIGEST, "Invalid operational probe scope")
        return PUBLICATION_ENVIRONMENT
    require(scope["simulation"] is False and scope["channel"] in PUBLICATION_WORKFLOWS
            and PUBLICATION_WORKFLOWS[scope["channel"]] == scope["workflow"],
            "Invalid publication review scope")
    return PUBLICATION_ENVIRONMENT


def origin_live(api, scope):
    review_environment(scope)
    run = api.request("GET", f"actions/runs/{scope['run']}")
    run_identity(run, scope["run"], scope["sha"], scope["workflow"], OWNER_ACCOUNT)
    require(run["status"] == "in_progress" and run["conclusion"] is None, "Original run is no longer active")
    branch = api.request("GET", "git/ref/heads/main")
    require(branch["ref"] == "refs/heads/main" and branch["object"]["sha"] == scope["sha"],
            "main moved since the candidate was prepared")


def dispatch(api, request, markdown):
    raw = markdown.encode()
    require(len(raw) <= 32 * 1024 and hashlib.sha256(raw).hexdigest() == request["summary_sha256"],
            "Review summary changed or exceeds the dispatch budget")
    scope = request["scope"]
    data = api.request("POST", f"actions/workflows/{REVIEW}/dispatches", payload={
        "ref": "main",
        "inputs": {"origin": str(scope["run"]), "request": fingerprint(request),
                   "kind": "synthetic" if review_environment(scope) == ENVIRONMENT else "publication",
                   "deadline": str(request["decision_deadline"]), "summary": markdown,
                   "summary_sha256": request["summary_sha256"]},
    })
    number = data["workflow_run_id"]
    require(positive(number) and number != scope["run"]
            and data["html_url"] == f"https://github.com/{REPO}/actions/runs/{number}"
            and data["run_url"] == f"https://api.github.com/repos/{REPO}/actions/runs/{number}",
            "Dispatch did not return an exact review run")
    return number


class ReviewTitlePending(ValueError):
    """The exact dispatched run is queued and its title may still be initializing."""


def review_run(api, request, number, *, allow_title_lag=False):
    scope = request["scope"]
    run = api.request("GET", f"actions/runs/{number}")
    run_identity(run, number, scope["sha"], REVIEW, BOT)
    require(request["requested_at"] <= timestamp(run["created_at"]) < request["decision_deadline"],
            "Review run was created outside the decision window")
    title = run["display_title"]
    prefix = "CRITICAL pilot" if review_environment(scope) == ENVIRONMENT else "CRITICAL publication"
    if title != f"{prefix} / {scope['run']} / {fingerprint(request)}":
        if (allow_title_lag and title == WORKFLOW_NAME
                and run["status"] == "queued" and run["conclusion"] is None):
            raise ReviewTitlePending("Queued review run title does not yet match the request")
        raise ValueError("Review run title does not match the request")
    return run


def native_decision(api, number, protection, state, name=ENVIRONMENT):
    history = api.request("GET", f"actions/runs/{number}/approvals")
    require(isinstance(history, list) and len(history) == 1, "Expected exactly one native review")
    entry = history[0]
    environments = entry["environments"]
    require(entry["state"] == state and account(entry["user"]) == OWNER_ACCOUNT
            and isinstance(entry["comment"], str)
            and (state == "rejected" or entry["comment"] == "")  # Bypass uses a description.
            and len(environments) == 1 and environments[0]["id"] == protection["id"]
            and environments[0]["name"] == name,
            "Missing exact owner decision, wrong Environment or possible bypass")
    return {"owner": OWNER, "owner_id": OWNER_ID, "environment": name,
            "environment_id": protection["id"], "state": state}


class Rejected(ValueError):
    def __init__(self, evidence):
        super().__init__("Review ended with an owner rejection")
        self.evidence = evidence


def await_review(api, request, number, protection, *, now=time.time, sleep=time.sleep):
    deadline = request["decision_deadline"]
    elapsed_deadline = time.monotonic() + max(0, deadline - now())

    def remaining():
        return min(deadline - now(), elapsed_deadline - time.monotonic())

    first_read = True
    while remaining() > 0:
        try:
            run = review_run(api, request, number, allow_title_lag=first_read)
        except ReviewTitlePending as error:
            print(f"{error}. Rechecking the dispatched run once.", flush=True)
            first_read = False
            sleep(max(0, min(5, remaining())))
            continue
        first_read = False
        if run["status"] == "completed":
            conclusion = run["conclusion"]
            require(conclusion in ("success", "failure"), f"Review ended with {conclusion}")
            name = review_environment(request["scope"])
            require(environment(api, name) == protection, "Environment changed during review")
            state = "approved" if conclusion == "success" else "rejected"
            decision = native_decision(api, number, protection, state, name)
            observed = now()
            require(remaining() > 0, "Review decision window expired")
            evidence = {"request": request, "request_sha256": fingerprint(request), "review_run": number,
                        "review_attempt": 1, "protection": protection, "decision": decision,
                        "observed_at": observed}
            if conclusion == "failure":
                raise Rejected(evidence)
            return {**evidence, "valid_until": observed + PROMOTION_SECONDS}
        require(run["status"] in {"queued", "requested", "waiting", "pending", "in_progress"}
                and run["conclusion"] is None, "Unexpected review status")
        sleep(max(0, min(INTERVAL, remaining())))
    raise ValueError("Review decision window expired")


def recheck(api, request, receipt, scope, number, *, now=time.time):
    observed = receipt["observed_at"]
    require(request["scope"] == scope and receipt["request"] == request
            and receipt["request_sha256"] == fingerprint(request)
            and receipt["review_run"] == number and receipt["review_attempt"] == 1,
            "The reviewed candidate or request changed")
    require(request["requested_at"] <= observed < request["decision_deadline"]
            and receipt["valid_until"] == observed + PROMOTION_SECONDS
            and observed <= now() < receipt["valid_until"], "Promotion window expired")
    origin_live(api, scope)
    run = review_run(api, request, number)
    require(run["status"] == "completed" and run["conclusion"] == "success", "Review is no longer valid")
    protection = receipt["protection"]
    name = review_environment(scope)
    require(environment(api, name) == protection, "Environment changed after review")
    require(native_decision(api, number, protection, "approved", name) == receipt["decision"], "Native decision changed")
    require(observed <= now() < receipt["valid_until"], "Promotion window expired during verification")


def context(env, *, workflow=ORIGIN, channel="edge", digest=DIGEST):
    sha = env["GITHUB_SHA"]
    require(env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
            and env["GITHUB_REF"] == "refs/heads/main" and env["GITHUB_WORKFLOW_SHA"] == sha
            and env["GITHUB_WORKFLOW_REF"] == f"{REPO}/.github/workflows/{workflow}@refs/heads/main"
            and env["GITHUB_RUN_ATTEMPT"] == "1" and env["GITHUB_ACTOR_ID"] == str(OWNER_ID)
            and env["GITHUB_ACTOR"] == env["GITHUB_TRIGGERING_ACTOR"] == OWNER
            and re.fullmatch(r"[a-f0-9]{40}", sha)
            and re.fullmatch(r"[1-9][0-9]*", env["GITHUB_RUN_ID"]), "Expected a fresh owner dispatch on main")
    scope = {"repository": REPO, "channel": channel, "sha": sha, "workflow": workflow,
             "run": int(env["GITHUB_RUN_ID"]), "attempt": 1, "digest": digest, "simulation": workflow == ORIGIN}
    review_environment(scope)
    return scope


def findings(report):
    return {(v["VulnerabilityID"], v["PkgName"], v["InstalledVersion"],
             (v.get("FixedVersion") or "").strip(), row["Target"])
            for row in report["Results"] for v in row.get("Vulnerabilities", [])
            if v["Severity"] == "CRITICAL"}


def candidate(directory, identity):
    # All gates run before counting CRITICAL and again before each simulated
    # write. These check synthetic evidence only, not actual license compliance.
    raw = {name: (directory / f"{name}.json").read_bytes()
           for name in (*CHECKS, "trivy", "reference")}
    for name in CHECKS:
        require(json.loads(raw[name]) == {"simulation": True, "digest": identity["digest"], "status": "passed"},
                f"Synthetic {name} gate failed")
    validate = runpy.run_path(str(Path(__file__).with_name("validate-trivy-image-report.py")))["validate"]
    report = json.loads(raw["trivy"])
    fixed, unfixed = validate(report, IMAGE, UBUNTU, identity["digest"], include_high=True)
    reference = json.loads(raw["reference"])
    validate(reference, IMAGE, UBUNTU, BASELINE, include_high=True)
    scope = {**identity, "evidence_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()},
             "reference_digest": BASELINE}
    return scope, fixed + unfixed, findings(report), findings(reference)


def write_json(path, value):
    with path.open("x", encoding="utf-8") as file:
        json.dump(value, file, sort_keys=True, indent=2)
        file.write("\n")


def describe(scope, current, previous, deadline):
    synthetic = scope["simulation"]
    title = ("Synthetic Edge CRITICAL review / Revisión CRITICAL Edge simulada" if synthetic
             else "CRITICAL publication review / Revisión CRITICAL de publicación")
    reference = scope.get("reference_digest")
    lines = [f"## {title}", "",
             f"- Repository / Repositorio: `{scope['repository']}`",
             f"- Channel / Canal: `{scope['channel']}`",
             f"- Commit / SHA: `{scope['sha']}`",
             f"- Original run / Ejecución: `{scope['run']}`, attempt / intento `1`",
             f"- Candidate digest / Digest candidato: `{scope['digest']}`",
             (f"- Reference digest / Digest de referencia: `{reference}`" if reference else
              "- No verified reference for comparison / Sin referencia verificada para comparar"),
             f"- Decide by / Decide antes de: **{utc(deadline)}**",
             ("- Scope / Alcance: this candidate and attempt, simulated writes only / solo escrituras simuladas de este candidato e intento."
              if synthetic else "- Scope / Alcance: only the listed CRITICAL findings, candidate and attempt / "
              "solo los hallazgos CRITICAL indicados, este candidato y este intento."),
             "", "Change / Cambio | Vulnerability | Component / Componente | Installed / Instalada | Patch / Parche | Target",
             "--- | --- | --- | --- | --- | ---"]
    changes = (("New / Nueva", current - previous), ("Unchanged / Igual", current & previous),
               ("Removed / Retirada", previous - current)) if reference else (("Current / Actual", current),)
    for change, rows in changes:
        for vid, component, installed, fixed, target in sorted(rows):
            cells = (vid, component, installed, fixed or "None listed / No consta", target)
            escaped = [html.escape(cell).translate(str.maketrans({"|": "&#124;", "[": "&#91;", "]": "&#93;", "\n": " ", "\r": " "})) for cell in cells]
            lines.append(" | ".join([change, *escaped]))
    lines.extend(["", "### Evidence / Evidencias", "",
                  "Download the report and gate evidence from the original run’s **Artifacts** / Descarga el informe y las evidencias en **Artifacts** de la ejecución original.", ""])
    lines.extend(f"- `{name if name.endswith('.json') else name + '.json'}`: `sha256:{digest}`" for name, digest in scope["evidence_sha256"].items())
    return "\n".join(lines) + "\n"


def reason_for(finding_count):
    return {
        "en": f"Exercise a one-attempt Edge decision for {finding_count} synthetic CRITICAL findings "
              "in coreutils against the listed reference. The synthetic candidate still lacks patch 1.1. "
              "Approval allows only four simulated writes after rechecking the independent gates.",
        "es": f"Ensayar una decisión Edge de un solo intento para {finding_count} hallazgos CRITICAL sintéticos "
              "en coreutils frente a la referencia indicada. Al candidato sintético aún le falta el parche 1.1. "
              "La aprobación permite solo cuatro escrituras simuladas tras revalidar las guardas independientes.",
    }


def cleanup(api, request, number):
    try:
        # Never cancel a run based on an unverified dispatch response.
        run = review_run(api, request, number)
        if run["status"] != "completed":
            api.request("POST", f"actions/runs/{number}/cancel", status=202)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as error:
        print(f"Review cleanup could not be confirmed: {error}", file=sys.stderr)


def prepare(directory, evidence, identity, summary):
    evidence.mkdir()
    scope, count, current, previous = candidate(directory, identity)
    requested = int(time.time())
    request = {"schema": 1, "scope": scope, "requested_at": requested,
               "decision_deadline": requested + DECISION_SECONDS if count else None,
               "reason": reason_for(count) if count else None}
    if count:
        markdown = describe(scope, current, previous, request["decision_deadline"])
        markdown += "\n### Proposed reason / Motivo propuesto\n\n"
        markdown += "".join(f"- {reason}\n" for reason in request["reason"].values())
        raw = markdown.encode()
        request["summary_sha256"] = hashlib.sha256(raw).hexdigest()
        with (evidence / "review.md").open("xb") as file:
            file.write(raw)
        summary.write(markdown)
    else:
        summary.write("No CRITICAL. No human review required. Only simulated writes are possible.\n")
    write_json(evidence / "request.json", request)


def simulate(directory, evidence, identity, summary, api_factory):
    request = json.loads((evidence / "request.json").read_bytes())
    scope, count, _, _ = candidate(directory, identity)
    require(scope == request["scope"], "Candidate changed after the review summary was prepared")
    operations = ("content push", "commit alias", "edge alias", "edge-amd64 alias")
    if not count:
        require(request["decision_deadline"] is None and request["reason"] is None,
                "A clean candidate cannot have a review request")
        for operation in operations:
            require(candidate(directory, identity)[0] == scope, "Clean candidate changed")
            print(f"Simulated write: {operation}")
        return
    require(request["reason"] == reason_for(count)
            and request["decision_deadline"] == request["requested_at"] + DECISION_SECONDS
            and request["requested_at"] <= time.time() < request["decision_deadline"],
            "Review request is invalid or expired")
    api = api_factory()
    receipt = wait_for_decision(request, evidence, summary, api)
    for operation in operations:
        recheck(api, request, receipt, candidate(directory, identity)[0], receipt["review_run"])
        print(f"Simulated write: {operation}")


def wait_for_decision(request, evidence, summary, api):
    scope = request["scope"]
    protection = environment(api, review_environment(scope))
    origin_live(api, scope)
    require(time.time() < request["decision_deadline"], "Review request expired before dispatch")
    number = dispatch(api, request, (evidence / "review.md").read_bytes().decode())
    try:
        write_json(evidence / "review-run.json", {"id": number})
        print(f"Review run: https://github.com/{REPO}/actions/runs/{number}", flush=True)
        summary.write(f"\n[Review / Revisar](https://github.com/{REPO}/actions/runs/{number})\n")
        receipt = await_review(api, request, number, protection)
        write_json(evidence / "receipt.json", receipt)
        return receipt
    except Rejected as error:
        write_json(evidence / "rejection.json", error.evidence)
        raise
    finally:
        if not (evidence / "receipt.json").exists():
            cleanup(api, request, number)


def main():
    mode, directory, evidence = sys.argv[1:]
    directory, evidence = Path(directory), Path(evidence)
    identity = context(os.environ)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        if mode == "prepare":
            prepare(directory, evidence, identity, summary)
        elif mode == "simulate":
            simulate(directory, evidence, identity, summary, lambda: API(os.environ["GH_TOKEN"]))
        elif mode == "cancel":
            run_file = evidence / "review-run.json"
            if run_file.exists() and not (evidence / "receipt.json").exists():
                request = json.loads((evidence / "request.json").read_bytes())
                number = json.loads(run_file.read_bytes())["id"]
                require(positive(number) and number != identity["run"]
                        and all(request["scope"][key] == value for key, value in identity.items()),
                        "Unexpected cleanup target")
                cleanup(API(os.environ["GH_TOKEN"]), request, number)
        else:
            raise ValueError("Unknown pilot mode")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as error:
        sys.exit(f"Review blocked: {error}")
