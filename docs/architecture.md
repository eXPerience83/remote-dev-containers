# Remote Dev architecture

## Status

The implemented architecture is one user-installed Remote Dev stack, one canonical image reference and one isolated service per enabled coding agent.

```text
Remote Dev stack
├── launcher      7680 — password-free navigation only
├── codex         7681 — authenticated terminal
└── antigravity   7682 — optional/experimental authenticated terminal
```

Implemented foundations include:

- one canonical `ghcr.io/experience83/remote-dev` image/package reused by fixed roles;
- `launcher`, `codex`, `antigravity` and `shell` runtime roles;
- one primary launcher URL that navigates to independent agent endpoints rather than proxying terminal traffic;
- one configuration-backed `WEB_PASSWORD` runtime contract for protected **agent** browser endpoints, with separate Codex/Antigravity configuration entries but no current requirement that their values differ;
- role-private workspace, agent/runtime, GitHub, Git, SSH and integration state;
- one canonical persistent-data layout with shared bootstrap/preflight code;
- one bounded project resolver/manager below each role-private `/workspace` collection root;
- no agent workspace/state/password or Docker/Podman socket in the launcher;
- hardened outer-container boundaries and cross-service isolation canaries validated on TrueNAS;
- deterministic TrueNAS bootstrap plus Generic/POSIX ACL audit/migration guidance;
- Codex as the bundled reference agent with immutable fallback plus explicit optional runtime admission;
- Antigravity as an optional **experimental** official-CLI integration with explicit install/update, private persistence, reviewed admission/integrity controls and launch-scoped autonomous/guarded approval modes;
- optional hosted Context7 for both agents, with role-specific authentication and reviewed transient device-code onboarding for Codex;
- bundled validation tools and dual Python runtimes (3.14 default, 3.15 explicit);
- optional dedicated `/exchange` filesystem mounted only in enabled agent roles, off by default; native TrueNAS SMB may expose only this dataset to authorized clients, never private workspaces/state or the data root;
- `dev -> edge -> stable = latest` channel semantics with dated edge build identity separate from channel/provenance.

Still optional/future rather than part of the current core architecture: #181 stronger browser access, #170 native Community App research, #124 inbound key-only SSH, #112 ARM64, #148 concurrent sessions/worktrees, #151 isolated container build/test tooling and separate frontend/mobile work.

Claude remains reserved and unimplemented until a dedicated implementation, licensing and isolation path is reviewed.

## User-facing contract

A normal deployment consists of one App/Compose stack, one intended image reference, one navigation-only launcher and one isolated service for each enabled agent. Docker may instantiate several containers from the same image, but immutable executable layers are shared while mutable state remains isolated by service mounts.

The launcher selects only fixed reviewed destinations. It does not execute the agent, relay ttyd HTTP/WebSocket traffic, receive an agent password or manage containers.

## Launcher boundary

The launcher:

- runs directly as UID/GID `65532` in the reviewed production Compose profiles;
- restores no capabilities after `cap_drop: [ALL]`;
- receives no bind/persistent/agent-state mounts;
- receives no Codex/Antigravity OAuth/config, GitHub/Git/SSH state or optional runtime state;
- receives no Docker/Podman socket;
- exposes fixed reviewed navigation only;
- validates destination/path inputs and matching origins;
- applies a restrictive Content Security Policy;
- is deliberately password-free in the current supported private-network deployment model.

The launcher is currently a small navigation surface, not the trusted authentication gateway for the stack. Codex and Antigravity authenticate at their own endpoints. A future single secure entry point, central authentication/gateway or passkey/MFA design belongs to #181 and requires its own threat-model review before it changes this boundary.

The existing `compose/launcher-auth.yml` override remains an advanced non-default compatibility/experimentation surface; it is not required by the current launcher contract and must not be presented as the normal deployment path.

## Shared menu presentation and provider-specific adapters (#351)

