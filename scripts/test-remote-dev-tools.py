#!/usr/bin/env python3
"""Role-private Go lifecycle. Use synthetic immutable inputs and no network."""
import contextlib
import fcntl
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).with_name("remote-dev-tools.py")
spec = importlib.util.spec_from_file_location("tools", SCRIPT)
tools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tools)


class Tools(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.scratch = Path(folder.name).resolve()
        self.state = self.scratch / "state"
        self.state.mkdir(mode=0o700)
        self.root = self.state / "remote-dev-go"
        self.config = SCRIPT.resolve().parents[1] / "config/toolchains/go"
        env = patch.dict(os.environ, {"REMOTE_DEV_ROLE": "codex",
                                      "TMPDIR": str(self.scratch),
                                      "REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY": "1"})
        env.start()
        self.addCleanup(env.stop)
        constants = patch.multiple(tools, STATE_ROOT=self.scratch, STATE=self.state, LOCKS=self.config)
        constants.start()
        self.addCleanup(constants.stop)
        self.addCleanup(os.umask, os.umask(0o077))

    def command(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(tools.main(args), 0)
        return out.getvalue()

    def fixture(self, cmd, *, cwd, env, **kwargs):
        self.assertEqual(cmd, [tools.MISE, "install", "--locked"])
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("MISE_TRUSTED_CONFIG_PATHS", env)
        self.assertEqual(env["GOTOOLCHAIN"], "local")
        self.assertEqual(env["MISE_SAFE"], "1")
        version = tools.tomllib.loads((cwd / "mise.toml").read_text())["tools"]["go"]
        path = Path(env["MISE_DATA_DIR"]) / "installs/go" / version
        (path / "bin").mkdir(parents=True)
        (path / "VERSION").write_text("go" + version + "\n")
        (path / "bin/go").write_text("fixture")
        (path / "bin/go").chmod(0o700)

    def test_reject_symlinked_state_ancestor(self):
        self.state.rename(self.scratch / "real")
        self.state.symlink_to(self.scratch / "real")
        with self.assertRaisesRegex(ValueError, "directory"):
            tools.main(["status"])

    def test_passive_and_role_isolation(self):
        with patch.object(tools.urllib.request, "urlopen", side_effect=AssertionError):
            self.assertIn("installed: none", self.command("status"))
            self.assertFalse(self.root.exists())
            with patch.object(tools.subprocess, "run", self.fixture):
                self.command("install", "1.27.4")
            self.assertIn("active: 1.27.4", self.command("status"))
            os.environ["REMOTE_DEV_ROLE"] = "antigravity"
            with self.assertRaisesRegex(ValueError, "role"):
                tools.main(["status"])
            os.environ["REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY"] = "0"
            with self.assertRaisesRegex(ValueError, "role"):
                tools.main(["status"])
            os.environ["REMOTE_DEV_ROLE"] = "launcher"
            with self.assertRaisesRegex(ValueError, "role"):
                tools.main(["status"])

    def test_update_failure_rollback_and_recovery(self):
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", "1.27.4")
        with patch.object(tools.subprocess, "run", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                tools.main(["update"])
        self.assertEqual(tools.selection(self.root, "codex"), ("1.27.4", None))
        self.assertFalse(list(self.root.glob(".install-*")))
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("update")
        self.command("rollback")
        self.assertEqual(tools.selection(self.root, "codex"), ("1.27.4", "1.27.5"))
        self.command("rollback")
        (self.root / "1.27.5/go/bin/go").write_text("changed")
        with self.assertRaisesRegex(ValueError, "integrity"):
            tools.main(["status"])
        with self.assertRaisesRegex(ValueError, "integrity"):
            tools.main(["rollback"])
        with self.assertRaisesRegex(ValueError, "integrity"):
            tools.main(["install", "1.27.4"])
        self.command("recover")
        self.assertEqual(tools.selection(self.root, "codex"), ("1.27.4", None))
        self.assertIn("Quarantined Go files", self.command("status"))
        damaged, = self.root.glob(".quarantine-*/1.27.5/go/bin/go")
        self.assertEqual(damaged.read_text(), "changed")
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("update")
        self.assertIn("active: 1.27.5", self.command("status"))
        self.assertEqual(damaged.read_text(), "changed")

    def test_removal_interruption_can_be_resumed(self):
        version = "1.27.4"
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", version)
        def partial(path):
            (path / "receipt.json").unlink()
            raise OSError("interrupted")
        with patch.object(tools.shutil, "rmtree", partial), self.assertRaises(OSError):
            self.command("remove", version)
        self.assertEqual(tools.selection(self.root, "codex"), (None, None))
        self.assertIn("Removal interrupted", self.command("status"))
        with self.assertRaisesRegex(ValueError, "interrupted removal"):
            self.command("install", version)
        self.command("remove", version)
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", version)
        self.assertEqual(tools.selection(self.root, "codex"), (version, None))

    def test_single_version_repair_is_explicit_and_preserves_damaged_bytes(self):
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", "1.27.5")
        binary = self.root / "1.27.5/go/bin/go"
        binary.write_text("changed")
        with patch.object(tools.subprocess, "run", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "previous"):
                self.command("recover")
        with patch.object(tools.subprocess, "run", side_effect=OSError("offline")):
            with self.assertRaisesRegex(OSError, "offline"):
                self.command("recover", "--reinstall")
        self.assertEqual(binary.read_text(), "changed")
        self.assertFalse(list(self.root.glob(".quarantine-*")))
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("recover", "--reinstall")
        saved, = self.root.glob(".quarantine-*/1.27.5/go/bin/go")
        self.assertEqual(saved.read_text(), "changed")
        self.assertIn("active: 1.27.5", self.command("status"))
        with self.assertRaisesRegex(ValueError, "already verified"):
            self.command("recover", "--reinstall")

    def test_batch_does_not_report_damaged_go_as_current(self):
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", "1.27.5")
        (self.root / "1.27.5/go/bin/go").write_text("changed")
        absent = tools.subprocess.CompletedProcess([], 0, "Codex: bundled 0.179.0\n")
        with patch.object(tools.subprocess, "run", return_value=absent) as calls:
            for args in (["plan"], ["update-all", "--yes"]):
                with self.assertRaisesRegex(ValueError, "integrity"):
                    tools.main(args)
            self.assertEqual(calls.call_count, 2)

    def test_lock_and_cleanup_only_own_state(self):
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", "1.27.5")
        fd = os.open(self.root, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH)
            with self.assertRaises(BlockingIOError):
                tools.main(["remove", "1.27.5"])
        finally:
            os.close(fd)
        other = self.state / "unrelated"
        other.mkdir()
        (self.root / "cache").symlink_to(other)
        with self.assertRaises(ValueError):
            tools.main(["clean"])
        self.assertTrue(other.is_dir())
        (self.root / "cache").unlink()
        self.command("remove", "1.27.5")
        self.assertIn("active: none", self.command("status"))

    def test_recovery_requires_a_verified_previous_version(self):
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", "1.27.4")
            self.command("update")
        for version in tools.VERSIONS:
            (self.root / version / "go/bin/go").write_text("changed")
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.command("recover")
        self.assertEqual(tools.selection(self.root, "codex"), ("1.27.5", "1.27.4"))
        self.assertFalse(list(self.root.glob(".quarantine-*")))
        for version in tools.VERSIONS:
            self.assertTrue((self.root / version).is_dir())

    def test_preserve_foreign_files_and_report_cache_size(self):
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", "1.27.4")
        cache = self.root / "cache"
        cache.mkdir()
        (cache / "build").mkdir()
        self.assertRegex(self.command("status"), r"Go cache: \d+ allocated bytes")
        unrelated = cache / "unrelated"
        unrelated.write_text("keep")
        with self.assertRaisesRegex(ValueError, "cache contents"):
            self.command("clean")
        self.assertTrue(unrelated.is_file())
        bundle = self.root / "1.27.4"
        (bundle / "unrelated").write_text("keep")
        with self.assertRaisesRegex(ValueError, "Unexpected files"):
            self.command("remove", "1.27.4")
        self.assertTrue((bundle / "unrelated").is_file())
        (bundle / "unrelated").unlink()
        (bundle / "go").rename(self.scratch / "outside")
        (bundle / "go").symlink_to(self.scratch / "outside")
        with self.assertRaisesRegex(ValueError, "directory"):
            self.command("status")

    def test_clean_preserves_go_install_outputs(self):
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", "1.27.5")
        with patch.object(Path, "cwd", return_value=self.scratch), \
                patch.object(tools.subprocess, "run", return_value=tools.subprocess.CompletedProcess([], 0)) as run:
            self.command("go", "install", ".")
            env = run.call_args.kwargs["env"]
        installed = Path(env["GOPATH"]) / "bin" / "demo"
        installed.write_text("project output")
        self.command("clean")
        self.assertEqual(installed.read_text(), "project output")
        self.assertFalse(Path(env["GOCACHE"]).exists())
        self.assertFalse(Path(env["GOMODCACHE"]).exists())
        installed.unlink()
        installed.parent.rmdir()
        installed.parent.symlink_to(self.scratch)
        with self.assertRaisesRegex(ValueError, "directory"):
            self.command("go", "install", ".")

    def test_exact_project_selection_without_trust_or_mutation(self):
        project = self.scratch / "project"
        project.mkdir()
        config = project / "mise.toml"
        raw = '[tools]\ngo = "1.27.4"\n[tasks.test]\nrun = "false"\n'
        config.write_text(raw)
        self.assertEqual(tools.project_version(project, "1.27.5"), "1.27.4")
        self.assertEqual(config.read_text(), raw)
        (project / "go.mod").write_text("module example.org/test\ngo 1.27.5\n")
        with self.assertRaisesRegex(ValueError, "older"):
            tools.project_version(project, "1.27.5")
        config.unlink()
        (project / "go.mod").write_text("module example.org/test\ngo 1.27.4\ntoolchain go1.27.5\n")
        self.assertEqual(tools.project_version(project, "1.27.4"), "1.27.5")
        (project / "go.mod").write_text("module example.org/test\ngo 1.28\n")
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            tools.project_version(project, "1.27.5")

    def test_go_aliases_preserve_pins_and_reject_conflicting_or_unverified_versions(self):
        project = self.scratch / "repo"
        project.mkdir()
        versions = project / ".tool-versions"
        config = project / "mise.toml"
        lock = project / "mise.lock"
        versions.write_text("golang 1.27.4\n")
        self.assertEqual(tools.project_version(project, "1.27.5"), "1.27.4")
        versions.unlink()
        config.write_text('[tools]\ngolang = "1.27.4"\n')
        self.assertEqual(tools.project_version(project, "1.27.5"), "1.27.4")
        versions.write_text("go 1.27.4\n")
        self.assertEqual(tools.project_version(project, "1.27.5"), "1.27.4")
        versions.write_text("go 1.27.5\n")
        with self.assertRaisesRegex(ValueError, "Conflicting Go declarations"):
            tools.project_version(project, "1.27.5")
        versions.unlink()
        raw = (self.config / "1.27.4/mise.lock").read_text().replace("tools.go", "tools.golang")
        lock.write_text(raw)
        self.assertEqual(tools.project_version(project, "1.27.5"), "1.27.4")
        lock.write_text(raw.replace("dl.google.com", "example.invalid"))
        with self.assertRaisesRegex(ValueError, "differs from the admitted artifact"):
            tools.project_version(project, "1.27.5")

    def test_nested_module_uses_nearest_directives_and_inherits_repo_pins(self):
        project = self.scratch / "repo"
        nested = project / "nested"
        package = nested / "cmd"
        package.mkdir(parents=True)
        (project / "go.mod").write_text("module example.org/repo\ngo 1.28\ntoolchain go1.28.0\n")
        (nested / "go.mod").write_text("module example.org/nested\ngo 1.27.4\n")
        with patch.dict(os.environ, {"WORKSPACE": str(self.scratch)}):
            self.assertEqual(tools.project_version(package, "1.27.5"), "1.27.5")
            (project / "go.work").write_text("go 1.28\nuse ./nested\n")
            with self.assertRaisesRegex(ValueError, "Unsupported Go line"):
                tools.project_version(package, "1.27.5")
            (nested / "go.work").write_text("go 1.27.4\nuse .\n")
            (project / ".go-version").write_text("1.27.4\n")
            self.assertEqual(tools.project_version(package, "1.27.5"), "1.27.4")
            (nested / "go.mod").unlink()
            with self.assertRaisesRegex(ValueError, "Unsupported Go line"):
                tools.project_version(package, "1.27.5")

    def test_workspace_toolchain_takes_precedence_over_the_member_recommendation(self):
        project = self.scratch / "repo"
        nested = project / "nested"
        nested.mkdir(parents=True)
        module = nested / "go.mod"
        module.write_text("module example.org/nested\ngo 1.27.4\ntoolchain go1.27.4\n")
        with patch.dict(os.environ, {"WORKSPACE": str(self.scratch)}):
            self.assertEqual(tools.project_version(nested, "1.27.5"), "1.27.4")
            (project / "go.work").write_text("go 1.27.5\nuse ./nested\n")
            self.assertEqual(tools.project_version(nested, "1.27.5"), "1.27.5")
            (project / "go.work").write_text("go 1.27.4\ntoolchain go1.27.5\nuse ./nested\n")
            self.assertEqual(tools.project_version(nested, "1.27.4"), "1.27.5")
            (project / ".go-version").write_text("1.27.4\n")
            with self.assertRaisesRegex(ValueError, "Conflicting Go declarations"):
                tools.project_version(nested, "1.27.4")
            (project / ".go-version").unlink()
            module.write_text("module example.org/nested\ngo 1.28\n")
            with self.assertRaisesRegex(ValueError, "Unsupported Go line"):
                tools.project_version(nested, "1.27.5")

    def test_nested_package_respects_the_project_lock_and_workspace(self):
        project = self.scratch / "project"
        nested = project / "cmd" / "demo"
        nested.mkdir(parents=True)
        (self.scratch / ".go-version").write_text("1.27.5\n")
        (project / "mise.lock").write_bytes((self.config / "1.27.4/mise.lock").read_bytes())
        (project / "go.work").write_text("go 1.27.4\n")
        with patch.dict(os.environ, {"WORKSPACE": str(self.scratch)}):
            self.assertEqual(tools.project_version(nested, "1.27.5"), "1.27.4")
            with patch.object(tools.subprocess, "run", self.fixture):
                self.command("install", "1.27.4")
            with patch.object(Path, "cwd", return_value=nested), \
                    patch.object(tools.subprocess, "run", return_value=tools.subprocess.CompletedProcess([], 0)) as run:
                self.command("go", "version")
                self.assertEqual(run.call_args.kwargs["env"]["GOWORK"], str(project / "go.work"))
                self.assertEqual(run.call_args.kwargs["env"]["GOTOOLCHAIN"], "local")
                self.assertEqual(run.call_args.kwargs["env"]["TMPDIR"], str(self.scratch))
            (nested / ".go-version").write_text("1.27.5\n")
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                tools.project_version(nested, "1.27.5")
            (nested / ".git").mkdir()
            self.assertEqual(tools.project_version(nested, "1.27.4"), "1.27.5")

    def test_go_chdir_and_private_module_routing(self):
        project = self.scratch / "project"
        project.mkdir()
        (project / "go.work").write_text("go 1.27.4\n")
        (project / ".go-version").write_text("1.27.4\n")
        settings = self.scratch / "env"
        settings.write_text("GOPRIVATE=private.invalid\nGOPROXY=off\nGOFLAGS=-bad\nGOTOOLCHAIN=auto\n")
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", "1.27.4")
            self.command("install", "1.27.5")
        with patch.object(Path, "cwd", return_value=self.scratch), \
                patch.dict(os.environ, {"GOENV": str(settings), "GOPROXY": "direct", "GONOPROXY": "private.invalid",
                                        "GONOSUMDB": "private.invalid", "GH_TOKEN": "fixture"}), \
                patch.object(tools.subprocess, "run", return_value=tools.subprocess.CompletedProcess([], 0)) as run:
            for args in (("test", "-C", "project", "./..."), ("-C=" + str(project), "version")):
                self.command("go", *args)
                self.assertEqual(run.call_args.args[0][0], self.root / "1.27.4/go/bin/go")
                env = run.call_args.kwargs["env"]
                self.assertEqual(env["GOWORK"], str(project / "go.work"))
                self.assertEqual(env["GOPROXY"], "direct")
                for key in ("GOPRIVATE", "GONOPROXY", "GONOSUMDB"):
                    self.assertEqual(env[key], "private.invalid")
                self.assertNotIn("GH_TOKEN", env)
                self.assertEqual(env["HOME"], str(self.scratch))
                self.assertEqual(env["GIT_CONFIG_GLOBAL"], str(self.scratch / ".config/git/config"))
                self.assertEqual(env["GH_CONFIG_DIR"], str(self.scratch / ".config/gh"))
                self.assertIn("/usr/local/bin", env["PATH"].split(":"))
                self.assertEqual(env["PATH"].split(":")[:2],
                                 [str(self.root / "1.27.4/go/bin"), "/opt/remote-dev/mise/shims"])
                self.assertEqual(env["MISE_DATA_DIR"], "/opt/remote-dev/mise")
                self.assertEqual(env["MISE_NOT_FOUND_AUTO_INSTALL"], "false")
                self.assertEqual(env["MISE_NOT_FOUND_SYSTEM_FALLBACK"], "false")
                self.assertNotIn("MISE_TRUSTED_CONFIG_PATHS", env)
                self.assertNotIn("GOFLAGS", env)
                self.assertEqual(env["GOTOOLCHAIN"], "local")
                self.assertEqual(env["GOENV"], "off")
            with self.assertRaisesRegex(ValueError, "Missing Go -C"):
                self.command("go", "test", "-C")

    def test_go_line_is_a_minimum_not_an_exact_pin(self):
        project = self.scratch / "project"
        project.mkdir()
        for minimum in ("1.21", "1.26.9", "1.27", "1.27.3"):
            (project / "go.mod").write_text(f"module example.org/test\ngo {minimum}\n")
            self.assertEqual(tools.project_version(project, "1.27.4"), "1.27.4")
        (project / "go.mod").write_text("module example.org/test\ngo 1.27.6\n")
        with self.assertRaisesRegex(ValueError, "Unsupported Go line"):
            tools.project_version(project, "1.27.5")
        (project / "go.mod").write_text("module example.org/test\ngo 1.27.4\n")
        self.assertEqual(tools.project_version(project, "1.27.5"), "1.27.5")
        (project / "go.work").write_text("go 1.27.5\n")
        self.assertEqual(tools.project_version(project, "1.27.4"), "1.27.5")
        (project / ".go-version").write_text("1.27.4\n")
        with self.assertRaisesRegex(ValueError, "older"):
            tools.project_version(project, "1.27.5")

    def test_platform_lock_and_provider_mismatch(self):
        for arch in ("x86_64", "aarch64"):
            with patch.object(tools.platform, "machine", return_value=arch):
                for version in tools.VERSIONS:
                    name, digest = tools.locked_release(version)
                    self.assertTrue(name.startswith("go" + version))
                    self.assertEqual(len(digest), 64)
        with self.assertRaisesRegex(ValueError, "Unadmitted"):
            tools.locked_release("../other")

    def test_project_lock_requires_an_admitted_artifact(self):
        project = self.scratch / "project"
        project.mkdir()
        lock = project / "mise.lock"
        raw = (self.config / "1.27.4/mise.lock").read_text()
        lock.write_text(raw)
        self.assertEqual(tools.project_version(project, "1.27.5"), "1.27.4")
        lock.write_text(raw.replace("dl.google.com", "example.org"))
        with self.assertRaisesRegex(ValueError, "lock differs"):
            tools.project_version(project, "1.27.5")
        lock.write_text(raw)
        (project / "mise.toml").write_text('[tools]\ngo = "1.27.5"\n')
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            tools.project_version(project, "1.27.5")

    def test_admitted_metadata_changes_fail_without_installation(self):
        release = {"stable": True, "version": "go1.27.5", "files": []}
        filename, digest = tools.locked_release("1.27.5")
        release["files"] = [{"filename": filename, "sha256": digest}]

        class Reply(io.BytesIO):
            url = "https://go.dev/dl/?mode=json"

        def metadata(*args, **kwargs):
            return Reply(tools.json.dumps([release]).encode())

        with patch.object(tools.urllib.request, "urlopen", metadata):
            self.assertIn("matches image lock", self.command("available"))
            release["files"][0]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "provider digest"):
                self.command("available")
        self.assertFalse(self.root.exists())

    def test_batch_is_explicit_and_never_installs_absent_agents(self):
        os.environ["REMOTE_DEV_ROLE"] = "antigravity"
        manager = "/usr/local/bin/remote-dev-antigravity"
        absent = tools.subprocess.CompletedProcess([], 0, "Antigravity: not installed\n")
        with patch.object(tools.subprocess, "run", return_value=absent) as calls:
            self.command("plan")
            self.command("update-all", "--yes")
            self.assertEqual(calls.call_count, 2)
            self.assertFalse(self.root.exists())
            self.assertEqual(calls.call_args.args[0], [manager, "status", "--menu"])
        installed = tools.subprocess.CompletedProcess([], 0, "Antigravity: 1.2.3 (official and reviewed)\n")
        with patch.object(tools.subprocess, "run", return_value=installed) as calls:
            self.assertIn("antigravity: 1.2.3 active", self.command("plan"))
            self.assertEqual(calls.call_count, 1)
        failed = tools.subprocess.CompletedProcess([], 1)
        with patch.object(tools.subprocess, "run", side_effect=[installed, failed]) as calls:
            self.assertEqual(tools.main(["update-all", "--yes"]), 1)
            self.assertEqual(calls.call_args.args[0], [manager, "update", "--yes"])

    def test_batch_reports_partial_failure_after_go_update(self):
        with patch.object(tools.subprocess, "run", self.fixture):
            self.command("install", "1.27.4")
            self.command("install", "1.27.5")
            self.command("rollback")
        installed = tools.subprocess.CompletedProcess([], 0, "Codex runtime: 0.180.0 (official source; review pending)\n")
        with patch.object(tools.subprocess, "run", side_effect=[installed, OSError("manager unavailable")]):
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(tools.main(["update-all", "--yes"]), 1)
            self.assertIn("codex: update failed", errors.getvalue())
        self.assertEqual(tools.selection(self.root, "codex"), ("1.27.5", "1.27.4"))
        self.command("rollback")
        self.assertEqual(tools.selection(self.root, "codex"), ("1.27.4", "1.27.5"))

    def test_combined_skips_inactive_codex_runtime(self):
        inactive = tools.subprocess.CompletedProcess([], 0, "Codex runtime: 0.178.0 installed (bundled 0.179.0 active)\n")
        with patch.object(tools.subprocess, "run", return_value=inactive) as calls:
            self.assertIn("bundled version active", self.command("update-all", "--yes"))
            self.assertEqual(calls.call_count, 1)


if __name__ == "__main__":
    unittest.main()
