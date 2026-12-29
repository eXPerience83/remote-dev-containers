#!/usr/bin/env python3
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github/workflows/publish-edge-amd64.yml"
RESOLVER = ROOT / "scripts/resolve-oci-platform-manifest.sh"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def require_text(text: str, needle: str, label: str) -> None:
    require(needle in text, f"missing {label}: {needle}")


def run_resolver(index: dict[str, object]) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory(prefix="remote-dev-oci-resolver-") as temp_dir:
        temp = Path(temp_dir)
        index_path = temp / "index.json"
        index_path.write_text(json.dumps(index), encoding="utf-8")
        docker_path = temp / "docker"
        docker_path.write_text(
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            "if [[ \"${1:-}\" == buildx && \"${2:-}\" == imagetools && \"${3:-}\" == inspect && \"${5:-}\" == --raw ]]; then\n"
            "  cat \"$FAKE_OCI_INDEX\"\n"
            "  exit 0\n"
            "fi\n"
            "echo 'unexpected fake docker invocation' >&2\n"
            "exit 64\n",
            encoding="utf-8",
        )
        docker_path.chmod(0o755)
        env = os.environ.copy()
        env["FAKE_OCI_INDEX"] = str(index_path)
        env["PATH"] = f"{temp}:{env['PATH']}"
        return subprocess.run(
            [
                "bash",
                str(RESOLVER),
                "ghcr.io/experience83/remote-dev@sha256:" + "1" * 64,
                "linux",
                "amd64",
            ],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )


def test_resolver_contract() -> None:
    runnable_digest = "sha256:" + "a" * 64
    runnable = {
        "mediaType": "application/vnd.oci.image.manifest.v1+json",
        "digest": runnable_digest,
        "platform": {"os": "linux", "architecture": "amd64"},
    }
    attestation = {
        "mediaType": "application/vnd.oci.image.manifest.v1+json",
        "digest": "sha256:" + "b" * 64,
        "platform": {"os": "unknown", "architecture": "unknown"},
        "annotations": {
            "vnd.docker.reference.type": "attestation-manifest",
            "vnd.docker.reference.digest": runnable_digest,
        },
    }
    index = {
        "schemaVersion": 2,
        "mediaType": "application/vnd.oci.image.index.v1+json",
        "manifests": [runnable, attestation],
    }
    result = run_resolver(index)
    require(result.returncode == 0, f"resolver rejected valid OCI index: {result.stderr}")
    require(
        result.stdout.strip() == f"ghcr.io/experience83/remote-dev@{runnable_digest}",
        "resolver did not return the unique runnable linux/amd64 child",
    )

    duplicate = dict(index)
    duplicate["manifests"] = [runnable, dict(runnable, digest="sha256:" + "c" * 64), attestation]
    result = run_resolver(duplicate)
    require(result.returncode != 0, "resolver must fail closed on duplicate runnable platform manifests")

    no_runnable = dict(index)
    no_runnable["manifests"] = [attestation]
    result = run_resolver(no_runnable)
    require(result.returncode != 0, "resolver must fail closed when no runnable platform manifest exists")

    wrong_root = dict(index)
    wrong_root["mediaType"] = "application/vnd.oci.image.manifest.v1+json"
    result = run_resolver(wrong_root)
    require(result.returncode != 0, "resolver must reject a root digest that is not an image index")


def named_workflow_step(workflow: str, name: str) -> str:
    """Return only the uniquely named job step, not text from neighboring steps."""
    marker = f"      - name: {name}\n"
    require(workflow.count(marker) == 1, f"expected exactly one workflow step: {name}")
    start = workflow.index(marker)
    end = workflow.find("\n      - ", start + len(marker))
    return workflow[start:] if end == -1 else workflow[start:end]


