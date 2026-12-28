#!/usr/bin/env bash
set -euo pipefail

runtime_lib="${REMOTE_DEV_RUNTIME_LIB:-/usr/local/lib/remote-dev/remote-dev-runtime.sh}"
# shellcheck source=/usr/local/lib/remote-dev/remote-dev-runtime.sh
source "$runtime_lib"

fail() {
  printf 'ERROR: %s\n' "$*" >&2
  exit 1
}

assert_eq() {
  local expected="$1"
  local actual="$2"
  local label="$3"
  [[ "$actual" == "$expected" ]] || fail "$label: expected '$expected', got '$actual'"
}

assert_fails_with() {
  local expected_status="$1"
  local expected_text="$2"
  shift 2
  local output=""
  local status=0

  output="$("$@" 2>&1)" || status=$?
  (( status == expected_status )) || fail "expected status $expected_status, got $status from $*; output: $output"
  [[ "$output" == *"$expected_text"* ]] || fail "expected failure containing '$expected_text', got: $output"
}

root="$(mktemp -d)"
trap 'rm -rf -- "$root"' EXIT

# #371 — project Delete must not cross mountpoints, including same-device binds.
# All direct project deletion tests use a disposable mktemp collection.
delete_workspace="$root/delete-mount/workspace"
mkdir -p "$delete_workspace/alpha" "$delete_workspace/beta"
printf "sibling canary\n" >"$delete_workspace/beta/canary"
printf "remove me\n" >"$delete_workspace/alpha/remove-me"
assert_fails_with 2 "confirmation did not match" remote_dev_delete_project "$delete_workspace" alpha wrong
[[ -f "$delete_workspace/alpha/remove-me" ]] || fail "wrong confirmation modified project"
remote_dev_delete_project "$delete_workspace" alpha alpha
[[ ! -e "$delete_workspace/alpha" ]] || fail "ordinary project Delete did not remove project"
[[ -f "$delete_workspace/beta/canary" ]] || fail "ordinary project Delete damaged sibling"

# Nested symlinks are removed as links, not followed to an outside target.
mkdir -p "$delete_workspace/alpha"
ln -s -- "$delete_workspace/beta" "$delete_workspace/alpha/linked-sibling"
remote_dev_delete_project "$delete_workspace" alpha alpha
[[ -f "$delete_workspace/beta/canary" ]] || fail "nested symlink target was deleted"
ln -s -- "$delete_workspace/beta" "$delete_workspace/alpha"
assert_fails_with 2 "must not be a symlink" remote_dev_delete_project "$delete_workspace" alpha alpha
[[ -f "$delete_workspace/beta/canary" ]] || fail "project-root symlink damaged its target"
rm -- "$delete_workspace/alpha"

# The parser accepts only readable, well-formed, nonempty kernel mountinfo.
# Synthetic mountpoint coverage is always run, even without mount privileges.
mountinfo="$root/synthetic-mountinfo"
mkdir -p "$delete_workspace/alpha"
printf "1 0 0:42 / / rw - tmpfs tmpfs rw\n" >"$mountinfo"
remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
printf "1 0 0:42 / / rw - tmpfs tmpfs rw\n2 1 0:42 / %s rw - tmpfs tmpfs rw\n" \
  "$delete_workspace/alpha/nested" >"$mountinfo"
assert_fails_with 2 "contains mountpoint" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
printf "1 0 0:42 / / rw - tmpfs tmpfs rw\n2 1 0:99 / %s rw - tmpfs tmpfs rw\n" \
  "$delete_workspace/alpha/nested" >"$mountinfo"
assert_fails_with 2 "contains mountpoint" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
printf "1 0 0:42 / / rw - tmpfs tmpfs rw\n2 1 0:42 / %s rw - tmpfs tmpfs rw\n" \
  "$delete_workspace/alpha" >"$mountinfo"
assert_fails_with 2 "contains mountpoint" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
printf "1 0 0:42 / / rw - tmpfs tmpfs rw\n2 1 0:42 / %s rw - tmpfs tmpfs rw\n" \
  "$delete_workspace/alpha-sibling" >"$mountinfo"
remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"

# Escape decoding matters when an ancestor contains spaces.
spaced_project="$root/space dir/workspace/alpha"
mkdir -p "$spaced_project"
escaped_target="$root/space\\040dir/workspace/alpha/nested"
printf "1 0 0:42 / / rw - tmpfs tmpfs rw\n2 1 0:42 / %s rw - tmpfs tmpfs rw\n" \
  "$escaped_target" >"$mountinfo"
assert_fails_with 2 "contains mountpoint" remote_dev_assert_no_project_mounts "$spaced_project" "$mountinfo"

: >"$mountinfo"
assert_fails_with 2 "empty mount information" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
printf "broken record\n" >"$mountinfo"
assert_fails_with 2 "malformed mount information" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
assert_fails_with 2 "mount information is unavailable" \
  remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$root/nonexistent-mountinfo"

