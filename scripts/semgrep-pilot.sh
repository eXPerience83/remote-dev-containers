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
# The raw report stays in the caller's private directory. Only sanitized aggregates and parser-only targets go to CI.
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
# Error categories are fixed labels, never raw messages or snippets.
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
    # Exact v1.187.0 SkipReason variants (normalize case and separators).
    allowed.update({
        "always_skipped": "always skipped",
        "cli_include_flags_do_not_match": "include flag",
        "cli_exclude_flags_match": "exclude flag",
        "exceeded_size_limit": "size limit",
        "analysis_failed_parser_or_internal_error": "parser or internal error",
        "excluded_by_config": "config exclusion",
        "minified": "minified",
        "irrelevant_rule": "irrelevant rule",
        "too_many_matches": "too many matches",
        "gitignore_patterns_match": "gitignore pattern",
        "dotfile": "dotfile",
        "nonexistent_file": "nonexistent file",
        "insufficient_permissions": "insufficient permissions",
    })
    if isinstance(value, list) and value:
        value = value[0]
    if not isinstance(value, str):
        return "other"
    key = re.sub(r"[^a-z0-9]", "", value.lower())
    return {re.sub(r"[^a-z0-9]", "", k): v for k, v in allowed.items()}.get(key, "other")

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
# Rule names are public upstream identifiers, not locations. Restrict output
# to identifiers matching the selected pinned rule namespaces.
def public_rule(value):
    if (isinstance(value, str)
            and re.fullmatch(r"[A-Za-z0-9_.-]{1,240}", value)
            and any(part in {"bash", "dockerfile", "python", "github-actions", "docker-compose"}
                    for part in value.split("."))):
        return value
    return "unclassified-rule"

def severity(value):
    return value if value in ("INFO", "WARNING", "ERROR", "INVENTORY", "EXPERIMENT", "LOW", "MEDIUM", "HIGH", "CRITICAL") else "unknown"

def file_kind(value):
    if not isinstance(value, str):
        return "other"
    path = Path(value)
    if path.name.startswith("Dockerfile") or path.name.endswith(".Dockerfile"):
        return "Dockerfile"
    if path.suffix in (".sh", ".bash"):
        return "Bash"
    if path.suffix == ".py":
        return "Python"
    if path.suffix in (".yml", ".yaml"):
        if ".github" in path.parts and "workflows" in path.parts:
            return "GitHub Actions"
        if "compose" in path.parts or "compose" in path.name.lower():
            return "Compose YAML"
        return "Other YAML"
    return "other"

by_rule = Counter()
by_rule_severity = Counter()
by_kind = Counter()
for result in results:
    rule = public_rule(result.get("check_id"))
    level = severity(result.get("extra", {}).get("severity"))
    by_rule[rule] += 1
    by_rule_severity[(rule, level)] += 1
    by_kind[file_kind(result.get("path"))] += 1
print("Severity counts:", dict(Counter(severity(r.get("extra", {}).get("severity")) for r in results)))
print("Findings by rule (no locations):")
for rule, count in sorted(by_rule.items(), key=lambda item: (-item[1], item[0])):
    levels = {level: n for (name, level), n in sorted(by_rule_severity.items()) if name == rule}
    print("RULE", rule, "count=", count, "severity=", levels)
print("Findings by target type:", dict(sorted(by_kind.items())))
# Inventory vs observed scan paths: file type is not proof a specific
# language parser or security rule ran. Never equate generic matches with coverage.
root = Path(sys.argv[3]).resolve()
def normalized_target(raw):
    if not isinstance(raw, str):
        return None
    if raw.startswith("/src/"):
        raw = raw[len("/src/"):]
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts:
        return None
    return path.as_posix()

inventory = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and not p.is_symlink()}
observed = {normalized_target(p) for p in paths.get("scanned", [])}
observed.discard(None)
total_by_kind = Counter(file_kind(p) for p in inventory)
scanned_by_kind = Counter(file_kind(p) for p in inventory & observed)
print("Tracked regular file inventory:", len(inventory))
print("Tracked regular files reported scanned:", len(inventory & observed))
for kind, total in sorted(total_by_kind.items()):
    print("COVERAGE", kind, "reported_scanned=", scanned_by_kind[kind], "inventory=", total)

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
