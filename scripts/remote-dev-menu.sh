#!/usr/bin/env bash
set -euo pipefail

runtime_lib=/usr/local/lib/remote-dev/remote-dev-runtime.sh
# shellcheck source=/usr/local/lib/remote-dev/remote-dev-runtime.sh
source "$runtime_lib"

role="$(remote_dev_resolve_role)"
export REMOTE_DEV_ROLE="$role"
workspace="${WORKSPACE:-/workspace}"
if [[ "$role" == codex || "$role" == antigravity ]]; then
  workspace="$(remote_dev_validate_workspace_root "$workspace")" || exit $?
fi
cd "$workspace"

active_project_name=""
active_project_path=""
project_choice_name=""
project_count=0
project_collection_blocked=0

harden_state_or_exit() {
  # An interactive child can delete the directory inherited by this menu.
  # Recover before spawning post-session helpers so shell initialization never
  # starts from a stale cwd. Return to the collection root afterwards when it
  # still exists so normal menu behavior remains unchanged.
  if ! remote_dev_recover_safe_cwd; then
    echo "ERROR: failed to recover a safe current directory" >&2
    exit 1
  fi
  if ! /usr/local/bin/secure-persistent-state; then
    echo "ERROR: failed to secure persistent credential state" >&2
    exit 1
  fi
  if [[ -d "$workspace" && ! -L "$workspace" ]]; then
    builtin cd -P -- "$workspace" 2>/dev/null || true
  fi
}

pause_for_menu() {
  local prompt="${1:-Press Enter to return to the menu...}"
  # End-of-input on a return pause is normal navigation termination. Do not
  # leak read's status 1 into a completed/cancelled menu action under set -e.
  read -r -p "$prompt" _ || return 0
}

# Menu-only consent helpers. Direct CLI managers retain their own prompts.
# Network diagnostics use y/N; context7 registration removal/repair uses a
# stronger typed word. Never pass --yes without prior consent.
menu_confirm_yes_no() {
  local question="$1" answer=""
  printf '%s [y/N] ' "$question"
  IFS= read -r answer || return 1
  case "${answer,,}" in y|yes) return 0 ;; *) return 1 ;; esac
}

menu_confirm_word() {
  local word="$1" operation="$2" answer=""
  printf 'Type %s to confirm %s: ' "$word" "$operation"
  IFS= read -r answer || return 1
  [[ "$answer" == "$word" ]]
}

report_action_failure() {
  local label="$1"
  local action_status="$2"

  echo >&2
  echo "ERROR: $label exited with status $action_status" >&2
}

run_interactive_and_harden_to() {
  local return_prompt="$1"
  local label="$2"
  shift 2
  local action_status=0

  clear
  "$@" || action_status=$?
  harden_state_or_exit

  if (( action_status != 0 )); then
    report_action_failure "$label" "$action_status"
  fi

  pause_for_menu "$return_prompt"
  return "$action_status"
}

run_interactive_and_harden() {
  local label="$1"
  shift

  run_interactive_and_harden_to \
    "Press Enter to return to the menu..." \
    "$label" \
    "$@"
}

run_context7_action() {
  local label="$1"
  shift

  run_interactive_and_harden_to \
    "Press Enter to return to the Context7 menu..." \
    "$label" \
    "$@"
}

run_credential_command() {
  env \
    -u UV_CACHE_DIR \
    -u UV_TOOL_DIR \
    -u NPM_CONFIG_CACHE \
    -u PIP_CACHE_DIR \
    -u PRE_COMMIT_HOME \
    TMPDIR=/tmp \
    TMP=/tmp \
    TEMP=/tmp \
    "$@"
}

run_github_login() {
  local action_status=0

  clear
  if run_credential_command \
    gh auth login --hostname "${GH_HOST:-github.com}" --git-protocol https --web; then
    if run_credential_command gh auth setup-git; then
      :
    else
      action_status=$?
      echo "ERROR: GitHub authentication succeeded, but Git credential setup failed" >&2
    fi
  else
    action_status=$?
    echo "ERROR: GitHub CLI authentication failed or was cancelled" >&2
  fi

  harden_state_or_exit

  if (( action_status != 0 )); then
    report_action_failure "GitHub CLI setup" "$action_status"
  fi

  pause_for_menu "Press Enter to return to the menu..."
  return "$action_status"
}

run_diagnostics() {
  local doctor_status=0
  local -a doctor_command=(/usr/local/bin/remote-dev-doctor)

  clear
  if [[ -n "$active_project_name" ]]; then
    env REMOTE_DEV_PROJECT="$active_project_name" "${doctor_command[@]}" || doctor_status=$?
  else
    env -u REMOTE_DEV_PROJECT "${doctor_command[@]}" || doctor_status=$?
  fi
  if (( doctor_status != 0 )); then
    echo >&2
    echo "ERROR: diagnostics reported one or more failures (status $doctor_status)" >&2
  fi
  pause_for_menu "Press Enter to return to the menu..."
}

refresh_project_selection() {
  local validated=""
  local resolved=""
  local listing=""
  local list_status=0
  local -a projects=()

  project_collection_blocked=0
  # A broken/missing/symlinked WORKSPACE is not the recoverable contamination
  # state owned by #213. Preserve that producer error instead of presenting it
  # as a normal blocked collection.
  validated="$(remote_dev_validate_workspace_root "$workspace")" || return $?
  listing="$(remote_dev_list_projects "$validated")" || list_status=$?
  if (( list_status != 0 )); then
    case "$list_status" in
      1|2)
        # Collection Git contamination/ambiguity is recoverable from the menu:
        # clear stale selection, disable agent/project actions, and keep Doctor
        # plus Login shell reachable. Other producer failures still propagate.
        active_project_name=""
        active_project_path=""
        project_count=0
        project_collection_blocked=1
        return 0
        ;;
      *)
        return "$list_status"
        ;;
    esac
  fi
  if [[ -n "$listing" ]]; then
    mapfile -t projects <<<"$listing"
  fi
  project_count="${#projects[@]}"

  if [[ -n "$active_project_name" ]]; then
    if resolved="$(remote_dev_project_path "$validated" "$active_project_name" 2>/dev/null)"; then
      active_project_path="$resolved"
      return 0
    fi
    active_project_name=""
    active_project_path=""
  fi

  if (( project_count == 1 )); then
    active_project_name="${projects[0]}"
    if resolved="$(remote_dev_project_path "$validated" "$active_project_name" 2>/dev/null)"; then
      active_project_path="$resolved"
    else
      active_project_name=""
      active_project_path=""
    fi
  fi
}