# Independent audit #374: reject structurally invalid fields even when
# optional columns make the total field count look sufficient.
for bad_record in \
  'x 0 0:1 / / rw - tmpfs none rw' \
  '1 x 0:1 / / rw - tmpfs none rw' \
  '1 0 bad-device / / rw - tmpfs none rw' \
  '1 0 0:1 relative / rw - tmpfs none rw' \
  '1 0 0:1 / relative rw - tmpfs none rw' \
  '1 0 0:1 / / rw shared:1 - tmpfs none' \
  '1 0 0:1 / / rw - tmpfs none rw extra'; do
  printf '%s\n' "$bad_record" >"$mountinfo"
  assert_fails_with 2 "malformed mount information" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
done
# Preserve EOF evidence; even a syntactically complete final record needs
# the kernel newline. A truncated record after valid rows must also fail.
printf '%s' '1 0 0:1 / / rw - tmpfs none rw' >"$mountinfo"
assert_fails_with 2 "malformed mount information" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
printf '%s\n%s' '1 0 0:1 / / rw - tmpfs none rw' \
  '2 1 0:1 / /unrelated rw shared:1 - tmpfs none' >"$mountinfo"
assert_fails_with 2 "malformed mount information" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
# The kernel ABI allows additional optional fields; do not reject future tags.
printf '%s\n' '1 0 0:1 / / rw shared:1 future-tag:42 - tmpfs none rw' >"$mountinfo"
remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"

# Namespace handles may be mounted as nsfs roots such as net:[inode].
# They are valid even without a leading slash, but their mountpoints are
# still subject to the same project guard.
printf '%s\n' '1 0 0:1 / / rw - tmpfs none rw' \
  '2 1 0:4 net:[4026533140] /run/docker/netns/example rw shared:188 - nsfs nsfs rw' >"$mountinfo"
remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
printf '2 1 0:4 net:[4026533140] %s rw - nsfs nsfs rw\n' \
  "$delete_workspace/alpha/netns" >"$mountinfo"
assert_fails_with 2 "contains mountpoint" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
printf '%s\n' '2 1 0:4 relative /run/netns/example rw - nsfs nsfs rw' >"$mountinfo"
assert_fails_with 2 "malformed mount information" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"
printf '%s\n' '2 1 0:4 net:[4026533140] /unrelated rw - tmpfs none rw' >"$mountinfo"
assert_fails_with 2 "malformed mount information" remote_dev_assert_no_project_mounts "$delete_workspace/alpha" "$mountinfo"

# Bash printf %b must NOT collapse mountinfo \0407 into a control byte.
# This also covers workspace paths with a space immediately before a digit.
octal_project="$root/space 7/workspace/alpha"
mkdir -p "$octal_project"
octal_target="$root/space\0407/workspace/alpha/nested"
printf "1 0 0:42 / / rw - tmpfs tmpfs rw\n2 1 0:42 / %s rw - tmpfs tmpfs rw\n" \
  "$octal_target" >"$mountinfo"
assert_fails_with 2 "contains mountpoint" remote_dev_assert_no_project_mounts "$octal_project" "$mountinfo"

# /proc/self/mem is stat-visible/readable but cat fails with EIO. The guard
# must reject an unsuccessful full read instead of trusting partial data.
if [[ -f /proc/self/mem && -r /proc/self/mem ]]; then
  assert_fails_with 2 "unable to read complete mount information" \
    remote_dev_assert_no_project_mounts "$octal_project" /proc/self/mem
fi

