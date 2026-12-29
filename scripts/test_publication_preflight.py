"""Dry-run failure matrix; no Actions dispatch, registry or App key."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import importlib
import json
from unittest import TestCase, main

import publication_preflight as check


class Preflight(TestCase):
    def setUp(self):
        self.pair = ("glibc", "2.43-2ubuntu2.9")
        self.request = check.Request("Remote", "edge", "a" * 40, 100,
            ("sha256:" + "a" * 64, "sha256:" + "b" * 64), (self.pair,), "c" * 64, "d" * 64)
        self.now = datetime(2026, 12, 28, tzinfo=timezone.utc)
        self.run_data = {"id": 100, "run_attempt": 1, "event": "workflow_dispatch",
            "status": "in_progress", "created_at": self.now.isoformat(),
            "workflow_id": check.WORKFLOW_IDS["Remote", "edge"],
            "repository": {"id": check.REPOSITORY_IDS["Remote"]},
            "actor": {"id": check.OWNER}, "triggering_actor": {"id": check.OWNER},
            "head_branch": "main", "head_sha": self.request.revision,
            "head_repository": {"id": check.REPOSITORY_IDS["Remote"], "full_name": "eXPerience83/remote-dev-containers"},
            "path": ".github/workflows/publish-edge-amd64.yml"}
        self.approved = {self.pair: "e" * 64}
        self.args = dict(request=self.request, run=self.run_data, main=self.request.revision,
            images=self.request.images, candidate=self.request.candidate_sha256, catalog={}, approved=self.approved,
            now=self.now, observed_policy=self.request.policy_sha256)
        self.pending = {"request": self.request.fingerprint(), "run": 101, "missing": (self.pair,), "covered": {}}
        self.receipt = {"request": self.request.fingerprint(), "run": 101, "actor": check.APP,
            "triggering_actor": check.APP, "repository": check.SOURCE_REPOSITORY,
            "head_repository": check.SOURCE_REPOSITORY, "workflow": check.SOURCE_WORKFLOW,
            "event": "workflow_dispatch", "branch": "main", "path": ".github/workflows/archive-ubuntu.yml",
            "recovered": (self.pair,),
            "attempt": 1, "status": "success", "evidence_valid": True, "catalog": self.approved}

    def assess(self, **args):
        return check.assess(**{**self.args, **args})

    def test_public_coverage_only_reports_verified_manifests(self):
        archive = importlib.import_module("check-ubuntu-source-archive")
        raw = b"bash\t5.3-2ubuntu1\n"
        manifest = hashlib.sha256(raw).hexdigest()
        entry = dict(distribution="ubuntu", scope="installed-source-pairs", state="published",
                     public_download_verified_on="2026-12-05", release_tag="legacy",
                     archive="sources.tar", manifest_sha256=manifest)
        entries = [entry]
        calls = []

        def fetch(url, *, head=False):
            calls.append((url, head))
            if url == archive.CATALOG and not head:
                return json.dumps({"schema_version": 1, "sets": entries}).encode()
            for item in entries:
                base = f"{archive.RELEASES}/{item['release_tag']}"
                if (url, head) == (f"{base}/source-pairs.tsv", False):
                    return raw
                if (url, head) == (f"{base}/sources.tar", True):
                    return None
            self.fail(f"Unexpected request: {url}, head={head}")

        covered = ("bash", "5.3-2ubuntu1")
        self.assertEqual(check.ubuntu_coverage((covered, self.pair), retrieve=fetch), {covered: manifest})
        self.assertEqual(calls, [(archive.CATALOG, False), (f"{archive.RELEASES}/legacy/source-pairs.tsv", False),
                                 (f"{archive.RELEASES}/legacy/sources.tar", True)])
        entries.append(dict(entry, release_tag="second"))
        with self.assertRaisesRegex(ValueError, "Unverified"):
            check.ubuntu_coverage((covered,), retrieve=fetch)
        entries.pop()
        entry["manifest_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Unverified"):
            check.ubuntu_coverage((covered,), retrieve=fetch)

    def test_exact_or_missing(self):
        self.assertEqual(self.assess(catalog=self.approved), ("revalidate-all-publication-gates", ()))
        self.assertEqual(self.assess(), ("request-bounded-app-recovery", (self.pair,)))
        self.assertEqual(self.assess(approved={}), ("manual-recovery-review", (self.pair,)))
        self.assertEqual(self.assess(app_available=False), ("manual-recovery-review", (self.pair,)))
        self.assertEqual(self.assess(app_available=False, catalog=self.approved)[0], "revalidate-all-publication-gates")
        self.assertEqual(self.assess(outstanding=self.pending), ("wait-for-exact-receipt", ()))
        self.assertEqual(self.assess(outstanding=self.pending, receipt=self.receipt, catalog=self.approved),
                         ("revalidate-all-publication-gates", ()))

    def test_rejected_receipts(self):
        for key, value in (("actor", check.OWNER), ("attempt", 2), ("status", "failure"),
                           ("triggering_actor", check.OWNER), ("head_repository", 7), ("workflow", 99),
                           ("event", "schedule"), ("branch", "feature"), ("path", "other"),
                           ("recovered", ()), ("evidence_valid", "true"),
                           ("run", 104), ("evidence_valid", False), ("request", "other"),
                           ("catalog", {self.pair: "a" * 64})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.assess(outstanding=self.pending, receipt={**self.receipt, key: value}, catalog=self.approved)
        with self.assertRaises(ValueError):
            self.assess(outstanding=self.pending, receipt={**self.receipt, "catalog": {}})
        with self.assertRaises(ValueError):
            self.assess(receipt=self.receipt)
        with self.assertRaises(ValueError):
            self.assess(catalog={self.pair: "damaged"})

    def test_exact_delta_and_independent_prior_coverage(self):
        other = ("bash", "5.3-2ubuntu1")
        request = replace(self.request, sources=(other, self.pair))
        covered = {other: "a" * 64}
        pending = {**self.pending, "covered": covered, "request": request.fingerprint()}
        catalog = {**covered, **self.approved}
        receipt = {**self.receipt, "catalog": catalog, "request": request.fingerprint()}
        self.assertEqual(self.assess(request=request, catalog=covered)[1], (self.pair,))
        self.assertEqual(self.assess(request=request, catalog=catalog, outstanding=pending, receipt=receipt)[0],
                         "revalidate-all-publication-gates")
        for change in ({"missing": ()}, {"missing": (self.pair, self.pair)}, {"covered": {}},
                       {"covered": {other: "b" * 64}}, {"missing": (other,)}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.assess(request=request, catalog=catalog, outstanding={**pending, **change}, receipt=receipt)
        with self.assertRaises(ValueError):
            self.assess(request=request, catalog=catalog, outstanding=pending, receipt=receipt, approved={})

    def test_dispatch_drift_and_concurrency(self):
        for change in ({"main": "f" * 40}, {"images": self.request.images[::-1]}, {"candidate": "b" * 64},
                       {"observed_policy": "f" * 64}, {"now": self.now + timedelta(hours=25)},
                       {"now": self.now - timedelta(seconds=1)}, {"active": (100,)}, {"partial": True},
                       {"outstanding": {**self.pending, "request": "old"}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.assess(**change)
        for key, val in (("event", "schedule"), ("event", "push"), ("event", "workflow_run"),
                         ("run_attempt", 2), ("actor", {"id": check.APP}), ("head_branch", "feature"),
                         ("status", "completed"), ("workflow_id", 9), ("repository", {"id": 9})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.assess(run={**self.run_data, key: val})

    def test_single_runtime_binds_the_entire_request(self):
        req = replace(self.request, images=self.request.images[-1:])
        self.assertEqual(self.assess(request=req, images=req.images, catalog=self.approved)[0],
                         "revalidate-all-publication-gates")
        for images in ((), self.request.images, self.request.images[:1], ("invalid",)):
            with self.assertRaises(ValueError):
                self.assess(request=req, images=images)
        with self.assertRaises(ValueError):
            self.assess(request=req, images=req.images, outstanding=self.pending)

    def test_remote_stable_requires_accepted_edge(self):
        req = replace(self.request, channel="stable")
        run = {**self.run_data, "path": ".github/workflows/release-stable-amd64.yml",
               "workflow_id": check.WORKFLOW_IDS["Remote", "stable"]}
        with self.assertRaises(ValueError):
            self.assess(request=req, run=run)
        self.assertEqual(self.assess(request=req, run=run, catalog=self.approved,
            accepted_edge=(req.revision, req.images))[0], "revalidate-all-publication-gates")
        edge = json.loads(json.dumps((req.revision, req.images)))
        run["path"] += "@refs/heads/main"
        self.assertEqual(self.assess(request=req, run=run, catalog=self.approved,
            accepted_edge=edge)[0], "revalidate-all-publication-gates")
        edge[1].reverse()
        with self.assertRaises(ValueError):
            self.assess(request=req, run=run, catalog=self.approved, accepted_edge=edge)

    def test_debian_channels_cannot_request_app(self):
        for channel in ("edge", "beta", "stable"):
            req = replace(self.request, consumer="News", channel=channel, images=self.request.images[:1])
            run = {**self.run_data, "repository": {"id": check.REPOSITORY_IDS["News"]},
                   "workflow_id": check.WORKFLOW_IDS["News", channel],
                   "head_repository": {"id": check.REPOSITORY_IDS["News"], "full_name": "eXPerience83/news-bulletin-playlist"},
                   "path": ".github/workflows/" + check.WORKFLOWS["News", channel]}
            args = dict(request=req, run=run, images=req.images)
            self.assertEqual(self.assess(**args)[0], "debian-owner-batch")
            self.assertEqual(self.assess(**args, catalog=self.approved)[0], "revalidate-all-publication-gates")


if __name__ == "__main__":
    main()