project_status_summary() {
  if (( project_collection_blocked == 1 )); then
    printf 'Project: BLOCKED (collection safety check failed; run diagnostics)\n'
  elif [[ -n "$active_project_name" ]]; then
    printf 'Project: %s\n' "$active_project_name"
  elif (( project_count == 0 )); then
    printf 'Project: none (create one in Projects...)\n'
  else
    printf 'Project: not selected (%d available)\n' "$project_count"
  fi
}

ensure_active_project() {
  local refresh_status=0

  refresh_project_selection || refresh_status=$?
  if (( refresh_status != 0 )); then
    return "$refresh_status"
  fi
  if (( project_collection_blocked == 1 )); then
    echo "ERROR: project collection safety check failed; agent launch is blocked. Run diagnostics and use Login shell for recovery." >&2
    return 2
  fi
  if [[ -n "$active_project_name" ]]; then
    return 0
  fi

  if (( project_count == 0 )); then
    echo "ERROR: no projects are available under $workspace; create one in Projects..." >&2
  else
    echo "ERROR: multiple projects are available; select one in Projects... before starting an agent" >&2
  fi
  return 2
}

choose_project_name() {
  local heading="$1"
  local choice=""
  local normalized_choice=""
  local max_choice=""
  local validated=""
  local listing=""
  local list_status=0
  local index=0
  local -a projects=()

  project_choice_name=""
  validated="$(remote_dev_validate_workspace_root "$workspace")" || return $?
  listing="$(remote_dev_list_projects "$validated")" || list_status=$?
  if (( list_status != 0 )); then
    echo "ERROR: project collection safety check failed; project selection is blocked. Run diagnostics first." >&2
    return "$list_status"
  fi
  if [[ -n "$listing" ]]; then
    mapfile -t projects <<<"$listing"
  fi
  if (( ${#projects[@]} == 0 )); then
    echo "No projects are available under $workspace."
    return 1
  fi

  clear
  printf '%s\n' "$heading" "${heading//?/=}"
  for index in "${!projects[@]}"; do
    printf '%d) %s\n' "$((index + 1))" "${projects[$index]}"
  done
  max_choice="$(( ${#projects[@]} + 1 ))"
  # N+1 remains an invisible historical Back alias.
  printf '0) Back\n'
  read -r -p "> " choice || return 1

  if [[ ! "$choice" =~ ^[0-9]+$ ]]; then
    return 1
  fi

  normalized_choice="${choice#"${choice%%[!0]*}"}"
  if [[ -z "$normalized_choice" ]]; then
    normalized_choice=0
  fi
  if [[ "$normalized_choice" == 0 ]] || (( ${#normalized_choice} > ${#max_choice} )); then
    return 1
  fi
  # Equal-length ASCII digit strings have the same lexicographic and numeric ordering.
  # Keep this non-arithmetic guard so oversized input is rejected before Bash integer conversion.
  # shellcheck disable=SC2071
  if (( ${#normalized_choice} == ${#max_choice} )) && [[ "$normalized_choice" > "$max_choice" ]]; then
    return 1
  fi

  index=$((10#$normalized_choice - 1))
  if (( index == ${#projects[@]} )); then
    return 1
  fi
  if (( index < 0 || index >= ${#projects[@]} )); then
    return 1
  fi

  project_choice_name="${projects[$index]}"
}

select_project_action() {
  local resolved=""
  local choose_status=0

  choose_project_name "Select project" || choose_status=$?
  if (( choose_status != 0 )); then
    return "$choose_status"
  fi
  resolved="$(remote_dev_project_path "$workspace" "$project_choice_name")" || return $?
  active_project_name="$project_choice_name"
  active_project_path="$resolved"
}

create_project_action() {
  local name=""
  local resolved=""
  local action_status=0

  clear
  echo "Create project"
  echo "=============="
  echo "Projects are created as direct child directories of $workspace."
  read -r -p "Project name: " name || return 1
  if resolved="$(remote_dev_create_project "$workspace" "$name")"; then
    active_project_name="$name"
    active_project_path="$resolved"
    echo
    echo "Created project: $resolved"
  else
    action_status=$?
  fi
  pause_for_menu "Press Enter to continue..."
  return "$action_status"
}

delete_project_action() {
  local confirmation=""
  local resolved=""
  local action_status=0
  local choose_status=0
  local started=0 interrupted=0

  choose_project_name "Delete project" || choose_status=$?
  if (( choose_status != 0 )); then
    return "$choose_status"
  fi
  resolved="$(remote_dev_project_path "$workspace" "$project_choice_name")" || return $?

  clear
  cat <<DELETE_WARNING
Delete project
==============
Path: $resolved

This permanently removes the entire project directory and all of its contents.
Type the exact project name to confirm: $project_choice_name
DELETE_WARNING
  IFS= read -r -p "> " confirmation || return 1
  if [[ "$confirmation" == "$project_choice_name" ]]; then
    printf '\nValidating and deleting project: %s\n' "$project_choice_name"
    echo "Large projects may take several minutes. Please do not start another deletion."
    echo "Ctrl+C may leave a partially deleted project; storage I/O can delay interruption."
  fi
  started=$SECONDS
  # The foreground subshell keeps the existing runtime checks and synchronous
  # rm together. Catch terminal SIGINT only while that operation is running.
  trap 'interrupted=1' INT
  ( remote_dev_delete_project "$workspace" "$project_choice_name" "$confirmation" ) || action_status=$?
  trap - INT
  if (( interrupted || action_status == 130 )); then
    action_status=130
    echo "Deletion interrupted: $project_choice_name. The project may be partially deleted." >&2
  elif (( action_status == 0 )); then
    if [[ "$active_project_name" == "$project_choice_name" ]]; then
      active_project_name=""
      active_project_path=""
    fi
    echo
    echo "Deleted project: $project_choice_name"
    refresh_project_selection || action_status=$?
    if (( action_status != 0 )); then
      report_action_failure "Refresh project selection" "$action_status"
    fi
  else
    report_action_failure "Delete project" "$action_status"
    if [[ "$confirmation" == "$project_choice_name" ]]; then
      echo "Deletion did not complete successfully. Check the project before retrying." >&2
    fi
  fi
  if [[ "$confirmation" == "$project_choice_name" ]]; then
    printf 'Elapsed time: %s seconds\n' "$((SECONDS - started))"
  fi
  pause_for_menu "Press Enter to return to the Projects menu..."
  return "$action_status"
}

show_project_disk_usage() {
  local action_status=0 interrupted=0

  clear
  echo "Project disk usage"
  echo "=================="
  trap 'interrupted=1' INT
  ( remote_dev_project_disk_usage "$workspace" ) || action_status=$?
  trap - INT
  if (( interrupted || action_status == 130 )); then
    echo "Disk usage measurement cancelled."
  elif (( action_status != 0 )); then
    report_action_failure "Project disk usage" "$action_status"
  fi
  pause_for_menu "Press Enter to return to the Projects menu..."
}

show_projects_menu() {
  local summary="" choice=""

  while true; do
    refresh_project_selection
    summary="$(project_status_summary)"
    clear
    cat <<MENU
Remote Dev — Projects
${summary}
=====================
1) Select project
2) Create project
3) Delete project
5) Disk usage...
0) Back
MENU
    if (( project_collection_blocked == 1 )); then
      echo "Safety block: project mutations are disabled until the collection is repaired."
      echo "Use Back → Run diagnostics / Open container shell for inspection and recovery."
    fi
    read -r -p "> " choice || return 0
    # Do not even enter project selection/mutation workflows while the
    # collection is unsafe. The runtime helpers still revalidate ownership.
    if (( project_collection_blocked == 1 )); then
      case "$choice" in
        1|2|3)
          show_unavailable_action "Project collection is blocked; selection, creation and deletion are disabled. Run diagnostics before retrying."
          continue
          ;;
        5)
          show_unavailable_action "Project collection is blocked; disk usage is disabled. Run diagnostics before retrying."
          continue
          ;;
      esac
    fi
    case "$choice" in
      1)
        if select_project_action; then
          return 0
        fi
        ;;
      2)
        if create_project_action; then
          return 0
        fi
        ;;
      3)
        if delete_project_action; then :; fi
        ;;
      5) show_project_disk_usage ;;
      0|4)
        # Accept historical 4 as a transition alias; display the shared 0 Back.
        return 0
        ;;
      *)
        sleep 1
        ;;
    esac
  done
}

codex_policy_summary() {
  /usr/local/bin/run-codex --print-policy \
    | grep -E '^(Codex approval mode|Codex approval policy|Project trust|Approval behavior|Mode source):'
}

codex_runtime_status_summary() {
  local summary="" status=0
  local -a runtime_manager_command=(
    /usr/local/bin/remote-dev-codex-runtime status --menu
  )
  summary="$("${runtime_manager_command[@]}" 2>&1)" || status=$?
  if [[ -n "$summary" ]]; then
    printf '%s\n' "$summary"
  else
    printf 'Codex runtime: status unavailable (exit %s)\n' "$status"
  fi
}

context7_status_summary() {
  local summary="" status=0
  local -a context7_status_command=(
    /usr/local/bin/remote-dev-context7 status --menu
  )
  summary="$("${context7_status_command[@]}" 2>&1)" || status=$?
  if [[ -n "$summary" ]]; then
    printf '%s\n' "$summary"
  else
    printf 'Context7: status unavailable (exit %s)\n' "$status"
  fi
}

configured_codex_mode=""
policy_summary=""
refresh_codex_policy() {
  policy_summary="$(codex_policy_summary)"
  configured_codex_mode="$(
    sed -n 's/^Codex approval mode: //p' <<<"$policy_summary"
  )"
  case "$configured_codex_mode" in
    autonomous|guarded) ;;
    *)
      echo "ERROR: unable to resolve the configured Codex approval mode" >&2
      exit 1
      ;;
  esac
}

print_common_approval_mode_choices() {
  # Shared numbering/wording. The guarded explanation is provider-specific:
  # Codex uses confirmations; Antigravity uses its vendor permission engine.
  local configured_mode="$1" guarded_explanation="$2"
  cat <<MENU
1) Use configured mode for next launch — ${configured_mode}
2) Autonomous for next launch — no confirmations
3) Guarded for next launch — ${guarded_explanation}
MENU
}

