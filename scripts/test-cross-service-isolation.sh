#!/usr/bin/env bash
set -euo pipefail

# Exercise the current fixed-role mount boundary using only a temporary,
# synthetic data root. This test deliberately uses Docker directly rather than
# a user's Compose project so it cannot address or clean up a real deployment.

image="${1:-${REMOTE_DEV_ISOLATION_IMAGE:-remote-dev:local}}"
source_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

# Built-in Bash timing only: do not use external probes or print fixture secrets.
ci_phase_started=$SECONDS
ci_phase_checkpoint() {
  local phase="$1"
  printf 'CI TIMING %s: %ss\n' "$phase" "$(( SECONDS - ci_phase_started ))"
  ci_phase_started=$SECONDS
}

# Independent subphase timer: detailed readings must not reset outer phase totals.
ci_admin_subphase_checkpoint() {
  local subphase="$1"
  printf 'CI TIMING admin-and-development-tooling/%s: %ss\n' \
    "$subphase" "$(( SECONDS - ci_admin_subphase_started ))"
  ci_admin_subphase_started=$SECONDS
}

# Separate Codex recreation breakdown; keep the existing outer total intact.
ci_codex_recreation_checkpoint() {
  local subphase="$1"
  printf 'CI TIMING codex-recreation/%s: %ss\n' \
    "$subphase" "$(( SECONDS - ci_codex_recreation_started ))"
  ci_codex_recreation_started=$SECONDS
}


require_command() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "ERROR: cross-service isolation test requires $1" >&2
    exit 2
  }
}

fail() {
  echo "ERROR: cross-service isolation: $*" >&2
  exit 1
}

require_command docker
require_command jq
require_command sha256sum
require_command timeout
require_command tar
require_command python3
if [[ "${REMOTE_DEV_TEST_EXCHANGE:-0}" == 1 ]]; then
  for command in truncate mkfs.ext4 mount umount mountpoint findmnt sudo; do
    require_command "$command"
  done
fi

case "$image" in
  ''|*$'\n'*|*$'\r'*) fail "image reference is invalid" ;;
esac

image_id="$(docker image inspect --format '{{.Id}}' "$image" 2>/dev/null)" \
  || fail "local test image is unavailable: $image"
[[ "$image_id" == sha256:* ]] || fail "local test image has an invalid image ID"

test_root="$(mktemp -d "${TMPDIR:-/tmp}/remote-dev-isolation.XXXXXX")"
run_id="${test_root##*/}"
project_name="remote-dev-isolation-${run_id#remote-dev-isolation.}"
network_name="${project_name}-network"
launcher_name="${project_name}-launcher"
codex_name="${project_name}-codex"
antigravity_name="${project_name}-antigravity"
cleanup_name="${project_name}-cleanup"
runtime_prepare_name="${project_name}-codex-runtime-prepare"
readonly ownership_label="remote-dev.isolation-test"
network_id=""
launcher_id=""
codex_id=""
antigravity_id=""
cleanup_helper_id=""
runtime_prepare_id=""
exchange_args=()
exchange_fixture_started=0
exchange_source=""
readonly cleanup_helper_timeout_seconds=30
readonly docker_exec_timeout_seconds=30
readonly docker_exec_kill_after_seconds=5

validate_test_root() {
  case "$test_root" in
    "${TMPDIR:-/tmp}"/remote-dev-isolation.[[:alnum:]]*) ;;
    *)
      echo "ERROR: cross-service isolation refuses unexpected test root" >&2
      return 1
      ;;
  esac
  [[ -d "$test_root" && ! -L "$test_root" ]] || {
    echo "ERROR: cross-service isolation test root is unavailable or unsafe" >&2
    return 1
  }
}

container_label() {
  docker container inspect --format "{{ index .Config.Labels \"$ownership_label\" }}" "$1" 2>/dev/null
}

network_label() {
  docker network inspect --format "{{ index .Labels \"$ownership_label\" }}" "$1" 2>/dev/null
}

capture_owned_container_id() {
  local name="$1"
  local actual_id=""
  local observed_label=""
  if ! docker container inspect "$name" >/dev/null 2>&1; then
    return 0
  fi
  actual_id="$(docker container inspect --format '{{.Id}}' "$name")" || return 1
  observed_label="$(container_label "$name")" || return 1
  [[ "$observed_label" == "$run_id" ]] || {
    echo "ERROR: refusing to track an unrelated fixture container" >&2
    return 1
  }
  printf '%s\n' "$actual_id"
}

capture_owned_network_id() {
  local actual_id=""
  local observed_label=""
  if ! docker network inspect "$network_name" >/dev/null 2>&1; then
    return 0
  fi
  actual_id="$(docker network inspect --format '{{.Id}}' "$network_name")" || return 1
  observed_label="$(network_label "$network_name")" || return 1
  [[ "$observed_label" == "$run_id" ]] || {
    echo "ERROR: refusing to track an unrelated fixture network" >&2
    return 1
  }
  printf '%s\n' "$actual_id"
}

prepare_container_name() {
  local name="$1"
  local observed_label=""
  if ! docker container inspect "$name" >/dev/null 2>&1; then
    return 0
  fi
  observed_label="$(container_label "$name")" || {
    echo "ERROR: unable to verify existing fixture container ownership" >&2
    return 1
  }
  [[ "$observed_label" == "$run_id" ]] || {
    echo "ERROR: refusing to replace an unrelated container name" >&2
    return 1
  }
  docker rm -f "$name" >/dev/null || {
    echo "ERROR: failed to remove a previous owned fixture container" >&2
    return 1
  }
}

prepare_network_name() {
  local observed_label=""
  if ! docker network inspect "$network_name" >/dev/null 2>&1; then
    return 0
  fi
  observed_label="$(network_label "$network_name")" || {
    echo "ERROR: unable to verify existing fixture network ownership" >&2
    return 1
  }
  [[ "$observed_label" == "$run_id" ]] || {
    echo "ERROR: refusing to replace an unrelated network name" >&2
    return 1
  }
  docker network rm "$network_name" >/dev/null || {
    echo "ERROR: failed to remove a previous owned fixture network" >&2
    return 1
  }
}

owned_container_matches() {
  local name="$1"
  local expected_id="$2"
  local actual_id=""
  local observed_label=""
  [[ -n "$expected_id" ]] || return 1
  actual_id="$(docker container inspect --format '{{.Id}}' "$name" 2>/dev/null)" || return 1
  observed_label="$(container_label "$name")" || return 1
  [[ "$actual_id" == "$expected_id" && "$observed_label" == "$run_id" ]]
}

remove_owned_container() {
  local name="$1"
  local expected_id="$2"
  [[ -n "$expected_id" ]] || return 0
  if ! docker container inspect "$name" >/dev/null 2>&1; then
    return 0
  fi
  owned_container_matches "$name" "$expected_id" || {
    echo "ERROR: refusing to remove a fixture container without matching ID and ownership" >&2
    return 1
  }
  docker rm -f "$expected_id" >/dev/null
}

remove_owned_network() {
  local actual_id=""
  local observed_label=""
  [[ -n "$network_id" ]] || return 0
  if ! docker network inspect "$network_name" >/dev/null 2>&1; then
    return 0
  fi
  actual_id="$(docker network inspect --format '{{.Id}}' "$network_name")" || return 1
  observed_label="$(network_label "$network_name")" || return 1
  [[ "$actual_id" == "$network_id" && "$observed_label" == "$run_id" ]] || {
    echo "ERROR: refusing to remove a fixture network without matching ID and ownership" >&2
    return 1
  }
  docker network rm "$actual_id" >/dev/null
}

run_cleanup_helper() {
  local helper_state=""
  local attempt=0

  owned_container_matches "$cleanup_name" "$cleanup_helper_id" || {
    echo "ERROR: synthetic-root cleanup helper ownership could not be verified before start" >&2
    return 1
  }
  docker start "$cleanup_helper_id" >/dev/null || {
    echo "ERROR: failed to start the owned synthetic-root cleanup helper" >&2
    return 1
  }

  for ((attempt = 0; attempt < cleanup_helper_timeout_seconds; attempt++)); do
    helper_state="$(docker container inspect --format '{{.State.Status}}:{{.State.ExitCode}}' "$cleanup_helper_id" 2>/dev/null)" || {
      echo "ERROR: synthetic-root cleanup helper state could not be inspected" >&2
      return 1
    }
    case "$helper_state" in
      exited:0) return 0 ;;
      exited:*)
        echo "ERROR: owned synthetic-root cleanup helper exited unsuccessfully" >&2
        return 1
        ;;
      created:*|running:*) sleep 1 ;;
      *)
        echo "ERROR: owned synthetic-root cleanup helper entered an unexpected state" >&2
        return 1
        ;;
    esac
  done

  helper_state="$(docker container inspect --format '{{.State.Status}}:{{.State.ExitCode}}' "$cleanup_helper_id" 2>/dev/null)" || {
    echo "ERROR: synthetic-root cleanup helper state could not be inspected after timeout" >&2
    return 1
  }
  case "$helper_state" in
    exited:0) return 0 ;;
    exited:*)
      echo "ERROR: owned synthetic-root cleanup helper exited unsuccessfully" >&2
      return 1
      ;;
  esac
  owned_container_matches "$cleanup_name" "$cleanup_helper_id" || {
    echo "ERROR: synthetic-root cleanup helper ownership could not be verified before timeout kill" >&2
    return 1
  }
  docker kill "$cleanup_helper_id" >/dev/null || {
    echo "ERROR: failed to stop the timed-out owned synthetic-root cleanup helper" >&2
    return 1
  }
  echo "ERROR: owned synthetic-root cleanup helper timed out" >&2
  return 1
}

cleanup_test_root() {
  validate_test_root || return 1
  prepare_container_name "$cleanup_name" || return 1
  cleanup_helper_id="$(docker create --pull never --name "$cleanup_name" \
    --label "$ownership_label=$run_id" \
    --network none \
    --mount "type=bind,src=$test_root,dst=/test-root" \
    --entrypoint /bin/bash \
    "$image_id" -p -c '
      set -euo pipefail
      test -d /test-root
      find -P /test-root -xdev -depth -mindepth 1 -type d -exec chmod u+rwx -- {} +
      find -P /test-root -xdev -depth -mindepth 1 -exec rm -rf -- {} +
      test -z "$(find -P /test-root -xdev -mindepth 1 -print -quit)"
    ')" || {
      echo "ERROR: failed to create the owned synthetic-root cleanup helper" >&2
      return 1
    }
  owned_container_matches "$cleanup_name" "$cleanup_helper_id" || {
    echo "ERROR: synthetic-root cleanup helper ownership could not be verified" >&2
    return 1
  }
  if ! run_cleanup_helper; then
    remove_owned_container "$cleanup_name" "$cleanup_helper_id" || true
    echo "ERROR: failed to clean the owned synthetic test root" >&2
    return 1
  fi
  remove_owned_container "$cleanup_name" "$cleanup_helper_id" || {
    echo "ERROR: failed to remove the owned synthetic-root cleanup helper" >&2
    return 1
  }
  rmdir -- "$test_root" || {
    echo "ERROR: owned synthetic test root remains after cleanup" >&2
    return 1
  }
}