def validate_python_315_publisher_wiring(workflow: str) -> None:
    """Require the reviewed Python 3.15 pin in the owning metadata and build fields."""
    metadata = named_workflow_step(workflow, "Resolve image metadata")
    require_text(metadata, "id: metadata", "named metadata step id")
    _, separator, metadata_run = metadata.partition("\n        run: |\n")
    require(bool(separator), "image metadata step must have a run block")
    require_text(
        metadata_run,
        'echo "python_315_version=$PYTHON_315_VERSION" >> "$GITHUB_OUTPUT"',
        "Python 3.15 output inside the image metadata run block",
    )

    base = named_workflow_step(workflow, "Build untagged edge Remote Dev candidate")
    require_text(base, "id: runtime", "named runtime candidate step id")
    require_text(base, "file: ${{ runner.temp }}/Runtime.Dockerfile", "runtime candidate Dockerfile")
    _, separator, build_args = base.partition("\n          build-args: |\n")
    require(bool(separator), "runtime candidate step must declare build arguments")
    build_args = build_args.partition("\n          labels:")[0]
    require_text(
        build_args,
        'PYTHON_315_VERSION=${{ steps.metadata.outputs.python_315_version }}',
        "reviewed Python 3.15 pin inside runtime candidate build arguments",
    )


def validate_internal_base() -> None:
    dockerfile = subprocess.check_output(
        ["bash", "scripts/build-local.sh", "--publication-dockerfile"], cwd=ROOT, text=True)
    base = (ROOT / "images/base/Dockerfile").read_text().splitlines()
    runtime = (ROOT / "images/codex/Dockerfile").read_text().splitlines()
    base[3] += " AS internal_base"
    expected = base + ["", "FROM internal_base AS runtime"] + runtime[3:]
    require(dockerfile.splitlines() == expected, "publication must use both complete instruction sets")
    require(dockerfile.count("ARG SOURCE_ARCHIVE_PUBLICATION_CHECK=") == 2,
            "both build stages require fresh source checks")


def validate_trivy_db_cache_reuse(workflow: str) -> None:
    """Only the first scan restores the Actions cache; later scans reuse the local DB."""
    steps = (
        "Generate exact edge Remote Dev SPDX SBOM",
        "Scan exact edge Remote Dev candidate for critical vulnerabilities",
    )
    pin = "uses: aquasecurity/trivy-action@ed142fd0673e97e23eac54620cfb913e5ce36c25"
    for index, name in enumerate(steps):
        step = named_workflow_step(workflow, name)
        require_text(step, pin, f"exact pinned Trivy action in {name}")
        if index == 0:
            require("          cache:" not in step,
                    "first edge scan must restore/update DB using the Actions cache")
            require("skip-setup-trivy:" not in step,
                    "first edge scan must install the Trivy binary")
        else:
            require("          skip-setup-trivy: true" in step,
                    f"edge scan must reuse installed Trivy: {name}")
            require(step.count("          cache: false\n") == 1
                    and "          cache: true\n" not in step,
                    f"edge scan must reuse local DB without remote restore: {name}")