next_codex_mode=""
choose_next_codex_mode() {
  local choice=""
  # Match Antigravity Approval navigation: an invalid selection stays here,
  # and only a valid mode or Back returns to the parent menu.
  while true; do
    clear
    cat <<MENU
Codex approval settings
======================
MENU
    print_common_approval_mode_choices "$configured_codex_mode" "asks for confirmations"
    echo '0) Back'
    read -r -p "> " choice || return 1
    case "$choice" in
      1) next_codex_mode=""; return 0 ;;
      2) next_codex_mode=autonomous; return 0 ;;
      3) next_codex_mode=guarded; return 0 ;;
      0|4) return 1 ;;
      *) sleep 1 ;;
    esac
  done
}

# One launch-mode summary contract for both providers. Keep the wrappers
# below as role-specific adapters; never mix their private override variables.
print_next_launch_mode_summary() {
  local override="$1" configured="$2"
  if [[ -n "$override" ]]; then
    printf 'Next launch mode: %s (one launch)\n' "$override"
  else
    printf 'Next launch mode: configured (%s)\n' "$configured"
  fi
}

next_codex_mode_summary() {
  print_next_launch_mode_summary "$next_codex_mode" "$configured_codex_mode"
}

run_codex_action() {
  local label="$1"
  shift
  local launch_mode=""
  local project_status=0
  local -a command=(/usr/local/bin/run-codex)

  ensure_active_project || project_status=$?
  if (( project_status != 0 )); then
    pause_for_menu
    return "$project_status"
  fi

  launch_mode="$next_codex_mode"
  next_codex_mode=""
  if [[ -n "$launch_mode" ]]; then
    command+=(--approval-mode "$launch_mode")
    label+=" ($launch_mode)"
  fi
  command+=(--cd "$active_project_path")
  command+=("$@")

  run_interactive_and_harden "$label" "${command[@]}"
}