cleanup() {
  local prior_status=$?
  local cleanup_status=0
  trap - EXIT INT TERM
  remove_owned_container "$runtime_prepare_name" "$runtime_prepare_id" || cleanup_status=1
  remove_owned_container "$launcher_name" "$launcher_id" || cleanup_status=1
  remove_owned_container "$codex_name" "$codex_id" || cleanup_status=1
  remove_owned_container "$antigravity_name" "$antigravity_id" || cleanup_status=1
  remove_owned_network || cleanup_status=1
  if (( exchange_fixture_started )); then
    if mountpoint -q -- "$test_root/exchange"; then
      if [[ -z "$exchange_source" || "$(findmnt -n -M "$test_root/exchange" -o SOURCE)" != "$exchange_source" ]] \
         || ! sudo -n umount -- "$test_root/exchange"; then
        echo "ERROR: exchange mount ownership/unmount not verified; retaining synthetic root" >&2
        exit 1
      fi
    fi
  fi
  cleanup_test_root || cleanup_status=1
  if (( cleanup_status )); then
    echo "ERROR: cross-service isolation cleanup left owned resources behind" >&2
    exit 1
  fi
  exit "$prior_status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

prepare_synthetic_codex_runtime_source() {
  local runtime_source="$test_root/codex/runtime"
  local create_status=0
  local start_status=0
  local start_output=""

  [[ -d "$runtime_source" && ! -L "$runtime_source" ]] \
    || fail "synthetic Codex runtime source is unavailable or unsafe"
  prepare_container_name "$runtime_prepare_name" \
    || fail "synthetic Codex runtime preparation name is already owned by another resource"
  runtime_prepare_id="$(timeout --foreground --kill-after="${docker_exec_kill_after_seconds}s" \
    "${docker_exec_timeout_seconds}s" \
    docker create --pull never --name "$runtime_prepare_name" \
      --label "$ownership_label=$run_id" \
      --network none \
      --ipc private \
      --read-only \
      --user 0:0 \
      --cap-drop ALL \
      --cap-add CHOWN \
      --cap-add DAC_OVERRIDE \
      --cap-add FOWNER \
      --pids-limit 16 \
      --security-opt no-new-privileges:true \
      --mount "type=bind,src=$runtime_source,dst=/runtime" \
      --mount "type=bind,src=$test_root/state/codex/mise,dst=/codex-mise" \
      --mount "type=bind,src=$test_root/state/antigravity/mise,dst=/agy-mise" \
      --entrypoint /bin/bash \
      "$image_id" -c '
        set -euo pipefail
        printf "stage=check-directory\\n" >&2
        if ! test -d /runtime; then
          printf "ERROR: stage=check-directory failed\\n" >&2
          exit 1
        fi
        printf "stage=check-symlink\\n" >&2
        if test -L /runtime; then
          printf "ERROR: stage=check-symlink failed\\n" >&2
          exit 1
        fi
        printf "stage=chown\\n" >&2
        if ! chown 0:0 /runtime; then
          printf "ERROR: stage=chown failed\\n" >&2
          exit 1
        fi
        # Prepare only the two disposable private binds, with the same
        # ownership contract as the existing synthetic runtime source.
        for mount in /codex-mise /agy-mise; do
          test -d "$mount" && test ! -L "$mount" || exit 1
          chown 0:0 "$mount"
          chmod 0700 "$mount"
        done
        printf "stage=chmod\\n" >&2
        if ! chmod 0700 /runtime; then
          printf "ERROR: stage=chmod failed\\n" >&2
          exit 1
        fi
        printf "stage=verify\\n" >&2
        if test "$(stat -c "%u:%g:%a" /runtime)" != 0:0:700; then
          printf "ERROR: stage=verify failed\\n" >&2
          exit 1
        fi
      ')" || create_status=$?
  if (( create_status != 0 )); then
    runtime_prepare_id="$(capture_owned_container_id "$runtime_prepare_name" || true)"
  fi
  case "$create_status" in
    0) ;;
    124) fail "synthetic Codex runtime preparation creation timed out" ;;
    125) fail "synthetic Codex runtime preparation timeout invocation failed" ;;
    137) fail "synthetic Codex runtime preparation creation required KILL escalation" ;;
    *) fail "synthetic Codex runtime preparation container could not be created" ;;
  esac
  owned_container_matches "$runtime_prepare_name" "$runtime_prepare_id" \
    || fail "synthetic Codex runtime preparation ownership could not be verified"

  start_output="$(timeout --foreground --kill-after="${docker_exec_kill_after_seconds}s" \
    "${docker_exec_timeout_seconds}s" \
    docker start -a "$runtime_prepare_id" 2>&1)" || start_status=$?
  case "$start_status" in
    0) ;;
    124) fail "synthetic Codex runtime preparation timed out" ;;
    125) fail "synthetic Codex runtime preparation timeout invocation failed" ;;
    137) fail "synthetic Codex runtime preparation required KILL escalation" ;;
    *)
      printf '%s\n' "${start_output:0:8192}" >&2
      fail "synthetic Codex runtime preparation failed"
      ;;
  esac
  remove_owned_container "$runtime_prepare_name" "$runtime_prepare_id" \
    || fail "synthetic Codex runtime preparation container could not be removed"
}

marker_name() {
  printf 'marker-%s-%s\n' "$1" "$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
}

make_marker() {
  local directory="$1"
  local marker="$2"
  install -d -m 0700 -- "$directory"
  printf 'synthetic-canary-%s\n' "$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')" >"$directory/$marker"
  chmod 0600 -- "$directory/$marker"
}

assert_equal() {
  local label="$1"
  local expected="$2"
  local actual="$3"
  [[ "$expected" == "$actual" ]] || fail "$label changed unexpectedly"
}

container_running() {
  [[ "$(docker inspect --format '{{.State.Running}}' "$1" 2>/dev/null || true)" == true ]]
}

docker_exec() {
  local status=0
  timeout --foreground --kill-after="${docker_exec_kill_after_seconds}s" "${docker_exec_timeout_seconds}s" \
    docker exec "$@" || status=$?
  case "$status" in
    124) echo "ERROR: docker exec timed out after ${docker_exec_timeout_seconds}s" >&2 ;;
    125) echo "ERROR: docker exec timeout invocation failed" >&2 ;;
    137) echo "ERROR: docker exec required KILL escalation" >&2 ;;
  esac
  return "$status"
}

docker_exec_infrastructure_failure() {
  case "$1" in
    124|125|137) return 0 ;;
    *) return 1 ;;
  esac
}

wait_for_health_command() {
  local name="$1"
  local status=0
  for _ in $(seq 1 30); do
    container_running "$name" || {
      fail "$name stopped before its role health check succeeded"
    }
    if docker_exec "$name" remote-dev-healthcheck >/dev/null 2>&1; then
      return 0
    else
      status=$?
      if docker_exec_infrastructure_failure "$status"; then
        fail "$name role health check docker exec failed"
      fi
    fi
    sleep 1
  done
  fail "$name did not satisfy its role health check"
}

assert_image_id() {
  local name="$1"
  local actual=""
  actual="$(docker inspect --format '{{.Image}}' "$name")"
  assert_equal "$name image ID" "$image_id" "$actual"
}

