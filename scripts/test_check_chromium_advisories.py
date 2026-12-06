#!/usr/bin/env python3
"""Offline tests for Chromium advisory triage; no remote requests."""
import copy
import importlib.util
import json
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

path = Path(__file__).with_name("check-chromium-advisories.py")
spec = importlib.util.spec_from_file_location("advisories", path)
advisories = importlib.util.module_from_spec(spec)
spec.loader.exec_module(advisories)
TODAY = date(2026, 12, 5)


class AdvisoryTests(unittest.TestCase):
    def test_exact_pins_and_architecture_drift(self):
        manifest = json.loads((path.parent.parent / "config/playwright-browser-archives.json").read_text())
        pinned, revision, hashes = advisories.pinned_identity(manifest)
        self.assertEqual(len(hashes), 2)
        self.assertEqual(pinned, manifest["archives"]["amd64"]["chromium-headless-shell"]["browserVersion"])
        bad = copy.deepcopy(manifest)
        bad["archives"]["arm64"]["chromium-headless-shell"]["revision"] = revision + "1"
        with self.assertRaises(ValueError):
            advisories.pinned_identity(bad)

    def test_patch_signal_without_mcp_update(self):
        data = {"timestamp": "2026-12-05T09:00:00Z",
                "builds": {"159.0.8154": {"version": "159.0.8154.33"}}}
        candidate, _ = advisories.latest_patch(data, "159.0.8154.6", TODAY)
        self.assertGreater(advisories.version(candidate), advisories.version("159.0.8154.6"))
        self.assertEqual(advisories.latest_patch(data, "160.0.8200.1", TODAY)[0], "not listed")
        data["builds"]["159.0.8154"]["version"] = "160.0.8154.33"
        with self.assertRaises(ValueError):
            advisories.latest_patch(data, "159.0.8154.6", TODAY)
        data["timestamp"] = "2026-11-01T00:00:00Z"
        with self.assertRaises(ValueError):
            advisories.latest_patch(data, "159.0.8154.6", TODAY)

    def test_invalid_cft_entry_is_unknown_even_if_kev_succeeds(self):
        for builds in ({"159.0.8154": None}, [], {}):
            with self.subTest(builds=builds):
                with self.assertRaises(ValueError):
                    advisories.latest_patch(
                        {"timestamp": "2026-12-05T09:00:00Z", "builds": builds},
                        "159.0.8154.6", TODAY)
        today = advisories.datetime.now(advisories.timezone.utc).isoformat()
        manifest = {"schema_version": 1, "archives": {
            arch: {"chromium-headless-shell": {
                "revision": "1255", "browserVersion": "159.0.8154.6",
                "sha256": "a" * 64}} for arch in ("amd64", "arm64")}}
        kev = {"dateReleased": today, "count": 1, "vulnerabilities": [{
            "vendorProject": "Other", "product": "Other"}]}
        with (mock.patch.object(advisories.Path, "read_text",
                                return_value=json.dumps(manifest)),
              mock.patch.object(advisories, "fetch_json", side_effect=[
                  {"timestamp": today, "builds": {"159.0.8154": None}}, kev]),
              mock.patch("builtins.print") as output):
            self.assertEqual(advisories.main(), 1)
        self.assertIn("CfT same-build catalog: unknown",
                      " ".join(str(call) for call in output.call_args_list))

    def test_recent_exploited_entries_deduplicated_and_limited(self):
        recent = {"vendorProject": "Google", "product": "Chromium V8",
                  "cveID": "CVE-2026-123456", "dateAdded": "2026-11-10"}
        records = [recent, recent, dict(recent, vendorProject="Other"),
                   dict(recent, product="ChromeOS"),
                   dict(recent, dateAdded="2026-10-01")]
        data = {"dateReleased": "2026-12-04T18:00:00Z",
                "count": len(records), "vulnerabilities": records}
        self.assertEqual(advisories.recent_kev(data, TODAY)[0],
                         [("2026-11-10", "CVE-2026-123456")])
        data["count"] += 1
        with self.assertRaises(ValueError):
            advisories.recent_kev(data, TODAY)

    def test_failed_sources_are_not_safety_verdicts(self):
        with mock.patch.object(advisories, "fetch_json", side_effect=OSError), \
                mock.patch("builtins.print") as output:
            self.assertEqual(advisories.main(), 1)
        report = " ".join(str(call) for call in output.call_args_list)
        self.assertIn("CfT same-build catalog: unknown", report)
        self.assertIn("CISA KEV: unknown", report)
        self.assertIn("No version comparison", report)

    def test_unapproved_source_rejected_without_network(self):
        with self.assertRaises(ValueError):
            advisories.fetch_json("https://example.invalid/")


if __name__ == "__main__":
    unittest.main()
