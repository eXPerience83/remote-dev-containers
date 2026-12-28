#!/usr/bin/env python3
"""Exercise the actual scope and completion steps against synthetic Git merges."""

import os
import runpy
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

from test_build_image_comparison_workflow import condition, steps

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/build-amd64.yml"
CLASSIFIER = "scripts/classify-build-amd64.py"
WORKFLOW_TEXT = (ROOT / WORKFLOW).read_text()
STEPS = steps(WORKFLOW_TEXT)


def shell(name):
    return textwrap.dedent(STEPS[name].split("        run: |\n", 1)[1])


class ScopeContract(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "base")
        self.git("config", "user.name", "CI fixture")
        self.git("config", "user.email", "ci@example.invalid")
        for path in (WORKFLOW, CLASSIFIER):
            target = self.repo / path
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / path, target)
        for path in ("README.es.md", "README.md", "scripts/example.sh"):
            (self.repo / path).write_text("baseline\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "proposal")

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.repo, text=True, stderr=subprocess.PIPE
        ).strip()

    def merge(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "proposal", "--allow-empty")
        head = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "base")
        self.git("merge", "-q", "--no-ff", "--no-edit", "proposal")
        return {
            "BASE_SHA": self.base, "PR_HEAD_SHA": head,
            "MERGE_SHA": self.git("rev-parse", "HEAD"),
            "GITHUB_EVENT_NAME": "pull_request",
        }

    def select(self, event, *, depth=2, python=None, fail_diff=False):
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            directory = Path(tmp)
            subprocess.run(
                ["git", "clone", "-q", "--depth", str(depth),
                 self.repo.as_uri(), str(directory / "checkout")], check=True,
            )
            output = directory / "output"
            env = dict(os.environ, **event, GITHUB_OUTPUT=str(output))
            bin_dir = directory / "bin"
            bin_dir.mkdir()
            # Preserve the workflow's Python command even when this test runs
            # with an explicitly selected interpreter.
            executable = bin_dir / "python3"
            if python is None:
                executable.symlink_to(sys.executable)
            else:
                executable.write_text("#!/bin/sh\n" + python + "\n")
                executable.chmod(0o755)
            if fail_diff:
                env["REAL_GIT"] = shutil.which("git")
                git = bin_dir / "git"
                git.write_text(
                    '#!/bin/sh\n'
                    'if [ "$1" = diff ] && [ "$2" = --raw ]; then exit 128; fi\n'
                    'exec "$REAL_GIT" "$@"\n'
                )
                git.chmod(0o755)
            env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
            subprocess.run(
                ["bash", "-e", "-c", shell("Select validation scope")],
                cwd=directory / "checkout", env=env, check=True, capture_output=True,
            )
            return output.read_text()

    def test_docs_on_shallow_merge_and_full_fallbacks(self):
        (self.repo / "README.es.md").write_text("new documentation\n")
        event = self.merge()
        self.assertEqual(self.select(event), "scope=documentation-only\n")
        for description, options in (
            ("shallow base missing", dict(depth=1)),
            ("Git diff failed", dict(fail_diff=True)),
            ("Python error with misleading stdout", dict(python="echo documentation-only; exit 1")),
            ("unknown output", dict(python="echo 'documentation-only extra'")),
        ):
            with self.subTest(description=description):
                self.assertEqual(self.select(event, **options), "scope=full\n")
        for key, value in (
            ("GITHUB_EVENT_NAME", "push"),
            ("GITHUB_EVENT_NAME", "workflow_dispatch"),
            ("BASE_SHA", ""),
            ("BASE_SHA", "f" * 40),
            ("PR_HEAD_SHA", self.base),
            ("MERGE_SHA", self.base),
        ):
            with self.subTest(key=key, value=value):
                self.assertEqual(self.select(dict(event, **{key: value})), "scope=full\n")

    def test_malformed_diff_cannot_select_light_path(self):
        classify = runpy.run_path(str(ROOT / CLASSIFIER))["documentation_only"]
        metadata = b":100644 100644 " + b"a" * 40 + b" " + b"b" * 40 + b" M"
        entry = metadata + b"\0README.md\0"
        self.assertTrue(classify(entry))
        for raw in (entry[:-1], entry + entry, entry + b"truncated\0", b"M\0README.md\0"):
            with self.subTest(raw=raw):
                self.assertFalse(classify(raw))

    def test_functional_only(self):
        (self.repo / "scripts/example.sh").write_text("echo changed\n")
        self.assertEqual(self.select(self.merge()), "scope=full\n")

    def test_mixed_and_ambiguous_changes(self):
        for path in (
            "scripts/example.sh", "mise.lock", "versions.env", "images/base/Dockerfile",
            "config/agent-rules/development-environment.md", "third_party/README.md",
            "docs/releases.md", "docs/releases.es.md", "docs/tool-matrix.md",
            "docs/publication-evidence/fixture.md", "docs/new.md", "CHANGELOG.md",
            "docs/file\nREADME.md",
        ):
            with self.subTest(path=path):
                self.git("checkout", "-qB", "proposal", self.base)
                self.git("branch", "-f", "base", self.base)
                (self.repo / "README.md").write_text("new documentation\n")
                changed = self.repo / path
                changed.parent.mkdir(parents=True, exist_ok=True)
                changed.write_text("changed\n")
                self.assertEqual(self.select(self.merge()), "scope=full\n")

    def test_changed_classifier_and_workflow(self):
        for path in (CLASSIFIER, WORKFLOW):
            with self.subTest(path=path):
                self.git("checkout", "-qB", "proposal", self.base)
                self.git("branch", "-f", "base", self.base)
                (self.repo / path).write_text("# changed\n")
                # Even an apparent positive result must be ignored.
                self.assertEqual(self.select(self.merge(), python="echo documentation-only"), "scope=full\n")

    def test_removal_rename_mode_type_and_empty(self):
        readme = self.repo / "README.md"
        for change in (
            lambda: readme.unlink(),
            lambda: readme.rename(self.repo / "CONTRIBUTING.md"),
            lambda: readme.chmod(0o755),
            lambda: (readme.unlink(), readme.symlink_to("README.es.md")),
            lambda: None,
        ):
            self.git("checkout", "-qB", "proposal", self.base)
            self.git("branch", "-f", "base", self.base)
            change()
            self.assertEqual(self.select(self.merge()), "scope=full\n")

    def test_required_light_steps_and_completion(self):
        self.assertTrue(WORKFLOW_TEXT.split("\njobs:\n", 1)[1].startswith("  build:\n    runs-on:"))
        for name in (
            "Checkout", "Select validation scope", "Lint publication workflows",
            "Validate repository configuration",
            "Verify latest upstream mise admission or safe deferral",
            "Confirm validation completed",
        ):
            self.assertIsNone(condition(STEPS[name]), name)
            self.assertNotIn("continue-on-error", STEPS[name], name)
        for event, scope, outcome, expected in (
            ("pull_request", "documentation-only", "skipped", 0),
            ("pull_request", "full", "success", 0),
            ("pull_request", "full", "skipped", 1),
            ("pull_request", "", "skipped", 1),
            ("pull_request", "full", "failure", 1),
            ("push", "documentation-only", "skipped", 1),
            ("workflow_dispatch", "documentation-only", "skipped", 1),
        ):
            with self.subTest(event=event, scope=scope, outcome=outcome):
                result = subprocess.run(
                    ["bash", "-c", shell("Confirm validation completed")],
                    env=dict(os.environ, GITHUB_EVENT_NAME=event, SCOPE=scope, IMAGE_GATE=outcome),
                    capture_output=True, check=False,
                )
                self.assertEqual(result.returncode, expected, result.stderr)


if __name__ == "__main__":
    unittest.main()