# #466 — real read-only usage, sorted by allocated bytes, with hidden files,
# symlinks, hardlinks, invalid project names and same-device mount guards.
usage_workspace="$root/usage space/workspace"
mkdir -p "$usage_workspace/alpha/.cache" "$usage_workspace/beta" "$usage_workspace/invalid name"
dd if=/dev/zero of="$usage_workspace/alpha/.cache/payload" bs=1024 count=1024 status=none
ln -- "$usage_workspace/alpha/.cache/payload" "$usage_workspace/beta/shared"
ln -s -- "$usage_workspace/alpha" "$usage_workspace/beta/link"
ln -s -- "$usage_workspace/alpha" "$usage_workspace/alias"
printf '1 0 0:42 / / rw - tmpfs tmpfs rw\n' >"$mountinfo"
usage="$(remote_dev_project_disk_usage "$usage_workspace" "$mountinfo")"
[[ "$usage" == *"alpha"* && "$usage" == *"beta"* ]] || fail "usage omitted valid projects"
[[ "$usage" != *"invalid name"* && "$usage" != *" alias"* ]] || fail "usage included invalid project"
[[ "$usage" == *"alpha"*'beta'* ]] || fail "usage not sorted descending"
expected_total="$(LC_ALL=C du -s -B1 -P -x --total -- "$usage_workspace/alpha" "$usage_workspace/beta" | tail -n 1)"
expected_total="$(LC_ALL=C numfmt --to=iec-i --suffix=B "${expected_total%%$'\t'*}")"
[[ "$usage" == *"Total project usage: $expected_total"* ]] || fail "usage total double-counted shared data"
[[ "$usage" == *"Filesystem available:"* ]] || fail "usage omitted free space"
[[ -f "$usage_workspace/alpha/.cache/payload" && -L "$usage_workspace/beta/link" ]] || fail "usage mutated project"
(
  limited="$root/limited"
  mkdir -p "$limited"
  for ((i=1; i<=38; i++)); do
    mkdir "$limited/project$i"
  done
  ulimit -Sn 32
  assert_fails_with 1 "descriptor limit" remote_dev_project_disk_usage "$limited" "$mountinfo"
)
(
  exec {other_fd}< "$usage_workspace/alpha/."
  assert_fails_with 2 "descriptor does not match" remote_dev_list_projects "$usage_workspace" "/proc/self/fd/$other_fd/."
)
# Replace the collection only while du runs. A pathname-only post-check
# would see the original directories again and accept the outside total.
(
  outside="$root/other-collection"
  mkdir -p "$outside/alpha" "$outside/beta"
  dd if=/dev/zero of="$outside/alpha/foreign" bs=1024 count=4096 status=none
  du() {
    local result=0
    mv -- "$usage_workspace" "$usage_workspace.saved"
    ln -s -- "$outside" "$usage_workspace"
    command du "$@" || result=$?
    unlink "$usage_workspace"
    mv -- "$usage_workspace.saved" "$usage_workspace"
    return "$result"
  }
  measured="$(remote_dev_project_disk_usage "$usage_workspace" "$mountinfo")"
  [[ "$measured" == *"Total project usage: $expected_total"* ]] || fail "usage followed a replaced collection"
  [[ -f "$outside/alpha/foreign" && -f "$usage_workspace/alpha/.cache/payload" ]] || fail "usage changed a canary"
)
# Replace the pathname during enumeration and restore it before measurement.
# A successful empty find on the replacement must never become a zero total.
(
  find() {
    local result=0
    mv -- "$usage_workspace" "$usage_workspace.saved"
    ln -s -- "$root/other-collection" "$usage_workspace"
    command find "$@" || result=$?
    unlink "$usage_workspace"
    mv -- "$usage_workspace.saved" "$usage_workspace"
    return "$result"
  }
  measured="$(remote_dev_project_disk_usage "$usage_workspace" "$mountinfo")"
  [[ "$measured" == *"Total project usage: $expected_total"* ]] || fail "usage enumerated a replaced collection"
)
# Exercise the real helper with a partial read and an interrupted du, not the
# menu's test double. A failed operation must never display a plausible total.
(
  du() {
    command du "$@" || return "$?"
    return "$du_status"
  }
  du_status=1
  assert_fails_with 1 "Total project usage: unknown" remote_dev_project_disk_usage "$usage_workspace" "$mountinfo"
  du_status=130
  assert_fails_with 130 "Ctrl+C to cancel" remote_dev_project_disk_usage "$usage_workspace" "$mountinfo"
)
escaped_usage="${usage_workspace// /\\040}"
printf '1 0 0:42 / / rw - tmpfs tmpfs rw\n2 1 0:42 / %s rw - tmpfs tmpfs rw\n' \
  "$escaped_usage" >"$mountinfo"
usage="$(remote_dev_project_disk_usage "$usage_workspace" "$mountinfo")"
[[ "$usage" == *"Total project usage: $expected_total"* ]] || fail "usage rejected the workspace mount itself"
printf '1 0 0:42 / / rw - tmpfs tmpfs rw\n2 1 0:42 / %s rw - tmpfs tmpfs rw\n' \
  "$escaped_usage/.reserved/bind" >"$mountinfo"
assert_fails_with 1 "nested mount" remote_dev_project_disk_usage "$usage_workspace" "$mountinfo"
printf '1 0 0:42 / / rw - tmpfs tmpfs rw\n2 1 0:42 / %s rw - tmpfs tmpfs rw\n' \
  "$escaped_usage/alpha/.cache" >"$mountinfo"
assert_fails_with 1 "Total project usage: unknown" remote_dev_project_disk_usage "$usage_workspace" "$mountinfo"
assert_fails_with 1 "Unknown      alpha" remote_dev_project_disk_usage "$usage_workspace" "$mountinfo"
mkdir -p "$root/empty-usage"
printf '1 0 0:42 / / rw - tmpfs tmpfs rw\n' >"$mountinfo"
usage="$(remote_dev_project_disk_usage "$root/empty-usage" "$mountinfo")"
[[ "$usage" == *"No projects available."* && "$usage" == *"Total project usage: 0B"* ]] || fail "empty usage failed"
(
  find() {
    echo 'collection enumeration failed' >&2
    return 1
  }
  # A failed measurement enumeration must not introduce a collection-wide
  # safety block on named creation in the existing Projects menu.
  assert_eq $'alpha\nbeta' "$(remote_dev_list_projects "$usage_workspace")" "ordinary listing"
  assert_fails_with 1 "collection enumeration failed" remote_dev_project_disk_usage "$usage_workspace" "$mountinfo"
)
if (( EUID != 0 )); then
  chmod 0111 "$usage_workspace"
  assert_fails_with 1 "Permission denied" remote_dev_project_disk_usage "$usage_workspace" "$mountinfo"
  chmod 0300 "$usage_workspace"
  listing="$(remote_dev_list_projects "$usage_workspace")"
  assert_eq "" "$listing" "non-listable collection"
  remote_dev_create_project "$usage_workspace" named >/dev/null
  [[ -d "$usage_workspace/named" ]] || fail "named creation unexpectedly blocked"
  chmod 0700 "$usage_workspace"
