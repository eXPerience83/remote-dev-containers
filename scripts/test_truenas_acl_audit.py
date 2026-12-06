#!/usr/bin/env python3
"""Regression tests for the read-only TrueNAS ACL audit."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).with_name("truenas-acl-audit.py")
SPEC = importlib.util.spec_from_file_location("truenas_acl_audit", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def completed(command: list[str], stdout: str = "", stderr: str = "", code: int = 0):
    """Build one captured subprocess result for a synthetic host command."""
    return subprocess.CompletedProcess(command, code, stdout=stdout, stderr=stderr)


def posix_acl(*, trivial: bool = True, uid: int = 0, mode: int = 0o700) -> dict[str, object]:
    """Return a synthetic private POSIX1E ACL payload."""
    def permissions(shift: int) -> dict[str, bool]:
        return {
            "READ": bool(mode & (0o4 << shift)),
            "WRITE": bool(mode & (0o2 << shift)),
            "EXECUTE": bool(mode & (0o1 << shift)),
        }

    return {
        "path": "/synthetic",
        "user": None,
        "group": None,
        "uid": uid,
        "gid": 0,
        "acltype": "POSIX1E",
        "acl": [
            {
                "tag": "USER_OBJ",
                "perms": permissions(6),
                "default": False,
                "id": -1,
                "who": None,
            },
            {
                "tag": "GROUP_OBJ",
                "perms": permissions(3),
                "default": False,
                "id": -1,
                "who": None,
            },
            {
                "tag": "OTHER",
                "perms": permissions(0),
                "default": False,
                "id": -1,
                "who": None,
            },
        ],
        "trivial": trivial,
    }


class TrueNasAclAuditTests(unittest.TestCase):
    """Exercise the host audit without requiring a TrueNAS CI runner."""

    def test_exchange_acl_outcomes(self):
        mount = mock.Mock(fs_type="zfs", identity="zfs:pool/data/exchange")
        with mock.patch.object(MODULE, "audit", return_value=([], [])), \
             mock.patch("lib.data_layout.validate_exchange", return_value=mount), \
             mock.patch.object(MODULE, "read_dataset_acl_properties") as properties, \
             mock.patch.object(MODULE, "read_effective_acl") as acl:
            args = ["--root", "/data", "--include-exchange"]
            properties.return_value = ({}, "ZFS query failed")
            self.assertEqual(MODULE.main(args), 2)
            properties.return_value = ({"acltype": "posix", "aclmode": "discard"}, None)
            self.assertEqual(MODULE.main(args), 1)
            properties.return_value = ({"acltype": "nfsv4", "aclmode": "restricted"}, None)
            acl.return_value = (None, "middleware query failed")
            self.assertEqual(MODULE.main(args), 2)
            acl.return_value = ({"acltype": "NFS4", "acl": []}, None)
            self.assertEqual(MODULE.main(args), 3)

    def make_root(
        self, *, include_antigravity: bool = False
    ) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        """Create a synthetic canonical layout with production initial modes."""
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name) / "remote-dev"
        root.mkdir(mode=0o755)
        for spec in MODULE.directory_specs(include_antigravity=include_antigravity):
            path = root / spec.suffix
            path.mkdir(parents=True, exist_ok=True)
            os.chmod(path, spec.mode)
        return temp, root

    def fake_runner(
        self,
        root: Path,
        *,
        acltype: str = "posix",
        aclmode: str = "discard",
        acl_payload: dict[str, object] | None = None,
        overrides: dict[str, dict[str, object]] | None = None,
    ):
        """Return a command runner that emulates ZFS and TrueNAS middleware."""
        overrides = overrides or {}

        def run(command: list[str]):
            """Dispatch one synthetic read-only host command."""
            if command[:2] == ["zfs", "list"]:
                return completed(command, f"Pool1/remote-dev\t{root}\n")
            if command[:2] == ["zfs", "get"]:
                return completed(command, f"acltype\t{acltype}\naclmode\t{aclmode}\n")
            if command[:3] == ["midclt", "call", "filesystem.getacl"]:
                path = Path(command[3])
                payload = overrides.get(str(path))
                if payload is None:
                    payload = (
                        acl_payload if acl_payload is not None else
                        posix_acl(mode=path.stat().st_mode & 0o777)
                    )
                return completed(command, json.dumps(payload))
            raise AssertionError(f"unexpected command: {command}")

        return run

    def test_generic_posix_private_state_passes(self):
        """Accept root-owned trivial POSIX1E private leaves on Generic/POSIX."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        with mock.patch.object(MODULE, "run_command", side_effect=self.fake_runner(root)):
            info, findings = MODULE.audit(root, include_antigravity=False)
        self.assertEqual(findings, [])
        self.assertIn("Dataset Pool1/remote-dev: acltype=posix aclmode=discard", info)
        expected = sum(spec.mode == 0o700 for spec in MODULE.directory_specs(include_antigravity=False))
        self.assertEqual(sum(line.startswith("Private state OK:") for line in info), expected)
        self.assertTrue(
            all("root-owned" in line for line in info if line.startswith("Private state OK:"))
        )

    def test_antigravity_private_state_uses_shared_contract(self):
        """Audit Antigravity leaves from the shared canonical layout contract."""
        temp, root = self.make_root(include_antigravity=True)
        self.addCleanup(temp.cleanup)
        with mock.patch.object(MODULE, "run_command", side_effect=self.fake_runner(root)):
            info, findings = MODULE.audit(root, include_antigravity=True)
        self.assertEqual(findings, [])
        expected = sum(spec.mode == 0o700 for spec in MODULE.directory_specs(include_antigravity=True))
        self.assertEqual(sum(line.startswith("Private state OK:") for line in info), expected)
        self.assertTrue(
            any("state/antigravity/config" in line for line in info),
            msg="Antigravity config must be included in the private ACL audit",
        )

    def test_nfsv4_root_and_effective_acl_are_reported(self):
        """Report the Apps-style NFSv4 root and additional effective group ACE."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        nfsv4 = {
            "path": "/synthetic",
            "uid": 0,
            "gid": 0,
            "acltype": "NFS4",
            "trivial": False,
            "acl": [
                {
                    "tag": "GROUP",
                    "perms": {"READ_DATA": True, "WRITE_DATA": True},
                    "default": False,
                    "id": 568,
                    "who": "apps",
                }
            ],
        }
        with mock.patch.object(
            MODULE,
            "run_command",
            side_effect=self.fake_runner(
                root,
                acltype="nfsv4",
                aclmode="passthrough",
                acl_payload=nfsv4,
            ),
        ):
            _info, findings = MODULE.audit(root, include_antigravity=False)
        messages = "\n".join(finding.message for finding in findings)
        self.assertIn("uses acltype=nfsv4", messages)
        self.assertIn("uses aclmode=passthrough", messages)
        self.assertIn("effective ACL type is 'NFS4'", messages)
        self.assertIn("effective POSIX ACL is not trivial", messages)
        self.assertIn("unexpected effective ACL entry", messages)

    def test_broad_mode_and_extended_posix_acl_are_reported(self):
        """Report both broad mode bits and named entries in an extended ACL."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        os.chmod(root / "state/codex/agent", 0o750)
        extended = posix_acl(trivial=False)
        extended_acl = list(extended["acl"])
        extended_acl.append(
            {
                "tag": "USER",
                "perms": {"READ": True, "WRITE": False, "EXECUTE": True},
                "default": False,
                "id": 1000,
                "who": None,
            }
        )
        extended["acl"] = extended_acl
        with mock.patch.object(
            MODULE,
            "run_command",
            side_effect=self.fake_runner(root, acl_payload=extended),
        ):
            _info, findings = MODULE.audit(root, include_antigravity=False)
        messages = "\n".join(finding.message for finding in findings)
        self.assertIn("mode is 0750, expected 0700", messages)
        self.assertIn("effective POSIX ACL is not trivial", messages)
        self.assertIn("unexpected effective ACL entry: 'USER'", messages)

    def test_non_root_private_owner_is_reported(self):
        """Report a private leaf owned by an untrusted non-root host identity."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        with mock.patch.object(
            MODULE,
            "run_command",
            side_effect=self.fake_runner(root, acl_payload=posix_acl(uid=1000)),
        ):
            _info, findings = MODULE.audit(root, include_antigravity=False)
        messages = "\n".join(finding.message for finding in findings)
        self.assertIn("owner uid is 1000, expected root (0)", messages)

    def test_explicit_empty_acl_payload_is_reported(self):
        """Reject an explicit empty middleware ACL payload instead of defaulting it."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        with mock.patch.object(
            MODULE,
            "run_command",
            side_effect=self.fake_runner(root, acl_payload={}),
        ):
            _info, findings = MODULE.audit(root, include_antigravity=False)
        messages = "\n".join(finding.message for finding in findings)
        self.assertIn("filesystem.getacl did not return an ACL entry list", messages)

    def test_dataset_root_and_parent_world_writable_are_reported(self):
        """A 0777 dataset or state parent must never yield the overall OK."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        os.chmod(root, 0o777)
        os.chmod(root / "state", 0o777)
        with mock.patch.object(MODULE, "run_command", side_effect=self.fake_runner(root)):
            info, findings = MODULE.audit(root, include_antigravity=False)
        problems = "\n".join(f.message for f in findings)
        self.assertIn(f"{root}: mode is 0777, group/other write is unsafe", problems)
        self.assertIn(f"{root / 'state'}: mode is 0777, group/other write is unsafe", problems)
        self.assertFalse(any(line.startswith(f"Structural directory OK: {root} ") for line in info))
        self.assertEqual((root / "state").stat().st_mode & 0o777, 0o777)

    def test_structural_owner_is_checked_by_middleware(self):
        """Non-root-owned structural parents are not equivalent to 0755 safety."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        path = root / "state/codex"
        override = {str(path): posix_acl(uid=1001, mode=0o755)}
        with mock.patch.object(
            MODULE, "run_command",
            side_effect=self.fake_runner(root, overrides=override),
        ):
            _info, findings = MODULE.audit(root, include_antigravity=False)
        self.assertTrue(any(
            str(path) in finding.message and "owner uid is 1001" in finding.message
            for finding in findings
        ))

    def test_named_writer_on_parent_cannot_pass_as_trivial(self):
        """Expanded ACL writing identities must be fail-visible, not an OK."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        path = root / "state/codex"
        acl = posix_acl(mode=0o755, trivial=False)
        acl["acl"].append({
            "tag": "USER", "id": 1001, "who": None, "default": False,
            "perms": {"READ": True, "WRITE": True, "EXECUTE": True},
        })
        with mock.patch.object(
            MODULE, "run_command",
            side_effect=self.fake_runner(root, overrides={str(path): acl}),
        ):
            info, findings = MODULE.audit(root, include_antigravity=False)
        messages = "\n".join(f.message for f in findings)
        self.assertIn("non-trivial structural ACL", messages)
        self.assertIn("unexpected structural ACL entry: 'USER'", messages)
        self.assertFalse(any(line.startswith(f"Structural directory OK: {path} ") for line in info))

    def test_acl_grants_other_write_even_if_mode_looks_0755(self):
        """Effective middleware ACL may be broader than displayed POSIX mode."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        path = root / "workspaces"
        unsafe_acl = posix_acl(mode=0o757)
        with mock.patch.object(
            MODULE, "run_command",
            side_effect=self.fake_runner(root, overrides={str(path): unsafe_acl}),
        ):
            info, findings = MODULE.audit(root, include_antigravity=False)
        messages = "\n".join(f.message for f in findings)
        self.assertIn("structural ACL entry OTHER grants WRITE outside owner", messages)
        self.assertFalse(any(line.startswith(f"Structural directory OK: {path} ") for line in info))

    def test_malformed_parent_acl_is_fail_visible(self):
        """Missing ACL entries must not be silently interpreted as safe."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        path = root / "state"
        with mock.patch.object(
            MODULE, "run_command",
            side_effect=self.fake_runner(root, overrides={str(path): {}}),
        ):
            info, findings = MODULE.audit(root, include_antigravity=False)
        self.assertTrue(any(
            "filesystem.getacl did not return an ACL entry list" in finding.message
            and str(path) in finding.message for finding in findings
        ))
        self.assertFalse(any(line.startswith(f"Structural directory OK: {path} ") for line in info))

    def test_parent_acl_read_error_is_not_an_ok(self):
        """Middleware failures on a parent must be visible, not silently skipped."""
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        path = root / "workspaces"
        normal = self.fake_runner(root)

        def error_runner(command):
            if command[:3] == ["midclt", "call", "filesystem.getacl"] and command[3] == str(path):
                return completed(command, stderr="injected middleware failure", code=1)
            return normal(command)

        with mock.patch.object(MODULE, "run_command", side_effect=error_runner):
            info, findings = MODULE.audit(root, include_antigravity=False)
        self.assertTrue(any(
            finding.level == "ERROR" and
            "cannot read TrueNAS ACL for " + str(path) in finding.message
            for finding in findings
        ))
        self.assertFalse(any(line.startswith(f"Structural directory OK: {path} ") for line in info))

    def test_public_workspace_0755_and_restrictive_0750_are_safe(self):
        """Do not flag deliberate workspace traversal as credential exposure."""
        temp, root = self.make_root(include_antigravity=True)
        self.addCleanup(temp.cleanup)
        os.chmod(root / "state", 0o750)
        with mock.patch.object(MODULE, "run_command", side_effect=self.fake_runner(root)):
            info, findings = MODULE.audit(root, include_antigravity=True)
        self.assertEqual(findings, [])
        self.assertTrue(any(str(root / "workspaces/codex") in line for line in info))
        self.assertTrue(any(str(root / "workspaces/antigravity") in line for line in info))
        self.assertTrue(any(str(root / "state/codex") in line for line in info))
        self.assertTrue(any(str(root / "state/antigravity") in line for line in info))

    def test_browser_assets_have_distinct_exact_mode_and_acl_policy(self):
        temp, root = self.make_root(include_antigravity=True)
        self.addCleanup(temp.cleanup)
        with mock.patch.object(MODULE, "run_command", side_effect=self.fake_runner(root)):
            info, findings = MODULE.audit(root, include_antigravity=True)
        self.assertEqual(findings, [])
        self.assertEqual(sum(line.startswith("Browser assets OK:") for line in info), 2)
        codex = root / "state/codex/browser"
        agy = root / "state/antigravity/browser"
        codex.chmod(0o750)
        with mock.patch.object(MODULE, "run_command", side_effect=self.fake_runner(
                root, overrides={str(agy): posix_acl(mode=0o755, trivial=False)})):
            info, findings = MODULE.audit(root, include_antigravity=True)
        self.assertTrue(any(str(codex) in f.message and "expected 0755" in f.message
                            for f in findings))
        self.assertTrue(any(str(agy) in f.message and "non-trivial" in f.message
                            for f in findings))
        self.assertFalse(any(line.startswith("Browser assets OK:") for line in info))

    def test_structural_paths_derived_only_for_enabled_roles(self):
        """Do not inspect unrelated project trees or disabled service trees."""
        temp, root = self.make_root(include_antigravity=True)
        self.addCleanup(temp.cleanup)
        disabled = root / "state/antigravity"
        os.chmod(disabled, 0o777)
        other = root / "workspaces/codex/user-project"
        other.mkdir()
        os.chmod(other, 0o777)
        with mock.patch.object(MODULE, "run_command", side_effect=self.fake_runner(root)):
            info, findings = MODULE.audit(root, include_antigravity=False)
        self.assertEqual(findings, [])
        self.assertFalse(any(str(disabled) in line for line in info))
        self.assertFalse(any(str(other) in line for line in info))


if __name__ == "__main__":
    unittest.main()
