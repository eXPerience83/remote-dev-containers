#!/usr/bin/env python3
"""Validate the bounded Remote Dev image release-channel contract."""

from __future__ import annotations

import argparse
from pathlib import Path


class ContractError(RuntimeError):
    pass


def read(root: Path, relative: str) -> str:
    try:
        return (root / relative).read_text(encoding="utf-8")
    except OSError as exc:
        raise ContractError(f"unable to read {relative}: {exc}") from exc


def bounded(text: str, start: str, end: str | None, label: str) -> str:
    start_index = text.find(start)
    if start_index < 0:
        raise ContractError(f"{label}: missing start marker {start!r}")
    if text.find(start, start_index + len(start)) >= 0:
        raise ContractError(f"{label}: duplicate start marker {start!r}")
    if end is None:
        return text[start_index:]
    end_index = text.find(end, start_index + len(start))
    if end_index < 0:
        raise ContractError(f"{label}: missing end marker {end!r}")
    return text[start_index:end_index]


def active(block: str) -> str:
    return "\n".join(
        line for line in block.splitlines() if not line.lstrip().startswith("#")
    )


def require(block: str, expected: tuple[str, ...], label: str) -> None:
    for token in expected:
        if token not in block:
            raise ContractError(f"{label}: missing required token {token!r}")


def reject(block: str, forbidden: tuple[str, ...], label: str) -> None:
    for token in forbidden:
        if token in block:
            raise ContractError(f"{label}: forbidden token {token!r}")


def require_stable_dry_run(trigger: str) -> None:
    # The repository's deliberately bounded YAML layout has dry_run as the
    # final input. Require its actual boolean properties, not text elsewhere.
    lines = [line for line in bounded(trigger, "      dry_run:\n", None,
                                     "Stable dry_run input").splitlines() if line.strip()]
    if (len(lines) != 5 or lines[0] != "      dry_run:"
            or not lines[1].startswith("        description: ")
            or set(lines[2:]) != {"        required: false", "        type: boolean",
                                 "        default: false"}):
        raise ContractError("Stable dry_run must be optional boolean with default false")