assert_no_broad_mounts_or_environment() {
  local name="$1"
  local role="$2"
  local inspection
  inspection="$(docker inspect "$name")"

  jq -e --arg test_root "$test_root" --arg role "$role" '
    .[0] as $container
    | ($container.Config.Env // []) as $environment
    | ($container.Mounts // []) as $mounts
    | (($environment | all(startswith("REMOTE_DEV_DATA_ROOT=") | not))
       and ($environment | all(startswith("MISE_STATE_DIR=") | not))
       and ($environment | all(test("^(TMPDIR|TMP|TEMP|UV_CACHE_DIR|UV_TOOL_DIR|NPM_CONFIG_CACHE|PIP_CACHE_DIR|PRE_COMMIT_HOME)=") | not))
       and ($mounts | all(.Source != $test_root))
       and ($mounts | all(.Source != "/"))
       and ($mounts | all(.Source != "/root" and .Source != "/home"
                           and .Source != "/opt" and .Source != "/usr/local"
                           and .Source != "/root/.local" and .Source != "/root/.local/state"))
       and ($mounts | all((.Source // "" | ascii_downcase | contains("docker.sock") | not)
                           and (.Source // "" | ascii_downcase | contains("podman.sock") | not)))
       and ($mounts | all(.Destination != "/" and .Destination != "/root" and .Destination != "/home"
                           and .Destination != "/opt" and .Destination != "/usr/local"
                           and .Destination != "/root/.local" and .Destination != "/root/.local/state"))
       and ($mounts | all((.Destination // "" | ascii_downcase | contains("docker.sock") | not)
                           and (.Destination // "" | ascii_downcase | contains("podman.sock") | not)))
       and ($mounts | all((.Destination | test("(^|/)tmux|control"; "i")) | not))
       and ($mounts | all((.Destination | startswith("/run/secrets")) | not))
       and ($mounts | all((.Destination != "/tmp") or (.Type == "tmpfs")))
       and (($container.HostConfig.Tmpfs // {}) | keys | sort == ["/run", "/tmp"])
       and (if $role == "launcher" then
              ($mounts | map(select(.Type == "bind")) | length == 0)
            else true
            end))
  ' <<<"$inspection" >/dev/null || fail "$role fixture has a broad, engine, parent-root, credential-file, tmux/control, or data-root escape"
}

assert_mount_contract() {
  local name="$1"
  local role="$2"
  local inspection
  inspection="$(docker inspect "$name")"

  jq -e --arg root "$test_root" --arg role "$role" '
    .[0].Mounts as $mounts
    | ($mounts | map(select(.Type == "bind"))) as $binds
    | if $role == "launcher" then
        ($binds | length == 0)
        and ($mounts | all(.Destination != "/root/.local/state/mise"
                          and ((.Source // "") | endswith("/mise") | not)))
      else
        (($binds | length > 0)
         and (($binds | map(select(.Destination == "/root/.local/state/mise"
                                   or (.Source | endswith("/mise"))))) as $mise
              | ($mise | length == 1)
                and $mise[0].Source == ($root + "/state/" + $role + "/mise")
                and $mise[0].Destination == "/root/.local/state/mise"
                and $mise[0].RW == true)
         and (($binds | map(select(.Destination == "/opt/remote-dev/playwright-browsers"))) as $browser
              | ($browser | length == 1)
                and $browser[0].Source == ($root + "/state/" + $role + "/browser")
                and $browser[0].RW == true)
         and ($binds | all(.Source | startswith($root + "/")))
         and (($binds | map(.Source) | unique | length) == ($binds | length))
         and ($binds | all(.Destination != "/tmp" and .Destination != "/run"))
         and ($binds | all((.Destination | startswith("/run/secrets")) | not)))
      end
  ' <<<"$inspection" >/dev/null || fail "$role fixture mount contract is not role-private"
}

assert_hardening_contract() {
  local name="$1"
  local role="$2"
  local inspection
  inspection="$(docker inspect "$name")"

  if ! jq -e --arg role "$role" --arg fixture_network "$network_name" '
    .[0].HostConfig as $host
    | (if $role == "launcher" then
         []
       else
         ["CAP_CHOWN", "CAP_DAC_OVERRIDE", "CAP_FOWNER", "CAP_KILL", "CAP_SETGID", "CAP_SETUID"]
       end) as $expected_caps
    | (if $role == "launcher" then 64 else 1024 end) as $expected_pids
    | (if $role == "launcher" then "size=64m"
       else "size=512m"
       end) as $tmp_size
    | (if $role == "launcher" then "size=16m"
       elif $role == "codex" then "size=1536m"
       else "size=64m"
       end) as $run_size
    | (if $role == "codex" then "exec" else "noexec" end) as $run_exec
    | (($host.Tmpfs // {}) as $tmpfs
       | ($tmpfs | keys | sort) == ["/run", "/tmp"]
       and (($tmpfs["/tmp"] | split(",")) as $options
            | (["rw", "noexec", "nosuid", "nodev", $tmp_size, "mode=1777"]
               | all(. as $required | $options | index($required) != null))
            and ($options | length == 6))
       and (($tmpfs["/run"] | split(",")) as $options
            | (["rw", $run_exec, "nosuid", "nodev", $run_size, "mode=755"]
               | all(. as $required | $options | index($required) != null))
            and ($options | length == 6)))
    and ($host.ReadonlyRootfs == true)
    and (($host.CapDrop // []) == ["ALL"])
    and ((($host.CapAdd // []) | sort) == ($expected_caps | sort))
    and ($host.PidsLimit == $expected_pids)
    and ($host.Privileged == false)
    and (($host.PidMode // "") == "")
    and (if $role == "launcher" then
           $host.NetworkMode == $fixture_network
         else
           $host.NetworkMode == "none"
         end)
    and ($host.IpcMode == "private")
    and (($host.GroupAdd // []) | length == 0)
    and (($host.SecurityOpt // []) == ["no-new-privileges:true"])
  ' <<<"$inspection" >/dev/null; then
    jq '.[0] | {
      readonly_rootfs: .HostConfig.ReadonlyRootfs,
      cap_drop: .HostConfig.CapDrop,
      cap_add: .HostConfig.CapAdd,
      pids_limit: .HostConfig.PidsLimit,
      privileged: .HostConfig.Privileged,
      pid_mode: .HostConfig.PidMode,
      network_mode: .HostConfig.NetworkMode,
      ipc_mode: .HostConfig.IpcMode,
      group_add: .HostConfig.GroupAdd,
      security_opt: .HostConfig.SecurityOpt,
      tmpfs: .HostConfig.Tmpfs
    }' <<<"$inspection" >&2
    fail "$role fixture differs from the reviewed hardening contract"
  fi
}

assert_runtime_mount_options() {
  local name="$1"
  local role="$2"
  if ! docker_exec "$name" sh -c '
    set -eu
    mount_options() {
      awk -v target="$1" '\''$2 == target { print $4 }'\'' /proc/mounts
    }
    tmp_options="$(mount_options /tmp)"
    run_options="$(mount_options /run)"
    for required in rw noexec nosuid nodev; do
      case ",$tmp_options," in
        *",$required,"*) ;;
        *) exit 1 ;;
      esac
    done
    for required in rw nosuid nodev; do
      case ",$run_options," in
        *",$required,"*) ;;
        *) exit 1 ;;
      esac
    done
    if test "$1" = codex; then
      case ",$run_options," in
        *,noexec,*) exit 1 ;;
      esac
    else
      case ",$run_options," in
        *,noexec,*) ;;
        *) exit 1 ;;
      esac
    fi
  ' sh "$role" >/dev/null 2>&1; then
    docker_exec "$name" awk '$2 == "/tmp" || $2 == "/run" { print $2 ":" $4 }' /proc/mounts >&2 || true
    fail "$role fixture runtime tmpfs options are not enforced"
  fi
}

assert_launcher_runtime_identity() {
  if ! docker_exec "$launcher_name" sh -c '
    set -eu
    pid="$(pgrep -f "[/]usr/local/bin/remote-dev-launcher" | head -n 1)"
    test -n "$pid"
    status="/proc/$pid/status"
    awk '\''$1 == "Uid:" { exit !($2 == 65532 && $3 == 65532 && $4 == 65532 && $5 == 65532) }'\'' "$status"
    awk '\''$1 == "Gid:" { exit !($2 == 65532 && $3 == 65532 && $4 == 65532 && $5 == 65532) }'\'' "$status"
    awk '\''$1 == "Groups:" {
      for (field = 2; field <= NF; field++) {
        if ($field != 65532) exit 1
      }
      exit 0
    }'\'' "$status"
    grep -Eq '\''^CapEff:[[:space:]]+0+$'\'' "$status"
    grep -Eq '\''^NoNewPrivs:[[:space:]]+1$'\'' "$status"
  ' >/dev/null 2>&1; then
    docker_exec "$launcher_name" sh -c '
      pid="$(pgrep -f "[/]usr/local/bin/remote-dev-launcher" | head -n 1)"
      test -n "$pid" || exit 0
      grep -E "^(Uid|Gid|Groups|CapEff|NoNewPrivs):" "/proc/$pid/status"
    ' >&2 || true
    fail "launcher HTTP process did not retain its permanent unprivileged boundary"
  fi
}

assert_agent_runtime_identity() {
  local name="$1"
  local role="$2"
  docker_exec "$name" sh -c '
    set -eu
    pid="$(pgrep -xo ttyd)"
    status="/proc/$pid/status"
    awk '\''$1 == "Uid:" { exit !($2 == 0 && $3 == 0 && $4 == 0 && $5 == 0) }'\'' "$status"
    awk '\''$1 == "Gid:" { exit !($2 == 0 && $3 == 0 && $4 == 0 && $5 == 0) }'\'' "$status"
    awk '\''$1 == "Groups:" { exit !(NF == 2 && $2 == 0) }'\'' "$status"
    grep -Eqi '\''^CapEff:[[:space:]]+0*eb$'\'' "$status"
    grep -Eq '\''^NoNewPrivs:[[:space:]]+1$'\'' "$status"
    probe=/workspace/.hardening-capability-probe
    test -f "$probe"
    chown 65534:65534 "$probe"
    chmod 000 "$probe"
    printf probe >"$probe"
    chmod 0600 "$probe"
    chown 0:0 "$probe"
    setpriv --reuid 65534 --regid 65534 --clear-groups sh -c '\''
      test "$(id -u)" = 65534
      test "$(id -g)" = 65534
      test "$(id -G)" = 65534
    '\''
    setpriv --reuid 65534 --regid 65534 --clear-groups sleep 30 &
    child=$!
    kill "$child"
    child_status=0
    wait "$child" || child_status=$?
    test "$child_status" = 143
  ' >/dev/null 2>&1 || {
    docker_exec "$name" sh -c '
      pid="$(pgrep -xo ttyd)"
      grep -E "^(Uid|Gid|Groups|CapEff|NoNewPrivs):" "/proc/$pid/status"
    ' >&2 || true
    fail "$role fixture did not preserve the reviewed root and unprivileged-child identities"
  }
}

assert_development_scratch_environment() {
  local name="$1"
  local role="$2"
  if ! docker_exec "$name" bash -c '
    set -euo pipefail
    pid="$(pgrep -xo ttyd)"
    environment="$(tr "\0" "\n" < "/proc/$pid/environ")"
    read_value() {
      sed -n "s/^$1=//p" <<<"$environment"
    }

    scratch=/workspace/.remote-dev-tmp
    test "$(read_value TMPDIR)" = "$scratch/tmp"
    test "$(read_value TMP)" = "$scratch/tmp"
    test "$(read_value TEMP)" = "$scratch/tmp"
    test "$(read_value UV_CACHE_DIR)" = "$scratch/uv-cache"
    test "$(read_value UV_TOOL_DIR)" = "$scratch/uv-tools"
    test "$(read_value NPM_CONFIG_CACHE)" = "$scratch/npm-cache"
    test "$(read_value PIP_CACHE_DIR)" = "$scratch/pip-cache"
    test "$(read_value PRE_COMMIT_HOME)" = "$scratch/pre-commit-cache"

    for path in "$scratch" "$scratch/tmp" "$scratch/uv-cache" "$scratch/uv-tools" "$scratch/npm-cache" "$scratch/pip-cache" "$scratch/pre-commit-cache"; do
      test -d "$path"
      test ! -L "$path"
      test "$(stat -c "%u:%g:%a" -- "$path")" = 0:0:700
    done
    test "$(stat -c %d -- "$scratch")" = "$(stat -c %d -- /workspace)"
    test "$(stat -c %d -- "$scratch")" != "$(stat -c %d -- /tmp)"

    export TMPDIR="$scratch/tmp"
    export TMP="$scratch/tmp"
    export TEMP="$scratch/tmp"
    export UV_CACHE_DIR="$scratch/uv-cache"
    export UV_TOOL_DIR="$scratch/uv-tools"
    export NPM_CONFIG_CACHE="$scratch/npm-cache"
    export PIP_CACHE_DIR="$scratch/pip-cache"
    export PRE_COMMIT_HOME="$scratch/pre-commit-cache"
    test "$(python -c "import tempfile; print(tempfile.gettempdir())")" = "$TMPDIR"
    test "$(uv cache dir)" = "$UV_CACHE_DIR"
    test "$(uv tool dir)" = "$UV_TOOL_DIR"
    test "$(npm config get cache)" = "$NPM_CONFIG_CACHE"
    test "$(python -m pip cache dir)" = "$PIP_CACHE_DIR"

    # Exercise physical executable bytes; venv Python may symlink outside /tmp.
    development_probe=""
    noexec_probe=""
    trap '\''rm -rf -- "$development_probe" "$noexec_probe"'\'' EXIT
    development_probe="$(mktemp -d "$TMPDIR/remote-dev-exec-XXXXXX")"
    noexec_probe="$(mktemp -d /tmp/remote-dev-noexec-XXXXXX)"
    python -m venv "$development_probe/venv"
    "$development_probe/venv/bin/python" -c "import sys; assert sys.prefix == sys.argv[1]" "$development_probe/venv"
    cp -- /bin/echo "$development_probe/echo"
    cp -- /bin/echo "$noexec_probe/echo"
    test -f "$development_probe/echo" && test ! -L "$development_probe/echo"
    test -f "$noexec_probe/echo" && test ! -L "$noexec_probe/echo"
    chmod 0700 "$development_probe/echo" "$noexec_probe/echo"
    test "$("$development_probe/echo" development-exec-ok)" = development-exec-ok
    noexec_status=0
    "$noexec_probe/echo" noexec-must-fail >/dev/null 2>&1 || noexec_status=$?
    test "$noexec_status" = 126
  ' >/dev/null 2>&1; then
    docker_exec "$name" sh -c '
      pid="$(pgrep -xo ttyd)"
      tr "\0" "\n" < "/proc/$pid/environ" \
        | grep -E "^(TMPDIR|TMP|TEMP|UV_CACHE_DIR|UV_TOOL_DIR|NPM_CONFIG_CACHE|PIP_CACHE_DIR|PRE_COMMIT_HOME)=" || true
      stat -c "%n %u:%g:%a device=%d" /workspace /workspace/.remote-dev-tmp /tmp 2>/dev/null || true
    ' >&2 || true
    fail "$role fixture development scratch/session environment is invalid"
  fi
}

assert_launcher_has_no_development_scratch() {
  docker_exec "$launcher_name" sh -c '
    set -eu
    pid="$(pgrep -f "[/]usr/local/bin/remote-dev-launcher" | head -n 1)"
    ! tr "\0" "\n" < "/proc/$pid/environ" \
      | grep -Eq "^(TMPDIR|TMP|TEMP|UV_CACHE_DIR|UV_TOOL_DIR|NPM_CONFIG_CACHE|PIP_CACHE_DIR|PRE_COMMIT_HOME)="
    test ! -e /workspace/.remote-dev-tmp
  ' >/dev/null 2>&1 || fail "launcher received development scratch state"
}

assert_launcher_http_security() {
  local mode="$1"
  local status=""
  local -a auth_args=()
  case "$mode" in
    base) ;;
    authenticated) auth_args=(--user "isolation-launcher:$launcher_password") ;;
    *) fail "internal unknown launcher fixture mode" ;;
  esac

  status="$(docker_exec "$launcher_name" curl --silent --output /dev/null --write-out '%{http_code}' \
    http://127.0.0.1:7680/healthz)" \
    || fail "launcher secret-free health endpoint could not be reached"
  [[ "$status" == 200 ]] || fail "launcher secret-free health endpoint returned an unexpected status"

  status="$(docker_exec "$launcher_name" curl --silent --output /dev/null --write-out '%{http_code}' \
    http://127.0.0.1:7680/)" \
    || fail "launcher unauthenticated request could not be evaluated"
  if [[ "$mode" == base ]]; then
    [[ "$status" == 200 ]] || fail "passwordless launcher rejected normal navigation"
  else
    [[ "$status" == 401 ]] || fail "launcher did not enforce Basic authentication"
  fi

  status="$(docker_exec "$launcher_name" curl --silent --output /dev/null --write-out '%{http_code}' \
    "${auth_args[@]}" http://127.0.0.1:7680/unexpected-path)" \
    || fail "launcher path rejection request could not be evaluated"
  [[ "$status" == 404 ]] || fail "launcher did not retain its fixed path boundary"

  status="$(docker_exec "$launcher_name" curl --silent --output /dev/null --write-out '%{http_code}' \
    "${auth_args[@]}" \
    --header 'Origin: http://127.0.0.1:7680' \
    http://127.0.0.1:7680/)" \
    || fail "launcher same-origin request could not be evaluated"
  [[ "$status" == 200 ]] || fail "launcher rejected its same-origin request"

  status="$(docker_exec "$launcher_name" curl --silent --output /dev/null --write-out '%{http_code}' \
    "${auth_args[@]}" \
    --header 'Origin: https://invalid.example' \
    http://127.0.0.1:7680/)" \
    || fail "launcher origin rejection request could not be evaluated"
  [[ "$status" == 403 ]] || fail "launcher did not reject a cross-origin request"

  status="$(docker_exec "$launcher_name" curl --silent --output /dev/null --write-out '%{http_code}' \
    --request POST \
    "${auth_args[@]}" \
    http://127.0.0.1:7680/)" \
    || fail "launcher method rejection request could not be evaluated"
  [[ "$status" == 405 ]] || fail "launcher did not reject a state-changing method"

  docker_exec "$launcher_name" sh -c '
    set -eu
    headers="$(mktemp /tmp/launcher-headers.XXXXXX)"
    trap '\''rm -f -- "$headers"'\'' EXIT
    if test "$1" = authenticated; then
      curl --fail --silent --show-error --dump-header "$headers" --output /dev/null \
        --user "$2:$3" --header "Origin: http://127.0.0.1:7680" \
        http://127.0.0.1:7680/
    else
      curl --fail --silent --show-error --dump-header "$headers" --output /dev/null \
        --header "Origin: http://127.0.0.1:7680" http://127.0.0.1:7680/
    fi
    grep -Fqi -- "$4" "$headers"
  ' sh "$mode" isolation-launcher "$launcher_password" "Content-Security-Policy: default-src 'none'" \
    >/dev/null 2>&1 \
    || fail "launcher response did not retain its restrictive CSP"
}

assert_read_only_rootfs() {
  local name="$1"
  local role="$2"
  docker_exec "$name" sh -c '
    path="/etc/.remote-dev-read-only-probe-$$"
    if printf probe >"$path" 2>/dev/null; then
      rm -f -- "$path"
      exit 1
    fi
  ' >/dev/null 2>&1 || fail "$role fixture unexpectedly permits writes to the immutable root filesystem"
}

assert_antigravity_project_config_state() {
  local project_state="/root/.gemini/config/projects"
  local project_marker="$project_state/.remote-dev-project-state-$run_id"

  docker_exec "$antigravity_name" sh -c '
    set -eu
    test -d /root/.gemini/config
    test ! -L /root/.gemini/config
    test "$(stat -c %a /root/.gemini/config)" = 700
    install -d -m 0777 -- "$1"
    printf "synthetic-project-state\n" >"$2"
    chmod 0666 -- "$2"
    /usr/local/bin/secure-persistent-state
    test "$(stat -c %a "$1")" = 700
    test "$(stat -c %a "$2")" = 600
  ' sh "$project_state" "$project_marker" >/dev/null 2>&1 \
    || fail "Antigravity could not initialize and harden project config under a read-only root"

  record_canary antigravity_invariants "$antigravity_name" \
    "Antigravity project config" "$project_marker"
  assert_path_absent "$codex_name" "Antigravity project config" "$project_marker"
  assert_path_absent "$launcher_name" "Antigravity project config" "$project_marker"
}

readonly hardened_codex_policy_default=$'Inner sandbox: disabled explicitly\nIsolation boundary: outer container\nCodex approval mode: autonomous\nCodex approval policy: never\nMode source: default'
readonly hardened_codex_policy_guarded=$'Inner sandbox: disabled explicitly\nIsolation boundary: outer container\nCodex approval mode: guarded\nProject trust: untrusted (launch-scoped)\nApproval behavior: prompt for commands except explicit exec-policy allows\nMode source: deployment'
readonly hardened_codex_policy_override=$'Inner sandbox: disabled explicitly\nIsolation boundary: outer container\nCodex approval mode: autonomous\nCodex approval policy: never\nMode source: per-launch'
hardened_codex_output=""

run_hardened_codex_assertion() {
  local description="$1"
  shift
  local status=0
  hardened_codex_output="$(docker_exec "$codex_name" "$@" 2>&1)" || status=$?
  if (( status != 0 )); then
    if docker_exec_infrastructure_failure "$status"; then
      fail "$description docker exec failed"
    fi
    printf '%s\n' "${hardened_codex_output:0:32768}" >&2
    fail "$description"
  fi
}

assert_hardened_codex_policy() {
  local description="$1"
  local expected="$2"
  shift 2
  run_hardened_codex_assertion "$description" "$@"
  if [[ "$hardened_codex_output" != "$expected" ]]; then
    printf 'Expected:\n%s\nActual:\n%s\n' "$expected" "$hardened_codex_output" >&2
    fail "$description policy output differs"
  fi
}

assert_hardened_codex_policy_and_doctor() {
  assert_hardened_codex_policy "hardened Codex default policy" \
    "$hardened_codex_policy_default" \
    env -u REMOTE_DEV_CODEX_APPROVAL_MODE run-codex --print-policy
  assert_hardened_codex_policy "hardened Codex guarded deployment policy" \
    "$hardened_codex_policy_guarded" \
    env REMOTE_DEV_CODEX_APPROVAL_MODE=guarded run-codex --print-policy
  assert_hardened_codex_policy "hardened Codex per-launch policy override" \
    "$hardened_codex_policy_override" \
    env REMOTE_DEV_CODEX_APPROVAL_MODE=guarded run-codex --approval-mode autonomous --print-policy
  run_hardened_codex_assertion "hardened Codex diagnostics" \
    env -u REMOTE_DEV_CODEX_APPROVAL_MODE codex-doctor
  for expected in \
    'Inner sandbox: disabled explicitly' \
    'Isolation boundary: outer container' \
    'Codex approval mode: autonomous' \
    'Codex approval policy: never' \
    'Mode source: default' \
    'INFO: danger-full-access disables only the unsupported inner sandbox; the outer container remains the supported isolation boundary.'; do
    grep -Fxq -- "$expected" <<<"$hardened_codex_output" \
      || fail "hardened Codex diagnostics did not retain its default approval contract"
  done
  local policy_project="/workspace/hardening-policy-$run_id"
  docker_exec "$codex_name" install -d -m 0700 -- "$policy_project" >/dev/null 2>&1 \
    || fail "hardened Codex policy fixture could not be prepared"
  run_hardened_codex_assertion "hardened real Codex autonomous launch contract failed" \
    run-codex --approval-mode autonomous --cd "$policy_project" --help
  run_hardened_codex_assertion "hardened real Codex guarded resume contract failed" \
    run-codex --approval-mode guarded --cd "$policy_project" resume --help
  docker_exec "$codex_name" rmdir -- "$policy_project" >/dev/null 2>&1 \
    || fail "hardened Codex policy fixture did not clean up"
}

assert_role_private_agent_guidance() {
  local name="" role="" path="" records=""
  local codex_path=/root/.codex/AGENTS.md
  local antigravity_path=/root/.gemini/config/rules/remote-dev-development-environment.md
  for role in codex antigravity; do
    if [[ "$role" == codex ]]; then
      name="$codex_name" path="$codex_path" records=codex_invariants
    else
      name="$antigravity_name" path="$antigravity_path" records=antigravity_invariants
    fi
    # Startup has not populated native instruction state. Status is passive.
    assert_path_absent "$name" "$role prelaunch guidance" "$path"
    docker_exec "$name" remote-dev-agent-guidance status "$role" \
      | grep -Eq 'Remote Dev guidance: missing$' \
      || fail "$role guidance status did not report missing"
    assert_path_absent "$name" "$role passive guidance" "$path"
    docker_exec "$name" bash -euc '
      rule=/usr/share/remote-dev/agent-rules/development-environment.md
      test "$(stat -c %a "$rule")" = 444
      test "$(stat -c %u "$rule")" = 0
      test "$(stat -c %a /usr/local/bin/remote-dev-agent-guidance)" = 555
      remote-dev-agent-guidance reconcile "$1"
      remote-dev-agent-guidance status "$1" | grep -Eq "Remote Dev guidance: current$"
      before="$(sha256sum "$2")"
      remote-dev-agent-guidance reconcile "$1"
      test "$before" = "$(sha256sum "$2")"
      test "$(stat -c %a "$2")" = 600
    ' _ "$role" "$path" || fail "$role hardened guidance reconciliation failed"
    record_canary "$records" "$name" "$role guidance" "$path"
    assert_path_absent "$launcher_name" "$role guidance" "$path"
  done
  assert_path_absent "$antigravity_name" "Codex guidance" "$codex_path"
  assert_path_absent "$codex_name" "Antigravity guidance" "$antigravity_path"
}

run_hardened_codex_regression() {
  local description="$1"
  shift
  local status=0
  hardened_codex_output="$(docker_exec "$codex_name" "$@" 2>&1)" || status=$?
  if (( status != 0 )); then
    if docker_exec_infrastructure_failure "$status"; then
      return "$status"
    fi
    printf '%s\n' "${hardened_codex_output:0:32768}" >&2
    return "$status"
  fi
  return 0
}

assert_hardened_codex_runtime_regressions() {
  local fixture_root="/workspace/hardening-codex-regressions-$run_id"
  local copy_status=0
  local regression_status=0
  local regression_description=""

  docker_exec "$codex_name" install -d -m 0700 -- "$fixture_root" >/dev/null 2>&1 \
    || fail "hardened Codex regression fixture root could not be prepared"
  # Transfer only the three reviewed synthetic regression sources in one Docker
  # archive stream, keeping their names, bytes and in-container paths unchanged.
  # pipefail rejects a failed host tar as well as a failed/timed-out docker cp.
  {
    tar -cf - -C "$source_root/scripts" -- \
      test-codex-runtime-noexec-staging.py \
      test-remote-dev-context7-runtime-isolation.py \
      test-real-codex-project-trust.py |
      timeout --foreground --kill-after="${docker_exec_kill_after_seconds}s" \
        "${docker_exec_timeout_seconds}s" \
        docker cp - "$codex_name:$fixture_root"
  } >/dev/null 2>&1 || copy_status=$?
  case "$copy_status" in
    0) ;;
    124) fail "Codex regression fixture copy timed out" ;;
    125) fail "Codex regression fixture copy timeout invocation failed" ;;
    137) fail "Codex regression fixture copy required KILL escalation" ;;
    *) fail "Codex regression fixture copy failed" ;;
  esac
  docker_exec "$codex_name" chmod a+r -- \
    "$fixture_root/test-codex-runtime-noexec-staging.py" \
    "$fixture_root/test-remote-dev-context7-runtime-isolation.py" \
    "$fixture_root/test-real-codex-project-trust.py" >/dev/null 2>&1 \
    || fail "hardened Codex regression fixture sources could not be made readable"

  local codex_build_metadata="/usr/share/doc/remote-dev/third_party/CODEX-BUILD.env"
  local expected_codex_release_tag=""
  expected_codex_release_tag="$(docker_exec "$codex_name" awk '
    BEGIN { prefix = "CODEX_RELEASE_TAG="; count = 0 }
    index($0, prefix) == 1 {
      count++
      value = substr($0, length(prefix) + 1)
    }
    END {
      if (count == 0) {
        print "CODEX_RELEASE_TAG entry is missing" > "/dev/stderr"
        exit 1
      }
      if (count > 1) {
        print "CODEX_RELEASE_TAG entry appears more than once" > "/dev/stderr"
        exit 1
      }
      if (value == "") {
        print "CODEX_RELEASE_TAG value is empty" > "/dev/stderr"
        exit 1
      }
      print value
    }
  ' "$codex_build_metadata")" \
    || fail "hardened Codex build metadata is missing, unreadable, or invalid"

  if run_hardened_codex_regression "hardened Codex noexec staging regression failed" \
    env REMOTE_DEV_CODEX_RUNTIME_MANAGER=/usr/local/bin/remote-dev-codex-runtime \
      python "$fixture_root/test-codex-runtime-noexec-staging.py"; then
    :
  else
    regression_status=$?
    regression_description="hardened Codex noexec staging regression failed"
  fi
  if (( regression_status == 0 )); then
    if run_hardened_codex_regression "hardened real Codex project-trust regression failed" \
      env REMOTE_DEV_BUNDLED_CODEX=/usr/local/bin/codex \
      python "$fixture_root/test-real-codex-project-trust.py" "$expected_codex_release_tag"; then
      :
    else
      regression_status=$?
      regression_description="hardened real Codex project-trust regression failed"
    fi
  fi
  if (( regression_status == 0 )); then
    if run_hardened_codex_regression "hardened Context7 runtime isolation regression failed" \
      env REMOTE_DEV_CONTEXT7_DEVICE_LOGIN_HELPER=/usr/local/bin/remote-dev-context7-device-login \
      python "$fixture_root/test-remote-dev-context7-runtime-isolation.py"; then
      :
    else
      regression_status=$?
      regression_description="hardened Context7 runtime isolation regression failed"
    fi
  fi
  docker_exec "$codex_name" rm -rf -- "$fixture_root" >/dev/null 2>&1 \
    || fail "hardened Codex regression fixtures did not clean up"
  if (( regression_status != 0 )); then
    if docker_exec_infrastructure_failure "$regression_status"; then
      fail "hardened Codex regression docker exec failed"
    fi
    fail "$regression_description"
  fi
  wait_for_health_command "$codex_name"
}

assert_agent_ttyd_security() {
  local name="$1"
  local role="$2"
  local username="$3"
  local port="$4"
  local expected_password="$5"
  local rejected_password="$6"
  local status=""

  docker_exec "$name" remote-dev-healthcheck >/dev/null 2>&1 \
    || fail "$role credential-independent health check failed under hardening"
  status="$(docker_exec "$name" curl --silent --output /dev/null --write-out '%{http_code}' \
    "http://127.0.0.1:$port/")" \
    || fail "$role unauthenticated ttyd request could not be evaluated"
  [[ "$status" == 401 ]] || fail "$role ttyd accepted an unauthenticated request"
  status="$(docker_exec "$name" curl --silent --output /dev/null --write-out '%{http_code}' \
    --user "$username:$expected_password" "http://127.0.0.1:$port/")" \
    || fail "$role authenticated ttyd request could not be evaluated"
  [[ "$status" == 200 ]] || fail "$role ttyd rejected its synthetic credential"
  status="$(docker_exec "$name" curl --silent --output /dev/null --write-out '%{http_code}' \
    --user "$username:$rejected_password" "http://127.0.0.1:$port/")" \
    || fail "$role cross-role credential rejection could not be evaluated"
  [[ "$status" == 401 ]] || fail "$role ttyd accepted the other role's synthetic credential"
  docker_exec "$name" bash -c '
    set -eu
    pid="$(pgrep -xo ttyd)"
    argv="$(tr "\\0" "\\n" < "/proc/$pid/cmdline")"
    grep -Fxq -- --check-origin <<<"$argv"
    max_clients="$(awk '\''$0 == "--max-clients" { getline; print; exit }'\'' <<<"$argv")"
    test "$max_clients" = 1
    index_path="$(awk '\''$0 == "--index" { getline; print; exit }'\'' <<<"$argv")"
    test "$index_path" = /usr/share/remote-dev/ttyd/index.html
    grep -Fxq -- --credential <<<"$argv"
  ' >/dev/null 2>&1 \
    || fail "$role ttyd did not retain its hardened authentication/origin/client-limit/index arguments"
}

# Use native mise state and a template requiring trust, as in Phase 0.
# Both roles see byte-identical config at the same in-container path.
assert_mise_trust_state() {
  local name="$1"
  local action="$2"
  local expected="$3"
  local rootfs_before=""
  local rootfs_after=""
  local output=""
  local role=""
  local timer_started=0
  local before_diff_seconds=0
  local execution_seconds=0
  local after_diff_seconds=0
  case "$name" in
    "$codex_name") role=codex ;;
    "$antigravity_name") role=antigravity ;;
    *) fail "native mise state check targeted an unknown role fixture" ;;
  esac
  timer_started=$SECONDS
  rootfs_before="$(docker diff "$name")" \
    || fail "native mise $role $action/$expected pre-action docker diff failed"
  before_diff_seconds=$(( SECONDS - timer_started ))
  timer_started=$SECONDS
  if ! output="$(docker_exec "$name" bash -c '
    set -euo pipefail
    test "${MISE_STATE_DIR+x}" != x
    test "$HOME" = /root
    test -d /root/.local/state/mise
    test ! -L /root/.local/state/mise
    test -w /root/.local/state/mise
    test "$(stat -c %a /root/.local/state/mise)" = 700
    awk '\''$2 == "/root/.local/state/mise" { found=1 } END { exit !found }'\'' /proc/mounts
    test "$MISE_DATA_DIR" = /opt/remote-dev/mise
    test "$MISE_CACHE_DIR" = /opt/remote-dev/mise-cache
    test "$MISE_NOT_FOUND_AUTO_INSTALL" = false
    test "$MISE_NOT_FOUND_SYSTEM_FALLBACK" = false
    project=/workspace/mise-trust-fixture
    version="$(sed -nE "s/^python = \[\"(3[.]14[.][0-9]+)\", \"3[.]15[.][0-9]+\"\]$/\1/p" /etc/mise/config.toml)"
    test -n "$version"
    if test "$1" = prepare; then
      test ! -e "$project"
      mkdir "$project"
      cat > "$project/mise.toml" <<EOF
[tools]
python = "$version"
[env]
PROBE = "{{ exec(command='\''touch /workspace/mise-trust-fixture/executed'\'') }}"
EOF
    fi
    cd "$project"
    snapshot_state() {
      find /root/.local/state/mise -mindepth 1 -printf "%P %y %s %T@ %C@ %l\n" | LC_ALL=C sort
    }
    case "$1" in
      prepare|observe) ;;
      trust|untrust)
        before="$(snapshot_state)"
        # Checked against the pinned binary help; never trust a parent or real repo.
        if test "$1" = trust; then
          mise trust "$project/mise.toml" > action-output 2>&1 || { cat action-output; exit 1; }
        else
          mise trust --untrust "$project/mise.toml" > action-output 2>&1 || { cat action-output; exit 1; }
        fi
        test "$before" != "$(snapshot_state)"
        ! grep -Fq "Read-only file system" action-output
        ;;
      *) exit 2 ;;
    esac
    rm -f executed
    if test "$2" = trusted; then
      python --version > resolution-output 2>&1 || { cat resolution-output; exit 1; }
      grep -Fxq "Python $version" resolution-output
      test -f executed
    else
      if python --version > resolution-output 2>&1; then exit 1; fi
      grep -Fq "not trusted" resolution-output
      test ! -e executed
    fi
    ! grep -Fq "Read-only file system" resolution-output
  ' bash "$action" "$expected" 2>&1)"; then
    printf '%s\n' "$output" >&2  # Only synthetic fixture output.
    fail "native mise state $action/$expected failed"
  fi
  execution_seconds=$(( SECONDS - timer_started ))
  timer_started=$SECONDS
  rootfs_after="$(docker diff "$name")" \
    || fail "native mise $role $action/$expected post-action docker diff failed"
  after_diff_seconds=$(( SECONDS - timer_started ))
  assert_equal "mise action rootfs changes" "$rootfs_before" "$rootfs_after"
  printf 'CI TIMING mise-trust-state/%s/%s/%s: before-diff=%ss exec=%ss after-diff=%ss\n' \
    "$role" "$action" "$expected" \
    "$before_diff_seconds" "$execution_seconds" "$after_diff_seconds"
}

assert_project_toolchain_workflow() {
  local name="$1"
  local role="$2"
  local output=""
  local status=0
  output="$(docker_exec "$name" bash -c '
    set -euo pipefail
    pid="$(pgrep -xo ttyd)"
    environment="$(tr "\0" "\n" < "/proc/$pid/environ")"
    read_value() {
      sed -n "s/^$1=//p" <<<"$environment"
    }
    export TMPDIR="$(read_value TMPDIR)"
    export TMP="$(read_value TMP)"
    export TEMP="$(read_value TEMP)"
    export UV_CACHE_DIR="$(read_value UV_CACHE_DIR)"
    export UV_TOOL_DIR="$(read_value UV_TOOL_DIR)"
    export NPM_CONFIG_CACHE="$(read_value NPM_CONFIG_CACHE)"
    export PIP_CACHE_DIR="$(read_value PIP_CACHE_DIR)"
    export PRE_COMMIT_HOME="$(read_value PRE_COMMIT_HOME)"

    project="/workspace/hardening-toolchain"
    rm -rf -- "$project"
    mkdir -p "$project/local-dependency"
    cd "$project"

    printf "value = 1\n" > module.py
    printf "from module import value\nassert value == 1\n" > test_module.py
    python -m py_compile module.py test_module.py
    python test_module.py
    global_python="$(command -v python)"
    global_prefix="$(python -c "import sys; print(sys.prefix)")"
    python -m venv .venv
    test "$(command -v python)" = "$global_python"
    test "$(python -c "import sys; print(sys.prefix)")" = "$global_prefix"
    # Existing environments and project metadata do not activate themselves.
    mkdir -p venv
    printf "REMOTE_DEV_ENV_MUST_NOT_BE_SOURCED=1\n" > .env
    printf "[project]\nname = \"synthetic\"\nversion = \"1.0.0\"\n" > pyproject.toml
    bash --login -c '\''test "$(command -v python)" = "$1"; test -z "${REMOTE_DEV_ENV_MUST_NOT_BE_SOURCED:-}"'\'' _ "$global_python"
    site_packages="$(.venv/bin/python -c "import sysconfig; print(sysconfig.get_path(\"purelib\"))")"
    printf "print(42)\n" > "$site_packages/remote_dev_project_probe.py"
    test "$(.venv/bin/python -m remote_dev_project_probe)" = 42
    python -c "import importlib.util; assert importlib.util.find_spec(\"remote_dev_project_probe\") is None"
    (
      source .venv/bin/activate
      test "$(command -v python)" = "$project/.venv/bin/python"
      test "$(python -m remote_dev_project_probe)" = 42
    )
    test "$(command -v python)" = "$global_python"
    test "$(python -c "import sys; print(sys.prefix)")" = "$global_prefix"
    .venv/bin/python -c "import sys; assert sys.prefix.endswith(\"/.venv\")"
    uv venv --offline .uv-venv >/dev/null

    printf '\''{"name":"remote-dev-local-dependency","version":"1.0.0","main":"index.js","bin":{"remote-dev-node-probe":"cli.js"}}\n'\'' \
      > local-dependency/package.json
    printf '\''module.exports = 42;\n'\'' > local-dependency/index.js
    printf '\''#!/usr/bin/env node\nif (require("./index.js") !== 42) process.exit(1); console.log("node-local-ok");\n'\'' > local-dependency/cli.js
    chmod 0755 local-dependency/cli.js
    printf '\''{"name":"remote-dev-toolchain-smoke","version":"1.0.0","private":true,"scripts":{"test":"remote-dev-node-probe"}}\n'\'' \
      > package.json
    npm install --offline --ignore-scripts --no-audit --no-fund ./local-dependency >/dev/null
    node -e '\''if (require("remote-dev-local-dependency") !== 42) process.exit(1)'\''
    ! command -v remote-dev-node-probe >/dev/null
    test "$(npm test --silent)" = node-local-ok
    ! command -v remote-dev-node-probe >/dev/null
    test "$(command -v python)" = "$global_python"
    test -d "$NPM_CONFIG_CACHE"
    test -d "$UV_CACHE_DIR"
    test "$(python -m pip cache dir)" = "$PIP_CACHE_DIR"
    test "$(python -c "import tempfile; print(tempfile.gettempdir())")" = "$TMPDIR"

    printf '\''#include <stdio.h>\nint main(void) { return puts("ok") < 0; }\n'\'' > smoke.c
    printf '\''smoke: smoke.c\n\t$(CC) -Wall -Wextra -Werror -o $@ $<\n'\'' > Makefile
    make >/dev/null
    test "$(./smoke)" = ok

    git init -q
    git config user.name "Synthetic Test"
    git config user.email "synthetic@example.invalid"
    git add module.py test_module.py package.json package-lock.json smoke.c Makefile
    git status --porcelain | grep -q .

    socket="hardening-toolchain"
    tmux -L "$socket" new-session -d -s hardening "sleep 30"
    tmux -L "$socket" has-session -t hardening
    tmux -L "$socket" list-sessions | grep -q '\''^hardening:'\''
    tmux -L "$socket" kill-server
  ' 2>&1)" || status=$?
  if (( status != 0 )); then
    if docker_exec_infrastructure_failure "$status"; then
      fail "hardened $role fixture toolchain docker exec failed"
    fi
    printf '%s\n' "${output:0:32768}" >&2
    fail "hardened $role fixture could not complete the offline development-toolchain workflow"
  fi
  wait_for_health_command "$name"
}

# Run all eight independent rootless fixture processes through one Docker exec.
# Keep a per-child timeout and fail-fast message.
assert_hardened_antigravity_host_fixtures() {
  local fixture_root="/workspace/hardening-antigravity-fixtures"
  local fixture_tmp="$fixture_root/tmp"
  local copy_status=0
  local output=""
  local status=0
  docker_exec "$antigravity_name" install -d -m 0755 \
    "$fixture_root/scripts" "$fixture_tmp" >/dev/null 2>&1 \
    || fail "hardened Antigravity fixture roots could not be prepared"
  docker_exec "$antigravity_name" chown 65534:65534 "$fixture_tmp" >/dev/null 2>&1 \
    || fail "Antigravity unprivileged fixture staging ownership could not be prepared"
  docker_exec "$antigravity_name" chmod 0700 "$fixture_tmp" >/dev/null 2>&1 \
    || fail "Antigravity unprivileged fixture staging mode could not be prepared"
  timeout --foreground --kill-after="${docker_exec_kill_after_seconds}s" \
    "${docker_exec_timeout_seconds}s" \
    docker cp "$source_root/scripts/." "$antigravity_name:$fixture_root/scripts" \
    >/dev/null 2>&1 || copy_status=$?
  case "$copy_status" in
    0) ;;
    124) fail "Antigravity fixture copy timed out" ;;
    125) fail "Antigravity fixture copy timeout invocation failed" ;;
    137) fail "Antigravity fixture copy required KILL escalation" ;;
    *) fail "Antigravity fixture copy failed" ;;
  esac
  docker_exec "$antigravity_name" chmod -R a+rX "$fixture_root/scripts" >/dev/null 2>&1 \
    || fail "Antigravity copied fixture sources could not be made readable"

  # Outer cap allows eight separate 30s budgets plus Docker overhead.
  # The host never invokes the test scripts with elevated privileges.
  output="$(timeout --foreground --kill-after=5s 270s \
    docker exec -i --user 65534:65534 "$antigravity_name" env \
      TMPDIR="$fixture_tmp" \
      TMP="$fixture_tmp" \
      TEMP="$fixture_tmp" \
      UV_CACHE_DIR="$fixture_tmp" \
      UV_TOOL_DIR="$fixture_tmp" \
      NPM_CONFIG_CACHE="$fixture_tmp" \
      PIP_CACHE_DIR="$fixture_tmp" \
      PRE_COMMIT_HOME="$fixture_tmp" \
      bash -s -- "$fixture_root" 2>&1 <<'ANTIGRAVITY_FIXTURE_BATCH'
set -euo pipefail
fixture_root="$1"
run_fixture() {
  local description="$1"
  shift
  local status=0
  timeout --foreground --kill-after=5s 30s "$@" || status=$?
  if (( status != 0 )); then
    printf 'ERROR: %s (exit %s)\n' "$description" "$status" >&2
    exit "$status"
  fi
}
run_fixture "Antigravity runtime/admission fixture failed under hardening" \
  bash "$fixture_root/scripts/test-antigravity-runtime-policy-neutral.sh"
run_fixture "Antigravity security fixture failed under hardening" \
  bash "$fixture_root/scripts/test-antigravity-security-regressions.sh"
run_fixture "Antigravity repair fixture failed under hardening" \
  bash "$fixture_root/scripts/test-antigravity-repair-download-hardening.sh"
run_fixture "Antigravity private-staging fixture failed under hardening" \
  bash "$fixture_root/scripts/test-antigravity-staging-wrappers.sh"
run_fixture "Antigravity installer-origin fixture failed under hardening" \
  bash "$fixture_root/scripts/test-antigravity-redirects.sh"
run_fixture "Antigravity OAuth fixture failed under hardening" \
  python "$fixture_root/scripts/test-antigravity-oauth.py"
run_fixture "Antigravity picker fixture failed under hardening" \
  python "$fixture_root/scripts/test-antigravity-picker.py"
run_fixture "Antigravity resume helper fixture failed under hardening" \
  bash "$fixture_root/scripts/test-run-antigravity-picker.sh"
ANTIGRAVITY_FIXTURE_BATCH
  )" || status=$?
  if (( status != 0 )); then
    printf '%s\n' "${output:0:32768}" >&2
    case "$status" in
      124) fail "Antigravity fixture batch timed out" ;;
      125) fail "Antigravity fixture batch timeout invocation failed" ;;
      137) fail "Antigravity fixture batch required KILL escalation" ;;
      *) fail "Antigravity hardened fixture batch failed" ;;
    esac
  fi

  docker_exec "$antigravity_name" rm -rf -- "$fixture_root" "$fixture_tmp" >/dev/null 2>&1 \
    || fail "Antigravity hardened fixtures did not clean up"
  wait_for_health_command "$antigravity_name"
}

