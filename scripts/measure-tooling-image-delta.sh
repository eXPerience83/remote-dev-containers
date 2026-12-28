#!/usr/bin/env bash
# The optional comparison job runs on a disposable hosted runner only.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$root"
# shellcheck source=versions.env
source versions.env
revision="$(git rev-parse HEAD)"
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
base=images/base/Dockerfile
runtime=images/codex/Dockerfile
combined="$scratch/Runtime"
# Use the exact same instructions and defaults in the two layouts.
test "$(head -1 "$base")" = "$(head -1 "$runtime")"
grep -Fxq "FROM ubuntu:\${UBUNTU_VERSION}@\${UBUNTU_DIGEST}" "$base"
grep -Fxq "FROM \${BASE_IMAGE}" "$runtime"
{
  sed '/^FROM ubuntu:/s/$/ AS internal_base/' "$base"
  echo
  echo 'FROM internal_base AS runtime'
  tail -n +4 "$runtime"
} > "$combined"
args=(--builder default --platform linux/amd64 --output "type=image,store=true,push=false"
      --provenance=mode=max --sbom=true --progress=plain)
guide="https://github.com/eXPerience83/remote-dev-containers/blob/$revision/third_party/README.md#obtaining-third-party-source-files"
runtime_args=(--build-arg "SOURCE_REVISION=$revision" --build-arg "PROJECT_VERSION=$BASE_VERSION"
              --annotation "index:org.opencontainers.image.description=Remote Dev - sources and notices: $guide")
timings="$scratch/times"
build() {
  local key="$1" file="$2" tag="$3"
  shift 3
  local start=$SECONDS
  docker buildx build "${args[@]}" --metadata-file "$scratch/$key.json" \
      --tag "$tag" --file "$file" "$@" "$root" 2>&1 | tee "$scratch/$key.log"
  echo "$key $((SECONDS-start))" >> "$timings"
}
for pass in cold warm; do
  opts=()
  if [[ "$pass" == cold ]]; then opts=(--no-cache); fi
  build "$pass-base" "$base" remote-dev-base:pr2-before "${opts[@]}" \
      --annotation "index:org.opencontainers.image.description=Remote Dev Base - sources and notices: $guide"
  build "$pass-runtime" "$runtime" remote-dev:pr2-before "${opts[@]}" "${runtime_args[@]}" \
      --build-arg BASE_IMAGE=remote-dev-base:pr2-before
  build "$pass-single" "$combined" remote-dev:local "${opts[@]}" "${runtime_args[@]}"
done
docker tag remote-dev:local codex-remote-dev:local
docker tag remote-dev-base:pr2-before remote-dev-base:local
docker tag remote-dev-base:local codex-remote-dev-base:local
bash scripts/run-runtime-publication-probes.sh remote-dev:local
bash scripts/test-mise-project-resolution.sh remote-dev:local
bash scripts/test-validation-tools.sh remote-dev:local
python3 - "$scratch" "$revision" <<'PY'
import json,re,subprocess,sys
from pathlib import Path
root = Path(sys.argv[1])
report = {"revision": sys.argv[2], "cold": "no layer reuse, shared runner cache mounts", "builds": {}}
for line in (root/"times").read_text().splitlines():
    key, elapsed = line.split()
    log = (root/f"{key}.log").read_text()
    metadata = json.loads((root/f"{key}.json").read_text())
    report["builds"][key] = {
        "seconds": int(elapsed),
        "cached_steps": len(re.findall(r"^#\d+ CACHED", log, re.M)),
        "transfer_lines": [s for s in log.splitlines() if "transferring context:" in s],
        "index": metadata["containerimage.digest"],
    }
for name in ("remote-dev:pr2-before", "remote-dev:local", "remote-dev-base:pr2-before"):
    image=json.loads(subprocess.check_output(["docker","image","inspect",name]))[0]
    report[name]={"bytes":image["Size"],"layers":len(image["RootFS"]["Layers"])}
print(json.dumps(report,indent=2))
Path("tooling-image-delta.json").write_text(json.dumps(report,indent=2))
PY
echo "REMOTE_DEV_CHECK_PUBLICATION_OCI=single" >> "$GITHUB_ENV"
