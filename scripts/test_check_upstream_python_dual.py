#!/usr/bin/env python3
"""Regression guard for the bounded, write-capable Python/upstream update step."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

STEP = "      - name: Check stable upstream releases and review metadata\n"
RUN = "        run: |\n"
GUARD = (
    "if ! grep -Eq '^python = "
    '\\["3[.]14[.][0-9]+", "3[.]15[.][0-9]+"\\]$'
    "' mise.toml; then"
)
REQUIRED_ONCE = (
    GUARD,
    'sed -i "s|^python = .*|python = [\\"${latest_python}\\", \\"${latest_python_315}\\"]|" mise.toml',
    'replace_env PYTHON_VERSION "$latest_python"',
    'replace_env PYTHON_315_VERSION "$latest_python_315"',
    'replace_mise_tool node "$latest_node"',
    'node_major="${NODE_VERSION%%.*}"',
    'if [[ ! "$node_major" =~ ^[1-9][0-9]*$ || ! "$latest_node" =~ ^${node_major}\\.[0-9]+\\.[0-9]+$ ]]; then',
    'replace_mise_tool uv "$latest_uv"',
    'git commit -m "chore: update upstream versions and review evidence"',
    'git push --force-with-lease="refs/heads/$branch:$expected_head" -u origin "HEAD:refs/heads/$branch"',
    'git merge-base --is-ancestor "$base_sha" "$expected_head"',
    'verify_remote_refs "$expected_head"',
    'verify_remote_refs "$branch_head"',
    'gh pr create \\',
    'gh pr edit "$existing_pr" \\',
    'python3 scripts/sync-python-cli-notices.py --write',
    'bash scripts/validate-version-pins.sh',
)


def shell_step(text: str) -> str:
    """Extract the intended updater shell step, never an unrelated workflow step."""
    if text.count(STEP) != 1:
        raise AssertionError("upstream workflow needs exactly one update step")
    suffix = text.split(STEP, 1)[1]
    if RUN not in suffix:
        raise AssertionError("upstream update step must contain a script block")
    body = suffix.split(RUN, 1)[1]
    lines = []
    for line in body.splitlines():
        if line and not line.startswith("          "):
            break
        lines.append(line[10:] if line.startswith("          ") else "")
    if len(lines) < 250:
        raise AssertionError("truncated updater shell block")
    return "\n".join(lines) + "\n"


def validate_step(body: str) -> None:
    """Require syntactically valid Bash and one coherent update/PR flow."""
    result = subprocess.run(
        ["bash", "-n"], input=body, text=True, capture_output=True, check=False
    )
    if result.returncode:
        raise AssertionError(f"updater Bash syntax invalid: {result.stderr.strip()}")
    for fragment in REQUIRED_ONCE:
        if body.count(fragment) != 1:
            raise AssertionError(f"updater must contain exactly one {fragment!r}")
    if body.index(GUARD) > body.index('replace_mise_tool node "$latest_node"'):
        raise AssertionError("dual-Python guard must precede other mise updates")
    if body.index('git commit -m "chore: update upstream versions and review evidence"') > body.index('gh pr create \\'):
        raise AssertionError("updater must commit changes before proposing a PR")
    # The refreshed PyPI uv.lock graph must have matching wheel/license evidence
    # BEFORE validate-version-pins.sh checks the manifest's exact package set.
    lock_pos = body.index('MISE_BIN="$mise_bin" bash scripts/regenerate-mise-lock.sh')
    notice_pos = body.index('python3 scripts/sync-python-cli-notices.py --write')
    validate_pos = body.index('bash scripts/validate-version-pins.sh')
    if not lock_pos < notice_pos < validate_pos:
        raise AssertionError("updater must refresh CLI notices before strict validation")



def test_native_deferral(body: str, root: Path) -> None:
    """Run the actual selection logic with simultaneous native and unrelated deltas."""
    start = body.index("retain_native_pin() {")
    end = body.index("# Use the exact verified mise release", start)
    # The fixture runs only the local candidate selection, never the writer.
    fixture = """
set -eu
source versions.env
latest_gh="$GH_VERSION"
gh_amd64_sha256=changed
gh_arm64_sha256="$GH_ARM64_SHA256"
latest_codex=rust-v9.0.0
codex_amd64_sha256=changed
codex_arm64_sha256=changed
codex_code_mode_host_amd64_sha256=changed
codex_code_mode_host_arm64_sha256=changed
latest_npm=12.99.0
latest_uv=0.99.0
declare -A validation_versions=([YQ]=9.9.9 [SHFMT]=9.9.9 [ACTIONLINT]=9.9.9 [RUFF]=0.99.0)
"""
    check = """
