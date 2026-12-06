#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
# shellcheck disable=SC1091
source "$ROOT/versions.env"

scratch="$(mktemp -d)"
trap 'rm -rf "${scratch:?}"' EXIT
fake_mise="$scratch/fake-mise"

cat > "$fake_mise" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

if [[ "${1:-}" == "--version" ]]; then
  printf '%s linux-x64 (test)\n' "$FAKE_MISE_VERSION"
  exit 0
fi

# The lock helper must first admit and install its exact selected Python in a
# disposable isolated project. Simulate the pinned mise without network access.
if [[ "$PWD" == */bootstrap ]]; then
  case "$*" in
    "lock --platform linux-x64,linux-arm64")
      if [[ "$FAKE_MISE_MODE" == bootstrap-fail ]]; then
        echo "simulated bootstrap resolver failure" >&2
        exit 47
      fi
      python3 - "$FAKE_SOURCE_LOCK" "$FAKE_PYTHON_VERSION" <<'PYTHON_LOCK'
import re
import sys
import os
from pathlib import Path
source = Path(sys.argv[1]).read_text(encoding="utf-8")
sections = re.findall(r"(?ms)^\[\[tools\.python\]\]\n.*?(?=^\[\[tools\.|\Z)", source)
chosen = [section for section in sections if section.splitlines()[1] == f'version = "{sys.argv[2]}"']
assert len(chosen) == 1
lock_format = {"bootstrap-v3": 3, "bootstrap-v4": 4, "bootstrap-unknown-format": 6}.get(
    os.environ["FAKE_MISE_MODE"], 5
)
Path("mise.lock").write_text(f"lockfile_version = {lock_format}\n\n" + chosen[0], encoding="utf-8")
PYTHON_LOCK
      if [[ "$FAKE_MISE_MODE" == bootstrap-missing-url ]]; then
        # Even a syntactically valid generated lock cannot skip its required
        # platform-specific download URL before installing anything.
        sed -i '/^url = .*x86_64.*$/d' mise.lock
      fi
      if [[ "$FAKE_MISE_MODE" == bootstrap-npm-pin ]]; then
        printf '\n[package-pins."npm:example"]\nrepository = "github.com/example/example"\n' >> mise.lock
      fi
      if [[ "$FAKE_MISE_MODE" == bootstrap-bad-provenance ]]; then
        sed -i 's/^provenance = .*$/provenance = "unexpected"/' mise.lock
      fi
      if [[ "$FAKE_MISE_MODE" == bootstrap-bad-checksum ]]; then
        sed -i 's/^checksum = .*$/checksum = "sha256:invalid"/' mise.lock
      fi
      exit 0
      ;;
    "install --locked")
      # Record entry outside the helper's temporary directory, even on failure.
      : > "$FAKE_SCRATCH_RECORD.install"
      # Regression: an explicit CLI python@version request can bypass the
      # generated project lock in mise 2026.11.0. Only install the isolated
      # project's exact Python selection, in strict locked mode.
      grep -Fxq "python = \"$FAKE_PYTHON_VERSION\"" mise.toml \
        || { echo "bootstrap config does not pin the selected Python" >&2; exit 93; }
      [[ "$(grep -c '^\[\[tools.python\]\]' mise.lock)" == 1 ]] \
        || { echo "bootstrap lock must contain just one Python entry" >&2; exit 94; }
      grep -Fq '[tools.python."platforms.linux-x64"]' mise.lock \
        || { echo "bootstrap lock lacks linux-x64" >&2; exit 95; }
      grep -Fq '[tools.python."platforms.linux-arm64"]' mise.lock \
        || { echo "bootstrap lock lacks linux-arm64" >&2; exit 96; }
      [[ "${MISE_SAFE:-}" == "1" && "${UV_PYTHON_DOWNLOADS:-}" == "never" ]] \
        || { echo "bootstrap safety environment was lost" >&2; exit 97; }
      if [[ "$FAKE_MISE_MODE" == install-fail ]]; then
        echo "simulated locked interpreter installation failure" >&2
        exit 48
      fi
      fake_python="$MISE_DATA_DIR/installs/python/$FAKE_PYTHON_VERSION/bin/python3"
      mkdir -p "$(dirname "$fake_python")"
      printf '#!/bin/sh\nprintf "Python %s\\n"\n' "$FAKE_PYTHON_VERSION" > "$fake_python"
      chmod 0755 "$fake_python"
      exit 0
      ;;
    "where python@$FAKE_PYTHON_VERSION")
      printf '%s\n' "$MISE_DATA_DIR/installs/python/$FAKE_PYTHON_VERSION"
      exit 0
      ;;
    *) echo "unexpected bootstrap invocation: $*" >&2; exit 79 ;;
  esac