def validate_source_recovery_boundary() -> None:
    workflow = (ROOT / ".github/workflows/recover-edge-sources.yml").read_text(encoding="utf-8")
    inspect = workflow.split("  inspect:\n", 1)[1].split("  archive:\n", 1)[0]
    archive = workflow.split("  archive:\n", 1)[1].split("  after_archive:\n", 1)[0]
    after = workflow.split("  after_archive:\n", 1)[1]
    require("schedule:" not in workflow and "github.event_name == 'schedule'" not in inspect,
            "Edge recovery must not poll for incidents on a schedule")
    require("pull_request:" not in workflow and "actions/checkout@" not in workflow,
            "recovery must never execute a PR checkout")
    require("github.event_name == 'workflow_run'" in inspect and
            "github.event_name == 'workflow_dispatch'" not in inspect,
            "manual App verification must not authorize publication")
    require(workflow.count("secrets.SOURCE_RECOVERY_PRIVATE_KEY") == 1 and
            archive.count("secrets.SOURCE_RECOVERY_PRIVATE_KEY") == 1,
            "App secret belongs only to archive job")
    for job in (inspect, archive, after):
        require("permissions:\n      contents: read\n      actions: read\n" in job,
                "discovery and archive jobs must have read-only local permissions")
        require(not any(line.strip() in {"actions: write", "packages: write", "contents: write"}
                        for line in job.splitlines()), "no local write permission")
    require("packages: write" not in workflow and "contents: write" not in workflow,
            "recovery must not write packages or contents")
    require("github.actor_id == '16572400'" in archive and
            "github.triggering_actor == 'eXPerience83'" in archive,
            "only the owner can verify manually")
    require(archive.count("uses: actions/create-github-app-token@") == 1 and
            "repositories: third-party-sources" in archive and
            "permission-actions: write" in archive and "installation/repositories?per_page=100" in archive,
            "only one explicitly scoped App token, never a full-installation token")
    require("github.event_name == 'workflow_run' && needs.inspect.result" in archive,
            "only a verified failure event can request automatic archiving")
    require("steps.check.outputs.archive_run_id == needs.inspect.outputs.archive_run_id" in archive and
            "steps.check.outputs.source == needs.inspect.outputs.source" in archive and
            "steps.check.outputs.attempt == needs.inspect.outputs.attempt" in archive,
            "revalidate the same archive request before minting the dispatch token")
    require("X-GitHub-Api-Version: 2026-03-10" in archive and
            ".workflow_run_id" in archive and "deadline=$((SECONDS + 300))" in archive and
            archive.count("--method POST") == 1, "one dispatch, exact run and bounded wait")
    require("dry_run:$dry" in archive and "archive\" and .conclusion == \"skipped\"" in archive,
            "manual verification must skip archive writes")
    require("github.run_attempt == '1'" in inspect and "github.run_attempt == '1'" in archive and
            "github.event.workflow_run.event == 'workflow_dispatch'" in inspect and
            "github.event.workflow_run.actor.id == 16572400" in inspect and
            "github.event.workflow_run.run_attempt == 1" in inspect and
            "needs.inspect.outputs.archive_run_id == format('{0}', github.event.workflow_run.id)" in archive,
            "only the original owner dispatch can request the archive")
    require("needs.archive.outputs.archive_complete == 'true'" in after and
            'echo "archive_complete=true" >> "$GITHUB_OUTPUT"' in archive and
            'if [[ "$VERIFY_ONLY" == false ]]; then' in archive and
            "Recovery pending." in archive and
            "steps.check.outputs.ready_run_id == needs.inspect.outputs.archive_run_id" in after and
            "steps.check.outputs.run_id" not in after and
            "steps.check.outputs.source == needs.inspect.outputs.source" in after and
            "steps.check.outputs.attempt == needs.inspect.outputs.attempt" in after,
            "confirm the same incident before reporting recovery")
    require("Review the original incident before any new owner dispatch." in after and
            "github.run_attempt == '1'" in inspect,
            "source recovery ends with an owner handoff")
    require("github.event.workflow_run.triggering_actor.id == 16572400" in inspect and
            all(f"github.event.workflow_run.workflow_id == {workflow_id}" in inspect
                for workflow_id in (318911668, 436266769)),
            "only the owner's Edge or Stable workflow can wake recovery")
    require(all("publication_run: ${{ github.event.workflow_run.id }}" in job
                for job in (inspect, archive, after)) and
            "PUBLICATION_RUN: ${{ needs.inspect.outputs.archive_run_id }}" in archive and
            "publication_run:$incident,dry_run:$dry" in archive and
            '[[ -z "$PUBLICATION_RUN" ]]' in archive,
            "bind discovery, dispatch and verification to the original incident, except for manual dry runs")
    require("rerun" not in workflow and "\n      actions: write" not in workflow,
            "source recovery cannot restart an image publisher")
    pins = [line.split("@", 1)[1] for line in (inspect + archive + after).splitlines()
            if "uses: eXPerience83/third-party-sources/.github/actions/recover-edge@" in line]
    require(len(pins) == 3 and len(set(pins)) == 1 and len(pins[0]) == 40
            and all(c in "0123456789abcdef" for c in pins[0]), "shared decision must use one immutable pin")


def main() -> None:
    workflow = WORKFLOW.read_text(encoding="utf-8")
    trigger = workflow.split("\non:\n", 1)[1].split("\npermissions:", 1)[0].strip()
    require(trigger == """workflow_dispatch:
    inputs:
      critical_review_issue:
        description: "Optional issue for a live owner decision on this exact build"
        required: false
        type: string""", "only a manual Edge dispatch may start publication")
    require_text(workflow, "permissions:\n  contents: read", "read-only workflow default")
    require(workflow.count("packages: write") == 1, "write permission belongs to the publication job")
    require_text(workflow, "persist-credentials: false", "credential-free checkout")
    validate_python_315_publisher_wiring(workflow)
    validate_internal_base()
    validate_trivy_db_cache_reuse(workflow)
    test_resolver_contract()
    validate_source_recovery_boundary()
    print("Controlled Edge rebuild and OCI resolver: OK")


if __name__ == "__main__":
    main()
