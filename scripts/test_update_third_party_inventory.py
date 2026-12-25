#!/usr/bin/env python3
"""Unit tests for the bounded third-party inventory updater."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

SCRIPT = Path(__file__).with_name("update-third-party-inventory.py")


def load_updater() -> ModuleType:
    """Load the updater script without requiring a package rename."""
    spec = importlib.util.spec_from_file_location("third_party_inventory_updater", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UpdaterContractTests(unittest.TestCase):
    """Exercise deterministic validation without network access."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.updater = load_updater()

    def assert_rejected(self, callable_obj, *args) -> None:
        with self.assertRaises(SystemExit):
            callable_obj(*args)

    def test_parse_versions_accepts_comments_and_values(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "versions.env"
            path.write_text("# comment\nFOO=1.2.3\nBAR=value=with=equals\n", encoding="utf-8")
            self.assertEqual(
                self.updater.parse_versions(path),
                {"FOO": "1.2.3", "BAR": "value=with=equals"},
            )

    def test_parse_versions_rejects_malformed_lines(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "versions.env"
            path.write_text("BROKEN\n", encoding="utf-8")
            self.assert_rejected(self.updater.parse_versions, path)

    def test_notice_url_requires_approved_https_host(self) -> None:
        valid = "https://raw.githubusercontent.com/cli/cli/v2.97.0/LICENSE"
        self.updater.validate_notice_url(valid, "2.97.0")
        self.assert_rejected(
            self.updater.validate_notice_url,
            "http://raw.githubusercontent.com/cli/cli/v2.97.0/LICENSE",
            "2.97.0",
        )
        self.assert_rejected(
            self.updater.validate_notice_url,
            "https://user:secret@raw.githubusercontent.com/cli/cli/v2.97.0/LICENSE",
            "2.97.0",
        )
        self.assert_rejected(
            self.updater.validate_notice_url,
            "https://example.com/cli/cli/v2.97.0/LICENSE",
            "2.97.0",
        )

    def test_notice_url_requires_exactly_one_version_token(self) -> None:
        self.assert_rejected(
            self.updater.validate_notice_url,
            "https://raw.githubusercontent.com/cli/cli/main/LICENSE",
            "2.97.0",
        )
        self.assert_rejected(
            self.updater.validate_notice_url,
            "https://raw.githubusercontent.com/cli/cli/v2.97.0/LICENSE?old=2.97.0",
            "2.97.0",
        )

    def test_derive_notice_url_replaces_one_reviewed_version(self) -> None:
        old = "https://raw.githubusercontent.com/jdx/mise/v2026.7.17/LICENSE"
        expected = "https://raw.githubusercontent.com/jdx/mise/v2026.7.18/LICENSE"
        self.assertEqual(
            self.updater.derive_notice_url(old, "2026.7.17", "2026.7.18"),
            expected,
        )

    def test_resolve_notice_path_rejects_escape(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "third_party").mkdir()
            inside = self.updater.resolve_notice_path(
                root, "components/tool/LICENSE", "tool"
            )
            self.assertEqual(inside, root / "third_party/components/tool/LICENSE")
            self.assert_rejected(
                self.updater.resolve_notice_path,
                root,
                "../outside.txt",
                "tool",
            )

    def test_playwright_license_and_archive_inventory_update_as_one_set(self) -> None:
        version = "0.0.85"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            third_party = root / "third_party"
            third_party.mkdir()
            config = root / "config"
            config.mkdir()
            metadata = {"archives": {
                arch: {"chromium-headless-shell": {
                    "revision": "1253", "browserVersion": "158.0.8103.15",
                    "url": "https://cdn.playwright.dev/builds/cft/158.0.8103.15/"}}
                for arch in ("amd64", "arm64")
            }}
            (config / "playwright-browser-archives.json").write_text(
                json.dumps(metadata), encoding="utf-8")
            inventory = {"components": [
                {"id": "playwright-mcp", "version_key": "PLAYWRIGHT_MCP_VERSION",
                 "version": "0.0.84",
                 "notices": [{"path": "components/playwright-mcp/LICENSE",
                              "source": "repository",
                              "reviewed_from": (
                                  "https://raw.githubusercontent.com/microsoft/"
                                  "playwright-mcp/v0.0.84/LICENSE")}]},
                {"id": "chromium-headless-shell", "version":
                 "matching the installed Playwright version in @playwright/mcp 0.0.84"},
            ]}
            expected_license = b"synthetic upstream LICENSE"
            with mock.patch.object(self.updater, "download_notice",
                                   return_value=expected_license) as fetch:
                self.assertTrue(self.updater.update_inventory(
                    root, inventory, {"PLAYWRIGHT_MCP_VERSION": version}))
            fetch.assert_called_once_with(
                "https://raw.githubusercontent.com/microsoft/playwright-mcp/"
                "v0.0.85/LICENSE")
            result = self.updater.load_inventory(third_party / "inventory.json")
            by_id = {c["id"]: c for c in result["components"]}
            self.assertEqual(by_id["playwright-mcp"]["version"], version)
            self.assertIn(version, by_id["chromium-headless-shell"]["version"])
            self.assertEqual(
                (third_party / "components/playwright-mcp/LICENSE").read_bytes(),
                expected_license)
            self.updater.check_inventory(
                root, result, {"PLAYWRIGHT_MCP_VERSION": version})
            by_id["chromium-headless-shell"]["version"] = "outdated"
            self.assert_rejected(
                self.updater.check_inventory,
                root, result, {"PLAYWRIGHT_MCP_VERSION": version})

    def test_ttyd_native_notices_require_matching_release(self) -> None:
        record = {"id": "ttyd-native-dependencies", "version": "1.7.7"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            versions = {"TTYD_VERSION": "1.7.7"}
            inventory = {"components": [record]}
            self.updater.check_inventory(root, inventory, versions)
            self.assertFalse(self.updater.update_inventory(root, inventory, versions))
            for invalid in ({"components": []}, inventory):
                pins = {"TTYD_VERSION": "1.7.8"}
                with mock.patch.object(self.updater, "download_notice") as fetch:
                    self.assert_rejected(self.updater.check_inventory, root, invalid, pins)
                    self.assert_rejected(self.updater.update_inventory, root, invalid, pins)
                    fetch.assert_not_called()
            self.assertFalse((root / "third_party").exists())

    def test_update_rejects_duplicate_keys_before_downloads(self) -> None:
        inventory = {
            "components": [
                {"id": "one", "version_key": "TOOL_VERSION", "version": "1", "notices": []},
                {"id": "two", "version_key": "TOOL_VERSION", "version": "1", "notices": []},
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            self.assert_rejected(
                self.updater.update_inventory,
                Path(directory),
                inventory,
                {"TOOL_VERSION": "1"},
            )


class NativeNoticeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.updater = load_updater()
        source = SCRIPT.resolve().parents[1]
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.third_party = self.root / "third_party"
        shutil.copytree(source / "third_party", self.third_party)
        shutil.copytree(source / "config", self.root / "config")
        self.lock = self.root / "mise.lock"
        shutil.copy(source / "mise.lock", self.lock)
        self.inventory = self.updater.load_inventory(self.third_party / "inventory.json")
        self.pins = self.updater.parse_versions(source / "versions.env")
        self.native = self.third_party / "components/native"

    def test_base_checks_inventory_with_locked_python_before_npm(self) -> None:
        dockerfile = (SCRIPT.resolve().parents[1] / "images/base/Dockerfile").read_text()
        inputs = dockerfile.index("bash /src/scripts/validate-third-party-inventory.sh --build-inputs")
        self.assertLess(inputs, dockerfile.index("https://github.com/cli/cli/releases/"))
        self.assertLess(inputs, dockerfile.index("https://github.com/jdx/mise/releases/"))
        install = dockerfile.index("mise install --locked")
        check = dockerfile.index("bash /src/scripts/validate-third-party-inventory.sh", install)
        self.assertLess(check, dockerfile.index("npm install --global"))
        self.assertIn('PATH="$MISE_DATA_DIR/installs/python/$PYTHON_VERSION/bin:$PATH"',
                      dockerfile[install:check])
        self.assertIn("/src/third_party/inventory.json", dockerfile[check:])

    def test_preflight_checks_effective_inputs_before_python_is_available(self) -> None:
        source = SCRIPT.resolve().parents[1]
        shutil.copy(source / "versions.env", self.root)
        # This context deliberately has no Python updater or mise installation.
        command = ["bash", str(source / "scripts/validate-third-party-inventory.sh"),
                   "--build-inputs", str(self.root)]
        keys = ("GH_VERSION", "TTYD_VERSION", "MISE_VERSION", "PLAYWRIGHT_MCP_VERSION",
                "PYTHON_VERSION", "PYTHON_315_VERSION", "NODE_VERSION", "NPM_VERSION",
                "UV_VERSION", "GH_AMD64_SHA256", "MISE_AMD64_SHA256")
        args = {f"REMOTE_DEV_{key}": self.pins[key] for key in keys}
        args["REMOTE_DEV_BUILD_ARCH"] = "amd64"

        def check(**overrides: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(["env", *(f"{k}={v}" for k, v in (args | overrides).items()),
                                   *command], check=False, capture_output=True, text=True)

        self.assertEqual(check().returncode, 0)
        self.assertNotEqual(check(REMOTE_DEV_BUILD_ARCH="").returncode, 0)
        self.assertNotEqual(check(REMOTE_DEV_MISE_VERSION="").returncode, 0)
        self.assertNotEqual(check(REMOTE_DEV_MISE_AMD64_SHA256="").returncode, 0)
        for key in ("MISE_VERSION", "GH_AMD64_SHA256", "MISE_AMD64_SHA256"):
            with self.subTest(key=key):
                result = check(**{f"REMOTE_DEV_{key}": "changed"})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(key, result.stderr)
        self.assertEqual(check(REMOTE_DEV_BUILD_ARCH="arm64", REMOTE_DEV_GH_AMD64_SHA256="unused",
                               REMOTE_DEV_MISE_AMD64_SHA256="unused").returncode, 0)

    def test_build_context_verifies_native_evidence_and_effective_args(self) -> None:
        source = SCRIPT.resolve().parents[1]
        shutil.copytree(source / "scripts", self.root / "scripts")
        shutil.copy(source / "versions.env", self.root / "versions.env")
        script = self.root / "scripts/validate-third-party-inventory.sh"
        command = ["bash", str(script)]
        subprocess.run(command, check=True, capture_output=True)
        for key in ("GH_AMD64_SHA256", "MISE_AMD64_SHA256", "NPM_VERSION"):
            with self.subTest(key=key):
                result = subprocess.run(["env", f"REMOTE_DEV_{key}=changed", *command],
                                        check=False, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(key, result.stderr)
        path = self.native / "RUST-NOTICES.txt"
        path.write_bytes(path.read_bytes()[:-2] + b"X\n")
        result = subprocess.run(command, check=False, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("RUST-NOTICES.txt", result.stderr)

    def test_runtime_checks_both_codex_archives_against_inherited_notices(self) -> None:
        source = SCRIPT.resolve().parents[1]
        shutil.copy(source / "LICENSE", self.root)
        codex = next(c for c in self.inventory["components"] if c["id"] == "codex-cli")
        (self.third_party / "inventory.json").write_text(json.dumps({
            "schema_version": 1, "components": [codex],
        }))
        (self.third_party / "BUILD-VERSIONS.env").write_text("TARGETARCH=amd64\n")
        build = self.third_party / "CODEX-BUILD.env"
        keys = ("CODEX_AMD64_SHA256", "CODEX_CODE_MODE_HOST_AMD64_SHA256")
        original = "TARGETARCH=amd64\n" + "".join(
            f"{key}={self.pins[key]}\n" for key in ("CODEX_RELEASE_TAG", *keys)
        )
        command = ["env", f"REMOTE_DEV_NOTICE_ROOT={self.root}", "REMOTE_DEV_NOTICE_IMAGE_SCOPE=final",
                   "bash", str(source / "scripts/remote-dev-notices.sh"), "--check"]
        build.write_text(original)
        subprocess.run(command, check=True, capture_output=True)
        for key in keys:
            with self.subTest(key=key):
                build.write_text(original.replace(self.pins[key], "0" * 64))
                result = subprocess.run(command, check=False, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("build identity differs from RUST-NOTICES.txt", result.stderr)

    def test_current_evidence_is_an_offline_no_op(self) -> None:
        with mock.patch.object(self.updater, "download_notice") as fetch, \
                mock.patch.object(self.updater, "atomic_write_bytes") as write:
            self.updater.check_inventory(self.root, self.inventory, self.pins)
            self.assertFalse(self.updater.update_inventory(self.root, self.inventory, self.pins))
            fetch.assert_not_called()
            write.assert_not_called()

    def test_stale_evidence_stops_before_download_or_write(self) -> None:
        for key, component in (("GH_VERSION", "github-cli"),
                               ("CODEX_CODE_MODE_HOST_AMD64_SHA256", "codex-code-mode-host"),
                               ("MISE_AMD64_SHA256", "mise"), ("NPM_VERSION", "npm-cli")):
            with self.subTest(key=key):
                pins = dict(self.pins, **{key: "1.2.3" if key.endswith("VERSION") else "0" * 64})
                with mock.patch.object(self.updater, "download_notice") as fetch, \
                        mock.patch.object(self.updater, "atomic_write_bytes") as write:
                    for operation in (self.updater.check_inventory, self.updater.update_inventory):
                        with self.assertRaisesRegex(SystemExit, component):
                            operation(self.root, self.inventory, pins)
                    fetch.assert_not_called()
                    write.assert_not_called()

    def test_same_version_npm_tarball_change_requires_review(self) -> None:
        npm = next(c for c in self.inventory["components"] if c["id"] == "npm-cli")
        notice = next(n for n in npm["notices"] if n["source"] == "artifact")
        notice["integrity"] = "sha512-" + "A" * 86 + "=="
        for operation in (self.updater.check_inventory, self.updater.update_inventory):
            with self.assertRaisesRegex(SystemExit, "npm-cli: stale .*NPM-NOTICES"):
                operation(self.root, self.inventory, self.pins)

    def test_same_version_lock_change_is_scoped_to_one_tool(self) -> None:
        original = self.lock.read_text()
        uv = self.updater.expected_report(self.pins, self.lock)["uv"]["architectures"]["amd64"]
        for field in ("asset_sha256", "asset_url"):
            with self.subTest(field=field):
                value = uv[field]
                self.lock.write_text(original.replace(value, "0" * 64 if field.endswith("sha256")
                                                      else value + ".changed"))
                with self.assertRaisesRegex(SystemExit, "uv: stale .*RUST-NOTICES"):
                    self.updater.update_inventory(self.root, self.inventory, self.pins)

    def test_corruption_and_missing_reference_fail_closed(self) -> None:
        for file in self.native.glob("*-NOTICES.txt"):
            with self.subTest(file=file.name):
                original = file.read_bytes()
                file.write_bytes(original[:-2] + b"X\n")
                with self.assertRaisesRegex(SystemExit, file.name):
                    self.updater.check_inventory(self.root, self.inventory, self.pins)
                file.write_bytes(original)
        gh = next(c for c in self.inventory["components"] if c["id"] == "github-cli")
        gh["notices"] = [n for n in gh["notices"] if n["source"] != "artifact"]
        with self.assertRaisesRegex(SystemExit, "github-cli: missing artifact notice"):
            self.updater.check_inventory(self.root, self.inventory, self.pins)

    def test_reviewed_delta_updates_only_the_affected_repository_notice(self) -> None:
        go = self.native / "GO-NOTICES.txt"
        self.pins["GH_VERSION"] = "2.999.0"
        self.pins["GH_AMD64_SHA256"] = "a" * 64
        gh = self.updater.expected_report(self.pins, self.lock)["github-cli"]
        asset = gh["architectures"]["amd64"]
        lines = go.read_bytes().split(b"\n", 4)
        lines[3] = (f"github-cli {gh['version']}  sha256:{asset['asset_sha256']}"
                    f"  {asset['asset_url']}").encode()
        go.write_bytes(b"\n".join(lines))
        before = {p: p.read_bytes() for p in self.native.iterdir()}
        with mock.patch.object(self.updater, "download_notice", return_value=b"test") as fetch:
            self.assertTrue(self.updater.update_inventory(self.root, self.inventory, self.pins))
            fetch.assert_called_once_with("https://raw.githubusercontent.com/cli/cli/v2.999.0/LICENSE")
            self.updater.check_inventory(self.root, self.inventory, self.pins)
        self.assertEqual(before, {p: p.read_bytes() for p in self.native.iterdir()})

    def test_unrelated_update_keeps_native_notices(self) -> None:
        before = {p: p.read_bytes() for p in self.native.iterdir()}
        self.pins["PLAYWRIGHT_MCP_VERSION"] = "0.0.99"
        with mock.patch.object(self.updater, "download_notice", return_value=b"test") as fetch:
            self.assertTrue(self.updater.update_inventory(self.root, self.inventory, self.pins))
            self.updater.check_inventory(self.root, self.inventory, self.pins)
        self.assertTrue(fetch.called)
        self.assertEqual(before, {p: p.read_bytes() for p in self.native.iterdir()})


if __name__ == "__main__":
    unittest.main()