The common role menu in `scripts/remote-dev-menu.sh` deliberately shares **labels, numbering, rendering, and navigation**, but **not provider execution**. The shared helpers `print_agent_main_menu`, `show_agent_menu`, `print_agent_manage_menu`, `show_agent_manage_menu`, and `print_common_approval_mode_choices` provide the visible contract. `configure_agent_main_menu` and `configure_agent_manage_menu` supply only lightweight, offline, role-owned status and explanations; no vendor executable is run merely to display a menu.

`dispatch_agent_main_choice` and `dispatch_agent_manage_choice` explicitly match `role:option` pairs, and unknown pairs fail closed. Codex launch remains `run-codex` with `--cd <selected project>`, `resume`, and its private approval override; Antigravity remains `run-antigravity` with `REMOTE_DEV_PROJECT`, `--continue`, and its own guarded provider engine. Codex update/removal/device login and Antigravity official install/update/native login guidance are **not interchangeable**. Project selection, GitHub login, diagnostics, and the container shell remain shared actions, with hardening and isolation unchanged. Context7 has an explicit two-role dispatch rather than using Antigravity as the default for any non-Codex role. Projects displays `0) Back` while continuing to accept the legacy `4` key.

**Adding a future Claude Code role is not a label-only change.** It requires a dedicated role admission in the runtime, a role-private service/state mount and licensing/security review, plus explicit entries in the display-name, summary, management, launch/continue, approval, and MCP dispatch adapters. An unknown role must never fall through to Codex or Antigravity commands. Keep new provider-specific branches and exact-command/negative-isolation fixtures together; extend `scripts/test-menu-parity.py` before enabling the role. No Claude Code CLI or container has been added by #351.

## Agent roles

### Codex

Codex is the bundled reference implementation. Supported paths include device-code authentication, project-scoped Start/Resume, tmux persistence, autonomous/guarded approval selection, explicit optional official runtime updates with immutable bundled fallback, Context7 for Codex and diagnostics/version/trust reporting.

The default image does not install system Bubblewrap. The supported project-owned Codex launcher explicitly disables the unsupported inner sandbox; the outer container plus its mounts are the isolation boundary. Guarded prompts add confirmation friction but are not a filesystem sandbox.

### Antigravity

Antigravity is an **optional experimental** role with its own workspace, configuration, vendor runtime and other role-private state.

Remote Dev does not redistribute Google's proprietary installer/CLI bytes. The `agy` runtime is installed or updated only by explicit user action through the reviewed official-source path into private persisted state; normal startup does not download it and supported sessions keep vendor automatic update disabled.

The current runtime contract includes review-pending admission, private manifest/provenance state, lightweight offline status, explicit full verification/Doctor checks, exactly one mandatory full integrity gate before execution, project-scoped Start/Continue and completed TrueNAS update/rollback/persistence/isolation evidence.

Remote Dev exposes the same high-level `autonomous|guarded` approval abstraction used for Codex while retaining provider-specific mechanics. The Antigravity default is `autonomous`; managed autonomous launches add the validated launch-scoped vendor `--dangerously-skip-permissions` override, while managed guarded launches omit it and leave the vendor permission/review engine active. Start and `--continue` share the same resolver, and the menu supports a one-launch override that is consumed once.

Guarded compatibility is checked offline from the small reviewed set of top-level fields in `~/.gemini/antigravity-cli/settings.json` that can disable protected behavior. The supported provider presets are `request-review` and the more restrictive `strict`; known globally permissive or unknown relevant values fail closed, while fine-grained `permissions.allow/ask/deny` rules remain user-managed and are not treated as conflicts merely because they exist. `remote-dev-doctor`, Start/Continue and policy status are read-only. Only an explicit Guarded preset selection from the menu or `remote-dev-antigravity-policy set-preset` changes vendor policy, and that action changes only `toolPermission`; incompatible or unknown `artifactReviewPolicy` / `agentMode` state is reported and left untouched.

