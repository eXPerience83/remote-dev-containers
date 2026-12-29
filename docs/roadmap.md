# Roadmap

**Release sequence (2026-12-28).** [v0.4.3](https://github.com/eXPerience83/remote-dev-containers/releases/tag/v0.4.3) is published. [#462](https://github.com/eXPerience83/remote-dev-containers/issues/462) tracks maintenance closeout. The next functional milestone is **v0.5.0 [#394](https://github.com/eXPerience83/remote-dev-containers/issues/394)** for on-demand tools and updates, followed by **v0.6.0 [#367](https://github.com/eXPerience83/remote-dev-containers/issues/367)** for private HTTPS, terminal and mobile controls. Registry aliases and the image deployed on TrueNAS require separate checks.

This document is the high-level plan. Per-feature issues own design and acceptance; #462, #367 and #394 own current release scope and exit gates. #31/#346/#366 are closed historical trackers; old checklists do not supersede current release evidence.

## Published baseline — v0.3.0

- **Published and accepted:** Git tag `v0.3.0` at source SHA `ad852d43ea978515ffd0cdf2c876130146e5c8bb`; the independent stable candidate passed its release gates. Scope: AMD64, single user and trusted LAN/private mesh.
- **Shipped:** Codex and optional experimental Antigravity with private role state, Context7 for both roles, Codex OpenAI Docs MCP, pinned Playwright MCP/Chromium Headless Shell, audited menu confirmation parity and an updated bilingual README with TrueNAS screenshots.
- **Acceptance boundary:** owner accepted Stable by functional equivalence to the already tested Edge because only documentation changed between that Edge and source tag. **No claim of deploying Stable's digest to production TrueNAS, executing a host rollback/restore, or proving the two OCI digests identical.** Refer to #346 for exact evidence.
- **Release policy:** source edits or a green Edge CI run do **not** authorize publishing/moving `stable`/`latest`. Stable requires the independent exact-candidate publication, explicit review and operator authorization described in `docs/releases.md`.

## Completed foundations

### Repository and supply-chain baseline

- Public repository, experimental GHCR package and pull-request workflow established.
- Apache-2.0 project licensing, third-party inventory/notices, SBOM generation and vulnerability scanning established.
- Immutable pins/provenance checks and bounded update ownership established.
- `edge -> stable = latest` release-channel contract. The former `dev` channel is historical.
- Stable `v0.2.0` was followed by published and operator-accepted `v0.3.0` on 2026-11-22; every stable update has an independent exact-tag candidate build, smoke, notices, SPDX, vulnerability gate and digest verification. See #346.

### Codex AMD64 and outer-container isolation

- AMD64 image builds and public `edge` publication are established.
- Codex device-code authentication, GitHub CLI workflow, ttyd/tmux persistence and real TrueNAS lifecycle validation are complete for the current experimental stack.
- System Bubblewrap is not installed by default; the supported security boundary is the hardened outer role container plus narrow mounts.
- Autonomous/guarded Codex launch semantics are implemented under the current post-0.149 trust model.
- Explicit optional Codex runtime updates are implemented with the immutable bundled Codex CLI retained as fallback.

### Single-stack architecture

- One canonical `ghcr.io/experience83/remote-dev` image is reused by fixed-role services.
- Launcher, Codex and optional Antigravity run in separate containers from the same intended image reference.
- The launcher is navigation-only, password-free in the current supported private-network model and receives no agent workspace/state/password or container-engine socket.
- Role-private workspace, agent state, GitHub/Git/SSH state and runtime-installed vendor state remain isolated.
- `/workspace` is a role-private project collection root and normal agent Start/Resume resolves a concrete validated child project.
- Cross-service canaries and exact TrueNAS isolation/lifecycle validation are complete.

### Current TrueNAS YAML deployment

- `compose/truenas.yml` is the supported canonical TrueNAS Custom App path.
- One administrator-created root dataset plus ordinary role-private descendants is the normal layout.
- Deterministic bootstrap and preflight consume the same shared data-layout contract.
- Browser authentication applies to protected agent endpoints through separate configuration-backed `WEB_PASSWORD` entries for Codex and Antigravity; current validation requires only a non-empty single-line value and does not enforce minimum length, composition or cross-service uniqueness, so the operator may reuse the same value.
- The current launcher is not part of that password contract. Stronger single-entry/gateway authentication is intentionally deferred to #181.
- The former browser-password file/secret-tree design is gone.
- The reference Host Path ACL contract is Generic/POSIX, with host-side audit/migration guidance in `docs/truenas-acl-contract.md` and `.es.md`.
- Real migration/recreation/persistence/session validation for the current layout has completed.

### Optional Antigravity service

- Antigravity is implemented as an **optional experimental** role using Google's official `agy` runtime installed only by explicit user action into private persisted state.
- Vendor auto-update remains disabled in the supported session path.
- Hardened review-pending admission, explicit full verification and mandatory pre-launch integrity checking are implemented.
- Real project-scoped Start/Continue, useful conversation continuity, install/update, image rollback, persistence and isolation evidence are complete.
- Remote Dev exposes launch-scoped `autonomous|guarded` approval modes for Antigravity, defaulting to autonomous like Codex; Start and Continue share the same resolver and a one-launch menu override is consumed once.
- Guarded compatibility is diagnosed offline from Antigravity's own `settings.json`; `request-review` and `strict` are the supported Guarded provider presets, fine-grained permission rules remain user-managed, and an explicit preset selection changes only `toolPermission`. Other incompatible relevant settings are reported and left untouched; Start, Continue, status and Doctor remain read-only.
- The #53 human policy/terms disposition is recorded: Remote Dev may keep this official-CLI wrapper/container integration experimental, without claiming vendor approval or reusing Google/Antigravity OAuth in other agents/services.
- Scheduled #83 review automation is shipped: read-only static discovery executes no vendor code, while executable inspection remains an explicit trusted action.

### MCP integrations, browser and documentation

- Hosted Context7 MCP is optional and role-private for Codex and experimental Antigravity (#95 closed); real tool calls and persistence across Edge container recreation were verified.
- Optional device-code onboarding uses a reviewed transient `ctx7` CLI path and removes its vendor package/login/cache state afterwards. Hosted-service boundaries and terms are tracked in #53; Context7 is not redistributed in the image.
- Codex includes official OpenAI Docs MCP; pinned Playwright MCP + matching Chromium Headless Shell was accepted with security repair #320 and real MCP checks #355. This does not imply arbitrary project-owned Playwright E2E runtimes (#179).

## Pre-v0.4.0 gate — integral audit and maintenance patch

The [#369 audit](https://github.com/eXPerience83/remote-dev-containers/issues/369) is closed with **APTO CON RIESGOS CONOCIDOS** at `main@163889c223014c0fd3137d9f92acdda9d37af8ba`. The reviewed fixes are #371 (shared project deletion protection), #372 (read-only TrueNAS structural ACL audit) and #114 (Codex runtime permission identity and trust boundary). Exact source Build and Edge publication passed. The operator supplied real TrueNAS startup/resume evidence and full integrity diagnostics for both optional runtimes; the exact release-cut host Generic/POSIX ACL audit passed and the local Edge image RepoDigest matched. This does not independently establish the exact running-container image IDs or deployment of the separately built Stable digest.

**v0.3.1 published:** independent stable publication and GitHub Release completed 2026-11-24. #377 remains open for explicit final Stable acceptance (exact deployed digest or operator-accepted functional equivalence); no re-release or new feature-development blocker inferred from tracker state.

Residual risks are recorded in #369 and #377. Menu-parity #358 is merged; #357 remains open for operational acceptance of the final menus. #327 closure audit at `3bb037c` found no justified further active refactor; independent Build/Edge and security gates remain intact. #157 remains separate compatibility UX. #380 implementation and administrative transition are recorded; the publisher resolves identity and creates the protected tag on explicit owner dispatch; dry run is optional. #386 security baseline is closed and #404 Mise admission/pin update integrated. Documentation and version cut are complete; next is final exact-source Edge acceptance and independent Stable publication. #360 is optional/manual; the web terminal work is tracked in #367.

## Historical delivery — v0.4.0: shared file exchange and maintenance

**Tracker: [#366](https://github.com/eXPerience83/remote-dev-containers/issues/366).** The #369 source audit and v0.3.1 publication prerequisites have completed. Priority is a safe new feature without changing existing project layout or weakening container isolation.

### Sequenced, separately reviewable PRs

1. **[#71](https://github.com/eXPerience83/remote-dev-containers/issues/71) — persistent `/exchange` folder (implementation merged via #385):** opt-in dedicated mounted filesystem at `${REMOTE_DEV_DATA_ROOT}/exchange`, mounted narrowly into enabled Codex and Antigravity roles, optionally exported as SMB by TrueNAS itself. OFF by default, no ordinary-directory fallback or automatic dataset/ACL creation, no agent SMB client/server, project-folder shares, parent root mount or credentials in the share, and **no mount into the launcher**. CI uses a dedicated ext4 fixture; agreed core real TrueNAS 27.0.0-RC.1 and Windows SMB acceptance completed and #71 closed. Deferred live recovery tests remain NOT RUN; repeat relevant checks on the final integrated Edge.
2. **[#327](https://github.com/eXPerience83/remote-dev-containers/issues/327) — bounded CI/code housekeeping:** prior deduplication integrated, closure audit recommends no additional code optimization. Preserve independent builds, smoke, isolation and all security gates; occasional candidate-worker Trivy reuse deferred without measured benefit. #357 and #377 retain their distinct operational acceptance gates.
3. **[#380](https://github.com/eXPerience83/remote-dev-containers/issues/380) — owner-dispatched Stable workflow:** #389 merged; the historical workflow is inert, disabled and its administrative inventory verified. Dry run is optional and unchecked by default; writes require a fresh authorized owner dispatch after acceptance. Retain the exact-SHA, independent candidate and promotion gates, and manual recovery procedure. **#386** security baseline closed. **#404** format-5 bootstrap admission and Mise format-5 support and upgrade integrated via #405/#407, followed by 2026.12.0 in #410; committed lock remains format 3. No new functional work planned before the release.
4. **Documentation and v0.4.0 source cut:** bilingual README/user/install/release guidance and status refreshed in #408; this source cut sets the three version defaults to 0.4.0 and archives the dated changelog while retaining automation anchors. Final maintenance updates #410 (Mise) and #411 (Ubuntu digest) are included in the v0.4.0 changelog. Require exact-head CI and merge before final Edge publication. Review #53 distribution when triggered; #360 manual browser check recorded with residual applicability uncertainty to resolve before Stable authorization.
5. **Exact final Edge + real TrueNAS acceptance:** record source/OCI digest; repeat relevant smoke checks of the accepted #71 exchange, private state, persistence and launcher security without unnecessary production resets. Retain a known-working rollback reference. Any source change requires fresh exact-SHA CI/Edge evidence. A reviewed publisher-only or documentation-only change can retain functional deployment acceptance with owner approval; record the actual tested digest separately.
6. **Independent Stable promotion:** after final Edge acceptance and explicit operator approval, manually dispatch Stable on current main; the workflow derives identity and creates or verifies the exact protected Git tag. Independent smoke, notices, SPDX, Trivy/browser evidence and verified promoted digests remain required. The workflow prepares a GitHub Release draft after image promotion; the owner reviews and publishes it manually. No auto-tag or `latest` move merely from merging a feature PR.

**Explicitly deferred to v0.6.0:** web terminal/frontend/mobile controls #247/#97/#90/#91/#152/#87. A security fix may be expedited independently when risk warrants, without quietly expanding release scope.

## Published v0.4.3 — maintenance closeout

Reconcile #462 against the published release and TrueNAS evidence in #468. Keep the v0.4.2 rollback and its draft separate. Preserve the existing prerequisites for #467 and #464/#473. Distribution checks remain in #53 and cleanup in #269.

## Next milestone — v0.5.0: on-demand developer tools and updates

**Tracker [#394](https://github.com/eXPerience83/remote-dev-containers/issues/394).** Start with measured demand (#393). Keep the offline baseline useful. Compare image size and unique source bytes before removing native build tools or browser dependencies.

1. Publish only the validated `remote-dev` index. Keep Base internal and preserve historical receipts. The [BuildKit comparison](https://github.com/eXPerience83/remote-dev-containers/actions/runs/52377946688) covers the single invocation and the two local builds. Adapt retention to Runtime (#269, #512).
2. Use the [Go pilot](user-guide.md#optional-go-toolchain) for explicit installation and updates with locked mise in private role storage (#180). Verify offline reuse, recovery, rollback and persistence on TrueNAS. Rust remains conditional on review of the rustup bootstrap.
3. Coordinate agent CLI, MCP, Playwright and optional Chromium management in #500. Distinguish the version bundled in the image from the active version. Keep downloads opt-in.
4. Preserve the completed #242 environment contract. Assess isolated build/test feasibility in #151 separately. Keep #179 conditional on project browser-testing demand.

### Coordinated maintenance

- Evaluate Node 26 LTS separately from #498 before updating dependent tools. Require compatible npm, Playwright and Context7, coordinated pins, integrity checks, notices and rollback. Keep major changes explicit. Preserve the ownership split between Renovate and the upstream updater.
- Review the runner-only SPDX validator once across Build, Edge and Stable. Preserve the hashed binary-only lock, isolation and both SBOM checks if adopting uv.
- Use ephemeral builds without registry publication for routine tests. Keep public Edge manual for real acceptance or promotion. Verify required materials before any public push and reuse exact sources by identity. Image cleanup does not determine source retention.

## Following milestone — v0.6.0: private HTTPS, browser terminal and mobile UX

**Tracker: [#367](https://github.com/eXPerience83/remote-dev-containers/issues/367).** Do not assume a new ttyd client is necessary until the alternative is measured.

### Design gate and delivery sequence

0. **[#181](https://github.com/eXPerience83/remote-dev-containers/issues/181) — private HTTPS/Tailscale Serve first, after #394.** Keep it independent of the frontend replacement; preserve the trusted private-network deployment boundary.
1. **[#247](https://github.com/eXPerience83/remote-dev-containers/issues/247) — WeTTY 4.2.1 research/prototype.** Compare an exact stable WeTTY candidate with existing ttyd/tmux on auth, origin, maximum clients, role isolation, reconnection, `/copy` OSC 52, selection/paste, mobile UI, base path, licensing, image cost and TrueNAS lifecycle. Preserve native tmux windows (0/1) and the lightweight terminal; no independent session manager or IDE. Record an explicit go/no-go decision.
2. **[#97](https://github.com/eXPerience83/remote-dev-containers/issues/97) — frontend foundation, conditional.** If WeTTY does not pass, build one reproducible, pinned, project-owned `ttyd --index` client with compatibility tests. If WeTTY *does* pass, use a focused migration implementation instead and explicitly disposition/supersede the ttyd-specific foundation; **never maintain two clients for the same job**.
3. **[#90](https://github.com/eXPerience83/remote-dev-containers/issues/90) — mobile terminal keys:** Esc, Ctrl, Alt, Tab, arrows, Home/End, PgUp/PgDn, tested with Samsung Keyboard and Gboard, without breaking keyboard focus, modifier state, AltGr or terminal navigation.
4. **[#91](https://github.com/eXPerience83/remote-dev-containers/issues/91) — reliable terminal copy:** explicit selection Copy, browser-permission fallback and honest confirmation; preserve `Ctrl+C` interrupt, Unicode input and native Codex `/copy`/OSC 52 on existing supported clients.
5. **[#152](https://github.com/eXPerience83/remote-dev-containers/issues/152) — Android scrollback:** reproduce and identify owning layer (tmux/alternate screen/xterm/frontend/touch), repair retained-history reachability in Firefox Android and document Chrome Android limits where necessary.
6. **[#87](https://github.com/eXPerience83/remote-dev-containers/issues/87) + release acceptance:** replace provisional workarounds with tested bilingual browser/keyboard/clipboard matrix; source/lock/license review #53, exact-head CI, desktop Firefox/Chromium + Android Firefox/Chrome smoke, Codex/Antigravity/shell, TrueNAS Edge evidence, independent stable publication and owner sign-off.

**Constraint:** preserve terminal security, project/session persistence, private mounts and v0.4.0 exchange semantics; no public Internet exposure or unreviewed frontend dependencies.

## Ongoing maintenance

- Grouped upstream component refreshes remain owned by `check-upstream.yml`, with bounded provenance and human-reviewed PRs.
- Ubuntu/base-image and CI pin updates remain Renovate-owned; CI-only action changes are not claimed as bundled runtime upgrades.
- #386: Gitleaks PR scan and CodeQL are integrated and required alongside Build; historical sanitized baseline, missing native settings evidence and targeted Semgrep CE evaluation remain separate follow-up. No redundant scanners by default.
- #53 remains the standing third-party licensing, vendor terms and privacy review log; revisit for a material new frontend or service boundary.
- Green Trivy results do not establish Chromium patch status. Chromium is now optional, with independent advisory signal monitoring (#436); #360 tracks remaining vendor applicability/coverage. Keep the official reviewed MCP/Core/browser pairing and avoid another scanner/updater.
- #93 scheduled Edge rebuild hardening and broader failure-injection/rollback checks remain separately tracked; do not claim they were completed solely because v0.3.0 was published.

## Deferred / separate roadmap

Deferred ideas below do not block #462, #394 or #367 unless a concrete security/regression dependency is documented:

- #170 — native TrueNAS Community App / ixVolumes research; current Custom App YAML remains canonical.
- #124 — role-scoped inbound SSH / remote clients.
- #112 — ARM64 support, distinct from presently supported AMD64.
- #179 — optional project-owned browser E2E toolchains (distinct from bundled Playwright MCP).
- #148 — concurrent Codex sessions/worktrees.
- #151 — isolated agent container build/test without exposing the host Docker socket.
- #246 — code-server as a longer-term research option.
- Claude Code — only after a new provider/licensing/auth/isolation review.

Do not imply that a planned feature ships until its PR, real-world acceptance and stable publication gates are complete.
