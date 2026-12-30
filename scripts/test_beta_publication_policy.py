#!/usr/bin/env python3
"""Exercise Beta's read-only publication boundary."""

import importlib
import unittest
from unittest.mock import patch

beta = importlib.import_module("beta-publication-policy")


class BetaPolicyTests(unittest.TestCase):
    def test_identity_matches_unique_literal_base(self):
        self.assertEqual(beta.identity("12", "BASE_VERSION=0.5.0\n"), "v0.5.0-beta.12")
        for number in ("", "0", "01", "-1", "1.1", "1;exit", "1" * 130):
            with self.subTest(number=number), self.assertRaises(ValueError):
                beta.identity(number, "BASE_VERSION=0.5.0\n")
        for versions in ("", "BASE_VERSION=01.1.0", "BASE_VERSION=0.5.0\nBASE_VERSION=0.5.1\n"):
            with self.subTest(versions=versions), self.assertRaises(ValueError):
                beta.identity("1", versions)

    def test_aliases_must_agree_and_never_downgrade(self):
        for digests in (["digest", None, None], [None, "digest", None]):
            with self.subTest(digests=digests), patch.object(beta.registry, "read_tag", side_effect=digests):
                with self.assertRaises(ValueError):
                    beta.guard("v0.5.0-beta.2")
        with patch.object(beta.registry, "read_tag", return_value=None):
            beta.guard("v0.5.0-beta.1")
        with patch.object(beta.registry, "read_tag", side_effect=[None, "digest", "digest"]):
            with patch.object(beta.registry, "image_release", return_value="v0.5.0-beta.10"):
                with self.assertRaisesRegex(ValueError, "must advance"):
                    beta.guard("v0.5.0-beta.2")
        with patch.object(beta.registry, "read_tag", side_effect=[None, "digest", "digest"]):
            with patch.object(beta.registry, "image_release", return_value="v0.5.0-beta.2") as label:
                beta.guard("v0.5.0-beta.10")
                self.assertEqual(label.call_args.kwargs["channel"], "beta")

    def test_exact_main_ci_checks_with_no_edge_publication_required(self):
        sha = "a" * 40
        expected = dict(beta.stable.REQUIRED_WORKFLOWS)
        del expected[beta.stable.EDGE_WORKFLOW]
        expected[446004506] = (".github/workflows/workflow-security.yml", {"push"}, {"zizmor"})
        runs = []
        jobs = {}
        for workflow, (path, events, names) in expected.items():
            runs.append({"workflow_id": workflow, "head_sha": sha, "head_branch": "main", "path": path,
                         "event": sorted(events)[0], "id": workflow, "run_attempt": 1,
                         "status": "completed", "conclusion": "success"})
            jobs[workflow] = [{"name": name, "status": "completed", "conclusion": "success"} for name in names]

        def api(path, *, paginate):
            assert paginate
            if path.startswith("actions/runs?"):
                return [{"workflow_runs": runs}]
            return [{"jobs": jobs[int(path.split("/")[2])]}]

        with patch.object(beta.stable, "api", side_effect=api):
            beta.verify_ci(sha)
            runs[0]["head_sha"] = "b" * 40
            with self.assertRaisesRegex(ValueError, "exact-main"):
                beta.verify_ci(sha)


if __name__ == "__main__":
    unittest.main()