antigravity_policy_summary() {
  /usr/local/bin/run-antigravity --print-policy \
    | grep -E '^(Antigravity approval mode|Approval behavior|Mode source|Antigravity guarded compatibility|Antigravity guarded preset|Antigravity guarded policy source|Antigravity fine-grained permissions):'
}

configured_antigravity_mode=""
antigravity_policy_summary_text=""
refresh_antigravity_policy() {
  local summary_status=0

  antigravity_policy_summary_text="$(antigravity_policy_summary)" || summary_status=$?
  if (( summary_status != 0 )); then
    echo "ERROR: unable to inspect the configured Antigravity approval policy" >&2
    exit 1
  fi
  configured_antigravity_mode="$(
    sed -n 's/^Antigravity approval mode: //p' <<<"$antigravity_policy_summary_text"
  )"
  case "$configured_antigravity_mode" in
    autonomous|guarded) ;;
    *)
      echo "ERROR: unable to resolve the configured Antigravity approval mode" >&2
      exit 1
      ;;
  esac
}

next_antigravity_mode=""
next_antigravity_mode_summary() {
  print_next_launch_mode_summary "$next_antigravity_mode" "$configured_antigravity_mode"
}

set_antigravity_guarded_preset() {
  local preset="$1"

  clear
  echo 'This changes a persistent Antigravity Guarded preset; fine-grained rules remain unchanged.'
  if ! menu_confirm_yes_no "Apply Guarded preset $preset?"; then
    echo 'Guarded preset change cancelled; settings were not modified.'
    pause_for_menu "Press Enter to return to Antigravity approval settings..."
    return 0
  fi

  run_interactive_and_harden_to \
    "Press Enter to return to Antigravity approval settings..." \
    "Antigravity guarded preset" \
    /usr/local/bin/remote-dev-antigravity-policy set-preset "$preset"
}

show_antigravity_approval_menu() {
  local next_mode_summary="" choice=""

  while true; do
    refresh_antigravity_policy
    next_mode_summary="$(next_antigravity_mode_summary)"
    clear
    cat <<MENU
Antigravity approval settings
=============================
${antigravity_policy_summary_text}
${next_mode_summary}

Remote Dev has two launch modes. Autonomous uses the managed vendor bypass.
Guarded keeps Antigravity's permission engine active; choose one guarded preset
below. Fine-grained allow/ask/deny rules remain user-managed and are preserved.

MENU
    print_common_approval_mode_choices "$configured_antigravity_mode" "provider permission engine active"
    cat <<MENU
4) Set Guarded preset: request-review (recommended)
5) Set Guarded preset: strict (more restrictive)
0) Back
MENU
    read -r -p "> " choice || return 0
    case "$choice" in
      1)
        next_antigravity_mode=""
        return 0
        ;;
      2)
        next_antigravity_mode=autonomous
        return 0
        ;;
      3)
        next_antigravity_mode=guarded
        return 0
        ;;
      4)
        if set_antigravity_guarded_preset request-review; then :; fi
        ;;
      5)
        if set_antigravity_guarded_preset strict; then :; fi
        ;;
      0|6)
        return 0
        ;;
      *)
        sleep 1
        ;;
    esac
  done
}

run_antigravity_action() {
  local label="$1"
  shift
  local launch_mode=""
  local project_status=0
  local -a command=()

  ensure_active_project || project_status=$?
  if (( project_status != 0 )); then
    pause_for_menu
    return "$project_status"
  fi

  launch_mode="$next_antigravity_mode"
  next_antigravity_mode=""
  command=(env "REMOTE_DEV_PROJECT=$active_project_name" /usr/local/bin/run-antigravity)
  if [[ -n "$launch_mode" ]]; then
    command+=(--approval-mode "$launch_mode")
    label+=" ($launch_mode)"
  fi
  command+=("$@")
  run_interactive_and_harden "$label" "${command[@]}"
}

context7_menu_state() {
  local manager="$1" result=""
  result="$("$manager" menu-state 2>/dev/null)" || result="blocked"
  case "$result" in
    absent|healthy|repairable|blocked) printf '%s\n' "$result" ;;
    *) printf '%s\n' blocked ;;
  esac
}

context7_menu_message() {
  printf '%s\n' "$1"
  pause_for_menu "Press Enter to return to the Context7 menu..."
}

# Offline status and recovery commands are shared by both Context7 menus.
# Their failure must be visible, but must not exit the enclosing menu: the
# operator still needs Back, Doctor and Shell to diagnose a broken registration.
run_context7_diagnostic_command() {
  local label="$1" action_status=0
  shift
  "$@" || action_status=$?
  if (( action_status != 0 )); then
    report_action_failure "$label" "$action_status"
  fi
}

run_context7_offline_diagnosis() {
  local manager="$1" note="$2"
  run_context7_diagnostic_command "Context7 status" "$manager" status --menu
  run_context7_diagnostic_command "Context7 recovery plan" "$manager" plan
  context7_menu_message "$note"
}

# Shared Context7 confirmation surface: provider-specific backends remain
# authoritative for config ownership, credentials, and explicit direct CLI.
run_confirmed_context7_test() {
  local label="$1" manager="$2"
  clear
  cat <<'NOTICE'
Context7 is an external Upstash service.
This test contacts Context7 over HTTPS; do not send private or regulated data.
No credentials or provider OAuth state are changed by this network test.
NOTICE
  if ! menu_confirm_yes_no "Test Context7 integration?"; then
    context7_menu_message "Context7 test cancelled; no network request was made."
    return 0
  fi
  # The menu already obtained consent, avoiding Codex y/N vs AGY typed TEST.
  if run_context7_action "$label" "$manager" test --yes; then :; fi
}

# Installation presents the same y/N disclosure to either role; Codex then
# offers its private authentication-onboarding choices, while Antigravity
# creates only the vendor-owned anonymous registration after --yes.
run_confirmed_context7_install() {
  local label="$1" manager="$2"
  shift 2
  clear
  cat <<'NOTICE'
Context7 is an optional external Upstash service.
Installing registers a hosted MCP endpoint; authentication is provider-specific.
No other MCP server is modified.
NOTICE
  if ! menu_confirm_yes_no "Install Context7 registration?"; then
    context7_menu_message "Context7 installation cancelled; no configuration changes were made."
    return 0
  fi
  if run_context7_action "$label" "$manager" "$@"; then :; fi
}