[[ "$gh_amd64_sha256" == "$GH_AMD64_SHA256" && "$latest_codex" == "$CODEX_RELEASE_TAG" ]]
[[ "$codex_code_mode_host_amd64_sha256" == "$CODEX_CODE_MODE_HOST_AMD64_SHA256" ]]
[[ "$latest_npm" == "$NPM_VERSION" && "$latest_uv" == "$UV_VERSION" ]]
[[ "${validation_versions[YQ]}" == "$YQ_VERSION" && "${validation_versions[RUFF]}" == 0.99.0 ]]
"""
    result = subprocess.run(["bash"], input=fixture + body[start:end] + check,
                            cwd=root, text=True, capture_output=True, check=True)
    if "npm-cli: 12.99.0 requires native notice review" not in result.stdout:
        raise AssertionError("missing targeted native review diagnostic")


def test_locked_uv_resolver(body: str, root: Path) -> None:
    """The write job must reject substituted metadata or bytes before extraction."""
    start = body.index("# Bind the resolver to the reviewed lock")
    end = body.index("# Reuse the verified mise binary", start)
    fixture = """
set -euo pipefail
latest_uv=0.1.0
curl_args=()
workdir="$PWD"
gh() { :; }
release_sha256() { printf '%s' "$DIGEST"; }
curl() { cp payload uv.tar.gz; }
tar() { touch extracted; }
"""
    payload = b"reviewed resolver"
    digest = hashlib.sha256(payload).hexdigest()
    url = "https://github.com/astral-sh/uv/releases/download/0.1.0/uv-x86_64-unknown-linux-gnu.tar.gz"
    with tempfile.TemporaryDirectory(prefix="upstream-uv-") as tmp:
        work = Path(tmp)
        (work / "scripts").mkdir()
        shutil.copy(root / "scripts/standalone_artifact_common.py", work / "scripts")
        lock = '[[tools.uv]]\nversion = "0.1.0"\n'
        for platform in ("linux-x64", "linux-arm64"):
            lock += (f'[tools.uv."platforms.{platform}"]\n'
                     f'url = "{url}"\nchecksum = "sha256:{digest}"\n')
        for locked_url, metadata, data, error in (
            (url, digest, payload, ""),
            (url, "0" * 64, b"changed", "digest differs from mise.lock"),
            (url, digest, b"changed", "FAILED"),
            (url.replace("github.com", "example.invalid"), digest, payload, "URL differs from mise.lock"),
        ):
            (work / "extracted").unlink(missing_ok=True)
            (work / "payload").write_bytes(data)
            (work / "mise.lock").write_text(lock.replace(url, locked_url))
            result = subprocess.run(["bash"], input=f"DIGEST={metadata}\n" + fixture + body[start:end],
                                    cwd=work, text=True, capture_output=True)
            if (result.returncode == 0) != (not error) or (work / "extracted").exists() != (not error):
                raise AssertionError(f"unexpected uv resolver result: {result}")
            if error not in result.stderr + result.stdout:
                raise AssertionError(f"missing uv diagnostic: {error}")


def simulate_version_updates(
    body: str, root: Path, *, fixture_content: str | None = None
) -> None:
    """Exercise the real updater against either reviewed or already-updated pins."""
    start_marker = "# Python deliberately carries two ordered exact versions in one mise tool."
    stop_marker = "python3 scripts/update-context7-review.py"
    if body.count(start_marker) != 1 or body.count(stop_marker) != 1:
        raise AssertionError("Python updater fragment is missing or duplicated")
    start = body.index(start_marker)
    end = body.index(stop_marker, start)
    patch = body[start:end]
    original = (
        fixture_content if fixture_content is not None
        else (root / "mise.toml").read_text(encoding="utf-8")
    )
    reviewed = tomllib.loads(original)
    old_tools = reviewed["tools"]
    old_python = old_tools["python"]
    if not isinstance(old_python, list) or len(old_python) != 2:
        raise AssertionError("fixture requires both Python versions")
    new_python = [
        f"3.14.{int(old_python[0].split('.')[2]) + 1}",
        f"3.15.{int(old_python[1].split('.')[2]) + 1}",
    ]
    replacements = {
        "latest_python": new_python[0],
        "latest_python_315": new_python[1],
        "latest_node": old_tools["node"].split(".")[0] + ".999.0",
        "latest_uv": "0.999.0",
    }
    # Derive the simulated upstream results from the *input fixture*. The real
    # workflow calls this test both before and after changing version pins:
    # hard-coded old values would silently downgrade updated tools in the test.
    simulated_versions = {
        "RUFF": old_tools["pypi:ruff"]["version"],
        "PYTEST": old_tools["pypi:pytest"]["version"],
        "PRE_COMMIT": old_tools["pypi:pre-commit"]["version"],
        "YQ": old_tools["yq"],
        "SHFMT": old_tools["shfmt"],
        "ACTIONLINT": old_tools["actionlint"],
    }
    for name, version in simulated_versions.items():
        if not isinstance(version, str) or not version.replace(".", "").isdigit():
            raise AssertionError(f"invalid {name} version in test fixture: {version!r}")
    version_assignments = " ".join(
        f"[{name}]={version}" for name, version in simulated_versions.items()
    )
    setup = [
        "set -euo pipefail",
        'replace_env() { :; }',
        f"declare -A validation_versions=({version_assignments})",
        'replace_mise_tool() {',
        '  local name="$1" value="$2"',
        '  grep -q "^${name} = \\"" mise.toml',
        '  sed -i "s|^${name} = .*|${name} = \\"${value}\\"|" mise.toml',
        '}',
    ]
    for name, value in replacements.items():
        setup.append(f'{name}="{value}"')
    script = "\n".join(setup) + "\n" + patch

    with tempfile.TemporaryDirectory(prefix="upstream-python-flow-") as tmp:
        config = Path(tmp) / "mise.toml"
        config.write_text(original, encoding="utf-8")

        def execute() -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                ["bash", "-c", script],
                cwd=tmp, text=True, capture_output=True, check=False,
                timeout=15,
            )

        result = execute()
        if result.returncode:
            raise AssertionError(
                f"valid dual-Python patch failed (exit {result.returncode}): {result.stderr}"
            )
        with config.open("rb") as handle:
            updated = tomllib.load(handle)
        expected = dict(old_tools, python=new_python, node=replacements["latest_node"], uv=replacements["latest_uv"])
        for tool in ("ruff", "pytest", "pre-commit"):
            expected["pypi:" + tool] = dict(old_tools["pypi:" + tool], python=new_python[0])
        if updated["tools"] != expected or updated["settings"] != reviewed["settings"]:
            different_tools = sorted(
                key for key in expected if updated["tools"].get(key) != expected[key]
            )
            raise AssertionError(
                "updater failed to preserve expected pins or Python update; "
                f"mismatched tools: {different_tools}"
            )

        # Malformed/reversed pins must fail closed before changing the other tools.
        for invalid in (
            f'python = ["{old_python[1]}", "{old_python[0]}"]',
            f'python = "{old_python[0]}"',
        ):
            broken = original.replace(
                f'python = ["{old_python[0]}", "{old_python[1]}"]', invalid
            )
            if broken == original:
                raise AssertionError("invalid fixture could not replace reviewed Python declaration")
            config.write_text(broken, encoding="utf-8")
            result = execute()
            if result.returncode == 0 or config.read_text(encoding="utf-8") != broken:
                raise AssertionError("updater modified a malformed dual-Python fixture")


def simulate_post_update_pin_fixture(body: str, root: Path) -> None:
    """The updater's version-pin test must also work after a real upstream bump."""
    original = (root / "mise.toml").read_text(encoding="utf-8")
    tools = tomllib.loads(original)["tools"]
    fixture = original

    # Reproduce a candidate update that has already changed both PyPI and
    # Aqua tool versions, while pytest can still be held back by the age gate.
    for tool in ("ruff", "pre-commit"):
        pin = tools[f"pypi:{tool}"]
        previous = pin["version"]
        newer = previous.rsplit(".", 1)[0] + "." + str(int(previous.rsplit(".", 1)[1]) + 1)
        old_line = f'"pypi:{tool}" = {{ version = "{previous}", python = "{pin["python"]}" }}'
        new_line = f'"pypi:{tool}" = {{ version = "{newer}", python = "{pin["python"]}" }}'
        if fixture.count(old_line) != 1:
            raise AssertionError(f"missing fixture pin for pypi:{tool}")
        fixture = fixture.replace(old_line, new_line, 1)

    old_yq = tools["yq"]
    new_yq = old_yq.rsplit(".", 1)[0] + "." + str(int(old_yq.rsplit(".", 1)[1]) + 1)
    old_line = f'yq = "{old_yq}"'
    if fixture.count(old_line) != 1:
        raise AssertionError("missing fixture pin for yq")
    fixture = fixture.replace(old_line, f'yq = "{new_yq}"', 1)
    simulate_version_updates(body, root, fixture_content=fixture)



