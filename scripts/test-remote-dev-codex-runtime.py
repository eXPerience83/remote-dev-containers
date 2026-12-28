#!/usr/bin/env python3
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import signal
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).with_name("remote-dev-codex-runtime.py")
DOCTOR = Path(__file__).with_name("remote-dev-doctor.sh")
if not DOCTOR.is_file():
    DOCTOR = Path("/usr/local/bin/remote-dev-doctor")

COMMON_TOOL_BASELINE = Path("/usr/share/remote-dev/common-tool-baseline.txt")
if not COMMON_TOOL_BASELINE.is_file():
    COMMON_TOOL_BASELINE = (
        Path(__file__).resolve().parents[1] / "config" / "common-tool-baseline.txt"
    )

COMMON_TOOL_READER = Path("/usr/local/lib/remote-dev/common-tool-baseline.sh")
if not COMMON_TOOL_READER.is_file():
    COMMON_TOOL_READER = Path(__file__).with_name("common-tool-baseline.sh")


def load_manager():
    spec = importlib.util.spec_from_file_location("codex_runtime_manager", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class CodexRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.m = load_manager()

    def asset(self, version: str = "0.148.0", sha: str | None = None):
        target = "x86_64-unknown-linux-musl"
        digest = sha or "a" * 64
        return {
            "tag": f"rust-v{version}",
            "version": version,
            "target": target,
            "name": f"codex-package-{target}.tar.gz",
            "url": (
                f"https://github.com/openai/codex/releases/download/rust-v{version}/"
                f"codex-package-{target}.tar.gz"
            ),
            "sha256": digest,
            "size": 123,
        }

    def release_metadata(self):
        asset = self.asset()
        return {
            "tag_name": asset["tag"],
            "assets": [
                {
                    "name": asset["name"],
                    "browser_download_url": asset["url"],
                    "digest": "sha256:" + asset["sha256"],
                    "size": asset["size"],
                }
            ],
        }

    def latest_asset_from(self, data):
        asset = self.asset()
        with mock.patch.object(self.m, "opener") as opener, mock.patch.object(
            self.m, "target", return_value=asset["target"]
        ):
            response = mock.MagicMock()
            response.__enter__.return_value = response
            response.geturl.return_value = self.m.LATEST_URL
            response.read.return_value = json.dumps(data).encode()
            opener.return_value.open.return_value = response
            return self.m.latest_asset()

    def package(self, root: Path, version: str = "0.148.0"):
        package = root / f"package-{version}"
        for directory in ("bin", "codex-path", "codex-resources"):
            (package / directory).mkdir(parents=True, exist_ok=True)
        for rel in (
            "bin/codex",
            "bin/codex-code-mode-host",
            "codex-path/rg",
            "codex-resources/bwrap",
        ):
            path = package / rel
            path.write_bytes(("fake-" + rel + "-" + version).encode())
            path.chmod(0o755)
        metadata = {
            "layoutVersion": 1,
            "version": version,
            "target": "x86_64-unknown-linux-musl",
            "variant": "codex",
            "entrypoint": "bin/codex",
            "resourcesDir": "codex-resources",
            "pathDir": "codex-path",
        }
        metadata_path = package / "codex-package.json"
        metadata_path.write_text(json.dumps(metadata) + "\n", encoding="utf-8")
        metadata_path.chmod(0o644)
        return package

    def staging_root(self, root: Path) -> Path:
        root.chmod(0o711)
        run = root / "run"
        run.mkdir(mode=0o711)
        run.chmod(0o711)
        return run / "remote-dev-codex-update"

    def publish_fixture(self, root: Path, version: str = "0.148.0"):
        asset = self.asset(version)
        self.m.ROOT = root / "runtime"
        with mock.patch.object(self.m, "target", return_value=asset["target"]):
            self.m.publish(self.package(root, version), asset, asset["url"])
        name = (self.m.ROOT / "current").read_text(encoding="utf-8").strip()
        release = self.m.ROOT / "releases" / name
        return asset, release, release / "package"

    def runtime_state(self, bundled: str = "0.147.0"):
        with mock.patch.object(self.m, "bundled_version", return_value=bundled):
            return self.m.state()

    def test_available_only_reads_release_metadata(self):
        with (mock.patch.object(self.m, "latest_asset", return_value=self.asset()) as latest,
              mock.patch.object(self.m, "download") as download,
              mock.patch.object(self.m, "publish") as publish):
            self.assertEqual(self.m.main(["available"]), 0)
            latest.assert_called_once()
            download.assert_not_called()
            publish.assert_not_called()

    def test_release_metadata_requires_exact_stable_tag_and_digest(self):
        data = self.release_metadata()
        self.assertEqual(self.latest_asset_from(data), self.asset())

        data = self.release_metadata()
        data["tag_name"] = "rust-v0.149.0-alpha.1"
        with self.assertRaisesRegex(self.m.ManagerError, "exact stable"):
            self.latest_asset_from(data)

        invalid_cases = (
            ("digest without prefix", "digest", "a" * 64, "SHA-256"),
            ("non-hex digest", "digest", "sha256:" + "g" * 64, "SHA-256"),
            ("zero size", "size", 0, "invalid/excessive size"),
            (
                "oversized package",
                "size",
                self.m.MAX_PACKAGE + 1,
                "invalid/excessive size",
            ),
        )
        for label, field, value, message in invalid_cases:
            with self.subTest(case=label):
                invalid = self.release_metadata()
                invalid["assets"][0][field] = value
                with self.assertRaisesRegex(self.m.ManagerError, message):
                    self.latest_asset_from(invalid)

    def test_archive_rejects_traversal_and_symlink(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            archive = root / "bad.tar.gz"
            with tarfile.open(archive, "w:gz") as output:
                info = tarfile.TarInfo("../escape")
                info.size = 1
                output.addfile(info, io.BytesIO(b"x"))
            with self.assertRaisesRegex(self.m.ManagerError, "unsafe"):
                self.m.extract(archive, root / "out")

            archive = root / "link.tar.gz"
            with tarfile.open(archive, "w:gz") as output:
                info = tarfile.TarInfo("bin/codex")
                info.type = tarfile.SYMTYPE
                info.linkname = "/bin/sh"
                output.addfile(info)
            with self.assertRaisesRegex(self.m.ManagerError, "unsupported"):
                self.m.extract(archive, root / "out2")

    def test_extract_normalizes_implicit_directories_under_umask_077(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            root.chmod(0o711)
            archive = root / "candidate.tar.gz"
            with tarfile.open(archive, "w:gz") as output:
                content = b"#!/bin/sh\nexit 0\n"
                info = tarfile.TarInfo("bin/implicit/codex")
                info.mode = 0o755
                info.size = len(content)
                output.addfile(info, io.BytesIO(content))

            previous_umask = os.umask(0o077)
            try:
                package = root / "package"
                self.m.extract(archive, package)
            finally:
                os.umask(previous_umask)

            for directory in (package, package / "bin", package / "bin/implicit"):
                info = directory.stat()
                self.assertEqual(info.st_uid, os.geteuid())
                self.assertEqual(info.st_mode & 0o777, 0o755)
            candidate = package / "bin/implicit/codex"
            self.assertEqual(candidate.stat().st_mode & 0o777, 0o755)
            self.m.require_candidate_path(candidate, executable=True)

    def test_package_metadata_is_exact(self):
        with tempfile.TemporaryDirectory() as text:
            package = self.package(Path(text))
            with mock.patch.object(
                self.m, "target", return_value=self.asset()["target"]
            ):
                self.assertEqual(
                    self.m.package_metadata(package, self.asset())["version"],
                    "0.148.0",
                )
            metadata_path = package / "codex-package.json"
            data = json.loads(metadata_path.read_text())
            data["variant"] = "codex-app-server"
            metadata_path.write_text(json.dumps(data))
            with mock.patch.object(
                self.m, "target", return_value=self.asset()["target"]
            ), self.assertRaisesRegex(self.m.ManagerError, "variant"):
                self.m.package_metadata(package, self.asset())

    def test_status_is_lightweight_for_regular_and_menu_output(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            self.publish_fixture(root)
            with mock.patch.object(
                self.m, "bundled_version", return_value="0.147.0"
            ), mock.patch.object(
                self.m, "file_sha", side_effect=AssertionError("package hashed")
            ):
                for command in (["status"], ["status", "--menu"]):
                    with self.subTest(command=command), contextlib.redirect_stdout(
                        io.StringIO()
                    ):
                        self.assertEqual(self.m.main(command), 0)

    def test_resolve_hashes_newer_runtime_and_selects_it(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            _asset, _release, package = self.publish_fixture(root)
            with mock.patch.object(
                self.m, "bundled_version", return_value="0.147.0"
            ), mock.patch.object(self.m, "file_sha", wraps=self.m.file_sha) as file_sha:
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    self.assertEqual(self.m.main(["resolve"]), 0)
            self.assertEqual(stdout.getvalue().strip(), str(package / "bin/codex"))
            self.assertEqual(file_sha.call_count, len(self.m.records(package)))

    def test_same_size_tamper_and_restored_mtime_falls_back_during_resolve(self):
        for restore_mtime in (False, True):
            with self.subTest(
                restore_mtime=restore_mtime
            ), tempfile.TemporaryDirectory() as text:
                root = Path(text)
                _asset, _release, package = self.publish_fixture(root)
                binary = package / "bin/codex"
                before = binary.stat()
                original = binary.read_bytes()
                binary.write_bytes(bytes([original[0] ^ 1]) + original[1:])
                binary.chmod(before.st_mode & 0o777)
                if restore_mtime:
                    os.utime(binary, ns=(before.st_atime_ns, before.st_mtime_ns))
                    self.assertEqual(binary.stat().st_mtime_ns, before.st_mtime_ns)
                with mock.patch.object(
                    self.m, "file_sha", wraps=self.m.file_sha
                ) as file_sha:
                    with mock.patch.object(
                        self.m, "bundled_version", return_value="0.147.0"
                    ), contextlib.redirect_stdout(io.StringIO()) as stdout:
                        self.assertEqual(self.m.main(["resolve"]), 0)
                self.assertEqual(stdout.getvalue().strip(), str(self.m.BUNDLED))
                self.assertGreater(file_sha.call_count, 0)

    def test_equal_or_older_runtime_uses_bundled_without_hashing(self):
        for bundled in ("0.148.0", "0.149.0"):
            with self.subTest(bundled=bundled), tempfile.TemporaryDirectory() as text:
                root = Path(text)
                self.publish_fixture(root)
                with mock.patch.object(
                    self.m, "bundled_version", return_value=bundled
                ), mock.patch.object(
                    self.m, "file_sha", side_effect=AssertionError("package hashed")
                ), contextlib.redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(self.m.main(["resolve"]), 0)
                self.assertEqual(stdout.getvalue().strip(), str(self.m.BUNDLED))

    def test_light_inspection_keeps_current_structural_contract(self):
        for mode, expected in ((0o640, "runtime"), (0o666, "damaged")):
            with self.subTest(mode=oct(mode)), tempfile.TemporaryDirectory() as text:
                root = Path(text)
                _asset, _release, package = self.publish_fixture(root)
                metadata = package / "codex-package.json"
                metadata.chmod(mode)
                with mock.patch.object(self.m, "file_sha", side_effect=AssertionError):
                    self.assertEqual(self.runtime_state()["kind"], expected)

    def test_executable_permission_drift_is_rejected_without_hashing(self):
        for relative, mode in (
            ("codex-package.json", 0o700),
            ("bin/codex", 0o600),
        ):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as text:
                _asset, _release, package = self.publish_fixture(Path(text))
                path = package / relative
                original = path.read_bytes()
                path.chmod(mode)
                self.assertEqual(path.read_bytes(), original)
                with mock.patch.object(
                    self.m, "bundled_version", return_value="0.147.0"
                ), mock.patch.object(
                    self.m, "file_sha", side_effect=AssertionError("package hashed")
                ):
                    self.assertEqual(self.m.state()["kind"], "damaged")
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                        self.assertEqual(self.m.main(["resolve"]), 0)
                    self.assertEqual(stdout.getvalue().strip(), str(self.m.BUNDLED))
                    self.assertIn("bundled fallback", stderr.getvalue())
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
                    self.assertEqual(self.m.main(["verify"]), 1)
                self.assertIn("full integrity: FAILED", stderr.getvalue())
                self.assertEqual(path.stat().st_mode & 0o777, mode)

    def test_writable_runtime_ancestors_are_rejected(self):
        for relative in ("releases", "bin", "codex-path", "empty"):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as text:
                _asset, _release, package = self.publish_fixture(Path(text))
                path = self.m.ROOT / "releases" if relative == "releases" else package / relative
                if relative == "empty":
                    path.mkdir(mode=0o700)
                path.chmod(0o777)
                with mock.patch.object(self.m, "file_sha", side_effect=AssertionError):
                    current = self.runtime_state()
                self.assertEqual(current["kind"], "damaged")
                self.assertIn("group/world writable", current["warning"])
                self.assertEqual(path.stat().st_mode & 0o777, 0o777)

    def test_symlinked_releases_parent_is_rejected(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            self.publish_fixture(root)
            releases = self.m.ROOT / "releases"
            renamed = root / "redirected-releases"
            releases.rename(renamed)
            releases.symlink_to(renamed, target_is_directory=True)
            with mock.patch.object(self.m, "file_sha", side_effect=AssertionError):
                self.assertEqual(self.runtime_state()["kind"], "damaged")
            self.assertTrue(releases.is_symlink())

    @unittest.skipUnless(os.geteuid() == 0, "root is required to change ownership")
    def test_intermediate_directory_owner_change_is_rejected(self):
        with tempfile.TemporaryDirectory() as text:
            _asset, _release, package = self.publish_fixture(Path(text))
            os.chown(package / "bin", self.m.NOBODY, self.m.NOBODY)
            with mock.patch.object(self.m, "file_sha", side_effect=AssertionError):
                current = self.runtime_state()
            self.assertEqual(current["kind"], "damaged")
            self.assertIn("unexpected owner", current["warning"])

    @unittest.skipUnless(os.geteuid() == 0, "root is required to change ownership")
    def test_owner_change_is_rejected_by_current_contract(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            _asset, _release, package = self.publish_fixture(root)
            binary = package / "bin/codex"
            os.chown(binary, self.m.NOBODY, self.m.NOBODY)
            self.assertEqual(self.runtime_state()["kind"], "damaged")

    def test_file_set_and_symlink_changes_are_rejected(self):
        cases = ("added", "deleted", "file-symlink", "directory-symlink")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as text:
                root = Path(text)
                _asset, _release, package = self.publish_fixture(root)
                if case == "added":
                    (package / "extra").write_text("extra\n", encoding="utf-8")
                    (package / "extra").chmod(0o600)
                elif case == "deleted":
                    (package / "codex-resources/bwrap").unlink()
                elif case == "file-symlink":
                    path = package / "codex-resources/bwrap"
                    path.unlink()
                    path.symlink_to(package / "bin/codex")
                else:
                    directory = package / "codex-resources"
                    for child in directory.iterdir():
                        child.unlink()
                    directory.rmdir()
                    directory.symlink_to(package / "bin")
                self.assertEqual(self.runtime_state()["kind"], "damaged")

    def test_manifest_and_pointer_changes_are_rejected_by_light_inspection(self):
        for changed in ("schema", "target", "version", "current"):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as text:
                root = Path(text)
                _asset, release, _package = self.publish_fixture(root)
                if changed != "current":
                    path = release / "remote-dev-runtime.json"
                    data = json.loads(path.read_text(encoding="utf-8"))
                    if changed == "schema":
                        data["schema_version"] = 999
                    elif changed == "target":
                        data["target"] = "unexpected-target"
                    else:
                        data["version"] = "0.149.0"
                    path.write_text(
                        json.dumps(data, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8",
                    )
                    path.chmod(0o600)
                else:
                    path = self.m.ROOT / "current"
                    path.write_text("not-a-release\n", encoding="utf-8")
                    path.chmod(0o600)
                self.assertEqual(self.runtime_state()["kind"], "damaged")

    def test_dangling_current_symlink_is_damaged(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            self.m.ROOT = root / "runtime"
            self.m.ROOT.mkdir()
            (self.m.ROOT / "current").symlink_to("missing")
            with mock.patch.object(self.m, "bundled_version", return_value="0.147.0"):
                current = self.m.state()
            self.assertEqual(current["kind"], "damaged")

    def test_equal_or_older_runtime_never_shadows_bundled(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            package = self.package(root)
            self.m.ROOT = root / "runtime"
            with mock.patch.object(
                self.m, "target", return_value=self.asset()["target"]
            ):
                self.m.publish(package, self.asset(), self.asset()["url"])
                with mock.patch.object(
                    self.m, "bundled_version", return_value="0.148.0"
                ):
                    current = self.m.state()
            self.assertEqual(current["kind"], "bundled-preferred")

    def test_failed_publication_preserves_previous_runtime(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            package = self.package(root)
            self.m.ROOT = root / "runtime"
            with mock.patch.object(
                self.m, "target", return_value=self.asset()["target"]
            ):
                self.m.publish(package, self.asset(), self.asset()["url"])
                previous = (self.m.ROOT / "current").read_text()
                first_records = self.m.records(package)
                with mock.patch.object(
                    self.m, "records", side_effect=[first_records, []]
                ), self.assertRaisesRegex(
                    self.m.ManagerError, "changed while publishing"
                ):
                    self.m.publish(package, self.asset(), self.asset()["url"])
            self.assertEqual((self.m.ROOT / "current").read_text(), previous)

    def test_publish_oserror_is_manager_error_and_preserves_previous_runtime(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            package = self.package(root)
            self.m.ROOT = root / "runtime"
            asset = self.asset()
            with mock.patch.object(self.m, "target", return_value=asset["target"]):
                self.m.publish(package, asset, asset["url"])
                previous = (self.m.ROOT / "current").read_text()
                with mock.patch.object(
                    self.m.shutil, "copytree", side_effect=OSError("read-only")
                ), self.assertRaisesRegex(self.m.ManagerError, "cannot publish"):
                    self.m.publish(package, asset, asset["url"])
            self.assertEqual((self.m.ROOT / "current").read_text(), previous)

    def test_successful_publication_retains_previous_generation(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            self.m.ROOT = root / "runtime"
            first_asset = self.asset("0.148.0", "a" * 64)
            second_asset = self.asset("0.149.0", "b" * 64)
            with mock.patch.object(
                self.m, "target", return_value=first_asset["target"]
            ):
                self.m.publish(
                    self.package(root, "0.148.0"), first_asset, first_asset["url"]
                )
                previous_name = (self.m.ROOT / "current").read_text().strip()
                releases = self.m.ROOT / "releases"
                stale = releases / ".candidate-abandoned"
                stale.mkdir()
                (stale / "partial").write_text("stale\n", encoding="utf-8")
                self.m.publish(
                    self.package(root, "0.149.0"), second_asset, second_asset["url"]
                )
            current_name = (self.m.ROOT / "current").read_text().strip()
            self.assertNotEqual(previous_name, current_name)
            self.assertTrue((releases / previous_name).is_dir())
            self.assertTrue((releases / current_name).is_dir())
            self.assertFalse(stale.exists())

    def test_update_staging_is_fixed_ignores_tmpdir_and_cleans(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            fixed = self.staging_root(root)
            caller_tmp = root / "caller-controlled-tmp"
            caller_tmp.mkdir()
            self.assertEqual(
                self.m.STAGING_ROOT, Path("/run/remote-dev-codex-update")
            )
            self.assertFalse(self.m.STAGING_ROOT.is_relative_to(Path("/tmp")))
            with mock.patch.object(self.m, "STAGING_ROOT", fixed), mock.patch.object(
                self.m, "probe_staging_execution"
            ), mock.patch.dict(os.environ, {name: str(caller_tmp) for name in (
                "TMPDIR", "TMP", "TEMP", "UV_CACHE_DIR", "UV_TOOL_DIR",
                "NPM_CONFIG_CACHE", "PIP_CACHE_DIR", "PRE_COMMIT_HOME",
            )}):
                with self.m.update_staging() as staging:
                    created = staging
                    self.assertEqual(staging.parent, fixed)
                    self.assertFalse(staging.is_relative_to(caller_tmp))
                    self.assertEqual(staging.stat().st_mode & 0o777, 0o711)
                self.assertFalse(created.exists())
                self.assertEqual(list(fixed.iterdir()), [])

    def test_update_staging_cleans_after_error_and_signal(self):
        with tempfile.TemporaryDirectory() as text:
            fixed = self.staging_root(Path(text))
            previous_handlers = {
                signum: signal.getsignal(signum)
                for signum in (
                    getattr(signal, "SIGHUP", None),
                    getattr(signal, "SIGTERM", None),
                )
                if signum is not None
            }
            with mock.patch.object(self.m, "STAGING_ROOT", fixed), mock.patch.object(
                self.m, "probe_staging_execution"
            ):
                with self.assertRaisesRegex(self.m.ManagerError, "synthetic failure"):
                    with self.m.update_staging() as staging:
                        failed = staging
                        raise self.m.ManagerError("synthetic failure")
                self.assertFalse(failed.exists())

                if hasattr(signal, "SIGTERM"):
                    with self.assertRaises(self.m.OperationInterrupted):
                        with self.m.update_staging() as staging:
                            interrupted = staging
                            signal.raise_signal(signal.SIGTERM)
                    self.assertFalse(interrupted.exists())
                self.assertEqual(list(fixed.iterdir()), [])
            for signum, handler in previous_handlers.items():
                self.assertEqual(signal.getsignal(signum), handler)

    def test_staging_execution_probe_fails_before_download(self):
        with tempfile.TemporaryDirectory() as text:
            fixed = self.staging_root(Path(text))
            download = mock.Mock()
            with mock.patch.object(self.m, "STAGING_ROOT", fixed), mock.patch.object(
                self.m.subprocess,
                "run",
                side_effect=PermissionError("synthetic noexec"),
            ), mock.patch.object(
                self.m, "bundled_version", return_value="0.147.0"
            ), mock.patch.object(
                self.m, "state", return_value={"kind": "bundled"}
            ), mock.patch.object(
                self.m, "latest_asset", return_value=self.asset("0.149.0")
            ), mock.patch.object(
                self.m, "download", download
            ), self.assertRaisesRegex(
                self.m.ManagerError, "does not permit candidate execution"
            ):
                self.m.update_runtime(yes=True)
            download.assert_not_called()
            self.assertEqual(list(fixed.iterdir()), [])

    def test_candidate_rejects_a_nontraversable_parent(self):
        with tempfile.TemporaryDirectory() as text:
            fixed = self.staging_root(Path(text))
            with mock.patch.object(self.m, "STAGING_ROOT", fixed), mock.patch.object(
                self.m, "probe_staging_execution"
            ):
                with self.m.update_staging() as staging:
                    package_bin = staging / "package" / "bin"
                    package_bin.mkdir(parents=True)
                    (staging / "package").chmod(0o755)
                    candidate = package_bin / "codex"
                    candidate.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                    candidate.chmod(0o755)
                    package_bin.chmod(0o600)
                    try:
                        expected = (
                            "candidate path parent is not traversable by the probe "
                            f"identity: {package_bin}"
                        )
                        with self.assertRaisesRegex(
                            self.m.ManagerError, rf"^{re.escape(expected)}$"
                        ):
                            self.m.require_candidate_path(candidate, executable=True)
                    finally:
                        package_bin.chmod(0o755)

    @unittest.skipUnless(os.geteuid() == 0, "root is required to verify identity")
    def test_all_candidate_processes_share_the_nobody_identity_contract(self):
        with tempfile.TemporaryDirectory() as text:
            fixed = self.staging_root(Path(text))
            fixed.mkdir(mode=0o711)
            fixed.chmod(0o711)
            completed = self.m.subprocess.CompletedProcess([], 0)
            with mock.patch.object(self.m, "STAGING_ROOT", fixed), mock.patch.object(
                self.m, "require_candidate_path"
            ), mock.patch.object(
                self.m.subprocess, "run", return_value=completed
            ) as run, mock.patch.object(
                self.m.subprocess, "Popen", side_effect=OSError("stop after launch")
            ) as popen:
                self.m.probe_staging_execution()
                with self.assertRaisesRegex(self.m.ManagerError, "Codex probe"):
                    self.m.candidate_run(
                        ["/candidate/bin/codex"],
                        Path("/candidate/cwd"),
                        Path("/candidate/home"),
                    )
                with self.assertRaisesRegex(self.m.ManagerError, "code-mode host"):
                    self.m.probe_host(
                        Path("/candidate/bin/codex-code-mode-host"),
                        Path("/candidate/cwd"),
                        Path("/candidate/home"),
                    )

            calls = [run.call_args, *popen.call_args_list]
            self.assertEqual(len(calls), 3)
            expected = {"user": 65534, "group": 65534, "extra_groups": []}
            for call in calls:
                self.assertEqual(
                    {name: call.kwargs[name] for name in expected}, expected
                )
                self.assertNotIn("preexec_fn", call.kwargs)

    def test_candidate_identity_contract_does_not_force_nonroot(self):
        with mock.patch.object(self.m.os, "geteuid", return_value=1234):
            self.assertEqual(self.m.candidate_identity_kwargs(), {})

    @unittest.skipUnless(os.geteuid() == 0, "root is required to verify privilege drop")
    def test_candidate_uses_nobody_and_synthetic_state(self):
        with tempfile.TemporaryDirectory(
            prefix="remote-dev-codex-candidate-test-", dir="/run"
        ) as text:
            root = Path(text)
            fixed = self.staging_root(root)
            real_home = root / "real-codex-home"
            real_home.mkdir(mode=0o700)
            credential = real_home / "auth.json"
            credential.write_text("synthetic-real-credential\n", encoding="utf-8")
            with mock.patch.object(self.m, "STAGING_ROOT", fixed), mock.patch.dict(
                os.environ,
                {
                    "HOME": "/root",
                    "CODEX_HOME": str(real_home),
                    "OPENAI_API_KEY": "synthetic-secret",
                    "GH_TOKEN": "synthetic-gh-secret",
                    "PRE_COMMIT_HOME": "/hostile/pre-commit-cache",
                },
            ):
                with self.m.update_staging() as staging:
                    package_bin = staging / "package" / "bin"
                    package_bin.mkdir(parents=True)
                    (staging / "package").chmod(0o755)
                    package_bin.chmod(0o755)
                    candidate = package_bin / "codex"
                    candidate.write_text(
                        "#!/bin/sh\n"
                        "set -eu\n"
                        '[ "${PRE_COMMIT_HOME+x}" != x ] || exit 97\n'
                        "printf 'uid=%s\\n' \"$(id -u)\"\n"
                        "printf 'gid=%s\\n' \"$(id -g)\"\n"
                        "printf 'groups=%s\\n' \"$(sed -n "
                        "'s/^Groups:[[:space:]]*//p' /proc/self/status)\"\n"
                        "printf 'home=%s\\n' \"$HOME\"\n"
                        "printf 'codex_home=%s\\n' \"$CODEX_HOME\"\n"
                        "printf 'cwd=%s\\n' \"$(pwd -P)\"\n"
                        "printf 'openai=%s\\n' \"${OPENAI_API_KEY-unset}\"\n"
                        "printf 'gh=%s\\n' \"${GH_TOKEN-unset}\"\n"
                        "touch \"$HOME/probe-created\"\n",
                        encoding="utf-8",
                    )
                    candidate.chmod(0o755)
                    home, cwd = self.m.prepare_candidate_directories(staging)
                    self.assertEqual(
                        self.m.STAGING_ROOT.stat().st_mode & 0o777, 0o711
                    )
                    self.assertEqual(staging.stat().st_mode & 0o777, 0o711)
                    for private in (home, cwd):
                        info = private.stat()
                        self.assertEqual((info.st_uid, info.st_gid), (65534, 65534))
                        self.assertEqual(info.st_mode & 0o777, 0o700)
                    result = self.m.candidate_run([str(candidate)], cwd, home)
                    lines = dict(line.split("=", 1) for line in result.stdout.splitlines())
                    self.assertEqual(result.returncode, 0)
                    self.assertEqual(lines["uid"], str(self.m.NOBODY))
                    self.assertEqual(lines["gid"], str(self.m.NOBODY))
                    self.assertEqual(lines["groups"], "")
                    self.assertEqual(lines["home"], str(home))
                    self.assertEqual(lines["codex_home"], str(home / ".codex"))
                    self.assertEqual(lines["cwd"], str(cwd))
                    self.assertEqual(lines["openai"], "unset")
                    self.assertEqual(lines["gh"], "unset")
                    self.assertTrue((home / "probe-created").is_file())
                    self.assertEqual(credential.read_text(), "synthetic-real-credential\n")
                    created = staging
                self.assertFalse(created.exists())

    def test_failed_update_cleans_staging_and_preserves_previous_generation(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            root.chmod(0o711)
            fixed = self.staging_root(root)
            self.m.ROOT = root / "runtime"
            previous_asset = self.asset("0.148.0", "a" * 64)
            next_asset = self.asset("0.149.0", "b" * 64)
            with mock.patch.object(
                self.m, "target", return_value=previous_asset["target"]
            ):
                self.m.publish(
                    self.package(root, previous_asset["version"]),
                    previous_asset,
                    previous_asset["url"],
                )
            previous = (self.m.ROOT / "current").read_text(encoding="utf-8")

            def extract_fixture(_archive, package):
                package.mkdir()

            with mock.patch.object(self.m, "STAGING_ROOT", fixed), mock.patch.object(
                self.m, "probe_staging_execution"
            ), mock.patch.object(
                self.m, "bundled_version", return_value="0.147.0"
            ), mock.patch.object(
                self.m,
                "state",
                return_value={"kind": "runtime", "runtime": "0.148.0"},
            ), mock.patch.object(
                self.m, "latest_asset", return_value=next_asset
            ), mock.patch.object(
                self.m, "download", return_value=next_asset["url"]
            ), mock.patch.object(
                self.m, "extract", side_effect=extract_fixture
            ), mock.patch.object(
                self.m, "package_metadata"
            ), mock.patch.object(
                self.m,
                "validate_candidate",
                side_effect=self.m.ManagerError("candidate command timed out"),
            ):
                with self.assertRaisesRegex(self.m.ManagerError, "timed out"):
                    self.m.update_runtime(yes=True)

            self.assertEqual(
                (self.m.ROOT / "current").read_text(encoding="utf-8"), previous
            )
            self.assertEqual(list(fixed.iterdir()), [])

    def test_resolve_selects_runtime_only_for_runtime_state(self):
        runtime_binary = Path("/private/runtime/bin/codex")
        cases = (
            ({"kind": "runtime", "binary": runtime_binary}, str(runtime_binary)),
            ({"kind": "bundled", "bundled": "0.147.0"}, str(self.m.BUNDLED)),
            (
                {
                    "kind": "bundled-preferred",
                    "bundled": "0.148.0",
                    "runtime": "0.147.0",
                },
                str(self.m.BUNDLED),
            ),
            (
                {
                    "kind": "damaged",
                    "bundled": "0.147.0",
                    "warning": "tampered",
                },
                str(self.m.BUNDLED),
            ),
        )
        for current, expected in cases:
            with self.subTest(kind=current["kind"]), mock.patch.object(
                self.m, "state", return_value=current
            ):
                stdout = io.StringIO()
                stderr = io.StringIO()
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    self.assertEqual(self.m.main(["resolve"]), 0)
                self.assertEqual(stdout.getvalue().strip(), expected)
                if current["kind"] == "damaged":
                    self.assertIn("bundled fallback", stderr.getvalue())

    def test_verify_always_hashes_newer_equal_and_older_runtime(self):
        for bundled in ("0.147.0", "0.148.0", "0.149.0"):
            with self.subTest(bundled=bundled), tempfile.TemporaryDirectory() as text:
                root = Path(text)
                _asset, _release, package = self.publish_fixture(root)
                with mock.patch.object(
                    self.m, "bundled_version", return_value=bundled
                ), mock.patch.object(self.m, "file_sha", wraps=self.m.file_sha) as file_sha:
                    stdout = io.StringIO()
                    with contextlib.redirect_stdout(stdout):
                        self.assertEqual(self.m.main(["verify"]), 0)
                self.assertEqual(file_sha.call_count, len(self.m.records(package)))
                self.assertIn("full integrity: OK (runtime 0.148.0)", stdout.getvalue())

    def test_verify_corruption_fails(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            _asset, _release, package = self.publish_fixture(root)
            path = package / "bin/codex"
            content = path.read_bytes()
            path.write_bytes(bytes([content[0] ^ 1]) + content[1:])
            path.chmod(0o700)
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                self.assertEqual(self.m.main(["verify"]), 1)
            self.assertIn("full integrity: FAILED", stderr.getvalue())

    def test_verify_without_optional_runtime_is_bundled_only_and_offline(self):
        with tempfile.TemporaryDirectory() as text:
            self.m.ROOT = Path(text) / "missing-runtime"
            stdout = io.StringIO()
            with mock.patch.object(
                self.m, "opener", side_effect=AssertionError("network used")
            ), contextlib.redirect_stdout(stdout):
                self.assertEqual(self.m.main(["verify"]), 0)
            self.assertIn(
                "bundled-only; optional runtime not installed", stdout.getvalue()
            )

    def test_verify_never_opens_network_with_installed_runtime(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            self.publish_fixture(root)
            with mock.patch.object(
                self.m, "opener", side_effect=AssertionError("network used")
            ):
                self.assertEqual(self.m.main(["verify"]), 0)

    def test_remove_deletes_only_optional_runtime(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            self.m.ROOT = root / "runtime"
            bundled = root / "bundled-codex"
            bundled.write_bytes(b"immutable bundled bytes")
            bundled.chmod(0o755)
            self.m.BUNDLED = bundled
            asset = self.asset()
            with mock.patch.object(self.m, "target", return_value=asset["target"]):
                self.m.publish(self.package(root), asset, asset["url"])
                before = bundled.read_bytes()
                with mock.patch.object(self.m, "bundled_version", return_value="0.147.0"):
                    initial = self.m.state(full_hash=True)
                    self.m.remove_runtime(yes=True)
                    with self.assertRaisesRegex(self.m.ManagerError, "changed during update"):
                        self.m.publish(self.package(root), asset, asset["url"], expected_runtime=initial)
                    self.m.publish(self.package(root), asset, asset["url"])
                    replaced = self.m.state(full_hash=True)
                    self.assertNotEqual(initial["binary"], replaced["binary"])
                    newer = self.asset("0.149.0")
                    package = self.package(root, newer["version"])
                    with self.assertRaisesRegex(self.m.ManagerError, "changed during update"):
                        self.m.publish(package, newer, newer["url"], expected_runtime=initial)
                    with self.assertRaisesRegex(self.m.ManagerError, "changed during update"):
                        self.m.publish(self.package(root), asset, asset["url"], expected_runtime=replaced)
                    self.assertEqual(self.m.state(full_hash=True), replaced)
                    self.m.publish(package, newer, newer["url"], expected_runtime=replaced)
                    self.assertEqual(self.m.state(full_hash=True)["runtime"], "0.149.0")
                    self.m.remove_runtime(yes=True)
            self.assertEqual(bundled.read_bytes(), before)
            self.assertFalse((self.m.ROOT / "current").exists())
            self.assertEqual(list((self.m.ROOT / "releases").iterdir()), [])

    def test_remove_recovers_damaged_pointer_without_following_symlink(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            self.m.ROOT = root / "runtime"
            self.m.ROOT.mkdir()
            outside = root / "outside"
            outside.write_text("keep\n", encoding="utf-8")
            (self.m.ROOT / "current").symlink_to(outside)
            releases = self.m.ROOT / "releases"
            (releases / "stale").mkdir(parents=True)

            self.m.remove_runtime(yes=True)

            self.assertEqual(outside.read_text(encoding="utf-8"), "keep\n")
            self.assertFalse((self.m.ROOT / "current").exists())
            self.assertFalse((self.m.ROOT / "current").is_symlink())
            self.assertEqual(list(releases.iterdir()), [])

    def test_status_and_resolve_never_open_network(self):
        with tempfile.TemporaryDirectory() as text:
            root = Path(text)
            self.m.ROOT = root / "missing-runtime"
            with mock.patch.object(
                self.m, "bundled_version", return_value="0.147.0"
            ), mock.patch.object(
                self.m, "opener", side_effect=AssertionError("network used")
            ):
                for command in (["status"], ["resolve"]):
                    with self.subTest(command=command[0], installed=False):
                        stdout = io.StringIO()
                        with contextlib.redirect_stdout(stdout):
                            self.assertEqual(self.m.main(command), 0)
                        self.assertTrue(stdout.getvalue().strip())

            asset = self.asset()
            self.m.ROOT = root / "runtime"
            with mock.patch.object(self.m, "target", return_value=asset["target"]):
                self.m.publish(self.package(root), asset, asset["url"])
                with mock.patch.object(
                    self.m, "bundled_version", return_value="0.147.0"
                ), mock.patch.object(
                    self.m, "opener", side_effect=AssertionError("network used")
                ):
                    for command in (["status"], ["resolve"]):
                        with self.subTest(command=command[0], installed=True):
                            stdout = io.StringIO()
                            with contextlib.redirect_stdout(stdout):
                                self.assertEqual(self.m.main(command), 0)
                            self.assertTrue(stdout.getvalue().strip())

    def test_update_requires_confirmation_before_network(self):
        with mock.patch.object(
            self.m, "bundled_version", return_value="0.147.0"
        ), mock.patch.object(
            self.m,
            "state",
            return_value={"kind": "bundled", "bundled": "0.147.0"},
        ), mock.patch.object(
            self.m, "latest_asset"
        ) as latest_asset, mock.patch.object(
            self.m.sys.stdin, "isatty", return_value=False
        ):
            with self.assertRaisesRegex(self.m.ManagerError, "interactive confirmation"):
                self.m.update_runtime(yes=False)
        latest_asset.assert_not_called()

    def test_review_pending_status_is_precise(self):
        current = {"kind": "runtime", "bundled": "0.147.0", "runtime": "0.148.0"}
        with mock.patch("builtins.print") as output:
            self.m.print_status(current, menu=False)
        rendered = "\n".join(str(call.args[0]) for call in output.call_args_list)
        self.assertIn("official source; Remote Dev review pending", rendered)
        self.assertIn("Codex preferred source: runtime", rendered)

    @unittest.skipUnless(
        os.geteuid() == 0, "root is required for executable /run fixture"
    )
    def test_doctor_runs_full_verify_before_status_and_propagates_failure(self):
        with tempfile.TemporaryDirectory(prefix="doctor-test-", dir="/run") as text:
            root = Path(text)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            runtime_lib = root / "remote-dev-runtime.sh"
            runtime_lib.write_text(
                "remote_dev_resolve_role() { printf '%s\\n' codex; }\n"
                "remote_dev_validate_workspace_root() { "
                "[ -d \"$1\" ] && [ ! -L \"$1\" ] || return 2; "
                "printf '%s\\n' \"$1\"; }\n"
                "remote_dev_assert_project_collection() { "
                "remote_dev_validate_workspace_root \"$1\" >/dev/null || return $?; "
                "[ ! -e \"$1/.git\" ] && [ ! -L \"$1/.git\" ] || return 2; "
                "printf '%s\\n' \"$1\"; }\n",
                encoding="utf-8",
            )
            baseline_fixture = root / "common-tool-baseline.txt"
            baseline_fixture.write_text(
                COMMON_TOOL_BASELINE.read_text(encoding="utf-8"), encoding="utf-8"
            )
            reader_fixture = root / "common-tool-baseline.sh"
            reader_source = COMMON_TOOL_READER.read_text(encoding="utf-8")
            default_manifest = (
                'local manifest="${1:-/usr/share/remote-dev/common-tool-baseline.txt}"'
            )
            fixture_manifest = (
                f'local manifest="${{1:-{baseline_fixture}}}"'
            )
            if default_manifest not in reader_source:
                self.fail("common tool reader default manifest contract changed")
            reader_fixture.write_text(
                reader_source.replace(default_manifest, fixture_manifest),
                encoding="utf-8",
            )

            log = root / "runtime.log"
            timeout_log = root / "timeout.log"
            timeout = bin_dir / "timeout"
            timeout.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$@\" >\"$DOCTOR_TIMEOUT_LOG\"\n"
                "[ \"$1\" = --signal=TERM ] && shift\n"
                "[ \"$1\" = --kill-after=5s ] && shift\n"
                "[ \"$1\" = 60s ] && shift\n"
                "if [ \"${DOCTOR_TIMEOUT_124:-0}\" = 1 ]; then\n"
                "  exit 124\n"
                "fi\n"
                "exec \"$@\"\n",
                encoding="utf-8",
            )
            timeout.chmod(0o755)
            manager = bin_dir / "remote-dev-codex-runtime"
            manager.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$1\" >>\"$DOCTOR_RUNTIME_LOG\"\n"
                "if [ \"$1\" = verify ]; then\n"
                "  if [ \"${DOCTOR_VERIFY_FAIL:-0}\" = 1 ]; then\n"
                "    echo 'ERROR: Codex runtime full integrity: FAILED: "
                "synthetic' >&2\n"
                "    exit 1\n"
                "  fi\n"
                "  echo 'Codex runtime full integrity: OK (runtime 0.149.0)'\n"
                "else\n"
                "  echo 'Codex bundled: 0.148.0'\n"
                "  echo 'Codex runtime: 0.149.0'\n"
                "  echo 'Codex preferred source: runtime'\n"
                "fi\n",
                encoding="utf-8",
            )
            manager.chmod(0o755)
            context7 = bin_dir / "remote-dev-context7"
            generic = "#!/bin/sh\nexit 0\n"
            context7.write_text(generic, encoding="utf-8")
            context7.chmod(0o755)
            guidance = bin_dir / "remote-dev-agent-guidance"
            guidance.write_text(
                "#!/bin/sh\necho 'Codex Remote Dev guidance: current'\n", encoding="utf-8"
            )
            guidance.chmod(0o755)
            commands = {
                "start-remote-dev-web",
                "attach-remote-dev-tmux",
                "remote-dev-menu",
                "remote-dev-healthcheck",
                "remote-dev-doctor",
                "remote-dev-version",
                "codex",
                "run-codex",
            }
            commands.update(
                COMMON_TOOL_BASELINE.read_text(encoding="utf-8").splitlines()
            )
            for name in sorted(commands):
                path = bin_dir / name
                path.write_text(generic, encoding="utf-8")
                path.chmod(0o755)
            doctor = root / "remote-dev-doctor.sh"
            source = DOCTOR.read_text(encoding="utf-8")
            exchange = DOCTOR.parent / "lib/exchange_mount.py"
            if exchange.is_file():
                from exchange_fixture import adapt_exchange_off

                source = adapt_exchange_off(source, exchange, root)
            source = source.replace(
                "runtime_lib=/usr/local/lib/remote-dev/remote-dev-runtime.sh",
                f"runtime_lib={runtime_lib}",
            ).replace(
                "source /usr/local/lib/remote-dev/common-tool-baseline.sh || exit 1",
                f"source {reader_fixture} || exit 1",
            ).replace(
                "/usr/local/bin/remote-dev-codex-runtime", str(manager)
            ).replace(
                "/usr/local/bin/remote-dev-context7", str(context7)
            ).replace(
                "/usr/local/bin/remote-dev-agent-guidance", str(guidance)
            )
            doctor.write_text(source, encoding="utf-8")
            doctor.chmod(0o755)
            workspace = root / "workspace"
            gh_home = root / "gh"
            codex_home = root / "codex"
            runtime_root = root / "runtime"
            for path in (workspace, gh_home, codex_home, runtime_root):
                path.mkdir()
            env = {
                **os.environ,
                "PATH": f"{bin_dir}:/usr/bin:/bin",
                "HOME": str(root),
                "WORKSPACE": str(workspace),
                "GH_CONFIG_DIR": str(gh_home),
                "CODEX_HOME": str(codex_home),
                "REMOTE_DEV_CODEX_RUNTIME_ROOT": str(runtime_root),
                "DOCTOR_RUNTIME_LOG": str(log),
                "DOCTOR_TIMEOUT_LOG": str(timeout_log),
            }
            success = subprocess.run(
                ["/bin/bash", str(doctor)],
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(success.returncode, 0, success.stdout + success.stderr)
            self.assertIn("Codex runtime full integrity: OK", success.stdout)
            self.assertEqual(
                timeout_log.read_text(encoding="utf-8").splitlines(),
                [
                    "--signal=TERM",
                    "--kill-after=5s",
                    "60s",
                    str(manager),
                    "verify",
                ],
            )
            self.assertEqual(
                log.read_text(encoding="utf-8").splitlines(), ["verify", "status"]
            )

            log.unlink()
            env["DOCTOR_VERIFY_FAIL"] = "1"
            failure = subprocess.run(
                ["/bin/bash", str(doctor)],
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn("full integrity: unavailable", failure.stdout)
            self.assertEqual(
                log.read_text(encoding="utf-8").splitlines(), ["verify", "status"]
            )

            log.unlink()
            timeout_log.unlink()
            env.pop("DOCTOR_VERIFY_FAIL")
            env["DOCTOR_TIMEOUT_124"] = "1"
            timed_out = subprocess.run(
                ["/bin/bash", str(doctor)],
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(timed_out.returncode, 0)
            self.assertIn("full integrity: unavailable (exit 124)", timed_out.stdout)
            self.assertEqual(
                timeout_log.read_text(encoding="utf-8").splitlines()[:3],
                ["--signal=TERM", "--kill-after=5s", "60s"],
            )
            self.assertEqual(
                log.read_text(encoding="utf-8").splitlines(), ["status"]
            )


if __name__ == "__main__":
    unittest.main()
