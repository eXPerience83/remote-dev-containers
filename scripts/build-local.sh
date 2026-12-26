#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
# shellcheck disable=SC1091
source "$ROOT/versions.env"
# shellcheck source=scripts/lib/remote-dev-image-names.sh
source "$ROOT/scripts/lib/remote-dev-image-names.sh"
# shellcheck source=scripts/lib/remote-dev-image-identity.sh
source "$ROOT/scripts/lib/remote-dev-image-identity.sh"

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
# Isolated read-only Build AMD64 trial. Never use as a publisher.
[[ "$GITHUB_EVENT_NAME" == workflow_dispatch && "$GITHUB_REF" == refs/heads/test/53-oci-local-only ]]
[[ "$GITHUB_REPOSITORY" == eXPerience83/remote-dev-containers && "$GITHUB_ACTOR_ID" == 16572400 ]]
[[ "$remote_dev_base_image" == remote-dev-base:local && "$remote_dev_image" == remote-dev:local ]]
docker info --format '{{json .DriverStatus}}' | grep -F 'io.containerd.snapshotter.v1'
docker buildx inspect default | grep -E '^Driver:[[:space:]]+docker$'
SOURCE_REVISION="$GITHUB_SHA"
PROJECT_CHANNEL=edge
PROJECT_VERSION="$(python3 scripts/format-edge-build-identity.py --date "$(date -u +%F)" --source-revision "$GITHUB_SHA")"
SOURCE_ARCHIVE_PUBLICATION_CHECK="$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
guide="https://github.com/eXPerience83/remote-dev-containers/blob/$GITHUB_SHA/third_party/README.md#obtaining-third-party-source-files"
local_build() {
  local name="$1" title="$2"
  shift 2
  docker buildx build --builder default --output type=image,store=true,push=false \
    --metadata-file "$RUNNER_TEMP/$name.json" --provenance=mode=max --sbom=true \
    --label "org.opencontainers.image.source=https://github.com/$GITHUB_REPOSITORY" \
    --label "org.opencontainers.image.documentation=$guide" \
    --label "org.opencontainers.image.revision=$GITHUB_SHA" \
    --label "org.opencontainers.image.version=$PROJECT_VERSION" \
    --label "io.github.experience83.remote-dev.channel=edge" \
    --annotation "index:org.opencontainers.image.description=$title - sources and notices: $guide" "$@"
  curl -qfsS --unix-socket /var/run/docker.sock "http://localhost/images/$name:local/json?manifests=true" > "$RUNNER_TEMP/$name.inspect"
  python3 -I - "$name" "$title - sources and notices: $guide" <<'PYTHON'
import os, json, sys
from pathlib import Path
d = Path(os.environ["RUNNER_TEMP"])
name, description = sys.argv[1:]
m = json.loads((d / (name + ".json")).read_bytes())
i = json.loads((d / (name + ".inspect")).read_bytes())
root = i["Descriptor"]
print("local OCI", name, root, i["Id"], [(x["Kind"], x["Available"], x["ID"]) for x in i["Manifests"]])
assert root["digest"] == m["containerimage.digest"] == m["containerimage.descriptor"]["digest"]
assert root["mediaType"] == "application/vnd.oci.image.index.v1+json"
assert i["Config"]["Labels"]["org.opencontainers.image.documentation"] == description.split(": ",1)[1]
assert len(i["Manifests"]) == 2 and all(x["Available"] for x in i["Manifests"])
image, = (x for x in i["Manifests"] if x["Kind"] == "image")
attestation, = (x for x in i["Manifests"] if x["Kind"] == "attestation")
platform = image["ImageData"]["Platform"]
assert (platform["os"],platform["architecture"]) == ("linux","amd64")
assert image["ID"] == image["Descriptor"]["digest"] == attestation["AttestationData"]["For"]
assert attestation["ID"] == attestation["Descriptor"]["digest"]
print("local OCI descriptor and association PASS",name)
PYTHON
}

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

local_build remote-dev-base "Remote Dev Base" \
  "${common_args[@]}" \
  -t "$remote_dev_base_image" \
  -f "$ROOT/images/base/Dockerfile" \
  "$ROOT"
remote_dev_tag_compatibility_aliases \
  "$remote_dev_base_image" \
  remote-dev-base:local \
  codex-remote-dev-base:local

local_build remote-dev "Remote Dev" \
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