def simulate_publication(body: str) -> None:
    """Exercise the actual publication guards against disposable Git refs."""
    verify_start = body.index("verify_remote_refs() {")
    verify_end = body.index("if git diff --cached --quiet; then", verify_start)
    push_start = body.index('if [[ -n "$expected_head" ]] &&', verify_end)
    push_end = body.index('branch_head="$(git rev-parse HEAD)"', push_start)
    guard_start = body.index('bot_email="41898282+github-actions[bot]')
    guard_end = body.index('git show "$remote_ref:', guard_start)
    ownership = body[guard_start:guard_end]
    script = "set -euo pipefail\n" + ownership + "\n" + body[verify_start:verify_end] + body[push_start:push_end]
    bot = "41898282+github-actions[bot]@users.noreply.github.com"
    branch = "automation/update-upstreams"
    for scenario in ("current", "stale", "changed", "create", "main-race", "branch-race", "manual", "evidence"):
        with tempfile.TemporaryDirectory(prefix="upstream-publication-") as tmp:
            root = Path(tmp)
            remote = root / "remote.git"
            checkout = root / "checkout"
            subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
            subprocess.run(["git", "init", "-b", "main", str(checkout)], check=True, capture_output=True)

            def git(*args: str) -> str:
                return subprocess.run(
                    ["git", *args], cwd=checkout, check=True, text=True, capture_output=True
                ).stdout.strip()

            git("config", "user.name", "github-actions[bot]")
            git("config", "user.email", bot)
            git("remote", "add", "origin", str(remote))
            git("commit", "--allow-empty", "-m", "base")
            initial = git("rev-parse", "HEAD")
            git("push", "origin", "main")
            git("checkout", "-b", branch)
            (checkout / "versions.env").write_text("new\n", encoding="utf-8")
            git("add", "versions.env")
            git("commit", "-m", "chore: update upstream versions and review evidence")
            if scenario == "manual":
                git("-c", "user.email=human@example.invalid", "commit", "--allow-empty", "-m", "manual edit")
            if scenario == "evidence":
                git("commit", "--allow-empty", "-m", "chore: refresh Antigravity reviewed evidence")
            old_head = git("rev-parse", "HEAD")
            if scenario != "create":
                git("push", "origin", branch)
            git("checkout", "main")
            if scenario == "stale":
                git("commit", "--allow-empty", "-m", "main advances")
                git("push", "origin", "main")
            base = git("rev-parse", "HEAD")
            git("checkout", "-B", branch)
            (checkout / "versions.env").write_text(
                "different\n" if scenario == "changed" else "new\n", encoding="utf-8"
            )
            git("add", "versions.env")
            git("commit", "-m", "chore: update upstream versions and review evidence")
            candidate = git("rev-parse", "HEAD")
            expected = "" if scenario == "create" else old_head
            if scenario == "main-race":
                git("push", "origin", f"{candidate}:refs/heads/main")
            if scenario == "branch-race":
                git("push", "--force", "origin", f"{initial}:refs/heads/{branch}")
            # Creation has no previous commit; the workflow skips ownership checks.
            active_script = script if expected else "set -euo pipefail\n" + body[verify_start:verify_end] + body[push_start:push_end]
            setup = (
                f'base_sha="{base}"\nexpected_head="{expected}"\n'
                f'branch="{branch}"\n'
            )
            result = subprocess.run(
                ["bash", "-c", setup + active_script], cwd=checkout, text=True,
                capture_output=True, check=False, timeout=20,
            )
            remote_ref = git("ls-remote", "origin", f"refs/heads/{branch}")
            actual = remote_ref.split()[0] if remote_ref else ""
            if scenario in ("manual", "main-race", "branch-race"):
                if result.returncode == 0 or actual != (initial if scenario == "branch-race" else old_head):
                    raise AssertionError(f"unsafe publication accepted: {scenario}: {result.stderr}")
            else:
                wanted = old_head if scenario in ("current", "evidence") else candidate
                if result.returncode or actual != wanted:
                    raise AssertionError(f"publication failed: {scenario}: {result.stderr}")
                if git("merge-base", base, actual) != base:
                    raise AssertionError(f"published head is behind main: {scenario}")


