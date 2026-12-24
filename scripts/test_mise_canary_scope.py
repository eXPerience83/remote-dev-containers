#!/usr/bin/env python3
"""Exercise the real git path comparison without network or vendor execution."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCOPE = Path(__file__).with_name("mise-canary-scope.py")
WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/build-amd64.yml"


class CanaryScopeTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")
        self.git("commit", "--allow-empty", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")

    def check_scope(self, base=None):
        return subprocess.run(
            ["python3", str(SCOPE), base or self.base, "HEAD"], cwd=self.root,
            capture_output=True, text=True, check=False,
        ).returncode

    def test_relevant_and_unrelated_paths(self):
        for path, expected in (
            ("docs/releases.md", 1),
            (".github/workflows/release-stable-amd64.yml", 1),
            ("scripts/stable-release-policy.py", 1),
            ("scripts/validate-release-channel-contract.py", 1),
            (".github/workflows/check-upstream.yml", 0),
            ("versions.env", 0),
            ("mise.lock", 0),
            (".mise/locks/python/uv.lock", 0),
            ("scripts/admit-mise-upstream.py", 0),
            ("scripts/validate-mise-bootstrap-lock.py", 0),
            ("scripts/preflight-python-upstream.py", 0),
        ):
            with self.subTest(path=path):
                self.git("reset", "--hard", self.base)
                target = self.root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("fixture")
                self.git("add", "--", path)
                self.git("commit", "-qm", path)
                self.assertEqual(self.check_scope(), expected)
        self.assertEqual(self.check_scope("invalid-revision"), 2)

    def test_live_canary_size_and_digest(self):
        # Exercise the actual shell checks without a network or vendor binary.
        scripts = self.root / "scripts"
        scripts.mkdir()
        canary = scripts / "test-upstream-mise-bootstrap.sh"
        shutil.copy(SCOPE.with_name(canary.name), canary)
        (self.root / "versions.env").write_text("MISE_VERSION=2026.12.13\nPYTHON_VERSION=3.14.11\n")
        (scripts / "admit-mise-upstream.py").write_text('print("2026.12.16")\n')
        for name, script in {
            "gh": 'cat "$FIXTURE/release.json"',
            "curl": 'printf "%s\n" "$@" > "$FIXTURE/arguments"\ncp "$FIXTURE/payload" "${!#}"',
        }.items():
            tool = self.root / name
            tool.write_text("#!/bin/bash\nset -eu\n" + script + "\n")
            tool.chmod(0o700)

        payload = b"x" * 1000001
        (self.root / "payload").write_bytes(payload)
        digest = "sha256:" + hashlib.sha256(payload).hexdigest()
        args = self.root / "arguments"
        for size, checksum, expected in (
            (300000000, digest, "out-of-range"),
            (300000001, digest, "out-of-range"),
            (1000000, digest, "out-of-range"),
            (1000001.5, digest, "out-of-range"),
            (271184576, digest, "size mismatch"),
            (len(payload), "sha256:" + "0" * 64, "FAILED"),
            (len(payload), digest, "OK latest verified mise"),
        ):
            with self.subTest(size=size, expected=expected):
                args.unlink(missing_ok=True)
                release = {"tag_name": "v2026.12.16", "assets": [{
                    "name": "mise-v2026.12.16-linux-x64", "size": size, "digest": checksum,
                }]}
                (self.root / "release.json").write_text(json.dumps(release))
                result = subprocess.run(
                    ["bash", str(canary)], cwd=self.root, capture_output=True, text=True,
                    env={"PATH": f"{self.root}:{os.environ['PATH']}", "FIXTURE": str(self.root),
                         "TMPDIR": str(self.root)}, check=False,
                )
                self.assertIn(expected, result.stdout + result.stderr)
                self.assertEqual(result.returncode == 0, expected.startswith("OK"))
                if expected == "out-of-range":
                    self.assertFalse(args.exists())
                else:
                    self.assertIn("--max-filesize\n300000000\n", args.read_text())

    def test_workflow_retains_live_and_pinned_checks(self):
        source = WORKFLOW.read_text()
        self.assertIn('python3 scripts/mise-canary-scope.py "$BASE_SHA" HEAD', source)
        self.assertIn('bash scripts/test-upstream-mise-bootstrap.sh', source)
        self.assertIn('if [[ "$status" != 1 ]]; then', source)
        self.assertIn('python3 scripts/test_admit_mise_upstream.py', source)
        self.assertIn('bash scripts/test-mise-publisher-fixture.sh remote-dev:local', source)


if __name__ == "__main__":
    unittest.main()
