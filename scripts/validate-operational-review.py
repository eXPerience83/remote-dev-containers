#!/usr/bin/env python3
"""Exercise the operational Environment with a synthetic, non-publication scope."""

import hashlib
import os
from pathlib import Path
import time

import critical_review as review


def main():
    expected = os.environ["EXPECTED_DECISION"]
    review.require(expected in ("approved", "rejected"), "Unexpected test decision")
    scope = review.context(os.environ, workflow=review.OPERATIONAL_PROBE, channel="operational-probe")
    evidence = Path(os.environ["RUNNER_TEMP"]) / "operational-probe"
    evidence.mkdir()
    prefix = "OPERATIONAL ENVIRONMENT TEST / ENSAYO DEL ENVIRONMENT OPERATIVO"
    message = (
        f"## {prefix}\n\n"
        "Synthetic request. No image, source archive, or publication authorization.\n\n"
        "Solicitud sintética. Sin imagen, archivo de fuentes ni autorización de publicación.\n\n"
        f"Expected native decision / Decisión nativa esperada: **{expected}**\n"
    )
    now = int(time.time())
    request = {
        "schema": 1, "scope": scope, "requested_at": now,
        "decision_deadline": now + review.DECISION_SECONDS,
        "summary_sha256": hashlib.sha256(message.encode()).hexdigest(),
    }
    review.write_json(evidence / "request.json", request)
    (evidence / "review.md").write_text(message, encoding="utf-8")
    api = review.API(os.environ["GH_TOKEN"])
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        summary.write(message)
        try:
            receipt = review.wait_for_decision(request, evidence, summary, api)
        except review.Rejected:
            review.require(expected == "rejected", "Expected approval but the owner rejected the test")
        else:
            review.require(expected == "approved", "Expected rejection but the owner approved the test")
            review.recheck(api, request, receipt, scope, receipt["review_run"])


if __name__ == "__main__":
    main()
