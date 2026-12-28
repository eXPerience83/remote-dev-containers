# AGENTS.md

These instructions apply to the entire repository unless a more specific nested `AGENTS.md` is added later.

## Sources of truth

Before changing runtime architecture or support claims, read the current code and owning GitHub issues rather than relying on stale prose.

Current high-level ownership:

- #462 is the active v0.4.3 stabilization tracker; #31 is closed historical release/support evidence. Use the current release tracker for genuinely remaining blockers, not historical checklists.
- #24/#25 are completed single-image, single-stack, isolated-service/role-neutral runtime foundations.
- #36 records the completed TrueNAS outer-isolation and no-system-Bubblewrap decision.
- #42 records completed outer-container hardening and cross-service canaries.
- #53 is the standing third-party/license/vendor-policy review log. Automation provides evidence, never legal approval.
- #69 is the completed browser-authentication decision: one configuration-backed `WEB_PASSWORD` runtime contract for protected agent endpoints; the former file-backed browser-password path is retired.
- #70/#167 define the canonical persistent-data layout and deterministic TrueNAS bootstrap/preflight.
- #186 defines the completed TrueNAS Generic/POSIX private-state ACL audit/migration contract.
- #92 owns broad English/Spanish documentation and implementation-status synchronization.
- #96 owns the completed Antigravity reviewed/review-pending/damaged runtime-admission model.
- #83 owns the shipped Antigravity scheduled static discovery plus explicit executable-review automation; it must not gate or revoke an intact admitted runtime merely because review state changes.
- #103 owns optional explicit Codex runtime updates while preserving the immutable bundled fallback.
- #120 documents channel history. Use local builds and CI for PRs. Public channels follow `edge -> stable = latest`.
- #168 owns dated edge build identity and grouped-upstream changelog provenance.
- #189 owns the completed Renovate Ubuntu runtime-image changelog provenance boundary.

If issue prose and repository code disagree, resolve the discrepancy explicitly before broadening scope.

## Mandatory PR discipline

- Work on a branch and open a pull request. Never push implementation changes directly to `main`.
- Keep one focused objective per PR.
- Do not add a new subsystem or broaden a security/distribution boundary without an owning issue and explicit review.
- Prefer explicit mappings and bounded validators for known repository inputs; do not build speculative universal parsers.
- Do not introduce speculative support for optional agents. Missing optional runtimes remain unavailable and must never download silently during normal startup.
- Do not change unrelated dependency pins, generated legal evidence, image names, Compose layouts or persistent mounts unless the PR owns those changes.
- Preserve documented compatibility aliases until their reviewed removal point.

A PR is ready to merge only when its **exact final head** has the required repository CI green, valid review findings are fixed, review conversations are resolved and the branch remains mergeable/up to date according to the repository's current merge policy. Use squash merge.

### Sequential PR integration and freshness gate (mandatory)

When integrating multiple PRs into `main`, treat each merge as a change to the base of every remaining PR. **Never squash-merge a PR that GitHub reports as `behind`**, even if GitHub says `mergeable: true` or an older exact-head CI run passed.

Before **each** merge:

1. Read the live `main` SHA, PR base SHA, PR head SHA, `mergeable_state`, reviews, unresolved threads and required Actions (including owner-dispatched builds). Do not treat an `action_required` PR event as a failure or a pass; inspect the associated exact-SHA workflow separately.
2. If the target moved since the PR was last tested, **rebase the PR onto current `main`** (or explicitly update its branch with current `main` when rebasing is unsuitable). Recheck the diff, updated locks/notices, conflicts and branch head. A successful GitHub mergeability calculation alone does not count as an up-to-date base.
3. Require the full applicable CI/build/smoke/SBOM/notices/security gate **on that refreshed head against that current base**. Old-head green checks, a sibling PR's checks and post-merge `main` Actions are not substitutes.
4. Immediately before squash merge, reread current `main`, PR head/base, checks and reviews. If any SHA or check status changed, stop and repeat the refresh/validation. Use the merge API's `expected_head_sha` guard.
5. After merge, verify resulting `main` and post-merge CI/publication; do not claim publication or deployment acceptance until they actually pass. Apply steps 1–4 again to the next PR.

If the available GitHub interface cannot perform the required rebase/update or the necessary exact-head CI cannot be run/verified, **leave the PR open and report the blocker** rather than bypassing this gate. This is particularly important for grouped upstream version locks and Renovate base-image digest updates.

### Beta-to-stable release gate