assert_distinct_agent_sources() {
  local codex_sources antigravity_sources source name
  codex_sources="$(docker inspect --format '{{json .Mounts}}' "$codex_name" | jq -r '.[] | select(.Type == "bind") | .Source')"
  antigravity_sources="$(docker inspect --format '{{json .Mounts}}' "$antigravity_name" | jq -r '.[] | select(.Type == "bind") | .Source')"
  while IFS= read -r source; do
    [[ -z "$source" ]] && continue
    if grep -Fxq -- "$source" <<<"$antigravity_sources"; then
      if (( ${#exchange_args[@]} )) && [[ "$source" == "$test_root/exchange" ]]; then
        for name in "$codex_name" "$antigravity_name"; do
          docker inspect --format '{{json .Mounts}}' "$name" | jq -e --arg source "$source" '
            [.[] | select(.Source == $source)] |
            length == 1 and .[0].Type == "bind" and .[0].Destination == "/exchange"
            and .[0].RW == true and .[0].Propagation == "rprivate"
          ' >/dev/null || fail "exchange is not the exact allowed shared mount"
        done
        continue
      fi
      fail "Codex and Antigravity fixtures share a writable/private mount source"
    fi
  done <<<"$codex_sources"
}

assert_path_exists() {
  local name="$1"
  local category="$2"
  local path="$3"
  docker_exec "$name" test -e "$path" >/dev/null 2>&1 \
    || fail "$category is unavailable at ${path%/*} in its owning fixture"
}

assert_path_absent() {
  local name="$1"
  local category="$2"
  local path="$3"
  local output=""
  local status=0
  output="$(docker_exec "$name" sh -c '
    if test ! -e "$1"; then
      printf absent
      exit 0
    fi
    printf present
    exit 1
  ' sh "$path" 2>&1)" || status=$?
  case "$status:$output" in
    0:absent) return 0 ;;
    1:present) fail "$category is visible at ${path%/*} outside its owning fixture" ;;
    124:*|125:*|137:*) fail "$category absence could not be checked because docker exec failed" ;;
    *) fail "$category absence could not be verified outside its owning fixture" ;;
  esac
}