Remote Dev does not force Antigravity's vendor terminal sandbox. A controlled TrueNAS test with Antigravity CLI 1.1.27 under the unchanged hardened service showed that `--sandbox` can start the vendor UI, but terminal execution requests sandbox bypass and, when that bypass is rejected, fails with `operation not permitted`. The supported isolation boundary therefore remains the hardened outer Antigravity container plus the selected-project/Git boundary. Autonomous approval changes confirmation behavior only and does not depend on enabling the vendor sandbox or weakening the container.

The #53 human terms/policy disposition is complete. The project deliberately keeps Antigravity experimental because the official-CLI container/wrapper model is a project interpretation of current vendor policy, not Google approval, certification or endorsement. Remote Dev must not implement an alternative Antigravity service client or reuse/export Antigravity/Google OAuth credentials for other coding agents/services.

The scheduled #83 review path keeps detection and execution separate: scheduled discovery treats bounded vendor bytes as data and executes no vendor code; changed candidates require the explicit trusted review workflow before executable evidence is admitted.

See `docs/antigravity-runtime-admission.md` / `.es.md`, `docs/antigravity-sandbox-baseline.md` / `.es.md`, `docs/antigravity-approval-modes.md` / `.es.md` and `third_party/optional-agents.md`.

### Shell

The shell role remains available for troubleshooting and opens at the role workspace collection root.

## Project-scoped workspace contract

Each agent service receives a private host workspace collection mounted at `/workspace`. That mount is not an implicit repository. A normal project is one validated immediate child such as `/workspace/pollenlevels`.

The common resolver/manager discovers only non-symlink immediate children, validates conservative one-component names, auto-resolves exactly one project, requires explicit selection when several exist, creates only validated direct children and deletes only after exact-name confirmation.

Project selection is a working-directory/session contract, **not** isolation from sibling projects already mounted into the same role container. Codex and Antigravity keep separate writable workspace mounts; use independent clones/worktrees across roles.

Normal agent sessions use the hidden role-private `/workspace/.remote-dev-tmp` tree for development temporary/cache state. It is excluded from project discovery and is not a trusted staging area for credential/admission operations.

## Persistent-data boundaries

Generic Compose derives persistent paths from `REMOTE_DEV_DATA_ROOT`, but that parent root is never mounted wholesale into a container.

The Codex service receives narrow children such as:

```text
workspaces/codex    -> /workspace
state/codex/agent   -> /root/.codex
state/codex/runtime -> /root/.local/share/remote-dev/codex-runtime
state/codex/browser -> /opt/remote-dev/playwright-browsers
state/codex/mise    -> /root/.local/state/mise
state/codex/gh      -> /root/.config/gh
state/codex/git     -> /root/.config/git
state/codex/ssh     -> /root/.ssh
```

Antigravity receives its own disjoint corresponding children. Browser-terminal passwords are deployment configuration, not persisted data files. The former file-backed browser-authentication path is not part of the canonical layout.

`scripts/lib/data_layout.py` is the canonical host-side directory contract. Both `scripts/init-data-layout.py` and `scripts/preflight-data-layout.py` consume it. The initializer requires the administrative root to exist, rejects symlink ancestry, creates only missing canonical descendants and preserves existing content/mountpoints. Preflight validates the same layout before deployment.

