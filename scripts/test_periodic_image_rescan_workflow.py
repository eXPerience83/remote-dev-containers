#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github/workflows/rescan-published-images.yml"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def require_text(text: str, needle: str, label: str) -> None:
    require(needle in text, f"missing {label}: {needle}")


def pinned_login_action_sha(workflow: str, label: str) -> str:
    """Require exactly one immutable docker/login-action v4 reference."""
    lines = [line for line in workflow.splitlines() if "docker/login-action" in line]
    require(len(lines) == 1, f"{label}: expected exactly one GHCR login action")
    match = re.fullmatch(
        r"[ \t]+(?:- )?uses: docker/login-action@([0-9a-f]{40}) # v4[ \t]*",
        lines[0],
    )
    require(match is not None, f"{label}: docker/login-action must use a full v4 commit SHA")
    return match.group(1)


def test_login_action_pin_parser() -> None:
    """Guard against future weak pins without locking tests to a specific digest."""
    sha = "a" * 40
    valid = f"      - uses: docker/login-action@{sha} # v4"
    require(pinned_login_action_sha(valid, "positive fixture") == sha, "valid SHA pin rejected")
    invalid = (
        "      - uses: docker/login-action@v4",
        "      - uses: docker/login-action@" + "a" * 39 + " # v4",
        "      - uses: docker/login-action@" + "g" * 40 + " # v4",
        f"      - uses: docker/login-action@{sha} # v5",
        valid + "\n" + valid,
        f"      # uses: docker/login-action@{sha} # v4",
    )
    for case in invalid:
        try:
            pinned_login_action_sha(case, "negative fixture")
        except AssertionError:
            continue
        raise AssertionError(f"unsafe docker/login-action pin accepted: {case!r}")


def test_notification_retry(text: str, *, retry: bool) -> None:
    """A delivered mention survives a failed body edit. A later recurrence still notifies."""
    script = textwrap.dedent(text.split("      - name: Create, update or close", 1)[1].split("run: |\n", 1)[1])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        evidence = root / "periodic-rescan-evidence"
        evidence.mkdir()
        state = evidence / "periodic-rescan-state.json"
        report = evidence / "periodic-rescan-alert.md"

        def scan(finding: str, run: int) -> str:
            fingerprint = finding * 64
            state.write_text(json.dumps({"actionable": True, "finding_fingerprint_sha256": fingerprint}))
            body = ("<!-- remote-dev-periodic-rescan-alert -->\n"
                    f"<!-- review-fingerprint:{fingerprint} -->\nRun {run}")
            report.write_text(body)
            return body

        issue = {"title": "[security] published image vulnerability alert",
                 "number": 123, "state": "open", "user": {"login": "github-actions[bot]"},
                 "body": scan("a", 41)}
        (root / "issues").write_text(json.dumps([issue]))
        gh = root / "gh"
        gh.write_text("""#!/bin/bash
set -euo pipefail
if [[ "$1" == api ]]; then
  if [[ "$*" == *"/comments?"* ]]; then
    jq -s '[.]' comments
  else
    cat issues
  fi
elif [[ "$2" == comment ]]; then
  jq -nc --arg body "$7" '{user:{login:"github-actions[bot]"},body:$body}' >> comments
elif [[ "$2" == edit ]]; then
  [[ ! -e fail-edit ]]
  [[ "$6" == --body-file ]]
  jq --rawfile body "$7" '.[0].body = $body' issues > updated
  mv updated issues
else
  exit 1
fi
""")
        gh.chmod(0o700)
        (root / "comments").touch()
        env = {"PATH": f"{root}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "fixture/remote",
               "GITHUB_RUN_ID": "42", "CHANNEL": "edge-amd64"}
        def check_delivery(count: int, expected: str) -> None:
            require(len((root / "comments").read_text().splitlines()) == count,
                    "unexpected notification count")
            require(json.loads((root / "issues").read_text())[0]["body"] == expected,
                    "wrong issue body after delivery")

        first = scan("b", 42)
        (root / "fail-edit").touch()
        failed = subprocess.run(["bash", "-c", script], cwd=root, env=env, capture_output=True)
        require(failed.returncode != 0, "edit should have failed")
        check_delivery(1, issue["body"])
        (root / "fail-edit").unlink()
        if retry:
            subprocess.run(["bash", "-c", script], cwd=root, env=env, check=True)
            check_delivery(1, first)
        # A can follow either a stale body or a successfully retried B.
        intervening = scan("a", 43)
        env["GITHUB_RUN_ID"] = "43"
        subprocess.run(["bash", "-c", script], cwd=root, env=env, check=True)
        check_delivery(2, intervening)
        recurrence = scan("b", 44)
        env["GITHUB_RUN_ID"] = "44"
        subprocess.run(["bash", "-c", script], cwd=root, env=env, check=True)
        check_delivery(3, recurrence)
        subprocess.run(["bash", "-c", script], cwd=root, env=env, check=True)
        check_delivery(3, recurrence)