fi
# Both role shells use the *same sourced production runtime library*.
# Real Delete is exercised in isolated fixtures under each role identity.
for delete_role in codex antigravity; do
  role_workspace="$root/role-delete-$delete_role/workspace"
  mkdir -p "$role_workspace/project" "$role_workspace/sibling"
  printf "keep\n" >"$role_workspace/sibling/canary"
  printf "remove\n" >"$role_workspace/project/file"
  assert_fails_with 2 "confirmation did not match" \
    env REMOTE_DEV_ROLE="$delete_role" bash -c \
    'source "$1"; remote_dev_delete_project "$2" project wrong' \
    _ "$runtime_lib" "$role_workspace"
  [[ -f "$role_workspace/project/file" ]] || fail "$delete_role wrong confirmation removed data"
  env REMOTE_DEV_ROLE="$delete_role" bash -c \
    'source "$1"; remote_dev_delete_project "$2" project project' \
    _ "$runtime_lib" "$role_workspace"
  [[ ! -e "$role_workspace/project" ]] || fail "$delete_role ordinary Delete left project"
  [[ -f "$role_workspace/sibling/canary" ]] || fail "$delete_role deleted a sibling"
done

# A failed rm must remain an error rather than being reported as a delete.
(
  rm() { return 17; }
  assert_fails_with 1 "failed to delete project" remote_dev_delete_project "$delete_workspace" alpha alpha
)
[[ -d "$delete_workspace/alpha" ]] || fail "failed rm unexpectedly removed project"
(
  rm() { return 130; }
  assert_fails_with 130 "failed to delete project" remote_dev_delete_project "$delete_workspace" alpha alpha
)
[[ -d "$delete_workspace/alpha" ]] || fail "interrupted rm unexpectedly removed project"

# Optional live bind-mount regression in a disposable, *private* mount namespace.
# If the CI runner lacks user namespaces, the deterministic parser fixtures
# above still enforce same-device, different-device, and root mount rejection.
if command -v unshare >/dev/null 2>&1 && command -v mount >/dev/null 2>&1 \
    && unshare -Urnm bash -c '
       set -euo pipefail
       d="$(mktemp -d)"
       cleanup() { umount "$d/dst" >/dev/null 2>&1 || :; rm -rf -- "$d"; }
       trap cleanup EXIT
       mkdir -p "$d/src" "$d/dst"
       mount --bind "$d/src" "$d/dst"
     ' >/dev/null 2>&1; then
  unshare -Urnm bash -c '
    set -euo pipefail
    source "$1"
    d="$(mktemp -d)"
    cleanup() { umount "$d/workspace/project/nested" >/dev/null 2>&1 || :; rm -rf -- "$d"; }
    trap cleanup EXIT
    mkdir -p "$d/source" "$d/workspace/project/nested"
    printf "preserve\n" >"$d/source/canary"
    mount --bind "$d/source" "$d/workspace/project/nested"
    printf "project-canary\n" >"$d/workspace/project/keep"
    [[ "$(stat -c %d -- "$d/workspace/project")" == "$(stat -c %d -- "$d/workspace/project/nested")" ]] || exit 1
    for delete_role in codex antigravity; do
      status=0
      output="$(REMOTE_DEV_ROLE="$delete_role" remote_dev_delete_project "$d/workspace" project project 2>&1)" || status=$?
      [[ "$status" == 2 && "$output" == *"contains mountpoint"* ]] || exit 1
      [[ -f "$d/source/canary" && -f "$d/workspace/project/keep" ]] || exit 1
      [[ "$(<"$d/source/canary")" == preserve && "$(<"$d/workspace/project/keep")" == project-canary ]] || exit 1
      printf "PASS: live same-device bind Delete (%s): status 2, source and project canaries intact\n" "$delete_role"
    done
  ' _ "$runtime_lib" || fail "live nested bind-mount Delete regression"
else
  if [[ "${REMOTE_DEV_TEST_REQUIRE_LIVE_MOUNTS:-0}" == 1 ]]; then
    fail "live bind mount required but private mount namespace unavailable"
  fi
  printf "SKIP: live bind mount requires unprivileged private mount namespace\n"
fi
echo "Project Delete deterministic mount-safety regressions: OK"

