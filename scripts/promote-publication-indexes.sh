#!/usr/bin/env bash
set -euo pipefail

if (( $# != 3 )); then
  echo "Usage: $0 edge|stable RUNTIME_INDEX_REF SHA_OR_RELEASE" >&2
  exit 2
fi

runtime_ref="$2"
identifier="$3"
if [[ ! "$runtime_ref" =~ ^ghcr\.io/experience83/remote-dev@sha256:[a-f0-9]{64}$ ]]; then
  echo "ERROR: expected an immutable Runtime index reference" >&2
  exit 2
fi

case "$1" in
  edge)
    [[ "$identifier" =~ ^[a-f0-9]{40}$ ]] || exit 2
    primary="sha-$identifier"
    runtime_tags=(edge edge-amd64)
    ;;
  stable)
    [[ "$identifier" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] || exit 2
    primary="$identifier"
    runtime_tags=(stable stable-amd64 latest)
    ;;
  *) echo "ERROR: unknown publication channel" >&2; exit 2 ;;
esac

[[ "$GITHUB_SHA" =~ ^[a-f0-9]{40}$ ]] || exit 2
if [[ "$1" == edge ]]; then
  [[ "$identifier" == "$GITHUB_SHA" ]] || exit 2
fi

# Publish only the validated Runtime index. Stage it by content before moving aliases.
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
if [[ "$1" == edge ]]; then
  python3 "$root/guard-stable-promotion.py" --content-only --runtime "$runtime_ref"
fi

upload_target() {
  local ref="$1"
  # Docker's push client requires a tag. This alias identifies only this index.
  echo "${ref%@*}:index-sha256-${ref##*:}"
}

verify_tag() {
  local target="$1" expected="$2" actual
  actual="$(docker buildx imagetools inspect "$target" --format '{{json .Manifest.Digest}}' | jq -er '.')"
  if [[ "$actual" != "$expected" ]]; then
    echo "ERROR: $target resolved to $actual instead of $expected" >&2
    return 1
  fi
  echo "Verified $target at $actual"
}

recheck_admission() {
  python3 "$root/validate-trivy-image-report.py" trivy-publish-remote-dev.json \
    --publication --expect-image remote-dev:local --expect-local-id "${runtime_ref##*@}" --expect-ubuntu "$UBUNTU_VERSION" --recheck
}

repository="${runtime_ref%@*}"
local_image="${repository##*/}:local"
[[ "$(docker image inspect "$local_image" --format '{{.Id}}')" == "${runtime_ref##*@}" ]] || exit 1
target="$(upload_target "$runtime_ref")"
docker image tag "$local_image" "$target"
[[ "$(docker image inspect "$target" --format '{{.Id}}')" == "${runtime_ref##*@}" ]] || exit 1

export REMOTE_DEV_SOURCE_GUIDE="https://github.com/eXPerience83/remote-dev-containers/blob/$GITHUB_SHA/third_party/README.md#obtaining-third-party-source-files"
target="$(upload_target "$runtime_ref")"
echo "Sending $target for ${runtime_ref##*@}"
recheck_admission
docker image push "$target"
bash "$root/resolve-oci-platform-manifest.sh" "$runtime_ref" linux amd64 --wait-for-push
verify_tag "$target" "${runtime_ref##*@}"

promote() {
  local ref="$1" metadata="$2"
  shift 2
  local repository="${ref%@*}" expected="${ref##*@}" tag actual
  local -a destinations=()

  for tag in "$@"; do
    destinations+=(--tag "$repository:$tag")
  done
  echo "Promoting $ref to: ${destinations[*]}"
  recheck_admission
  docker buildx imagetools create --prefer-index=false --metadata-file "$metadata" \
    "${destinations[@]}" "$ref"
  actual="$(jq -r '.["containerimage.descriptor"].digest // .["containerimage.digest"] // empty' "$metadata")"
  if [[ "$actual" != "$expected" ]]; then
    echo "ERROR: promotion of $ref returned digest $actual" >&2
    return 1
  fi
  for tag in "$primary" "$@"; do
    verify_tag "$repository:$tag" "$expected"
  done
}

target="${runtime_ref%@*}:$primary"
echo "Publishing $target from $runtime_ref"
recheck_admission
docker buildx imagetools create --prefer-index=false --tag "$target" "$runtime_ref"
verify_tag "$target" "${runtime_ref##*@}"

promote "$runtime_ref" runtime-promotion.json "${runtime_tags[@]}"
