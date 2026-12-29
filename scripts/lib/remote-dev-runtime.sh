#!/usr/bin/env bash

if [[ -n "${REMOTE_DEV_RUNTIME_LIB_LOADED:-}" ]]; then
  return 0
fi
REMOTE_DEV_RUNTIME_LIB_LOADED=1

remote_dev_runtime_error() {
  printf 'ERROR: %s\n' "$*" >&2
}

remote_dev_validate_workspace_root() {
  local workspace="$1"
  local current=""
  local previous=""

  if [[ -z "$workspace" || "$workspace" != /* || "$workspace" == //* \
     || "$workspace" == *'//'* \
     || ( "$workspace" != / && "$workspace" == */ ) \
     || "$workspace" == *[[:cntrl:]]* \
     || "$workspace" == *'/../'* || "$workspace" == */.. \
     || "$workspace" == *'/./'* || "$workspace" == */. ]]; then
    remote_dev_runtime_error "WORKSPACE must be a safe absolute path"
    return 2
  fi

  case "$workspace" in
    /|/root|/home|/opt|/usr|/usr/local|/etc|/var|/tmp)
      remote_dev_runtime_error "WORKSPACE is too broad: $workspace"
      return 2
      ;;
  esac

  if [[ ! -d "$workspace" ]]; then
    remote_dev_runtime_error "WORKSPACE does not exist: $workspace"
    return 2
  fi

  current="$workspace"
  while [[ "$current" != / && "$current" != "$previous" ]]; do
    if [[ -L "$current" ]]; then
      remote_dev_runtime_error "WORKSPACE contains a symlinked path component: $current"
      return 2
    fi
    previous="$current"
    current="$(dirname "$current")"
  done

  printf '%s\n' "$workspace"
}

remote_dev_workspace_root() {
  remote_dev_validate_workspace_root "${WORKSPACE:-/workspace}"
}

# /workspace is a collection boundary, never a normal Git repository. Keep
# this assertion separate from remote_dev_validate_workspace_root(): the web
# terminal and login shell must remain available when an operator needs to
# recover a contaminated collection.
remote_dev_assert_project_collection() {
  local workspace="$1"
  local bare_probe=""
  local bare_status=0
  local bare_last_line=""
  local bare_previous_line=""
  local mount_failure_prefix='fatal: not a git repository (or any parent up to mount point '
  local top=""
  local physical_top=""

  workspace="$(remote_dev_validate_workspace_root "$workspace")" || return $?

  if [[ -e "$workspace/.git" || -L "$workspace/.git" ]]; then
    remote_dev_runtime_error \
      "CRITICAL: project collection root contains .git: $workspace; agent project actions are blocked"
    return 2
  fi

  if ! command -v git >/dev/null 2>&1; then
    remote_dev_runtime_error "Git is unavailable; project collection safety cannot be verified"
    return 1
  fi

  # Clear only repository-routing variables for this read-only inspection.
  # Authentication/configuration variables are intentionally preserved, but an
  # unexpected Git/configuration failure is safety-ambiguous and must block.
  bare_probe="$(
    env -u GIT_DIR -u GIT_WORK_TREE -u GIT_COMMON_DIR -u GIT_OBJECT_DIRECTORY \
      LC_ALL=C GIT_CEILING_DIRECTORIES="$workspace" \
      git -C "$workspace" rev-parse --is-bare-repository 2>&1
  )" || bare_status=$?
  bare_last_line="${bare_probe##*$'\n'}"
  if [[ "$bare_probe" == *$'\n'* ]]; then
    bare_previous_line="${bare_probe%$'\n'*}"
    bare_previous_line="${bare_previous_line##*$'\n'}"
  fi

  if (( bare_status == 0 )); then
    case "$bare_last_line" in
      true)
        remote_dev_runtime_error \
          "CRITICAL: project collection root is a bare Git repository: $workspace; agent project actions are blocked"
        return 2
        ;;
      false)
        # `false` can mean an ordinary repository above the collection (which
        # is allowed because child launches are bounded by the ceiling), or a
        # non-bare worktree rooted at the collection itself. Distinguish them.
        top="$(
          env -u GIT_DIR -u GIT_WORK_TREE -u GIT_COMMON_DIR -u GIT_OBJECT_DIRECTORY \
            LC_ALL=C GIT_CEILING_DIRECTORIES="$workspace" \
            git -C "$workspace" rev-parse --show-toplevel 2>/dev/null
        )" || {
          remote_dev_runtime_error \
            "project collection Git state is ambiguous; agent project actions are blocked"
          return 2
        }
        physical_top="$(cd -P -- "$top" 2>/dev/null && pwd -P)" || {
          remote_dev_runtime_error \
            "project collection Git worktree root is unavailable; agent project actions are blocked"
          return 2
        }
        if [[ "$physical_top" == "$workspace" ]]; then
          remote_dev_runtime_error \
            "CRITICAL: project collection root is a Git worktree: $workspace; agent project actions are blocked"
          return 2
        fi
        ;;
      *)
        remote_dev_runtime_error \
          "project collection Git state is ambiguous; agent project actions are blocked"
        return 2
        ;;
    esac
  else
    # A clean collection is expected to fail Git discovery. A bind-mounted
    # collection can report the same no-repository result as a two-line
    # mount-boundary fatal. Accept only those canonical C-locale forms; any
    # other failure (for example malformed Git configuration) remains blocked.
    if [[ "$bare_last_line" == 'fatal: not a git repository (or any of the parent directories): .git' ]]; then
      :
    elif [[ "$bare_last_line" == 'Stopping at filesystem boundary (GIT_DISCOVERY_ACROSS_FILESYSTEM not set).' \
         && "$bare_previous_line" == "$mount_failure_prefix"* \
         && "$bare_previous_line" == *')' ]]; then
      :
    else
      remote_dev_runtime_error \
        "project collection Git state is ambiguous; agent project actions are blocked"
      return 2
    fi
  fi

  printf '%s\n' "$workspace"
}