# Clean collection + empty project: Remote Dev owns the Git discovery ceiling,
# so an empty child cannot accidentally inherit repository state from a parent.
workspace="$root/clean/workspace"
mkdir -p "$workspace/empty"
assert_eq "$workspace" "$(remote_dev_assert_project_collection "$workspace")" "clean collection"
remote_dev_prepare_project_git_boundary "$workspace"
assert_eq "$workspace" "$GIT_CEILING_DIRECTORIES" "managed Git ceiling"
remote_dev_assert_project_git_boundary "$workspace" "$workspace/empty"
if git -C "$workspace/empty" rev-parse --show-toplevel >/dev/null 2>&1; then
  fail "empty project unexpectedly resolved a Git worktree"
fi

# The ceiling must also stop an empty project from inheriting a Git repository
# that exists above the collection root. This is distinct from rejecting a
# repository whose own top-level is the collection itself.
ancestor_repo="$root/ancestor-repo"
ancestor_workspace="$ancestor_repo/workspace"
mkdir -p "$ancestor_workspace/empty"
git -C "$ancestor_repo" init -q
remote_dev_prepare_project_git_boundary "$ancestor_workspace"
remote_dev_assert_project_git_boundary "$ancestor_workspace" "$ancestor_workspace/empty"
if git -C "$ancestor_workspace/empty" rev-parse --show-toplevel >/dev/null 2>&1; then
  fail "empty project inherited a Git repository above the managed collection ceiling"
fi
# Trace output is diagnostic, not repository routing. It must not turn the
# allowed ancestor-repository probe into a false ambiguous state.
env GIT_TRACE=1 bash -c \
  'source "$1"; remote_dev_assert_project_collection "$2" >/dev/null' \
  _ "$runtime_lib" "$ancestor_workspace"

# A normal repository rooted at the selected child remains valid.
git -C "$workspace/empty" init -q
remote_dev_assert_project_git_boundary "$workspace" "$workspace/empty"
assert_eq "$workspace/empty" "$(git -C "$workspace/empty" rev-parse --show-toplevel)" "child Git root"
env GIT_OBJECT_DIRECTORY= bash -c \
  'source "$1"; remote_dev_assert_project_git_boundary "$2" "$3"' \
  _ "$runtime_lib" "$workspace" "$workspace/empty"

# A legitimate linked worktree rooted at the selected child uses a .git file,
# not a directory. Preserve that topology when its effective top-level is still
# exactly the selected project.
linked_source="$root/linked-source"
linked_workspace="$root/linked/workspace"
linked_project="$linked_workspace/project"
mkdir -p "$linked_source" "$linked_workspace"
git -C "$linked_source" init -q
printf 'tracked\n' >"$linked_source/tracked.txt"
git -C "$linked_source" add tracked.txt
git -C "$linked_source" -c user.name=remote-dev-test -c user.email=test@example.invalid \
  commit -qm initial
git -C "$linked_source" worktree add -q --detach "$linked_project" HEAD
[[ -f "$linked_project/.git" ]] || fail "linked-worktree fixture did not create a child .git file"
remote_dev_prepare_project_git_boundary "$linked_workspace"
remote_dev_assert_project_git_boundary "$linked_workspace" "$linked_project"
assert_eq "$linked_project" \
  "$(GIT_CEILING_DIRECTORIES="$linked_workspace" git -C "$linked_project" rev-parse --show-toplevel)" \
  "linked child worktree root"

# The common entry helper must establish both physical-cwd and Git boundaries.
(
  remote_dev_enter_project "$workspace" "$workspace/empty"
  assert_eq "$workspace/empty" "$PWD" "entered project cwd"
  assert_eq "$workspace" "$GIT_CEILING_DIRECTORIES" "entered project ceiling"
)

# Explicit Git routing variables can bypass selected-project semantics and are
# therefore rejected, while ordinary Git authentication/config variables are
# intentionally not owned here.
assert_fails_with 2 "inherited GIT_DIR" \
  env GIT_DIR="$workspace/empty/.git" bash -c 'source "$1"; remote_dev_prepare_project_git_boundary "$2"' _ "$runtime_lib" "$workspace"
assert_fails_with 2 "inherited GIT_WORK_TREE" \
  env GIT_WORK_TREE="$workspace/empty" bash -c 'source "$1"; remote_dev_prepare_project_git_boundary "$2"' _ "$runtime_lib" "$workspace"
assert_fails_with 2 "inherited GIT_COMMON_DIR" \
  env GIT_COMMON_DIR="$workspace/empty/.git" bash -c 'source "$1"; remote_dev_prepare_project_git_boundary "$2"' _ "$runtime_lib" "$workspace"
assert_fails_with 2 "inherited GIT_OBJECT_DIRECTORY" \
  env GIT_OBJECT_DIRECTORY="$root/redirected-objects" bash -c 'source "$1"; remote_dev_prepare_project_git_boundary "$2"' _ "$runtime_lib" "$workspace"
for variable in GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY; do
  assert_fails_with 2 "inherited $variable" \
    env "$variable=" bash -c 'source "$1"; remote_dev_prepare_project_git_boundary "$2"' _ "$runtime_lib" "$workspace"
