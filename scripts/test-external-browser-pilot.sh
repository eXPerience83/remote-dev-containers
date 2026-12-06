#!/usr/bin/env bash
# Disposable feasibility test: vendor download into an empty external volume.
# Does not change the image, production Compose, datasets or agent state.
set -euo pipefail

if [[ $# != 1 ]]; then
  echo 'Usage: bash scripts/test-external-browser-pilot.sh LOCAL_IMAGE' >&2
  exit 2
fi
image=$(docker image inspect "$1" --format '{{.Id}}')
arch=$(docker image inspect "$image" --format '{{.Architecture}}')
case "$arch" in
  amd64|arm64) ;;
  *) echo 'Unsupported pilot image architecture' >&2; exit 2 ;;
esac

# Docker assigns a fresh anonymous volume name. Never use a deployment volume.
volume=$(docker volume create)
name="remote-dev-browser-pilot-$volume"
cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$volume" >/dev/null
}
trap cleanup EXIT

assets=/opt/remote-dev/playwright-browsers
mount="type=volume,source=$volume,target=$assets,volume-nocopy"
common=(
  --rm --name "$name" --read-only --workdir /
  --security-opt no-new-privileges:true --cap-drop ALL
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777
  --tmpfs /run:rw,noexec,nosuid,nodev,size=64m,mode=755
  --shm-size 256m --entrypoint /usr/bin/tini
)
run() {
  timeout --kill-after=10s 900s docker run "${common[@]}" "$@"
}

# Compare exactly the selected executable and its shipped license, not a
# version string or a mutable tag. The original image remains untouched.
identity_script='
  manifest=/usr/share/remote-dev/browser-archives.json
  revision=$(jq -er --arg a "$1" '\'' .archives[$a]["chromium-headless-shell"].revision '\'' "$manifest")
  executable=$(jq -er --arg a "$1" '\'' .archives[$a]["chromium-headless-shell"].executable '\'' "$manifest")
  root=/opt/remote-dev/playwright-browsers
  bin="$root/chromium_headless_shell-$revision/$executable"
  test -x "$bin"
  test -s "$(dirname "$bin")/LICENSE.headless_shell"
  test -z "$(find "$root" -maxdepth 1 -name "ffmpeg*" -print -quit)"
  sha256sum "$bin" "$(dirname "$bin")/LICENSE.headless_shell"
'
baseline=$(run --network none "$image" -- /bin/sh -ec "$identity_script" sh "$arch")

run --network none --mount "$mount,readonly" "$image" -- /bin/sh -ec '
  test -z "$(find /opt/remote-dev/playwright-browsers -mindepth 1 -print -quit)"
  echo "Empty external browser volume: PASS"
'

# A normal image without dedicated external storage must refuse installation.
# The same is true of a read-only external mount, even when it is empty.
for layout in bundled readonly; do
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

# Explicit vendor download, with the existing architecture/URL/hash and
# extraction checks. Only this disposable container has network access.
run --network bridge --mount "$mount" --env REMOTE_DEV_ROLE=codex "$image" -- \
  /usr/local/lib/remote-dev/python -I -B \
  /usr/local/bin/install-verified-playwright-browser --arch "$arch" --install-external

# Repeated install must succeed offline without rewriting or downloading.
run --network none --mount "$mount" --env REMOTE_DEV_ROLE=codex "$image" -- \
  /usr/local/lib/remote-dev/python -I -B \
  /usr/local/bin/install-verified-playwright-browser --arch "$arch" --install-external

# A separate container uses the same volume without network access or writes.
installed=$(run --network none --mount "$mount,readonly" "$image" -- \
  /bin/sh -ec "$identity_script" sh "$arch")
test "$baseline" = "$installed"
printf '%s\n' "$installed"
echo 'External browser executable and license identity: PASS'

# Reuse the production MCP and existing real Landlock/lifecycle tests under
# the TrueNAS-like capability and noexec layout. No agent binary or account.
caps=(
  --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER
  --cap-add KILL --cap-add SETGID --cap-add SETUID
)
for role in codex antigravity; do
  echo "External browser offline smoke: $role"
  run --network none --mount "$mount,readonly" "${caps[@]}" \
    --env "REMOTE_DEV_ROLE=$role" "$image" -- \
    /usr/local/lib/remote-dev/node /usr/local/lib/remote-dev/browser-mcp-smoke.mjs
  run --network none --mount "$mount,readonly" "${caps[@]}" \
    --env "REMOTE_DEV_ROLE=$role" "$image" -- \
    /usr/local/lib/remote-dev/python -I -B /usr/local/lib/remote-dev/browser-sandbox-runtime-probe.py
done

echo 'External browser installation feasibility pilot: PASS'