def expect_rejection(body: str) -> None:
    try:
        validate_step(body)
    except AssertionError:
        return
    raise AssertionError("unsafe/corrupted updater fixture was accepted")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    root = parser.parse_args().root
    body = shell_step((root / ".github/workflows/check-upstream.yml").read_text(encoding="utf-8"))
    test_native_deferral(body, root)
    test_locked_uv_resolver(body, root)
    validate_step(body)
    simulate_version_updates(body, root)
    simulate_post_update_pin_fixture(body, root)
    simulate_publication(body)
    expect_rejection(body.replace(GUARD, GUARD.replace("' mise.toml; then", ""), 1))
    expect_rejection(body + '\ngit commit -m "chore: update upstream versions and review evidence"\n')
    expect_rejection(body.replace('replace_env PYTHON_315_VERSION "$latest_python_315"', "# removed 3.15 update", 1))
    expect_rejection(body.replace(r'^${node_major}\.', r'^24\.', 1))
    expect_rejection(body.replace(
        'python3 scripts/sync-python-cli-notices.py --write\n'
        'bash scripts/validate-version-pins.sh',
        'bash scripts/validate-version-pins.sh\n'
        'python3 scripts/sync-python-cli-notices.py --write',
        1,
    ))
    print("Dual-Python updater shell, offline pin mutation and single-flow regressions: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