run_confirmed_context7_change() {
  local word="$1" label="$2" manager="$3"
  shift 3
  clear
  case "$role:$word" in
    codex:REMOVE)
      echo 'Removes the managed Context7 registration AND Codex-private API key.' ;;
    antigravity:REMOVE)
      echo 'Removes the managed Context7 registration; vendor OAuth remains intact.' ;;
    codex:REINSTALL|antigravity:REINSTALL)
      echo 'Repairs the eligible Context7 registration only; other MCP entries remain intact.' ;;
    *) echo 'ERROR: unsupported Context7 confirmation action' >&2; return 2 ;;
  esac
  if ! menu_confirm_word "$word" "Context7 $label"; then
    context7_menu_message "Context7 $label cancelled; configuration was not changed."
    return 0
  fi
  # Both managers independently revalidate eligibility after --yes.
  if run_context7_action "$label" "$manager" "$@" --yes; then :; fi
}

print_context7_menu_options() {
  # Keep the Context7 option numbers and semantics aligned. Only the
  # authentication and removal labels differ by agent credential ownership.
  local auth_label="" removal_label=""
  case "$role" in
    codex)
      auth_label='Manage Context7 authentication (Codex private API key)'
      removal_label='Remove Remote Dev-managed Context7 registration and local key'
      ;;
    antigravity)
      auth_label='Manage authentication using Antigravity /mcp'
      removal_label='Remove Remote Dev-managed Context7 registration'
      ;;
    *)
      echo "ERROR: unsupported Context7 menu role: $role" >&2
      return 2
      ;;
  esac
  cat <<MENU
1) Status and recovery diagnosis (offline)
2) Test hosted MCP tools (network; not agent-native authentication)
3) ${auth_label}
4) Install or repair Context7 registration
5) ${removal_label}
0) Back
MENU
}

show_context7_menu() {
  local status_summary="" state="" choice=""
  local manager=/usr/local/bin/remote-dev-context7

  while true; do
    status_summary="$(context7_status_summary)"
    state="$(context7_menu_state "$manager")"
    clear
    cat <<MENU
Remote Dev — Codex — Context7
${status_summary}
=============================
Context7 is an optional hosted Upstash MCP service.
Registration/authentication status is offline; choose Test for a real hosted MCP probe.
MENU
    print_context7_menu_options
    read -r -p "> " choice || return 0
    case "$choice" in
      1)
        run_context7_offline_diagnosis "$manager" "Live connectivity and MCP tools: not verified by this diagnosis."
        ;;
      2)
        run_confirmed_context7_test "Codex Context7 MCP tool test" "$manager"
        ;;
      3)
        if [[ "$state" == healthy ]]; then
          if run_context7_action "Codex Context7 authentication" "$manager" install --menu-expect-healthy; then :; fi
        else
          context7_menu_message "Authentication changes require a healthy managed registration. Use installation/repair first, or review blocked ownership manually."
        fi
        ;;
      4)
        case "$state" in
          absent)
            run_context7_diagnostic_command "Context7 recovery plan" "$manager" plan
            run_confirmed_context7_install "Codex Context7 installation" "$manager" install --menu-expect-absent
            ;;
          repairable)
            run_context7_diagnostic_command "Context7 recovery plan" "$manager" plan
            run_confirmed_context7_change REINSTALL "selective repair" "$manager" reinstall --menu-safe
            ;;
          healthy)
            context7_menu_message "Context7 registration is already current; no repair or confirmation is necessary."
            ;;
          *)
            run_context7_diagnostic_command "Context7 recovery plan" "$manager" plan
            context7_menu_message "Context7 repair blocked: ownership, configuration or private state needs manual review."
            ;;
        esac
        ;;
      5)
        if [[ "$state" == healthy ]]; then
          run_confirmed_context7_change REMOVE "removal" "$manager" remove --expect-healthy
        else
          context7_menu_message "Removal is available only for a healthy, managed entry. No other MCPs or credentials were touched."
        fi
        ;;
      0)
        return 0
        ;;
      *)
        sleep 1
        ;;
    esac
  done
}

antigravity_status_summary() {
  local summary="" status=0
  summary="$(/usr/local/bin/remote-dev-antigravity status --menu 2>&1)" || status=$?
  if [[ -n "$summary" ]]; then
    printf '%s\n' "$summary"
  else
    printf 'Antigravity: status unavailable (exit %s)\n' "$status"
  fi
}

antigravity_policy_menu_summary() {
  # Only surface the launch decision on the main screen. The detailed provider
  # permission report remains visible in Approval settings (issue #225).
  local source_line="" compatibility_line=""
  source_line="$(sed -n 's/^Mode source: //p' <<<"$antigravity_policy_summary_text")"
  printf 'Approval mode: %s (%s)\n' "$configured_antigravity_mode" "${source_line:-unknown}"
  compatibility_line="$(sed -n '/^Antigravity guarded compatibility:/p' <<<"$antigravity_policy_summary_text")"
  if [[ -z "$compatibility_line" ]]; then
    printf 'Guarded compatibility: UNKNOWN — see Approval settings\n'
  elif [[ "$compatibility_line" == *BLOCKED* ]]; then
    printf 'Guarded compatibility: BLOCKED — see Approval settings\n'
  elif [[ "$compatibility_line" != 'Antigravity guarded compatibility: OK'* ]]; then
    printf 'Guarded compatibility: UNKNOWN — see Approval settings\n'
  fi
}