done

# Managed Git ceiling entries are colon-separated on Linux. Reject a collection
# path containing ':' for agent execution instead of creating an ambiguous
# boundary, while keeping ordinary workspace validation/recovery available.
colon_workspace="$root/with:colon/workspace"
mkdir -p "$colon_workspace/project"
assert_eq "$colon_workspace" "$(remote_dev_validate_workspace_root "$colon_workspace")" "colon path remains shell-recoverable"
assert_fails_with 2 "cannot contain ':'" remote_dev_prepare_project_git_boundary "$colon_workspace"

# Collection-root .git contamination is fail-closed for every project action.
contaminated="$root/contaminated/workspace"
mkdir -p "$contaminated/alpha" "$contaminated/beta"
printf 'keep\n' > "$contaminated/beta/canary"
git -C "$contaminated" init -q
assert_fails_with 2 "CRITICAL: project collection root contains .git" remote_dev_assert_project_collection "$contaminated"
assert_fails_with 2 "CRITICAL: project collection root contains .git" remote_dev_list_projects "$contaminated"
assert_fails_with 2 "CRITICAL: project collection root contains .git" remote_dev_resolve_project "$contaminated" alpha
assert_fails_with 2 "CRITICAL: project collection root contains .git" remote_dev_create_project "$contaminated" gamma
assert_fails_with 2 "CRITICAL: project collection root contains .git" remote_dev_delete_project "$contaminated" beta beta
[[ -f "$contaminated/beta/canary" ]] || fail "blocked deletion modified sibling contents"

# Any .git entry is unsafe at the collection root, including dangling symlinks,
# special filesystem entries and malformed gitfiles. Never follow or repair it.
symlink_root="$root/symlink/workspace"
mkdir -p "$symlink_root/project"
ln -s "$root/does-not-exist" "$symlink_root/.git"
assert_fails_with 2 "CRITICAL: project collection root contains .git" remote_dev_assert_project_collection "$symlink_root"

fifo_root="$root/fifo/workspace"
mkdir -p "$fifo_root/project"
mkfifo "$fifo_root/.git"
assert_fails_with 2 "CRITICAL: project collection root contains .git" remote_dev_assert_project_collection "$fifo_root"

malformed_root="$root/malformed/workspace"
mkdir -p "$malformed_root/project"
printf 'not a gitfile\n' > "$malformed_root/.git"
assert_fails_with 2 "CRITICAL: project collection root contains .git" remote_dev_assert_project_collection "$malformed_root"

# A valid linked-worktree gitfile at the collection root is still forbidden: the
# collection is never itself a project even when Git metadata is well formed.
root_gitfile_source="$root/root-gitfile-source"
root_gitfile_workspace="$root/root-gitfile/workspace"
mkdir -p "$root_gitfile_source" "$(dirname "$root_gitfile_workspace")"
git -C "$root_gitfile_source" init -q
printf 'tracked\n' >"$root_gitfile_source/tracked.txt"
git -C "$root_gitfile_source" add tracked.txt
git -C "$root_gitfile_source" -c user.name=remote-dev-test -c user.email=test@example.invalid \
  commit -qm initial
git -C "$root_gitfile_source" worktree add -q --detach "$root_gitfile_workspace" HEAD
[[ -f "$root_gitfile_workspace/.git" ]] || fail "root gitfile fixture did not create .git file"
assert_fails_with 2 "CRITICAL: project collection root contains .git" \
  remote_dev_assert_project_collection "$root_gitfile_workspace"

# A bare repository at the collection root has no .git child, so detect it
# independently through bounded Git plumbing.
bare_root="$root/bare/workspace"
mkdir -p "$(dirname "$bare_root")"
git init --bare -q "$bare_root"
assert_fails_with 2 "bare Git repository" remote_dev_assert_project_collection "$bare_root"
assert_fails_with 2 "bare Git repository" \
  env GIT_OBJECT_DIRECTORY= bash -c \
    'source "$1"; remote_dev_assert_project_collection "$2"' \
    _ "$runtime_lib" "$bare_root"

# A failed collection probe is safe only when Git explicitly reports that no
# repository exists. Malformed configuration must not turn a real bare root (or
# an unverifiable clean-looking collection) into a false-safe result.
bad_git_config="$root/bad-git-config"
printf '[broken\n' >"$bad_git_config"
assert_fails_with 2 "Git state is ambiguous" \
  env GIT_CONFIG_GLOBAL="$bad_git_config" bash -c \
    'source "$1"; remote_dev_assert_project_collection "$2"' \
    _ "$runtime_lib" "$bare_root"
assert_fails_with 2 "Git state is ambiguous" \
  env GIT_CONFIG_GLOBAL="$bad_git_config" bash -c \
    'source "$1"; remote_dev_assert_project_collection "$2"' \
    _ "$runtime_lib" "$workspace"

