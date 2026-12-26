# Decision log

## D001 — no codex-universal base

Rejected as the default because its multi-version toolchains make the image unusually large. It remains a reference and possible future `full` variant.

## D002 — shared lightweight base

Superseded by D008. The original decision proposed separate Codex and possible Antigravity child images sharing base layers. The accepted target now uses one final image digest for all fixed service roles.

## D003 — root runtime

Accepted for v0.1. Simplicity and predictable permissions take priority, with strict host-mount and network boundaries.

## D004 — AMD64 first

Accepted. AMD64 is the only stable target until native ARM64 builds and smoke tests are available.

## D005 — GitHub CLI is essential

Accepted. Authentication, cloning, pull requests and Actions diagnostics are expected parts of the environment.

## D006 — image rebuilds replace r14-style mutation

Accepted. The image contains required common tools. Runtime scripts diagnose and configure credentials but do not perform broad package upgrades.

## D007 — latest Ubuntu LTS base

Accepted. The project targets Ubuntu 26.04 LTS and will track later Ubuntu LTS releases through tested migration pull requests. Floating tags such as `latest` are not used in reproducible builds. The effective pin in `versions.env` and the Dockerfile default must remain synchronized and are checked before every build.

## D008 — one final image and one user-installed stack

Accepted. A user deploys one Remote Dev App or Compose stack. The launcher and each enabled agent service reference the same final image digest with a fixed role. Docker reuses the immutable layers instead of building or storing an independent toolchain image per agent.

This rejects both a single container holding every agent's private state and several manually maintained TrueNAS Apps, one per agent.

## D009 — one isolated service per agent

Accepted. Codex, Antigravity and any future Claude integration run in separate services. Each agent service has its own workspace/worktree, authentication configuration, history, GitHub CLI state, Git configuration, SSH keys and integration credentials.

Separate authentication configuration does not imply that browser-password values must differ; current password strength/reuse policy is deferred. The parent data directory and broad home/tool directories are never mounted wholesale. Sharing a writable checkout between agents is not the default.

## D010 — the launcher is not a container control plane

Accepted. The launcher exposes the primary user entry point and routes only to fixed services declared by the stack. It receives neither the container-engine socket nor agent credentials and does not create privileged child containers dynamically.

The current launcher is deliberately password-free and is not the central authentication boundary. A future secure single-entry/gateway design belongs to #181.

## D011 — optional proprietary agents use explicit vendor-sourced installation

Accepted. Optional proprietary agents are installed or updated only by an explicit reviewed action from an official vendor-controlled source unless redistribution rights are confirmed and documented.

A missing optional agent is reported as unavailable and is never downloaded silently during normal startup. Claude Code remains a future path until a dedicated implementation and validation decision is made.

## D012 — outer containers are the supported TrueNAS isolation boundary

Accepted. The project does not weaken TrueNAS/Docker with privileged mode, `SYS_ADMIN`, unconfined profiles, host-root mounts or a container-engine socket to force a nested sandbox.

The default image omits system Bubblewrap and the supported Codex launcher explicitly disables the unsupported nested sandbox. Approval prompts do not replace the outer-container boundary.

## D013 — one configuration-backed agent browser password contract

Accepted. Protected **agent** browser-terminal endpoints use one runtime variable, `WEB_PASSWORD`, populated from a separate deployment configuration entry for each agent service so roles can be changed independently.

The former browser-password file/mount/secret mechanism is retired. A privileged TrueNAS/Docker administrator can inspect deployment configuration and is inside the product trust boundary; moving the same application password to another host file does not create administrator secrecy.

For the current pre-stable contract, a protected agent endpoint requires only a non-empty single-line password. Remote Dev does **not** enforce a minimum length, character-composition rule or cross-service uniqueness, and an operator may intentionally reuse the same value for Codex and Antigravity. Any stronger password/access rule requires a future explicit browser-security decision rather than being inferred from separate configuration entries.

