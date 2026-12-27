#!/usr/bin/env bash
set -euo pipefail

if (( $# != 4 )); then
  echo "Usage: $0 <base-index-digest> <runtime-index-digest> <source-sha> <edge-version|vMAJOR.MINOR.PATCH>" >&2
  exit 2
fi

base_ref=remote-dev-base:local
runtime_ref=remote-dev:local
expected_revision="$3"
expected_version="$4"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

fail() {
  echo "ERROR: edge publication candidate validation: $*" >&2
  exit 1
}

for index in "$1" "$2"; do
  [[ "$index" =~ ^sha256:[0-9a-f]{64}$ ]] || fail "invalid publication index"
done
[[ "$(docker image inspect "$base_ref" --format '{{.Id}}')" == "$1" ]] || fail "local base index differs"
[[ "$(docker image inspect "$runtime_ref" --format '{{.Id}}')" == "$2" ]] || fail "local runtime index differs"
[[ "$expected_revision" =~ ^[0-9a-f]{40}$ ]] \
  || fail "expected source revision must be a full lowercase Git SHA"
# Historical filename retained for existing Edge fixtures; this verifier also
# checks candidates built for the stable release channel.
if [[ "$expected_version" =~ ^edge-[0-9]{4}\.[0-9]{2}\.[0-9]{2}-[0-9a-f]{7}$ ]]; then
  expected_channel=edge
  [[ "${expected_version##*-}" == "${expected_revision:0:7}" ]] \
    || fail "edge version short SHA does not match expected source revision"
elif [[ "$expected_version" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]; then
  expected_channel=stable
else
  fail "expected well-formed Edge identity or stable release tag"
fi

export REMOTE_DEV_SOURCE_GUIDE="https://github.com/eXPerience83/remote-dev-containers/blob/$expected_revision/third_party/README.md#obtaining-third-party-source-files"
runtime_image_id="$2"
# Keep the Base prefix and the exact runtime together even when using a local tag.
base_layers="$(docker image inspect "$base_ref" --format '{{json .RootFS.Layers}}')"
runtime_layers="$(docker image inspect "$runtime_ref" --format '{{json .RootFS.Layers}}')"
jq -en --argjson base "$base_layers" --argjson runtime "$runtime_layers" \
  '($base | length) > 0 and ($runtime | length) > ($base | length) and $runtime[:($base | length)] == $base' \
  >/dev/null || fail "Runtime does not inherit the validated Base layers"

assert_label() {
  local ref="$1"
  local key="$2"
  local expected="$3"
  local actual
  actual="$(docker image inspect "$ref" --format "{{ index .Config.Labels \"$key\" }}")" \
    || fail "could not inspect $key on $ref"
  [[ "$actual" == "$expected" ]] \
    || fail "$ref label $key is '$actual', expected '$expected'"
}

for ref in "$base_ref" "$runtime_ref"; do
  platform="$(docker image inspect "$ref" --format '{{.Os}}/{{.Architecture}}')" \
    || fail "could not inspect platform on $ref"
  [[ "$platform" == linux/amd64 ]] \
    || fail "$ref platform is '$platform', expected 'linux/amd64'"
  assert_label "$ref" org.opencontainers.image.source "https://github.com/eXPerience83/remote-dev-containers"
  assert_label "$ref" org.opencontainers.image.revision "$expected_revision"
  assert_label "$ref" org.opencontainers.image.documentation "$REMOTE_DEV_SOURCE_GUIDE"
  assert_label "$ref" org.opencontainers.image.version "$expected_version"
  assert_label "$ref" io.github.experience83.remote-dev.channel "$expected_channel"
done

candidate_startup_metadata() {
  echo "Exact candidate startup config (safe fields only):" >&2
  docker image inspect --format \
    'entrypoint={{json .Config.Entrypoint}} cmd={{json .Config.Cmd}} user={{json .Config.User}} workdir={{json .Config.WorkingDir}}' \
    "$runtime_image_id" >&2 \
    || fail "could not inspect safe runtime startup config"

  echo "Exact candidate startup path metadata:" >&2
  docker run --rm \
    --network none \
    --read-only \
    --user 0:0 \
    --entrypoint /usr/bin/stat \
    "$runtime_image_id" \
    -Lc '%n uid=%u gid=%g mode=%a size=%s' \
    /usr/bin/tini \
    /usr/local/bin/start-remote-dev-web \
    /usr/local/lib/remote-dev/remote-dev-runtime.sh \
    /usr/local/bin/remote-dev-launcher \
    /usr/bin/env \
    /bin/bash \
    /etc/mise/config.toml \
    /etc/mise/config.lock \
    /opt/remote-dev/mise/shims/python \
    /opt/remote-dev/mise/installs/python >&2 \
    || fail "could not inspect exact candidate startup path metadata"
}

strict_launcher_preflight() (
  set -euo pipefail
  local suffix="${GITHUB_RUN_ID:-$$}-${GITHUB_RUN_ATTEMPT:-0}-${RANDOM}"
  local network="remote-dev-edge-launcher-${suffix}"
  local container="remote-dev-edge-launcher-${suffix}"

  cleanup() {
    docker rm -f "$container" >/dev/null 2>&1 || true
    docker rm -f "${container}-env-python3" >/dev/null 2>&1 || true
    docker rm -f "${container}-python-launcher" >/dev/null 2>&1 || true
    docker rm -f "${container}-start-script" >/dev/null 2>&1 || true
    docker rm -f "${container}-direct" >/dev/null 2>&1 || true
    docker network rm "$network" >/dev/null 2>&1 || true
  }

  strict_run_args=(
    --network "$network"
    --ipc private
    --read-only
    --user 65532:65532
    --cap-drop ALL
    --pids-limit 64
    --security-opt no-new-privileges:true
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777
    --tmpfs /run:rw,noexec,nosuid,nodev,size=16m,mode=755
    --env REMOTE_DEV_ROLE=launcher
    --env REMOTE_DEV_START_MODE=menu
    --env WEB_CHECK_ORIGIN=1
    --env WEB_PORT=7680
    --env ALLOW_INSECURE_WEB=1
  )

  component_probe() {
    local label="$1"
    local entrypoint="$2"
    shift 2
    local probe_name="${container}-${label}"
    local state=""

    if ! docker run -d --name "$probe_name" \
      "${strict_run_args[@]}" \
      --entrypoint "$entrypoint" \
      "$runtime_image_id" "$@" >/dev/null 2>&1; then
      echo "Strict launcher component probe $label: docker-run-failed" >&2
      return 0
    fi
    sleep 1
    state="$(docker container inspect --format \
      'status={{.State.Status}} running={{.State.Running}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}} error={{json .State.Error}}' \
      "$probe_name" 2>/dev/null || true)"
    printf 'Strict launcher component probe %s: %s\n' "$label" "$state" >&2
    docker logs --tail 40 "$probe_name" 2>&1 | tail -n 40 >&2 || true
    docker rm -f "$probe_name" >/dev/null 2>&1 || true
  }

  diagnostics() {
    local tini_status=0
    echo "Strict launcher candidate diagnostics:" >&2
    docker container inspect --format \
      'status={{.State.Status}} running={{.State.Running}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}} error={{json .State.Error}} started={{.State.StartedAt}} finished={{.State.FinishedAt}}' \
      "$container" >&2 2>/dev/null || true
    echo "Strict launcher candidate log tail (max 80 lines):" >&2
    docker logs --tail 80 "$container" 2>&1 | tail -n 80 >&2 || true

    timeout --foreground 15s docker run --rm \
      "${strict_run_args[@]}" \
      --entrypoint /usr/bin/tini \
      "$runtime_image_id" -- /bin/true >/dev/null 2>&1 || tini_status=$?
    printf 'Strict launcher component probe tini-true: exit=%s\n' "$tini_status" >&2

    component_probe env-python3 /usr/bin/env python3 --version
    component_probe python-launcher /opt/remote-dev/mise/shims/python /usr/local/bin/remote-dev-launcher
    component_probe start-script /usr/local/bin/start-remote-dev-web
    component_probe direct /usr/local/bin/remote-dev-launcher
  }

  trap cleanup EXIT INT TERM
  docker network create "$network" >/dev/null
  docker run -d --name "$container" \
    "${strict_run_args[@]}" \
    "$runtime_image_id" >/dev/null

  for _ in $(seq 1 30); do
    if [[ "$(docker container inspect --format '{{.State.Running}}' "$container" 2>/dev/null || true)" != true ]]; then
      diagnostics
      return 1
    fi
    if docker exec "$container" remote-dev-healthcheck >/dev/null 2>&1; then
      echo "Strict launcher candidate preflight: OK"
      return 0
    fi
    sleep 1
  done

  diagnostics
  return 1
)

# No candidate process executes before index membership, immutable reference,
# platform and labels all pass. Keep startup diagnostics bounded to explicit
# config fields and file metadata; never dump the candidate environment or
# arbitrary Docker configuration.
candidate_startup_metadata

# Reproduce the strict launcher fixture independently, including its resolved local
# image config ID. On failure, isolate tini, Python resolution, the start script and
# the launcher with the same outer hardening so the larger isolation fixture cannot
# erase the cause.
strict_launcher_preflight \
  || fail "strict launcher candidate preflight failed"

# Bundled notices must validate on the exact runnable manifests that may be reached
# through the validated local publication indexes.
docker run --rm --pull=never --entrypoint remote-dev-notices "$base_ref" --check
docker run --rm --pull=never --entrypoint remote-dev-notices "$runtime_ref" --check

bash "$root/scripts/run-runtime-publication-probes.sh" \
  "$runtime_ref" "$expected_version" "$expected_revision" "$expected_channel"

echo "Exact edge publication candidate validation: OK"