remote_dev_prepare_project_git_boundary() {
  local workspace="$1"
  local variable=""

  workspace="$(remote_dev_assert_project_collection "$workspace")" || return $?

  if [[ "$workspace" == *:* ]]; then
    remote_dev_runtime_error \
      "WORKSPACE cannot contain ':' for managed agent execution because Git ceiling entries are colon-separated"
    return 2
  fi

  for variable in GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY; do
    if [[ -v "$variable" ]]; then
      remote_dev_runtime_error \
        "inherited $variable would alter the selected-project Git boundary"
      return 2
    fi
  done

  export GIT_CEILING_DIRECTORIES="$workspace"
}

remote_dev_recover_safe_cwd() {
  if ! builtin cd -P -- /; then
    remote_dev_runtime_error "unable to recover a safe current directory"
    return 1
  fi
}

remote_dev_prepare_development_environment() {
  local role="$1"
  local workspace="$2"
  local scratch_root=""
  local -r preparer=/usr/local/bin/remote-dev-prepare-development-scratch

  case "$role" in
    codex|antigravity) ;;
    *)
      remote_dev_runtime_error "development scratch is unavailable for REMOTE_DEV_ROLE=$role"
      return 2
      ;;
  esac

  workspace="$(remote_dev_validate_workspace_root "$workspace")" || return $?
  if [[ ! -x "$preparer" || -L "$preparer" ]]; then
    remote_dev_runtime_error "development scratch preparer is unavailable: $preparer"
    return 1
  fi
  "$preparer" "$workspace" || return $?

  scratch_root="$workspace/.remote-dev-tmp"
  export TMPDIR="$scratch_root/tmp"
  export TMP="$scratch_root/tmp"
  export TEMP="$scratch_root/tmp"
  export UV_CACHE_DIR="$scratch_root/uv-cache"
  export UV_TOOL_DIR="$scratch_root/uv-tools"
  export NPM_CONFIG_CACHE="$scratch_root/npm-cache"
  export PIP_CACHE_DIR="$scratch_root/pip-cache"
  export PRE_COMMIT_HOME="$scratch_root/pre-commit-cache"
}

