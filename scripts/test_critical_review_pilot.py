#!/usr/bin/env python3
"""Exercise the synthetic review handshake without GitHub or GHCR writes."""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch


def load(filename):
    spec = importlib.util.spec_from_file_location(filename, Path(__file__).with_name(filename + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pilot = load("critical_review")
fixture = load("critical-review-pilot-fixture")
publication = load("review-publication-critical")
SHA = "c" * 40
CHILD = 250
ORIGINAL = 100
START = int(time.time())
IDENTITY = {"repository": pilot.REPO, "channel": "edge", "sha": SHA, "workflow": pilot.ORIGIN,
            "run": ORIGINAL, "attempt": 1, "digest": pilot.DIGEST, "simulation": True}


def user(actor):
    return dict(zip(("login", "id", "type"), actor))


def run(number, sha, workflow, actor, **fields):
    repo = {"full_name": pilot.REPO}
    return {"id": number, "head_sha": sha, "run_attempt": 1, "head_branch": "main",
            "event": "workflow_dispatch", "path": f".github/workflows/{workflow}",
            "repository": repo, "head_repository": repo, "actor": user(actor),
            "triggering_actor": user(actor), **fields}


class FakeAPI:
    def __init__(self, request):
        self.request_data = request
        scope = request["scope"]
        name = self.name = pilot.review_environment(scope)
        prefix = "CRITICAL pilot" if scope["simulation"] else "CRITICAL publication"
        self.original = run(scope["run"], SHA, scope["workflow"], pilot.OWNER_ACCOUNT,
                            status="in_progress", conclusion=None)
        self.child = run(CHILD, SHA, pilot.REVIEW, pilot.BOT, status="completed", conclusion="success",
                         created_at=pilot.utc(request["requested_at"]),
                         display_title=f"{prefix} / {scope['run']} / {pilot.fingerprint(request)}")
        # Get an environment includes a branch_policy marker in protection_rules.
        self.protection = {"id": 8, "name": name, "updated_at": pilot.utc(START),
                           "protection_rules": [
                               {"id": 3755, "node_id": "MDQ6R2F0ZTM3NTU=", "type": "required_reviewers",
                                "prevent_self_review": True,
                                "reviewers": [{"type": "User", "reviewer": user(pilot.OWNER_ACCOUNT)}]},
                               {"id": 3756, "node_id": "MDQ6R2F0ZTM3NTY=", "type": "branch_policy"},
                           ],
                           "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}}
        if name == pilot.PUBLICATION_ENVIRONMENT:
            self.protection["can_admins_bypass"] = False
        self.branches = {"total_count": 1, "branch_policies": [{"id": 9, "name": "main", "type": "branch"}]}
        self.history = [{"state": "approved", "user": user(pilot.OWNER_ACCOUNT), "comment": "",
                         "environments": [{"name": name, "id": 8}]}]
        self.calls = []
        self.failure = {}
        self.head = SHA

    def request(self, method, path, *, status=200, payload=None):
        self.calls.append((method, path))
        if path in self.failure:
            raise self.failure[path]
        environment_path = f"environments/{self.name}"
        if path == f"actions/workflows/{pilot.REVIEW}/dispatches":
            assert method == "POST"
            assert payload == {"ref": "main", "inputs": {
                "origin": str(self.request_data["scope"]["run"]), "request": pilot.fingerprint(self.request_data),
                "kind": "synthetic" if self.request_data["scope"]["simulation"] else "publication",
                "deadline": str(self.request_data["decision_deadline"]),
                "summary": payload["inputs"]["summary"], "summary_sha256": self.request_data["summary_sha256"]}}
            assert hashlib.sha256(payload["inputs"]["summary"].encode()).hexdigest() == self.request_data["summary_sha256"]
            return {"workflow_run_id": CHILD, "html_url": f"https://github.com/{pilot.REPO}/actions/runs/{CHILD}",
                    "run_url": f"https://api.github.com/repos/{pilot.REPO}/actions/runs/{CHILD}"}
        if path == f"actions/runs/{CHILD}/cancel":
            assert method == "POST" and status == 202
            return None
        assert method == "GET"
        paths = {f"actions/runs/{self.original['id']}": self.original, f"actions/runs/{CHILD}": self.child,
                 f"actions/runs/{CHILD}/approvals": self.history, environment_path: self.protection,
                 f"{environment_path}/deployment-branch-policies": self.branches,
                 "git/ref/heads/main": {"ref": "refs/heads/main", "object": {"sha": self.head}}}
        return deepcopy(paths[path])


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.candidate = self.root / "candidate"
        self.evidence = self.root / "evidence"
        self.summary = io.StringIO()

    def prepare(self, scenario="critical"):
        fixture.generate(self.candidate, scenario)
        with redirect_stdout(io.StringIO()):
            pilot.prepare(self.candidate, self.evidence, IDENTITY, self.summary)
        request = json.loads((self.evidence / "request.json").read_bytes())
        return request, FakeAPI(request)

    def simulate(self, api):
        with redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
            try:
                pilot.simulate(self.candidate, self.evidence, IDENTITY, self.summary, api)
            finally:
                self.writes = [line for line in output.getvalue().splitlines() if line.startswith("Simulated write:")]

    def receipt(self, request, api):
        return pilot.await_review(api, request, CHILD, pilot.environment(api))

    def test_clean_skips_api_and_receipt(self):
        self.prepare("clean")
        self.simulate(lambda: self.fail("clean candidate contacted GitHub"))
        self.assertEqual(len(self.writes), 4)
        self.assertFalse((self.evidence / "receipt.json").exists())

    def test_valid_decision_and_recheck_before_each_write(self):
        request, api = self.prepare()
        for value in ("CVE-SYNTHETIC-1", "CVE-SYNTHETIC-2", "CVE-SYNTHETIC-3", "1.1",
                      "coreutils", SHA, pilot.DIGEST, pilot.BASELINE, "trivy.json"):
            self.assertIn(value, self.summary.getvalue())
        self.simulate(lambda: api)
        receipt = json.loads((self.evidence / "receipt.json").read_bytes())
        self.assertEqual(receipt["request"], request)
        self.assertEqual(receipt["decision"]["owner_id"], pilot.OWNER_ID)
        self.assertEqual(receipt["review_run"], CHILD)
        self.assertEqual(receipt["valid_until"] - receipt["observed_at"], 300)
        self.assertEqual(api.calls.count(("GET", f"actions/runs/{CHILD}/approvals")), 5)
        self.assertEqual(len(self.writes), 4)

    def test_rejection_cancelled_and_skipped(self):
        request, _ = self.prepare()
        for result in ("failure", "cancelled", "skipped", "timed_out"):
            with self.subTest(result=result):
                api = FakeAPI(request)
                api.child["conclusion"] = result
                if result == "failure":
                    api.history[0]["state"] = "rejected"
                if (self.evidence / "review-run.json").exists():
                    # Each subcase has independent local state.
                    (self.evidence / "review-run.json").unlink()
                with self.assertRaisesRegex(ValueError, "Review ended"):
                    self.simulate(lambda: api)
                self.assertEqual(self.writes, [])
                self.assertFalse((self.evidence / "receipt.json").exists())
                if result == "failure":
                    rejection = json.loads((self.evidence / "rejection.json").read_bytes())
                    self.assertEqual(rejection["decision"]["state"], "rejected")
                    self.assertNotIn("valid_until", rejection)

    def test_protection_is_required_before_dispatch(self):
        request, _ = self.prepare()
        path = f"environments/{pilot.ENVIRONMENT}"
        for modification in (
            lambda api: api.failure.update({path: ValueError("HTTP 404")}),
            lambda api: api.protection.update(protection_rules=[]),
            lambda api: api.protection["protection_rules"].pop(),
            lambda api: api.protection["protection_rules"].pop(0),
            lambda api: api.protection["protection_rules"].append({"id": 3736, "type": "wait_timer", "wait_timer": 30}),
            lambda api: api.protection["protection_rules"][1].update(type="required_reviewers"),
            lambda api: api.protection["protection_rules"][1].update(type="custom_rule"),
            lambda api: api.protection["protection_rules"][1].update(id=3755),
            lambda api: api.protection.update(can_admins_bypass=True),
            lambda api: api.protection.update(deployment_branch_policy=None),
            lambda api: api.branches["branch_policies"][0].update(type="tag"),
            lambda api: api.branches["branch_policies"][0].pop("type"),
            lambda api: api.branches["branch_policies"][0].update(name="*"),
            lambda api: api.branches["branch_policies"][0].update(name="Main"),
            lambda api: api.branches.update(total_count=2),
            lambda api: api.protection["protection_rules"][0].update(prevent_self_review=False),
            lambda api: api.protection["protection_rules"][0]["reviewers"][0]["reviewer"].update(id=9),
            lambda api: api.protection["protection_rules"][0]["reviewers"].append(
                {"type": "User", "reviewer": user(pilot.OWNER_ACCOUNT)}),
        ):
            api = FakeAPI(request)
            modification(api)
            with self.assertRaises(ValueError):
                self.simulate(lambda: api)
            self.assertEqual(self.writes, [])
            self.assertTrue(all(method == "GET" for method, _ in api.calls))

    def test_documented_environment_rules_can_arrive_in_either_order(self):
        _, api = self.prepare()
        protection = pilot.environment(api)
        self.assertEqual(protection["rule_id"], 3755)
        self.assertEqual(protection["branch_rule_id"], 3756)
        self.assertEqual(protection["branch_id"], 9)
        api.protection["protection_rules"].reverse()
        self.assertEqual(pilot.environment(api), protection)
        api.protection["protection_rules"][0]["id"] = 3757
        self.assertNotEqual(pilot.environment(api), protection)

    def test_native_approval_required(self):
        request, _ = self.prepare()
        for modification in (
            lambda api: api.history.clear(),
            lambda api: api.history.append(deepcopy(api.history[0])),
            lambda api: api.history[0].update(state="rejected"),
            lambda api: api.history[0].update(state="pending"),
            lambda api: api.history[0].update(comment="Administrative bypass"),
            lambda api: api.history[0].update(comment=None),
            lambda api: api.history[0]["user"].update(id=9),
            lambda api: api.history[0]["user"].update(type="Bot"),
            lambda api: api.history[0]["environments"][0].update(id=4),
            lambda api: api.history[0]["environments"].append({"name": "other", "id": 4}),
        ):
            api = FakeAPI(request)
            modification(api)
            with self.assertRaises(ValueError):
                self.receipt(request, api)

    def test_mismatched_review_runs_and_retry(self):
        request, _ = self.prepare()
        for change in (
            {"head_sha": "d" * 40}, {"run_attempt": 2}, {"head_branch": "other"},
            {"actor": user(pilot.OWNER_ACCOUNT)}, {"triggering_actor": user(pilot.OWNER_ACCOUNT)},
            {"created_at": pilot.utc(request["requested_at"] - 1)}, {"display_title": "stale / other request"},
            {"path": f".github/workflows/{pilot.ORIGIN}"},
            {"path": f".github/workflows/{pilot.REVIEW}@release"},
            {"path": f"other/repo/.github/workflows/{pilot.REVIEW}@main"},
            {"repository": {"full_name": "other/repo"}},
        ):
            with self.subTest(change=change):
                api = FakeAPI(request)
                api.child.update(change)
                with self.assertRaises(ValueError):
                    self.receipt(request, api)

    def test_documented_main_workflow_paths(self):
        request, api = self.prepare()
        api.original["path"] = f".github/workflows/{pilot.ORIGIN}@main"
        api.child["path"] = f"{pilot.REPO}/.github/workflows/{pilot.REVIEW}@main"
        pilot.origin_live(api, request["scope"])
        self.assertEqual(self.receipt(request, api)["review_run"], CHILD)

    def test_request_reuse_and_concurrency(self):
        request, api = self.prepare()
        receipt = self.receipt(request, api)
        for field, value in (("run", ORIGINAL + 1), ("attempt", 2), ("repository", "owner/other"),
                             ("channel", "stable"), ("sha", "d" * 40), ("digest", pilot.BASELINE),
                             ("evidence_sha256", {"trivy": "e" * 64})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                pilot.recheck(api, request, receipt, dict(request["scope"], **{field: value}), CHILD)
        with self.assertRaises(ValueError):
            pilot.recheck(api, request, receipt, request["scope"], CHILD + 1)
        other = deepcopy(request)
        other["scope"]["run"] += 1
        with self.assertRaises(ValueError):
            pilot.review_run(api, other, CHILD)
        with self.assertRaises(FileExistsError):
            pilot.write_json(self.evidence / "request.json", request)

    def test_original_cancellation_and_main_movement_invalidate_receipt(self):
        request, api = self.prepare()
        receipt = self.receipt(request, api)
        for change in ("cancelled", "main moved", "environment changed"):
            api = FakeAPI(request)
            if change == "cancelled":
                api.original.update(status="completed", conclusion="cancelled")
            elif change == "main moved":
                api.head = "d" * 40
            else:
                api.protection["id"] += 1
            with self.subTest(change=change), self.assertRaises(ValueError):
                pilot.recheck(api, request, receipt, request["scope"], CHILD)

    def test_separate_windows_and_api_delay_at_deadline(self):
        request, api = self.prepare()
        protection = pilot.environment(api)
        deadline = request["decision_deadline"]
        clock = [deadline - 31]
        api.child.update(status="waiting", conclusion=None)
        sleeps = []

        def advance(seconds):
            sleeps.append(seconds)
            clock[0] += seconds
            if len(sleeps) == 1:
                api.child.update(status="completed", conclusion="success")

        receipt = pilot.await_review(api, request, CHILD, protection, now=lambda: clock[0], sleep=advance)
        self.assertAlmostEqual(sleeps[0], 30)
        self.assertEqual(receipt["observed_at"], deadline - 1)
        self.assertGreater(receipt["valid_until"], deadline)
        with self.assertRaisesRegex(ValueError, "Promotion window expired"):
            pilot.recheck(api, request, receipt, request["scope"], CHILD, now=lambda: receipt["valid_until"])
        with self.assertRaisesRegex(ValueError, "decision window expired"):
            pilot.await_review(api, request, CHILD, protection, now=lambda: deadline)
        readings = iter([deadline - 1, deadline - 1, deadline, deadline])
        with self.assertRaisesRegex(ValueError, "decision window expired"):
            pilot.await_review(api, request, CHILD, protection, now=lambda: next(readings))

    def test_queued_title_projection_gets_one_bounded_retry(self):
        request, api = self.prepare()
        protection = pilot.environment(api)
        exact_title = api.child["display_title"]
        api.child.update(status="queued", conclusion=None, display_title=pilot.WORKFLOW_NAME)
        clock = [request["requested_at"]]
        sleeps = []

        def advance(seconds):
            self.assertNotIn(("GET", f"actions/runs/{CHILD}/approvals"), api.calls)
            clock[0] += seconds
            sleeps.append(seconds)
            api.child.update(status="completed", conclusion="success", display_title=exact_title)

        receipt = pilot.await_review(api, request, CHILD, protection, now=lambda: clock[0], sleep=advance)
        self.assertEqual(sleeps, [5])
        self.assertEqual(receipt["review_run"], CHILD)

    def test_persistent_mismatch_and_completed_mismatch_never_reach_approval(self):
        request, api = self.prepare()
        protection = pilot.environment(api)
        api.child.update(status="queued", conclusion=None, display_title="Wrong request")
        with self.assertRaisesRegex(ValueError, "title does not match"):
            pilot.await_review(api, request, CHILD, protection, sleep=self.fail)
        api.child["display_title"] = pilot.WORKFLOW_NAME
        clock = [request["requested_at"]]
        sleeps = []

        def advance(seconds):
            clock[0] += seconds
            sleeps.append(seconds)

        with self.assertRaisesRegex(ValueError, "title does not match"):
            pilot.await_review(api, request, CHILD, protection, now=lambda: clock[0], sleep=advance)
        self.assertEqual(sleeps, [5])
        api.child.update(status="completed", conclusion="success")
        with self.assertRaisesRegex(ValueError, "title does not match"):
            pilot.await_review(api, request, CHILD, protection, sleep=self.fail)
        self.assertNotIn(("GET", f"actions/runs/{CHILD}/approvals"), api.calls)

    def test_title_retry_preserves_identity_and_decision_deadline(self):
        request, api = self.prepare()
        protection = pilot.environment(api)
        api.child.update(status="queued", conclusion=None, display_title=pilot.WORKFLOW_NAME)
        actor = api.child["actor"]
        api.child["actor"] = dict(actor, id=1)
        with self.assertRaisesRegex(ValueError, "identity or actor changed"):
            pilot.await_review(api, request, CHILD, protection, sleep=self.fail)
        api.child["actor"] = actor
        creation = api.child["created_at"]
        api.child["created_at"] = pilot.utc(request["requested_at"] - 1)
        with self.assertRaisesRegex(ValueError, "created outside"):
            pilot.await_review(api, request, CHILD, protection, sleep=self.fail)
        api.child["created_at"] = creation
        clock = [request["decision_deadline"] - 2]
        sleeps = []

        def advance(seconds):
            sleeps.append(seconds)
            clock[0] = request["decision_deadline"]

        with self.assertRaisesRegex(ValueError, "decision window expired"):
            pilot.await_review(api, request, CHILD, protection, now=lambda: clock[0], sleep=advance)
        self.assertAlmostEqual(sum(sleeps), 2, places=2)
        self.assertTrue(all(seconds <= 2 for seconds in sleeps))
        self.assertNotIn(("GET", f"actions/runs/{CHILD}/approvals"), api.calls)

    def test_pending_expiration_and_cleanup_exact_run_only(self):
        request, api = self.prepare()
        protection = pilot.environment(api)
        api.child.update(status="waiting", conclusion=None)
        with self.assertRaisesRegex(ValueError, "decision window expired"):
            pilot.await_review(api, request, CHILD, protection,
                               now=lambda: request["decision_deadline"], sleep=self.fail)
        pilot.cleanup(api, request, CHILD)
        self.assertIn(("POST", f"actions/runs/{CHILD}/cancel"), api.calls)
        api.calls.clear()
        api.child["run_attempt"] = 2
        with redirect_stderr(io.StringIO()):
            pilot.cleanup(api, request, CHILD)
        self.assertNotIn(("POST", f"actions/runs/{CHILD}/cancel"), api.calls)

    def test_candidate_changed_before_and_during_writes(self):
        _, api = self.prepare()
        report = self.candidate / "trivy.json"
        original = report.read_bytes()
        report.write_bytes(original + b"\n")
        with self.assertRaisesRegex(ValueError, "Candidate changed"):
            self.simulate(lambda: self.fail("candidate change contacted GitHub"))
        self.assertEqual(self.writes, [])
        report.write_bytes(original)
        check = pilot.recheck

        def check_then_change(*args, **kwargs):
            check(*args, **kwargs)
            report.write_bytes(original + b"\n")

        with patch.object(pilot, "recheck", side_effect=check_then_change):
            with self.assertRaisesRegex(ValueError, "candidate or request changed"):
                self.simulate(lambda: api)
        self.assertEqual(len(self.writes), 1)

    def test_independent_gates_and_incomplete_scan_block_clean_and_critical(self):
        for scenario in ("clean", "critical"):
            directory = self.root / scenario
            fixture.generate(directory, scenario)
            for name in pilot.CHECKS:
                with self.subTest(scenario=scenario, gate=name):
                    file = directory / f"{name}.json"
                    original = file.read_bytes()
                    data = json.loads(original)
                    data["status"] = "incomplete"
                    file.write_text(json.dumps(data))
                    with self.assertRaisesRegex(ValueError, f"Synthetic {name} gate failed"):
                        pilot.candidate(directory, IDENTITY)
                    file.write_bytes(original)
            file = directory / "trivy.json"
            data = json.loads(file.read_bytes())
            data["Results"] = data["Results"][:1]
            file.write_text(json.dumps(data))
            with redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "incomplete Trivy scan"):
                pilot.candidate(directory, IDENTITY)

    def test_http_errors_rate_limits_and_incomplete_api(self):
        for status in (403, 404, 429, 500, 503):
            with self.subTest(status=status), patch.object(pilot.http.client, "HTTPSConnection") as factory:
                connection = factory.return_value
                response = connection.getresponse.return_value
                response.status = status
                with self.assertRaisesRegex(ValueError, str(status)):
                    pilot.API("synthetic-token").request("GET", "actions/runs/10")
                connection.close.assert_called_once()
        with patch.object(pilot.http.client, "HTTPSConnection") as factory:
            response = factory.return_value.getresponse.return_value
            response.status = 200
            response.getheader.return_value = None
            response.read.return_value = b"x" * (pilot.MAX_RESPONSE + 1)
            with self.assertRaisesRegex(ValueError, "Oversized"):
                pilot.API("synthetic-token").request("GET", "actions/runs/10")
            response.getheader.return_value = "next page"
            with self.assertRaisesRegex(ValueError, "paginated"):
                pilot.API("synthetic-token").request("GET", "actions/runs/10")

    def test_failed_approval_read_prevents_every_write(self):
        _, api = self.prepare()
        api.failure[f"actions/runs/{CHILD}/approvals"] = TimeoutError("synthetic timeout")
        with self.assertRaises(TimeoutError):
            self.simulate(lambda: api)
        self.assertEqual(self.writes, [])

    def test_changed_summary_never_dispatches(self):
        _, api = self.prepare()
        file = self.evidence / "review.md"
        file.write_bytes(file.read_bytes() + b"Changed")
        with self.assertRaisesRegex(ValueError, "Review summary changed"):
            self.simulate(lambda: api)
        self.assertTrue(all(method == "GET" for method, _ in api.calls))
        self.assertEqual(self.writes, [])

    def test_missing_dispatch_identity_is_rejected_without_discovery(self):
        request, _ = self.prepare()
        api = Mock()
        api.request.return_value = {"workflow_run_id": CHILD, "html_url": "https://github.com/wrong/repo"}
        with self.assertRaisesRegex(ValueError, "exact review run"):
            pilot.dispatch(api, request, (self.evidence / "review.md").read_text())
        api.request.assert_called_once()

    def test_legacy_dispatch_without_run_details_is_rejected(self):
        request, _ = self.prepare()
        with patch.object(pilot.http.client, "HTTPSConnection") as factory:
            connection = factory.return_value
            connection.getresponse.return_value.status = 204
            with self.assertRaisesRegex(ValueError, "HTTP 204"):
                pilot.dispatch(pilot.API("synthetic-token"), request, (self.evidence / "review.md").read_text())
            connection.request.assert_called_once()
            self.assertEqual(connection.request.call_args.kwargs["headers"]["X-GitHub-Api-Version"], "2026-03-10")


class PublicationReviewTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name)
        self.evidence = self.directory / "decision"
        self.identity = dict(IDENTITY, simulation=False, workflow=pilot.PUBLICATION_WORKFLOWS["edge"])

    def reports(self, scenario):
        local = self.directory / "fixture"
        fixture.generate(local, scenario)
        for name in publication.EVIDENCE_FILES:
            data = (local / "trivy.json").read_bytes() if name.startswith("trivy-") else b'{"status":"matched"}'
            (self.directory / name).write_bytes(data)

    def test_scoped_publication_receipt_and_recheck(self):
        self.reports("critical")
        sessions = []

        def api():
            request = json.loads((self.evidence / "request.json").read_bytes())
            sessions.append(FakeAPI(request))
            return sessions[-1]

        with redirect_stdout(io.StringIO()):
            publication.gate(self.directory, self.evidence, self.identity, "26.04", io.StringIO(), api)
            publication.recheck(self.directory, self.evidence, self.identity, "26.04", sessions[0])
            self.assertEqual(len([p for m, p in sessions[0].calls if m == "POST"]), 1)
            stable = dict(self.identity, channel="stable", workflow=pilot.PUBLICATION_WORKFLOWS["stable"])
            with self.assertRaisesRegex(ValueError, "candidate or its evidence changed"):
                publication.recheck(self.directory, self.evidence, stable, "26.04", sessions[0])
            sbom = self.directory / "sbom-publish-remote-dev.spdx.json"
            sbom.write_bytes(sbom.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "candidate or its evidence changed"):
                publication.recheck(self.directory, self.evidence, self.identity, "26.04", sessions[0])

    def test_operational_probe_cannot_authorize_image_publication(self):
        self.reports("critical")
        scope = dict(self.identity, channel="operational-probe", workflow=pilot.OPERATIONAL_PROBE,
                     digest=pilot.DIGEST)
        self.assertEqual(pilot.review_environment(scope), pilot.PUBLICATION_ENVIRONMENT)
        self.assertNotIn(scope["channel"], pilot.PUBLICATION_WORKFLOWS)
        self.evidence.mkdir()
        request = {"scope": scope, "requested_at": START, "decision_deadline": START + pilot.DECISION_SECONDS}
        pilot.write_json(self.evidence / "request.json", request)
        api = FakeAPI(request)

        for channel, workflow in pilot.PUBLICATION_WORKFLOWS.items():
            with self.subTest(channel=channel):
                identity = dict(self.identity, channel=channel, workflow=workflow, digest=pilot.DIGEST)
                with self.assertRaisesRegex(ValueError, "candidate or its evidence changed"):
                    publication.recheck(self.directory, self.evidence, identity, "26.04", api)
                with self.assertRaisesRegex(ValueError, "Invalid operational probe scope"):
                    pilot.review_environment(dict(scope, workflow=workflow))
        self.assertEqual(api.calls, [])

    def test_clean_skips_review_and_source_errors_block(self):
        self.reports("clean")
        publication.gate(self.directory, self.evidence, self.identity, "26.04", io.StringIO(),
                         lambda: self.fail("clean candidate requested a review"))
        request = json.loads((self.evidence / "request.json").read_bytes())
        api = FakeAPI(request)
        publication.recheck(self.directory, self.evidence, self.identity, "26.04", api)
        (self.directory / "ubuntu-source-archive-comparison.json").write_text('{"status":"failed"}')
        with self.assertRaisesRegex(ValueError, "Source archive verification"):
            publication.recheck(self.directory, self.evidence, self.identity, "26.04", api)
        self.assertFalse(any(path.endswith("/approvals") for _, path in api.calls))

    def test_publication_requires_explicit_bypass_setting(self):
        api = FakeAPI({"scope": self.identity, "requested_at": START})
        api.protection.pop("can_admins_bypass")
        with self.assertRaisesRegex(ValueError, "bypass is enabled or unverified"):
            pilot.environment(api, pilot.PUBLICATION_ENVIRONMENT)


if __name__ == "__main__":
    unittest.main()
