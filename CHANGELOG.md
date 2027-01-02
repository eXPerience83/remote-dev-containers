# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project intends to follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html) once versioned releases begin.

## [Unreleased]

- Show allocated disk usage per project and filesystem availability in both Projects menus. Count shared hardlinks once and withhold the total if a scan is incomplete (#466).
- Show the offline tool inventory in both agent Manage menus and with `remote-dev-version --tools` (#393).
- Add explicit, role-private Go installation, verification and recovery with locked mise and a combined update action for installed tools (#180).
- Report compatible Chromium and installed browser status offline, and query the latest Codex package metadata explicitly (#500).
- Move the build recipe to Node 26 LTS, retaining npm 12 and explicit review for future major changes.

### Notices

- Extend the offline third-party notices with AMD64 Go and Rust dependency texts, source directions for identified MPL-covered code, and npm attributions (#53). Check supplemental notices against the exact release assets before inventory updates and verify npm tarball integrity before installation.

### Automated upstream refreshes

<!-- remote-dev-upstream-refreshes -->

- 2027-01-02 — Context7 CLI (transient) 0.13.9 → 0.13.10.

- 2026-12-30 — Context7 CLI (transient) 0.13.6 → 0.13.9.

- 2026-12-19 — Codex CLI 0.178.0 → 0.179.0; mise 2026.12.10 → 2026.12.13; Playwright MCP 0.0.87 → 0.0.88; uv 0.13.17 → 0.14.0; Ruff 0.17.7 → 0.17.8; Context7 CLI (transient) 0.13.5 → 0.13.6.

- 2026-12-17 — GitHub CLI 2.107.0 → 2.108.0; mise 2026.12.9 → 2026.12.10; uv 0.13.16 → 0.13.17; Context7 CLI (transient) 0.13.4 → 0.13.5.

- 2026-12-16 — Codex CLI 0.177.4 → 0.178.0; mise 2026.12.8 → 2026.12.9; uv 0.13.15 → 0.13.16; Context7 CLI (transient) 0.13.3 → 0.13.4.

- 2026-12-14 — mise 2026.12.7 → 2026.12.8.

- 2026-12-13 — Codex CLI 0.177.1 → 0.177.4; mise 2026.12.6 → 2026.12.7; uv 0.13.14 → 0.13.15; yq 4.54.3 → 4.55.1.

- 2026-12-11 — Codex CLI 0.175.0 → 0.177.1; GitHub CLI 2.106.1 → 2.107.0; Playwright MCP 0.0.86 → 0.0.87; uv 0.13.13 → 0.13.14; Ruff 0.17.6 → 0.17.7.

- 2026-12-09 — Codex CLI 0.174.0 → 0.175.0; mise 2026.12.5 → 2026.12.6; Python 3.14.10 → 3.14.11; Python 3.15 3.15.2 → 3.15.3; Node.js 24.23.0 → 24.24.0; Context7 CLI (transient) 0.13.2 → 0.13.3.

### Renovate image refreshes

<!-- remote-dev-renovate-runtime-refreshes:start -->
<!-- remote-dev-renovate-ubuntu: datasource=docker depName=ubuntu versioning=ubuntu UBUNTU_VERSION=26.04 UBUNTU_DIGEST=sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd -->
<!-- remote-dev-renovate-runtime-refreshes:end -->

## [0.4.3] - 2026-12-09

### Release scope

Maintenance source cut for AMD64, single-user, private-network deployments (#462), consolidating changes since the last published GitHub Release v0.4.0. The v0.4.2 tag is immutable; its Stable promotion succeeded in run 47784875933 and its GitHub Release remained a draft at this cut. The v0.4.2 section below is historical source-cut documentation, not the complete delta of that tag. Current registry aliases, applicable distribution review, exact-source CI/Edge and TrueNAS migration acceptance must be verified before an explicit owner-authorized Stable dispatch. No publication or deployment is claimed by this cut.

### Added / changed

- Keep Playwright MCP/Core in the image; move Chromium Headless Shell to explicit, verified installation via the shared MCP menu and dedicated per-role persistent browser mounts (#435–#440). No automatic browser download at agent startup. Existing installations must follow the host layout/preflight and TrueNAS ACL instructions in the [browser guide](docs/browser-automation.md); retain the prior image and Compose for rollback. The disposable pilot passed; full migrated deployment and cross-version rollback are not claimed.
- Clarify missing browser mount and not-installed diagnostics, TrueNAS migration and compatible Compose rollback; exercise separate host binds in CI and scope live MCP smoke checks to their own process tree (#468/#469).
- Add an offline source-access guide to the existing About & licenses menu, with version-specific Ubuntu, Python and Berkeley DB archive links and checksum verification instructions (#426/#427/#432). Preserve ttyd native library, musl and compiler runtime notices (#434/#441).
- Attach exact-run Stable publication reports and promotion journal automatically to the GitHub Release draft (#451); manual publication remains the owner's action.
- Explain native tmux windows and safe parallel project work in both user guides (#450).

### Security and maintenance

- Detect independent Chromium advisory signals even when Playwright MCP does not change (#436); applicability and coverage remain bounded (#360).
- Require exact Ubuntu source archive matches before public image export, including inherited layers and reviewed Dev candidates (#442/#444). Add reviewed notice-only group evidence, support deduplicated archives and probe only required payloads (#456/#457/#458). Preserve publication gates, historical sources and distribution review (#53).
- Recover failed Edge publication after shared source archiving with bounded, current-main checks (#454); first natural full cron recovery remains an operational observation (#453).
- Refresh pinned PyPI transitive dependency graphs during grouped maintenance (#446); pre-commit's filelock lock is now 4.3.3. Dependabot reconciliation remains tracked in #445.
- Align CodeRabbit review policy and explicit Renovate branch rebasing (#443/#448/#449); add online Zizmor workflow security audit (#461). Preserve existing security and review gates.

### Automated upstream refreshes

- 2026-12-08 — Context7 CLI (transient) 0.13.1 → 0.13.2.

- 2026-12-08 — mise 2026.12.4 → 2026.12.5.

- 2026-12-06 — mise 2026.12.3 → 2026.12.4.

- 2026-12-04 — mise 2026.12.2 → 2026.12.3; uv 0.13.12 → 0.13.13.

- 2026-12-04 — Codex CLI 0.173.0 → 0.174.0; GitHub CLI 2.106.0 → 2.106.1.

## [0.4.2] - 2026-12-03

### Added

- Shared offline `L) About & licenses...` menu for Codex, Antigravity and Shell, reusing installed notices and preserving numeric shortcuts (#418/#419).

### Changed

- Codex CLI 0.172.0 → 0.173.0; mise 2026.12.0 → 2026.12.2; uv 0.13.10 → 0.13.12; shfmt 3.14.1 → 3.15.0 (#417/#422).
- Ubuntu LTS base 26.04@sha256:2431ef40ba297198424288808116592542a461063c4abe97e2bbe048582b8d49 → 26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd (#421).

### Fixed

- Align Stable release preparation with Pollen Levels and DKNCloud-HASS: optional `release_ref` (defaults to current main), optional `dry_run` (unchecked), automatic version/tag and verified Edge identity, and a GitHub Release draft for manual publication (#413, #414, #380). The selected ref must identify current reviewed main.
- Verify the created draft by its exact release ID with bounded read-only retry; never retry publication or change an already published release.
- Admit the documented shfmt checksum provenance marker without weakening locked artifact verification (#416).
- Show immediate activity, elapsed time and success/failure/interruption feedback during synchronous project deletion in both agent menus (#406/#423).

### Release scope

Supersedes the unpublished v0.4.1 source cut; the preceding published Stable is v0.4.0. No changes to persistent-data layout or support scope. This is source preparation only: exact-source CI and Edge, applicable TrueNAS acceptance, distribution review (#53), and fresh owner authorization are required before Stable promotion. The GitHub Release is prepared as a draft for manual publication.

## [0.4.0] - 2026-12-01

### Release scope — AMD64, single user, private network

This dated section prepares the v0.4.0 source cut, not a published Stable image. Exchange is opt-in and does not change existing private data layout. Antigravity remains optional and experimental. The existing official Playwright MCP/Core/Headless Shell set remains unchanged.

### Added

- Optional persistent Exchange (#71): a dedicated filesystem at `/exchange` for enabled agents, with optional TrueNAS-managed SMB access. Off by default; private state remains isolated. Core real TrueNAS 27.0.0-RC.1/Windows SMB acceptance completed on Edge (#71); broader recovery scenarios remain explicitly untested.

### Changed

- Owner-dispatched Stable publisher (#380/#389): derives the version and current source, verifies the exact Edge receipt and creates or verifies the protected source tag, independently builds/scans a Stable candidate, verifies promoted digests and finalizes the Release. The historical publisher is retired. Publication is available only through a fresh, explicitly authorized owner dispatch after exact-source validation; optional dry run is unchecked by default.
- Admit reviewed Mise bootstrap lock format 5 (#404/#405), preserving exact Python artifact checks and committed project format 3. Keep the latest-binary compatibility probe scoped to relevant updater/lock changes (#403); ordinary CI still validates the pinned tools.
- Synchronize bilingual README, user and installation manuals, release instructions, architecture and project status with the implemented behavior.

### Security

- Mandatory Gitleaks PR secret scanning, sanitized reachable-history baseline and native CodeQL controls (#386/#387/#390); targeted Semgrep follow-up hardened Python notice downloads (#401).
- Isolate reviewed candidate transfer from shared Actions caches (#391); preserve independent verification, bounded artifacts and cleanup. Prune obsolete generated Mise graphs after validation (#381).

### Bundled upstream version changes included in v0.4.0

- 2026-12-01 — mise 2026.11.16 → 2026.12.0.

- 2026-11-30 — mise 2026.11.14 → 2026.11.16; Node.js 24.22.3 → 24.23.0.

- 2026-11-26 — GitHub CLI 2.105.0 → 2.106.0; Context7 CLI (transient) 0.13.0 → 0.13.1.

- 2026-11-24 — Codex CLI 0.171.0 → 0.172.0; mise 2026.11.12 → 2026.11.14; uv 0.13.9 → 0.13.10; Context7 CLI (transient) 0.12.2 → 0.13.0.

### Ubuntu LTS base-image digest refresh

- Ubuntu LTS base 26.04@sha256:d66b366dac61b575bee2aef07e9c26e8070096fbe84a3d4d3eb0da069b5d76db → 26.04@sha256:2431ef40ba297198424288808116592542a461063c4abe97e2bbe048582b8d49.

### Publication boundary

Final exact-source Edge Build/CodeQL and applicable TrueNAS acceptance, including relevant Exchange and role-private persistence checks, remain required (#366). Recorded functional acceptance may be reused for a reviewed publisher-only change with owner approval; the newly built digest is not thereby a tested deployment. Preserve the previous working digest. The manual pre-release Chromium review (#360) did not establish complete non-affectation; resolve the remaining applicability/risk decision before Stable authorization. No standalone browser update or automatic monitor is introduced. The Stable workflow supports guarded owner publication; read-only validation, automatic protected tag creation and explicit authorization of the independent Stable publication remain required (#380). The source-cut date is not a claim of publication or deployment.

## [0.3.1] - 2026-11-24

### Maintenance and security — AMD64, single user, private network

This patch source cut incorporates the corrections from the integral v0.3.0 audit (#369) without introducing the planned v0.4.0 features. No Compose layout migration, expanded host mounts, changed bundled dependency pins or new vendor runtime distribution is introduced. Antigravity remains optional and experimental.

### Fixed

- Prevent project deletion in both Codex and Antigravity from descending into nested mounts, including same-device bind mounts. The shared deletion guard fails closed when mount information cannot be validated; GNU rm's filesystem restriction is supplementary, not the sole protection (#371, #374). A privileged concurrent remount is outside the atomicity guarantees.
- Extend the read-only TrueNAS ACL audit to the dataset root, structural parents and enabled workspace roots; check ownership, mode and effective ACL, distinguish intentional 0755 directories from private 0700 state, and report inconclusive/non-trivial ACLs instead of false OK (#372, #375).
- Enforce the Codex optional runtime manifest's owner-executable identity in both directions and validate intermediate directories within the configured runtime subtree before opening package files; preserve offline checks, bundled fallback and existing permission compatibility. Document the same-owner trust boundary and finite retention of previous generations (#114, #376).

### Maintenance

- Refresh reviewed Antigravity candidate discovery metadata only (#370); this does not install the candidate or change the admitted vendor runtime.

### Release boundary

The integral audit concluded APTO CON RIESGOS CONOCIDOS. Real TrueNAS smoke and both-role Doctor integrity were recorded for Edge source `163889c223014c0fd3137d9f92acdda9d37af8ba`. Host ACL acceptance and final release evidence are tracked in #377. The source cut does not publish stable/latest; the exact tagged source must pass the independent stable candidate build, security and promotion gates before publication. The image's scanner does not establish the vulnerability status of the host kernel.

## [0.3.0] - 2026-11-22

### Release scope — AMD64, single user, private network

The v0.3.0 source cut includes optional hosted Context7 for Codex and experimental Antigravity, the official read-only OpenAI Docs MCP for Codex, and pinned Playwright MCP with a matching Chromium Headless Shell in the image. The launcher remains navigation-only; no new public listener, shared agent credentials, expanded host mounts, automatic agent installation, ARM64 runtime support or persistent-data migration is introduced.

Antigravity remains optional, vendor-installed and experimental, without endorsement by Google. Context7 uses an external Upstash service and is enabled only through explicit per-role configuration; do not send private code or secrets in documentation requests. The ttyd/terminal upgrade and a fresh Google wrapper-policy review are separate follow-ups (#97, #174, #53).

### Security and validation

- Updated the official matched Playwright MCP / Playwright Core / Chromium Headless Shell source and verified the chromium security patch provenance for CVE-2026-125350 (#320, PR #359); future Chromium advisories remain tracked by #360.
- Added real hosted Context7 MCP protocol/tool smoke and agent-native checks for both Codex and Antigravity, with explicit network-test consent, strict result classifications and no cross-role OAuth/key access (#355, PR #356).
- Hardened the stable tag publisher to check immutable AMD64 runnable manifests and their labels/notices, run runtime smoke/auth/isolation, produce SPDX for base/final and Trivy reports, enforce fixable-critical vulnerability policy, and promote only the candidate OCI **index digest** whose AMD64 child manifest was tested (#346, PR #361).

### Publication boundary

This changelog section is a **source-release preparation**, not proof that `v0.3.0`, `stable`, `stable-amd64` or `latest` were published. The stable tag workflow rebuilds its own stable-channel OCI index from the reviewed source SHA; its digest need not equal the Edge index digest. Final TrueNAS acceptance, release-time third-party inventory review, the exact-head build/security gates and explicit operator authorization are tracked in #346 and #53.

### Added

- Context7 `Test` now performs consent-gated, read-only Streamable HTTP MCP calls to `resolve-library-id` and `query-docs` in both agent roles, distinguishing hosted tool success from agent-native authentication/usage; no Antigravity OAuth access or new persistent secrets (#355, PR #356).
- Bundled pinned Playwright MCP and a Chromium headless shell in the common image, with conservative per-role MCP enrollment for Codex and experimental Antigravity. Claude can reuse the same executable if installed later; no new HTTP endpoint or persistent browser profile.

### Changed

- Harmonized the complete Codex/Antigravity menu interaction tree (#357): Context7 Test and initial Install now share explicit `[y/N]` consent, while repair/removal keep the intentional `REINSTALL`/`REMOVE` confirmations; cancel/EOF/Back exit without launching the requested action. Provider-specific authentication remains separate.
- Added fail-closed menu-origin Context7 registration/key-state checks under the write lock, including protections against racing registration edits and newly created private keys. Explicit `--anonymous` remains intentionally destructive to the owned key; direct CLI contracts are unchanged.
- Improved read-only Context7 diagnostics to surface failure exit codes, unified next-launch approval summaries, guarded Antigravity preset changes behind confirmation, and kept historical numeric menu aliases for compatibility. Full EN/ES interaction audits and runtime regression fixtures cover the changes; no persistent layout or image-channel change.

### Bundled upstream version changes included in v0.3.0

- 2026-11-22 — mise 2026.11.11 → 2026.11.12.

- 2026-11-21 — Codex CLI 0.169.0 → 0.171.0; GitHub CLI 2.104.0 → 2.105.0; mise 2026.11.9 → 2026.11.11; npm 12.2.2 → 12.2.3; Playwright MCP 0.0.85 → 0.0.86; Ruff 0.17.5 → 0.17.6.

- 2026-11-17 — mise 2026.11.8 → 2026.11.9; uv 0.13.8 → 0.13.9; Context7 CLI (transient) 0.11.1 → 0.12.2.

- 2026-11-14 — Ruff 0.17.4 → 0.17.5.

- 2026-11-13 — mise 2026.11.7 → 2026.11.8.

- 2026-11-13 — Codex CLI 0.167.2 → 0.169.0; GitHub CLI 2.103.3 → 2.104.0; uv 0.13.7 → 0.13.8.

- 2026-11-12 — Codex CLI 0.167.0 → 0.167.2; mise 2026.11.5 → 2026.11.7; Node.js 24.22.2 → 24.22.3; Context7 CLI (transient) 0.11.0 → 0.11.1.

- 2026-11-09 — mise 2026.11.4 → 2026.11.5; yq 4.54.2 → 4.54.3; Context7 CLI (transient) 0.10.0 → 0.11.0.

### Ubuntu base image changes included in v0.3.0

- Ubuntu LTS base 26.04@sha256:6a06111c3b0a8600feadb270aec771dc239bf407b25625f93f44ab00e11f4d3c → 26.04@sha256:065aa8626841f16057b78b027b464cd59c4fac36c204c72dcbf48d66f5fa8a96.
- Ubuntu LTS base 26.04@sha256:065aa8626841f16057b78b027b464cd59c4fac36c204c72dcbf48d66f5fa8a96 → 26.04@sha256:d66b366dac61b575bee2aef07e9c26e8070096fbe84a3d4d3eb0da069b5d76db.

## [0.2.1] - 2026-11-09

### Maintenance release — official OpenAI documentation MCP for Codex

This patch release builds on the published `v0.2.0` AMD64, single-user/private-network stable core. It does **not** include a browser, Chromium, Playwright MCP, a new agent runtime, or changes to the TrueNAS persistent layout. The exact stable image is published only after the separate `v0.2.1` tag workflow succeeds.

### Added

- Official OpenAI documentation MCP enabled for empty, new Codex state only, with offline recoverable initialization, native management and selective Codex-only global guidance. Existing MCP configuration and optional Context7 remain unchanged; selective global guidance is updated on the next reconcilable managed session, including existing installations.
- Codex can use the hosted, read-only `openaiDeveloperDocs` MCP endpoint (`https://developers.openai.com/mcp`) for official OpenAI API/documentation search and page retrieval. New empty Codex state is initialized offline before vendor execution; already populated state, custom MCP configurations, intentional disable/removal decisions and optional Context7 are preserved. No added credentials, startup flags or Compose mounts. See [PR #312](https://github.com/eXPerience83/remote-dev-containers/pull/312) and [documentation](docs/openai-docs-codex.md).

### Changed

- 2026-11-08 — Codex CLI 0.166.0 → 0.167.0; mise 2026.10.25 → 2026.11.4; Ruff 0.17.3 → 0.17.4; yq 4.54.1 → 4.54.2; Context7 CLI (transient) 0.9.0 → 0.10.0.
- Refreshed the pinned `docker/login-action` GitHub Action via [PR #310](https://github.com/eXPerience83/remote-dev-containers/pull/310); no container runtime/tooling change was attributed to that CI-only action update.
- Updated the local source/image default version to `0.2.1`; bundled version pins remain authoritative in `versions.env`. The pending updater PR #314 (mise 2026.11.5, yq 4.54.3, Context7 CLI 0.11.0) is **not** included.

### Verification and support boundary

- [PR #312](https://github.com/eXPerience83/remote-dev-containers/pull/312) passed exact-head AMD64 build/smoke, Python initializer and agent-guidance regression tests, notices, SPDX SBOMs and Trivy critical-vulnerability gates, and published edge successfully after merge.
- Live Codex acceptance reported by the operator on 2026-11-09: `codex mcp list` and `codex mcp get openaiDeveloperDocs --json` succeeded, with direct `search_openai_docs` and `fetch_openai_doc` calls on Responses API, function calling and MCP documentation. Configuration/MCP JSON hashes remained unchanged during the check. This establishes actual search/read connectivity on the tested Codex session, **not** exhaustive fresh-state, network-outage or recreated-container acceptance.
- Experimental Antigravity remains optional, not a consumer of this Codex-only Docs MCP initializer. Chromium + Playwright MCP [PR #313](https://github.com/eXPerience83/remote-dev-containers/pull/313) is still in draft and specifically excluded pending a fail-closed Landlock implementation and real isolated TrueNAS acceptance. The separately planned full-repository transversal audit remains follow-up work.

## [0.2.0] - 2026-11-05

### First stable release — AMD64 single-user/private-network core

The first `v0.2.0` stable-channel release follows the local `0.2.0-beta.1` acceptance phase. Stable here means the reviewed **Codex-centered AMD64, one-user, private-network** deployment; the public 0.x interface may still evolve. Neither enterprise multi-tenancy, public-facing ports nor ARM64 runtime support are promised. Google Antigravity remains **optional/experimental**, installed only from the vendor's approved explicit runtime path and not bundled. The final stable publication will use its own exact-tag build, scan and digest promotion gates; this source version-cut PR does not itself publish or move registry tags.

Release highlights (see chronological Added/Changed/Fixed/Security entries below for implementation history):

- One canonical image reused by an isolated launcher, Codex and optional Antigravity role, with narrow private mounts, authenticated agent terminals, trusted-network launcher and recoverable browser/tmux sessions.
- Deterministic TrueNAS SCALE installation, Generic/POSIX private-state ACL auditing, project-scoped workspaces, persistence and role isolation.
- A locked **53-command universal baseline**, including Ruff, pytest, pre-commit, yq, shfmt and actionlint; Python 3.14.10 is default and Python 3.15.2 opt-in per compatible project. Current reviewed pins include Codex CLI 0.166.0, mise 2026.10.25, npm 12.2.2 and pytest 9.2.0; `versions.env` is authoritative.
- Reviewed supply-chain controls: immutable upstream digests/locks, notices, SPDX SBOMs, vulnerability scanning, exact-digest publication, experimental edge updates and a stable-only `latest` alias.
- Live TrueNAS PR2 acceptance is recorded in [#121](https://github.com/eXPerience83/remote-dev-containers/issues/121): both agents' tools, Python selection, notices, session recovery, persistent state and isolated role mounts were tested. The last verified deployment image used source `29d7ac8` and exact OCI digest `sha256:5661b49493bda394fad2c85c501bb4fc76913a5cee689ae1fc3df87d99066155`. Later updater/npm changes passed exact-head CI and published edge, without material changes to those deployment contracts; repeated full NAS recreation was not required. The complete ZFS host ACL audit remains separate operational hardening, not a claimed completed test.
- Periodic edge rebuilds passed actual scheduled runs on 2026-10-25 and 2026-11-01. #93 retains deferred fault-injection/rollback evidence, and does not change stable's strict exact-digest publication gate. The `v0.2.0` tag is gated on final source review, exact-head CI, tag-on-main and the stable publisher's own build/security/digest verification.

The `0.1.0-dev → 0.1.1-dev` entry under Changed records a **historical** source-version step; it does not override this `0.2.0` release. Previous tool patch versions in dated entries are historical integration evidence, not present-day pin claims. Compatibility wrappers and `CODEX_IMAGE` fallback remain supported throughout 0.2.x; warnings and documentation are updated consistently, and no compatibility alias is removed in this release.

### Dependency and base-image maintenance included in v0.2.0

These are the reviewed maintenance updates that accumulated during the first beta and pre-stable development period. They are preserved here as release history; the exact shipped versions and artifact hashes are defined by `versions.env`, `mise.lock` and the other committed lockfiles. Future entries continue under the now-empty machine-owned `Unreleased` sections.

#### Upstream tool version history

- 2026-11-05 — npm 12.2.1 → 12.2.2.
- 2026-11-03 — uv 0.13.6 → 0.13.7; Context7 CLI (transient) 0.8.2 → 0.9.0.
- 2026-11-02 — mise 2026.10.24 → 2026.10.25.
- 2026-10-30 — Codex CLI 0.165.0 → 0.166.0; mise 2026.10.21 → 2026.10.24; pytest 9.1.1 → 9.2.0.
- 2026-10-28 — Codex CLI 0.163.0 → 0.165.0; GitHub CLI 2.102.1 → 2.103.3; mise 2026.10.17 → 2026.10.21; Python 3.14.8 → 3.14.10; Python 3.15 3.15.0 → 3.15.2; Node.js 24.22.0 → 24.22.2; uv 0.13.4 → 0.13.6; Ruff 0.17.1 → 0.17.3; Context7 CLI (transient) 0.8.1 → 0.8.2.
- 2026-10-21 — GitHub CLI 2.102.0 → 2.102.1; mise 2026.10.13 → 2026.10.17; Context7 CLI (transient) 0.8.0 → 0.8.1.
- 2026-10-18 — mise 2026.10.12 → 2026.10.13.
- 2026-10-17 — Codex CLI 0.162.1 → 0.163.0; mise 2026.10.8 → 2026.10.12; Node.js 24.21.0 → 24.22.0; npm 12.2.0 → 12.2.1; uv 0.13.0 → 0.13.1; Context7 CLI (transient) 0.6.0 → 0.8.0.
- 2026-10-13 — Codex CLI 0.160.1 → 0.162.1; mise 2026.10.3 → 2026.10.8; uv 0.12.23 → 0.13.0; Context7 CLI (transient) 0.5.13 → 0.6.0.
- 2026-10-06 — Codex CLI 0.160.0 → 0.160.1; mise 2026.10.0 → 2026.10.3; uv 0.12.22 → 0.12.23; Context7 CLI (transient) 0.5.12 → 0.5.13.
- 2026-10-02 — Codex CLI 0.159.2 → 0.160.0; mise 2026.9.18 → 2026.10.0; Python 3.14.7 → 3.14.8; npm 12.1.0 → 12.2.0; uv 0.12.21 → 0.12.22.
- 2026-09-30 — Codex CLI 0.159.0 → 0.159.2; GitHub CLI 2.101.0 → 2.102.0; mise 2026.9.17 → 2026.9.18; uv 0.12.20 → 0.12.21.
- 2026-09-29 — Codex CLI 0.155.1 → 0.159.0; mise 2026.9.11 → 2026.9.17; npm 12.0.2 → 12.1.0; uv 0.12.17 → 0.12.20; Context7 CLI (transient) 0.5.11 → 0.5.12.
- 2026-09-19 — Codex CLI 0.154.0 → 0.155.1; mise 2026.9.9 → 2026.9.11; uv 0.12.15 → 0.12.17.
- 2026-09-16 — GitHub CLI 2.100.0 → 2.101.0; mise 2026.9.6 → 2026.9.9; uv 0.12.13 → 0.12.15.
- 2026-09-13 — mise 2026.9.5 → 2026.9.6.
- 2026-09-12 — mise 2026.9.4 → 2026.9.5; uv 0.12.12 → 0.12.13.
- 2026-09-10 — Codex CLI 0.153.4 → 0.154.0; mise 2026.9.3 → 2026.9.4; uv 0.12.11 → 0.12.12.
- 2026-09-09 — mise 2026.9.1 → 2026.9.3; Node.js 24.20.0 → 24.21.0; uv 0.12.10 → 0.12.11; Context7 CLI (transient) 0.5.10 → 0.5.11.
- 2026-09-05 — Codex CLI 0.153.2 → 0.153.4; uv 0.12.9 → 0.12.10; Context7 CLI (transient) 0.5.9 → 0.5.10.
- 2026-09-04 — Codex CLI 0.152.1 → 0.153.2; GitHub CLI 2.99.0 → 2.100.0; mise 2026.9.0 → 2026.9.1; Context7 CLI (transient) 0.5.8 → 0.5.9.

#### Ubuntu LTS base-image digest history

- Ubuntu LTS base 26.04@sha256:2260313b31c8c011cd2eebe728008efac1b3982be73eb71348ea2648d2c0e09b → 26.04@sha256:513c074113a871b51a8d16ab445c88779d6452d937a164fb5cc479f32668a41d.
- Ubuntu LTS base 26.04@sha256:513c074113a871b51a8d16ab445c88779d6452d937a164fb5cc479f32668a41d → 26.04@sha256:cd21a4f68a617580279d4b091cb18e3af9fa8a87500665f0ae5f7f757d17d367.
- Ubuntu LTS base 26.04@sha256:cd21a4f68a617580279d4b091cb18e3af9fa8a87500665f0ae5f7f757d17d367 → 26.04@sha256:da6fc2be547864451aa253836dd926da33623312df4a9a243e35dc877c378a78.
- Ubuntu LTS base 26.04@sha256:da6fc2be547864451aa253836dd926da33623312df4a9a243e35dc877c378a78 → 26.04@sha256:3595d7fc4286a33fad0fd853a4063e654287a9c3787437d7937c94ca3f7a804e.
- Ubuntu LTS base 26.04@sha256:3595d7fc4286a33fad0fd853a4063e654287a9c3787437d7937c94ca3f7a804e → 26.04@sha256:f144425ff09be612d6d9ad965196e9cdc23dae1f42110a8a11a3e9a8198759f7.
- Ubuntu LTS base 26.04@sha256:f144425ff09be612d6d9ad965196e9cdc23dae1f42110a8a11a3e9a8198759f7 → 26.04@sha256:c098726dd9b9733f3e885f8de0ef375206a311b0a317eadc40d347b1115fb944.
- Ubuntu LTS base 26.04@sha256:c098726dd9b9733f3e885f8de0ef375206a311b0a317eadc40d347b1115fb944 → 26.04@sha256:0e73b71479e7bc5f006bca872e25c3cd680dc052a0116f90d63ae363537db0dd.
- Ubuntu LTS base 26.04@sha256:0e73b71479e7bc5f006bca872e25c3cd680dc052a0116f90d63ae363537db0dd → 26.04@sha256:6a06111c3b0a8600feadb270aec771dc239bf407b25625f93f44ab00e11f4d3c.

### Release preparation (historical)

- Local `0.2.0-beta.1` source acceptance was performed using a separately published and traceable edge digest and actual two-role TrueNAS functional/security/persistence tests, recorded under #121/#31. It did not publish a SemVer prerelease or advance `stable`/`latest`.
- Enforce sequential PR integration instructions in `AGENTS.md`: refresh/rebase every PR after `main` advances, validate the refreshed exact head against the new base and check freshness again before guarded squash merge. The post-merge CI remains a defense-in-depth check, not a substitute for pre-merge verification.

### Added

- PR2 (#281): six pre-CI validation CLIs — Ruff 0.17.1, pytest 9.1.1 and pre-commit 4.7.0 in isolated hash-locked Python CLI environments, plus Aqua-locked Mike Farah yq 4.54.1, shfmt 3.14.1 and actionlint 1.7.12. The public baseline is now 53 commands; Python 3.14/3.15 project precedence, read-only root, private agent state and fail-closed behavior are intact. Exact-head CI and main-push AMD64 build/experimental edge publication succeeded on 2026-10-18. Live TrueNAS PR2 acceptance was subsequently completed under #121. The project owner approved a targeted distribution/license review and +70.41 MiB base / +68.06 MiB final uncompressed soft-budget exception under #53. This is not a stable release.
- Added bilingual TrueNAS first-install/update runbooks for exact-image-source bootstrap, preflight, host ACL audit and PR2 acceptance, reusing the existing canonical directory initializer rather than adding a second creation script.
- Bundle two independently locked CPython maintenance runtimes: Python 3.14.x remains the default/administrative interpreter, while compatible projects may explicitly select the parallel Python 3.15.x interpreter. Validate both versions on AMD64 and ARM64, preserve version-specific legal evidence and maintain both update lines without relaxing mise's fail-closed policy.
- Expanded the immutable common developer baseline with low-cost filesystem, process, network/DNS/TLS, archive and template diagnostics; promoted already-intentional `python3`, `sqlite3`, `xz`, `ps`, `pgrep`, `gcc` and `npx` commands; and added `tree` for bounded repository inspection while preserving project-owned tool/version precedence and deferring Corepack/Yarn/pnpm shims.
- Weekly exact-digest vulnerability rescanning for published AMD64 edge images with fresh Trivy evidence, bounded 30-day reports, a deduplicated automation-owned alert for fixable `CRITICAL` findings, fail-closed report validation and split scan/issue-write permissions; image rebuilding and promotion remain separate under #93.
- Human-readable edge build identities in `edge-YYYY.MM.DD-<7-char-sha>` form, backed by the existing full source revision/digest and an explicit embedded `local|dev|edge|stable` image-channel field.
- Bounded automated upstream changelog provenance that records only actual tracked component version deltas inside the automation-owned Unreleased section while preserving human-authored changelog text.
- Deterministic Renovate-owned Ubuntu base-image changelog provenance in a separate bounded Unreleased block; Ubuntu tag/digest changes advance one machine-owned state anchor in the same human-reviewed PR, while CI-only GitHub Action/frontend pin maintenance is not mislabeled as a bundled runtime update.
- Scheduled Antigravity review automation that discovers the current official installer/payload pair from bounded fixed-origin bytes as data without executing vendor code, records changed pairs as metadata-only review state and keeps executable inspection behind the explicit trusted review workflow.
- Bounded, write-only OSC 52 handling for native Codex `/copy`, served through ttyd 1.7.7's supported `--index` path with deterministic upstream-baseline, provenance, notice and SPDX checks.
- Shared remote-development base built on Ubuntu 26.04 LTS.
- Browser-accessible Codex CLI environment using ttyd and persistent tmux sessions.
- Git, Git LFS, OpenSSH client and GitHub CLI.
- Python 3.14, Node.js 24 LTS, npm 12, uv and mise.
- Separate persistent paths for workspaces and Codex, GitHub, Git and SSH configuration.
- AMD64 build, configuration validation and runtime smoke tests.
- Verification that the effective Ubuntu and Codex release pins match their Dockerfile defaults.
- Secure-by-default agent-terminal web startup guard requiring authentication unless explicitly overridden.
- SBOM and provenance generation in image publication workflows.
- Renovate dependency tracking, including grouped Ubuntu LTS base updates and immutable GitHub Action pins.
- Public experimental `edge` images with commit-addressed `sha-...` tags and published digests for reproducible testing.
- Explicit owner-authorized `dev` / `dev-amd64` image channel for reviewed pre-merge PR candidates, while preserving candidate-specific tags and immutable digests.
- Bounded release-channel validation that keeps `dev`, `edge`, `stable` and `latest` publication sources and tag promotion boundaries distinct.
- CodeRabbit configuration focused on Dockerfiles, Bash, Python launcher code, GitHub Actions, Compose and security-sensitive changes.
- Shared tmux mouse and scrollback configuration for browser terminals.
- Persistent credential permission hardening for Codex, GitHub CLI, Git and SSH state.
- Embedded image channel and source revision metadata exposed in the launcher, menu, diagnostics and `remote-dev-version`, together with the installed Codex CLI version reported at runtime.
- Trivy JSON reports for all critical findings in locally built images and exact publication candidates; only findings with a known fixed version fail the gate.
- Committed mise runtime configuration and lock data for Linux AMD64 and ARM64, plus validation and a documented regeneration helper.
- Accepted architecture contract for one user-installed App, one final image digest, one launcher and isolated per-agent services with private state.
- A single `run-codex` command launcher shared by menu, resume and direct-start paths so the supported TrueNAS policy cannot silently diverge.
- Canonical `start-remote-dev-web`, `remote-dev-menu`, `remote-dev-doctor` and role-aware healthcheck commands.
- Implemented fixed `REMOTE_DEV_ROLE=launcher|codex|antigravity|shell` resolution; Antigravity is optional/experimental and `claude` remains reserved/unimplemented.
- Validated `REMOTE_DEV_CODEX_APPROVAL_MODE=autonomous|guarded`, one-launch menu/CLI overrides and diagnostics that report the effective upstream policy and its source.
- Added first-class Antigravity `autonomous|guarded` approval modes with one-launch Start/Continue overrides, offline Guarded compatibility diagnostics, and explicit `request-review|strict` provider preset selection that changes only `toolPermission` while leaving the outer container and vendor sandbox boundaries unchanged.
- Canonical local image tags `remote-dev-base:local` and `remote-dev:local`, plus compatibility tags that are verified to share the same image IDs.
- Canonical GHCR package `ghcr.io/experience83/remote-dev`; edge, stable and PR-candidate publication use only this runtime package after exact-digest scanning.
- Compose regression tests for canonical defaults, legacy fallback, canonical precedence and empty-value handling across generic and TrueNAS files.
- Stateless `remote-dev-launcher` page with fixed navigation, a password-free current default, origin checking, nonce-based CSP, method restrictions and a secret-free health endpoint.
- Generic and TrueNAS stacks using the same image reference for the launcher on port 7680, Codex on port 7681 and optional experimental Antigravity on port 7682 while retaining disjoint mutable state.
- Existing `compose/launcher-auth.yml` advanced override for optional environment-backed launcher Basic authentication without adding a persistent credential mount; it is not part of the normal current deployment path.
- Automated launcher routing/isolation tests, launcher mount-boundary checks and runtime same-image-ID verification.
- Canonical `REMOTE_DEV_DATA_ROOT` layout with separate `workspaces` and per-role `state` boundaries.
- Host-side canonical data-layout preflight with regression tests for missing, symlinked or malformed persistent paths.
- Deterministic host-side data-layout bootstrap sharing one canonical path contract with preflight; it requires an existing administrative root, creates only missing role-private descendants, is idempotent, preserves existing paths/content/modes including deliberate TrueNAS child-dataset mountpoints, and creates no browser-password secrets tree.
- Read-only TrueNAS ACL audit plus English/Spanish Generic/POSIX private-state contract and NFSv4 migration/rollback guidance, validated on real TrueNAS data before the documentation synchronization.
- Static Compose regressions for exact role-scoped mount targets, the launcher's bind/persistent-mount boundary and removal of the earlier experimental data-root names.
- Antigravity conversation entry points using normal Start with in-TUI `/resume` for browsing older conversations and the vendor-supported `--continue` path for the latest conversation.
- Optional Codex-only Context7 integration using the external Upstash-hosted Streamable HTTP MCP endpoint, with explicit status/install-repair/test/update/remove actions, no bundled Context7 runtime, an owned marked config block, private optional API-key storage and English/Spanish user documentation.
- Optional Context7 device-code onboarding for Codex that transiently runs an exact published `ctx7` login flow, adopts only the resulting long-lived API key into the existing private Remote Dev state, and retains manual-key and anonymous fallbacks.
- Role-neutral project discovery and management below each private agent `/workspace`, including select/create/delete menu actions, exact-name destructive confirmation and bounded direct-mode selection through `REMOTE_DEV_PROJECT`.
- Bilingual TrueNAS SCALE YAML quick-start documentation plus a practical user guide for projects, Codex Resume exact-path behavior, browser/tmux controls, `AGENTS.md` verification, persistence and project-owned tooling.

### Changed

- 2026-11-05 — Prepared the first `v0.2.0` source release from the accepted `0.2.0-beta.1` phase: synchronized `BASE_VERSION`, both image Dockerfile defaults, the dated changelog and bilingual release/TrueNAS documentation ([#307](https://github.com/eXPerience83/remote-dev-containers/pull/307)). The already validated TrueNAS roles, mounts and persistence were left intact; the tag-only stable publisher independently builds, scans and promotes an exact digest. The separately reviewed [#305](https://github.com/eXPerience83/remote-dev-containers/pull/305) corrected the version-cut instructions in both languages.

- Reference-image rebuilds (`remote-dev-base:pr2-before` and `remote-dev:pr2-before`) and four optional before-image SPDX/Trivy reports are performed by `scripts/measure-tooling-image-delta.sh`, invoked only on explicit `workflow_dispatch` with `compare_images=true`. Normal PR/main builds run the candidate-image checks without rebuilding previous images; mandatory smoke, notices, SPDX and Trivy gates remain unchanged.
- Earlier development advanced the local source baseline from `0.1.0-dev` to `0.1.1-dev` (historical, superseded by the 0.2.0 beta candidate). This does not create a stable release: edge publication keeps its dated `edge-YYYY.MM.DD-<short-sha>` identity and stable/latest remain reserved for an explicit SemVer release.
- Clarified the current browser-password policy: Codex and enabled Antigravity require only a non-empty single-line configured value unless an explicit reviewed insecure override is used; Remote Dev does not enforce minimum length, composition or cross-agent uniqueness, and the two agent configuration entries may intentionally reuse the same password pending a future browser-access/security decision.
- Clarified that the current launcher is a password-free navigation surface rather than the stack's central authentication boundary. Stronger single-entry launcher/gateway authentication remains future #181 work; the existing launcher-auth override is advanced/non-default and is not required for the normal deployment.
- Synchronized the public/project documentation with the implemented single-stack topology: Antigravity is an optional experimental official-CLI integration with completed #29/#96/#106/#131 technical evidence and recorded #53 policy disposition; agent browser authentication uses configuration-backed `WEB_PASSWORD`; the TrueNAS reference host layout is Generic/POSIX with the read-only ACL audit; #83 review automation and #189 Renovate provenance are shipped rather than future work.
- Edge publication now embeds the dated build identity as OCI/runtime version metadata while the mutable `edge` tags remain unchanged; `dev`, stable SemVer tags, `latest = stable`, full source SHA and immutable digest semantics are preserved.
- Grouped upstream-update PRs now add `CHANGELOG.md` to their deterministic tracked set and record exact old-to-new component version deltas; digest/notice-only refreshes do not create fake version entries.
- Standardized protected-agent browser authentication on one per-agent `WEB_PASSWORD` contract, retired the alternative password-file path and removed browser-password files from the persistent data layout/preflight; the launcher remains outside that current password contract.
- TrueNAS YAML first-install setup now starts from one administrator-created Generic/POSIX root dataset and uses same-revision bootstrap, preflight and host ACL audit instead of a hand-maintained `mkdir` list or mode-bit-only assumptions; ordinary descendants are the default while deliberate child datasets remain supported and untouched.
- Moved normal Codex and Antigravity temporary files and uv/npm/pip caches from the bounded `/tmp` tmpfs to a safely prepared hidden tree in each role-private disk-backed workspace, while preserving trusted staging and credential-environment boundaries.
- Updated the immutable bundled Codex baseline to `0.149.1` and migrated guarded mode from the retired `approval_policy=untrusted` value to launch-scoped untrusted trust for the active project, preserving the outer-container boundary and one-launch mode precedence.
- Made optional Codex runtime status and menu inspection lightweight and offline, added an offline full-SHA `verify` command, and made Codex diagnostics fail on full runtime-integrity errors. A newer optional runtime is still fully verified before launch; equal or older optional runtimes keep the bundled CLI without package hashing.
- Made informational Antigravity status and menu inspection lightweight and offline, added explicit full-SHA `verify`, and retained exactly one mandatory full verification before execution. Antigravity diagnostics now perform full verification and fail on integrity errors; damaged state still blocks launch without a bundled fallback.
- Migrated the effective base image from Ubuntu 24.04 to Ubuntu 26.04 LTS.
- Updated maintained GitHub Actions to their current major releases.
- Changed the edge channel from private validation to public experimental development testing.
- Defined the permanent image-channel hierarchy as `dev -> edge -> stable = latest`; `latest` now has an explicit contract as a stable-only alias and must never follow `edge` or `dev`.
- Updated project documentation to state clearly that no stable release exists yet.
- Changed the generic and TrueNAS Compose defaults to `ghcr.io/experience83/remote-dev:edge-amd64` through the canonical `REMOTE_DEV_IMAGE` variable.
- Retained `CODEX_IMAGE` as a lower-priority compatibility fallback throughout `v0.1.x` and extended support through `v0.2.x`; removal requires a separate reviewed migration. Registry values should use the canonical `ghcr.io/experience83/remote-dev` package.
- Retired the legacy `ghcr.io/experience83/codex-remote-dev` GHCR package before the first stable release so publication maintains only `remote-dev-base` and the canonical `remote-dev` runtime package.
- Updated the pinned Codex CLI from `0.144.4` to stable `0.145.0`.
- Updated the reviewed stable toolchain to mise `2026.7.14`, Node.js `24.18.0` LTS, npm `12.0.1` and uv `0.11.32`; Python `3.14.6`, GitHub CLI `2.96.0` and ttyd `1.7.7` were already current.
- Changed stable upstream checks from weekly to daily and made the update branch reusable.
- Changed relevant merges to `main` to publish a new edge image automatically after required checks pass.
- Removed the system Bubblewrap package and executable from the default image because they cannot provide a nested namespace sandbox on the supported TrueNAS profile and must not be mistaken for an active security boundary. Codex's own packaged fallback is not used by the supported launcher.
- Changed Codex startup to disable the unsupported inner sandbox explicitly with `--sandbox danger-full-access` and use autonomous `never` approvals by default. Guarded mode now uses launch-scoped untrusted project trust under the post-0.149 Codex model.
- Changed diagnostics to report the fixed sandbox, project approval mode, exact upstream approval policy and selection source explicitly.
- Simplified the Codex menu to fixed start/resume actions plus a next-launch approval selector whose autonomous/guarded override is consumed once and then resets to the configured deployment mode.
- Bound displayed image identity to metadata embedded during the image build rather than runtime environment overrides.
- Changed upstream automation to update release versions and their architecture-specific SHA-256 pins together.
- Extended upstream automation to follow final Codex, GitHub CLI, ttyd, mise and uv releases, plus maintenance updates within the selected Python 3.14, Node 24 LTS and npm 12 lines; major runtime-line changes remain manual decisions.
- Assigned npm updates exclusively to the grouped upstream workflow to avoid competing Renovate pull requests.
- Added an official `SHA256SUMS` fallback for upstream releases such as ttyd that do not expose GitHub asset digest metadata.
- Centralized the fixable-critical Trivy gate so build, edge and stable workflows share the same enforcement logic.
- Extended upstream automation to regenerate and review the mise lock whenever runtime versions or resolved artifacts change.
- Updated the pinned stable releases to Codex CLI `0.146.0`, mise `2026.7.16` and uv `0.12.0`, and refreshed the locked Python 3.14.6 artifacts.
- Superseded the earlier separate child-image plan with a single-stack architecture that reuses one final image digest across fixed launcher and agent roles.
- Changed `start-codex-web`, `codex-menu` and `codex-doctor` into compatibility wrappers around the canonical role-neutral implementation while retaining legacy `START_MODE=menu|codex|shell` behavior.
- Limited persistent-state hardening for `REMOTE_DEV_ROLE=shell` to common GitHub, Git and SSH state so that the neutral shell role does not inspect or modify Codex state.
- Changed local build and CI references from `codex-remote-dev*` to the canonical `remote-dev*` names while retaining local and variable compatibility aliases through `v0.1.x`, with the fallback extended through `v0.2.x`.
- Changed all public runtime publication paths to use the canonical `remote-dev` package only; legacy package tags are no longer created.
- Changed the normal TrueNAS x-portal entry from the Codex terminal to the launcher while retaining the existing independently authenticated Codex port and data layout.
- Changed the image healthcheck from Codex-specific process checks to a fixed role-aware command.
- Changed the stateless launcher to remain password-free in the current localhost/LAN/Tailscale/private-mesh deployment model; the advanced launcher-auth override is retained but is not the normal security boundary.
- Replaced the Codex-specific persistent directory contract with one clean role-neutral administrative root. No data-path alias, migration script, automatic copy, deletion or compatibility symlink is provided.
- Changed all persistent bind mounts to long syntax with `create_host_path: false` as defense-in-depth and made the explicit host preflight authoritative because some Compose implementations may ignore that option.
- Moved the TrueNAS reference paths under `/mnt/Pool1/remote-dev`, separating Codex and Antigravity workspace and role-private state trees from browser authentication configuration.
- Kept optional SMB workspace integration and Windows/Git validation under #71 while moving the TrueNAS host private-state ACL contract to the completed Generic/POSIX audit/migration work under #186.
- Changed `/workspace` from an implicit repository working directory into a private project collection root; Codex and experimental Antigravity start/resume now resolve a concrete `/workspace/<project>` through the shared bounded resolver. Shell mode remains at the collection root.
- Changed successful project Select/Create actions to return directly to the calling Codex/Antigravity menu with the active project ready for Start/Resume/Continue, while Delete and recoverable invalid/failed/cancelled project actions remain in `Projects...`.
- Replaced Antigravity's menu-triggered prompt-text-dependent automatic `/resume` injection with a Codex-aligned two-action menu: Start opens the normal TUI and advertises in-TUI `/resume` for older conversations, while Continue latest uses the vendor-supported `--continue` path.

### Fixed

- 2026-11-05 — Restored the real scheduled upstream updater after mise's 2026.11.x lockfile-format and strict safe-mode bootstrap incompatibilities. [#303](https://github.com/eXPerience83/remote-dev-containers/pull/303) corrected the isolated locked-install invocation; [#304](https://github.com/eXPerience83/remote-dev-containers/pull/304) admitted reviewed transient lock formats 3/4 and added a checksum-verified real-upstream compatibility probe that **defers only incompatible mise releases**, retaining `MISE_SAFE=1`, `--locked`, dual-platform URL/SHA-256/provenance validation and the approved `mise 2026.10.25` binary. Subsequent `Check upstream versions` [run #116](https://github.com/eXPerience83/remote-dev-containers/actions/runs/42005231715) succeeded and generated independently reviewed [#306](https://github.com/eXPerience83/remote-dev-containers/pull/306) (npm 12.2.2 plus metadata-only Antigravity candidate discovery). Runtime installation of the new Antigravity candidate remains excluded.

- 2026-10-28 — Repaired the automated upstream updater after three distinct failed runs: [#291](https://github.com/eXPerience83/remote-dev-containers/pull/291) bootstraps the exact administrative Python in isolated mise state before native uv/PyPI graph resolution; [#292](https://github.com/eXPerience83/remote-dev-containers/pull/292) defers only PyPI CLI releases younger than the 24-hour resolver cutoff instead of emitting incomplete locks; [#293](https://github.com/eXPerience83/remote-dev-containers/pull/293) removes stale fixed versions from post-update dual-Python regression fixtures and regenerates hashed Python CLI legal notices before strict validation. The subsequent reviewed [upstream PR #294](https://github.com/eXPerience83/remote-dev-containers/pull/294) merged with the refreshed Python 3.14/3.15 lockfiles and other tool updates. No supply-chain bypass or new stable release was introduced.

### Security

- Security fix #286 (2026-10-21): replaced both architecture-locked Python 3.14.8/3.15.0 standalone builds with upstream `20261020` packages carrying patched `pip 26.2.2` / `certifi 2026.10.19`, and repinned `uv` to patched 0.13.4. Both base/final Trivy reports now have **zero fixable CRITICAL** on the reviewed final-head CI. Verified four upstream Python archive digests, two uv digests, runtime notices and SPDX evidence; no scanner suppression or stable release.
- TrueNAS hardening fix #285 (2026-10-21): pre-create `/usr/share/doc/remote-dev` with `root:root 0755` so license/notice files remain traversable even under `cap_drop: [ALL]`; add build-time and cap-dropped functional regression tests. TrueNAS notice-directory and role acceptance was subsequently recorded under #121.

- Hardened launcher, Codex and experimental Antigravity outer containers with read-only root filesystems, `cap_drop: [ALL]`, exact role capability whitelists, private bounded `/tmp` and `/run` tmpfs mounts, explicit PID ceilings and live same-image isolation/toolchain assertions; `/tmp` remains `noexec`, while executable Codex update and Context7 staging remains bounded under transient `/run`.
- Reduced the launcher further after retiring file-backed browser secrets: production launcher containers now start directly as UID/GID `65532` with no added capabilities, while remaining free of bind, persistent, and agent-state mounts and under `no-new-privileges`.
- Added a narrow Antigravity-private `state/antigravity/config` bind at `/root/.gemini/config` so the official CLI can persist project configuration below `projects/` without making the read-only container root or all of `/root/.gemini` writable; host preflight, startup hardening and cross-service canaries enforce the separate boundary.
- Codex runtime update probes now use a fixed transient executable staging root under `/run`, verify its real execution capability before download, and normalize extracted package directories independently of restrictive umasks while ignoring caller-controlled `TMPDIR` and preserving the intentional `noexec` `/tmp` mount, UID/GID `65534` probes, synthetic credential-free state and immutable bundled fallback.
- Web authentication remains required by default for Codex and other protected agent terminals; the current stateless non-proxy launcher remains password-free on a trusted local/private network.
- The existing advanced launcher-auth override uses only launcher-specific environment configuration and adds no bind or persistent mounts; agent passwords never enter the launcher. It is not required by the normal deployment flow.
- The base launcher receives no agent workspace, Codex state, GitHub CLI state, Git configuration, SSH state, agent password or Docker socket.
- The launcher never embeds or forwards terminal credentials and does not relay terminal HTTP/WebSocket traffic.
- The launcher validates routing inputs, checks matching origins when supplied, sends a restrictive CSP and rejects state-changing HTTP methods.
- The supported Compose configuration avoids privileged mode, host networking and the Docker socket.
- Image startup and publication fail when repository version pins are inconsistent.
- Codex stable release tags are validated to reject prerelease identifiers.
- Stable image publication also requires the tagged commit to belong to `main` history.
- Codex and GitHub credential files are tightened after startup, login and interactive sessions.
- Direct `START_MODE=codex` and `START_MODE=shell` sessions reapply credential hardening when their foreground process exits.
- Runtime tests keep `no-new-privileges`; they do not add `SYS_ADMIN`, privileged mode or unconfined security profiles to force a nested sandbox.
- The supported TrueNAS security boundary is each outer container; the inner Codex sandbox is disabled explicitly in both autonomous and guarded modes.
- Autonomous mode can act on all state mounted into Codex without confirmations; guarded prompts add friction but are not a sandbox or a substitute for narrow mounts.
- The Codex command launcher rejects arbitrary sandbox/approval flags, dangerous aliases, relevant config overrides and invalid project-owned mode values before Codex starts.
- Public availability does not change the warning against exposing ports 7680, 7681 or 7682 directly to the Internet.
- Third-party GitHub Actions are pinned to immutable commit SHAs.
- The Ubuntu base image is pinned to an immutable OCI digest.
- Downloaded Codex, GitHub CLI, ttyd and mise assets are verified against repository-controlled architecture-specific SHA-256 values.
- Python, Node.js and uv install from committed artifact URLs and SHA-256 values in strict mise locked mode, with GitHub artifact attestations required where supported.
- Publication workflows scan exact pushed digests before promoting public tags; `remote-dev` runtime tags are verified against `REMOTE_DEV_DIGEST`, while `remote-dev-base` promotion metadata is checked separately against `BASE_DIGEST`.
- The parent Remote Dev data root is never mounted wholesale; each service receives only the specific child paths required by its role.
- The host bootstrap/preflight contract rejects missing roots, unsafe symlink ancestry and malformed persistent paths before deployment while preserving existing administrator-created paths rather than silently rewriting them.
- The TrueNAS host ACL audit rejects NFSv4/non-trivial or broadened private-state ACL conditions against the reviewed Generic/POSIX reference contract without mutating the filesystem; Doctor deliberately does not claim to infer host ACL type from inside the container.
- Agent credentials, GitHub state, Git configuration, SSH state and workspaces remain private per service.
- Project selection is a working-directory contract, not an intra-service filesystem sandbox: the full role-private `/workspace` mount remains accessible to processes in that agent container, including sibling projects.
- Project names/selectors are constrained to direct non-symlink children of the validated role workspace; create/delete cannot target arbitrary paths, and recursive deletion requires exact project-name confirmation.
- Remote Dev-managed Context7 API keys are kept out of Codex TOML, arguments and diagnostics, stored only in restrictive Codex-private state, and injected only into the Codex process for a healthy Remote Dev-managed integration; unmanaged Context7 configuration is never overwritten and passive lifecycle/status paths do not contact the external service.
- Context7 device login executes the pinned transient vendor CLI only after explicit user action in credential-minimized private state, disables npm lifecycle scripts and vendor telemetry, drops root execution to an unprivileged identity, validates the returned long-lived key before adoption, and removes the complete transient CLI/login/cache state afterward.
- Antigravity remains unbundled and experimental under the recorded #53 human support interpretation: Remote Dev uses only the official `agy` runtime path, does not implement an alternative Antigravity client or reuse Google/Antigravity OAuth for other agents/services, and does not present review evidence as vendor signing/certification/endorsement.