configure_agent_manage_menu() {
  # Role-owned status only. Never run a vendor runtime or online checks while
  # drawing a menu. The provider manager still revalidates each mutating action.
  manage_state="" manage_status="" manage_details=""
  manage_choice1="" manage_choice2="" manage_choice3=""
  case "$role" in
    codex)
      manage_status="$(codex_runtime_status_summary)"
      manage_details=$'Optional updates are installed explicitly from official OpenAI releases.\nThe bundled Codex CLI stays available as a fallback.'
      manage_choice1='Update from official OpenAI release'
      manage_choice2='Remove optional update / use bundled fallback'
      manage_choice3='Sign in to Codex with device code'
      ;;
    antigravity)
      manage_status="$(antigravity_status_summary)"
      manage_details=$'Google\x27s official CLI is optional and stays outside the image.\nInstall/update are explicit actions. A review-pending version is not\nautomatically updated or certified; launch still checks integrity.'
      manage_choice1='Install from Google'
      manage_choice2='Update from Google'
      manage_choice3='Antigravity sign-in information'
      case "$manage_status" in
        'Antigravity: not installed')
          manage_state=absent
          manage_choice2+=' [unavailable: install first]'
          ;;
        'Antigravity: damaged or locally modified (explicit update required)')
          manage_state=damaged
          manage_choice1+=' [unavailable: use Update to repair]'
          ;;
        'Antigravity: '*'(official and reviewed)'|'Antigravity: '*'(official source; Remote Dev review pending)')
          manage_state=installed
          manage_choice1+=' [already installed; use Update]'
          ;;
        *)
          manage_state=unknown
          manage_choice1+=' [blocked: status unavailable]'
          manage_choice2+=' [blocked: status unavailable]'
          ;;
      esac
      ;;
    *)
      echo "ERROR: unsupported management menu role: $role" >&2
      return 2
      ;;
  esac
}

show_toolchains_menu() {
  local choice action version
  local -a args
  while true; do
    clear
    cat <<MENU
Remote Dev — ${role} — Optional tools
1) Go status (offline)
2) Available Go releases (network)
3) Install an admitted Go version
4) Update Go
5) Roll back Go
6) Recover previous Go
7) Remove a Go version
8) Clean Go cache and staging
9) Update eligible installed tools...
10) Reinstall damaged Go without a previous version (network)
0) Back
MENU
    read -r -p "> " choice || return 0
    args=()
    case "$choice" in
      1) action=status ;;
      2) action=available ;;
      3|7)
        action=install
        if [[ "$choice" == 7 ]]; then action=remove; fi
        read -r -p "Exact Go version (empty to cancel): " version || return 0
        [[ -n "$version" ]] || continue
        args=("$version")
        ;;
      4) action=update ;;
      5) action=rollback ;;
      6) action=recover ;;
      8) action=clean ;;
      10) action=recover; args=(--reinstall) ;;
      9)
        if ! /usr/local/bin/remote-dev-tools plan; then
          pause_for_menu "Press Enter to return to Optional tools..."
          continue
        fi
        action=update-all
        args=(--yes)
        ;;
      0) return 0 ;;
      *) continue ;;
    esac
    if [[ "$action" != status && "$action" != available ]] && ! menu_confirm_yes_no "Run $action ${args[*]}?"; then
      continue
    fi
    if run_interactive_and_harden_to "Press Enter to return to Optional tools..." \
      "Optional tools" /usr/local/bin/remote-dev-tools "$action" "${args[@]}"; then :; fi
  done
}

print_agent_manage_menu() {
  local role_name="$1"
  clear
  cat <<MENU
Remote Dev — ${role_name} — Manage ${role_name}
========================================
${manage_status}

${manage_details}
1) ${manage_choice1}
2) ${manage_choice2}
3) ${manage_choice3}
4) Tool inventory (offline)
5) Optional tools...
6) Check available agent version (network)
0) Back
MENU
}

dispatch_agent_manage_choice() {
  # Explicit role:action pairs are the security boundary between similarly
  # named menus. Do not add catch-all provider fallbacks for future roles.
  case "$role:$1" in
    codex:1)
      if run_interactive_and_harden "Codex runtime update" /usr/local/bin/remote-dev-codex-runtime update; then :; fi
      ;;
    codex:2)
      if run_interactive_and_harden "Codex runtime removal" /usr/local/bin/remote-dev-codex-runtime remove; then :; fi
      ;;
    codex:3)
      if run_interactive_and_harden "Codex login" run_credential_command codex login --device-auth; then :; fi
      ;;
    codex:6)
      /usr/local/bin/remote-dev-codex-runtime available || report_action_failure "Codex version query" "$?"
      pause_for_menu "Press Enter to return to Manage..."
      ;;
    antigravity:1)
      if [[ "$manage_state" == absent ]]; then
        if run_interactive_and_harden "Antigravity installation" /usr/local/bin/remote-dev-install-antigravity; then :; fi
      else
        show_unavailable_action "Install is unavailable in the current runtime state. Use Update to replace/repair an existing installation, or Run diagnostics if status is unknown."
      fi
      ;;
    antigravity:2)
      if [[ "$manage_state" == installed || "$manage_state" == damaged ]]; then
        if run_interactive_and_harden "Antigravity update" /usr/local/bin/remote-dev-update-antigravity; then :; fi
      else
        show_unavailable_action "Update is unavailable in the current runtime state. Install Antigravity first, or Run diagnostics if status is unknown."
      fi
      ;;
    antigravity:3)
      show_unavailable_action "Antigravity sign-in is handled by Google's CLI during launch, not by Remote Dev. Start Antigravity to sign in. Use /resume inside Antigravity to browse older conversations."
      ;;
    antigravity:6)
      /usr/local/bin/remote-dev-antigravity available || report_action_failure "Antigravity version query" "$?"
      pause_for_menu "Press Enter to return to Manage..."
      ;;
    *)
      echo "ERROR: unsupported management action for role $role" >&2
      return 2
      ;;
  esac
}

show_agent_manage_menu() {
  local role_name
  role_name="$(agent_menu_role_name)" || return $?
  local manage_state="" manage_status="" manage_details=""
  local manage_choice1="" manage_choice2="" manage_choice3=""
  local choice=""
  while true; do
    configure_agent_manage_menu
    print_agent_manage_menu "$role_name"
    read -r -p "> " choice || return 0
    case "$choice" in
      1|2|3|6) dispatch_agent_manage_choice "$choice" ;;
      4)
        clear
        /usr/local/bin/remote-dev-version --tools || echo 'Tool inventory incomplete.'
        pause_for_menu "Press Enter to return to Manage..."
        ;;
      5) show_toolchains_menu ;;
      0) return 0 ;;
      *) sleep 1 ;;
    esac
  done
}

show_unavailable_action() {
  local message="$1"
  clear
  printf '%s\n' "$message"
  pause_for_menu
}

if remote-dev-version --check >/dev/null 2>&1; then
  version_summary="$(remote-dev-version --menu)"
else
  version_summary="Image metadata unavailable"
fi