Mise trust/state uses only `state/codex/mise` or `state/antigravity/mise` at the native `/root/.local/state/mise` target, initially `0700` for new host leaves. The sources are disjoint, persist with role state and are absent from launcher. Existing deployments must rerun the initializer before recreation to create the new required leaves; existing operator-owned paths retain their permissions/content. See [the user guide](user-guide.md#7-what-persists) for the data/cache/state separation.

Browser assets use separate `state/codex/browser` and `state/antigravity/browser` sources at `/opt/remote-dev/playwright-browsers`, never mounted into launcher. Their initial and audited mode is `0755`, root-owned with trivial POSIX ACL; unlike `0700` credential leaves, the unprivileged browser must read and execute them. Existing deployments must initialize these leaves before recreating with the new Compose. The experimental browser-free image ships an empty asset root; explicit menu installation is required, not a startup download. Earlier bundled images and their matching Compose remain separate rollback artifacts. The sandbox grants file read/execute only to the image-pinned revision. See [browser automation](browser-automation.md).

## TrueNAS dataset and ACL contract

For the supported reference Host Path deployment, the normal layout is one administrator-created root dataset such as `/mnt/Pool1/remote-dev` plus ordinary directories below it unless the operator deliberately chooses child datasets.

The reference private-state security contract uses **Generic/POSIX**, not Apps-preset NFSv4 inheritance. `scripts/truenas-acl-audit.py` is the authoritative read-only host audit; `remote-dev-doctor` intentionally checks only container-visible mount modes and does not claim to infer the host ACL type.

See `docs/truenas-acl-contract.md` / `.es.md` for rationale and migration/rollback guidance.

## Browser authentication contract

Protected **agent** browser endpoints use one runtime variable:

```text
WEB_PASSWORD
```

Codex and Antigravity retain separate configuration entries so each agent can be changed independently. For now a protected agent endpoint requires only a non-empty single-line value: the product does **not** enforce minimum length, password composition or cross-service uniqueness, and the operator may reuse the same value across agents.

The normal launcher is not a protected agent endpoint and is outside this password contract. It stays password-free in the current architecture. Stronger launcher/gateway access rules are deliberately deferred to #181 rather than being implicit in the current runtime or deployment contract.

The previous file-backed browser-password mechanism is retired.

Host TrueNAS/Docker root/admin can inspect deployment configuration and is inside the trust boundary. The primary product boundary is private-network exposure plus container/mount/credential isolation, not secrecy from the host administrator.

## Security and isolation

Each outer container is a separate boundary. Anyone with terminal/root access inside an agent service is trusted for the state mounted into that service.

Reviewed production Compose profiles apply read-only root filesystems, `no-new-privileges`, `cap_drop: [ALL]`, no supplementary groups, bounded private tmpfs/PID controls, launcher UID/GID `65532` with zero restored capabilities and only the exact reviewed agent capability minimum where required.

The stack does not require privileged mode, `SYS_ADMIN`, host PID/networking, unconfined profiles, container-engine sockets or host-root mounts. See `docs/security.md` for the exact capability/tmpfs/mount contract.

## Updates and release identity

All enabled services use the same intended `REMOTE_DEV_IMAGE` reference. The image-bundled Codex release remains the reviewed fallback. Optional Codex and Antigravity runtimes persist only in their role-private state and are not immutable image contents.

The local source cut is `0.2.0` following accepted `0.2.0-beta.1` TrueNAS functional evidence. Edge and stable publication workflows provide their own channel identity; only the separately verified stable tag can move `stable`/`latest`.

Release maturity and build identity are separate:

```text
dev -> edge -> stable = latest
```

An edge publication embeds a build identity such as:

```text
edge-YYYY.MM.DD-<short-sha>
Channel: edge
```

The full source revision and OCI digest remain stronger provenance. `latest` is only an alias of an explicit stable release and never points to `dev` or `edge`.

## Validation contract

Automated and real-system validation together cover, where relevant, role/start-mode validation, project safety, Codex/Antigravity project-scoped launch, autonomous/guarded approval-mode resolution, password-free launcher fixed navigation and isolation, intended common image identity, exact role-private mounts, deterministic bootstrap/preflight/ACL audit, protected agent authentication without an undocumented password-complexity/uniqueness gate, outer-container hardening, Codex optional-runtime fallback, Antigravity admission/integrity/review automation, Context7 credential/device-login boundaries, notices/SBOM/vulnerability gates and publication identity.

Manual TrueNAS validation remains required when a change affects real deployment behavior; completed lifecycle evidence should not be relisted as future work merely because the repository remains pre-stable.

## Non-goals

The current architecture does not include enterprise multi-tenant RBAC, administrator secrecy, several agents in one container, shared mutable credentials/state between roles, one writable checkout shared by agents by default, dynamic privileged child containers, engine-socket access, weakened host/container security to force an inner sandbox, a central secure launcher/gateway before #181, or Claude support before dedicated review.