remote_dev_validate_project_name() {
  local name="$1"

  if (( ${#name} == 0 || ${#name} > 128 )) \
     || [[ ! "$name" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
    remote_dev_runtime_error \
      "invalid project name: use 1-128 ASCII letters/digits plus '.', '_' or '-', starting with a letter or digit"
    return 2
  fi

  printf '%s\n' "$name"
}

remote_dev_project_path() {
  local workspace="$1"
  local name="$2"
  local project=""

  workspace="$(remote_dev_validate_workspace_root "$workspace")" || return $?
  remote_dev_validate_project_name "$name" >/dev/null || return $?
  project="$workspace/$name"

  if [[ ! -d "$project" ]]; then
    remote_dev_runtime_error "project does not exist: $name"
    return 2
  fi
  if [[ -L "$project" ]]; then
    remote_dev_runtime_error "project must not be a symlink: $name"
    return 2
  fi

  printf '%s\n' "$project"
}

remote_dev_assert_safe_project_git_entry() {
  local project="$1"
  local git_entry="$project/.git"

  # A regular .git file is required for legitimate linked worktrees/submodules,
  # and a directory is the normal repository form. Symlinks and special entries
  # are never needed here and can redirect Git or make repository probing block.
  if [[ -L "$git_entry" ]]; then
    remote_dev_runtime_error "selected project .git must not be a symlink; agent launch is blocked"
    return 2
  fi
  if [[ -e "$git_entry" && ! -d "$git_entry" && ! -f "$git_entry" ]]; then
    remote_dev_runtime_error "selected project .git must be a regular file or directory; agent launch is blocked"
    return 2
  fi
}

remote_dev_assert_project_git_boundary() {
  local workspace="$1"
  local project="$2"
  local name=""
  local expected=""
  local physical_project=""
  local inside_state=""
  local bare_state=""
  local top=""
  local physical_top=""

  workspace="$(remote_dev_validate_workspace_root "$workspace")" || return $?
  name="${project##*/}"
  expected="$(remote_dev_project_path "$workspace" "$name")" || return $?
  if [[ "$project" != "$expected" ]]; then
    remote_dev_runtime_error "selected project is not an exact direct child of the collection"
    return 2
  fi
  physical_project="$(cd -P -- "$project" 2>/dev/null && pwd -P)" || {
    remote_dev_runtime_error "project path changed during Git-boundary validation: $project"
    return 2
  }
  if [[ "$physical_project" != "$project" ]]; then
    remote_dev_runtime_error "selected project physical path does not match its collection path"
    return 2
  fi
  remote_dev_assert_safe_project_git_entry "$project" || return $?

  if inside_state="$(
    env -u GIT_DIR -u GIT_WORK_TREE -u GIT_COMMON_DIR -u GIT_OBJECT_DIRECTORY \
      GIT_CEILING_DIRECTORIES="$workspace" \
      git -C "$project" rev-parse --is-inside-work-tree 2>/dev/null
  )"; then
    case "$inside_state" in
      true)
        top="$(
          env -u GIT_DIR -u GIT_WORK_TREE -u GIT_COMMON_DIR -u GIT_OBJECT_DIRECTORY \
            GIT_CEILING_DIRECTORIES="$workspace" \
            git -C "$project" rev-parse --show-toplevel 2>/dev/null
        )" || {
          remote_dev_runtime_error "unable to resolve the selected project's Git worktree root"
          return 2
        }
        physical_top="$(cd -P -- "$top" 2>/dev/null && pwd -P)" || {
          remote_dev_runtime_error "selected project's Git worktree root is unavailable"
          return 2
        }
        if [[ "$physical_top" != "$physical_project" ]]; then
          remote_dev_runtime_error \
            "selected project resolves to a different Git worktree root; agent launch is blocked"
          return 2
        fi
        ;;
      false)
        bare_state="$(
          env -u GIT_DIR -u GIT_WORK_TREE -u GIT_COMMON_DIR -u GIT_OBJECT_DIRECTORY \
            GIT_CEILING_DIRECTORIES="$workspace" \
            git -C "$project" rev-parse --is-bare-repository 2>/dev/null
        )" || {
          remote_dev_runtime_error "selected project Git state is ambiguous; agent launch is blocked"
          return 2
        }
        if [[ "$bare_state" != true ]]; then
          remote_dev_runtime_error "selected project Git state is ambiguous; agent launch is blocked"
          return 2
        fi
        ;;
      *)
        remote_dev_runtime_error "selected project Git state is ambiguous; agent launch is blocked"
        return 2
        ;;
    esac
    # Recheck the entry type after Git has inspected it so a concurrent
    # directory-to-symlink/special swap cannot be accepted by the preflight.
    remote_dev_assert_safe_project_git_entry "$project" || return $?
    return 0
  fi

  # Recheck before classifying a failed probe. A newly-created/non-Git project
  # is valid, but malformed or concurrently-created Git metadata is not.
  remote_dev_assert_safe_project_git_entry "$project" || return $?
  if [[ -e "$project/.git" || -L "$project/.git" ]]; then
    remote_dev_runtime_error "selected project contains invalid Git metadata; agent launch is blocked"
    return 2
  fi

  # A newly-created/non-Git project is valid. With the ceiling active, Git
  # commands inside it fail as non-repository instead of inheriting the parent.
  return 0
}

