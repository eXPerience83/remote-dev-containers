#!/usr/bin/env bash
# Disposable browser pilot; optional host bind test uses only fresh scratch.
# No production container, dataset properties, Compose or agent state changes.
set -euo pipefail

if [[ $# != 1 && $# != 2 ]]; then
  echo 'Usage: bash scripts/test-external-browser-pilot.sh LOCAL_IMAGE [HOST_DATA_ROOT]' >&2
  exit 2
fi
image=$(docker image inspect "$1" --format '{{.Id}}')
arch=$(docker image inspect "$image" --format '{{.Architecture}}')
case "$arch" in
  amd64|arm64) ;;
  *) echo 'Unsupported pilot image architecture' >&2; exit 2 ;;
esac

# Optional real-filesystem test. Never mount an existing deployment leaf.
volume=""
scratch=""
if [[ $# == 2 ]]; then
  host_root="$2"
  if [[ $(id -u) != 0 || "$host_root" != /* || "$host_root" == / ||
        "$host_root" == *,* || ! -d "$host_root" ||
        "$(realpath -e -- "$host_root")" != "$host_root" ]]; then
    echo 'Bind pilot requires root and an existing canonical absolute data root (no symlinks or commas).' >&2
    exit 2
  fi
  scratch=$(mktemp -d -- "$host_root/.browser-pilot-XXXXXXXX")
  name="remote-dev-browser-pilot-${scratch##*/}"
else
  # Docker assigns a fresh anonymous volume name.
  volume=$(docker volume create)
  name="remote-dev-browser-pilot-$volume"
fi
cleanup() {
  local remaining
  # A daemon error is not proof that the test container has disappeared.
  remaining=$(docker ps -aq --filter "name=^/$name$") || return 1
  if [[ -n "$remaining" ]]; then
    if [[ "$(docker inspect --format '{{index .Config.Labels "org.remote-dev.browser-pilot"}}' "$remaining")" != "$name" ]] ||
        ! docker rm -f "$remaining" >/dev/null; then
      echo 'Pilot container ownership/removal not established; retaining test storage.' >&2
      return 1
    fi
  fi
  if [[ -n "$scratch" ]]; then
    rm -rf --one-file-system -- "$scratch"
  else
    docker volume rm "$volume" >/dev/null
  fi
}
trap cleanup EXIT

assets=/opt/remote-dev/playwright-browsers
if [[ -n "$scratch" ]]; then
  chmod 0700 "$scratch"
  install -d -m 0755 "$scratch/codex" "$scratch/antigravity"
  mount="type=bind,source=$scratch/codex,target=$assets"
else
  mount="type=volume,source=$volume,target=$assets,volume-nocopy"
fi
common=(
  --rm --name "$name" --label "org.remote-dev.browser-pilot=$name" --read-only --workdir /
  --security-opt no-new-privileges:true --cap-drop ALL
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777
  --tmpfs /run:rw,noexec,nosuid,nodev,size=64m,mode=755
  --shm-size 256m --entrypoint /usr/bin/tini
)
run() {
  timeout --kill-after=10s 900s docker run "${common[@]}" "$@"
}

# The immutable receipt was produced by build-only verified extraction.
# Compare the installed executable/license with that receipt, not a bundled
# browser. Keep network disabled during all verification/launch probes.
echo 'Checking browser-free image and immutable receipt'
run --network none --env REMOTE_DEV_ROLE=codex "$image" -- /bin/sh -ec '
  test -z "$(find /opt/remote-dev/playwright-browsers -mindepth 1 -print -quit)"
  if timeout 20s /usr/local/bin/remote-dev-playwright-mcp </dev/null >/tmp/mcp-result 2>&1; then
    echo "ERROR: missing browser was admitted" >&2
    exit 1
  else
    test "$?" -eq 1
  fi
  grep -F "ERROR: installed browser missing or damaged" /tmp/mcp-result
  test -z "$(find /opt/remote-dev/playwright-browsers -mindepth 1 -print -quit)"
  echo "Browser-free image and missing-browser rejection: PASS"
'
identity_script='
  /usr/local/lib/remote-dev/python -I -B /usr/local/bin/install-verified-playwright-browser --arch "$1" --verify
'
run --network none --mount "$mount,readonly" "$image" -- /bin/sh -ec '
  test -z "$(find /opt/remote-dev/playwright-browsers -mindepth 1 -print -quit)"
  echo "Empty external browser volume: PASS"
'

# An image without dedicated external storage must refuse installation.
# The same is true of a read-only external mount, even when it is empty.
for layout in unmounted readonly; do
  mount_args=()
  if [[ "$layout" == readonly ]]; then mount_args=(--mount "$mount,readonly"); fi
  if output=$(run --network none "${mount_args[@]}" --env REMOTE_DEV_ROLE=codex "$image" -- \
    /usr/local/lib/remote-dev/python -I -B \
    /usr/local/bin/install-verified-playwright-browser --arch "$arch" --install-external 2>&1); then
    echo "ERROR: unsafe external install admitted: $layout" >&2
    exit 1
  fi
  grep -F 'external browser storage requires a dedicated writable, executable mount' <<< "$output"
done

install_and_verify() {
  local role="$1"
  echo "Installing reviewed browser: $role"
  # Only this disposable installer container has network access.
  run --network bridge --mount "$mount" --env "REMOTE_DEV_ROLE=$role" "$image" -- \
    /usr/local/lib/remote-dev/python -I -B \
    /usr/local/bin/install-verified-playwright-browser --arch "$arch" --install-external

  # A new container must reuse the installed revision entirely offline.
  run --network none --mount "$mount" --env "REMOTE_DEV_ROLE=$role" "$image" -- \
    /usr/local/lib/remote-dev/python -I -B \
    /usr/local/bin/install-verified-playwright-browser --arch "$arch" --install-external
  run --network none --mount "$mount,readonly" "$image" -- \
    /bin/sh -ec "$identity_script" sh "$arch"
  echo "External browser full-tree identity: PASS ($role)"
  # Synthetic sibling mimics an older retained revision. It is readable
  # under POSIX mode bits, but not by the selected Landlock browser.
  run --network none --mount "$mount" "$image" -- /bin/sh -ec '
    dir=/opt/remote-dev/playwright-browsers/unused-review-fixture
    mkdir -p "$dir"
    chmod 0755 "$dir"
    printf "synthetic non-selected browser\n" > "$dir/marker"
    chmod 0644 "$dir/marker"
  '
}

# Reuse the production MCP and existing real Landlock/lifecycle tests under
# the TrueNAS-like capability and noexec layout. No agent binary or account.
caps=(
  --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER
  --cap-add KILL --cap-add SETGID --cap-add SETUID
)
for role in codex antigravity; do
  if [[ -n "$scratch" ]]; then
    mount="type=bind,source=$scratch/$role,target=$assets"
    # Check each role is independently empty before its own install.
    run --network none --mount "$mount,readonly" "$image" -- /bin/sh -ec '
      test -z "$(find /opt/remote-dev/playwright-browsers -mindepth 1 -print -quit)"
    '
    install_and_verify "$role"
  elif [[ "$role" == codex ]]; then
    install_and_verify "$role"
  fi
  echo "External browser offline smoke: $role"
  run --network none --mount "$mount,readonly" "${caps[@]}" \
    --env "REMOTE_DEV_ROLE=$role" "$image" -- \
    /usr/local/lib/remote-dev/node /usr/local/lib/remote-dev/browser-mcp-smoke.mjs
  run --network none --mount "$mount,readonly" "${caps[@]}" \
    --env "REMOTE_DEV_ROLE=$role" "$image" -- \
    /usr/local/lib/remote-dev/python -I -B /usr/local/lib/remote-dev/browser-sandbox-runtime-probe.py
  run --network none --mount "$mount,readonly" "$image" -- \
    /bin/sh -ec "$identity_script" sh "$arch"
done

# All disposable MCP processes have ended. Damage only the synthetic payload.
if [[ -n "$scratch" ]]; then
  mount="type=bind,source=$scratch/codex,target=$assets"
fi
revision=$(run --network none "$image" -- jq -er --arg a "$arch" \
    '.archives[$a]["chromium-headless-shell"].revision' /usr/share/remote-dev/browser-archives.json)
[[ "$revision" =~ ^[0-9]{1,12}$ ]]
run --network none --mount "$mount" "$image" -- /bin/sh -ec '
  executable=$(jq -er --arg a "$1" ".archives[\$a][\"chromium-headless-shell\"].executable" /usr/share/remote-dev/browser-archives.json)
  bin="/opt/remote-dev/playwright-browsers/chromium_headless_shell-$2/$executable"
  printf "\nsynthetic corruption\n" >> "$(dirname "$bin")/LICENSE.headless_shell"
' sh "$arch" "$revision"
if output=$(run --network none --mount "$mount" --env REMOTE_DEV_ROLE=codex "$image" -- \
  /usr/local/lib/remote-dev/python -I -B \
  /usr/local/bin/install-verified-playwright-browser --arch "$arch" --install-external 2>&1); then
  echo 'ERROR: damaged browser was admitted' >&2
  exit 1
fi
grep -F 'installed browser integrity mismatch' <<< "$output"
run --network none --mount "$mount,readonly" "${caps[@]}" \
  --env REMOTE_DEV_ROLE=codex "$image" -- /bin/sh -ec '
    if timeout 20s /usr/local/bin/remote-dev-playwright-mcp </dev/null >/tmp/mcp-result 2>&1; then
      echo "ERROR: damaged browser was admitted by MCP" >&2
      exit 1
    else
      test "$?" -eq 1
    fi
    grep -F "ERROR: installed browser missing or damaged" /tmp/mcp-result
    echo "Damaged browser launch refused: PASS"
  '
if [[ -n "$scratch" ]]; then
  mv -- "$scratch/codex/chromium_headless_shell-$revision" "$scratch/quarantined-browser"
  install_and_verify codex
  test -d "$scratch/quarantined-browser"
  run --network none --mount "$mount,readonly" "${caps[@]}" \
    --env REMOTE_DEV_ROLE=codex "$image" -- \
    /usr/local/lib/remote-dev/node /usr/local/lib/remote-dev/browser-mcp-smoke.mjs
  # Recovery of Codex must not change the other role.
  mount="type=bind,source=$scratch/antigravity,target=$assets"
  run --network none --mount "$mount,readonly" "$image" -- \
    /usr/local/lib/remote-dev/python -I -B \
    /usr/local/bin/install-verified-playwright-browser --arch "$arch" --verify
  echo 'Separate host binds, recreation and same-version recovery: PASS'
fi

echo 'External browser installation feasibility pilot: PASS'
