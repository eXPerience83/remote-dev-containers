#!/usr/bin/env python3
"""Exercise the actual Trivy report gate and its compatible wrapper."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

GATE = Path(__file__).resolve().with_name("enforce-trivy-gate.sh")


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_real_trivy_report_gate() -> None:
    """Exercise the real gate with complete and truncated package inventories."""
    base = "ghcr.io/experience83/remote-dev-base@sha256:" + "a" * 64
    runtime = "ghcr.io/experience83/remote-dev@sha256:" + "b" * 64

    binary_root_names = {
        "actionlint": "github.com/rhysd/actionlint",
        "shfmt": "mvdan.cc/sh/v3",
        "uv": "uv", "uvx": "uv",
        "yq": "github.com/mikefarah/yq/v4",
        "pebble": "github.com/canonical/pebble",
        "gh": "github.com/cli/cli/v2",
    }
    def entry(target: str, kind: str, klass: str, name: str) -> dict:
        return {"Target": target, "Class": klass, "Type": kind,
                "Packages": [{"Name": binary_root_names.get(name, name),
                              "Version": "1.0", "Relationship": "root"}],
                "Vulnerabilities": []}

    os_result = entry(base + " (ubuntu 26.04)", "ubuntu", "os-pkgs", "coreutils")
    node_result = entry("Node.js", "node-pkg", "lang-pkgs", "npm")
    python_result = entry("Python", "python-pkg", "lang-pkgs", "pip")
    binaries = [
        entry(target, kind, "lang-pkgs", tool)
        for kind, tool, target in (
            ("gobinary", "actionlint", "opt/remote-dev/mise/installs/actionlint/1/actionlint"),
            ("gobinary", "shfmt", "opt/remote-dev/mise/installs/shfmt/1/shfmt"),
            ("rustbinary", "uv", "opt/remote-dev/mise/installs/uv/1/uv"),
            ("rustbinary", "uvx", "opt/remote-dev/mise/installs/uv/1/uvx"),
            ("gobinary", "yq", "opt/remote-dev/mise/installs/yq/1/yq"),
            ("gobinary", "pebble", "usr/bin/pebble"),
            ("gobinary", "gh", "usr/local/bin/gh"),
        )
    ]
    complete = [os_result, node_result, python_result, *binaries]
    clean = {"SchemaVersion": 2, "ArtifactName": base,
             "ArtifactType": "container_image",
             "Metadata": {"OS": {"Family": "ubuntu", "Name": "26.04"},
                          "RepoDigests": [base]},
             "Results": complete}
    vuln = {"Severity": "CRITICAL", "FixedVersion": "2.0",
            "PkgName": "coreutils", "VulnerabilityID": "CVE-SYNTHETIC-1",
            "InstalledVersion": "1.0", "Status": "fixed"}
    critical = {**clean, "Results": [{**os_result, "Vulnerabilities": [vuln]},
                                      *complete[1:]]}
    no_fix = json.loads(json.dumps(critical))
    no_fix["Results"][0]["Vulnerabilities"][0].update(
        {"FixedVersion": "", "Status": "affected"})
    inconsistent = json.loads(json.dumps(critical))
    inconsistent["Results"][0]["Vulnerabilities"][0]["FixedVersion"] = "   "
    cases = (
        ("empty placeholder", {}, False, base),
        ("wrong artifact type", {**clean, "ArtifactType": "filesystem"}, False, base),
        ("cross-image substitution", clean, False, runtime),
        ("wrong RepoDigests", {**clean, "Metadata": {"OS": clean["Metadata"]["OS"],
                                                      "RepoDigests": [runtime]}}, False, base),
        ("empty Results", {**clean, "Results": []}, False, base),
        ("missing Results", {k: v for k, v in clean.items() if k != "Results"}, False, base),
        ("missing OS coverage", {**clean, "Results": complete[1:]}, False, base),
        ("missing language coverage", {**clean, "Results": [os_result]}, False, base),
        ("truncated real-like scan (Ubuntu Node)", {**clean,
             "Results": [os_result, node_result]}, False, base),
        ("missing package evidence", {**clean, "Results": [
            {k: v for k, v in os_result.items() if k != "Packages"},
            *complete[1:]]}, False, base),
        ("missing Go tool", {**clean, "Results": [
            x for x in complete if not x["Target"].endswith("/gh")]}, False, base),
        ("missing Rust inventory", {**clean, "Results": [
            x for x in complete if x["Type"] != "rustbinary"]}, False, base),
        ("HIGH-only truncated severity", {**clean, "Results": [
            {**os_result, "Vulnerabilities": [{**vuln, "Severity": "HIGH"}]},
            *complete[1:]]}, False, base),
        ("wrong Ubuntu target", {**clean, "Results": [
            {**os_result, "Target": "alien:v20 (ubuntu 22.04)"},
            *complete[1:]]}, False, base),
        ("missing package version", {**clean, "Results": [
            {**os_result, "Packages": [{"Name": "coreutils"}]},
            *complete[1:]]}, False, base),
        ("gh inventoried as Rust", {**clean, "Results": [
            *complete[:-1], {**complete[-1], "Type": "rustbinary",
                              "Target": "tmp/gh",
                              "Packages": [{"Name": "uv", "Version": "1.0",
                                            "Relationship": "root"}]}]}, False, base),
        ("gh wrong root library", {**clean, "Results": [
            *complete[:-1], {**complete[-1], "Packages": [
                {"Name": "uv", "Version": "1.0", "Relationship": "root"}]}]}, False, base),
        ("empty scan result", {**clean, "Results": [{}, *complete[1:]]}, False, base),
        ("bad severity", {**clean, "Results": [
            {**os_result, "Vulnerabilities": [{**vuln, "Severity": ""}]},
            *complete[1:]]}, False, base),
        ("untyped vulnerability", {**clean, "Results": [
            {**os_result, "Vulnerabilities": [{"FixedVersion": "2.0"}]},
            *complete[1:]]}, False, base),
        ("Ubuntu finding absent from inventory", {**clean, "Results": [
            {**os_result, "Vulnerabilities": [{**vuln, "PkgName": "absent",
                                                "FixedVersion": "", "Status": "affected"}]},
            *complete[1:]]}, False, base),
        ("wrong OS", {**clean, "Metadata": {"OS": {"Family": "debian", "Name": "13"},
                                            "RepoDigests": [base]}}, False, base),
        ("clean report with empty vulnerability lists", clean, True, base),
        ("fixable critical", critical, False, base),
        ("contradictory fixed status without fix", inconsistent, False, base),
        ("critical affected without fix", no_fix, True, base),
    )
    with tempfile.TemporaryDirectory(prefix="remote-dev-trivy-gate-") as directory:
        for label, report, allowed, expected in cases:
            path = Path(directory) / (label.replace(" ", "-").replace("/", "-") + ".json")
            path.write_text(json.dumps(report), encoding="utf-8")
            cmd = ["bash", str(GATE), "--expect-image=" + expected,
                   "--expect-ubuntu=26.04", "synthetic:" + str(path)]
            result = subprocess.run(cmd, capture_output=True, text=True,
                                    timeout=15, check=False)
            check((result.returncode == 0) == allowed,
                  "Trivy gate misclassified " + label + ": " +
                  (result.stdout + result.stderr)[-450:])

        path = Path(directory) / "clean.json"
        path.write_text(json.dumps(clean), encoding="utf-8")
        for image, ubuntu, diagnostic in (
            ("", "26.04", "invalid expected manifest ref"),
            (base, "", "missing expected Ubuntu release"),
        ):
            result = subprocess.run([
                sys.executable, str(GATE.with_name("validate-trivy-image-report.py")),
                str(path), "--expect-image", image, "--expect-ubuntu", ubuntu,
            ], capture_output=True, text=True, timeout=15)
            check(result.returncode != 0 and diagnostic in result.stdout,
                  "Trivy CLI failed to reject an empty option: " + diagnostic + "\n" +
                  result.stdout + result.stderr)

    with tempfile.TemporaryDirectory(prefix="remote-dev-trivy-published-") as directory:
        path = Path(directory) / "published.json"
        command = [sys.executable, str(GATE.with_name("validate-trivy-image-report.py")),
                   str(path), "--report-only", "--expect-image", runtime]
        published = {**clean, "ArtifactName": runtime,
                     "Metadata": {"OS": {"Family": "ubuntu", "Name": "24.04"},
                                  "RepoDigests": [runtime], "ImageID": "sha256:" + "d" * 64},
                     "Results": [{**os_result, "Target": runtime + " (ubuntu 24.04)"}, *complete[1:]]}
        for versions, valid in ((["24.04"], True), (["26.04"], False), ([], False), (["24.04", "26.04"], False)):
            env = ["REMOTE_DEV_UBUNTU_VERSION=" + version for version in versions]
            published["Metadata"]["ImageConfig"] = {"config": {"Env": env}}
            path.write_text(json.dumps(published))
            result = subprocess.run(command, capture_output=True, text=True, timeout=15)
            check((result.returncode == 0) == valid, result.stdout + result.stderr)

    with tempfile.TemporaryDirectory(prefix="remote-dev-trivy-local-") as directory:
        path = Path(directory)
        roles = ("remote-dev-base:local", "remote-dev:local")
        ids = ("sha256:" + "c" * 64, "sha256:" + "d" * 64)
        reports = []
        for image, image_id in zip(roles, ids, strict=True):
            report = path / (image.split(":")[0] + ".json")
            report.write_text(json.dumps({
                **no_fix, "ArtifactName": image,
                "Metadata": {"OS": clean["Metadata"]["OS"], "ImageID": image_id},
                "Results": [{**no_fix["Results"][0], "Target": image + " (ubuntu 26.04)"},
                            *complete[1:]],
            }), encoding="utf-8")
            reports.append(report)
        for report, image, image_id, allowed in (
            (reports[0], roles[0], ids[0], True),
            (reports[1], roles[1], ids[1], True),
            (reports[0], roles[1], ids[1], False),
            (reports[1], roles[1], ids[0], False),
        ):
            result = subprocess.run([
                sys.executable, str(GATE.with_name("validate-trivy-image-report.py")),
                str(report), "--expect-image", image, "--expect-local-id", image_id,
                "--expect-ubuntu", "26.04",
            ], capture_output=True, text=True, timeout=15)
            check((result.returncode == 0) == allowed, result.stdout + result.stderr)
        for allowed in (True, False):
            if not allowed:
                reports[1].write_text("{}", encoding="utf-8")
            result = subprocess.run(["bash", str(GATE), f"base:{reports[0]}",
                                     f"runtime:{reports[1]}"],
                                    capture_output=True, text=True, timeout=15)
            check((result.returncode == 0) == allowed, result.stdout + result.stderr)

        report = reports[0]
        command = [sys.executable, str(GATE.with_name("validate-trivy-image-report.py")),
                   str(report), "--expect-image", roles[0], "--expect-local-id", ids[0],
                   "--expect-ubuntu", "26.04"]
        for finding in (vuln, {**vuln, "Status": "affected", "FixedVersion": ""},
                        {**vuln, "Severity": "HIGH"}):
            local = json.loads(report.read_text())
            local["Results"][0]["Vulnerabilities"] = [finding]
            report.write_text(json.dumps(local))
            result = subprocess.run(command + ["--report-only"], capture_output=True, text=True, timeout=15)
            check(result.returncode == 0 and "::warning::" in result.stdout, result.stdout + result.stderr)
            high_fixes = int(finding["Severity"] == "HIGH" and bool(finding["FixedVersion"]))
            check(f"fixable HIGH={high_fixes}" in result.stdout, result.stdout)
            result = subprocess.run(command + ["--publication"], capture_output=True, text=True, timeout=15)
            check((result.returncode != 0) == (finding["Severity"] == "CRITICAL"), result.stdout)
        runtime = {**local, "ArtifactName": roles[1], "Metadata": {**local["Metadata"], "ImageID": ids[1]}}
        runtime["Results"] = [{**local["Results"][0], "Target": roles[1] + " (ubuntu 26.04)"},
                              *local["Results"][1:]]
        reports[1].write_text(json.dumps(runtime))
        local["Results"][0]["Vulnerabilities"] = []
        report.write_text(json.dumps(local))
        pair = command + ["--publication", "--runtime", str(reports[1]), ids[1]]
        result = subprocess.run(pair, capture_output=True, text=True, timeout=15)
        check(result.returncode == 0 and "::warning::" in result.stdout
              and "remote-dev:local. HIGH=1" in result.stdout, result.stdout + result.stderr)
        runtime["Results"][0]["Vulnerabilities"] = [vuln]
        reports[1].write_text(json.dumps(runtime))
        result = subprocess.run(pair, capture_output=True, text=True, timeout=15)
        check(result.returncode != 0 and "remote-dev:local. HIGH=0, CRITICAL=1" in result.stdout,
              result.stdout + result.stderr)
        for mode in ("--report-only", "--publication"):
            result = subprocess.run(command + [mode, "--expect-local-id", ids[1]], capture_output=True,
                                    text=True, timeout=15)
            check(result.returncode != 0, "wrong local image ID accepted")
            result = subprocess.run(command + [mode, "--expect-local-id", ids[0], "--expect-image", roles[1]],
                                    capture_output=True, text=True, timeout=15)
            check(result.returncode != 0, "wrong image accepted")
        report.write_text("{}")
        result = subprocess.run(command + ["--report-only"], capture_output=True, text=True, timeout=15)
        check(result.returncode != 0, "incomplete scan treated as informational")


def test_expiring_image_admission():
    import os
    from datetime import datetime, timedelta, timezone
    from unittest.mock import patch

    import critical_admission as gate

    repo = "eXPerience83/fixture"
    source = "a" * 40
    workflow = f"{repo}/.github/workflows/publish.yml@refs/heads/main"
    images = {"candidate": ["sha256:" + "b" * 64, "c" * 64]}
    scope = {"repository": repo, "workflow": workflow, "policy": source, "source": source,
             "run": "123", "attempt": 1, "issue": "9", "images": images}
    now = datetime.now(timezone.utc).replace(microsecond=0)
    expiry = (now + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = gate.fingerprint(scope)
    comment = {
        "id": 42, "user": {"id": gate.OWNER_ID, "login": gate.OWNER, "type": "User"},
        "author_association": "OWNER", "issue_url": f"https://api.github.com/repos/{repo}/issues/9",
        "body": f"Accept CRITICAL {digest} until {expiry} because synthetic test",
        "created_at": now.isoformat(), "updated_at": now.isoformat(),
    }

    def run(candidate=images, *, recheck=True):
        gate.approve(repo, ("publish.yml",), source, candidate, issue="9", recheck=recheck)

    def rejected(call):
        try:
            call()
        except ValueError:
            return
        raise AssertionError("Unexpected approval")

    with tempfile.TemporaryDirectory() as directory:
        env = {
            "RUNNER_TEMP": directory, "GITHUB_REPOSITORY": repo, "GITHUB_WORKFLOW_REF": workflow,
            "GITHUB_WORKFLOW_SHA": source, "GITHUB_SHA": source, "GITHUB_RUN_ID": "123",
            "GITHUB_RUN_ATTEMPT": "1", "GITHUB_ACTOR": gate.OWNER, "GITHUB_ACTOR_ID": str(gate.OWNER_ID),
            "GITHUB_TRIGGERING_ACTOR": gate.OWNER, "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REF": "refs/heads/main",
        }
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(gate, "read_comments") as read,
            patch.object(gate, "datetime", wraps=datetime) as clock,
        ):
            clock.now.return_value = now
            read.return_value = [comment]
            with patch.object(gate.time, "monotonic", side_effect=[0, 299, 300]):
                rejected(lambda: run(recheck=False))
            read.side_effect = gate.TemporaryUnavailable(301)
            rejected(lambda: run(recheck=False))
            read.side_effect = None
            read.return_value = [comment, comment]
            rejected(lambda: run(recheck=False))
            outsider = {**comment, "user": {**comment["user"], "id": 0}}
            with patch.object(gate.time, "sleep") as pause:
                read.side_effect = [
                    TimeoutError(), gate.TemporaryUnavailable(20), [outsider, comment],
                ]
                run(recheck=False)
                assert [call.args for call in pause.call_args_list] == [(15,), (20,)]
            read.side_effect = None
            read.return_value = comment
            run()
            for changed in ({"candidate": ["sha256:" + "d" * 64, "c" * 64]},
                            {"candidate": ["sha256:" + "b" * 64, "d" * 64]}):
                rejected(lambda changed=changed: run(changed))
            for key, value in (("GITHUB_RUN_ATTEMPT", "2"), ("GITHUB_RUN_ID", "124"),
                               ("GITHUB_ACTOR_ID", "0"), ("GITHUB_REF", "refs/heads/other")):
                with patch.dict(os.environ, {key: value}):
                    rejected(run)
            for changed in ({"user": None}, {"user": {**comment["user"], "id": 0}}, {"updated_at": expiry},
                            {"body": comment["body"] + "."}, {"issue_url": "other"}):
                read.return_value = {**comment, **changed}
                rejected(run)
            rejected(lambda: gate.decision(comment, digest, datetime.fromisoformat(expiry)))
            rejected(lambda: gate.decision({**comment, "body": comment["body"].split(" because")[0]}, digest, now))


if __name__ == "__main__":
    test_real_trivy_report_gate()
    test_expiring_image_admission()
    print("PASS: Trivy reports bind to the scanned image and enforce candidate coverage")
