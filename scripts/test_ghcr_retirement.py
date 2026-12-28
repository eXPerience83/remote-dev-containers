"""Synthetic tests only: no registry, subprocess, or real deletion."""
import copy
import subprocess
import unittest
from unittest.mock import Mock, patch

import ghcr_retirement as retirement


def digest(n):
    return f"sha256:{n:064x}"


def image():
    return {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
            "config": {"digest": digest(99)}, "layers": []}


def index(*children):
    return {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json",
            "manifests": [{"digest": child} for child in children]}


class RetirementTests(unittest.TestCase):
    def setUp(self):
        self.revision = "a" * 40
        self.ids = retirement.BATCH_IDS
        self.child = digest(40)
        self.pins = {digest(10)}
        self.identities = {vid: (digest(i), f"candidate-pr-{i}",
                                 (self.child,) if i == 3 else ())
                           for i, vid in enumerate(self.ids, 1)}
        self.records = {d: (vid, (tag,)) for vid, (d, tag, _) in self.identities.items()}
        self.records[digest(10)] = (10, tuple(sorted(retirement.CHANNELS)))
        self.records[self.child] = (40, ())
        self.records[digest(50)] = (50, ("other",))
        self.snapshots = {"remote-dev": self.records, "remote-dev-base": {digest(60): (60, ("base",))}}
        self.summary = {"historical_review": {
            **{str(vid): {"reason": "identity-and-manifest-match"} for vid in self.ids},
            "1555723498": {"reason": "retired-identity-not-in-active-inventory"}},
            "runtime_reference_review": {"complete_observed_graph": True, "inventory_unchanged": True,
                "unverified": 0, "protected_pins_not_listed": 0,
                "historical_roots": {str(vid): {"protected_pin": False, "incoming_manifest_count": 0,
                    "referrers": "api-and-fallback-unavailable"} for vid in self.ids}}}
        self.documents = {digest(1): image(), digest(2): image(), digest(3): index(self.child)}
        self.live = copy.deepcopy(self.snapshots)
        self.request = Mock(side_effect=self.fake_request)
        self.inspect = Mock(return_value=(set(), set()))
        self.quiet = Mock()
        self.referrers = Mock(return_value="api-and-fallback-unavailable")
        self.registry_absent = Mock(return_value=True)

    def plan(self):
        return retirement.prepare_plan(self.snapshots, self.summary, self.identities,
                                       self.pins, self.revision, self.documents.__getitem__)

    def fake_request(self, method, version_id):
        if method == "DELETE":
            d = self.identities[version_id][0]
            del self.live["remote-dev"][d]
            return 204
        return 404

    def apply(self, approved=None):
        plan, roots = self.plan()
        retirement.apply_plan(plan, approved if approved is not None else plan["approval_sha256"],
                              self.snapshots, roots, lambda: copy.deepcopy(self.live),
                              self.quiet, self.referrers, self.inspect, self.request,
                              self.registry_absent)

    def test_unreadable_retained_child_stops_retirement(self):
        def inspect(digest_id):
            if digest_id == self.child:
                raise ValueError("manifest missing")
            return {self.child}, {self.child}

        with self.assertRaisesRegex(ValueError, "protected manifest closure unavailable"):
            retirement.verify_protected({digest(50)}, inspect)

    def test_preview_is_stable_and_root_only(self):
        plan, roots = self.plan()
        self.assertEqual(plan, self.plan()[0])
        self.assertEqual(tuple(x["id"] for x in plan["batch"]), self.ids)
        self.assertIn(self.child, roots)
        self.assertNotIn(self.child, {x["digest"] for x in plan["batch"]})
        self.assertEqual(plan["package"], "remote-dev")
        self.request.assert_not_called()
        self.snapshots["remote-dev-base"][digest(61)] = (61, ())
        self.assertNotEqual(plan["approval_sha256"], self.plan()[0]["approval_sha256"])

    def test_review_incomplete_or_drift_fails_closed(self):
        for field, value in (("complete_observed_graph", False), ("inventory_unchanged", False),
                             ("unverified", 1), ("protected_pins_not_listed", 1)):
            with self.subTest(field=field):
                evidence = self.summary["runtime_reference_review"]
                original = evidence[field]
                evidence[field] = value
                with self.assertRaisesRegex(ValueError, "evidence incomplete"):
                    self.plan()
                evidence[field] = original

    def test_incoming_reference_or_referrer_blocks(self):
        item = self.summary["runtime_reference_review"]["historical_roots"][str(self.ids[0])]
        for field, value in (("incoming_manifest_count", 1), ("protected_pin", True),
                             ("referrers", "api-unavailable"), ("referrers", "present")):
            with self.subTest(field=field, value=value):
                original = item[field]
                item[field] = value
                with self.assertRaisesRegex(ValueError, "not eligible"):
                    self.plan()
                item[field] = original

    def test_candidate_with_added_tag_blocks(self):
        self.records[digest(1)] = (self.ids[0], ("candidate-pr-1", "another"))
        with self.assertRaisesRegex(ValueError, "not eligible"):
            self.plan()

    def test_unknown_or_missing_child_and_attachment_block(self):
        saved = self.records.pop(self.child)
        with self.assertRaisesRegex(ValueError, "unlisted children"):
            self.plan()
        self.records[self.child] = saved
        self.documents[digest(3)] = index(digest(41))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.plan()
        self.documents[digest(3)] = index(self.child)
        self.documents[digest(3)]["subject"] = {"digest": digest(50)}
        with self.assertRaisesRegex(ValueError, "attachment"):
            self.plan()

    def test_missing_pin_or_channel_blocks(self):
        self.pins.add(digest(71))
        with self.assertRaisesRegex(ValueError, "preserved pin missing"):
            self.plan()
        self.pins.remove(digest(71))
        self.records[digest(10)] = (10, ("stable",))
        with self.assertRaisesRegex(ValueError, "protected channel missing"):
            self.plan()

    def test_exact_hash_and_inventory_required_before_delete(self):
        with self.assertRaisesRegex(ValueError, "hash differs"):
            self.apply("0" * 64)
        self.request.assert_not_called()
        self.live["remote-dev-base"][digest(61)] = (61, ())
        with self.assertRaisesRegex(ValueError, "inventory changed"):
            self.apply()
        self.request.assert_not_called()

    def test_referrer_change_blocks_before_delete(self):
        self.referrers.return_value = "present"
        with self.assertRaisesRegex(ValueError, "referrer evidence changed"):
            self.apply()
        self.request.assert_not_called()

    def test_sequential_delete_and_readback_keeps_every_other_record(self):
        self.apply()
        self.assertEqual([x.args for x in self.request.call_args_list],
                         [(m, vid) for vid in self.ids for m in ("DELETE", "GET")])
        expected = copy.deepcopy(self.snapshots)
        for d, _tag, _children in self.identities.values():
            del expected["remote-dev"][d]
        self.assertEqual(self.live, expected)
        self.assertIn(self.child, self.live["remote-dev"])

    def test_delete_error_stops_without_retry(self):
        self.request.side_effect = ValueError("package request rejected (403)")
        with self.assertRaisesRegex(ValueError, "403"):
            self.apply()
        self.request.assert_called_once_with("DELETE", self.ids[0])

    def test_readback_or_collateral_change_stops_remaining_deletes(self):
        self.registry_absent.return_value = False
        with self.assertRaisesRegex(ValueError, "still accessible"):
            self.apply()
        self.assertEqual([x.args for x in self.request.call_args_list],
                         [("DELETE", self.ids[0]), ("GET", self.ids[0])])
        self.live = copy.deepcopy(self.snapshots)
        self.registry_absent.return_value = True
        self.request.reset_mock()
        def collateral(method, version_id):
            result = self.fake_request(method, version_id)
            if method == "DELETE":
                del self.live["remote-dev"][self.child]
            return result
        self.request.side_effect = collateral
        with self.assertRaisesRegex(ValueError, "inventory changed"):
            self.apply()
        self.assertEqual([x.args for x in self.request.call_args_list],
                         [("DELETE", self.ids[0]), ("GET", self.ids[0])])

    def test_window_rejects_reenabled_or_misidentified_publisher(self):
        def read(argv, *_):
            files = {318911668: "publish-edge-amd64.yml", 436266769: "release-stable-amd64.yml",
                     318438492: "publish-amd64.yml"}
            return {"total_count": len(files), "workflows": [
                {"id": key, "path": ".github/workflows/" + name, "state": "disabled_manually"}
                for key, name in files.items()]}
        retirement.check_window(read)
        for field, value in (("state", "active"), ("path", "other.yml"), ("id", 1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                data = read([])
                data["workflows"][0][field] = value
                retirement.check_window(lambda *_: data)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            retirement.check_window(lambda *_: {**read([]), "total_count": 101})

    def test_live_ref_check_requires_both_exact_public_refs(self):
        refs = f"{retirement.MAIN_SHA}\trefs/heads/main\n{self.revision}\t{retirement.TEMP_REF}\n"
        with patch.object(retirement.subprocess, "run") as git:
            git.return_value.stdout = refs
            retirement.check_live_refs(self.revision)
            for value in (refs.splitlines()[0], refs + refs, refs.replace(self.revision, "e" * 40)):
                git.return_value.stdout = value
                with self.assertRaisesRegex(ValueError, "revision changed"):
                    retirement.check_live_refs(self.revision)

    def test_quiet_checks_main_and_active_runs(self):
        def read(argv, *_):
            if argv[-1].endswith("/git/ref/heads/main"):
                return {"ref": "refs/heads/main", "object": {"sha": retirement.MAIN_SHA}}
            if "/git/ref/heads/maintenance" in argv[-1]:
                return {"ref": retirement.TEMP_REF, "object": {"sha": self.revision}}
            runs = [{"id": 7}]
            if "status=queued" in argv[-1]:
                runs.extend({"id": key} for key in retirement.ORPHANS)
            return [{"total_count": len(runs), "workflow_runs": runs}]
        with patch.object(retirement, "check_orphans"):
            retirement.quiet(read, self.revision, 7)
        with self.assertRaisesRegex(ValueError, "unexpected queued runs"):
            with patch.object(retirement, "check_orphans"):
                retirement.quiet(read, self.revision, 8)
        def incomplete(argv, *_):
            if argv[-1].endswith("/git/ref/heads/main"):
                return read(argv)
            if "/git/ref/heads/maintenance" in argv[-1]:
                return read(argv)
            return [{"total_count": 3, "workflow_runs": [{"id": 7}, {"id": 200}]}]
        with self.assertRaisesRegex(ValueError, r"status=\w+, current=7, returned=2, unique=2, "
                                    r"totals=\[3\], observed_blocking_run_ids=\[200\]"):
            retirement.quiet(incomplete, self.revision, 7)
        with self.assertRaisesRegex(ValueError, "revision changed"):
            retirement.quiet(read, "b" * 40, 7)

    def test_owner_dispatch_confirmation_and_no_replay(self):
        clock = patch.object(retirement.time, "strftime", return_value="2026-12-28T12:00:00Z")
        clock.start()
        self.addCleanup(clock.stop)
        env = {"GITHUB_REPOSITORY": retirement.REPOSITORY, "GITHUB_EVENT_NAME": "workflow_dispatch",
               "GITHUB_REF": retirement.TEMP_REF, "GITHUB_ACTOR": retirement.OWNER, "GITHUB_ACTOR_ID": "16572400",
               "GHCR_TRIGGERING_ACTOR": retirement.OWNER, "GITHUB_SHA": self.revision,
               "GITHUB_RUN_ATTEMPT": "1", "GHCR_EXTERNAL_REFS_REVIEWED": "true",
               "GITHUB_WORKFLOW_SHA": self.revision,
               "GITHUB_WORKFLOW_REF": f"{retirement.REPOSITORY}/.github/workflows/ghcr-cleanup.yml@{retirement.TEMP_REF}",
               "GHCR_APPROVED_PLAN": "a" * 64}
        self.assertEqual(retirement.owner_context(env), self.revision)
        with self.assertRaisesRegex(ValueError, "preview ID"):
            retirement.owner_context(env, True)
        env["GHCR_PREVIEW_RUN"] = "7"
        self.assertEqual(retirement.owner_context(env, True), self.revision)
        for field in ("GHCR_EXTERNAL_REFS_REVIEWED", "GHCR_APPROVED_PLAN", "GHCR_PREVIEW_RUN"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                retirement.owner_context({**env, field: ""}, True)
        for field, value in (("GITHUB_WORKFLOW_SHA", "b" * 40), ("GITHUB_WORKFLOW_REF", "other"),
                             ("GHCR_TRIGGERING_ACTOR", "other"), ("GITHUB_RUN_ATTEMPT", "2"),
                             ("GITHUB_ACTOR_ID", "1"), ("GITHUB_ACTOR", "other"),
                             ("GITHUB_REF", "refs/heads/other")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                retirement.owner_context({**env, field: value})

    def test_scoped_temp_exception(self):
        data = {}
        actor = {"login": retirement.OWNER, "id": 16572400}
        repo = {"full_name": retirement.REPOSITORY, "id": 1309214441}
        for number, (workflow, path, event, branch, head, date) in retirement.ORPHANS.items():
            key = f"repos/{retirement.REPOSITORY}/actions/runs/{number}"
            data[key] = dict(id=number, workflow_id=workflow, path=path, event=event,
                             head_branch=branch, head_sha=head, repository=repo, head_repository=repo,
                             actor=actor, triggering_actor=actor, run_attempt=1, status="queued",
                             conclusion=None, created_at=date, updated_at=date)
            data[key + "/jobs"] = {"total_count": 0, "jobs": []}
        for number, name in [(322975594, "publish-pr-candidate-amd64.yml"),
                             (364977780, "publish-pr-candidate-worker-amd64.yml")]:
            data[f"repos/{retirement.REPOSITORY}/actions/workflows/{number}"] = {
                "id": number, "state": "deleted", "path": ".github/workflows/" + name}
        with patch.object(retirement.time, "strftime", return_value="2026-12-28T08:00:00Z"):
            retirement.check_orphans(lambda argv, *_: data[argv[-1]])
            completed = {**data, key: {**data[key], "status": "completed", "conclusion": "cancelled"}}
            retirement.check_orphans(lambda argv, *_: completed[argv[-1]], {47900148398})
            with self.assertRaises(ValueError):
                retirement.check_orphans(lambda argv, *_: data[argv[-1]], {47900148398})
            for entry, field, value in [(key, "run_attempt", 2), (key, "head_sha", "a" * 40),
                                        (key, "status", "in_progress"), (key, "actor", {"id": 1}),
                                        (key + "/jobs", "jobs", [{}]),
                                        (f"repos/{retirement.REPOSITORY}/actions/workflows/364977780", "state", "active")]:
                altered = {**data, entry: {**data[entry], field: value}}
                with self.subTest(field=field), self.assertRaises(ValueError):
                    retirement.check_orphans(lambda argv, *_: altered[argv[-1]])
        with patch.object(retirement.time, "strftime", return_value=retirement.EXPIRES):
            with self.assertRaisesRegex(ValueError, "expired"):
                retirement.check_orphans(lambda argv, *_: data[argv[-1]])

    def test_completed_batch_preview_cannot_issue_new_approval(self):
        for vid, (d, _tag, _children) in self.identities.items():
            del self.snapshots["remote-dev"][d]
            self.summary["historical_review"][str(vid)]["reason"] = "not-in-active-inventory"
        with patch.object(retirement, "owner_context", return_value=self.revision), \
             patch.dict(retirement.os.environ, {"GITHUB_RUN_ID": "7", "GITHUB_RUN_ATTEMPT": "1"}), \
             patch.object(retirement.graph, "pull_token") as token, \
             patch.object(retirement, "api_status") as request:
            retirement.retire(self.snapshots, self.summary, self.identities, self.pins,
                              Mock(), lambda: copy.deepcopy(self.snapshots))
        token.assert_not_called()
        request.assert_not_called()

    def test_receipt_excludes_private_base_records(self):
        plan, _ = self.plan()
        receipt = retirement.receipt(self.snapshots, plan)
        self.assertEqual(receipt["runtime"], retirement.normalize(self.snapshots)["remote-dev"])
        self.assertNotIn(digest(60), str(receipt))
        self.assertNotIn("remote-dev-base", receipt)
        self.assertEqual(len(receipt["base_sha256"]), 64)
        self.snapshots["remote-dev-base"][digest(61)] = (61, ())
        self.assertNotEqual(receipt["base_sha256"],
                            retirement.receipt(self.snapshots, plan)["base_sha256"])

    def test_preview_requires_successful_matching_owner_run(self):
        approved = "a" * 64
        metadata = {"id": 7, "event": "workflow_dispatch", "head_branch": retirement.TEMP_REF.removeprefix("refs/heads/"),
                    "workflow_id": 454747644, "repository": {"full_name": retirement.REPOSITORY},
                    "head_repository": {"full_name": retirement.REPOSITORY},
                    "head_sha": self.revision, "path": ".github/workflows/ghcr-cleanup.yml",
                    "status": "completed", "conclusion": "success", "run_attempt": 1,
                    "actor": {"login": retirement.OWNER, "id": 16572400},
                    "triggering_actor": {"login": retirement.OWNER, "id": 16572400}}
        jobs = {"total_count": 1, "jobs": [{"name": "package-access", "conclusion": "success",
                "steps": [{"name": "Full read-only retirement preview", "conclusion": "success"}]}]}
        read = Mock(side_effect=lambda argv, *_: jobs if argv[-1].endswith("/jobs") else read.return_value,
                    return_value=metadata)
        with patch.object(retirement.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess(
                [], 0, "package-access\tFull read-only retirement preview\t2026-12-18T10:00:00Z GHCR_PREVIEW_APPROVAL=" + approved, "")
            retirement.verify_preview(read, self.revision, approved, "7", "8")
            with self.assertRaisesRegex(ValueError, "receipt mismatch"):
                retirement.verify_preview(read, self.revision, approved, "7", "8", lifecycle=True)
            run.return_value = subprocess.CompletedProcess(
                [], 0, "package-access\tFull read-only retirement preview\t2026-12-18T10:00:00Z GHCR_LIFECYCLE_PLAN_SHA256=" + approved, "")
            retirement.verify_preview(read, self.revision, approved, "7", "8", lifecycle=True)
            run.return_value = subprocess.CompletedProcess(
                [], 0, "package-access\tUNKNOWN STEP\t2026-12-18T10:00:00Z GHCR_PREVIEW_APPROVAL=" + approved, "")
            retirement.verify_preview(read, self.revision, approved, "7", "8")
            for field, value in (("conclusion", "failure"), ("head_sha", "b" * 40),
                                 ("head_branch", "main"), ("workflow_id", 9),
                                 ("repository", {}), ("head_repository", {}),
                                 ("run_attempt", 2), ("event", "push"),
                                 ("actor", {"login": "other"}), ("path", "other.yml")):
                read.return_value = {**metadata, field: value}
                with self.subTest(field=field), self.assertRaises(ValueError):
                    retirement.verify_preview(read, self.revision, approved, "7", "8")
            read.return_value = metadata
            with self.assertRaises(ValueError):
                retirement.verify_preview(read, self.revision, approved, "7", "7")
            jobs["jobs"][0]["steps"][0]["conclusion"] = "skipped"
            with self.assertRaisesRegex(ValueError, "full preview step required"):
                retirement.verify_preview(read, self.revision, approved, "7", "8")
            jobs["jobs"][0]["steps"][0]["conclusion"] = "success"
            run.return_value = subprocess.CompletedProcess([], 0,
                "package-access\tValidate explicit retirement selection\t2026-12-18T10:00:00Z GHCR_PREVIEW_APPROVAL=" + approved, "")
            with self.assertRaisesRegex(ValueError, "receipt mismatch"):
                retirement.verify_preview(read, self.revision, approved, "7", "8")
            run.return_value = subprocess.CompletedProcess([], 0,
                "package-access\tUNKNOWN STEP\t2026-12-18T10:00:00Z GHCR_PREVIEW_APPROVAL=" + approved + "\n" +
                "package-access\tFull read-only retirement preview\t2026-12-18T10:00:00Z GHCR_PREVIEW_APPROVAL=" + approved, "")
            with self.assertRaisesRegex(ValueError, "receipt mismatch"):
                retirement.verify_preview(read, self.revision, approved, "7", "8")
            run.return_value = subprocess.CompletedProcess([], 0, "missing receipt", "")
            with self.assertRaisesRegex(ValueError, "receipt mismatch"):
                retirement.verify_preview(read, self.revision, approved, "7", "8")

    def test_rerun_preview_cannot_issue_approval(self):
        with patch.object(retirement, "owner_context", return_value=self.revision), \
             patch.dict(retirement.os.environ, {"GITHUB_RUN_ID": "7", "GITHUB_RUN_ATTEMPT": "2"}), \
             patch.object(retirement.graph, "pull_token") as token:
            with self.assertRaisesRegex(ValueError, "new preview dispatch"):
                retirement.retire(self.snapshots, self.summary, self.identities, self.pins,
                                  Mock(), Mock())
        token.assert_not_called()

    def test_rest_endpoint_and_status_fail_closed(self):
        with patch.object(retirement.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b"HTTP/2.0 204 No Content\r\n\r\n", b"")
            self.assertEqual(retirement.api_status("DELETE", self.ids[0]), 204)
            self.assertEqual(run.call_args.args[0][-1],
                             f"users/eXPerience83/packages/container/remote-dev/versions/{self.ids[0]}")
            run.return_value = subprocess.CompletedProcess([], 1, b"HTTP/2.0 404 Not Found\r\n\r\n", b"")
            self.assertEqual(retirement.api_status("GET", self.ids[0]), 404)
            run.return_value = subprocess.CompletedProcess([], 1, b"HTTP/2.0 403 Forbidden\r\n\r\n", b"")
            with self.assertRaisesRegex(ValueError, "403"):
                retirement.api_status("DELETE", self.ids[0])
            run.side_effect = subprocess.TimeoutExpired("gh", 60)
            with self.assertRaisesRegex(ValueError, "outcome unknown"):
                retirement.api_status("DELETE", self.ids[0])
            count = run.call_count
            with self.assertRaisesRegex(ValueError, "unapproved package operation"):
                retirement.api_status("DELETE", 123)
            self.assertEqual(run.call_count, count)


if __name__ == "__main__":
    unittest.main()
