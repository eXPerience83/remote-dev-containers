#!/usr/bin/env bash
set -euo pipefail

metadata_dir=/usr/share/remote-dev
lib_dir=/usr/local/lib/remote-dev
runtime_manager=/usr/local/bin/remote-dev-codex-runtime

# shellcheck source=/usr/local/lib/remote-dev/format-short-revision.sh
source "$lib_dir/format-short-revision.sh"
# shellcheck source=/usr/local/lib/remote-dev/remote-dev-image-identity.sh
source "$lib_dir/remote-dev-image-identity.sh"

show_tools() {
  local role baseline cmd state=0
  # shellcheck source=/usr/local/lib/remote-dev/remote-dev-runtime.sh
  source "$lib_dir/remote-dev-runtime.sh"
  role="$(remote_dev_resolve_role)" || return 2
  case "$role" in
    codex | antigravity | shell) ;;
    *)
      echo 'Tool inventory requires a developer role.' >&2
      return 2
      ;;
  esac
  # shellcheck source=/usr/local/lib/remote-dev/common-tool-baseline.sh
  source "$lib_dir/common-tool-baseline.sh"
  baseline="$(remote_dev_read_common_tool_baseline)" || return 1
  printf 'Image baseline (command lookup in this shell)\n'
  while IFS= read -r cmd; do
    if type -P "$cmd" >/dev/null; then
      printf '%s\tavailable\n' "$cmd"
    else
      printf '%s\tmissing\n' "$cmd"
      state=1
    fi
  done <<<"$baseline"
  printf '\nIncluded versions (image update)\n'
  REMOTE_DEV_NOTICE_ROOT=/usr/share/doc/remote-dev /usr/local/bin/remote-dev-notices --inventory-json | /usr/bin/jq -er --arg role "$role" '
    .components[] | select(.version_key and (.image_scope == "both" or ($role == "codex" and .id == "codex-cli"))) |
    [.name, .version, .source] | @tsv' || return 1
  printf '\nOptional Chromium (Playwright bundle)\n'
  export REMOTE_DEV_ROLE="$role"
  if [[ "$role" != shell && "$EUID" == 0 ]]; then
    remote_dev_browser_action --status || state=1
  else
    /usr/bin/jq -er --arg arch "$(/usr/bin/dpkg --print-architecture)" '
      .archives[$arch]["chromium-headless-shell"] |
      select(.revision and .browserVersion) | [.browserVersion, .revision] | @tsv' \
      "$metadata_dir/browser-archives.json" || return 1
    printf 'Chromium installation status: unavailable outside the agent service.\n'
  fi
  printf 'Playwright MCP: local npm bundle, stdio.\n'
  case "$role" in
    codex)
      "$runtime_manager" status --menu || state=1
      printf 'Context7: remote MCP, optional API key or anonymous.\n'
      printf 'OpenAI Developer Docs: remote MCP, no local server binary.\n'
      ;;
    antigravity)
      /usr/local/bin/remote-dev-antigravity status --menu || state=1
      printf 'Context7: remote MCP, native OAuth or anonymous.\n'
      ;;
  esac
  if [[ "$role" == codex || "$role" == antigravity ]]; then
    printf '\nOptional toolchains (private to this role)\n'
    /usr/local/bin/remote-dev-tools status || state=1
  fi
  printf 'Available updates: unknown (offline). Project locks take precedence.\n'
  return "$state"
}

if [[ "${1:-}" == --tools && $# == 1 ]]; then
  show_tools
  exit $?
fi

read_metadata() {
  local name="$1"
  local path="$metadata_dir/$name"
  local value=""

  if [[ ! -r "$path" ]]; then
    printf 'unknown'
    return 0
  fi

  IFS= read -r value < "$path" || true
  if [[ -z "$value" ]]; then
    printf 'unknown'
  else
    printf '%s' "$value"
  fi
}

validate_value() {
  local label="$1"
  local value="$2"

  case "$value" in
    ""|unknown|unavailable)
      echo "ERROR: $label metadata is unavailable" >&2
      return 1
      ;;
  esac
}

image_version="$(read_metadata image-version)"
image_channel="$(read_metadata image-channel)"
source_revision="$(read_metadata source-revision)"
codex_version="$(/usr/local/bin/codex --version 2>/dev/null || printf 'unavailable')"
short_revision="$(format_short_revision "$source_revision")"

validate_metadata() {
  local result=0

  validate_value "image version" "$image_version" || result=1
  validate_value "image channel" "$image_channel" || result=1
  validate_value "source revision" "$source_revision" || result=1
  validate_value "bundled Codex CLI version" "$codex_version" || result=1
  remote_dev_validate_image_identity "$image_channel" "$image_version" "$source_revision" || result=1

  return "$result"
}

print_codex_runtime_status() {
  local role="${REMOTE_DEV_ROLE:-codex}"
  local runtime_status=""
  local -a runtime_manager_command=("$runtime_manager" status)
  if [[ "$role" != codex || ! -x "$runtime_manager" ]]; then
    return 0
  fi
  if ! runtime_status="$("${runtime_manager_command[@]}" 2>/dev/null)"; then
    printf '%s\n' 'Codex runtime: unavailable'
    return 0
  fi
  sed '/^Codex bundled:/d' <<<"$runtime_status"
}

case "${1:-}" in
  "")
    printf 'Image version: %s\n' "$image_version"
    printf 'Channel: %s\n' "$image_channel"
    printf 'Source revision: %s\n' "$source_revision"
    printf 'Codex CLI: %s\n' "$codex_version"
    print_codex_runtime_status
    ;;
  --menu)
    printf 'Image: %s @ %s\n' "$image_version" "$short_revision"
    printf 'Channel: %s\n' "$image_channel"
    printf 'Codex: %s\n' "$codex_version"
    ;;
  --check)
    # Optional runtime damage must never make immutable image identity unhealthy.
    validate_metadata
    ;;
  *)
    echo "Usage: remote-dev-version [--menu|--check|--tools]" >&2
    exit 2
    ;;
esac