A source prerelease identifier such as `0.2.0-beta.1` is **not** a published GitHub prerelease, a new GHCR beta channel or a stable image. The first stable cut was v0.2.0; v0.3.1 has also been published. Semantic Versioning 0.x denotes an evolving interface, not a 1.0 API guarantee. For future releases, test the integrated Edge on TrueNAS, preserve the previous working digest, and record its actual source/digest, build/security and role/session/persistence acceptance (including the applicable #121 checks and `docs/releases.md` checklist). Never move `stable` or `latest` for a beta. For #380, the administrative transition is recorded; the owner-dispatched workflow derives release identity, creates or verifies the protected tag, and defaults to Stable image publication and GitHub Release draft preparation (optional dry run); the owner reviews and publishes the draft manually. A reviewed publisher-only or documentation-only delta may reuse recorded functional deployment evidence with explicit owner approval, but still requires fresh exact-source CI/Edge evidence; never claim the newly built digest was deployed if it was not. Writes require owner authorization and the local acceptance gates. Never bypass it by creating an unauthorized tag or rerunning the retired publisher. Set `BASE_VERSION` and both Dockerfile defaults to the approved release version, review the dated changelog, and rerun the exact-head build/security gates before creating the protected stable tag.

## Security invariants

Never weaken these constraints merely to make a feature easier:

- no privileged containers;
- no Docker or Podman socket;
- no `SYS_ADMIN`;
- no host-root mount;
- no broad `/root`, `/home`, `/opt`, `/usr/local`, `/mnt` or parent data-root persistence;
- no shared writable agent credentials, GitHub CLI state, Git configuration, SSH state, histories or workspaces between role services;
- no launcher access to agent credentials/workspaces/passwords;
- no `eval`, sourced editable state or user-controlled shell fragments for role/mode/installer/routing/command dispatch;
- no secret values in diagnostics, logs, tests, issues or PR descriptions.

The supported TrueNAS isolation boundary is the outer role container. Approval prompts are not a sandbox. Do not claim an inner sandbox is active unless a positive runtime test proves that exact mechanism is operational.

Host TrueNAS/Docker root/admin is trusted and can inspect deployment configuration. Remote Dev does not claim administrator secrecy for `WEB_PASSWORD` or other configuration-backed values.

## Runtime implementation rules

- Use fixed validated enums for roles/start modes.
- Build process invocations with argument arrays and preserve literal arguments without shell re-evaluation.
- Reject unknown roles/modes deterministically with a clear non-zero result.
- Keep product-specific variables/state inside the owning role.
- Keep one canonical implementation; compatibility commands are thin wrappers, not copied logic.
- Preserve command exit status and persistent-state hardening after supported interactive sessions.
- Preserve ttyd authentication for agent terminals, origin checking, tmux reconnect behavior, image identity checks and supported Codex/Antigravity project-scoped launch behavior.

### Launcher rules

- `REMOTE_DEV_ROLE=launcher` is navigation only.
- The current supported launcher is deliberately password-free and intended only for localhost/trusted LAN/private-mesh exposure.
- It must not execute an agent, proxy/relay terminal HTTP/WebSocket traffic or manage containers without a separately reviewed threat-model change.
- It may link only to fixed validated services declared by the stack.
- Keep origin checks, CSP, method restrictions, secret-free health behavior and absence of agent mounts/socket covered by tests.
- Never embed credentials in launcher URLs/HTML/JavaScript/logs/diagnostics.
- Do not turn launcher authentication into a current deployment requirement. A future secure single-entry/gateway design belongs to #181.
- The existing `compose/launcher-auth.yml` override is non-default/advanced compatibility surface; changing its role or promoting it to the main security boundary requires explicit review.
- Enabled services must use the intended common image reference while retaining disjoint mutable state.

### Browser-authentication rules

- The current password contract applies to protected agent endpoints: Codex and enabled Antigravity use `WEB_PASSWORD`.
- Keep separate configuration entries for Codex and Antigravity so each service can be changed independently.
- The current product does **not** impose a minimum length, composition rule or requirement that those configured agent password values differ from one another. The operator may currently reuse a value across agent services.
- The normal launcher is outside this password contract and must remain password-free unless a future #181 decision explicitly changes the entry architecture.
- Do not introduce password complexity or cross-service uniqueness enforcement without a future explicit browser-access/security decision and matching tests/documentation.
- Do not reintroduce the retired file-backed browser-authentication path, browser-password Compose secrets or persistent browser-password files without a new explicit architecture decision.
- Never log or derive reusable metadata from password contents.

### Antigravity runtime-admission rules

- Antigravity remains unbundled and optional/experimental.
- Use only the reviewed official Google installer/runtime path; no alternative service client/protocol implementation.
- Do not reuse/export Google/Antigravity OAuth for Codex, Claude Code, OpenCode, OpenClaw or another third-party agent/service.
- Normal startup/status/launch must not contact the installer/update endpoint.
- `AGY_CLI_DISABLE_AUTO_UPDATE=true` remains mandatory for supported sessions.
- Committed evidence marks reviewed versions but is not an execution allowlist or revocation mechanism.
- A compatible official-source runtime may remain runnable with `review pending` when it was admitted through the hardened flow and still matches its private manifest.
- Explicit install/update must validate the fixed network/origin, bounded installer/runtime contract, architecture/version/help identity and preserve the previous working pair on failure/interruption.
- Informational status stays lightweight/offline; explicit verify/Doctor and the mandatory pre-launch gate own full integrity checks according to the shipped #153/#96 contract.
- Do not describe review-pending state as Google signing, Remote Dev certification, image-SBOM inclusion or Apache-2.0 coverage.
- Keep #96 runtime admission separate from #83 review automation and #103 Codex runtime updates.

### Antigravity review-automation rules

- Scheduled discovery is read-only and must execute **zero vendor code**.
- It may download only bounded reviewed-origin installer/manifest/archive bytes as data, validate schema/origin/integrity and compute exact installer/payload identities.
- Changed identities cross the scheduled boundary as metadata only.
- Executable inspection remains an explicit trusted workflow and must verify the exact pending pair before any vendor execution.
- Raw proprietary installer/archive/runtime bytes and raw vendor output must not become repository artifacts/evidence unless a separately reviewed policy explicitly allows it.
- Automation never makes legal/vendor-support decisions and must not auto-merge review changes.

See `docs/antigravity-runtime-admission.md` / `.es.md` and `docs/dependency-automation.md`.

### TrueNAS data/ACL rules

- `compose/truenas.yml` remains the canonical supported TrueNAS YAML path.
- The operator creates the root dataset explicitly; bootstrap never creates a missing root/parent/dataset.
- `scripts/lib/data_layout.py` is the shared path contract consumed by initializer/preflight.
- The reference Host Path private-state security model is Generic/POSIX; use `scripts/truenas-acl-audit.py` from the same source revision for authoritative host ACL checks.
- `remote-dev-doctor` may report container-visible mount modes but must not pretend to infer host TrueNAS ACL type.
- Do not rely on comments or `${...}` interpolation surviving a TrueNAS Custom App edit/save round-trip.

## Validation expectations

Run the narrowest relevant tests during development and the repository's complete required CI before merge.

Build AMD64 preserves the required `build` check, isolated Actionlint, repository configuration, Compose, contracts, offline regression tests and applicable mise admission checks on every run. Only a verified documentation-only pull request, as determined by `scripts/classify-build-amd64.py` and the workflow's exact merge-to-base checks, may omit the image-dependent steps. Main pushes, manual dispatches, all other changes and uncertain classifications take the full route, including the real build, smoke, publisher mise isolation fixture, notices, SBOM, source verification and vulnerability gates. Changes to the workflow, classifier or any non-allowlisted path require the full route; reassess the allowlist before adding a consumer of an allowed document. A green `build` check alone does not establish full image validation: verify the exact revision and base, the `Confirm validation completed` step reporting `Full image and repository validation passed.`, and the applicable successful image steps and security/SBOM evidence. A documentation-only success is repository validation only; later main CI is not a substitute for any required pre-merge evidence.

The moving latest-upstream mise canary runs in upstream maintenance and in Build AMD64 when the exact base-to-checkout diff changes the updater, mise/Python admission or lock inputs; unrelated PRs do not depend on the latest vendor release. A missing comparison base must run the canary; comparison errors fail closed. The live admission must verify the vendor binary digest, run without inherited CI credentials, validate the exact two-platform Python lock and install with `--locked`. A precisely recognized new-upstream locked lookup incompatibility may defer only that candidate while retaining the reviewed pinned mise; all unknown, integrity, provenance and network errors fail closed. Never claim a deferred candidate passed the bootstrap or infer compatibility from an older pinned-version mock. Keep disposable bootstrap lock-format admission separate from the committed full-project lock-format contract.

Runtime/deployment changes should preserve or extend coverage for, where affected:

- role/start-mode validation and wrapper equivalence;
- password-free launcher origin/CSP/fixed navigation plus absence of agent mounts/socket;
- intended common image identity across enabled roles;
- role-private mount sources and canonical host layout;
- bootstrap/preflight/ACL-audit behavior;
- Codex/Antigravity `WEB_PASSWORD` authentication, including the absence of any undocumented complexity/uniqueness gate and absence of the retired file-backed path;
- role-aware health checks;
- Codex project-scoped Start/Resume, approval policy and bundled/optional runtime fallback;
- Antigravity project-scoped Start/Resume, admission/integrity/review states and no-installer-network launch;
- Context7 managed credential/device-login boundaries when changed;
- embedded image version/channel/source revision;
- bundled notices, SBOM generation, vulnerability scanning and the no-fixable-critical gate.

Use synthetic credentials/state in automated tests. Never require a real vendor account in CI.

## Documentation and issue hygiene

- Update the owning issue with the completed slice and genuinely remaining work.
- Update the active release tracker (currently #462) when a tracked release dependency changes state.
- Keep English/Spanish user documentation equivalent in meaning for user-visible behavior.
- Record compatibility aliases, defaults, migration effects, authentication boundaries and removal points explicitly.
- Do not mark optional software as bundled, vendor-supported, certified or covered by the project Apache-2.0 license unless that exact claim has completed the corresponding review.
- Keep `CHANGELOG.md` machine-owned sections bounded; human documentation changes must preserve the grouped-upstream and Renovate markers/state anchors exactly.
