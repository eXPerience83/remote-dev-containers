# Remote Dev user guide

This guide covers normal day-to-day use **after Remote Dev is installed**. For the TrueNAS SCALE installation entry point, start from the [main README](../README.md#install-on-truenas-scale).

Stable releases exist for the bounded AMD64, single-user, trusted private-network scope; Edge remains experimental. Codex is the reference agent. Antigravity remains an explicitly enabled experimental role; its project/session, lifecycle and approval-mode behavior has been validated on real TrueNAS for the versions recorded in the corresponding issue evidence.

## Quick start

1. Open the private launcher and the Codex terminal; authenticate with the endpoint's configured browser password. The launcher itself does not authenticate you.
2. Use **7 — Sign in to GitHub CLI** if you need private GitHub repositories. This is separate from the agent's own account and from optional MCP authentication.
3. Use **3 — Projects...** to select or create a project. To clone a repository, use **9 — Open container shell**, then run Git from `/workspace`; use a valid direct-child project name. Creating a project through the menu only creates an empty directory.
4. Return to the menu, check `Project:`, choose **4 — Approval settings...** if you need a different confirmation policy, then **1 — Start** or **2 — Resume/Continue**. For first-time agent login, follow the agent's own sign-in flow; Codex also offers device-code sign-in under **5 — Manage Codex...**. Antigravity must first be explicitly installed if absent.
5. Use **6 — MCP integrations...** for optional Context7 setup or other supported integrations; read the [menu map](menu-interaction-audit.md) before changing settings. Use **8 — Run diagnostics** when investigating problems. Keep passwords, tokens and raw private diagnostics out of issue reports.
6. If [Exchange](exchange.md) is enabled, place files for handoff in `/exchange` and explicitly ask the intended agent to read/write them there. Otherwise work inside the role-private selected project.

## 1. Mental model

Each agent service owns a private workspace tree:

```text
Remote Dev role service
/workspace/                    <- project collection root
├── pollenlevels/              <- one project / exact path
├── remote-dev-containers/     <- another project / exact path
└── feature-worktree/          <- separate path even if it is the same Git repo
```

`/workspace` is the **collection root**, not the normal repository working directory. Before starting or resuming an agent, Remote Dev selects one validated direct child such as `/workspace/pollenlevels`.

Project selection changes the agent's default working directory; it is **not** filesystem isolation between sibling projects. The complete role-private `/workspace` mount remains available to processes in that agent container. Codex and Antigravity use different role-private workspace and state mounts, so do not assume that a project visible in one role exists in the other.

Agent authentication, configuration and session history live in the role-private persistent state, not inside the project checkout. Deleting or renaming a project therefore does not automatically delete the agent's historical session records.

### Agent main-menu shortcuts (changed in #351)

Codex and Antigravity now use the same compact navigation. The menu is in English in both roles:

| Key | Codex | Antigravity |
| --- | --- | --- |
| 1 | Start Codex | Start Antigravity |
| 2 | Resume session (current project) | Continue latest session (current project) |
| 3 | Projects... | Projects... |
| 4 | Approval settings... | Approval settings... |
| 5 | Manage Codex... | Manage Antigravity... |
| 6 | MCP integrations... | MCP integrations... |
| 7 | Sign in to GitHub CLI | Sign in to GitHub CLI |
| 8 | Run diagnostics | Run diagnostics |
| 9 | Open container shell | Open container shell |
| L | About & licenses... | About & licenses... |
| 0 | Exit this tmux session | Exit this tmux session |

**Migration from the former 12-slot menu (#118/#126):** numeric shortcuts **5–12 are not backward-compatible**. Former `5` (Codex update / Antigravity install) is now `5 → 1`; former `6` (Codex remove fallback / Antigravity update) is `5 → 2`; former `7` (MCP) is `6`; former `8` (Codex device login / AGY sign-in information) is `5 → 3`; former `9` (GitHub), `10` (diagnostics), `11` (shell), and `12` (exit) are now `7`, `8`, `9`, and `0`. Do not replay old automated numeric keystrokes without updating them. The independent emergency **Shell** role keeps its existing numeric shortcuts. **L — About & licenses...** is shared by all three roles: browse the project license, the bundled inventory and notice files, Ubuntu copyright/common licenses, and optional-provider terms offline. Press `q` to close the pager or `Esc` to cancel the file selector; `0` returns to the parent menu. The inventory describes the image, not optional runtime installs.

`Manage Codex...` offers official-source optional runtime update, remove/fallback, and device-code sign-in. `Manage Antigravity...` offers explicit Google install/update and an explanation of its vendor-native sign-in (which happens when launching the CLI). Both management screens show lightweight offline status; actions still perform their own security checks and confirmations. Antigravity allows **Install** only while absent and **Update** while installed (including damaged installations); if inspection is unavailable, neither operation is dispatched until diagnostics can resolve the state. A review-pending version is identified explicitly, not certified by the menu. No automatic update is triggered by viewing a menu. Approval settings keep the configured vs **one-launch** selection; Antigravity's detailed guarded policy and presets live inside that submenu. A `BLOCKED` guarded state remains visible on the Antigravity main menu. Submenus and the dynamic project picker now display `0) Back` (historical aliases remain accepted but are not displayed); the provider's session-resume semantics are unchanged (`codex resume` vs Antigravity `--continue`, with `/resume` for older conversations).

**Complete menu-tree audit (#357):** see the [full navigation, actions, and consent matrix](menu-interaction-audit.md). Context7 `6 → 1 → 2` now asks `y/N` in both agents; accepting invokes the hosted MCP probe for public Requests documentation and declining makes no network call. Context7 initial registration requires the same y/N consent in both agents (Codex then shows its native authentication choices). Context7 selective repair/removal require the exact words `REINSTALL`/`REMOVE`, respectively. Persistent Antigravity Guarded preset changes also ask `y/N`. The emergency Shell menu shows `0 Exit` but accepts its former `4` alias. The nested Codex Context7 authentication wizard and official CLI version picker now also show `0 Cancel` (the old 5 / 3 aliases are still accepted). Provider-native install/auth flows remain distinct and credential-isolated.

In either agent, **Manage → 4** or `remote-dev-version --tools` shows the bundled versions, active agent, private Go state and Chromium revision offline. In the agent service it verifies the installed browser against the image receipt. A missing optional browser is normal. An integrity error returns a nonzero status and the inventory still reports the other tools. Outside the service, Shell and non-root users see the compatible revision only. A mise shim can resolve before the project selects its version. Check the project configuration and, for Go, run `remote-dev-tools go version` in the project directory.

Use **MCP integrations → Playwright / Chromium → 3** for offline bundle and browser status. The compatible Chromium revision comes from the immutable receipt. An absent installation is reported separately from an integrity error. If the browser is missing, choose option 2 in the same menu to install the exact revision. Earlier browser revisions remain separate. In Codex, `remote-dev-codex-runtime available` reads official release metadata on request and shows the candidate and GitHub asset digest without installing it.

Use **Manage → 6** for an explicit provider version check. In Antigravity, `remote-dev-antigravity available` reports the Linux AMD64 version from Google's manifest. The query leaves the agent installation untouched. Run the existing update action separately to apply its normal compatibility and integrity checks.

### Optional Go toolchain

The Go pilot is unreleased. Use a development build containing it. The published v0.4.3 Stable and latest images lack these commands. Use **Manage → 5 → Optional tools** or the CLI in either agent role. The existing private mise mount holds installations, receipts and caches. A clean v0.4.3 state needs no conversion. Each role installs its own copy. Startup stays offline and the service PATH stays independent.

```sh
remote-dev-tools status
remote-dev-tools available
remote-dev-tools install 1.27.5
remote-dev-tools go version
remote-dev-tools go test ./...
remote-dev-tools plan
remote-dev-tools update-all --yes
```

Availability and acquisition need provider access. Go runs in the current project with `GOTOOLCHAIN=local`. Exact versions must be installed and admitted. The helper checks module, workspace, `.go-version`, `.tool-versions` and direct mise declarations without evaluating tasks. From a nested package the helper also checks parent directories up to the repository or the project boundary in the workspace. When `mise.lock` pins Go, its platform artifact must match the admitted lock. Conflicting or unsupported versions stop execution. Project dependencies may require network access.

The first `-C` flag selects the project for both the toolchain and `GOWORK`. The helper retains private module routing from the environment and saved Go settings. If removal is interrupted, repeat the same `remove VERSION` command before reinstalling.

The `go` directive in the nearest `go.mod` and applicable `go.work` sets a minimum. In workspace mode only `go.work` supplies the `toolchain` recommendation. Repository pins still apply. For example, a project with `go 1.26` can use active Go 1.27.4 without an exact project pin. If the active version is too old, the required admitted version must already be installed.

Use `update` for Go alone. The combined action skips absent runtimes and reports individual failures. `rollback` swaps verified active and previous versions. A project pin can still select the other version. `recover` verifies the previous copy, isolates a damaged active bundle for inspection and reactivates the previous version. For a damaged or missing active bundle without a previous version, use Manage → 5 → 10 or `recover --reinstall`. This explicitly downloads the same locked version. A failed download leaves the existing files in place. `clean` clears the tool's cache and identified staging remnants. Check project pins before `remove VERSION`. Removing the previous version discards that rollback option.

The status command reports allocated Go cache bytes and verified toolchain sizes. Allow space for both versions during an update. The AMD64 pilot used about 245 MB per version, plus build cache and temporary staging. Keep the executable mount private to the role. Check its free space before acquisition.

An explicit `remote-dev-tools go install .` writes the project binary to the role's private `GOPATH/bin`. Use `remote-dev-tools go env GOPATH` to locate it. Cache cleanup preserves these binaries and the helper leaves the service PATH unchanged.

Verify executable storage, offline rebuilds and recovery across container recreation for both roles on TrueNAS before acceptance.

## 2. Select, create or delete a project

Managed Codex/Antigravity sessions receive a brief [global Remote Dev environment guide](agent-guidance.md) automatically. Mechanical environment defaults, global guidance, more-specific repository instructions and MCP/plugins have separate responsibilities. This guidance is not a security boundary and does not activate `.venv` or install dependencies. Automatic reconciliation by `run-codex` / `run-antigravity` occurs only before eligible real agent sessions; explicit reconciliation is also available through `remote-dev-agent-guidance reconcile codex` or `remote-dev-agent-guidance reconcile antigravity`. Status and Doctor remain passive: they do not write state or print private instructions.

The normal Codex flow is:

1. Open the Remote Dev launcher and then the Codex terminal.
2. Open **Projects...** from the Codex menu.
3. Select an existing project or create a new one.
4. After a successful selection or creation, Remote Dev returns to the Codex menu; verify the `Project:` line.
5. Choose **Start Codex** or **Resume session (current project)**.

Antigravity uses the same **Projects...** navigation contract: after a successful Select/Create action, Remote Dev returns to the Antigravity menu with that project active so you can choose **Start Antigravity** or **Continue latest session (current project)**.

Cancelled, invalid or failed Select/Create actions stay in **Projects...** so you can retry or go Back deliberately. Delete also stays in **Projects...** after the operation so you can inspect or continue managing the remaining projects.

Project discovery is intentionally non-recursive:

- zero valid projects: Start/Resume is blocked until a project exists;
- exactly one valid project: it is selected automatically;
- multiple valid projects: choose one explicitly;
- the active selection belongs only to the current menu/tmux lifetime and is not written to a new global state file.

**Create project** creates one empty direct child of `/workspace`. It does not run `git init`, clone a repository or contact a remote service.

**Delete project** is destructive. Remote Dev shows the path and requires the exact project name before recursively deleting that directory. Commit, push or back up anything that must be retained first. Deleting a project does not delete Codex authentication or saved session history from `CODEX_HOME`. Large projects containing dependency trees can take time to remove. The menu immediately shows that validation and deletion are in progress and reports elapsed time and the outcome when the operation returns. It does not estimate percentage progress. Ctrl+C may leave a partially deleted project and storage I/O can delay interruption. Do not start a second deletion or recreate the container simply because the menu has not returned.

Project names are limited to 1–128 ASCII characters: letters/digits plus `.`, `_` and `-`, beginning with a letter or digit. Traversal, slashes, leading-dot names and symlink project entries are rejected.

## 3. Codex sessions and Resume

The behavior below was validated on real TrueNAS with Codex `0.147.0`. The Resume picker is **Codex-native UI**, so newer optional runtimes can change labels or keys. When the TUI differs, its on-screen footer is the immediate source of truth.

Remote Dev launches **Resume session (current project)** with the selected project as Codex's explicit working directory. In the tested Codex picker:

- `[Cwd]` is the normal filter and shows sessions whose recorded cwd exactly matches the selected project path;
- multiple meaningful sessions for the same exact project path are retained and can appear together;
- switching Remote Dev projects changes the normal `[Cwd]` result set without deleting history;
- a brand-new session can have no useful preview until it contains a meaningful user message;
- `All` deliberately removes the cwd filter and can show sessions created from other paths;
- selecting a historical thread through `All` does not move its history into the project directory; Remote Dev still launches the resumed Codex process with the currently selected project as its working directory;
- exact paths matter, so two clones or worktrees of the same Git repository are separate normal `[Cwd]` scopes;
- renaming or deleting a project can leave historical sessions associated with the old path, normally discoverable through `All` rather than the new `[Cwd]` path.

Example:

```text
/workspace/pollenlevels
/workspace/remote-dev-containers
```

If `pollenlevels` is selected, `[Cwd]` normally shows only sessions recorded with cwd `/workspace/pollenlevels`. Switch the Remote Dev project to `remote-dev-containers` and `[Cwd]` shows that exact path's sessions instead. `All` can expose both sets.

### Resume picker controls

Tested native Codex `0.147.0` controls:

| Key | Tested behavior |
| --- | --- |
| `Tab` | Move focus between toolbar controls such as filter/sort. |
| Left / Right | Change the focused toolbar option, including `Cwd` / `All`. |
| Up / Down | Move through sessions. |
| `Enter` | Resume the selected session. |
| `Esc` | Leave the picker/start a new session according to the native screen. |
| `Ctrl+C` | Quit the picker. |

These are upstream Codex controls, not a Remote Dev keyboard protocol.

### Useful native Codex commands in 0.150.0

The bundled Codex `0.150.0` adds two useful TUI improvements. They are upstream Codex behavior rather than Remote Dev-specific commands, so a newer optional Codex runtime can evolve the exact UI.

- `/copy` opens a target picker for the latest assistant response. You can copy the full response, an individual fenced code block, or an individual blockquote. Code blocks are labelled by language, previews are shown, and copying an individual target preserves its source whitespace and nested quote Markdown. This is often more convenient than terminal/browser text selection when you only need one code block.
- Unnamed conversations now receive descriptive titles automatically. `/rename` opens an editable rename prompt and asynchronously suggests a title based on the recent substantive conversation; the suggestion is prefilled without overwriting text you have already started typing. A manual rename remains authoritative rather than being replaced later by the automatic title generator.

## 4. Browser terminal, tmux and the agent are different layers

```text
browser / ttyd  ->  tmux  ->  Codex TUI or shell
```

A browser disconnect is not necessarily a terminated development session. Remote Dev uses tmux so reconnecting to the same role endpoint can attach to the existing tmux-backed menu/session.

Inside the Remote Dev menu:

- leaving Codex returns control to the menu when the interactive action finishes;
- **Open container shell** starts a general shell rather than an agent launch;
- **Exit this tmux session** terminates that tmux session instead of merely closing the browser tab.

The project selection is menu/tmux process state. A normal browser disconnect/reconnect to the same live tmux session can retain it. A full container/tmux recreation may start a new menu process and therefore require selecting the project again; that does not imply the project directories or agent history were lost.

### Work on several projects with tmux windows

A window is another terminal inside the **same running role container**, not another container or an isolation boundary. A pane is a subdivision of a window. Switching windows leaves the other processes running. The bundled configuration enables mouse interaction and retains the standard tmux prefix.

Press `Ctrl+B`, release both keys, then press the indicated key (lowercase, without Shift, for letter shortcuts).

| Key after prefix | Action |
| --- | --- |
| `c` | Create a window with a shell. |
| `w` | List/select windows; use arrows and Enter. |
| `n` / `p` | Next / previous window. |
| `0`–`9` | Select a numbered window. |
| `,` | Rename the current window. |
| `%` / `"` | Split into left/right or top/bottom panes. |
| Arrow keys | Move between panes. |
| `z` | Toggle zoom of the active pane. |

On desktop, clicking the window name in the tmux status bar may also select it. For example, leave Codex working in the original window, press `Ctrl+B` then `c`, and run:

```bash
cd /workspace
/usr/local/bin/remote-dev-menu
```

In this new menu, use **Projects...** to explicitly select another existing project, then use the usual approval settings and Start/Resume actions for the current role. This preserves the existing launch path instead of starting the raw vendor CLI with ad-hoc flags. Check `Project:` and the agent's working directory before starting writes. To use a shell only, change to the intended project directory and run your commands there. Use `tmux list-windows` from a shell to see the running windows. To close an extra window, first finish its agent or job, then exit its shell. Avoid the menu's session-exit action while other work is running; closing the last pane/window or terminating the tmux server ends the corresponding session. Reconnecting to the role endpoint can rename the currently active window to the default `remote-dev`; check the window index and running process rather than relying solely on its name.

Parallel work is useful for different project directories or a separate shell for inspection, logs or a bounded local timer. Windows of the same role share workspace access, agent state, credentials, configuration, caches, resources and provider usage limits. Different directories are not a security sandbox. Do not have two writers sharing a Git checkout or virtual environment, or two agents integrating PRs into the same repository without coordination. Separate Git worktrees can isolate working copies for advanced use, but still share repository refs; coordinate merges and avoid shared ports and mutable test databases. Do not change global agent settings, credentials or runtime versions, or restart/recreate the role container while another window needs them. Use the existing role boundary when separate Codex/Antigravity state is required. Starting a new container is a separate host-side operation; no Docker socket or additional permissions are needed for tmux windows.

These are standard tmux controls; the precise browser/keyboard interaction can vary. See the [tmux getting started guide](https://github.com/tmux/tmux/wiki/Getting-Started). A browser disconnect does not intentionally stop the running windows, but a container or tmux restart can terminate them; persist project work and do not assume timers or running processes survive.

### Long-running Codex Goals and external review waits

For an owner-authorized long task, use the installed Codex CLI's native `/goal` lifecycle. On supported versions, `/goal pause` and `/goal resume` pause and resume the existing objective; `/status` and `/model` help inspect usage and choose an available model. Use the actual installed CLI's command help if labels or syntax change. Prefer the least expensive suitable model for routine integration, normal speed, and a stronger model for sensitive or complex changes. A model change does not create another usage allowance. See [Codex Goals](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex).

An external review quota is different from the agent's own quota. Let an ordinary shell wait/check external state, not the model. In this deployment a short controlled resumption test and subsequent real PR integrations succeeded using a separate tmux window; an earlier one-shot timer declined to send input because it could not establish the panel was idle. This is an optional operating technique, not a bundled scheduler, a guarantee of unattended completion or an automatic merge feature.

From a shell in the **same tmux server**, inspect the targets:

```bash
tmux list-panes -a -F '#{session_id} #{window_id} #{pane_id} #{pane_pid} #{pane_current_command} #{pane_current_path}'
tmux list-windows
```

Record the exact session/pane, actual Codex process identity (the pane PID alone may be its parent shell), project directory and authorized goal. Do not copy example pane IDs from another session. To create a separate waiting shell without switching the active window:

```bash
# session_id is the ID verified above (for example '$0', not a fixed default).
tmux new-window -d -t "${session_id}:" -n review-wait
```

Select the waiting window using the window list when needed. A plain shell can use `sleep` until a recorded deadline without invoking the AI. Prefer an explicit UTC deadline and log it in UTC; for external review renewal allow a small buffer (our starting value is three minutes). Use bounded read-only checks to distinguish review pending, completed, quota exhausted, and unexpected error. Do not wake the model merely to check a countdown. Do not trigger paid usage or repeatedly request full reviews.

The following is the **manual, guarded input sequence**, not a ready-made unattended script. Set `pane` to the verified original pane ID and inspect the live state before sending anything:

```bash
tmux display-message -p -t "$pane" '#{session_id} #{pane_id} #{pane_pid} #{pane_in_mode}'
tmux capture-pane -p -t "$pane"
# Only after checking all guards below:
tmux send-keys -t "$pane" -l '/goal resume'
sleep 1
# Recheck that the intended text, and nothing else, is in the input field.
tmux send-keys -t "$pane" Enter
```

The two separate sends matter: `-l` sends literal text, not an Enter key. Confirm the original panel transitions to active goal execution. Do not rely on an old occurrence of "Goal stalled" in scrollback. Before each send verify the original process/goal and current project, current footer/input (empty before typing), no copy mode, no running action, no pending human approval, no quota restriction, and no competing user or timer. Never send keys to an ambiguous target or auto-accept approval prompts. If a check fails, log its specific reason; transient busy/uncertain state may be checked again after a bounded delay, not by blindly injecting keys. Stop on lost/replaced process, changed goal, human approval, unknown quota reset, expiry or completed goal.

For any local automation built around this pattern, keep one waiting process/lock per authorized task and coordinate shared provider/reviewer quota across repositories. Record deadlines, attempts and outcomes locally without raw terminal captures, credentials or sensitive logs. Re-arm only after confirming the preceding attempt and current authorized state. Test on a short harmless wait, then several real cycles; explicitly test busy pane, replaced process, pending approval, quota and clean cancellation. Stop the waiting job in its own window with Ctrl+C and exit that shell when finished; inspect exact window identity before any destructive tmux command. Closing/restarting tmux or its container can kill the timer. Do not disable sandboxing, spawn a nested agent to evade limits, add permissions, or assume this method survives a restart. The exact local helper and quota-reset edge cases require their own verification before any reusable implementation is shipped.

#### Field notes: chained Goals and quota-aware resumption

A Shift Manager integration run on 7–8 December 2026 used a separate detached tmux session in the same role container to run a local Python waiting process, not another Codex instance. The process slept until a UTC deadline without calling the model. The reported implementation used `flock` to prevent duplicate timers, checked the original panel and Codex process, required a paused/stalled Goal, empty input and no outstanding approval, then sent literal `/goal resume` and Enter separately with a one-second interval. Several resumptions were reported as `confirmed`. After resuming, Codex continued the authorized roadmap and rechecked the PR rather than treating a review deadline as approval to merge.

The local helper accepted either an explicit Unix timestamp or `--quota PR_NUMBER` for a CodeRabbit cooldown plus three minutes. The recorded operating procedure chose the later of known Codex and reviewer reset deadlines; if either is unknown, stop for operator review. `gh event listen` returned HTTP 403 (event subscriptions disabled); a bounded `gh pr checks --watch` was used for CI instead, not as evidence of CodeRabbit completion. Do not repeatedly request reviews or bypass provider limits.

On 8 December, the reviewer reported a 26-minute cooldown and Codex reported its weekly reset for 11 December at 19:52 UTC. A single timer was scheduled for 19:55 UTC on 11 December. The operator subsequently stopped the timers and paused the Goal; the scheduled weekly-reset resumption was **not tested**. See [CI/review checkpoint](https://github.com/eXPerience83/shift-manager/issues/147#issuecomment-7511906849) and [quota coordination checkpoint](https://github.com/eXPerience83/shift-manager/issues/147#issuecomment-7526723068).

The original temporary script has not yet been recovered for source review. These are historical operational observations, not a shipped or independently audited helper. Do not reuse the previous timer's path, PID or panel identifiers. Before considering a generic helper, recover the actual source and sanitized logs, verify precise Goal identity and cancellation semantics (including a voluntary pause), validate both pre-send checks and confirmation, and test busy/replaced panels, unknown quotas, user intervention, lock contention and tmux/container termination. A deliberate cancellation must revoke the scheduled authorization; a paused state alone is not consent to resume. No automatic rearming after restart, automatic approvals or automatic merge behavior is implied. Keep the existing manual procedure above as the supported guidance until a separate reviewed implementation exists.

### Native Codex `/copy` and remaining clipboard/mobile work

Remote Dev's ttyd 1.7.7 compatibility asset handles bounded, write-only OSC 52 clipboard updates. In Codex, run `/copy`, choose the whole response or an offered code block, and press `Enter`; on supported clients that places the selected text directly in the device clipboard without another Remote Dev button. The text stays client-side, clipboard-read requests are not supported, and the normal tmux `set-clipboard external` boundary is unchanged.

The definitive check is to paste the exact text into an application outside the browser. The path has been proven on Firefox/Windows over the normal plain-HTTP deployment; the broader browser/mobile matrix and selection UX remain tracked by #91. Plain HTTP does not encrypt ttyd terminal traffic: an observer on that route can see terminal traffic, including OSC 52 payloads, and an active attacker can modify it. Use HTTP only on a trusted private LAN or protected tunnel; HTTPS is preferable when available. This is a property of the complete ttyd HTTP terminal connection, not a `/copy`-only risk. The compatibility asset is deliberately pinned to ttyd 1.7.7 and must be reevaluated under #174 before any ttyd upgrade.

For selection, paste and mobile behavior outside native Codex `/copy`, the provisional observations recorded in [#87](https://github.com/eXPerience83/remote-dev-containers/issues/87) still apply:

- plain `Ctrl+V` can be consumed by the active TUI; `Ctrl+Shift+V` worked as paste in the tested desktop environment;
- with tmux/TUI mouse handling, hold `Shift` while dragging to make normal browser/xterm text selections on the tested desktop path;
- copy shortcuts remain browser/OS/keyboard-layout dependent; Firefox can reserve `Ctrl+Shift+C` for Developer Tools;
- one Spanish-layout test copied with `Ctrl+AltGr+C`, but that is an observation, **not** the Remote Dev shortcut contract;
- Android users can temporarily need a keyboard that exposes terminal keys such as `Esc` and `Ctrl`.

Do not disable tmux mouse globally or add host/GUI clipboard bridges inside the container as a workaround.

## 5. Verify project instructions (`AGENTS.md`)

Remote Dev does not parse or own repository `AGENTS.md`. It starts Codex in the selected project so Codex can perform its normal upstream instruction discovery.

On the tested Codex `0.147.0`, the most useful verification is the native `/status` screen:

1. Select the intended Remote Dev project.
2. Start Codex.
3. Run `/status`.
4. Verify `Directory: /workspace/<project>`.
5. Verify the expected `Agents.md:` entry, for example `Agents.md: AGENTS.md` for a root-level file.

Do not copy private `AGENTS.md` contents into diagnostics merely to prove loading. The `/status` directory and instruction-source rows are better evidence than asking the model to self-report how the instructions arrived.

## 6. Project-local tools and virtual environments

Remote Dev-provided tools are directly available through the normal role PATH. Project-declared environments/toolchains are used explicitly when required and take precedence for that project's correctness. Remote Dev does not auto-activate project environments or mutate the global toolchain to satisfy one repository.

Use global `python` when the image default meets the task's needs. Use `.venv/bin/python -m pytest` (or the repository's prescribed module) when the project requires its own environment. Optional explicit activation with `source .venv/bin/activate` selects it for that shell and its children; other sessions keep their own selection. Use `uv run ...` only when that is the repository's workflow, and `npm test` / `npm run ...` for Node project dependencies and local executables.

The presence of `.venv` or `venv` alone does not change global `python`. `.env` is normally an environment-variable file, not a Python environment, and Remote Dev does not source it automatically. Python metadata such as `pyproject.toml` does not imply uv ownership; `package.json` alone does not inject `node_modules/.bin` into PATH. There is no upward search for local tools or per-agent PATH rewriting.

Keep project dependencies in the selected project environment: global `pip install` and `npm install -g` are not fallbacks for missing pytest, Ruff, mypy, pre-commit, ESLint, TypeScript or other repository dependencies. `uv tool install` under the existing `UV_TOOL_DIR` remains writable development tooling state, not part of the immutable baseline or a trusted/persistent project-toolchain store (#180). See the [tool matrix](tool-matrix.md) for the canonical public inventory, role-specific commands and internal components.

The immutable image provides the default Python/Node/uv toolchain through mise shims. Python 3.14 remains the default; Python 3.15 is available for explicitly compatible projects. The bundled isolated Ruff, pytest and pre-commit commands use administrative Python 3.14 regardless of the project's Python selection. See [dual Python](python-dual-runtime.md) and [validation tools](universal-validation-tools.md). A repository's normal version declarations select an installed version; an unavailable version fails clearly. Image-owned `MISE_NOT_FOUND_AUTO_INSTALL=false` and `MISE_NOT_FOUND_SYSTEM_FALLBACK=false` prevent not-found installation and silent fallback to another executable. Project `[settings]` cannot override these environment defaults.

Explicit mise actions remain available: `auto_install` and `exec_auto_install` keep their upstream defaults. A trusted declaration such as `python = { version = "3.12.1", lazy = true }` explicitly opts into installation on first use; this is outside the disabled not-found behavior and does not make the immutable store writable or provide additional supported toolchains. Remote Dev does not auto-activate project `.venv` environments.

To inspect the current project's selection, use `mise config`, `mise ls --current` and `mise which python` (or `node`/`uv`); executable project configuration remains subject to mise trust. `remote-dev-base-verify` checks the image baseline from `/`, independently of the caller's project directory.

The project owns its dependency lock and environment. A Python `.venv` created below `/workspace/<project>` lives in that persistent project workspace. Whether `.venv` is ignored by Git is repository-specific and should be defined by that repository.

`uv sync` performs an exact synchronization by default. If a repository keeps tools in separate dependency groups, syncing only one group can remove packages that belong only to another group. That is project-environment behavior, not evidence that Remote Dev lost packages during container recreation.

A real validated example is `pollenlevels`, where Ruff is pinned only in the `lint` dependency group and the project has `default-groups = []`. The repository-owned sequence is therefore:

```bash
uv lock --check
uv sync --locked --only-group lint
uv run --locked --no-sync ruff check .
uv run --locked --no-sync ruff format --check .
```

`--no-sync` deliberately refuses to repair/install missing project dependencies. If a task explicitly forbids installs or network access, the agent should report a missing project tool rather than silently running `uv sync`.

Always follow the selected repository's own `AGENTS.md`, lockfile and CI commands instead of copying the `pollenlevels` example blindly.

## 7. What persists

Remote Dev separates persistent state by purpose:

- project directories persist through the role-private workspace bind mount;
- Codex authentication, configuration and session history persist through the Codex-private agent-state mount;
- GitHub CLI, Git and SSH state have separate role-private persistent mounts;
- mise trust/ignore decisions persist in a separate role-private mise-state mount;
- explicitly installed Chromium persists in `state/<role>/browser`, separate from credentials and workspace;
- an admitted optional Codex runtime has its own Codex-private runtime state;
- normal temporary files and uv/npm/pip caches persist below the role-private `/workspace/.remote-dev-tmp` tree;
- the active project selection itself is only current menu/tmux process state.

The container root filesystem is read-only. `/tmp` and `/run` remain private bounded tmpfs filesystems; `/tmp` is also `noexec`. Normal Codex and Antigravity sessions set `TMPDIR`, `TMP`, `TEMP`, and the uv/npm/pip cache variables to fixed children of `/workspace/.remote-dev-tmp`, keeping potentially large development workloads on the disk-backed private workspace. This hidden directory is not a project and is untrusted scratch, never trusted updater, admission, publication or credential staging. To clear it, stop that role service, delete `.remote-dev-tmp` from its host workspace and restart; startup recreates the fixed directories safely. Do not store credentials, configuration or project work in scratch or either transient tmpfs.

Use inherited `$TMPDIR` for executable development temporaries. `UV_CACHE_DIR=/workspace/.remote-dev-tmp/uv-cache` holds disposable uv cache state, including `uvx` environments; `UV_TOOL_DIR=/workspace/.remote-dev-tmp/uv-tools` holds managed uv tool state. Ordinary `uvx` use does not require `UV_TOOL_DIR`, and there is no need to invent `UV_TOOL_DIR=/tmp/...`. `TMPDIR`, `TMP` and `TEMP` point to `/workspace/.remote-dev-tmp/tmp`; npm and pip caches use the sibling `npm-cache` and `pip-cache` directories. These paths belong to each role's private disk-backed workspace. `/tmp` remains limited to 512 MiB with `noexec,nosuid,nodev`. This scratch tree is not the future on-demand toolchain store (#180); tool executable paths and `PATH` are unchanged.

For a unique ad-hoc temporary development directory, use:

```bash
mktemp -d "$TMPDIR/remote-dev-XXXXXX"
```

`/workspace/.remote-dev-tmp` is backed by disk and can survive normal container recreation, including temporary files left by interrupted sessions. Remote Dev does not automatically clean its contents recursively. Remove only your own temporary paths after use; use the stopped-service cleanup procedure above to clear the whole tree.

Normal Codex and Antigravity sessions also set `PRE_COMMIT_HOME=/workspace/.remote-dev-tmp/pre-commit-cache` for project-owned pre-commit hook caches and environments. The image bundles a pinned `pre-commit` CLI for basic checks; repository-specific hook environments still belong to the project. Launcher receives no development scratch defaults. Remote Dev sets no global `XDG_CACHE_HOME`, `XDG_STATE_HOME`, `XDG_CONFIG_HOME` or `XDG_DATA_HOME`, and does not redirect `HOME` globally. Mise storage is separate by purpose:

- immutable image data/cache: `MISE_DATA_DIR=/opt/remote-dev/mise` and `MISE_CACHE_DIR=/opt/remote-dev/mise-cache`;
- role-private persistent state/trust: host `state/codex/mise` or `state/antigravity/mise` bound to the native `/root/.local/state/mise`;
- development temporary files/package caches: `/workspace/.remote-dev-tmp/...`.

Mise trust state survives recreation with the same role state. Codex and Antigravity never share it; launcher receives none. It is not scratch and the scratch cleanup procedure does not remove it. Remote Dev does not auto-trust projects: `mise trust` remains an explicit action. No `MISE_STATE_DIR` override is needed.

Before recreating an existing deployment with the new binds, rerun `scripts/init-data-layout.py` against its host data root (with `--include-antigravity` when enabled). New mise leaves start at `0700`; the initializer preserves existing operator-owned directories and their permissions/content.

Before using the proposed experimental Compose, run preflight on any supported host and the ACL audit only on TrueNAS. The new experimental image does not include Chromium. Its mounts use `0755`; install from the shared menu once migration is accepted. No copy or download happens at startup. See [browser automation](browser-automation.md).

Recreating the container with the same reviewed mounts should therefore preserve the project directories and agent state while starting a fresh process. If a project is deleted, Codex history can still contain old-path sessions because that history is not stored in the deleted checkout.

### Optional file handoff

Exchange is off by default. When enabled on a dedicated filesystem, `/exchange` is a shared handoff folder accessible from the enabled agents and optionally Windows through native TrueNAS SMB. It is not mounted into the launcher. For example, copy an input file into the SMB share, ask Codex to read `/exchange/input.txt` as data, and ask it to save a result into `/exchange/result.txt`; retrieve that file from Windows or the other agent. All authorized parties can change or delete shared files. Treat file contents and links as untrusted; do not store credentials, trusted instructions, repositories or executable tooling there. See [Exchange](exchange.md) for the exact setup and safe usage.

## 8. Antigravity: current documented boundary

Antigravity remains experimental. The common behavior safe to rely on from the current Remote Dev implementation includes the project/conversation contract and the Remote Dev approval-mode contract:

- the Antigravity role has its own private `/workspace` and state;
- select a concrete Remote Dev project before Start/Continue;
- Remote Dev launches every Antigravity action from the selected project cwd;
- **Start Antigravity** opens the normal TUI; use `/resume` there to browse/resume older conversations with Google's native picker;
- **Continue latest Antigravity conversation** passes the vendor-supported `--continue` flag and asks Antigravity to load the most recent conversation associated with that workspace;
- Remote Dev does not expose a separate conversation-browser action or parse Antigravity conversation storage/cache to build a competing picker;
- `autonomous` is the default Remote Dev approval mode and adds the launch-scoped `--dangerously-skip-permissions` bypass validated on Antigravity CLI 1.1.28;
- `guarded` omits that bypass and keeps the vendor permission engine active; `request-review` and `strict` are the supported provider presets, while fine-grained `allow/ask/deny` rules remain user-managed;
- **Approval settings...** can override Autonomous/Guarded for the next Start or Continue and can explicitly select the persistent Guarded `toolPermission` preset;
- approval mode changes confirmation behavior only; it does not enable Antigravity's nested terminal sandbox or widen the hardened outer container.

Google documents that `--continue` can fall back to a fresh session when the workspace cache has no valid previous conversation. The in-TUI `/resume` picker remains the correct path when you need to choose among multiple or older conversations.

The approval behavior above has exact-version live evidence for Antigravity CLI 1.1.28. A newer compatible official runtime can be admitted as review-pending under #96 without extending that exact behavioral claim; material vendor changes should be revalidated.

Do **not** infer Codex session filtering, preview visibility, thread/path reassociation or persistence semantics for Antigravity. The real TrueNAS project/session and lifecycle evidence is recorded under #131/#29/#106, while the approval-mode evidence and acceptance contract are recorded under #159.

## 9. Quick troubleshooting

### `No sessions yet` after changing project

Check the Codex picker filter. `[Cwd]` is exact-path scoped; the selected project's path can legitimately have no sessions even though another project does.

### A session appears under `All` but not `[Cwd]`

Its recorded cwd differs from the current project's exact path. This is expected for other projects, worktrees, renamed paths and historical directories.

### Two clones of the same repository show different sessions

Codex's tested normal filter uses the exact cwd path, not Git remote identity. Different clone/worktree paths are different `[Cwd]` scopes.

### The project was renamed or deleted

The project checkout and Codex session history are separate state. Old-path history can remain visible under `All`; create/select the intended current project rather than assuming history was moved.

### A shell opens at `/workspace`

That is expected for the general shell mode. Agent Start/Resume selects a concrete `/workspace/<project>`; the shell is intentionally an operator shell at the collection root.

### The browser disconnected

Reconnect to the same role endpoint before assuming the tmux session ended. Closing a tab/network loss differs from choosing **Exit this tmux session** or recreating the container/tmux process.

### Copy/paste or Android keys are awkward

Use the provisional guidance above and [#87](https://github.com/eXPerience83/remote-dev-containers/issues/87). #90 and #91 own the future supported mobile-key and selection-copy behavior.

## Related documentation

- [README](../README.md) — installation, architecture summary and warnings.
- [Codex runtime updates](codex-runtime-updates.md) — optional official-runtime admission and fallback.
- [Context7 for Codex](context7-codex.md) — optional hosted MCP integration.
- [Antigravity approval modes](antigravity-approval-modes.md) — autonomous/guarded behavior, provider presets and diagnostics.
- [Antigravity runtime admission](antigravity-runtime-admission.md) — explicit vendor-runtime install/update and review-pending integrity model.
- [Security](security.md) — supported outer-container isolation boundary.
- [Release channels](releases.md) — `dev`, `edge`, `stable` and rollback.
- [Tool matrix](tool-matrix.md) — tools included in the image versus intentionally project-owned tooling.
