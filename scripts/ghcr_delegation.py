"""Offline review of a proposed manual delegation. No registry or writer entry point."""

import hashlib
import json
import re

from ghcr_retirement import OWNER, REPOSITORY, require


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def review(plan, mandate, preview, evidence, *, revision, scope, dispatch_id):
    """Compare trusted records, never interpret a dispatch input as evidence.

    The caller must independently verify provenance, the exact preview receipt,
    current external references and the writer lock. This offline prototype only
    checks their binding. It must not be used as approval or as an apply switch.
    """
    require(type(dispatch_id) is int and dispatch_id > 0, "Invalid dispatch")
    require(re.fullmatch(r"[a-f0-9]{40}", revision), "Invalid revision")
    require(scope == ("remote-dev", "remote-dev-base"), "Unexpected scope")
    require(mandate == {
        "owner": OWNER, "repository": REPOSITORY, "main": revision,
        "packages": list(scope), "policy": plan["retention_policy"],
        "mode": "manual-policy", "preview_required": True,
    }, "Missing or inconsistent owner mandate")
    require(plan["revision"] == revision and "simulation_only" not in plan, "Wrong plan")
    require(plan["retention_policy"] == {"minimum_age_days": 30}, "Unreviewed policy")
    require(set(plan["summary"]) == set(scope)
            and all(item["graph_complete"] is True for item in plan["summary"].values()),
            "Incomplete graph")
    payload = {k: v for k, v in plan.items() if k not in ("plan_sha256", "generated_at")}
    digest = fingerprint(payload)
    require(plan["plan_sha256"] == digest, "Plan hash differs")
    run = preview["id"]
    require(type(run) is int and 0 < run < dispatch_id, "Expected independent prior preview")
    require(preview == {
        "id": run, "repository": REPOSITORY, "workflow": ".github/workflows/ghcr-cleanup.yml",
        "event": "workflow_dispatch", "branch": "main", "revision": revision, "attempt": 1,
        "actor": OWNER, "triggering_actor": OWNER, "conclusion": "success",
        "mode": "preview", "plan_sha256": digest,
    }, "Preview receipt differs")
    for kind in ("references", "writers", "inventory", "recovery"):
        record = evidence[kind]
        require(record["revision"] == revision and record["preview"] == run
                and record["dispatch"] == dispatch_id and record["plan_sha256"] == digest
                and record["packages"] == list(scope)
                and re.fullmatch(r"[a-f0-9]{64}", record["verified_record_sha256"]),
                "Unbound independent evidence")
    require(len({record["verified_record_sha256"] for record in evidence.values()}) == 4,
            "Expected independent records")
    # This result is private review evidence, not an authorization token.
    return {"review_only": True, "plan_sha256": digest, "preview": run, "dispatch": dispatch_id,
            "mandate_sha256": fingerprint(mandate), "evidence_sha256": fingerprint(evidence)}