# A bare-layout repository can be configured to report core.bare=false. The
# collection must still fail closed rather than treating that successful
# `false` probe as proof that the root is not Git-owned.
nonbare_bare_root="$root/nonbare-bare/workspace"
mkdir -p "$(dirname "$nonbare_bare_root")"
git init --bare -q "$nonbare_bare_root"
git --git-dir="$nonbare_bare_root" config core.bare false
assert_fails_with 2 "Git state is ambiguous" \
  remote_dev_assert_project_collection "$nonbare_bare_root"

# Malformed Git metadata at the selected child is not silently treated as a
# newly-created non-repository project.
invalid_child_root="$root/invalid-child/workspace"
mkdir -p "$invalid_child_root/project"
printf 'broken\n' > "$invalid_child_root/project/.git"
remote_dev_prepare_project_git_boundary "$invalid_child_root"
assert_fails_with 2 "invalid Git metadata" remote_dev_assert_project_git_boundary "$invalid_child_root" "$invalid_child_root/project"

# A selected project's .git entry must itself be a safe filesystem object. Git
# follows a .git symlink and can report the selected directory as the worktree
# root even when repository metadata belongs to a sibling, so reject it before
# invoking Git rather than trusting rev-parse alone.
symlink_child_root="$root/symlink-child/workspace"
mkdir -p "$symlink_child_root/project-a" "$symlink_child_root/project-b"
git -C "$symlink_child_root/project-b" init -q
ln -s "$symlink_child_root/project-b/.git" "$symlink_child_root/project-a/.git"
remote_dev_prepare_project_git_boundary "$symlink_child_root"
assert_fails_with 2 ".git must not be a symlink" \
  remote_dev_assert_project_git_boundary "$symlink_child_root" "$symlink_child_root/project-a"

# Special .git entries can make Git block while opening metadata. The preflight
# must reject them by type before any repository probe. Run through timeout so a
# future regression fails deterministically instead of hanging CI.
special_child_root="$root/special-child/workspace"
mkdir -p "$special_child_root/project"
mkfifo "$special_child_root/project/.git"
assert_fails_with 2 ".git must be a regular file or directory" \
  timeout 5 bash -c 'source "$1"; remote_dev_assert_project_git_boundary "$2" "$3"' \
    _ "$runtime_lib" "$special_child_root" "$special_child_root/project"

# Reproduce the important destructive mechanism only inside a disposable
# control fixture: once the collection itself is the repository, an explicit
# root-level clean treats sibling project directories as untracked content.
control="$root/unprotected-control/workspace"
mkdir -p "$control/project-a" "$control/project-b"
printf 'canary\n' > "$control/project-b/DO_NOT_DELETE"
git -C "$control" init -q
git -C "$control" clean -fdq
[[ ! -e "$control/project-b/DO_NOT_DELETE" ]] || fail "control fixture did not reproduce root-level sibling cleanup"

# Under the managed contract, the same contaminated layout is rejected before
# any agent command can execute, so the canary remains intact. Use an explicit
# command chain here because Bash disables errexit inside an `if` condition.
protected="$root/protected/workspace"
mkdir -p "$protected/project-a" "$protected/project-b"
printf 'canary\n' > "$protected/project-b/DO_NOT_DELETE"
git -C "$protected" init -q
agent_marker="$root/agent-ran"
if remote_dev_prepare_project_git_boundary "$protected" \
  && printf 'ran\n' > "$agent_marker"; then
  fail "contaminated collection unexpectedly passed managed preflight"
fi
[[ ! -e "$agent_marker" ]] || fail "fake agent executed after contaminated preflight"
assert_eq canary "$(<"$protected/project-b/DO_NOT_DELETE")" "protected sibling canary"

# Safe-cwd recovery is a shell builtin and still works when the original cwd
# pathname has been removed by an agent.
deleted_cwd="$root/deleted-cwd"
mkdir -p "$deleted_cwd"
(
  cd "$deleted_cwd"
  rmdir "$deleted_cwd"
  remote_dev_recover_safe_cwd
  assert_eq / "$PWD" "safe cwd recovery"
)

# Doctor must preserve the helper's distinction between an unavailable Git
# binary (status 1) and actual/ambiguous collection contamination (status 2).
doctor_source="${REMOTE_DEV_DOCTOR:-}"
if [[ -z "$doctor_source" ]]; then
  if [[ -f ./scripts/remote-dev-doctor.sh ]]; then
    doctor_source=./scripts/remote-dev-doctor.sh
  elif [[ -f /usr/local/bin/remote-dev-doctor ]]; then
    doctor_source=/usr/local/bin/remote-dev-doctor
  fi