fi

case "$*" in
  "lock --platform linux-x64,linux-arm64") phase=lock ;;
  "lock --bump --platform linux-x64,linux-arm64 pypi:ruff pypi:pytest pypi:pre-commit") phase=bump ;;
  *) echo "unexpected fake mise arguments: $*" >&2; exit 80 ;;
esac

[[ "$PWD" == */workspace ]] || { echo "lock did not run in isolated workspace: $PWD" >&2; exit 81; }
[[ "$UV_PYTHON_DOWNLOADS" == never ]] || { echo "uv may download unreviewed Python" >&2; exit 90; }
[[ "$MISE_PYTHON_COMPILE" == false ]] || { echo "mise may compile unreviewed Python" >&2; exit 91; }
[[ "$PATH" == "$MISE_DATA_DIR/installs/python/$FAKE_PYTHON_VERSION/bin:"* ]] \
  || { echo "locked administrative Python is not first on PATH" >&2; exit 92; }
[[ "${MISE_SAFE:-}" == "1" ]] || { echo "MISE_SAFE was not forced" >&2; exit 82; }
[[ "${MISE_HTTP_TIMEOUT:-}" == "7s" ]] || { echo "HTTP timeout override was not preserved" >&2; exit 83; }
[[ -z "${MISE_ENV+x}" ]] || { echo "MISE_ENV leaked into regeneration" >&2; exit 84; }
[[ -z "${MISE_AQUA_REGISTRY_URL+x}" ]] || { echo "registry override leaked into regeneration" >&2; exit 85; }
[[ "${MISE_CACHE_DIR:-}" != "$FORBIDDEN_MISE_CACHE_DIR" ]] || { echo "caller cache directory was reused" >&2; exit 86; }
[[ -f "${MISE_GLOBAL_CONFIG_FILE:-}" && ! -s "$MISE_GLOBAL_CONFIG_FILE" ]] \
  || { echo "global config was not isolated" >&2; exit 87; }