def require_job_gate(block: str, expected: str, label: str) -> None:
    lines = [line for line in block.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    gates = [i for i, line in enumerate(lines) if line.startswith("    if:")]
    if len(gates) != 1 or lines[gates[0]] != "    " + expected:
        raise ContractError(f"{label}: expected exact job authorization condition")
    # A YAML plain scalar may fold a more-indented following line into if.
    if any(line.startswith("     ") for line in lines[gates[0] + 1:gates[0] + 2]):
        raise ContractError(f"{label}: job authorization condition must be a single line")


def validate_other_channels(root: Path) -> None:
    edge = read(root, ".github/workflows/publish-edge-amd64.yml")
    stable = read(root, ".github/workflows/release-stable-amd64.yml")
    retired = read(root, ".github/workflows/publish-amd64.yml")
    if retired != """name: Publish AMD64

# Retired historical publisher. Keep this path/ID disabled; never enable or
# rerun historical executions. No tag trigger or registry/release writes.
on:
  workflow_dispatch:

permissions: {}

jobs:
  retired:
    runs-on: ubuntu-latest
    steps:
      - run: |
          echo "Retired publisher; use Release Stable AMD64" >&2
          exit 1
""":
        raise ContractError("historical publisher must remain an inert retired workflow")

    edge_trigger = active(bounded(edge, "on:\n", "\npermissions:", "edge trigger"))
    if edge_trigger.strip() != """on:
  workflow_dispatch:
  workflow_call:
    inputs:
      beta_number:
        type: string
        required: true
      beta_dry_run:
        type: boolean
        default: true""":
        raise ContractError("Edge must be manually dispatched or called through the Beta contract")
    beta = active(read(root, ".github/workflows/publish-beta-amd64.yml"))
    require(beta, (
        "on:\n  workflow_dispatch:\n", "beta_number:\n", "type: boolean\n        default: true",
        "github.ref == 'refs/heads/main'", "github.run_attempt == 1", "github.actor_id == '16572400'",
        "github.actor == github.triggering_actor", "uses: ./.github/workflows/publish-edge-amd64.yml",
        "beta_number: ${{ inputs.beta_number }}", "beta_dry_run: ${{ inputs.dry_run }}",
    ), "Beta dispatch boundary")
    reject(beta, ("workflow_run:", "workflow_call:", "schedule:", "pull_request:", "push:", "secrets: inherit"),
           "Beta must be an owner dispatch")
    require(edge, ('/publish-beta-amd64.yml@refs/heads/main', 'beta-publication-policy.py preflight',
                   'PROJECT_CHANNEL=${{ steps.metadata.outputs.channel }}',
                   'name: beta-promotion-receipt-', 'if: inputs.beta_dry_run != true'),
            "shared Beta candidate and dry-run boundary")
    require(active(edge), ("jobs:\n  publish-edge:\n"
                   "    concurrency:\n      group: publish-edge-amd64\n"
                   "      cancel-in-progress: false\n",), "shared Edge and Beta publisher lock")
    beta_guard = active(bounded(edge, "      - name: Guard Beta version before building\n",
                               "      - name: Require local OCI index storage\n", "early Beta guard"))
    if beta_guard.strip() != """- name: Guard Beta version before building
        if: steps.metadata.outputs.channel == 'beta' && inputs.beta_dry_run != true
        env:
          GH_TOKEN: ${{ github.token }}
          PROJECT_VERSION: ${{ steps.metadata.outputs.project_version }}
        run: python3 scripts/beta-publication-policy.py guard "$PROJECT_VERSION"
""".strip():
        raise ContractError("Beta must reject existing versions before building, except in dry run")
    if not (edge.index("      - name: Resolve image metadata") <
            edge.index("      - name: Guard Beta version before building") <
            edge.index("      - name: Assemble the internal Base and Runtime stages")):
        raise ContractError("Beta registry guard must run between metadata and build")
    edge_guard = active(
        bounded(
            edge,
            "      - name: Require a fresh owner dispatch from main\n",
            "      - name: Validate repository configuration\n",
            "edge main guard",
        )
    )
    require(edge_guard, (
        '"$GITHUB_EVENT_NAME" != workflow_dispatch', '"$GITHUB_REF" != refs/heads/main',
        '"$GITHUB_RUN_ATTEMPT" != 1', '"$GITHUB_ACTOR_ID" != 16572400', '"$GITHUB_REPOSITORY" != eXPerience83/remote-dev-containers',
    ), "edge owner and main guard")
    for workflow, channel in ((edge, "edge"), (stable, "stable")):
        publish_channel = '"$PUBLICATION_CHANNEL"' if channel == "edge" else channel
        publication = bounded(workflow, "      - name: Assemble the internal Base and Runtime stages",
                              f"          bash scripts/promote-publication-indexes.sh {publish_channel}", channel)
        reject(publication, ("push=true", "push-by-digest", "docker push", "docker image push",
                             "continue-on-error:", "push: true", "remote-dev-base", "--base-index", "steps.base."), "premature or unchecked publication")
        for setting in ("outputs: type=image,store=true,push=false", "builder: default",
                        "provenance: mode=max", "sbom: true", "platforms: linux/amd64"):
            if publication.count(setting) != 1:
                raise ContractError(f"the publication build requires {setting}")
        required = ("scripts/validate-edge-publication-candidate.sh", "--publication-index",
                    "--internal-base", "scripts/check-ubuntu-source-archive.py",
                    "bash scripts/build-local.sh --publication-dockerfile > \"$RUNNER_TEMP/Runtime.Dockerfile\"",
                    "file: ${{ runner.temp }}/Runtime.Dockerfile", "tags: remote-dev:local",
                    "SOURCE_ARCHIVE_PUBLICATION_CHECK=${{ github.run_id }}-${{ github.run_attempt }}",
                    "--image-ref remote-dev:local", "pyspdxtools\" -i sbom-publish-remote-dev.spdx.json",
                    "scripts/review-publication-critical.py gate",
                    "jq -e '.status == \"matched\"' ubuntu-source-archive-comparison.json >/dev/null")
        require(publication, required, channel + " local publication gate")
        command = f'python3 scripts/review-publication-critical.py gate {publish_channel} "$REMOTE_DEV_DIGEST" "$UBUNTU_VERSION"'
        if publication.count("--publication-index") != 1 or publication.count(command + "\n") != 1:
            raise ContractError("the exact Runtime index requires native admission before publishing")
        reject(publication, ("CRITICAL_REVIEW_ISSUE",), "no alternate publication approval")
        if publication.count("severity: HIGH,CRITICAL") != 1:
            raise ContractError("the publication scan must include high and critical findings")
        gates = ("scripts/validate-edge-publication-candidate.sh", "--publication-index",
                 "scripts/check-ubuntu-source-archive.py", "scripts/review-publication-critical.py gate",
                 "ubuntu-source-archive-comparison.json >/dev/null")
        for step in publication.split("\n      - "):
            if any(gate in step for gate in gates):
                reject(step, ("||", "continue-on-error:", "set +e"), "conditional publication gate")
                if channel == "edge" and ("review-publication-critical.py gate" in step
                                          or "ubuntu-source-archive-comparison.json >/dev/null" in step):
                    require(step, ("\n        if: inputs.beta_dry_run != true\n",), "dry-run write boundary")
                elif "ubuntu-source-archive-comparison.json >/dev/null" not in step:
                    reject(step, ("\n        if:",), "conditional publication gate")
    promotion_script = read(root, "scripts/promote-publication-indexes.sh")
    require(promotion_script, (
        'python3 "$root/review-publication-critical.py" recheck "$channel" "${runtime_ref##*@}" "$UBUNTU_VERSION"',
        'for tag in "$@"; do\n    echo "Promoting $ref to: $repository:$tag"\n'
        '    recheck_admission\n    docker buildx imagetools create --prefer-index=false --metadata-file "$metadata" \\\n'
        '      --tag "$repository:$tag" "$ref"',
    ), "promotion admission")
    lines = promotion_script.splitlines()
    writes = [i for i, line in enumerate(lines) if line.strip().startswith(
        ("docker image push ", "docker buildx imagetools create "))]
    if len(writes) != 3 or any(lines[i - 1].strip() != "recheck_admission" for i in writes):
        raise ContractError("recheck the exact candidate before every registry write")
    stable_publisher = active(bounded(stable, "  publish:\n", "  finalize:\n", "stable publisher"))
    for workflow, gate in ((edge, "Promote one scanned"), (stable_publisher, "Guard stable promotion")):
        login = workflow.find("docker/login-action@")
        if (workflow.count("docker/login-action@") != 1 or
                not workflow.index("scripts/review-publication-critical.py gate") < login < workflow.index(gate)
                or not workflow.rindex("scripts/review-publication-critical.py gate")
                < workflow.index("bash scripts/promote-publication-indexes.sh")):
            raise ContractError("publisher login must follow local validation and precede registry access")
    edge_reports = active(bounded(edge, "      - name: Upload exact publication evidence\n",
                                  "      - name: Enforce critical vulnerability admission before export\n",
                                  "edge reports"))
    require(edge_reports, ("          name: ${{ steps.metadata.outputs.channel }}-publication-reports-${{ github.run_attempt }}\n",),
            "attempt-specific Edge reports")
    stable_trigger = active(bounded(stable, "on:\n", "\npermissions:", "stable trigger"))
    require(stable_trigger, ("workflow_dispatch:", "release_ref:\n", "        required: false\n        type: string\n", "dry_run:"), "stable trigger")
    reject(stable_trigger, ("release_tag:", "release_sha:", "accepted_edge_digest:"), "automatic Stable identity")
    event_lines = [line for line in stable_trigger.splitlines()[1:] if line.strip()]
    if (not event_lines or event_lines[0] != "  workflow_dispatch:"
            or any(not line.startswith("    ") for line in event_lines[1:])):
        raise ContractError("stable trigger must contain only workflow_dispatch")
    require_stable_dry_run(stable_trigger)
    require(stable, ('RELEASE_SHA: ${{ github.sha }}',
                     'release_tag: ${{ steps.release_identity.outputs.release_tag }}',
                     'edge_digest: ${{ steps.release_identity.outputs.edge_digest }}'), "automatic Stable identity")
    preflight = active(bounded(stable, "  validate:\n", "  verify-release:\n", "stable preflight"))
    require(preflight, ('contents: read', 'actions: read', 'packages: read', 'docker/login-action@', 'python3 scripts/stable-release-policy.py',
                        'bash scripts/validate-publication-source.sh stable',
                        'publication_authorized: ${{ steps.publication_boundary.outputs.authorized }}'), "stable preflight")
    permissions = bounded(preflight, "    permissions:\n", "    outputs:\n", "stable read permissions")
    if permissions.strip() != "permissions:\n      contents: read\n      actions: read\n      packages: read":
        raise ContractError("Stable validation must have exactly the three read permissions")
    reject(preflight.split("    steps:\n", 1)[0], ("\n    if:", "\n    continue-on-error:"), "stable validation job")
    policy_step = bounded(preflight, "      - name: Validate owner, current source, required CI and Edge\n",
                          "      - name: Validate repository configuration\n", "stable policy step")
    if policy_step.rstrip() != """      - name: Validate owner, current source, required CI and Edge
        id: release_identity
        env:
          GH_TOKEN: ${{ github.token }}
          RELEASE_REF: ${{ inputs.release_ref }}
        run: python3 scripts/stable-release-policy.py""":
        raise ContractError("Stable policy step must run and propagate failure")
    config_step = bounded(preflight, "      - name: Validate repository configuration\n",
                          "      - name: Authorize explicit publication\n", "stable configuration step")
    if config_step.rstrip() != """      - name: Validate repository configuration
        run: |
          bash scripts/validate-publication-source.sh stable""":
        raise ContractError("Stable configuration validation must run and propagate failure")
    boundary = bounded(preflight, "      - name: Authorize explicit publication\n",
                       None, "stable publication boundary")
    if boundary.rstrip() != """      - name: Authorize explicit publication
        id: publication_boundary
        run: |
          set -euo pipefail
          case "$DRY_RUN" in
            true) echo "authorized=false" >> "$GITHUB_OUTPUT" ;;
            false) echo "authorized=true" >> "$GITHUB_OUTPUT" ;;
            *) exit 1 ;;
          esac""":
        raise ContractError("Stable authorization must follow validation and reject invalid dry_run")
    reject(preflight, ("packages: write", "contents: write", "actions: write"), "stable preflight")
    gate = "if: github.run_attempt == '1' && inputs.dry_run == false && needs.validate.outputs.publication_authorized == 'true'"
    tag_job = active(bounded(stable, "  verify-release:\n", "  publish:\n", "stable tag job"))
    require(tag_job, ("needs: validate", "contents: write", "--mode verify-release"), "stable release verification")
    require_job_gate(tag_job, gate, "stable release verification")
    for job in ("  verify-release:\n", "  publish:\n", "  finalize:\n"):
        block = bounded(stable, job, None, "Stable job")
        require(block.split("    steps:\n", 1)[0], (
            'RELEASE_TAG: ${{ needs.validate.outputs.release_tag }}',
            'ACCEPTED_EDGE_DIGEST: ${{ needs.validate.outputs.edge_digest }}',
        ), "resolved Stable identity")
    reject(tag_job, ("packages: write", "actions: write", "packages: read", "docker/login-action@", "docker/setup-buildx-action@"), "stable tag job")
    publisher = active(bounded(stable, "  publish:\n", "  finalize:\n", "stable publisher"))
    require_job_gate(publisher, gate, "stable publisher")
    require(publisher, ("needs: [validate, verify-release]",
                        "python3 scripts/stable-release-policy.py",
                        'packages: write', '--tag "$RELEASE_TAG"',
                        'scripts/promote-publication-indexes.sh stable'), "stable publisher")
    reject(publisher, ("github.ref_name", "GITHUB_REF_NAME", "contents: write"), "stable publisher")
    checks = [i for i, line in enumerate(publisher.splitlines()) if "--mode require-tag" in line]
    lines = publisher.splitlines()
    markers = (
        "      - name: Build untagged stable Remote Dev candidate",
        "      - name: Guard stable promotion against overwrite or downgrade",
        "      - name: Promote one scanned digest to canonical stable tags",
    )
    if any(lines.count(marker) != 1 for marker in markers) or len(checks) != 1:
        raise ContractError("stable publisher must recheck authorization before promotion")
    build, guard, promote = (lines.index(marker) for marker in markers)
    writes = [i for i, line in enumerate(lines) if "bash scripts/promote-publication-indexes.sh stable" in line]
    if (len(writes) != 1 or not build < guard < promote < checks[0]
            or checks[0] + 1 != writes[0]):
        raise ContractError("stable tag check must follow the promotion guard immediately before writes")
    promotion = bounded(publisher, "      - name: Promote one scanned digest to canonical stable tags\n",
                        "      - name: Upload stable promotion preflight and results\n", "stable promotion")
    if promotion.rstrip() != r'''      - name: Promote one scanned digest to canonical stable tags
        if: steps.promotion_guard.outputs.mode == 'fresh'
        env:
          UBUNTU_VERSION: ${{ steps.versions.outputs.ubuntu_version }}
          GH_TOKEN: ${{ github.token }}
          NAMESPACE: ${{ steps.registry.outputs.namespace }}
          REMOTE_DEV_DIGEST: ${{ steps.runtime.outputs.digest }}
        run: |
          set -euo pipefail
          jq -e '.status == "matched"' ubuntu-source-archive-comparison.json >/dev/null
          python3 scripts/stable-release-policy.py --mode require-tag
          bash scripts/promote-publication-indexes.sh stable \
            "ghcr.io/${NAMESPACE}/remote-dev@${REMOTE_DEV_DIGEST}" "$RELEASE_TAG"''':
        raise ContractError("Stable promotion must stop on failed source or tag check")
    reject(promotion, ("remote-dev-base@",), "single-package promotion")
    reject(publisher.split("    steps:\n", 1)[0], ("\n    continue-on-error:",), "stable publication job")
    finalize = active(bounded(stable, "  finalize:\n", None, "stable finalization"))
    require_job_gate(finalize, gate, "stable finalization")
    require(finalize, ("needs: [validate, publish]", "contents: write", "packages: read", "actions: read", "docker/login-action@", "--mode finalize",
                       "STABLE_RUNTIME_DIGEST: ${{ needs.publish.outputs.runtime_digest }}"),
            "stable finalization")
    reject(finalize, ("packages: write", "actions: write", "STABLE_BASE_DIGEST:"), "stable finalization")
    reject(stable, ("finalize_run_id:", "  recover-release:", "--mode recover"), "no automatic recovery")



def validate_docs(root: Path) -> None:
    releases = read(root, "docs/releases.md")
    releases_es = read(root, "docs/releases.es.md")
    env_example = read(root, ".env.example")

    require(
        releases,
        (
            "`dev` / `dev-amd64`",
            "`edge` / `edge-amd64`",
            "`stable` / `stable-amd64`",
            "`latest`",
            "`latest` is always an alias of `stable`",
            "ghcr.io/experience83/remote-dev:edge-amd64",
            "ghcr.io/experience83/remote-dev:stable-amd64",
            "Spanish version: [`releases.es.md`](releases.es.md)",
        ),
        "English release documentation",
    )
    require(
        releases_es,
        (
            "`dev` / `dev-amd64`",
            "`edge` / `edge-amd64`",
            "`stable` / `stable-amd64`",
            "`latest`",
            "`latest` es siempre un alias de `stable`",
            "ghcr.io/experience83/remote-dev:edge-amd64",
            "ghcr.io/experience83/remote-dev:stable-amd64",
            "Versión inglesa: [`releases.md`](releases.md)",
        ),
        "Spanish release documentation",
    )
    require(
        env_example,
        ("REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:edge-amd64",),
        "Compose environment default",
    )
    reject(
        env_example,
        ("REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:dev",),
        "Compose environment default",
    )


def validate(root: Path) -> None:
    for workflow in (root / ".github/workflows").glob("*.y*ml"):
        if workflow.name.startswith("publish-pr-candidate"):
            raise ContractError("PR candidate publishers are retired")
        reject(
            active(workflow.read_text(encoding="utf-8")),
            ("issue_comment:", "/publish-candidate", "candidate-images-run-", ":dev-amd64", ':dev"'),
            workflow.name,
        )
    validate_other_channels(root)
    validate_docs(root)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        validate(root)
    except ContractError as exc:
        print(f"ERROR: {exc}")
        return 1
    print("Release channel contract: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