# Reuse the image's existing notices and interactive tools; no network or writes.
license_pager() {
  LESSSECURE=1 LESSSECURE_ALLOW= LESS= LESSOPEN= LESSCLOSE= LESSHISTFILE=- less "$@"
}

select_license_file() {
  local files="" selected=""
  files="$(cat)"
  if selected="$(FZF_DEFAULT_OPTS= FZF_DEFAULT_OPTS_FILE= fzf --no-multi --prompt='License file> ' <<< "$files")"; then
    license_pager -- "$selected"
  fi
}

show_license_menu() {
  local choice="" notice_root=/usr/share/doc/remote-dev
  while true; do
    clear
    cat <<'MENU'
About & licenses
================
1) Project license
2) Bundled tool inventory
3) Bundled license and notice files
4) Ubuntu package licenses
5) Optional tools and external services
6) Source code access and downloads
0) Back
MENU
    read -r -p "> " choice || return 0
    case "$choice" in
      1) license_pager -- "$notice_root/LICENSE" || pause_for_menu ;;
      2)
        REMOTE_DEV_NOTICE_ROOT="$notice_root" remote-dev-notices --inventory-json \
          | jq -r '.components[] | "\(.name) — \(.version)\nLicense: \(.license)\nSource: \(.source)\n" + ([.notices[]?.reviewed_from // empty] | unique | join("\n")) + "\n"' \
          | license_pager || pause_for_menu
        ;;
      3)
        REMOTE_DEV_NOTICE_ROOT="$notice_root" remote-dev-notices --list \
          | grep -E '^/usr/share/doc/remote-dev/third_party/(components|runtime)/' \
          | select_license_file || pause_for_menu
        ;;
      4)
        {
          find -L /usr/share/doc -mindepth 2 -maxdepth 2 -name copyright -type f
          find -L /usr/share/common-licenses -maxdepth 1 -type f
        } | LC_ALL=C sort | select_license_file || pause_for_menu
        ;;
      5) license_pager -- "$notice_root/third_party/optional-agents.md" || pause_for_menu ;;
      6) license_pager -- "$notice_root/third_party/README.md" || pause_for_menu ;;
      0) return 0 ;;
      *) sleep 1 ;;
    esac
  done
}

print_shared_agent_menu_tail() {
  # #351 explicitly migrates the former 12-slot contract to 1-9 + 0 Exit.
  cat <<'MENU'
6) MCP integrations...
7) Sign in to GitHub CLI
8) Run diagnostics
9) Open container shell
L) About & licenses...
0) Exit this tmux session
MENU
}

is_shared_agent_menu_choice() {
  case "$1" in
    3|6|7|8|9|l|L|0) return 0 ;;
    *) return 1 ;;
  esac
}

handle_shared_agent_menu_choice() {
  local choice="$1"
  case "$choice" in
    3) show_projects_menu ;;
    6) show_mcp_integrations_menu ;;
    7) if run_github_login; then :; fi ;;
    8) run_diagnostics ;;
    9) if run_interactive_and_harden "Container shell" bash --login; then :; fi ;;
    l|L) show_license_menu ;;
    0) exit 0 ;;
    *) return 1 ;;
  esac
}


show_antigravity_context7_menu() {
  local output="" state="" choice=""
  local manager=/usr/local/bin/remote-dev-context7-antigravity
  while true; do
    output="$("$manager" status --menu 2>&1)" || :
    state="$(context7_menu_state "$manager")"
    clear
    cat <<MENU
Remote Dev — Antigravity — Context7
${output}
==================================
Context7 is a hosted Upstash MCP service.
Antigravity handles OAuth itself; Remote Dev does not read its token store.
MENU
    print_context7_menu_options
    read -r -p "> " choice || return 0
    case "$choice" in
      1)
        run_context7_offline_diagnosis "$manager" "OAuth status: check in a running Antigravity session via /mcp. A stored token alone is not proof of login."
        ;;
      2)
        run_confirmed_context7_test "Antigravity Context7 MCP tool test" "$manager"
        ;;
      3)
        context7_menu_message "Start Antigravity normally, enter /mcp, select context7, then Authenticate. Confirm [Authed] in /mcp and call a real documentation tool. Logging out or revoking provider authorization is separate from removing the MCP entry."
        ;;
      4)
        case "$state" in
          absent|repairable)
            run_context7_diagnostic_command "Context7 recovery plan" "$manager" plan
            if [[ "$state" == repairable ]]; then
              run_confirmed_context7_change REINSTALL "selective repair" "$manager" reinstall --expect-repairable
            else
              run_confirmed_context7_install "Antigravity Context7 installation" "$manager" reinstall --yes --expect-absent
            fi
            ;;
          healthy)
            context7_menu_message "Context7 registration is already current; no reinstall is needed and OAuth state is preserved."
            ;;
          *)
            run_context7_diagnostic_command "Context7 recovery plan" "$manager" plan
            context7_menu_message "Context7 repair blocked: configuration is unsafe or user-managed. No entries changed."
            ;;
        esac
        ;;
      5)
        if [[ "$state" == healthy ]]; then
          run_confirmed_context7_change REMOVE "removal" "$manager" remove
        else
          context7_menu_message "Only an exact Remote Dev-managed registration can be removed safely. OAuth session is not revoked."
        fi
        ;;
      0)
        return 0
        ;;
      *)
        sleep 1
        ;;
    esac
  done
}

run_browser_action() {
  local arch
  arch="$(/usr/bin/dpkg --print-architecture)" || return 1
  /usr/bin/env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME=/ \
    REMOTE_DEV_ROLE="$role" PLAYWRIGHT_BROWSERS_PATH=/opt/remote-dev/playwright-browsers \
    /usr/local/lib/remote-dev/python -I -B \
    /usr/local/bin/install-verified-playwright-browser --arch "$arch" "$@"
}

show_browser_menu() {
  local choice=""
  while true; do
    clear
    cat <<MENU
Remote Dev — ${role} — Playwright / Chromium
===========================================
1) Verify current browser (offline)
2) Install reviewed browser into dedicated storage
3) Show bundle and installed browser (offline)
0) Back