fi
[[ -n "$doctor_source" && -f "$doctor_source" ]] || fail "Doctor source is unavailable: ${doctor_source:-<unset>}"
doctor_runtime="$root/doctor-runtime.sh"
doctor_fixture="$root/remote-dev-doctor"
doctor_workspace="$root/doctor-workspace"
mkdir -p "$doctor_workspace"
cat >"$doctor_runtime" <<'DOCTOR_RUNTIME'
remote_dev_resolve_role() {
  printf '%s\n' "${REMOTE_DEV_TEST_DOCTOR_ROLE:-codex}"
}
remote_dev_validate_workspace_root() {
  printf '%s\n' "$1"
}
remote_dev_assert_project_collection() {
  return "${REMOTE_DEV_TEST_COLLECTION_STATUS:?}"
}
DOCTOR_RUNTIME
python3 - "$doctor_source" "$doctor_fixture" "$doctor_runtime" <<'PY'
from pathlib import Path
import sys

source, destination, runtime = map(Path, sys.argv[1:])
text = source.read_text(encoding="utf-8")
exchange = source.resolve().parent / "lib/exchange_mount.py"
if exchange.is_file():
    sys.path.insert(0, str(exchange.parent.parent))
    from exchange_fixture import adapt_exchange_off
    text = adapt_exchange_off(text, exchange, destination.parent)

anchor = "runtime_lib=/usr/local/lib/remote-dev/remote-dev-runtime.sh"
if anchor not in text:
    raise SystemExit("missing Doctor runtime-lib anchor")
text = text.replace(anchor, f"runtime_lib={runtime}", 1)
# Keep the host Doctor fixture on the real common-baseline reader as well.
baseline_reader = source.parent / "common-tool-baseline.sh"
if baseline_reader.is_file():
    baseline_fixture = destination.parent / "common-tool-baseline.sh"
    baseline_manifest = source.resolve().parents[1] / "config/common-tool-baseline.txt"
    baseline_fixture.write_text(
        baseline_reader.read_text().replace(
            "/usr/share/remote-dev/common-tool-baseline.txt", str(baseline_manifest)
        ), encoding="utf-8"
    )
    text = text.replace(
        "/usr/local/lib/remote-dev/common-tool-baseline.sh", str(baseline_fixture)
    )
destination.write_text(text, encoding="utf-8")
PY
chmod 0755 "$doctor_fixture"

doctor_unavailable_output="$root/doctor-git-unavailable"
env WORKSPACE="$doctor_workspace" REMOTE_DEV_TEST_COLLECTION_STATUS=1 \
  "$doctor_fixture" >"$doctor_unavailable_output" 2>&1 || true
grep -Fq 'Workspace collection: BLOCKED (Git is unavailable; collection safety cannot be verified)' \
  "$doctor_unavailable_output" \
  || fail "Doctor did not report unavailable Git distinctly"
if grep -Fq 'Workspace collection: CRITICAL — collection root is Git-contaminated or ambiguous' \
  "$doctor_unavailable_output"; then
  fail "Doctor mislabeled unavailable Git as collection contamination"
fi
if grep -Fq 'Recovery: stop affected agent sessions' "$doctor_unavailable_output"; then
  fail "Doctor printed Git-contamination recovery for unavailable Git"
fi

doctor_contaminated_output="$root/doctor-git-contaminated"
env WORKSPACE="$doctor_workspace" REMOTE_DEV_TEST_COLLECTION_STATUS=2 \
  "$doctor_fixture" >"$doctor_contaminated_output" 2>&1 || true
grep -Fq 'Workspace collection: CRITICAL — collection root is Git-contaminated or ambiguous' \
  "$doctor_contaminated_output" \
  || fail "Doctor did not preserve the contamination diagnostic for status 2"
grep -Fq 'Recovery: stop affected agent sessions' "$doctor_contaminated_output" \
  || fail "Doctor omitted contamination recovery guidance for status 2"

# Doctor reports the fixed contract without preparing or scanning scratch.
for role in codex antigravity launcher; do
  doctor_output="$root/doctor-scratch-$role"
  env WORKSPACE="$doctor_workspace" REMOTE_DEV_TEST_DOCTOR_ROLE="$role" \
    REMOTE_DEV_TEST_COLLECTION_STATUS=1 UV_TOOL_DIR=/hostile \
    "$doctor_fixture" >"$doctor_output" 2>&1 || true
  if [[ "$role" == launcher ]]; then
    ! grep -Fq 'Development scratch' "$doctor_output" || fail "launcher Doctor advertised scratch"
    ! grep -Fq 'UV_TOOL_DIR' "$doctor_output" || fail "launcher Doctor advertised uv tool state"
  else
    grep -Fxq "TMPDIR       -> $doctor_workspace/.remote-dev-tmp/tmp" "$doctor_output"
    grep -Fxq "UV_CACHE_DIR -> $doctor_workspace/.remote-dev-tmp/uv-cache" "$doctor_output"
    grep -Fxq "UV_TOOL_DIR  -> $doctor_workspace/.remote-dev-tmp/uv-tools" "$doctor_output"
    ! grep -Fq /hostile "$doctor_output" || fail "Doctor printed hostile inherited state"
  fi
  [[ ! -e "$doctor_workspace/.remote-dev-tmp" ]] || fail "Doctor created scratch"
done

echo "Project collection Git-boundary regressions: OK"
