#!/usr/bin/env bash
set -euo pipefail

if (( $# != 4 )); then
  echo "Usage: $0 edge|stable BASE_INDEX_REF RUNTIME_INDEX_REF SHA_OR_RELEASE" >&2
  exit 2
fi

base_ref="$2"
runtime_ref="$3"
identifier="$4"
if [[ ! "$base_ref" =~ ^ghcr\.io/experience83/remote-dev-base@sha256:[a-f0-9]{64}$ ||
      ! "$runtime_ref" =~ ^ghcr\.io/experience83/remote-dev@sha256:[a-f0-9]{64}$ ]]; then
  echo "ERROR: expected immutable Base and Runtime index references" >&2
  exit 2
fi

case "$1" in
  edge)
    [[ "$identifier" =~ ^[a-f0-9]{40}$ ]] || exit 2
    primary="sha-$identifier"
    base_tags=(edge-amd64)
    runtime_tags=(edge edge-amd64)
    ;;
  stable)
    [[ "$identifier" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] || exit 2
    primary="$identifier"
    base_tags=(stable-amd64)
    runtime_tags=(stable stable-amd64 latest)
    ;;
  *) echo "ERROR: unknown publication channel" >&2; exit 2 ;;
esac

[[ "$GITHUB_SHA" =~ ^[a-f0-9]{40}$ ]] || exit 2
if [[ "$1" == edge ]]; then
  [[ "$identifier" == "$GITHUB_SHA" ]] || exit 2
fi

# Both builds and all gates have completed. Only the exact validated indexes
# can reach the registry. Stable stages both by content before any version tag.
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
upload_target() {
  local ref="$1"
  if [[ "$channel" == stable ]]; then
    # Docker's push client requires a tag. This alias identifies only this index.
    echo "${ref%@*}:sha256-${ref##*:}"
  else
    echo "${ref%@*}:$primary"
  fi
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

channel="$1"
for ref in "$base_ref" "$runtime_ref"; do
  repository="${ref%@*}"
  local_image="${repository##*/}:local"
  [[ "$(docker image inspect "$local_image" --format '{{.Id}}')" == "${ref##*@}" ]] || exit 1
  target="$(upload_target "$ref")"
  docker image tag "$local_image" "$target"
  [[ "$(docker image inspect "$target" --format '{{.Id}}')" == "${ref##*@}" ]] || exit 1
done

export REMOTE_DEV_SOURCE_GUIDE="https://github.com/eXPerience83/remote-dev-containers/blob/$GITHUB_SHA/third_party/README.md#obtaining-third-party-source-files"
for ref in "$base_ref" "$runtime_ref"; do
  target="$(upload_target "$ref")"
  echo "Sending $target for ${ref##*@}"
  docker image push "$target"
  bash "$root/resolve-oci-platform-manifest.sh" "$ref" linux amd64 --wait-for-push
  verify_tag "$target" "${ref##*@}"
done

promote() {
  local ref="$1" metadata="$2"
  shift 2
  local repository="${ref%@*}" expected="${ref##*@}" tag actual
  local -a destinations=()

  for tag in "$@"; do
    destinations+=(--tag "$repository:$tag")
  done
  echo "Promoting $ref to: ${destinations[*]}"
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

if [[ "$1" == stable ]]; then
  for ref in "$base_ref" "$runtime_ref"; do
    target="${ref%@*}:$primary"
    echo "Publishing $target from $ref"
    docker buildx imagetools create --prefer-index=false --tag "$target" "$ref"
    verify_tag "$target" "${ref##*@}"
  done
fi

promote "$base_ref" base-promotion.json "${base_tags[@]}"
promote "$runtime_ref" runtime-promotion.json "${runtime_tags[@]}"