remote_dev_enter_project() {
  local workspace="$1"
  local project="$2"
  local name=""
  local expected=""
  local before_identity=""
  local entered_identity=""
  local current_path_identity=""

  remote_dev_prepare_project_git_boundary "$workspace" || return $?
  workspace="$(remote_dev_validate_workspace_root "$workspace")" || return $?
  name="${project##*/}"
  expected="$(remote_dev_project_path "$workspace" "$name")" || return $?
  if [[ "$project" != "$expected" ]]; then
    remote_dev_runtime_error "selected project is not an exact direct child of the collection"
    return 2
  fi

  before_identity="$(stat -Lc '%d:%i' -- "$project" 2>/dev/null)" || {
    remote_dev_runtime_error "project path changed during launch: $project"
    return 2
  }
  if ! builtin cd -P -- "$project" || [[ "$PWD" != "$project" ]]; then
    remote_dev_runtime_error "project path changed during launch: $project"
    remote_dev_recover_safe_cwd >/dev/null 2>&1 || true
    return 2
  fi
  entered_identity="$(stat -Lc '%d:%i' -- . 2>/dev/null)" || {
    remote_dev_runtime_error "project path changed during launch: $project"
    remote_dev_recover_safe_cwd >/dev/null 2>&1 || true
    return 2
  }
  current_path_identity="$(stat -Lc '%d:%i' -- "$project" 2>/dev/null)" || {
    remote_dev_runtime_error "project path changed during launch: $project"
    remote_dev_recover_safe_cwd >/dev/null 2>&1 || true
    return 2
  }
  if [[ "$entered_identity" != "$before_identity" || "$current_path_identity" != "$before_identity" ]]; then
    remote_dev_runtime_error "project path changed during launch: $project"
    remote_dev_recover_safe_cwd >/dev/null 2>&1 || true
    return 2
  fi
  if ! remote_dev_assert_project_git_boundary "$workspace" "$project"; then
    remote_dev_recover_safe_cwd >/dev/null 2>&1 || true
    return 2
  fi
}

remote_dev_list_projects() (
  set -o pipefail
  local workspace="$1"
  local path=""
  local name=""

  workspace="$(remote_dev_assert_project_collection "$workspace")" || return $?

  # Only disk usage needs proof that enumeration succeeded. Preserve the menu's
  # existing named creation path when the workspace is searchable but unlistable.
  if [[ -n "${2:-}" ]]; then
    if [[ ! "$2" =~ ^/proc/self/fd/[0-9]+/\.$ || ! "$workspace" -ef "$2" ]]; then
      remote_dev_runtime_error "Project collection descriptor does not match the validated workspace."
      return 2
    fi
    find -P "$2" -mindepth 1 -maxdepth 1 -type d -print0
  else
    for path in "$workspace"/*; do
      [[ -d "$path" && ! -L "$path" ]] || continue
      printf '%s\0' "$path"
    done
  fi | while IFS= read -r -d '' path; do
    name="${path##*/}"
    remote_dev_validate_project_name "$name" >/dev/null 2>&1 || continue
    printf '%s\n' "$name"
  done | LC_ALL=C sort
)

remote_dev_resolve_project() {
  local workspace="$1"
  local selector="${2:-${REMOTE_DEV_PROJECT:-}}"
  local listing=""
  local -a projects=()

  workspace="$(remote_dev_assert_project_collection "$workspace")" || return $?

  if [[ -n "$selector" ]]; then
    remote_dev_project_path "$workspace" "$selector"
    return $?
  fi

  listing="$(remote_dev_list_projects "$workspace")" || return $?
  if [[ -n "$listing" ]]; then
    mapfile -t projects <<<"$listing"
  fi
  case "${#projects[@]}" in
    0)
      remote_dev_runtime_error \
        "no project directories found under $workspace; create a project before starting an agent"
      return 2
      ;;
    1)
      remote_dev_project_path "$workspace" "${projects[0]}"
      ;;
    *)
      remote_dev_runtime_error \
        "multiple projects found under $workspace; select one in the Projects menu or set REMOTE_DEV_PROJECT to one project name"
      return 2
      ;;
  esac
}

remote_dev_create_project() {
  local workspace="$1"
  local name="$2"
  local project=""

  workspace="$(remote_dev_assert_project_collection "$workspace")" || return $?
  remote_dev_validate_project_name "$name" >/dev/null || return $?
  project="$workspace/$name"

  if [[ -e "$project" || -L "$project" ]]; then
    remote_dev_runtime_error "project path already exists: $name"
    return 2
  fi

  if ! mkdir -- "$project"; then
    remote_dev_runtime_error "failed to create project: $name"
    return 1
  fi

  printf '%s\n' "$project"
}