write_owned_marker() {
  local name="$1"
  local category="$2"
  local path="$3"
  docker_exec "$name" sh -c 'umask 077; printf "%s\n" "$2" > "$1"' \
    sh "$path" "synthetic-write-$run_id" >/dev/null 2>&1 \
    || fail "$category is not writable at ${path%/*} in its owning fixture"
}

measure_canary() {
  local name="$1"
  local category="$2"
  local path="$3"
  local measurement=""
  measurement="$(docker_exec "$name" sh -c '
    set -eu
    test -f "$1"
    size="$(wc -c < "$1" | tr -d "[:space:]")"
    digest="$(sha256sum -- "$1" | awk "{print \$1}")"
    case "$size:$digest" in
      [0-9]*:[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]*) ;;
      *) exit 1 ;;
    esac
    printf "%s:%s" "$size" "$digest"
  ' sh "$path")" || fail "$category cannot be measured at ${path%/*}"
  [[ "$measurement" =~ ^[0-9]+:[0-9a-f]{64}$ ]] \
    || fail "$category returned an invalid synthetic measurement"
  printf '%s\n' "$measurement"
}

assert_antigravity_missing_runtime_rejection() {
  local output=""
  local status=0
  output="$(docker_exec "$antigravity_name" run-antigravity 2>&1)" || status=$?
  if (( status == 0 )); then
    fail "missing synthetic Antigravity runtime unexpectedly launched"
  fi
  if (( status == 124 || status == 125 || status == 126 || status == 127 || status == 137 )); then
    fail "Antigravity rejection command could not execute"
  fi
  (( status == 1 )) || fail "missing synthetic Antigravity runtime returned an unexpected status"
  grep -Fq -- 'ERROR: Antigravity is absent, damaged or incomplete at the canonical path:' <<<"$output" \
    || fail "Antigravity rejection did not report the expected admission state"
}

