#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
# shellcheck disable=SC1091
source "$ROOT/versions.env"
# shellcheck source=scripts/lib/remote-dev-image-names.sh
source "$ROOT/scripts/lib/remote-dev-image-names.sh"
# shellcheck source=scripts/lib/remote-dev-image-identity.sh
source "$ROOT/scripts/lib/remote-dev-image-identity.sh"

# Assemble the two tracked instruction sets without duplicating pins.
if [[ "${1:-}" == --publication-dockerfile ]]; then
  base="$ROOT/images/base/Dockerfile"
  runtime="$ROOT/images/codex/Dockerfile"
  [[ "$(head -1 "$base")" == "$(head -1 "$runtime")" ]]
  [[ "$(sed -n '4p' "$base")" == 'FROM ubuntu:${UBUNTU_VERSION}@${UBUNTU_DIGEST}' ]]
  [[ "$(sed -n '2,3p' "$runtime")" == $'ARG BASE_IMAGE=remote-dev-base:local\nFROM ${BASE_IMAGE}' ]]
  sed '/^FROM ubuntu:/s/$/ AS internal_base/' "$base"
  printf '\nFROM internal_base AS runtime\n'
  tail -n +4 "$runtime"
  exit 0
fi

bash "$ROOT/scripts/validate-version-pins.sh"
REMOTE_DEV_IMAGE_NAMES_LIB="$ROOT/scripts/lib/remote-dev-image-names.sh" \
  bash "$ROOT/scripts/test-image-name-compat.sh"

require_build_value() {
  local label="$1"
  local value="$2"

  if [[ -z "$value" ]]; then
    echo "ERROR: $label must not be empty" >&2
    exit 1
  fi
  if [[ "$value" == *$'\n'* || "$value" == *$'\r'* ]]; then
    echo "ERROR: $label must be a single-line value" >&2
    exit 1
  fi
  case "$value" in
    unknown|unavailable)
      echo "ERROR: $label must identify the build, not use the reserved value $value" >&2
      exit 1
      ;;
  esac
}

remote_dev_base_image="$(
  remote_dev_resolve_compatible_image \
    REMOTE_DEV_BASE_IMAGE BASE_IMAGE remote-dev-base:local
)"
remote_dev_image="$(
  remote_dev_resolve_compatible_image \
    REMOTE_DEV_IMAGE CODEX_IMAGE remote-dev:local
)"
PLATFORM="${PLATFORM:-linux/amd64}"
PROJECT_VERSION="${PROJECT_VERSION:-${BASE_VERSION:-}}"
if [[ -z "${PROJECT_CHANNEL:-}" ]]; then
  case "$PROJECT_VERSION" in
    candidate-pr-*) PROJECT_CHANNEL=dev ;;
    *) PROJECT_CHANNEL=local ;;
  esac
fi

if [[ -z "${SOURCE_REVISION:-}" ]]; then
  SOURCE_REVISION="$(bash "$ROOT/scripts/detect-source-revision.sh" "$ROOT")"
fi

require_build_value PROJECT_VERSION "$PROJECT_VERSION"
require_build_value PROJECT_CHANNEL "$PROJECT_CHANNEL"
require_build_value SOURCE_REVISION "$SOURCE_REVISION"
remote_dev_validate_image_identity "$PROJECT_CHANNEL" "$PROJECT_VERSION" "$SOURCE_REVISION"

# Authorized candidate builds use the same in-image source gate as Edge/Stable.
# Ordinary local and PR builds leave the argument empty.
common_args=(
  --platform "$PLATFORM"
  --build-arg "SOURCE_ARCHIVE_PUBLICATION_CHECK=${SOURCE_ARCHIVE_PUBLICATION_CHECK:-}"
  --build-arg "UBUNTU_VERSION=$UBUNTU_VERSION"
  --build-arg "UBUNTU_DIGEST=$UBUNTU_DIGEST"
  --build-arg "BASE_VERSION=$BASE_VERSION"
  --build-arg "GH_VERSION=$GH_VERSION"
  --build-arg "GH_AMD64_SHA256=$GH_AMD64_SHA256"
  --build-arg "GH_ARM64_SHA256=$GH_ARM64_SHA256"
  --build-arg "TTYD_VERSION=$TTYD_VERSION"
  --build-arg "TTYD_AMD64_SHA256=$TTYD_AMD64_SHA256"
  --build-arg "TTYD_ARM64_SHA256=$TTYD_ARM64_SHA256"
  --build-arg "MISE_VERSION=$MISE_VERSION"
  --build-arg "MISE_AMD64_SHA256=$MISE_AMD64_SHA256"
  --build-arg "MISE_ARM64_SHA256=$MISE_ARM64_SHA256"
  --build-arg "PYTHON_VERSION=$PYTHON_VERSION"
  --build-arg "PYTHON_315_VERSION=$PYTHON_315_VERSION"
  --build-arg "NODE_VERSION=$NODE_VERSION"
  --build-arg "NPM_VERSION=$NPM_VERSION"
  --build-arg "UV_VERSION=$UV_VERSION"
)

