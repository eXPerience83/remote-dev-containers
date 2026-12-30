#!/usr/bin/env python3
"""Bind a native CRITICAL decision to a validated local publication candidate."""

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import runpy
import sys
import time

import critical_review as review

EVIDENCE_FILES = (
    "trivy-publish-remote-dev.json",
    "sbom-publish-remote-dev.spdx.json",
    "ubuntu-sources-remote-dev.json",
    "ubuntu-source-archive-comparison.json",
    "chromium-evidence-publish-remote-dev.json",
)


def inspect_candidate(directory, identity, ubuntu):
    raw = {name: (directory / name).read_bytes() for name in EVIDENCE_FILES}
    report = json.loads(raw["trivy-publish-remote-dev.json"])
    trivy = runpy.run_path(str(Path(__file__).with_name("validate-trivy-image-report.py")))
    fixed, unfixed = trivy["validate"](report, review.IMAGE, ubuntu, identity["digest"], include_high=True)
    trivy["warn_findings"](review.IMAGE, report, fixed, unfixed)
    review.require(json.loads(raw["ubuntu-source-archive-comparison.json"])["status"] == "matched",
                   "Source archive verification did not pass")
    # The publisher has already validated each report. Bind those same bytes
    # to the review and compare them again before each registry write.
    scope = {**identity, "ubuntu": ubuntu,
             "evidence_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()}}
    return scope, fixed, unfixed, review.findings(report)


def gate(directory, evidence, identity, ubuntu, summary, api_factory):
    evidence.mkdir()
    scope, fixed, unfixed, findings = inspect_candidate(directory, identity, ubuntu)
    now = int(time.time())
    request = {"schema": 1, "scope": scope, "requested_at": now, "decision_deadline": None, "reason": None}
    if not (fixed or unfixed):
        review.write_json(evidence / "request.json", request)
        return

    request["decision_deadline"] = now + review.DECISION_SECONDS
    request["reason"] = {
        "en": f"Permit this exact candidate with {fixed} fixable and {unfixed} unfixed CRITICAL findings "
              "after the independent publication checks passed. Review the installed versions and patches below.",
        "es": f"Permitir este candidato exacto con {fixed} hallazgos CRITICAL con parche y {unfixed} sin parche "
              "tras superar los controles independientes. Revisa las versiones instaladas y los parches.",
    }
    text = review.describe(scope, findings, set(), request["decision_deadline"])
    text += "\n### Proposed reason / Motivo propuesto\n\n"
    text += "".join(f"- {reason}\n" for reason in request["reason"].values())
    raw = text.encode()
    request["summary_sha256"] = hashlib.sha256(raw).hexdigest()
    (evidence / "review.md").write_bytes(raw)
    summary.write(text)
    review.write_json(evidence / "request.json", request)
    review.wait_for_decision(request, evidence, summary, api_factory())


def recheck(directory, evidence, identity, ubuntu, api):
    request = json.loads((evidence / "request.json").read_bytes())
    scope, fixed, unfixed, _ = inspect_candidate(directory, identity, ubuntu)
    review.require(scope == request["scope"], "The publication candidate or its evidence changed")
    if not (fixed or unfixed):
        review.require(request["decision_deadline"] is None and request["reason"] is None,
                       "A clean candidate cannot reuse a review")
        review.origin_live(api, scope)
        return
    receipt = json.loads((evidence / "receipt.json").read_bytes())
    number = json.loads((evidence / "review-run.json").read_bytes())["id"]
    review.require(review.positive(number) and number != identity["run"], "Invalid review run")
    review.recheck(api, request, receipt, scope, number)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("gate", "recheck", "cancel"))
    parser.add_argument("channel", choices=review.PUBLICATION_WORKFLOWS)
    parser.add_argument("digest")
    parser.add_argument("ubuntu")
    args = parser.parse_args()
    evidence = Path(os.environ["RUNNER_TEMP"]) / "publication-critical-review"
    run_file = evidence / "review-run.json"
    if args.mode == "cancel" and (not run_file.exists() or (evidence / "receipt.json").exists()):
        return

    def api():
        return review.API(os.environ["GH_TOKEN"])

    identity = review.context(os.environ, workflow=review.PUBLICATION_WORKFLOWS[args.channel],
                              channel=args.channel, digest=args.digest)
    if args.mode == "gate":
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
            gate(Path.cwd(), evidence, identity, args.ubuntu, summary, api)
    elif args.mode == "recheck":
        recheck(Path.cwd(), evidence, identity, args.ubuntu, api())
    else:
        request = json.loads((evidence / "request.json").read_bytes())
        number = json.loads(run_file.read_bytes())["id"]
        review.require(review.positive(number) and number != identity["run"]
                       and all(request["scope"][key] == value for key, value in identity.items()),
                       "Unexpected cleanup target")
        review.cleanup(api(), request, number)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as error:
        sys.exit(f"Review blocked: {error}")