record_canary() {
  local records_name="$1"
  local name="$2"
  local category="$3"
  local path="$4"
  local measurement=""
  measurement="$(measure_canary "$name" "$category" "$path")"
  case "$records_name" in
    codex_invariants) codex_invariants+=("$category|$path|$measurement") ;;
    antigravity_invariants) antigravity_invariants+=("$category|$path|$measurement") ;;
    *) fail "internal unknown synthetic invariant collection" ;;
  esac
}

verify_canaries() {
  local records_name="$1"
  local name="$2"
  local record category path expected actual
  local -a records=()
  case "$records_name" in
    codex_invariants) records=("${codex_invariants[@]}") ;;
    antigravity_invariants) records=("${antigravity_invariants[@]}") ;;
    *) fail "internal unknown synthetic invariant collection" ;;
  esac
  for record in "${records[@]}"; do
    IFS='|' read -r category path expected <<<"$record"
    actual="$(measure_canary "$name" "$category" "$path")"
    assert_equal "$category synthetic canary" "$expected" "$actual"
  done
}

assert_role_private_development_scratch() {
  local codex_marker="/workspace/.remote-dev-tmp/.codex-scratch-$run_id"
  local antigravity_marker="/workspace/.remote-dev-tmp/.antigravity-scratch-$run_id"

  write_owned_marker "$codex_name" "Codex development scratch" "$codex_marker"
  write_owned_marker "$antigravity_name" "Antigravity development scratch" "$antigravity_marker"
  record_canary codex_invariants "$codex_name" "Codex development scratch marker" "$codex_marker"
  record_canary antigravity_invariants "$antigravity_name" \
    "Antigravity development scratch marker" "$antigravity_marker"
  assert_path_absent "$antigravity_name" "Codex development scratch marker" "$codex_marker"
  assert_path_absent "$codex_name" "Antigravity development scratch marker" "$antigravity_marker"
  assert_path_absent "$launcher_name" "Codex development scratch marker" "$codex_marker"
  assert_path_absent "$launcher_name" "Antigravity development scratch marker" "$antigravity_marker"
}

start_tmux_fixture() {
  local name="$1"
  local role="$2"
  local socket="isolation-${role}-${run_id#remote-dev-isolation.}"
  local session="isolation-${role}"
  docker_exec "$name" tmux -L "$socket" new-session -d -s "$session" 'sleep 300' >/dev/null 2>&1 \
    || fail "$role fixture could not create its tmux socket"
  docker_exec "$name" test -S "/tmp/tmux-0/$socket" >/dev/null 2>&1 \
    || fail "$role tmux socket was not private to its /tmp"
  printf '%s\n' "$socket"
}

assert_tmux_socket_private() {
  local owner="$1"
  local socket="$2"
  local category="$3"
  for observer in "$launcher_name" "$codex_name" "$antigravity_name"; do
    [[ "$observer" == "$owner" ]] && continue
    assert_path_absent "$observer" "$category tmux socket" "/tmp/tmux-0/$socket"
  done
}

assert_dev_shm_private() {
  local owner="$1"
  local role="$2"
  local marker
  local path
  local observer

  marker="$(marker_name "${role}-dev-shm")"
  path="/dev/shm/$marker"
  docker_exec "$owner" sh -c '
    set -eu
    umask 077
    printf "%s\\n" "$1" >"$2"
    test "$(cat -- "$2")" = "$1"
  ' sh "$marker" "$path" >/dev/null 2>&1 \
    || fail "$role fixture could not write and verify its private /dev/shm canary"
  for observer in "$launcher_name" "$codex_name" "$antigravity_name"; do
    [[ "$observer" == "$owner" ]] && continue
    assert_path_absent "$observer" "$role /dev/shm canary" "$path"
  done
}

declare -a codex_targets=(
  /workspace
  /root/.codex
  /root/.codex/.remote-dev-context7
  /root/.local/share/remote-dev/codex-runtime
  /root/.local/state/mise
  /root/.config/gh
  /root/.config/git
  /root/.ssh
)
declare -a antigravity_targets=(
  /workspace
  /root/.local/bin
  /root/.local/share/remote-dev/antigravity
  /root/.gemini/antigravity-cli
  /root/.gemini/config
  /root/.local/state/mise
  /root/.config/gh
  /root/.config/git
  /root/.ssh
)
declare -a codex_categories=(workspace agent context7 runtime mise gh git ssh)
declare -a antigravity_categories=(workspace bin runtime vendor config mise gh git ssh)
declare -a codex_markers=()
declare -a antigravity_markers=()
declare -a codex_invariants=()
declare -a antigravity_invariants=()

python3 "$source_root/scripts/init-data-layout.py" --root "$test_root" --include-antigravity >/dev/null

for index in "${!codex_categories[@]}"; do
  category="${codex_categories[$index]}"
  marker="$(marker_name "codex-$category")"
  codex_markers[index]="$marker"
  if [[ "$category" == mise ]]; then
    make_marker "$test_root/state/codex/mise" "$marker"
  elif [[ "$category" == context7 ]]; then
    make_marker "$test_root/codex/agent/.remote-dev-context7" "$marker"
  else
    make_marker "$test_root/codex/$category" "$marker"
  fi
done
for index in "${!antigravity_categories[@]}"; do
  category="${antigravity_categories[$index]}"
  marker="$(marker_name "antigravity-$category")"
  antigravity_markers[index]="$marker"
  if [[ "$category" == mise ]]; then
    make_marker "$test_root/state/antigravity/mise" "$marker"
  else
    make_marker "$test_root/antigravity/$category" "$marker"
  fi
done
prepare_synthetic_codex_runtime_source
printf 'capability-probe\n' >"$test_root/codex/workspace/.hardening-capability-probe"
printf 'capability-probe\n' >"$test_root/antigravity/workspace/.hardening-capability-probe"
chmod 0711 -- "$test_root/antigravity/workspace"
launcher_password="synthetic-launcher-$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
codex_password="synthetic-codex-$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
antigravity_password="synthetic-antigravity-$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
[[ "$launcher_password" != "$codex_password" \
   && "$launcher_password" != "$antigravity_password" \
   && "$codex_password" != "$antigravity_password" ]] \
  || fail "synthetic browser passwords are not distinct"

prepare_network_name || fail "fixture network name is already owned by another resource"
if ! network_id="$(docker network create --label "$ownership_label=$run_id" "$network_name")"; then
  network_id="$(capture_owned_network_id || true)"
  fail "failed to create fixture network"