Installation is explicit; no download occurs at agent startup.
Only the version reviewed for this image may be installed.
A dedicated root-owned browser mount is required for installation.
MENU
    read -r -p "> " choice || return 0
    case "$choice" in
      1)
        if run_interactive_and_harden_to "Press Enter to return to the browser menu..." \
          "Chromium integrity" run_browser_action --verify; then :; fi
        ;;
      2)
        if menu_confirm_yes_no "Download the reviewed Chromium directly from the vendor?"; then
          if run_interactive_and_harden_to "Press Enter to return to the browser menu..." \
            "Chromium installation" run_browser_action --install-external; then :; fi
        else
          echo 'Chromium installation cancelled; no download requested.'
          pause_for_menu "Press Enter to return to the browser menu..."
        fi
        ;;
      3)
        if run_interactive_and_harden_to "Press Enter to return to the browser menu..." \
          "Chromium status" run_browser_action --status; then :; fi
        ;;
      0) return 0 ;;
      *)
        sleep 1
        ;;
    esac
  done
}

show_mcp_integrations_menu() {
  local choice=""
  while true; do
    clear
    cat <<MENU
Remote Dev — ${role} — MCP integrations
========================================
1) Context7...
2) Playwright / Chromium...
0) Back

Other MCP registrations (including OpenAI Developer Docs, where configured)
remain independent and are not changed here.
Use the agent's native MCP commands to inspect individual registrations.
MENU
    read -r -p "> " choice || return 0
    case "$choice" in
      1)
        case "$role" in
          codex) show_context7_menu ;;
          antigravity) show_antigravity_context7_menu ;;
          *)
            echo "ERROR: unsupported MCP integrations role: $role" >&2
            return 2
            ;;
        esac
        ;;
      2) show_browser_menu ;;
      0)
        return 0
        ;;
      *)
        sleep 1
        ;;
    esac
  done
}

agent_menu_role_name() {
  case "$role" in
    codex) printf 'Codex\n' ;;
    antigravity) printf 'Antigravity\n' ;;
    *)
      echo "ERROR: unsupported agent menu role: $role" >&2
      return 2
      ;;
  esac
}

configure_agent_main_menu() {
  local role_name="$1"
  main_version_summary="$version_summary"
  main_runtime_summary="" main_integration_summary="" main_policy_summary=""
  main_next_summary="" main_resume_label=""
  # Provider-specific status and approval parsing never has a generic default.
  # Keep policy refresh outside conditional commands for fail-closed errexit.
  case "$role" in
    codex)
      refresh_codex_policy
      main_runtime_summary="$(codex_runtime_status_summary)"
      main_integration_summary="$(context7_status_summary)"
      main_policy_summary="$policy_summary"
      main_next_summary="$(next_codex_mode_summary)"
      main_resume_label="Resume session (current project)"
      ;;
    antigravity)
      refresh_antigravity_policy
      main_version_summary="$(sed '/^Codex:/d' <<<"$version_summary")"
      main_runtime_summary="$(antigravity_status_summary)"
      main_policy_summary="$(antigravity_policy_menu_summary)"
      main_next_summary="$(next_antigravity_mode_summary)"
      main_resume_label="Continue latest session (current project)"
      ;;
    *)
      echo "ERROR: no main-menu adapter for $role_name" >&2
      return 2
      ;;
  esac
  refresh_project_selection
  main_project_summary="$(project_status_summary)"
}

print_agent_main_menu() {
  local role_name="$1"
  clear
  cat <<MENU
Remote Dev — ${role_name}
${main_version_summary}
${main_runtime_summary}
${main_integration_summary}
${main_policy_summary}
${main_next_summary}
${main_project_summary}
========================
1) Start ${role_name}
2) ${main_resume_label}
3) Projects...
4) Approval settings...
5) Manage ${role_name}...
MENU
  print_shared_agent_menu_tail
}

dispatch_agent_main_choice() {
  # Shared presentation, provider-specific execution; no Codex/AGY fallback.
  case "$role:$1" in
    codex:1)
      if run_codex_action "Codex"; then :; fi
      ;;
    codex:2)
      if run_codex_action "Codex resume" resume; then :; fi
      ;;
    codex:4)
      if choose_next_codex_mode; then :; fi
      ;;
    codex:5)
      show_agent_manage_menu
      ;;
    antigravity:1)
      if run_antigravity_action "Antigravity"; then :; fi
      ;;
    antigravity:2)
      if run_antigravity_action "Antigravity continue" --continue; then :; fi
      ;;
    antigravity:4)
      show_antigravity_approval_menu
      ;;
    antigravity:5)
      show_agent_manage_menu
      ;;
    *)
      echo "ERROR: unsupported main-menu action for role $role" >&2
      return 2
      ;;
  esac
}

show_agent_menu() {
  local role_name
  role_name="$(agent_menu_role_name)" || return $?
  local main_version_summary="" main_runtime_summary="" main_integration_summary=""
  local main_policy_summary="" main_next_summary="" main_resume_label="" main_project_summary=""
  local choice=""
  while true; do
    configure_agent_main_menu "$role_name"
    print_agent_main_menu "$role_name"
    read -r -p "> " choice || return 0
    if is_shared_agent_menu_choice "$choice"; then
      # Do not wrap the shared action in a conditional: preserve errexit.
      handle_shared_agent_menu_choice "$choice"
      continue
    fi
    case "$choice" in
      1|2|4|5) dispatch_agent_main_choice "$choice" ;;
      *) sleep 1 ;;
    esac
  done
}

show_shell_menu() {
  local choice=""
  while true; do
    clear
    cat <<MENU
Remote Dev — Shell
${version_summary}
==================
1) Open container shell
2) Sign in to GitHub CLI
3) Run diagnostics
L) About & licenses...
0) Exit this tmux session
MENU
    read -r -p "> " choice || return 0
    case "$choice" in
      1)
        if run_interactive_and_harden "Container shell" bash --login; then :; fi
        ;;
      2)
        if run_github_login; then :; fi
        ;;
      3)
        run_diagnostics
        ;;
      l|L) show_license_menu ;;
      0|4)
        # Historical 4 remains accepted, but 0 is shown like all other menus.
        exit 0
        ;;
      *)
        sleep 1
        ;;
    esac
  done
}

case "$role" in
  codex|antigravity) show_agent_menu ;;
  shell) show_shell_menu ;;
  *)
    echo "ERROR: internal unsupported menu role: $role" >&2
    exit 2
    ;;
esac
