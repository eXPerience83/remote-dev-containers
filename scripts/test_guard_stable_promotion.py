#!/usr/bin/env python3
"""Offline regression tests for immutable/monotonic stable registry promotion."""
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).with_name("guard-stable-promotion.py")
spec = importlib.util.spec_from_file_location("stable_promotion_guard", SOURCE)
assert spec and spec.loader
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

RUNTIME = "ghcr.io/experience83/remote-dev@sha256:" + "b" * 64
OLD_BASE = "sha256:" + "c" * 64
OLD_RUNTIME = "sha256:" + "d" * 64


def aliases(base=None, runtime=None, base_tag=None, runtime_tag=None):
    return {
        ("remote-dev-base", "v0.3.0"): base_tag,
        ("remote-dev-base", "stable-amd64"): base,
        ("remote-dev", "v0.3.0"): runtime_tag,
        ("remote-dev", "stable"): runtime,
        ("remote-dev", "stable-amd64"): runtime,
        ("remote-dev", "latest"): runtime,
    }


def check(state, version="v0.3.0", old_version="v0.2.0"):
    with patch.object(guard, "read_tag", side_effect=lambda image, tag: state.get((image, tag))), \
         patch.object(guard, "image_release", return_value=old_version):
        return guard.validate(version, RUNTIME)