fi
[[ "$(docker network inspect --format '{{.Id}}' "$network_name")" == "$network_id" \
   && "$(network_label "$network_name")" == "$run_id" ]] \
  || fail "fixture network ownership could not be verified"

start_launcher() {
  local mode="${1:-base}"
  local -a launcher_auth_args=()
  case "$mode" in
    base)
      launcher_auth_args=(--env ALLOW_INSECURE_WEB=1)
      ;;
    authenticated)
      launcher_auth_args=(
        --env ALLOW_INSECURE_WEB=0
        --env WEB_USERNAME=isolation-launcher
        --env "WEB_PASSWORD=$launcher_password"
      )
      ;;
    *) fail "internal unknown launcher fixture mode" ;;
  esac
  prepare_container_name "$launcher_name" || fail "launcher fixture name is already owned by another resource"
  if ! launcher_id="$(docker run -d --name "$launcher_name" \
    --label "$ownership_label=$run_id" \
    --network "$network_name" \
    --ipc private \
    --read-only \
    --user 65532:65532 \
    --cap-drop ALL \
    --pids-limit 64 \
    --security-opt no-new-privileges:true \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 \
    --tmpfs /run:rw,noexec,nosuid,nodev,size=16m,mode=755 \
    --env REMOTE_DEV_ROLE=launcher \
    --env REMOTE_DEV_START_MODE=menu \
    --env WEB_CHECK_ORIGIN=1 \
    --env WEB_PORT=7680 \
    "${launcher_auth_args[@]}" \
    "$image_id")"; then
    launcher_id="$(capture_owned_container_id "$launcher_name" || true)"
    fail "failed to start launcher fixture"
  fi
  [[ "$(docker container inspect --format '{{.Id}}' "$launcher_name")" == "$launcher_id" \
     && "$(container_label "$launcher_name")" == "$run_id" ]] \
    || fail "launcher fixture ownership could not be verified"
}

start_codex() {
  prepare_container_name "$codex_name" || fail "Codex fixture name is already owned by another resource"
  if ! codex_id="$(docker run -d --name "$codex_name" \
    --label "$ownership_label=$run_id" \
    --network none \
    --ipc private \
    --read-only \
    --cap-drop ALL \
    --cap-add CHOWN \
    --cap-add DAC_OVERRIDE \
    --cap-add FOWNER \
    --cap-add KILL \
    --cap-add SETGID \
    --cap-add SETUID \
    --pids-limit 1024 \
    --security-opt no-new-privileges:true \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777 \
    --tmpfs /run:rw,exec,nosuid,nodev,size=1536m,mode=755 \
    --env REMOTE_DEV_ROLE=codex \
    --env WORKSPACE=/workspace \
    --env CODEX_HOME=/root/.codex \
    --env REMOTE_DEV_CODEX_RUNTIME_ROOT=/root/.local/share/remote-dev/codex-runtime \
    --env GH_CONFIG_DIR=/root/.config/gh \
    --env GIT_CONFIG_GLOBAL=/root/.config/git/config \
    --env WEB_USERNAME=codex \
    --env "WEB_PASSWORD=$codex_password" \
    --env WEB_MAX_CLIENTS=1 \
    --env WEB_CHECK_ORIGIN=1 \
    --env WEB_PORT=7681 \
    "${exchange_args[@]}" \
    --mount "type=bind,src=$test_root/codex/workspace,dst=/workspace" \
    --mount "type=bind,src=$test_root/codex/agent,dst=/root/.codex" \
    --mount "type=bind,src=$test_root/codex/runtime,dst=/root/.local/share/remote-dev/codex-runtime" \
    --mount "type=bind,src=$test_root/state/codex/browser,dst=/opt/remote-dev/playwright-browsers" \
    --mount "type=bind,src=$test_root/state/codex/mise,dst=/root/.local/state/mise" \
    --mount "type=bind,src=$test_root/codex/gh,dst=/root/.config/gh" \
    --mount "type=bind,src=$test_root/codex/git,dst=/root/.config/git" \
    --mount "type=bind,src=$test_root/codex/ssh,dst=/root/.ssh" \
    "$image_id")"; then
    codex_id="$(capture_owned_container_id "$codex_name" || true)"
    fail "failed to start Codex fixture"
  fi
  [[ "$(docker container inspect --format '{{.Id}}' "$codex_name")" == "$codex_id" \
     && "$(container_label "$codex_name")" == "$run_id" ]] \
    || fail "Codex fixture ownership could not be verified"
}

start_antigravity() {
  prepare_container_name "$antigravity_name" || fail "Antigravity fixture name is already owned by another resource"
  if ! antigravity_id="$(docker run -d --name "$antigravity_name" \
    --label "$ownership_label=$run_id" \
    --network none \
    --ipc private \
    --read-only \
    --cap-drop ALL \
    --cap-add CHOWN \
    --cap-add DAC_OVERRIDE \
    --cap-add FOWNER \
    --cap-add KILL \
    --cap-add SETGID \
    --cap-add SETUID \
    --pids-limit 1024 \
    --security-opt no-new-privileges:true \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777 \
    --tmpfs /run:rw,noexec,nosuid,nodev,size=64m,mode=755 \
    --env REMOTE_DEV_ROLE=antigravity \
    --env REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY=1 \
    --env AGY_CLI_DISABLE_AUTO_UPDATE=true \
    --env WORKSPACE=/workspace \
    --env GH_CONFIG_DIR=/root/.config/gh \
    --env GIT_CONFIG_GLOBAL=/root/.config/git/config \
    --env WEB_USERNAME=antigravity \
    --env "WEB_PASSWORD=$antigravity_password" \
    --env WEB_MAX_CLIENTS=1 \
    --env WEB_CHECK_ORIGIN=1 \
    --env WEB_PORT=7682 \
    "${exchange_args[@]}" \
    --mount "type=bind,src=$test_root/antigravity/workspace,dst=/workspace" \
    --mount "type=bind,src=$test_root/antigravity/bin,dst=/root/.local/bin" \
    --mount "type=bind,src=$test_root/antigravity/runtime,dst=/root/.local/share/remote-dev/antigravity" \
    --mount "type=bind,src=$test_root/antigravity/vendor,dst=/root/.gemini/antigravity-cli" \
    --mount "type=bind,src=$test_root/antigravity/config,dst=/root/.gemini/config" \
    --mount "type=bind,src=$test_root/state/antigravity/browser,dst=/opt/remote-dev/playwright-browsers" \
    --mount "type=bind,src=$test_root/state/antigravity/mise,dst=/root/.local/state/mise" \
    --mount "type=bind,src=$test_root/antigravity/gh,dst=/root/.config/gh" \
    --mount "type=bind,src=$test_root/antigravity/git,dst=/root/.config/git" \
    --mount "type=bind,src=$test_root/antigravity/ssh,dst=/root/.ssh" \
    "$image_id")"; then
    antigravity_id="$(capture_owned_container_id "$antigravity_name" || true)"
    fail "failed to start Antigravity fixture"
  fi
  [[ "$(docker container inspect --format '{{.Id}}' "$antigravity_name")" == "$antigravity_id" \
     && "$(container_label "$antigravity_name")" == "$run_id" ]] \
    || fail "Antigravity fixture ownership could not be verified"
}

# One-off acceptance on the integration branch. Only the disposable private
# mise bind is writable during acquisition. The role containers stay offline.
for role in codex antigravity; do
  for command in 'install 1.27.4' 'update'; do
    read -r -a args <<<"$command"
    timeout --foreground --kill-after=5s 330s docker run --rm --read-only \
      --network bridge --cap-drop ALL --security-opt no-new-privileges:true \
      --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777 \
      --env "REMOTE_DEV_ROLE=$role" --env REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY=1 \
      --mount "type=bind,src=$test_root/state/$role/mise,dst=/root/.local/state/mise" \
      --entrypoint /bin/bash "$image_id" -ec '
        stat -c "%n: %u:%g %a" /root /root/.local /root/.local/state /root/.local/state/mise
        exec /usr/local/bin/remote-dev-tools "$@"
      ' go-probe "${args[@]}"
  done
done
ci_phase_checkpoint "fixture-preparation"
start_launcher base
start_codex
start_antigravity
for name in "$launcher_name" "$codex_name" "$antigravity_name"; do
  wait_for_health_command "$name"
  assert_image_id "$name"
done
ci_phase_checkpoint "initial-role-startup"
assert_no_broad_mounts_or_environment "$launcher_name" launcher
assert_no_broad_mounts_or_environment "$codex_name" codex
assert_no_broad_mounts_or_environment "$antigravity_name" antigravity
assert_mount_contract "$launcher_name" launcher
assert_mount_contract "$codex_name" codex
assert_mount_contract "$antigravity_name" antigravity
assert_hardening_contract "$launcher_name" launcher
assert_hardening_contract "$codex_name" codex
assert_hardening_contract "$antigravity_name" antigravity
assert_runtime_mount_options "$launcher_name" launcher
assert_runtime_mount_options "$codex_name" codex
assert_runtime_mount_options "$antigravity_name" antigravity
assert_launcher_runtime_identity
assert_agent_runtime_identity "$codex_name" Codex
assert_agent_runtime_identity "$antigravity_name" Antigravity
assert_launcher_has_no_development_scratch
assert_development_scratch_environment "$codex_name" Codex
assert_development_scratch_environment "$antigravity_name" Antigravity
assert_launcher_http_security base
assert_agent_ttyd_security "$codex_name" Codex codex 7681 "$codex_password" "$antigravity_password"
assert_agent_ttyd_security "$antigravity_name" Antigravity antigravity 7682 "$antigravity_password" "$codex_password"
assert_read_only_rootfs "$launcher_name" launcher
assert_read_only_rootfs "$codex_name" Codex
assert_read_only_rootfs "$antigravity_name" Antigravity
assert_distinct_agent_sources
# Both services must start with an empty independent browser mount; startup
# must not download or populate Chromium. Browser remains optional.
for browser_container in "$codex_name" "$antigravity_name"; do
  docker_exec "$browser_container" /bin/sh -ec '
    test -z "$(find /opt/remote-dev/playwright-browsers -mindepth 1 -print -quit)"
  ' || fail "optional browser mount was populated during startup"
done
assert_hardened_codex_policy_and_doctor
assert_role_private_agent_guidance
ci_phase_checkpoint "initial-isolation-and-auth"
ci_admin_subphase_started=$SECONDS
# Feed the regression into the existing hardened role containers. No new mounts.
# docker exec does not inherit startup exports; supply the role scratch path
# already verified by assert_development_scratch_environment above.
for admin_role_container in "$codex_name" "$antigravity_name"; do
  timeout --foreground --kill-after=5s 180s docker exec -i -e TMPDIR=/workspace/.remote-dev-tmp/tmp "$admin_role_container" /bin/bash -s \
    < "$source_root/scripts/test-admin-python-isolation.sh" \
    || fail "administrative Python isolation failed"
  if [[ "$admin_role_container" == "$codex_name" ]]; then
    ci_admin_subphase_checkpoint "administrative-python-codex"
  else
    ci_admin_subphase_checkpoint "administrative-python-antigravity"
  fi
done
assert_project_toolchain_workflow "$codex_name" Codex
ci_admin_subphase_checkpoint "project-toolchain-codex"
assert_project_toolchain_workflow "$antigravity_name" Antigravity
ci_admin_subphase_checkpoint "project-toolchain-antigravity"
for role_container in "$codex_name" "$antigravity_name"; do
  timeout --foreground --kill-after=5s 180s docker exec -e TMPDIR=/workspace/.remote-dev-tmp/tmp \
    "$role_container" /bin/bash -ec '
      project=/workspace/go-pilot
      mkdir "$project"
      cd "$project"
      printf "module example.org/pilot\n\ngo 1.26\n" > go.mod
      printf "package main\nfunc main() {}\n" > main.go
      printf "package main\nimport \"testing\"\nfunc TestPilot(t *testing.T) { if 2+2 != 4 {t.Fatal()} }\n" > pilot_test.go
      remote-dev-tools go version | grep -Fx "go version go1.27.5 linux/amd64"
      remote-dev-tools go test ./...
      remote-dev-tools go install .
      installed="$(remote-dev-tools go env GOPATH)/bin/pilot"
      test -x "$installed"
      "$installed"
      remote-dev-tools rollback
      remote-dev-tools go version | grep -Fx "go version go1.27.4 linux/amd64"
      remote-dev-tools rollback
      remote-dev-tools status
    '
done
assert_hardened_codex_runtime_regressions
ci_admin_subphase_checkpoint "codex-runtime-regressions"
assert_hardened_antigravity_host_fixtures
ci_admin_subphase_checkpoint "antigravity-host-fixtures"
assert_mise_trust_state "$codex_name" prepare untrusted
assert_mise_trust_state "$antigravity_name" prepare untrusted
assert_mise_trust_state "$codex_name" trust trusted
assert_mise_trust_state "$antigravity_name" observe untrusted
ci_admin_subphase_checkpoint "mise-trust-state"