The launcher is outside this current password contract: the normal supported launcher remains password-free and receives no agent password. A future #181 decision may redesign the launcher into the secure entry point for agent services.

## D014 — Antigravity remains an experimental official-CLI integration

Accepted after the #96 technical admission work and the dated human #53 policy/terms reconciliation.

Remote Dev may expose Antigravity as an optional **experimental** integration because it launches Google's official `agy` CLI inside the isolated Antigravity role rather than implementing an alternative Antigravity service protocol/client or reusing Google/Antigravity OAuth for another coding agent or service.

The support boundary is deliberately conservative:

- use only the reviewed official Google installer/runtime path;
- keep install/update explicit and user initiated;
- keep vendor automatic update disabled for supported sessions;
- do not redistribute Google proprietary installer/CLI bytes in the repository or image;
- keep credentials/runtime/state private to the Antigravity role;
- preserve the review-pending admission/integrity safeguards;
- retain non-affiliation and applicable vendor terms/privacy wording;
- never describe the project decision or review evidence as Google approval, certification, signing or endorsement.

**2026-11-14 — second owner disposition (retained).** After an out-of-cycle source and code audit, the owner explicitly chose to **keep** Antigravity optional and experimental. Remote Dev exposes Google's own **interactive** CLI through a privately deployed `ttyd`/PTY/`tmux` terminal (web credentials and origin checks are configurable; disabled checks require compensating protection, as documented in the [audit](antigravity-remote-terminal-policy.md)); it does not use the consumer account as a model backend for Codex or another agent. The user requests official installation and the manager downloads/validates the installer on the user's behalf; the executable is not redistributed with the image. Google's CLI guidance supports SSH/`tmux` and a [specific developer-forum reply](https://discuss.ai.google.dev/t/tos-violation-appeal-request/199917) supports interactive `agy` within Docker over SSH. At that date Google's FAQ and §6 used broader restrictions on third-party wrapping; see the later re-review below. This is a **project support/risk decision**, not a vendor authorization or immunity from account enforcement. No runtime disablement or switch to Claude/API-key is authorized by it.

The exact source evidence, process/terminal/OAuth data flow, counterexample and limits of interpretation are in the [Antigravity remote-terminal policy](antigravity-remote-terminal-policy.md) ([español](antigravity-remote-terminal-policy.es.md)). A future terminal replacement that preserves only PTY I/O does not create a new model client. A material change to vendor terms, FAQ, privacy/auth model, installer origin, terminal/data flow or official CLI guidance triggers another review under #53. The standing #53 issue remains open; this decision does not override the independent #95/#320 release gates.