class GuardTests(unittest.TestCase):
    def setUp(self):
        mocked = patch.object(guard, "inventory_tags", return_value={"edge"})
        self.inventory = mocked.start()
        self.addCleanup(mocked.stop)

    def test_newer_immutable_stable_blocks_even_without_updated_aliases(self):
        self.inventory.return_value = {"v0.4.0", "v0.5.0-beta.2"}
        for digest in (None, OLD_RUNTIME):
            with self.subTest(digest=digest), patch.object(
                    guard, "read_tag", side_effect=lambda image, tag: aliases(runtime=digest).get((image, tag))
            ), patch.object(guard, "image_release", return_value="v0.2.0"):
                with self.assertRaisesRegex(ValueError, "must exceed published version"):
                    guard.preflight_only("v0.3.0")
                with self.assertRaisesRegex(ValueError, "must exceed published version"):
                    guard.validate("v0.3.0", RUNTIME)

    def test_idempotence_cannot_recover_older_release(self):
        state = aliases(runtime=RUNTIME.rsplit("@", 1)[1], runtime_tag=RUNTIME.rsplit("@", 1)[1])
        self.inventory.return_value = {"v0.3.0", "v0.5.0-beta.2"}
        self.assertEqual(check(state)["mode"], "idempotent")
        self.inventory.return_value.add("v0.4.0")
        with self.assertRaisesRegex(ValueError, "must exceed published version"):
            check(state)

    def test_inventory_failure_stops_preflight(self):
        self.inventory.side_effect = ValueError("GHCR Runtime inventory unavailable or invalid")
        with self.assertRaisesRegex(ValueError, "inventory unavailable"):
            guard.preflight_only("v0.3.0")

    def test_early_preflight_rejects_existing_versions_and_drift(self):
        for state, expected in (
            (aliases(OLD_BASE, OLD_RUNTIME), True),
            (aliases(), True),
            (aliases(OLD_BASE, OLD_RUNTIME, OLD_BASE, OLD_RUNTIME), False),
            (aliases(None, None, OLD_BASE, None), True),
            (aliases(None, OLD_RUNTIME), True),
        ):
            with self.subTest(state=state), \
                 patch.object(guard, "read_tag", side_effect=lambda image, tag: state[(image, tag)]), \
                 patch.object(guard, "image_release", return_value="v0.2.0"):
                if expected:
                    guard.preflight_only("v0.3.0")
                else:
                    with self.assertRaises(ValueError):
                        guard.preflight_only("v0.3.0")

    def test_missing_manifest_wrong_exit_or_stdout_is_not_absence(self):
        for status, stdout in ((124, ""), (2, ""), (1, "partial"), (1, "\n"), (1, " \t")):
            with patch.object(guard, "run", return_value=subprocess.CompletedProcess(
                    [], status, stdout, "manifest unknown")):
                with self.assertRaisesRegex(ValueError, "cannot inspect"):
                    guard.read_tag("remote-dev", "v0.3.0")

    def test_fresh_first_publication(self):
        self.assertEqual(check(aliases())["mode"], "fresh")

    def test_content_tag_must_match_exact_index(self):
        state = aliases()
        key = ("remote-dev", "index-sha256-" + "b" * 64)
        state[key] = "sha256:" + "b" * 64
        self.assertEqual(check(state)["mode"], "fresh")
        state[key] = OLD_BASE
        with self.assertRaisesRegex(ValueError, "content tag"):
            check(state)

    def test_monotonic_release_with_existing_consistent_stable(self):
        record = check(aliases(OLD_BASE, OLD_RUNTIME))
        self.assertEqual(record["mode"], "fresh")
        self.assertEqual(record["previous_version"], "v0.2.0")

    def test_reject_older_version_and_equal_version(self):
        for prior in ("v0.3.0", "v0.4.0", "v1.0.0"):
            with self.subTest(prior=prior), self.assertRaisesRegex(ValueError, "rollback|overwrite"):
                check(aliases(OLD_BASE, OLD_RUNTIME), old_version=prior)

    def test_same_digest_rerun_is_noop(self):
        record = check(aliases("sha256:"+"a"*64, "sha256:"+"b"*64,
                               "sha256:"+"a"*64, "sha256:"+"b"*64))
        self.assertEqual(record["mode"], "idempotent")

    def test_reject_same_tag_with_new_candidate_digest(self):
        state = aliases(OLD_BASE, OLD_RUNTIME, OLD_BASE, OLD_RUNTIME)
        with self.assertRaisesRegex(ValueError, "immutable SemVer"):
            check(state)

    def test_reject_partial_publication_and_alias_drift(self):
        state = aliases(None, None, None, "sha256:"+"a"*64)
        with self.assertRaisesRegex(ValueError, "overwrite"):
            check(state)
        state = aliases(OLD_BASE, OLD_RUNTIME)
        state[("remote-dev", "latest")] = "sha256:"+"f"*64
        with self.assertRaisesRegex(ValueError, "aliases disagree"):
            check(state)
        self.assertEqual(check(aliases(None, OLD_RUNTIME))["mode"], "fresh")
        with self.assertRaisesRegex(ValueError, "invalid immutable runtime"):
            guard.validate("v0.3.0", "ghcr.io/experience83/remote-dev-base@" + OLD_BASE)

    def test_reject_noncanonical_semver(self):
        for version in ("v00.3.0", "v0.03.0", "v0.3.00",
                        "v0.3.0-beta", "v0.3.0-extra", "v1.0.0+build"):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "canonical"):
                check(aliases(), version=version)

    def test_registry_failures_never_mean_tag_absent(self):
        with patch.object(guard, "run", return_value=subprocess.CompletedProcess(
            [], 1, "", "unauthorized: access denied")):
            with self.assertRaisesRegex(ValueError, "cannot inspect"):
                guard.read_tag("remote-dev", "stable")
        with patch.object(guard, "run", return_value=subprocess.CompletedProcess(
            [], 1, "", "manifest unknown")):
            self.assertIsNone(guard.read_tag("remote-dev", "v0.3.0"))

        # CodeRabbit's reported false-PASS: a token endpoint can return 404
        # while the tag itself still exists. It must never mean "fresh".
        ref = "ghcr.io/experience83/remote-dev:v0.3.0"
        failures = (
            "failed to authorize: failed to fetch anonymous token: "
            "unexpected status: 404 Not Found",
            "failed to authorize: failed to fetch anonymous token: "
            "manifest unknown",
            "authorization failed: requested " + ref + ": not found",
            "unexpected status: 404 Not Found",
            "failed to fetch token: 404 Not Found",
            "failed to fetch oauth bearer token: manifest unknown",
            "connection refused: " + ref + ": not found",
            "gateway 503: manifest unknown",
            "upstream 503: manifest not found",
            "manifest unknown\\nHTTP 503 bad gateway",
            "ERROR: manifest unknown\\nfailed to fetch credentials",
        )
        for error in failures:
            with self.subTest(error=error):
                with patch.object(guard, "run", return_value=subprocess.CompletedProcess(
                    [], 1, "", error)):
                    with self.assertRaisesRegex(ValueError, "cannot inspect"):
                        guard.read_tag("remote-dev", "v0.3.0")

        # Explicit missing manifests and the exact requested tag are absent.
        for missing in ("manifest unknown", "manifest not found",
                        "ERROR: " + ref + ": not found"):
            with self.subTest(missing=missing):
                with patch.object(guard, "run", return_value=subprocess.CompletedProcess(
                    [], 1, "", missing)):
                    self.assertIsNone(guard.read_tag("remote-dev", "v0.3.0"))

    def test_registry_error_does_not_expose_remote_stderr(self):
        secret = "SENSITIVE-REMOTE-REGISTRY-TOKEN-PLACEHOLDER"
        with patch.object(guard, "run", return_value=subprocess.CompletedProcess(
                [], 1, "", "gateway 503: manifest unknown " + secret)):
            with self.assertRaisesRegex(ValueError, "cannot inspect") as raised:
                guard.read_tag("remote-dev", "stable")
            self.assertNotIn(secret, str(raised.exception))

    def test_immutable_child_config_without_pulling_layers(self):
        old_ref = "ghcr.io/experience83/remote-dev@sha256:" + "d" * 64
        child = "ghcr.io/experience83/remote-dev@sha256:" + "e" * 64
        def fake_run(*argv):
            if argv[0] == "bash":
                self.assertEqual(argv[2:], (old_ref, "linux", "amd64"))
                return subprocess.CompletedProcess(argv, 0, child + "\n", "")
            self.assertEqual(argv, ("docker", "buildx", "imagetools", "inspect",
                                    child, "--format", "{{json .Image}}"))
            return subprocess.CompletedProcess(argv, 0, json.dumps({
                "os": "linux", "architecture": "amd64",
                "config": {"Labels": {"org.opencontainers.image.version": "v0.2.0"}},
            }), "")
        with patch.object(guard, "run", side_effect=fake_run) as remote:
            self.assertEqual(guard.image_release(old_ref), "v0.2.0")
            self.assertEqual(remote.call_count, 2)
            self.assertFalse(any("pull" in str(call) for call in remote.call_args_list))

    def test_previous_config_platform_labels_and_identity_fail_closed(self):
        old_ref = "ghcr.io/experience83/remote-dev@sha256:" + "c" * 64
        child = "ghcr.io/experience83/remote-dev@sha256:" + "f" * 64
        original = {"os": "linux", "architecture": "amd64",
                    "config": {"Labels": {"org.opencontainers.image.version": "v0.2.0"}}}
        cases = (
            ("wrong platform", {**original, "architecture": "arm64"}),
            ("missing config labels", {**original, "config": {}}),
            ("noncanonical version", {**original, "config": {"Labels": {
                "org.opencontainers.image.version": "v0.2.0-beta"}}}),
            ("missing OS", {**original, "os": None}),
            ("malformed JSON", "not json"),
        )
        for label, response in cases:
            with self.subTest(label=label):
                payload = response if isinstance(response, str) else json.dumps(response)
                responses = [
                    subprocess.CompletedProcess([], 0, child + "\n", ""),
                    subprocess.CompletedProcess([], 0, payload, ""),
                ]
                with patch.object(guard, "run", side_effect=responses) as remote:
                    with self.assertRaises(ValueError):
                        guard.image_release(old_ref)
                    self.assertEqual(remote.call_count, 2)

    def test_failed_old_image_lookup_cannot_downgrade(self):
        with patch.object(guard, "read_tag", side_effect=lambda image, tag:
                          aliases(OLD_BASE, OLD_RUNTIME).get((image, tag))), \
             patch.object(guard, "image_release", side_effect=ValueError("pull failed")):
            with self.assertRaisesRegex(ValueError, "pull failed"):
                guard.validate("v0.3.0", RUNTIME)


if __name__ == "__main__":
    unittest.main()
