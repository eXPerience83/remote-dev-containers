#!/usr/bin/env bash
# Disposable Semgrep CE experiment (#397). Run from a clean development checkout.
set -euo pipefail
umask 077
if [[ $# != 1 ]]; then
  echo "Usage: bash scripts/semgrep-pilot.sh PRIVATE_NEW_REPORT_DIRECTORY" >&2
  exit 2
fi
report="$1"
mkdir -- "$report"
report="$(realpath "$report")"
repo="$(git rev-parse --show-toplevel)"
source_sha="$(git -C "$repo" rev-parse HEAD)"
rules_sha=a5ad1714f00c9f7fde980cab0ea1d6dc6d414fd2
digest=semgrep/semgrep@sha256:0c8dfa7aa1ca8c50233ec9110e8cd88d139dedd603d56507493f74c6f4b3e062 # CE 1.187.0
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
mkdir "$scratch/source" "$scratch/rules"
git -C "$repo" archive "$source_sha" | tar -x -C "$scratch/source"
git init -q "$scratch/upstream"
git -C "$scratch/upstream" -c core.hooksPath=/dev/null fetch --quiet --depth=1 https://github.com/semgrep/semgrep-rules.git "$rules_sha"
[[ "$(git -C "$scratch/upstream" rev-parse FETCH_HEAD)" == "$rules_sha" ]]
git -C "$scratch/upstream" archive "$rules_sha" bash dockerfile python yaml/github-actions yaml/docker-compose | tar -x -C "$scratch/rules"
# Select rule YAML, not test fixtures. No local suppressions or registry queries.
find "$scratch/rules" -type f \( -name '*.test.yaml' -o -name '*.test.yml' \) -delete
docker pull --platform linux/amd64 "$digest" >"$report/pull.log" 2>&1
printf 'source=%s\nrules=%s\nimage=%s\n' "$source_sha" "$rules_sha" "$digest" | tee "$report/identity.txt"
# No Docker socket, host credentials, network, writable source or rule mount.
common=(--rm --platform linux/amd64 --network none --cap-drop ALL
  --security-opt no-new-privileges --read-only --tmpfs /tmp:rw,nosuid,nodev,size=1g,mode=1777
  --user "$(id -u):$(id -g)" -e HOME=/tmp -e SEMGREP_SETTINGS_FILE=/tmp/settings.yml
  -e SEMGREP_SEND_METRICS=off -e SEMGREP_ENABLE_VERSION_CHECK=false --entrypoint semgrep
  --mount "type=bind,source=$scratch/source,target=/src,readonly"
  --mount "type=bind,source=$scratch/rules,target=/rules,readonly" --workdir /src)
docker run "${common[@]}" "$digest" scan --disable-version-check --version >"$report/version.txt" 2>"$report/version.stderr"
cat "$report/version.txt"
start=$SECONDS
status=0
docker run "${common[@]}" "$digest" scan --oss-only --metrics=off --disable-version-check \
  --disable-nosem --no-git-ignore --json --verbose --time \
  --config /rules/bash --config /rules/dockerfile --config /rules/python \
  --config /rules/yaml/github-actions --config /rules/yaml/docker-compose . \
  >"$report/findings.json" 2>"$report/scan.stderr" || status=$?
elapsed=$((SECONDS - start))
printf 'scan_exit=%s\nscan_seconds=%s\n' "$status" "$elapsed" | tee "$report/status.txt"
# The raw report stays in the caller's private directory. Only counts go to CI.
python3 - "$report/findings.json" "$status" "$scratch/source" <<'PY'
import json
import re
import sys
from collections import Counter
from pathlib import Path

try:
    data = json.loads(Path(sys.argv[1]).read_text())
    results = data["results"]
    errors = data["errors"]
    paths = data["paths"]
except (OSError, ValueError, KeyError, TypeError):
    print("No usable scan report; experiment inconclusive.")
    raise SystemExit(2)
print("Findings:", len(results))
print("Files scanned:", len(paths.get("scanned", [])))
print("Reported skipped paths:", len(paths["skipped"]) if "skipped" in paths else "not reported")
print("Rules with findings:", len({r["check_id"] for r in results}))
print("Scan errors:", len(errors))
# Only fixed category names are emitted: never paths, messages, snippets or rule IDs.
def category(value):
    if isinstance(value, list) and value:
        value = value[0]
    if not isinstance(value, str):
        return "other"
    key = "".join(c for c in value.lower() if c.isascii() and c.isalnum())
    allowed = {
        "parseerror": "parse error", "partialparsing": "partial parsing",
        "syntaxerror": "syntax error", "lexicalerror": "lexical error",
        "ruleparseerror": "rule parse error", "patternparseerror": "pattern parse error",
        "invalidruleschemaerror": "invalid rule schema", "invalidyaml": "invalid YAML",
        "timeout": "timeout", "fixpointtimeout": "fixpoint timeout",
        "outofmemory": "out of memory", "fatalerror": "fatal error",
        "matchingerror": "matching error", "incompatiblerule": "incompatible rule",
        "missingplugin": "missing plugin", "astbuildererror": "AST builder error",
        "toomanymatches": "too many matches",
        "semmatchingerror": "matching error",
    }
    return allowed.get(key, "other")

def skipped_category(value):
    allowed = {
        "too_big": "too large", "too_minified": "minified",
        "excluded": "excluded", "ignored": "ignored",
        "wrong_language": "unsupported language",
        "unsupported_language": "unsupported language",
        "analysis_failed": "analysis failed",
        "semgrepignore_patterns_match": "ignore pattern",
        "size_limit": "size limit",
        "binary": "binary",
    }
    return allowed.get(value, "other") if isinstance(value, str) else "other"

print("Scan error categories:", dict(Counter(
    category(e.get("type", e.get("error_type"))) if isinstance(e, dict) else "other"
    for e in errors)))
print("Skipped reason categories:", dict(Counter(
    skipped_category(p.get("reason")) if isinstance(p, dict) else "other"
    for p in paths.get("skipped", []))))
print("Scanned file types:", dict(Counter(
    "Dockerfile" if Path(p).name.startswith("Dockerfile") else
    Path(p).suffix if Path(p).suffix in {".py", ".sh", ".bash", ".yml", ".yaml", ".js", ".json", ".toml", ".md"} else "other"
    for p in paths.get("scanned", []) if isinstance(p, str))))
print("Severity counts:", dict(Counter(r.get("extra", {}).get("severity", "unknown") for r in results)))
# Parser diagnostics only, restricted to existing regular files in the public
# git archive. Never print finding locations, parser messages or snippets.
root = Path(sys.argv[3]).resolve()
for error in errors:
    if not isinstance(error, dict) or category(error.get("type", error.get("error_type"))) != "partial parsing":
        continue
    raw = error.get("path")
    if not isinstance(raw, str):
        print("Partial parser target: unavailable")
        continue
    if raw.startswith("/src/"):
        raw = raw[len("/src/"):]
    if raw.startswith("./"):
        raw = raw[2:]
    target = root / raw
    if (re.fullmatch(r"[A-Za-z0-9_./+@-]{1,240}", raw)
            and not Path(raw).is_absolute()
            and ".." not in Path(raw).parts
            and target.is_file()
            and target.resolve().is_relative_to(root)):
        print("Partial parser target:", raw)
    else:
        print("Partial parser target: unavailable")

if int(sys.argv[2]) or not paths.get("scanned"):
    print("FAILED: no successful usable scan.")
    raise SystemExit(2)
if errors:
    if all(isinstance(e, dict) and category(e.get("type", e.get("error_type"))) == "partial parsing" for e in errors):
        print("PARTIAL: parser limitations remain; coverage NOT accepted.")
        raise SystemExit(3)
    print("FAILED: unexpected scan errors; coverage NOT accepted.")
    raise SystemExit(2)
print("COMPLETE: no reported scan errors; findings still require triage.")
PY