base_options=()
runtime_options=()
if [[ "${REMOTE_DEV_CHECK_PUBLICATION_OCI:-}" == 1 ]]; then
  # Use the normal CI build and local image store to exercise the publication
  # attestations. No registry export and no additional image build.
  guide="https://github.com/eXPerience83/remote-dev-containers/blob/$SOURCE_REVISION/third_party/README.md#obtaining-third-party-source-files"
  attestations=(--builder default --output "type=image,store=true,push=false" --provenance=mode=max --sbom=true)
  base_options=("${attestations[@]}" --annotation "index:org.opencontainers.image.description=Remote Dev Base - sources and notices: $guide")
  runtime_options=("${attestations[@]}" --annotation "index:org.opencontainers.image.description=Remote Dev - sources and notices: $guide")
fi

docker build \
  "${base_options[@]}" \
  "${common_args[@]}" \
  -t "$remote_dev_base_image" \
  -f "$ROOT/images/base/Dockerfile" \
  "$ROOT"
remote_dev_tag_compatibility_aliases \
  "$remote_dev_base_image" \
  remote-dev-base:local \
  codex-remote-dev-base:local

docker build \
  "${runtime_options[@]}" \
  --platform "$PLATFORM" \
  --build-arg "SOURCE_ARCHIVE_PUBLICATION_CHECK=${SOURCE_ARCHIVE_PUBLICATION_CHECK:-}" \
  --build-arg "BASE_IMAGE=$remote_dev_base_image" \
  --build-arg "CODEX_RELEASE_TAG=$CODEX_RELEASE_TAG" \
  --build-arg "CODEX_AMD64_SHA256=$CODEX_AMD64_SHA256" \
  --build-arg "CODEX_ARM64_SHA256=$CODEX_ARM64_SHA256" \
  --build-arg "PROJECT_VERSION=$PROJECT_VERSION" \
  --build-arg "PROJECT_CHANNEL=$PROJECT_CHANNEL" \
  --build-arg "SOURCE_REVISION=$SOURCE_REVISION" \
  -t "$remote_dev_image" \
  -f "$ROOT/images/codex/Dockerfile" \
  "$ROOT"
remote_dev_tag_compatibility_aliases \
  "$remote_dev_image" \
  remote-dev:local \
  codex-remote-dev:local

# The bundled mise configuration is system-wide. Prove every locked shim resolves
# for the unprivileged UID used by the strict edge launcher fixture without
# granting writes, capabilities, network access or a user-specific config.
nonroot_mise_args=(
  --rm
  --user 65532:65532
  --network none
  --read-only
  --cap-drop ALL
  --pids-limit 64
  --security-opt no-new-privileges:true
  --entrypoint /usr/bin/env
)
for runtime_command in python python3 node npm uv; do
  docker run "${nonroot_mise_args[@]}" \
    "$remote_dev_image" "$runtime_command" --version >/dev/null
done
echo "Non-root mise shim resolution: OK"

# Also remove both system-config env overrides before invoking the shims. The
# canonical /etc/mise/config.toml + config.lock pair must be sufficient by itself,
# so push/pull or runtime metadata handling cannot make tool resolution depend on
# MISE_SYSTEM_CONFIG_* being preserved.
for runtime_command in python python3 node npm uv; do
  docker run "${nonroot_mise_args[@]}" \
    "$remote_dev_image" \
    -u MISE_SYSTEM_CONFIG_FILE \
    -u MISE_SYSTEM_CONFIG_DIR \
    "$runtime_command" --version >/dev/null
done
echo "Non-root mise canonical fallback resolution: OK"

bash "$ROOT/scripts/run-runtime-publication-probes.sh" "$remote_dev_image"
bash "$ROOT/scripts/test-mise-project-resolution.sh" "$remote_dev_image"
bash "$ROOT/scripts/test-validation-tools.sh" "$remote_dev_image"

canonical_base_id="$(docker image inspect remote-dev-base:local --format '{{.Id}}')"
legacy_base_id="$(docker image inspect codex-remote-dev-base:local --format '{{.Id}}')"
canonical_runtime_id="$(docker image inspect remote-dev:local --format '{{.Id}}')"
legacy_runtime_id="$(docker image inspect codex-remote-dev:local --format '{{.Id}}')"
if [[ "$canonical_base_id" != "$legacy_base_id" ]]; then
  echo "ERROR: legacy base tag does not reference the canonical local image" >&2
  exit 1
fi
if [[ "$canonical_runtime_id" != "$legacy_runtime_id" ]]; then
  echo "ERROR: legacy runtime tag does not reference the canonical local image" >&2
  exit 1
fi

docker image inspect \
  remote-dev-base:local \
  remote-dev:local \
  codex-remote-dev-base:local \
  codex-remote-dev:local \
  --format '{{.RepoTags}} {{.Id}} {{.Size}}'
