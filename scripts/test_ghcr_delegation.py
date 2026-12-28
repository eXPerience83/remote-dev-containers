import copy
import unittest

from ghcr_delegation import fingerprint, review
from ghcr_retirement import OWNER, REPOSITORY


class DelegationTests(unittest.TestCase):
    def setUp(self):
        revision = "a" * 40
        scope = ("remote-dev", "remote-dev-base")
        policy = {"minimum_age_days": 30}
        plan = {"revision": revision, "retention_policy": policy,
                "summary": {name: {"graph_complete": True} for name in scope},
                "protected": [], "candidates": [], "hold": [], "base_retirement_scope": []}
        digest = fingerprint(plan)
        plan["plan_sha256"] = digest
        mandate = {"repository": REPOSITORY, "owner": OWNER, "main": revision, "packages": list(scope),
                   "policy": policy, "mode": "manual-policy", "preview_required": True}
        preview = {"id": 12, "repository": REPOSITORY, "workflow": ".github/workflows/ghcr-cleanup.yml",
                   "event": "workflow_dispatch", "branch": "main", "revision": revision, "attempt": 1,
                   "actor": OWNER, "triggering_actor": OWNER, "conclusion": "success",
                   "mode": "preview", "plan_sha256": digest}
        evidence = {k: dict(revision=revision, preview=12, dispatch=13, plan_sha256=digest, packages=list(scope),
                            verified_record_sha256=fingerprint(k))
                    for k in ("references", "writers", "inventory", "recovery")}
        self.args = dict(plan=plan, mandate=mandate, preview=preview, evidence=evidence, revision=revision,
                         scope=scope, dispatch_id=13)

    def test_only_review(self):
        result = review(**self.args)
        self.assertTrue(result["review_only"])
        self.assertNotIn("external_refs_reviewed", result)

    def test_wrong_owner_scope_revision_and_preview(self):
        for key, field, value in (("mandate", "owner", "other"), ("mandate", "packages", ["other"]),
                                  ("preview", "event", "schedule"), ("preview", "attempt", 2),
                                  ("preview", "id", 13), ("preview", "actor", "other"),
                                  ("preview", "revision", "b" * 40), ("preview", "mode", "apply"),
                                  ("plan", "simulation_only", True), ("plan", "candidates", [1])):
            args = copy.deepcopy(self.args)
            args[key][field] = value
            with self.subTest(key=key, field=field), self.assertRaises(ValueError):
                review(**args)

    def test_reject_stale_or_reused_evidence(self):
        for name in self.args["evidence"]:
            args = copy.deepcopy(self.args)
            args["evidence"][name]["dispatch"] = 14
            with self.assertRaises(ValueError):
                review(**args)
        args = copy.deepcopy(self.args)
        args["evidence"]["writers"] = args["evidence"]["references"]
        with self.assertRaises(ValueError):
            review(**args)