for directory in MISE_CACHE_DIR MISE_CONFIG_DIR MISE_DATA_DIR MISE_SYSTEM_DIR MISE_TMP_DIR; do
  value="${!directory:-}"
  [[ -n "$value" && "$value" == */* ]] || { echo "$directory was not isolated" >&2; exit 88; }
done

printf '%s\n' "$(dirname "$MISE_CACHE_DIR")" > "$FAKE_SCRATCH_RECORD"
printf '%s\n' "$phase" >> "$FAKE_SCRATCH_RECORD.phases"
if [[ "$phase" == bump ]]; then
  if [[ "$FAKE_MISE_MODE" == bump-fail ]]; then
    printf '%s\n' 'partial graph refresh' > mise.lock
    exit 49
  fi
  if [[ "$FAKE_MISE_MODE" != invalid ]]; then
    printf '\n# fake transitive refresh marker\n' >> mise.lock
  fi
  exit 0
fi
case "$FAKE_MISE_MODE" in
  success|bootstrap-v3|bootstrap-v4|bump-fail)
    printf '\n# fake regeneration marker\n' >> mise.lock
    ;;
  invalid)
    printf '%s\n' 'not valid toml = [' > mise.lock
    ;;
  fail)
    printf '%s\n' 'partial output' > mise.lock
    exit 42
    ;;
  *)
    echo "unknown FAKE_MISE_MODE: $FAKE_MISE_MODE" >&2
    exit 89
    ;;
esac
EOF
chmod 0755 "$fake_mise"
fake_uv="$scratch/fake-uv"
printf '#!/bin/sh\nprintf "uv %s\\n"\n' "$UV_VERSION" > "$fake_uv"
chmod 0755 "$fake_uv"
export UV_BIN="$fake_uv"

copy_fixture() {
  local destination="$1"
  mkdir -p "$destination/scripts" "$destination/third_party/components"
  cp \
    "$ROOT/versions.env" \
    "$ROOT/mise.toml" \
    "$ROOT/mise.lock" \
    "$destination/"
  cp \
    "$ROOT/scripts/regenerate-mise-lock.sh" \
    "$ROOT/scripts/validate-mise-lock.py" \
    "$ROOT/scripts/validate-mise-bootstrap-lock.py" \
    "$ROOT/scripts/sync-python-runtime-notices.py" \
    "$ROOT/scripts/compact-python-runtime-notices.py" \
    "$destination/scripts/"
  cp -R "$ROOT/.mise" "$destination/.mise"
  cp -R \
    "$ROOT/third_party/components/python-build-standalone" \
    "$ROOT/third_party/components/python-build-standalone-315" \
    "$destination/third_party/components/"
}

assert_no_temp_lock() {
  local fixture_root="$1"
  local leftover=""
  leftover="$(find "$fixture_root" -maxdepth 1 -type f -name '.mise.lock.tmp.*' -print -quit)"
  if [[ -n "$leftover" ]]; then
    echo "ERROR: temporary lock replacement was not removed: $leftover" >&2
    exit 1
  fi
}

run_helper_with_path() {
  local fixture_root="$1"
  local mode="$2"
  local record="$3"
  local path_value="$4"
  local forbidden_cache="$scratch/forbidden-cache"
  mkdir -p "$forbidden_cache"

  env \
    PATH="$path_value" \
    FAKE_MISE_MODE="$mode" \
    FAKE_MISE_VERSION="$MISE_VERSION" \
    FAKE_PYTHON_VERSION="$PYTHON_VERSION" \
    FAKE_SOURCE_LOCK="$fixture_root/mise.lock" \
    FAKE_SCRATCH_RECORD="$record" \
    FORBIDDEN_MISE_CACHE_DIR="$forbidden_cache" \
    MISE_AQUA_REGISTRY_URL="https://example.invalid/registry" \
    MISE_BIN="$fake_mise" \
    MISE_CACHE_DIR="$forbidden_cache" \
    MISE_ENV="unexpected-profile" \
    MISE_HTTP_TIMEOUT=7s \
    MISE_LOCK_TIMEOUT=5s \
    bash "$fixture_root/scripts/regenerate-mise-lock.sh"
}

run_helper() {
  run_helper_with_path "$1" "$2" "$3" "$PATH"
}

success_root="$scratch/success-repo"
success_record="$scratch/success-record"
copy_fixture "$success_root"
run_helper "$success_root" success "$success_record"
grep -Fq '# fake regeneration marker' "$success_root/mise.lock"
grep -Fq '# fake transitive refresh marker' "$success_root/mise.lock"
[[ "$(cat "$success_record.phases")" == $'lock\nbump' ]]
assert_no_temp_lock "$success_root"
success_scratch="$(cat "$success_record")"
[[ ! -e "$success_scratch" ]] || { echo "successful regeneration scratch was not removed" >&2; exit 1; }
echo "OK isolated successful regeneration"

# Fresh locks use format 5; retain reviewed v3/v4 bootstrap compatibility.
for format in 3 4; do
  legacy_root="$scratch/legacy-v$format-repo"
  legacy_record="$scratch/legacy-v$format-record"
  copy_fixture "$legacy_root"
  run_helper "$legacy_root" "bootstrap-v$format" "$legacy_record"
  grep -Fq '# fake regeneration marker' "$legacy_root/mise.lock"
  assert_no_temp_lock "$legacy_root"
  [[ ! -e "$(cat "$legacy_record")" ]] || { echo "ERROR: legacy scratch was not removed" >&2; exit 1; }
done
echo "OK accept bootstrap v3, v4 and v5 without upgrading committed lock"

invalid_root="$scratch/invalid-repo"
invalid_record="$scratch/invalid-record"
copy_fixture "$invalid_root"
if run_helper "$invalid_root" invalid "$invalid_record"; then
  echo "ERROR: invalid generated lock was accepted" >&2
  exit 1
fi
cmp -s "$ROOT/mise.lock" "$invalid_root/mise.lock" \
  || { echo "ERROR: invalid generated lock replaced the committed fixture" >&2; exit 1; }
assert_no_temp_lock "$invalid_root"
invalid_scratch="$(cat "$invalid_record")"
[[ ! -e "$invalid_scratch" ]] || { echo "invalid regeneration scratch was not removed" >&2; exit 1; }
echo "OK reject invalid generated lock without partial write"

failure_root="$scratch/failure-repo"
failure_record="$scratch/failure-record"
copy_fixture "$failure_root"
if run_helper "$failure_root" fail "$failure_record"; then
  echo "ERROR: failed mise command was treated as success" >&2
  exit 1
fi
cmp -s "$ROOT/mise.lock" "$failure_root/mise.lock" \
  || { echo "ERROR: failed regeneration replaced the committed fixture" >&2; exit 1; }
assert_no_temp_lock "$failure_root"
failure_scratch="$(cat "$failure_record")"
[[ ! -e "$failure_scratch" ]] || { echo "failed regeneration scratch was not removed" >&2; exit 1; }
echo "OK preserve lock after failed regeneration"

bump_failure_root="$scratch/bump-failure-repo"
bump_failure_record="$scratch/bump-failure-record"
copy_fixture "$bump_failure_root"
if run_helper "$bump_failure_root" bump-fail "$bump_failure_record"; then
  echo "ERROR: failed dependency refresh was treated as success" >&2
  exit 1
fi
[[ "$(cat "$bump_failure_record.phases")" == $'lock\nbump' ]]
cmp -s "$ROOT/mise.lock" "$bump_failure_root/mise.lock"
assert_no_temp_lock "$bump_failure_root"
[[ ! -e "$(cat "$bump_failure_record")" ]]
echo "OK preserve lock after failed transitive refresh"

for mode in bootstrap-fail bootstrap-missing-url bootstrap-unknown-format bootstrap-npm-pin \
  bootstrap-bad-provenance bootstrap-bad-checksum install-fail; do
  case_root="$scratch/$mode-repo"
  case_record="$scratch/$mode-record"
  case_log="$scratch/$mode.log"
  copy_fixture "$case_root"
  if run_helper "$case_root" "$mode" "$case_record" >"$case_log" 2>&1; then
    echo "ERROR: $mode was treated as success" >&2
    exit 1
  fi
  cat "$case_log"
  case "$mode" in
    bootstrap-fail) expected="simulated bootstrap resolver failure" ;;
    bootstrap-missing-url) expected="ERROR: mise.lock tools.python.linux-x64 keys must be exactly ['checksum', 'provenance', 'url'], got ['checksum', 'provenance']" ;;
    bootstrap-unknown-format) expected="ERROR: bootstrap mise.lock format is not reviewed (expected version 3, 4 or 5): 6" ;;
    bootstrap-npm-pin) expected="ERROR: bootstrap lock keys must be exactly ['lockfile_version', 'tools'], got ['lockfile_version', 'package-pins', 'tools']" ;;
    bootstrap-bad-provenance) expected="ERROR: mise.lock python artifact for linux-x64 must require GitHub artifact attestations" ;;
    bootstrap-bad-checksum) expected="ERROR: mise.lock python checksum for linux-x64 must be an exact lowercase SHA-256: sha256:invalid" ;;
    install-fail) expected="simulated locked interpreter installation failure" ;;
  esac
  grep -Fxq "$expected" "$case_log" \
    || { echo "ERROR: $mode failed for an unexpected reason" >&2; exit 1; }
  if [[ "$mode" == install-fail ]]; then
    [[ -f "$case_record.install" ]] || { echo "ERROR: install was not attempted" >&2; exit 1; }
  else
    [[ ! -e "$case_record.install" ]] || { echo "ERROR: $mode reached install" >&2; exit 1; }
  fi
  cmp -s "$ROOT/mise.lock" "$case_root/mise.lock" \
    || { echo "ERROR: $mode changed the committed lock" >&2; exit 1; }
  assert_no_temp_lock "$case_root"
  case_scratch="$(cat "$case_record" 2>/dev/null || true)"
  [[ -z "$case_scratch" || ! -e "$case_scratch" ]] \
    || { echo "ERROR: $mode temporary state was not cleaned" >&2; exit 1; }
  echo "OK preserve lock after $mode"
done

fake_tools="$scratch/fake-tools"
mkdir -p "$fake_tools"
cat > "$fake_tools/install" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
destination="${!#}"
printf '%s\n' 'partial replacement' > "$destination"
exit 43
EOF
chmod 0755 "$fake_tools/install"

install_failure_root="$scratch/install-failure-repo"
install_failure_record="$scratch/install-failure-record"
copy_fixture "$install_failure_root"
if run_helper_with_path \
  "$install_failure_root" \
  success \
  "$install_failure_record" \
  "$fake_tools:$PATH"; then
  echo "ERROR: failed replacement copy was treated as success" >&2
  exit 1
fi
cmp -s "$ROOT/mise.lock" "$install_failure_root/mise.lock" \
  || { echo "ERROR: failed replacement copy changed the committed fixture" >&2; exit 1; }
assert_no_temp_lock "$install_failure_root"
install_failure_scratch="$(cat "$install_failure_record")"
[[ ! -e "$install_failure_scratch" ]] || { echo "copy-failure scratch was not removed" >&2; exit 1; }
echo "OK preserve lock after replacement copy failure"

bad_http_root="$scratch/bad-http-repo"
copy_fixture "$bad_http_root"
if env \
  MISE_BIN="$fake_mise" \
  MISE_HTTP_TIMEOUT=60 \
  MISE_LOCK_TIMEOUT=5s \
  bash "$bad_http_root/scripts/regenerate-mise-lock.sh"; then
  echo "ERROR: unitless HTTP timeout was accepted" >&2
  exit 1
fi
cmp -s "$ROOT/mise.lock" "$bad_http_root/mise.lock" \
  || { echo "ERROR: bad HTTP timeout changed the lock" >&2; exit 1; }
assert_no_temp_lock "$bad_http_root"
echo "OK reject unitless HTTP timeout"

bad_lock_root="$scratch/bad-lock-repo"
copy_fixture "$bad_lock_root"
if env \
  MISE_BIN="$fake_mise" \
  MISE_HTTP_TIMEOUT=7s \
  MISE_LOCK_TIMEOUT=--help \
  bash "$bad_lock_root/scripts/regenerate-mise-lock.sh"; then
  echo "ERROR: option-like lock timeout was accepted" >&2
  exit 1
fi
cmp -s "$ROOT/mise.lock" "$bad_lock_root/mise.lock" \
  || { echo "ERROR: bad lock timeout changed the lock" >&2; exit 1; }
assert_no_temp_lock "$bad_lock_root"
echo "OK reject option-like lock timeout"

echo "All isolated mise lock regeneration tests passed."