# Inspect the service's mount namespace before any recursive deletion.
# --one-file-system is insufficient for same-device bind mounts.
# Optional mountinfo path is for synthetic tests only; Delete always reads /proc.
remote_dev_assert_no_project_mounts() {
  local project="$1"
  local mountinfo="${2:-/proc/self/mountinfo}"
  local record="" target="" mountinfo_content="" left="" right=""
  local -a columns=() trailing=()
  local count=0

  if [[ ! -f "$mountinfo" || ! -r "$mountinfo" ]]; then
    remote_dev_runtime_error "mount information is unavailable; project deletion blocked"
    return 2
  fi

  # Check the complete read. Preserve the final newline with a sentinel:
  # command substitution otherwise strips it and hides a truncated last record.
  mountinfo_content="$(LC_ALL=C /bin/cat -- "$mountinfo" 2>/dev/null && printf '.')" || {
    remote_dev_runtime_error "unable to read complete mount information; project deletion blocked"
    return 2
  }
  if [[ "$mountinfo_content" == . ]]; then
    remote_dev_runtime_error "empty mount information; project deletion blocked"
    return 2
  fi
  if [[ "$mountinfo_content" != *$'\n.' ]]; then
    remote_dev_runtime_error "malformed mount information; project deletion blocked (missing final newline)"
    return 2
  fi
  mountinfo_content="${mountinfo_content%$'\n.'}"

  while IFS= read -r record; do
    ((count+=1))
    if [[ "$record" != *' - '* ]]; then
      remote_dev_runtime_error "malformed mount information; project deletion blocked (separator at record $count)"
      return 2
    fi
    # The six fixed prefix fields precede zero or more optional fields. The
    # separator must be followed by exactly three fields; unknown optional
    # fields are allowed by the kernel mountinfo ABI.
    left="${record%% - *}"
    right="${record#* - }"
    IFS=" " read -r -a columns <<<"$left"
    IFS=" " read -r -a trailing <<<"$right"
    if (( ${#columns[@]} < 6 || ${#trailing[@]} != 3 )) \
        || [[ ! "${columns[0]}" =~ ^[0-9]+$ \
           || ! "${columns[1]}" =~ ^[0-9]+$ \
           || ! "${columns[2]}" =~ ^[0-9]+:[0-9]+$ \
           || "${columns[4]}" != /* ]]; then
      remote_dev_runtime_error "malformed mount information; project deletion blocked (fields at record $count)"
      return 2
    fi
    # nsfs exposes namespace handles as net:[inode], mnt:[inode], etc.
    # These are valid mount roots, not absolute paths. The fifth field is
    # still an absolute mountpoint and is checked for every filesystem.
    if [[ "${columns[3]}" != /* ]] \
        && ! [[ "${trailing[0]}" == nsfs && "${columns[3]}" =~ ^[a-zA-Z0-9_]+:\[[0-9]+\]$ ]]; then
      remote_dev_runtime_error "malformed mount information; project deletion blocked (root at record $count)"
      return 2
    fi

    # Decode only the four kernel-defined escapes, consuming exactly 3 octal
    # digits. printf %b could swallow following digits (e.g. \0407).
    target="${columns[4]}"
    target="${target//\\040/ }"
    target="${target//\\011/$'\t'}"
    target="${target//\\012/$'\n'}"
    target="${target//\\134/\\}"
    # Inventory permits its own workspace bind, but no mounts below it.
    # Delete always includes the project root in this check.
    if [[ "$target" == "$project/"* || ( "$target" == "$project" && "${3:-}" != --descendants-only ) ]]; then
      remote_dev_runtime_error "project contains mountpoint; deletion blocked: $target"
      return 2
    fi
  done <<< "$mountinfo_content"

  if (( count == 0 )); then
    remote_dev_runtime_error "empty mount information; project deletion blocked"
    return 2
  fi
}

# Explicit, read-only inventory. Use one du invocation so shared hardlinks
# are counted once across the measured projects, not once per project.
remote_dev_project_disk_usage() (
  local workspace="$1" mountinfo="${2:-/proc/self/mountinfo}"
  local listing="" name="" project="" identity="" report="" status=0
  local bytes="" path="" total="" available="" sorted="" human=""
  local workspace_fd project_fd workspace_ref handle workspace_identity
  local descriptor_limit
  local -a projects=() paths=() skipped=() rows=() open_descriptors=()
  local -A identities=() sizes=() project_paths=()

  workspace="$(remote_dev_validate_workspace_root "$workspace")" || return $?
  # The subshell owns the descriptors, including on cancellation. Follow
  # their procfs links as intermediate components only, never project links.
  workspace_identity="$(stat -c '%d:%i' -- "$workspace")" || return 1
  exec {workspace_fd}< "$workspace/." || return 1
  workspace_ref="/proc/self/fd/$workspace_fd/."
  if [[ "$(stat -Lc '%d:%i' -- "$workspace_ref")" != "$workspace_identity" ]]; then
    remote_dev_runtime_error "Project collection changed while opening it; disk usage is incomplete."
    return 1
  fi
  listing="$(remote_dev_list_projects "$workspace" "$workspace_ref")" || return $?
  if [[ "$(stat -c '%d:%i' -- "$workspace")" != "$workspace_identity" ]]; then
    remote_dev_runtime_error "Project collection changed during enumeration; disk usage is incomplete."
    return 1
  fi
  if [[ -n "$listing" ]]; then
    mapfile -t projects <<<"$listing"
  fi

  # Reserve room for Bash, the measurement pipeline and directory traversal.
  # Respect the inherited limit and keep the error at collection level.
  descriptor_limit="$(ulimit -Sn)" || return 1
  open_descriptors=(/proc/self/fd/[0-9]*)
  if (( ${#projects[@]} > 0 )) && [[ "$descriptor_limit" != unlimited ]] \
      && (( ${#projects[@]} + ${#open_descriptors[@]} + 12 > descriptor_limit )); then
    remote_dev_runtime_error "Open descriptor limit is too low for this collection; disk usage is incomplete."
    return 1
  fi

  printf 'Checking boundaries for %d project(s)...\n' "${#projects[@]}"
  # A movable directory can carry a same-device mount between projects.
  # Do not traverse any project if the workspace has nested mounts.
  if ! remote_dev_assert_no_project_mounts "$workspace" "$mountinfo" --descendants-only 2>/dev/null; then
    remote_dev_runtime_error "Cannot exclude a nested mount in the collection; disk usage is incomplete."
    skipped=("${projects[@]}")
    status=1
  fi
  for name in "${projects[@]}"; do
    if (( status != 0 )); then
      break
    fi
    if project="$(remote_dev_project_path "$workspace" "$name" 2>/dev/null)" \
      && identity="$(stat -c '%d:%i' -- "$project" 2>/dev/null)" \
      && remote_dev_assert_no_project_mounts "$project" "$mountinfo" 2>/dev/null \
      && exec {project_fd}< "$workspace_ref/$name/."; then
      if [[ -d "$project" && ! -L "$project" ]] \
        && [[ "$(stat -Lc '%d:%i' -- "/proc/self/fd/$project_fd/." 2>/dev/null)" == "$identity" ]] \
        && [[ "$(stat -c '%d:%i' -- "$project" 2>/dev/null)" == "$identity" ]]; then
        handle="/proc/self/fd/$project_fd/."
        paths+=("$handle")
        project_paths["$handle"]="$project"
        identities["$handle"]="$identity"
      else
        exec {project_fd}<&-
        skipped+=("$name")
      fi
    else
      skipped+=("$name")
    fi
  done

  if (( ${#paths[@]} > 0 )); then
    printf 'Measuring %d project(s); large projects can take time. Ctrl+C to cancel.\n' "${#paths[@]}"
    # -P ignores symlinks in each tree, -x excludes other filesystems. The mountinfo
    # guard also rejects same-device binds; concurrent host remounts cannot
    # be made atomic by this shell helper.
    report="$(printf '%s\0' "${paths[@]}" | LC_ALL=C du -s -B1 -P -x --total --files0-from=- 2>/dev/null)" || status=$?
    if (( status == 130 )); then
      return 130
    fi
    if (( status == 0 )); then
      remote_dev_assert_no_project_mounts "$workspace" "$mountinfo" --descendants-only 2>/dev/null || status=1
      for handle in "${paths[@]}"; do
        project="${project_paths[$handle]}"
        if [[ ! -d "$project" || -L "$project" ]] \
          || [[ "$(stat -c '%d:%i' -- "$project" 2>/dev/null)" != "${identities[$handle]}" ]] \
          || ! remote_dev_assert_no_project_mounts "$project" "$mountinfo" 2>/dev/null; then
          status=1
          break
        fi
      done
    fi
    if (( status == 0 )); then
      # Match only the expected descriptors, then use the validated project names.
      # Never present a partially read or malformed report as a complete one.
      while IFS=$'\t' read -r bytes path; do
        if [[ ! "$bytes" =~ ^[0-9]+$ ]]; then
          status=1
          break
        elif [[ "$path" == total && -z "$total" ]]; then
          total="$bytes"
        elif [[ "$path" =~ ^/proc/self/fd/[0-9]+/\.$ && -n "${project_paths[$path]:-}" ]]; then
          project="${project_paths[$path]}"
          if [[ -n "${sizes[$project]:-}" ]]; then
            status=1
            break
          fi
          sizes["$project"]="$bytes"
        else
          status=1
          break
        fi
      done <<<"$report"
      if [[ -z "$total" ]] || (( ${#sizes[@]} != ${#paths[@]} )); then
        status=1
      fi
    fi
    if (( status != 0 )); then
      echo 'Measurement incomplete: sizes are unknown (read error or project boundary changed).' >&2
      for handle in "${paths[@]}"; do
        project="${project_paths[$handle]}"
        skipped+=("${project##*/}")
      done
      sizes=()
      total=""
    fi
  elif (( status == 0 )); then
    total=0
  fi

  printf '\n%-12s %s\n' 'Disk usage' 'Project'
  for project in "${!sizes[@]}"; do
    rows+=("${sizes[$project]}"$'\t'"${project##*/}")
  done
  if (( ${#rows[@]} > 0 )); then
    sorted="$(printf '%s\n' "${rows[@]}" | LC_ALL=C sort -k1,1nr -k2,2)" || return $?
    while IFS=$'\t' read -r bytes name; do
      human="$(LC_ALL=C numfmt --to=iec-i --suffix=B "$bytes")" || return $?
      printf '%-12s %s\n' "$human" "$name"
    done <<<"$sorted"
  fi
  for name in "${skipped[@]}"; do
    printf '%-12s %s\n' 'Unknown' "$name"
  done
  if (( ${#projects[@]} == 0 && status == 0 )); then
    echo 'No projects available.'
  fi

  if (( ${#skipped[@]} == 0 && status == 0 )); then
    human="$(LC_ALL=C numfmt --to=iec-i --suffix=B "$total")" || return $?
    printf '\nTotal project usage: %s\n' "$human"
  else
    echo 'Total project usage: unknown (incomplete measurement)'
    echo 'Unknown projects were not measured safely or could not be read.'
    status=1
  fi
  if available="$(LC_ALL=C df -B1 --output=avail -- "$workspace_ref" 2>/dev/null)"; then
    available="${available##*$'\n'}"
    available="${available//[[:space:]]/}"
    if [[ "$available" =~ ^[0-9]+$ ]] && human="$(LC_ALL=C numfmt --to=iec-i --suffix=B "$available")"; then
      printf 'Filesystem available: %s\n' "$human"
    else
      echo 'Filesystem available: unknown'
      status=1
    fi
  else
    echo 'Filesystem available: unknown'
    status=1
  fi
  echo 'Allocated bytes in this role workspace; shared hardlinks counted once. Not ZFS physical usage.'
  return "$status"
)

remote_dev_delete_project() {
  local workspace="$1"
  local name="$2"
  local confirmation="$3"
  local project=""

  workspace="$(remote_dev_assert_project_collection "$workspace")" || return $?
  remote_dev_validate_project_name "$name" >/dev/null || return $?

  if [[ "$confirmation" != "$name" ]]; then
    remote_dev_runtime_error "project deletion confirmation did not match the exact project name"
    return 2
  fi

  project="$(remote_dev_project_path "$workspace" "$name")" || return $?
  local before_identity="" after_identity=""
  before_identity="$(stat -c '%d:%i' -- "$project" 2>/dev/null)" || {
    remote_dev_runtime_error "project path changed before deletion: $name"
    return 2
  }
  remote_dev_assert_no_project_mounts "$project" || return $?
  after_identity="$(stat -c '%d:%i' -- "$project" 2>/dev/null)" || {
    remote_dev_runtime_error "project path changed during mount inspection: $name"
    return 2
  }
  if [[ "$before_identity" != "$after_identity" || ! -d "$project" || -L "$project" ]]; then
    remote_dev_runtime_error "project path changed during mount inspection: $name"
    return 2
  fi
  # A separate-device mount change can be caught by rm; same-device bind
  # mounts require mountinfo inspection. Host-side concurrent remounting is
  # still outside the atomicity guarantees of this shell operation.
  local rm_status=0
  rm -rf --one-file-system -- "$project" || rm_status=$?
  if (( rm_status != 0 )); then
    remote_dev_runtime_error "failed to delete project: $name"
    # Preserve the signal outcome for the menu; retain the ordinary failure
    # status used by existing callers.
    if (( rm_status == 130 )); then
      return 130
    fi
    return 1
  fi

  if [[ -e "$project" || -L "$project" ]]; then
    remote_dev_runtime_error "project deletion did not remove the expected path: $name"
    return 1
  fi
}

remote_dev_antigravity_experimental_enabled() {
  [[ "${REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY:-0}" == 1 ]]
}

remote_dev_resolve_role() {
  local role="${REMOTE_DEV_ROLE:-codex}"

  case "$role" in
    launcher|codex|shell)
      printf '%s\n' "$role"
      ;;
    antigravity)
      if ! remote_dev_antigravity_experimental_enabled; then
        remote_dev_runtime_error "REMOTE_DEV_ROLE=antigravity is experimental and blocked pending TrueNAS validation; set REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY=1 only for the controlled validation deployment"
        return 2
      fi
      printf '%s\n' "$role"
      ;;
    claude)
      remote_dev_runtime_error "REMOTE_DEV_ROLE=$role is reserved but not implemented"
      return 2
      ;;
    *)
      remote_dev_runtime_error "unsupported REMOTE_DEV_ROLE=$role (implemented: launcher|codex|shell; experimental gated: antigravity; reserved: claude)"
      return 2
      ;;
  esac
}

remote_dev_browser_action() {
  local arch
  arch="$(/usr/bin/dpkg --print-architecture)" || return 1
  /usr/bin/env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME=/ \
    REMOTE_DEV_ROLE="$REMOTE_DEV_ROLE" PLAYWRIGHT_BROWSERS_PATH=/opt/remote-dev/playwright-browsers \
    /usr/local/lib/remote-dev/python -I -B \
    /usr/local/bin/install-verified-playwright-browser --arch "$arch" "$@"
}

remote_dev_resolve_start_mode() {
  local role="$1"
  local raw_mode=""

  if [[ -n "${REMOTE_DEV_START_MODE:-}" ]]; then
    case "$REMOTE_DEV_START_MODE" in
      menu|agent|shell)
        raw_mode="$REMOTE_DEV_START_MODE"
        ;;
      *)
        remote_dev_runtime_error "unsupported REMOTE_DEV_START_MODE=$REMOTE_DEV_START_MODE (menu|agent|shell)"
        return 2
        ;;
    esac
  else
    case "${START_MODE:-menu}" in
      menu) raw_mode=menu ;;
      codex)
        [[ "$role" == codex ]] || {
          remote_dev_runtime_error "START_MODE=codex requires REMOTE_DEV_ROLE=codex"
          return 2
        }
        raw_mode=agent
        ;;
      antigravity)
        [[ "$role" == antigravity ]] || {
          remote_dev_runtime_error "START_MODE=antigravity requires REMOTE_DEV_ROLE=antigravity"
          return 2
        }
        raw_mode=agent
        ;;
      shell) raw_mode=shell ;;
      *)
        remote_dev_runtime_error "unsupported START_MODE=${START_MODE:-unset} (menu|codex|antigravity|shell)"
        return 2
        ;;
    esac
  fi

  if [[ "$role" == launcher && "$raw_mode" != menu ]]; then
    remote_dev_runtime_error "REMOTE_DEV_ROLE=launcher supports only REMOTE_DEV_START_MODE=menu"
    return 2
  fi
  if [[ "$role" == shell && "$raw_mode" == agent ]]; then
    remote_dev_runtime_error "REMOTE_DEV_START_MODE=agent is not available for REMOTE_DEV_ROLE=shell"
    return 2
  fi

  printf '%s\n' "$raw_mode"
}

remote_dev_default_tmux_session() {
  local role="$1"

  case "$role" in
    codex) printf 'codex\n' ;;
    antigravity) printf 'antigravity\n' ;;
    shell) printf 'remote-dev-shell\n' ;;
    launcher)
      remote_dev_runtime_error "the launcher role does not use tmux"
      return 2
      ;;
    *)
      remote_dev_runtime_error "cannot derive tmux session for unsupported role: $role"
      return 2
      ;;
  esac
}