ci_phase_checkpoint "admin-and-development-tooling"
remove_owned_container "$launcher_name" "$launcher_id" \
  || fail "failed to remove the owned passwordless launcher fixture for authentication coverage"
start_launcher authenticated
wait_for_health_command "$launcher_name"
assert_image_id "$launcher_name"
assert_no_broad_mounts_or_environment "$launcher_name" launcher
assert_mount_contract "$launcher_name" launcher
assert_hardening_contract "$launcher_name" launcher
assert_runtime_mount_options "$launcher_name" launcher
assert_launcher_runtime_identity
assert_launcher_http_security authenticated

for index in "${!codex_targets[@]}"; do
  target="${codex_targets[$index]}"
  marker="${codex_markers[$index]}"
  category="Codex ${codex_categories[$index]}"
  assert_path_exists "$codex_name" "$category" "$target/$marker"
  write_path="$target/.isolation-write-$run_id"
  write_owned_marker "$codex_name" "$category" "$write_path"
  record_canary codex_invariants "$codex_name" "$category marker" "$target/$marker"
  record_canary codex_invariants "$codex_name" "$category write marker" "$write_path"
  assert_path_absent "$antigravity_name" "$category" "$target/$marker"
  assert_path_absent "$launcher_name" "$category" "$target/$marker"
done
for index in "${!antigravity_targets[@]}"; do
  target="${antigravity_targets[$index]}"
  marker="${antigravity_markers[$index]}"
  category="Antigravity ${antigravity_categories[$index]}"
  assert_path_exists "$antigravity_name" "$category" "$target/$marker"
  write_path="$target/.isolation-write-$run_id"
  write_owned_marker "$antigravity_name" "$category" "$write_path"
  record_canary antigravity_invariants "$antigravity_name" "$category marker" "$target/$marker"
  record_canary antigravity_invariants "$antigravity_name" "$category write marker" "$write_path"
  assert_path_absent "$codex_name" "$category" "$target/$marker"
  assert_path_absent "$launcher_name" "$category" "$target/$marker"
done
assert_antigravity_project_config_state
assert_role_private_development_scratch

codex_socket="$(start_tmux_fixture "$codex_name" codex)"
antigravity_socket="$(start_tmux_fixture "$antigravity_name" antigravity)"
assert_tmux_socket_private "$codex_name" "$codex_socket" Codex
assert_tmux_socket_private "$antigravity_name" "$antigravity_socket" Antigravity
assert_dev_shm_private "$launcher_name" launcher
assert_dev_shm_private "$codex_name" codex
assert_dev_shm_private "$antigravity_name" antigravity

assert_antigravity_missing_runtime_rejection
verify_canaries codex_invariants "$codex_name"
verify_canaries antigravity_invariants "$antigravity_name"
wait_for_health_command "$launcher_name"
wait_for_health_command "$codex_name"
wait_for_health_command "$antigravity_name"

ci_phase_checkpoint "state-canaries-and-authenticated-launcher"
ci_codex_recreation_started=$SECONDS
remove_owned_container "$codex_name" "$codex_id" \
  || fail "failed to remove the owned Codex fixture for recreation"
start_codex
wait_for_health_command "$codex_name"
assert_image_id "$codex_name"
ci_codex_recreation_checkpoint "restart-and-health"
assert_no_broad_mounts_or_environment "$codex_name" codex
assert_mount_contract "$codex_name" codex
assert_hardening_contract "$codex_name" codex
assert_runtime_mount_options "$codex_name" codex
assert_agent_runtime_identity "$codex_name" Codex
assert_development_scratch_environment "$codex_name" Codex
assert_agent_ttyd_security "$codex_name" Codex codex 7681 "$codex_password" "$antigravity_password"
assert_read_only_rootfs "$codex_name" Codex
ci_codex_recreation_checkpoint "security-and-auth-contract"
assert_mise_trust_state "$codex_name" observe trusted
assert_mise_trust_state "$antigravity_name" observe untrusted
assert_mise_trust_state "$codex_name" untrust untrusted
assert_mise_trust_state "$antigravity_name" trust trusted
assert_mise_trust_state "$codex_name" observe untrusted
ci_codex_recreation_checkpoint "mise-role-transitions"
assert_distinct_agent_sources
verify_canaries codex_invariants "$codex_name"
verify_canaries antigravity_invariants "$antigravity_name"
wait_for_health_command "$launcher_name"
wait_for_health_command "$antigravity_name"
ci_codex_recreation_checkpoint "state-canaries-and-peers"

ci_phase_checkpoint "codex-recreation"
remove_owned_container "$antigravity_name" "$antigravity_id" \
  || fail "failed to remove the owned Antigravity fixture for recreation"
start_antigravity
wait_for_health_command "$antigravity_name"
assert_image_id "$antigravity_name"
assert_no_broad_mounts_or_environment "$antigravity_name" antigravity
assert_mount_contract "$antigravity_name" antigravity
assert_hardening_contract "$antigravity_name" antigravity
assert_runtime_mount_options "$antigravity_name" antigravity
assert_agent_runtime_identity "$antigravity_name" Antigravity
assert_development_scratch_environment "$antigravity_name" Antigravity
assert_agent_ttyd_security "$antigravity_name" Antigravity antigravity 7682 "$antigravity_password" "$codex_password"
assert_read_only_rootfs "$antigravity_name" Antigravity
assert_mise_trust_state "$antigravity_name" observe trusted
assert_mise_trust_state "$antigravity_name" untrust untrusted
assert_distinct_agent_sources
verify_canaries codex_invariants "$codex_name"
verify_canaries antigravity_invariants "$antigravity_name"
wait_for_health_command "$launcher_name"
wait_for_health_command "$codex_name"

ci_phase_checkpoint "antigravity-recreation"
for role_container in "$codex_name" "$antigravity_name"; do
  timeout --foreground --kill-after=5s 180s docker exec -e TMPDIR=/workspace/.remote-dev-tmp/tmp \
    --workdir /workspace/go-pilot "$role_container" /bin/bash -ec '
      remote-dev-tools go version | grep -Fx "go version go1.27.5 linux/amd64"
      remote-dev-tools go test ./...
      installed="$(remote-dev-tools go env GOPATH)/bin/pilot"
      test -x "$installed"
      remote-dev-tools clean
      "$installed"
      remote-dev-tools recover
      remote-dev-tools go version | grep -Fx "go version go1.27.4 linux/amd64"
      remote-dev-tools remove 1.27.5
      remote-dev-tools remove 1.27.4
      remote-dev-tools clean
      test -x "$installed"
      remote-dev-tools status
    '
done
echo "Go private installation, update, offline test, recreation, recovery and removal: OK"
# CI only: a real dedicated ext4 filesystem, not a simulated ZFS/SMB test.
# Keep every preceding OFF assertion; use the same owned role fixtures.
if [[ "${REMOTE_DEV_TEST_EXCHANGE:-0}" == 1 ]]; then
  validate_test_root || fail "unsafe synthetic exchange root"
  mkdir -- "$test_root/exchange"
  truncate -s 32M "$test_root/exchange.img"
  mkfs.ext4 -q -F "$test_root/exchange.img"
  exchange_fixture_started=1
  sudo -n mount -o loop,nosuid,nodev,noexec -- "$test_root/exchange.img" "$test_root/exchange"
  exchange_source="$(findmnt -n -M "$test_root/exchange" -o SOURCE)"
  [[ "$exchange_source" == /dev/loop* ]] || fail "unexpected synthetic exchange filesystem source"
  exchange_args=(--env "REMOTE_DEV_EXCHANGE_FS=ext4:$exchange_source"
    --mount "type=bind,src=$test_root/exchange,dst=/exchange,bind-propagation=rprivate")
  remove_owned_container "$codex_name" "$codex_id" || fail "failed to remove Codex before exchange"
  remove_owned_container "$antigravity_name" "$antigravity_id" || fail "failed to remove Antigravity before exchange"
  start_codex
  start_antigravity
  wait_for_health_command "$codex_name"
  wait_for_health_command "$antigravity_name"
  assert_distinct_agent_sources
  for name in "$codex_name" "$antigravity_name"; do
    docker_exec "$name" /usr/local/lib/remote-dev/python -I /usr/local/lib/remote-dev/exchange_mount.py \
      | grep -F 'Exchange: ENABLED' >/dev/null
  done
  assert_path_absent "$launcher_name" "exchange" /exchange
  assert_no_broad_mounts_or_environment "$codex_name" codex
  assert_no_broad_mounts_or_environment "$antigravity_name" antigravity
  for index in "${!codex_targets[@]}"; do
    assert_path_absent "$antigravity_name" "Codex private canary" "${codex_targets[$index]}/${codex_markers[$index]}"
  done
  for index in "${!antigravity_targets[@]}"; do
    assert_path_absent "$codex_name" "Antigravity private canary" "${antigravity_targets[$index]}/${antigravity_markers[$index]}"
  done
  docker_exec "$codex_name" sh -ec 'printf codex > "/exchange/entrega ñ.txt"'
  docker_exec "$antigravity_name" sh -ec 'test "$(cat "/exchange/entrega ñ.txt")" = codex; printf agy >> "/exchange/entrega ñ.txt"; mv "/exchange/entrega ñ.txt" "/exchange/resultado ñ.txt"'
  docker_exec "$codex_name" sh -ec 'test "$(cat "/exchange/resultado ñ.txt")" = codexagy'
  remove_owned_container "$codex_name" "$codex_id" || fail "failed to recreate Codex with exchange"
  start_codex
  wait_for_health_command "$codex_name"
  docker_exec "$codex_name" sh -ec 'test "$(cat "/exchange/resultado ñ.txt")" = codexagy; rm "/exchange/resultado ñ.txt"'
  assert_path_absent "$antigravity_name" "deleted exchange canary" "/exchange/resultado ñ.txt"
  verify_canaries codex_invariants "$codex_name"
  verify_canaries antigravity_invariants "$antigravity_name"
  # A stale directory underneath a missing filesystem must never start an agent.
  remove_owned_container "$codex_name" "$codex_id" || fail "failed to remove exchange Codex"
  remove_owned_container "$antigravity_name" "$antigravity_id" || fail "failed to remove exchange Antigravity"
  sudo -n umount -- "$test_root/exchange"
  start_codex
  for _ in $(seq 1 10); do
    container_running "$codex_name" || break
    sleep 1
  done
  [[ "$(docker inspect --format '{{.State.ExitCode}}' "$codex_name")" == 1 ]] \
    || fail "agent did not reject underlying directory"
  docker logs "$codex_name" 2>&1 | grep -F 'Exchange: BLOCKED' >/dev/null \
    || fail "agent did not explain rejected exchange mount"
  remove_owned_container "$codex_name" "$codex_id" || fail "failed to remove rejected fixture"
  exchange_args=()
  start_codex
  start_antigravity
  wait_for_health_command "$codex_name"
  wait_for_health_command "$antigravity_name"
  echo "Exchange integration: PASS (dedicated ext4; not TrueNAS/SMB)"
fi

antigravity_scratch_marker="/workspace/.remote-dev-tmp/.antigravity-scratch-$run_id"
antigravity_scratch_measurement="$(measure_canary \
  "$antigravity_name" "Antigravity development scratch marker" "$antigravity_scratch_marker")"
docker_exec "$codex_name" rm -rf -- /workspace/.remote-dev-tmp >/dev/null 2>&1 \
  || fail "failed to remove Codex development scratch through the owned fixture"
remove_owned_container "$codex_name" "$codex_id" \
  || fail "failed to remove the owned Codex fixture for scratch recreation"
start_codex
wait_for_health_command "$codex_name"
assert_development_scratch_environment "$codex_name" Codex
assert_agent_ttyd_security "$codex_name" Codex codex 7681 "$codex_password" "$antigravity_password"
assert_equal "Antigravity scratch during Codex recreation" "$antigravity_scratch_measurement" \
  "$(measure_canary \
    "$antigravity_name" "Antigravity development scratch marker" "$antigravity_scratch_marker")"

assert_mise_trust_state "$codex_name" observe untrusted
assert_mise_trust_state "$antigravity_name" observe untrusted
for name in "$codex_name" "$antigravity_name"; do
  docker_exec "$name" rm -rf -- /workspace/mise-trust-fixture \
    || fail "failed to clean up synthetic mise project"
done

ci_phase_checkpoint "scratch-recreation-and-final-canaries"
echo "Hardened cross-service isolation and offline toolchain canaries: OK"