def main() -> None:
    test_login_action_pin_parser()
    text = WORKFLOW.read_text(encoding="utf-8")
    test_notification_retry(text, retry=False)
    test_notification_retry(text, retry=True)

    require_text(text, 'cron: "23 4 * * 1"', "weekly schedule")
    require_text(text, "workflow_dispatch:", "manual dispatch")
    require("pull_request:" not in text, "rescan workflow must not run from pull_request")
    require("push:" not in text, "rescan workflow must not run from push")
    require_text(text, "permissions: {}", "deny-by-default workflow permissions")
    require(text.count("if: github.ref == 'refs/heads/main'") == 1, "scan main-branch guard")
    require_text(
        text,
        "github.ref == 'refs/heads/main' && !cancelled() && (needs.scan.result == 'success' || needs.scan.result == 'failure')",
        "writer main-branch/output guard",
    )

    require_text(text, "contents: read\n      packages: read", "scan read permissions")
    require_text(text, "contents: read\n      issues: write", "writer issue permissions")
    require("packages: write" not in text, "periodic rescan must never write packages")
    require("pull-requests: write" not in text, "periodic rescan must never write PRs")
    require("actions: write" not in text, "periodic rescan must never write Actions")

    # Published GHCR packages may require authentication even for read-only pulls.
    # Keep that auth confined to the main-only scan job, before digest resolution.
    scan_job = text.split("\n  reconcile-alert:", 1)[0]
    login_name = "      - name: Authenticate GHCR for read-only image rescans"
    resolve_name = "      - name: Resolve supported channel to exact digests"
    require(scan_job.count(login_name) == 1, "exactly one read-only GHCR login")
    require(scan_job.count(resolve_name) == 1, "exactly one digest resolve step")
    require(scan_job.index(login_name) < scan_job.index(resolve_name), "login must precede digest resolution")
    login_sha = pinned_login_action_sha(scan_job, "read-only GHCR rescan")
    # Renovate updates these references together. A full SHA is mandatory, but
    # testing one literal SHA would break every legitimate digest update.
    # Stable separates registry reads, package writes and Release writes.
    # Require a single synchronized login in each registry-facing job,
    # and no registry login in the duplicate-Release verification job.
    stable_relative = ".github/workflows/release-stable-amd64.yml"
    stable = (ROOT / stable_relative).read_text(encoding="utf-8")
    stable_jobs = re.split(r"(?m)^  ([a-z][a-z-]*):[ \t]*$", stable.split("\njobs:\n", 1)[1])
    jobs = dict(zip(stable_jobs[1::2], stable_jobs[2::2]))
    require(len(stable_jobs) == 9 and set(jobs) == {"validate", "verify-release", "publish", "finalize"},
            "unexpected Stable jobs")
    for job in ("validate", "publish", "finalize"):
        require(pinned_login_action_sha(jobs[job], f"{stable_relative}:{job}") == login_sha,
                f"{stable_relative}:{job}: docker/login-action SHA differs from periodic rescan")
        require_text(jobs[job], f"uses: docker/login-action@{login_sha} # v4\n        with:\n          registry: ghcr.io",
                     f"{stable_relative}:{job} GHCR login target")
    require("docker/login-action" not in jobs["verify-release"],
            "Stable Release verification must not receive registry auth")
    require(stable.count("docker/login-action") == 3, "unexpected Stable registry login outside expected jobs")
    for relative in (
        ".github/workflows/publish-edge-amd64.yml",
    ):
        workflow = (ROOT / relative).read_text(encoding="utf-8")
        require(
            pinned_login_action_sha(workflow, relative) == login_sha,
            f"{relative}: docker/login-action SHA differs from periodic rescan",
        )
    require_text(scan_job, "registry: ghcr.io", "fixed GHCR registry")
    require_text(scan_job, "username: ${{ github.actor }}", "GitHub actor identity")
    require_text(scan_job, "password: ${{ github.token }}", "scoped automatic token")
    require("docker/login-action@" not in text.split("\n  reconcile-alert:", 1)[1], "alert writer must not receive registry auth")

    require("remote-dev-base" not in text and "trivy-published-base" not in text,
            "only the public Runtime is scanned")
    require_text(
        text,
        'ghcr.io/experience83/remote-dev "$CHANNEL"',
        "runtime edge digest resolution",
    )
    require_text(
        text,
        "image-ref: ${{ steps.resolve.outputs.runtime_ref }}",
        "exact runtime scan reference",
    )
    require(text.count("cache: false") == 1, "Trivy scans must disable restored DB cache")
    require_text(text, "trivy --version > trivy-version.txt", "scanner/DB metadata capture")
    require_text(text, "retention-days: 30", "evidence retention")
    require(text.count("channel: [edge-amd64, stable-amd64]") == 2, "supported channel coverage")
    require(text.count("--report-only --expect-image") == 2 and "--publication" not in text,
            "monitoring must validate the exact digest without deciding publication")
    require("UBUNTU_VERSION" not in text and "versions.env" not in text,
            "published images must use their own Ubuntu release for validation")
    require(text.count("--kev ") == 2 and "kev.json" in text, "missing KEV revalidation")
    require_text(text, "gh issue comment", "notification on a materially changed finding")
    require_text(text, "review-fingerprint:", "deduplication of unchanged digests and findings")
    require_text(text, "@eXPerience83", "owner mention")

    require_text(
        text,
        "Revalidate evidence after crossing into write-capable job",
        "write-boundary revalidation",
    )
    require_text(text, "cmp \"$evidence/periodic-rescan-alert.md\"", "alert byte comparison")
    require_text(text, "cmp \"$evidence/periodic-rescan-state.json\"", "state byte comparison")
    require_text(
        text,
        "[security] published image vulnerability alert",
        "stable deduplicated issue title",
    )
    require_text(
        text,
        "<!-- remote-dev-periodic-rescan-alert -->",
        "managed issue marker",
    )
    require_text(text, "gh api --paginate", "pagination-safe issue enumeration")
    require_text(
        text,
        '"repos/${GITHUB_REPOSITORY}/issues?state=all&per_page=100"',
        "direct all-issue API enumeration",
    )
    require_text(text, "select(.pull_request == null)", "exclude pull requests from issue ownership")
    require("gh issue list" not in text, "managed issue lookup must not depend on search/index ranking")
    require_text(text, "gh issue create", "alert creation")
    require_text(text, "gh issue edit", "alert update")
    require_text(text, "gh issue reopen", "alert reopen")
    require_text(text, "gh issue close", "clean alert closure")
    require(text.index("gh issue reopen") < text.index("rescan-delivery:") <
            text.index("Identical findings") < text.index("gh issue comment") < text.index("gh issue edit"),
            "reopen unchanged findings without a false notification and commit changes after delivery")
    require(text.rindex("--report-only --expect-image") < text.index("gh issue create"),
            "revalidate each channel before issue writes")

    lowered = text.lower()
    for forbidden in (
        "docker push",
        "buildx build --push",
        ":stable",
        ":latest",
        "release-stable-amd64.yml",
        "gh workflow run",
        "docker buildx imagetools create",
    ):
        require(forbidden not in lowered, f"forbidden publication surface in rescan workflow: {forbidden}")

    print("Periodic image rescan workflow contract: OK")


if __name__ == "__main__":
    main()