**2026-12-04 — provider wording re-reviewed (no scope change).** Current [§6](https://antigravity.google/terms) and [FAQ](https://antigravity.google/docs/faq) now expressly distinguish permitted use of supported interfaces to the unmodified harness from prohibited external credential use, runtime bypass, raw model proxying and entitlement pooling. This materially reduces the November classification ambiguity. Retain the existing private, interactive, optional and experimental integration and non-redistribution boundary; the wider provider permission does not automatically expand Remote Dev support. See [current review and historical audit](antigravity-remote-terminal-policy.md) and #53. No vendor-specific certification, new runtime policy, or release acceptance follows.

## D015 — release maturity and build identity are separate

Accepted. The original order was `dev -> edge -> stable = latest`. With candidate publication retired, pre-merge checks run in CI or locally. The public order is `edge -> stable = latest`.

An edge build may have a dated identity such as `edge-YYYY.MM.DD-<short-sha>`, but the separate channel remains `edge`; the full source SHA and OCI digest are stronger provenance. Stable publication continues to use exact SemVer and `latest` is only an alias of the same stable digest, never of `dev` or `edge`.

The repository's local source version may advance independently of published images. The `0.2.0` source cut follows an accepted `0.2.0-beta.1` TrueNAS phase; it is not itself proof of a tagged stable release. Published edge keeps its dated identity and `stable`/`latest` require the independent exact `v0.2.0` publisher.

## D016 — Context7 is a role-local hosted MCP registration with explicit reinstall

Accepted as the target contract on 2026-11-13. **Implementation subsequently merged** as [PR #324](https://github.com/eXPerience83/remote-dev-containers/pull/324) and reached experimental Edge; both agents passed real hosted Context7 MCP calls on TrueNAS, while **Antigravity OAuth persistence after container recreation, rollback and #53 hosted-provider disposition remain outstanding** (see [#95](https://github.com/eXPerience83/remote-dev-containers/issues/95)). This decision does **not** certify stable release readiness. Context7 is hosted and no persistent Context7 runtime binary is part of the image. The shipped image supplies a diagnosis/reinstall **manager** for each agent role; the operator explicitly reinstalls only the Context7 registration, not the agent or its other MCPs. Legacy narrow `repair` may remain but must not drive the core experience.

Codex uses role-private TOML with an existing private Context7 API key. Antigravity uses independent role-private global MCP JSON and installs the official Streamable HTTP endpoint **without inserting a Codex API key**. The user can later authenticate to Context7 using Antigravity's **native OAuth**; a successful login and tool calls were observed in Edge, but preservation across container recreation remains pending under #95; no copying/inlining of Codex keys and no assumption of secret-variable interpolation. Protect user-customized credential-bearing Antigravity entries from overwrites. Workspace/plugin MCP entries are user-owned. Never perform setup on startup or from passive `status`/`plan`/Doctor.

Require provider-native isolated scope, full proposed-config validation, preserved unrelated MCP semantics, safe locks, backups, idempotence, no secret logs, explicit network tests and independent real agent MCP-tool acceptance. Codex TOML must preserve unrelated raw bytes; Antigravity JSON may normalize formatting but must preserve unrelated values and private original bytes in backup. Ambiguous or unsafe scope fails closed. The **Context7 hosted-service terms/privacy sign-off under #53** and **TrueNAS recreation/rollback GO under #95** are mandatory **before claiming full stable-release acceptance** of this integration. **D017 expressly authorized shipping PR #324 on experimental `edge` first, followed by real-agent field acceptance**; that exception did not silently complete or waive either outstanding gate, and does not authorize promoting `stable`/`latest`. Prior CLI review alone is not approval for this new hosted service integration.

Rejected alternatives: special-casing a user's broken TrueNAS file, deleting whole MCP configuration, reinstalling an agent/container, installing persistent `ctx7` via npm, copying credentials between roles, automatic self-repair and publishing Edge as proof before real agent acceptance. Rationale, milestones and negative tests: [Context7 lifecycle plan](context7-mcp-lifecycle-plan.md) ([Spanish summary](context7-mcp-lifecycle-plan.es.md)).

## D017 — Context7 integration-first Edge acceptance sequence

The project owner authorized on 2026-11-13 a revised rollout for PR #324: **do not publish a dev candidate**. Complete the implementation, CodeRabbit fixes and exact-HEAD CI; then merge #324 to `main`. Rebase or regenerate the separate upstream-update PR on that new `main`, validate it and merge it separately. Publish `edge` via its normal gated workflow and perform real Codex + Antigravity MCP acceptance *after* deployment to the explicitly user-approved TrueNAS stack. Record the previous digest and backups so failures can be corrected by a subsequent reviewed Edge change or rolled back. No modifications of `stable`/`latest` are authorized by this decision.

This supersedes D016's dev-candidate-before-merge gate **for this PR only**, not its credential/scope/backup invariants. A green CI alone is not evidence of real agent-tool acceptance. The issue #53 **Context7 hosted-service/privacy disposition** remains an independent sign-off item distinct from the resolved Antigravity **interactive CLI use-policy** decision; do not claim human legal sign-off of the hosted Context7 service from the latter. The user has explicitly accepted testing the experimental Edge integration and reporting defects for correction.
