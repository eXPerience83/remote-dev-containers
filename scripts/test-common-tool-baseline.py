#!/usr/bin/env python3
"""Host-safe data validation and real consumer regressions; no vendor credentials."""
import os
from pathlib import Path
import re
import shlex
import sys
import subprocess
import tempfile
import unittest

from exchange_fixture import adapt_exchange_off

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'config/common-tool-baseline.txt'
LIB = ROOT / 'scripts/common-tool-baseline.sh'


class CommonBaselineTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.manifest = self.root / 'baseline.txt'
        self.manifest.write_bytes(MANIFEST.read_bytes())

    def read(self):
        return subprocess.run(
            ['bash', '-c', 'source "$1"; remote_dev_read_common_tool_baseline "$2"',
             '_', str(LIB), str(self.manifest)], capture_output=True, text=True, timeout=5)

    def test_canonical_inventory_and_documentation(self):
        result = self.read()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, MANIFEST.read_text())
        commands = result.stdout.splitlines()
        self.assertEqual(len(commands), len(set(commands)))
        section = (ROOT / 'docs/tool-matrix.md').read_text().split('| Area | Public commands |')[1].split('## Role-specific')[0]
        self.assertEqual(set(re.findall(r'`([a-z][a-z0-9-]*)`', section)), set(commands))
        self.assertTrue(set(commands).isdisjoint({'codex', 'agy', 'tini', 'mypy', 'run-codex', 'run-antigravity'}))

    def test_reject_invalid_data_without_output_or_execution(self):
        marker = self.root / 'executed'
        for text in ('', '\n', 'bash\n\n', 'bash\nbash\n', 'bash\r\n', 'bash args\n', '/bin/bash\n', '# comment\n', f'bash\n$(touch {marker})\n', f'bash;touch {marker}\n'):
            with self.subTest(text=text):
                self.manifest.write_text(text)
                result = self.read()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')
                self.assertFalse(marker.exists())

    def test_reject_missing_symlink_and_fifo(self):
        self.manifest.unlink()
        self.assertNotEqual(self.read().returncode, 0)
        self.manifest.symlink_to(MANIFEST)
        self.assertNotEqual(self.read().returncode, 0)
        self.manifest.unlink()
        os.mkfifo(self.manifest)
        self.assertNotEqual(self.read().returncode, 0)

    def consumer(self, name):
        # Substitute only installed paths in a private copy; run the real script.
        text = (ROOT / 'scripts' / name).read_text()
        library = self.root / 'reader.sh'
        library.write_text(LIB.read_text().replace('/usr/share/remote-dev/common-tool-baseline.txt', str(self.manifest)))
        paths = self.root / 'antigravity-paths.sh'
        paths.write_text((ROOT / 'scripts/lib/antigravity-paths.sh').read_text().replace('/root', str(self.root)))
        replacements = {
            '/usr/local/lib/remote-dev/common-tool-baseline.sh': str(library),
            '/usr/local/lib/remote-dev/remote-dev-runtime.sh': str(ROOT / 'scripts/lib/remote-dev-runtime.sh'),
            '/usr/local/lib/remote-dev/antigravity-paths.sh': str(paths),
            '/usr/local/bin/remote-dev-codex-runtime': str(self.root / 'missing-codex-runtime'),
            '/usr/local/bin/remote-dev-context7': str(self.root / 'missing-context7'),
        }
        if name == 'remote-dev-doctor.sh':
            text = adapt_exchange_off(text, ROOT / 'scripts/lib/exchange_mount.py', self.root)
        for old, new in replacements.items():
            text = text.replace(old, shlex.quote(new))
        fixture = self.root / name
        fixture.write_text(text)
        # Exclude host vendor CLIs and mise shims; diagnostics may report missing
        # unrelated state, but must check every manifest entry without networking.
        env = dict(PATH='/usr/bin:/bin', HOME=str(self.root), WORKSPACE=str(self.root),
                   GH_CONFIG_DIR=str(self.root / 'gh'), CODEX_HOME=str(self.root / 'codex'),
                   REMOTE_DEV_CODEX_RUNTIME_ROOT=str(self.root / 'codex-runtime'))
        return ['bash', str(fixture)], env

    def test_offline_tool_inventory_observes_only_own_role(self):
        self.manifest.write_text("bash\nshellcheck\n")
        (self.root / "browser-archives.json").write_bytes(
            (ROOT / "config/playwright-browser-archives.json").read_bytes())
        script = (ROOT / "scripts/remote-dev-version.sh").read_text()
        for src, dst in {
            "/usr/local/lib/remote-dev": str(self.root),
            "/usr/share/remote-dev": str(self.root),
            "/usr/local/bin": str(self.root),
            "/usr/share/doc/remote-dev": str(ROOT),
        }.items():
            script = script.replace(src, dst)
        path = self.root / "version"
        path.write_text(script)
        for name in ("remote-dev-image-identity.sh", "remote-dev-runtime.sh", "format-short-revision.sh"):
            (self.root / name).write_bytes((ROOT / "scripts/lib" / name).read_bytes())
        runtime = self.root / "remote-dev-runtime.sh"
        runtime.write_text(runtime.read_text().replace("/usr/local/lib/remote-dev/python", sys.executable)
                           .replace("/usr/local/bin/install-verified-playwright-browser", str(self.root / "browser")))
        (self.root / "browser").write_text(
            'import os, sys\n'
            'assert sys.argv[1] == "--arch" and sys.argv[3:] == ["--status"]\n'
            'assert "HTTP_PROXY" not in os.environ and os.environ["HOME"] == "/"\n'
            'print("Chromium status for " + os.environ["REMOTE_DEV_ROLE"])\n'
            'sys.exit(1 if os.path.exists(__file__ + ".damaged") else 0)\n')
        (self.root / "common-tool-baseline.sh").write_text(LIB.read_text().replace(
            "/usr/share/remote-dev/common-tool-baseline.txt", str(self.manifest)))
        for name in ("remote-dev-codex-runtime", "remote-dev-antigravity"):
            helper = self.root / name
            helper.write_text(f'#!/bin/sh\n[ "$*" = "status --menu" ] || exit 1\necho {name}\n')
            helper.chmod(0o755)
        tools = self.root / "remote-dev-tools"
        tools.write_text('#!/bin/sh\n[ "$*" = "status" ] || exit 1\necho "Go state for $REMOTE_DEV_ROLE"\n')
        tools.chmod(0o755)
        notices = self.root / "remote-dev-notices"
        notices.write_bytes((ROOT / "scripts/remote-dev-notices.sh").read_bytes())
        notices.chmod(0o755)
        def inventory(role):
            return subprocess.run(["bash", path, "--tools"], capture_output=True, text=True,
                env=dict(PATH="/usr/bin:/bin", HOME=str(self.root), REMOTE_DEV_ROLE=role, HTTP_PROXY="fixture",
                         REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY="1"), timeout=5)

        for role in ("codex", "antigravity", "shell", "launcher", "unknown"):
            with self.subTest(role=role):
                result = inventory(role)
                if role in ("launcher", "unknown"):
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    continue
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("shellcheck\tavailable", result.stdout)
                self.assertIn("Playwright", result.stdout)
                self.assertIn("unknown (offline)", result.stdout)
                self.assertEqual("remote-dev-codex-runtime" in result.stdout, role == "codex")
                self.assertEqual("remote-dev-antigravity" in result.stdout, role == "antigravity")
                self.assertEqual(f"Go state for {role}" in result.stdout, role in ("codex", "antigravity"))
                self.assertIn("Playwright MCP: local npm bundle", result.stdout)
                self.assertEqual(f"Chromium status for {role}" in result.stdout,
                                 role in ("codex", "antigravity") and os.geteuid() == 0)
                if role in ("codex", "antigravity") and os.geteuid() == 0:
                    damaged = self.root / "browser.damaged"
                    damaged.touch()
                    result = inventory(role)
                    damaged.unlink()
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f"Go state for {role}", result.stdout)
                self.assertEqual("OpenAI Developer Docs: remote MCP" in result.stdout, role == "codex")
                self.assertEqual("OpenAI Codex CLI" in result.stdout, role == "codex")
                self.assertEqual("native OAuth" in result.stdout, role == "antigravity")
                self.assertEqual("optional API key" in result.stdout, role == "codex")

    def test_base_verify_consumes_manifest_and_fails_closed(self):
        self.manifest.write_text('contract-probe\n')
        args, env = self.consumer('base-verify.sh')
        result = subprocess.run(args, env=env, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertIn('MISSING: contract-probe', result.stderr)
        self.manifest.write_text('bash\n\n')
        result = subprocess.run(args, env=env, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertIn('invalid command name', result.stderr)
        self.assertNotIn('MISSING:', result.stderr)

    def test_doctor_shared_baseline_role_separation_and_launcher_exemption(self):
        self.manifest.write_text(MANIFEST.read_text() + 'contract-probe\n')
        args, env = self.consumer('remote-dev-doctor.sh')
        for role in ('codex', 'antigravity', 'shell', 'launcher'):
            with self.subTest(role=role):
                result = subprocess.run(args, env=dict(env, REMOTE_DEV_ROLE=role, REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY='1'), capture_output=True, text=True, timeout=10)
                output = result.stdout
                if role == 'launcher':
                    self.assertNotIn('Public common baseline:', output)
                    self.assertNotIn('contract-probe', output)
                else:
                    baseline = output.split('Public common baseline:\n')[1].split('Remote Dev operational commands:')[0]
                    self.assertEqual([line.split()[0] for line in baseline.splitlines() if line.strip()], self.manifest.read_text().splitlines())
                    self.assertRegex(baseline, r'contract-probe\s+MISSING')
                    if role == 'codex':
                        self.assertIn('Codex commands:', output)
                        self.assertNotIn('Antigravity commands', output)
                    elif role == 'antigravity':
                        self.assertIn('Antigravity commands', output)
                        self.assertNotIn('Codex commands:', output)
                self.manifest.write_text('bash\n\n')
                invalid = subprocess.run(args, env=dict(env, REMOTE_DEV_ROLE=role, REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY='1'), capture_output=True, text=True, timeout=10)
                if role == 'launcher':
                    self.assertNotIn('common tool baseline', invalid.stderr)
                else:
                    self.assertNotEqual(invalid.returncode, 0)
                    self.assertIn('invalid command name', invalid.stderr)
                self.manifest.write_text(MANIFEST.read_text() + 'contract-probe\n')


if __name__ == '__main__':
    unittest.main()
