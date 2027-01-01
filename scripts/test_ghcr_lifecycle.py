#!/usr/bin/env python3
"""Unit tests for GHCR lifecycle retention classifier and safety guards."""

from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import ghcr_lifecycle as lc
import ghcr_retirement as retirement

_SPEC = importlib.util.spec_from_file_location("ghcr_cleanup_plan", SCRIPTS / "ghcr-cleanup-plan.py")
planner = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(planner)

NOW = datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc)


def digest(tag):
    import hashlib
    return "sha256:" + hashlib.sha256(tag.encode()).hexdigest()


def img_manifest(layers, base_digest=None):
    doc = {
        "schemaVersion": 2,
        "mediaType": "application/vnd.oci.image.manifest.v1+json",
        "config": {"digest": digest("cfg:" + ":".join(layers))},
        "layers": [{"digest": l} for l in layers],
    }
    if base_digest:
        doc["annotations"] = {"org.opencontainers.image.base.digest": base_digest}
    return doc


def idx_manifest(children, extra_annotations=None):
    manifests = [{"digest": c} for c in children]
    doc = {
        "schemaVersion": 2,
        "mediaType": "application/vnd.oci.image.index.v1+json",
        "manifests": manifests,
    }
    if extra_annotations:
        doc["annotations"] = extra_annotations
    return doc


def att_manifest(subject_digest):
    return {
        "schemaVersion": 2,
        "mediaType": "application/vnd.oci.image.manifest.v1+json",
        "subject": {"digest": subject_digest},
        "artifactType": "application/vnd.in-toto+json",
        "config": {"digest": digest("att-cfg:" + subject_digest)},
        "layers": [{"digest": digest("att-layer:" + subject_digest)}],
    }


def make_rec(vid, d, tags, created="2026-01-01T00:00:00Z"):
    return {
        "version_id": vid,
        "digest": d,
        "tags": tuple(sorted(tags)),
        "created_at": created,
        "updated_at": created,
    }


def by_digest(plan, pkg):
    out = {}
    for bucket in ("candidates", "protected", "hold"):
        for row in plan[bucket]:
            if row["package"] == pkg:
                out[row["digest"]] = row
    return out


class GhcrLifecycleTests(unittest.TestCase):
    def test_missing_fixed_pin_stops_planning_before_registry_inspection(self):
        records = [[{"id": 1, "name": digest("other"), "metadata": {"container": {"tags": []}}}]]
        with mock.patch.object(planner, "fetch_releases") as releases:
            with self.assertRaisesRegex(ValueError, "recorded Runtime pin missing"):
                planner.run_lifecycle_plan({pkg: records for pkg in planner.PACKAGES})
            releases.assert_not_called()

    def test_truncated_edge_history_is_not_a_published_channel(self):
        with mock.patch.object(planner, "read_json", return_value=[{"total_count": 1, "workflow_runs": []}]):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                planner.fetch_edge_runs()

    def test_weekly_history_rejects_active_promotions(self):
        for path in ("publish-edge-amd64.yml", "publish-beta-amd64.yml", "release-stable-amd64.yml"):
            for status in ("queued", "in_progress"):
                run = dict(id=1, status=status, head_branch="main", path=f".github/workflows/{path}",
                           head_sha="a"*40, created_at="2026-12-01T00:00:00Z")
                with mock.patch.object(planner, "read_json",
                                       return_value=[{"total_count": 1, "workflow_runs": [run]}]) as read:
                    with self.assertRaisesRegex(ValueError, "active"):
                        planner.fetch_publisher_runs(path)
                    self.assertNotIn("status=completed", read.call_args.args[0][-1])

    def test_explicit_pin_must_still_exist_before_registry_inspection(self):
        records = [[{"id": 1, "name": digest("other"), "metadata": {"container": {"tags": []}}}]]
        with (mock.patch.object(planner, "extra_pins", return_value={"remote-dev": {digest("pin")},
                                                                     "remote-dev-base": set()}),
              mock.patch.object(planner, "fetch_releases") as releases):
            with self.assertRaisesRegex(ValueError, "extra pin missing"):
                planner.run_lifecycle_plan({pkg: records for pkg in planner.PACKAGES}, simulation=True)
            releases.assert_not_called()

    def test_weekly_preserves_interrupted_promotions_until_reconciled(self):
        runs = [dict(id=i, head_sha=sha*40, conclusion=state, created_at=f"2026-12-0{i}T00:00:00Z")
                for i, (sha, state) in enumerate((("a", "success"), ("a", "failure"), ("b", "success")), 1)]
        tags = {"sha-" + sha*40: digest(sha) for sha in "ab"}
        self.assertEqual(planner.interrupted_edge_targets(runs, tags), {digest("a")})
        runs.append(dict(runs[0], id=4, created_at="2026-12-04T00:00:00Z"))
        self.assertEqual(planner.interrupted_edge_targets(runs, tags), set())

    def test_weekly_distinguishes_rebuilds_and_rejects_an_unverified_promotion(self):
        release = importlib.import_module("stable-release-policy")
        runtime = "remote-dev"
        runs = [dict(id=i, run_attempt=1, workflow_id=release.EDGE_WORKFLOW, event="workflow_dispatch",
                     head_sha=sha*40, status="completed", conclusion="success",
                     created_at=f"2026-12-0{i}T00:00:00Z") for i, sha in enumerate("aabcc", 1)]
        runs[1]["conclusion"] = "failure"
        receipts = {run["id"]: dict(source_sha=run["head_sha"], run_id=str(run["id"]), run_attempt="1",
                                   schema=2, runtime_digest=digest(str(run["id"]))) for run in runs}
        records = {digest("stable"): make_rec(6, digest("stable"), ["v1.0.0"])}
        for i, tags in enumerate((["sha-" + "a"*40], ["sha-" + "b"*40], [], ["edge", "sha-" + "c"*40]), 2):
            root = digest(str(i))
            records[root] = make_rec(i, root, [*tags, "index-sha256-" + root.split(":")[1]])
        tags = {tag: d for d, record in records.items() for tag in record["tags"]}
        with mock.patch.object(release, "read_edge_receipt", side_effect=lambda run: receipts[run["id"]]):
            deliveries = planner.weekly_edge_deliveries(runs, tags)
            receipts[4]["run_attempt"] = "2"
            with self.assertRaisesRegex(ValueError, "Unresolved recent"):
                planner.weekly_edge_deliveries(runs, tags)
        docs = {d: img_manifest([digest("layer:" + d)]) for d in records}
        plan = lc.classify_lifecycle({runtime: records}, {runtime: docs}, edge_runs=runs,
            edge_deliveries=deliveries, latest_main_sha="a"*40, now=NOW, policy=lc.REMOTE_PROPOSAL,
            referrers={runtime: dict.fromkeys(records, "api-empty")})
        rows = by_digest(plan, runtime)
        self.assertEqual(rows[digest("4")]["reason"], "rollback-pin")
        self.assertEqual(rows[digest("5")]["reason"], "current-edge")
        self.assertEqual(rows[digest("2")]["status"], lc.HOLD)
        self.assertEqual(rows[digest("3")]["status"], lc.CANDIDATE)
        del records[digest("4")]
        with self.assertRaisesRegex(ValueError, "required Edge digest is absent"):
            lc.classify_lifecycle({runtime: records}, {runtime: docs}, edge_runs=runs,
                                  edge_deliveries=deliveries, now=NOW, policy=lc.REMOTE_PROPOSAL)

    def test_channel_review_keeps_distinct_edges_and_does_not_authorize_deletion(self):
        runs = [dict(head_sha=str(i)*40, status="completed", conclusion="success",
                     created_at=f"2026-12-0{i}T00:00:00Z") for i in range(1, 4)]
        records = {digest(k): make_rec(i, digest(k), tags, "2026-12-22T00:00:00Z")
                   for i, (k, tags) in enumerate((
                       ("stable", ["v1.0.0"]), ("beta", ["v1.1.0-beta.1"]), ("latest", ["latest"]),
                       ("old", ["sha-" + "1"*40, "dev"]), ("previous", ["sha-" + "2"*40]),
                       ("edge", ["sha-" + "3"*40, "edge-amd64"]), ("child", [])), 1)}
        docs = {d: img_manifest([digest("layer:" + d)]) for d in records}
        docs[digest("previous")] = idx_manifest([digest("child")])
        inventories = {pkg: records for pkg in lc.PACKAGES}
        manifests = {pkg: docs for pkg in lc.PACKAGES}
        refs = {pkg: dict.fromkeys(records, "api-and-fallback-unavailable") for pkg in lc.PACKAGES}
        args = dict(inventories=inventories, manifests=manifests, referrers=refs, edge_runs=runs, now=NOW)
        plan = lc.classify_lifecycle(**args, policy=lc.CHANNEL_REVIEW)
        self.assertEqual({row["digest"] for row in plan["candidates"]}, {digest("old")})
        self.assertEqual(len(plan["protected"]), 12)
        self.assertTrue(plan["simulation_only"])
        self.assertNotIn("plan_sha256", plan)
        self.assertFalse(plan["base_retirement_scope"])
        single = {key: {"remote-dev": val["remote-dev"]} if key in ("inventories", "manifests", "referrers")
                  else val for key, val in args.items()}
        single["edge_deliveries"] = [(run["head_sha"], digest(key))
                                     for run, key in zip(reversed(runs), ("edge", "previous", "old"))]
        self.assertFalse(lc.classify_lifecycle(**single, policy=lc.REMOTE_PROPOSAL)["candidates"])
        current = dict(records)
        alias = "index-sha256-" + digest("old").split(":")[1]
        current[digest("old")] = make_rec(4, digest("old"), ["sha-" + "1"*40, alias], "2026-12-22T00:00:00Z")
        old = lc.classify_lifecycle(**{**single, "inventories": {"remote-dev": current},
                                       "now": "2027-01-22T00:00:01Z"}, policy=lc.REMOTE_PROPOSAL)
        self.assertEqual([row["digest"] for row in old["candidates"]], [digest("old")])
        self.assertEqual(set(old["summary"]), {"remote-dev"})
        for tags in ([alias], ["sha-" + "1"*40, "index-sha256-" + "f"*64]):
            current[digest("old")] = make_rec(4, digest("old"), tags, "2026-12-22T00:00:00Z")
            partial = lc.classify_lifecycle(**{**single, "inventories": {"remote-dev": current},
                                               "now": "2027-01-22T00:00:01Z"}, policy=lc.REMOTE_PROPOSAL)
            self.assertEqual(by_digest(partial, "remote-dev")[digest("old")]["status"], lc.HOLD)
        with self.assertRaises(ValueError):
            lc.classify_lifecycle(**{**args, "edge_runs": runs[:2]}, policy=lc.CHANNEL_REVIEW)
        with self.assertRaises(ValueError):
            lc.classify_lifecycle(**args, policy=lc.CHANNEL_REVIEW, pins={digest("old")})
        incomplete = dict(records)
        incomplete[digest("previous")] = make_rec(5, digest("previous"), [])
        with self.assertRaisesRegex(ValueError, "Unresolved recent successful Edge"):
            lc.classify_lifecycle(**{**args, "inventories": {pkg: incomplete for pkg in inventories}},
                                  policy=lc.CHANNEL_REVIEW)

    def test_weekly_simulation_checks_only_unlisted_subjects_and_rejects_auth_failures(self):
        absent, present = digest("absent"), digest("present")
        docs = {digest("a"): att_manifest(absent), digest("b"): att_manifest(absent),
                digest("c"): att_manifest(present)}
        args = ("remote-dev", {present: {}}, docs, "fixture")
        with mock.patch.object(planner.graph, "get", return_value=(404, {}, b"")) as lookup:
            self.assertEqual(planner.confirmed_missing_subjects(*args), {absent})
            lookup.assert_called_once_with("/v2/experience83/remote-dev/manifests/" + absent,
                                           "fixture", planner.graph.ACCEPT, repo="experience83/remote-dev")
        with mock.patch.object(planner.graph, "get", side_effect=ValueError("registry HTTP 503")):
            self.assertEqual(planner.confirmed_missing_subjects(*args), set())
        with mock.patch.object(planner.graph, "get", side_effect=ValueError("registry auth HTTP 403")):
            with self.assertRaisesRegex(ValueError, "403"):
                planner.confirmed_missing_subjects(*args)

    def test_weekly_simulation_cannot_issue_approval_or_use_a_changed_inventory(self):
        revision = "f" * 40
        runtime = "remote-dev"
        pin = digest("pin")
        runs = [dict(id=i, head_sha=str(i)*40, status="completed", conclusion="success",
                     created_at=f"2026-12-0{i}T00:00:00Z") for i in (1, 2)]
        pages = {runtime: [[{"id": i, "name": digest(str(i)), "metadata": {"container": {"tags": tags}},
                             "created_at": "2026-01-01T00:00:00Z"} for i, tags in enumerate(
            (["stable", "v1.0.0"], ["sha-" + "1"*40], ["edge", "sha-" + "2"*40]), 1)]]}
        args = ["ghcr-cleanup-plan.py", "--runtime-reference-review", "--weekly-simulation",
                "--evidence-revision", revision]
        with (mock.patch.object(planner, "PRESERVED_RUNTIME_PINS", {pin}),
              mock.patch.object(planner, "inventory", side_effect=lambda pkg: pages[pkg]) as inventory,
              mock.patch.object(planner, "fetch_open_prs", return_value={}),
              mock.patch.object(planner, "fetch_releases", return_value=[]),
              mock.patch.object(planner, "fetch_publisher_runs",
                                side_effect=lambda path: runs if path == "publish-edge-amd64.yml" else []),
              mock.patch.object(planner, "weekly_edge_deliveries",
                                return_value=[(runs[1]["head_sha"], digest("3")),
                                              (runs[0]["head_sha"], digest("2"))]),
              mock.patch.object(planner, "latest_published_main", return_value=None),
              mock.patch.object(planner, "inspect_package_manifests",
                                side_effect=lambda pkg, ids: ({d: img_manifest([]) for d in ids}, "fixture")),
              mock.patch.object(planner, "fetch_referrers_for_package", return_value={}),
              mock.patch.object(planner.subprocess, "run", return_value=mock.Mock(stdout=revision)),
              mock.patch.object(planner, "write_plan_artifacts") as export,
              mock.patch.object(planner, "lifecycle_request") as write,
              mock.patch("builtins.print") as output,
              mock.patch.object(sys, "argv", args)):
            self.assertEqual(planner.main(), 0)
            self.assertIn("Runtime", str(output.call_args))
            self.assertEqual([call.args for call in inventory.call_args_list], [(runtime,), (runtime,)])
            self.assertNotIn("SHA256", str(output.call_args_list))
            for name, first, second in (
                    ("candidate_pr_states", {}, {10: {"state": "open"}}),
                    ("latest_published_main", None, "a"*40),
                    ("fetch_referrers_for_package", {}, {digest("1"): "api-empty"})):
                with mock.patch.object(planner, name, side_effect=[first, second]):
                    self.assertEqual(planner.main(), 1)
            with mock.patch.object(planner, "fetch_open_prs") as lookup:
                self.assertEqual(planner.main(), 0)  # No package tag references PR 10.
                lookup.assert_not_called()
            changed = [[dict(pages[runtime][0][0], id=9), *pages[runtime][0][1:]]]
            with mock.patch.object(planner, "inventory", side_effect=[pages[runtime], changed]):
                self.assertEqual(planner.main(), 1)
            paths = planner.PERIODIC_WRITERS
            initial = {path: runs if path == "publish-edge-amd64.yml" else [] for path in paths}
            for changed_path in paths:
                calls = {path: 0 for path in paths}
                def changed_history(path):
                    calls[path] += 1
                    if calls[path] == 2 and path == changed_path:
                        return runs[:1]
                    return initial[path]
                with self.subTest(changed_path=changed_path), mock.patch.object(
                        planner, "fetch_publisher_runs", side_effect=changed_history):
                    self.assertEqual(planner.main(), 1)
                    self.assertEqual(calls, dict.fromkeys(paths, 2))
            for name, first, second in (
                    ("periodic_runtime_pins", {pin}, {pin, digest("new pin")}),
                    ("confirmed_missing_subjects", set(), {digest("missing subject")}),
                    ("weekly_edge_deliveries", [(runs[1]["head_sha"], digest("3")),
                                                (runs[0]["head_sha"], digest("2"))], [])):
                with mock.patch.object(planner, name, side_effect=[first, second]):
                    self.assertEqual(planner.main(), 1)
            with mock.patch.object(planner, "extra_pins", return_value={
                    "remote-dev": set(), "remote-dev-base": {digest("base")}}):
                self.assertEqual(planner.main(), 1)
            for mode in ("--retirement-preview", "--retirement-apply"):
                with mock.patch.object(sys, "argv", args + [mode]), self.assertRaises(SystemExit):
                    planner.main()
            with (mock.patch.object(sys, "argv", args + ["--rehearse-runtime-executor"]),
                  mock.patch.object(planner, "apply_lifecycle_batch") as batch):
                self.assertEqual(planner.main(), 0)
                self.assertIn("Runtime executor rehearsal: blocked by missing Runtime references",
                              str(output.call_args_list))
                batch.assert_not_called()
            with (mock.patch.object(sys, "argv", [args[0], "--retirement-apply",
                                                   "--rehearse-runtime-executor"]),
                  self.assertRaises(SystemExit)):
                planner.main()
            export.assert_not_called()
            write.assert_not_called()

    def test_weekly_missing_pin_blocks_even_attributed_candidates(self):
        runtime = "remote-dev"
        previous, current, old, unknown, child, deployment, rollback, stable = (
            digest(key) for key in ("previous", "current", "old", "unknown", "child",
                                    "deployment", "rollback", "stable"))
        records = {d: make_rec(i, d, tags, "2026-10-01T00:00:00Z")
                   for i, (d, tags) in enumerate((
                       (previous, ["sha-" + "a" * 40]), (current, ["edge", "sha-" + "b" * 40]),
                       (old, ["sha-" + "c" * 40]), (unknown, []), (child, []), (deployment, []),
                       (stable, ["v1.0.0"])), 1)}
        docs = {d: img_manifest([]) for d in records}
        docs[unknown] = idx_manifest([child])
        options = dict(
            referrers={runtime: dict.fromkeys(records, "api-empty")}, now=NOW,
            policy=lc.REMOTE_PROPOSAL,
            edge_deliveries=[("b" * 40, current), ("a" * 40, previous), ("c" * 40, old)],
        )
        observed = lc.classify_lifecycle({runtime: records}, {runtime: docs}, pins={deployment}, **options)
        rows = by_digest(observed, runtime)
        self.assertEqual(rows[deployment]["reason"], "deployment-pin")
        self.assertEqual(rows[old]["status"], lc.CANDIDATE)
        self.assertEqual(rows[unknown]["reason"], "unattributed-runtime-root")
        self.assertEqual(rows[child]["reason"], "retained-parent-reference")

        blocked = lc.classify_lifecycle({runtime: records}, {runtime: docs}, pins={deployment, rollback}, **options)
        self.assertEqual(blocked["summary"][runtime]["missing_pins"], 1)
        self.assertEqual(blocked["candidates"], [])
        self.assertEqual(by_digest(blocked, runtime)[old]["reason"], "required-runtime-reference-missing")

    def test_periodic_pin_registry_requires_both_roles(self):
        deployment, rollback = digest("deployment"), digest("rollback")
        valid = {"deployment": [deployment], "rollback": [rollback]}
        with mock.patch.object(Path, "read_text", return_value=json.dumps(valid)):
            self.assertEqual(planner.periodic_runtime_pins(),
                             planner.PRESERVED_RUNTIME_PINS | {deployment, rollback})
        candidate = digest("rollback candidate")
        with mock.patch.object(Path, "read_text", return_value=json.dumps(
                dict(valid, rollback_candidate=[candidate]))):
            self.assertEqual(planner.periodic_runtime_pins(),
                             planner.PRESERVED_RUNTIME_PINS | {deployment, rollback, candidate})
        for invalid in ({"deployment": [deployment]}, dict(valid, rollback=[]),
                        dict(valid, deployment=[deployment, deployment]),
                        dict(valid, **{"remote-dev-base": [deployment]})):
            with mock.patch.object(Path, "read_text", return_value=json.dumps(invalid)):
                with self.assertRaisesRegex(ValueError, "invalid periodic Runtime"):
                    planner.periodic_runtime_pins()

    def test_periodic_executor_check_is_read_only_and_uses_the_publication_lock(self):
        workflow = SCRIPTS.parent / ".github" / "workflows"
        simulation, edge, beta, stable, manual = (
            (workflow / filename).read_text(encoding="utf-8")
            for filename in ("ghcr-simulation.yml", "publish-edge-amd64.yml", "publish-beta-amd64.yml",
                             "release-stable-amd64.yml", "ghcr-cleanup.yml"))
        self.assertIn("inputs.execution_check && 'publish-edge-amd64'", simulation)
        self.assertIn("group: publish-edge-amd64\n      cancel-in-progress: false", edge)
        self.assertIn("uses: ./.github/workflows/publish-edge-amd64.yml", beta)
        self.assertIn("&& 'publish-edge-amd64' || format('rejected-stable-", stable)
        self.assertIn("inputs.retirement_mode == 'apply'", manual.split("jobs:", 1)[0])
        self.assertIn("&& 'publish-edge-amd64' || 'ghcr-cleanup'", manual)
        self.assertIn("packages: read", simulation)
        self.assertNotIn(": write", simulation)
        self.assertIn("--weekly-simulation", simulation)
        self.assertNotIn("--retirement-apply", simulation)

    def test_simulation_cannot_authorize_current_policy(self):
        packages = {key: {} for key in lc.PACKAGES}
        self.assertEqual(lc.REMOTE_PROPOSAL.grace, timedelta(days=30))
        self.assertNotEqual(lc.REMOTE_PROPOSAL, lc.CURRENT)
        with self.assertRaisesRegex(ValueError, "inventory and manifest packages"):
            lc.classify_lifecycle(packages, packages, policy=lc.REMOTE_PROPOSAL, now=NOW)
        proposal = lc.classify_lifecycle({lc.NEWS_PROPOSAL.runtime: {}}, {lc.NEWS_PROPOSAL.runtime: {}}, policy=lc.NEWS_PROPOSAL,
                                         now=NOW)
        self.assertTrue(proposal["simulation_only"])
        self.assertNotIn("plan_sha256", proposal)
        for arg in ({"model_external_confirmation": True}, {"legacy_publications": {"tag": "x"}},
                    {"missing_subjects": {"remote-dev": {"missing"}}}, {"partial_promotions": {"remote-dev": {"x"}}}):
            with self.assertRaises(ValueError):
                lc.classify_lifecycle(packages, packages, **arg)

    def test_unreconciled_promotions_preserve_the_graph_even_with_external_confirmation(self):
        pkg = lc.NEWS_PROPOSAL.runtime
        root, child, other = (digest(k) for k in ("partial", "child", "unused"))
        records = {d: make_rec(n, d, []) for n, d in enumerate((root, child, other), 1)}
        docs = {root: idx_manifest([child]), child: img_manifest([]), other: img_manifest([])}
        args = dict(policy=lc.NEWS_PROPOSAL, now=NOW, referrers={pkg: dict.fromkeys(records, "api-empty")},
                    model_external_confirmation=True)
        result = lc.classify_lifecycle({pkg: records}, {pkg: docs}, partial_promotions={pkg: {root}}, **args)
        rows = by_digest(result, pkg)
        self.assertEqual(rows[root]["status"], lc.HOLD)
        self.assertEqual(rows[root]["reason"], "incomplete-promotion")
        self.assertEqual(rows[child]["status"], lc.PROTECTED)
        self.assertEqual(rows[other]["status"], lc.CANDIDATE)
        for invalid in ({"other": {root}}, {pkg: {digest("absent")}}):
            with self.assertRaises(ValueError):
                lc.classify_lifecycle({pkg: records}, {pkg: docs}, partial_promotions=invalid, **args)

    def test_historical_tag_and_missing_subject_require_package_evidence(self):
        pkg = lc.NEWS_PROPOSAL.runtime
        old, artifact, root = digest("old"), digest("artifact"), digest("root")
        subject = digest("missing")
        records = {old: make_rec(1, old, ["sha-abcdef0"]), artifact: make_rec(2, artifact, []),
                   root: make_rec(3, root, ["stable"])}
        docs = {old: img_manifest([digest("layer")]), artifact: att_manifest(subject),
                root: img_manifest([digest("stable")])}
        args = dict(policy=lc.NEWS_PROPOSAL, pins={root}, now=NOW,
                    referrers={pkg: {d: "api-and-fallback-unavailable" for d in records}},
                    legacy_publications={"sha-abcdef0": "abcdef0" + "0" * 33},
                    missing_subjects={pkg: {subject}})
        result = lc.classify_lifecycle({pkg: records}, {pkg: docs}, **args)
        self.assertEqual(len(result["candidates"]), 0)
        result = lc.classify_lifecycle({pkg: records}, {pkg: docs}, **args, model_external_confirmation=True)
        self.assertEqual({row["digest"] for row in result["candidates"]}, {old, artifact})
        self.assertNotIn("plan_sha256", result)
        self.assertFalse(result["base_retirement_scope"])
        args["legacy_publications"] = {"sha-abcdef0": "a" * 40}
        args["missing_subjects"] = {"other": {subject}}
        result = lc.classify_lifecycle({pkg: records}, {pkg: docs}, **args, model_external_confirmation=True)
        self.assertEqual(len(result["hold"]), 2)

    def test_single_package_simulation_distinct_edges_and_exact_grace(self):
        policy = lc.NEWS_PROPOSAL
        pkg = policy.runtime
        a, b, c, exact, later, no_date, orphan, beta = [digest(str(i)) for i in range(8)]
        shas = ["a" * 40, "b" * 40, "c" * 40, "d" * 40]
        runs = [{"head_sha": sha, "status": "completed", "conclusion": "success",
                 "created_at": f"2026-12-0{i+1}T00:00:00Z"} for i, sha in enumerate(shas)]
        records = {
            a: make_rec(1, a, ["sha-" + shas[0]]),
            b: make_rec(2, b, ["sha-" + shas[1]]),
            c: make_rec(3, c, ["edge", "sha-" + shas[2], "sha-" + shas[3]]),
            exact: make_rec(4, exact, [], "2026-11-23T12:00:00Z"),
            later: make_rec(5, later, [], "2026-11-23T11:59:59Z"),
            no_date: make_rec(6, no_date, [], "2026-12-21T00:00:00"),
            orphan: make_rec(7, orphan, []),
            beta: make_rec(8, beta, ["beta-0.3.0b1-" + "e" * 40]),
        }
        docs = {d: img_manifest([digest(d)]) for d in records}
        docs[orphan] = att_manifest(digest("missing-subject"))
        plan = lc.classify_lifecycle({pkg: records}, {pkg: docs}, edge_runs=runs,
            referrers={pkg: {d: "api-empty" for d in records}}, now=NOW, policy=policy)
        rows = by_digest(plan, pkg)
        self.assertEqual({d for d in rows if rows[d]["status"] == lc.CANDIDATE}, {a, later})
        self.assertEqual(rows[b]["reason"], "rollback-pin")
        self.assertEqual(rows[exact]["reason"], "recent-version")
        self.assertEqual(rows[no_date]["status"], lc.HOLD)
        self.assertEqual(rows[orphan]["reason"], "unverified-orphan")
        self.assertEqual(rows[beta]["reason"], "beta-release")
        self.assertTrue(plan["simulation_only"])
        self.assertNotIn("plan_sha256", plan)
        self.assertEqual(plan["base_retirement_scope"], [])

    def test_simulation_requires_pr_and_referrer_evidence(self):
        pkg = lc.NEWS_PROPOSAL.runtime
        a, b, c, d = (digest(name) for name in "abcd")
        records = {
            a: make_rec(1, a, ["candidate-pr-3-aaaaaaaaaaaa"]),
            b: make_rec(2, b, ["candidate-pr-3-bbbbbbbbbbbb"], "2026-12-01T00:00:00Z"),
            c: make_rec(3, c, ["candidate-pr-4-cccccccccccc"]),
            d: make_rec(4, d, []),
        }
        docs = {k: img_manifest([digest(k)]) for k in records}
        plan = lc.classify_lifecycle({pkg: records}, {pkg: docs}, policy=lc.NEWS_PROPOSAL,
            referrers={pkg: {a: "api-empty", c: "api-empty", d: "api-and-fallback-unavailable"}},
            prs={3: {"state": "open", "head": {"sha": "b" * 40}}}, pins={b}, now=NOW)
        rows = by_digest(plan, pkg)
        self.assertEqual([rows[k]["status"] for k in (a, b, c, d)],
                         [lc.CANDIDATE, lc.PROTECTED, lc.HOLD, lc.HOLD])

    def test_any_open_pr_tag_protects_the_version(self):
        d = digest("multiple-pr-tags")
        records = {d: make_rec(1, d, ["candidate-pr-1-aaaaaaaaaaaa", "candidate-pr-2-bbbbbbbbbbbb"])}
        plan = lc.classify_lifecycle({"remote-dev": records, "remote-dev-base": {}},
            {"remote-dev": {d: img_manifest([digest("layer")])}, "remote-dev-base": {}},
            prs={2: {"number": 2, "state": "open"}}, now=NOW)
        row = by_digest(plan, "remote-dev")[d]
        self.assertEqual((row["status"], row["reason"]), (lc.PROTECTED, "open-pr"))

    def test_incomplete_graph_preserves_prior_hold_reason(self):
        d = digest("conflicting-incomplete")
        records = {d: make_rec(1, d, [], "")}
        plan = lc.classify_lifecycle({"remote-dev": records, "remote-dev-base": {}},
                                     {"remote-dev": {}, "remote-dev-base": {}}, now=NOW)
        row = by_digest(plan, "remote-dev")[d]
        self.assertEqual(row["status"], lc.HOLD)
        self.assertIn("prior-hold:missing-created-at", row["relevant_references"])

    def test_stable_and_beta_protected_regardless_of_age(self):
        d_stable = digest("stable-old")
        d_beta = digest("beta-old")
        d_oci_beta = digest("beta-oci-only")
        d_forged = digest("forged-v9")
        inventories = {
            "remote-dev": {
                d_stable: make_rec(1, d_stable, ["v0.2.0"], "2024-01-01T00:00:00Z"),
                d_beta: make_rec(2, d_beta, ["v0.3.0-beta.1"], "2024-02-01T00:00:00Z"),
                d_oci_beta: make_rec(4, d_oci_beta, ["v0.5.0-beta.2"], "2024-02-01T00:00:00Z"),
                d_forged: make_rec(3, d_forged, ["v9.9.9"], "2024-03-01T00:00:00Z"),
            },
            "remote-dev-base": {},
        }
        manifests = {
            "remote-dev": {
                d_stable: img_manifest([digest("l1")]),
                d_beta: img_manifest([digest("l2")]),
                d_oci_beta: img_manifest([digest("l4")]),
                d_forged: img_manifest([digest("l3")]),
            },
            "remote-dev-base": {},
        }
        releases = [
            {"tag_name": "v0.2.0", "prerelease": False, "draft": False},
            {"tag_name": "v0.3.0-beta.1", "prerelease": True, "draft": False},
            {"tag_name": "v9.9.9", "prerelease": False, "draft": True},
        ]
        plan = lc.classify_lifecycle(inventories, manifests, releases=releases, now=NOW)
        res = by_digest(plan, "remote-dev")
        self.assertEqual(res[d_stable]["status"], lc.PROTECTED)
        self.assertEqual(res[d_stable]["reason"], "stable-release")
        self.assertEqual(res[d_beta]["status"], lc.PROTECTED)
        self.assertEqual(res[d_beta]["reason"], "beta-release")
        self.assertEqual(res[d_oci_beta]["status"], lc.PROTECTED)
        self.assertEqual(res[d_oci_beta]["reason"], "version-tag")
        self.assertEqual(res[d_forged]["status"], lc.PROTECTED)
        self.assertEqual(res[d_forged]["reason"], "version-tag")

    def test_edge_current_rollback_window_and_expired(self):
        sha_old_expired = "1" * 40
        sha_old_window = "2" * 40
        sha_rollback = "3" * 40
        sha_current = "4" * 40
        d1, d2, d3, d4 = digest("e1"), digest("e2"), digest("e3"), digest("e4")
        inventories = {
            "remote-dev": {
                d1: make_rec(10, d1, [f"sha-{sha_old_expired}"]),
                d2: make_rec(11, d2, [f"sha-{sha_old_window}"]),
                d3: make_rec(12, d3, [f"sha-{sha_rollback}"]),
                d4: make_rec(13, d4, [f"sha-{sha_current}", "edge", "edge-amd64"]),
            },
            "remote-dev-base": {},
        }
        manifests = {
            "remote-dev": {d: img_manifest([digest("l" + str(i))]) for i, d in enumerate((d1, d2, d3, d4))},
            "remote-dev-base": {},
        }
        referrers = {"remote-dev": {d1: "api-empty", d2: "api-empty"}, "remote-dev-base": {}}
        edge_runs = [
            {"head_sha": sha_old_expired, "status": "completed", "conclusion": "success", "created_at": "2026-12-01T00:00:00Z"},
            {"head_sha": sha_old_window, "status": "completed", "conclusion": "success", "created_at": "2026-12-05T00:00:00Z"},
            {"head_sha": sha_rollback, "status": "completed", "conclusion": "success", "created_at": "2026-12-15T00:00:00Z"},
            {"head_sha": sha_current, "status": "completed", "conclusion": "success", "created_at": "2026-12-20T00:00:00Z"},
        ]
        plan = lc.classify_lifecycle(inventories, manifests, referrers=referrers, edge_runs=edge_runs, now=NOW)
        res = by_digest(plan, "remote-dev")
        self.assertEqual((res[d1]["status"], res[d1]["reason"]), (lc.CANDIDATE, "older-than-30-days"))
        self.assertEqual((res[d2]["status"], res[d2]["reason"]), (lc.CANDIDATE, "older-than-30-days"))
        self.assertEqual((res[d3]["status"], res[d3]["reason"]), (lc.PROTECTED, "rollback-pin"))
        self.assertEqual((res[d4]["status"], res[d4]["reason"]), (lc.PROTECTED, "current-edge"))

        # A missing latest tag must not shift older deliveries into CURRENT's reserved roles.
        del inventories["remote-dev"][d4]
        del manifests["remote-dev"][d4]
        plan = lc.classify_lifecycle(inventories, manifests, referrers=referrers, edge_runs=edge_runs, now=NOW)
        res = by_digest(plan, "remote-dev")
        self.assertEqual(res[d3]["reason"], "rollback-pin")
        self.assertEqual(res[d2]["status"], lc.CANDIDATE)

    def test_latest_published_main_searches_past_unpublished_builds(self):
        older, newest = "a" * 40, "b" * 40
        tags = {"remote-dev": {"sha-" + older: digest("older")},
                "remote-dev-base": {"sha-" + newest: digest("newest")}}
        first = {"total_count": 102, "workflow_runs": [
            {"id": i, "head_sha": "c" * 40} for i in range(1, 101)]}
        second = {"total_count": 102, "workflow_runs": [
            {"id": 101, "head_sha": newest}, {"id": 102, "head_sha": older}]}
        with mock.patch.object(planner, "read_json", side_effect=[first, second]) as get:
            self.assertEqual(planner.latest_published_main(tags), newest)
            self.assertTrue(get.call_args_list[1].args[0][-1].endswith("&page=2"))
        with mock.patch.object(planner, "read_json", side_effect=[first, dict(second, workflow_runs=[])]):
            with self.assertRaisesRegex(ValueError, "incomplete main build listing"):
                planner.latest_published_main(tags)

    def test_published_latest_main_is_protected(self):
        sha = 'a' * 40
        image = digest('main-image')
        inventories = {'remote-dev': {image: make_rec(1, image, ['sha-' + sha])},
                       'remote-dev-base': {}}
        manifests = {'remote-dev': {image: img_manifest([digest('layer')])},
                     'remote-dev-base': {}}
        plan = lc.classify_lifecycle(inventories, manifests, latest_main_sha=sha, now=NOW)
        self.assertEqual(by_digest(plan, 'remote-dev')[image]['reason'], 'latest-successful-main')

    def test_private_base_pin_and_reviewed_base_scope(self):
        parent, child, held, pin = (digest(name) for name in ('base-parent', 'base-child', 'base-hold', 'base-pin'))
        records = {parent: make_rec(1, parent, ['stable']), child: make_rec(2, child, []),
                   held: make_rec(3, held, []), pin: make_rec(4, pin, [])}
        docs = {parent: idx_manifest([child]), child: img_manifest([digest('c')]),
                held: img_manifest([digest('h')]), pin: img_manifest([digest('p')])}
        plan = lc.classify_lifecycle({'remote-dev': {}, 'remote-dev-base': records},
            {'remote-dev': {}, 'remote-dev-base': docs},
            referrers={'remote-dev-base': {child: 'api-empty', pin: 'api-empty'}},
            base_pins={pin}, now=NOW)
        result = by_digest(plan, 'remote-dev-base')
        self.assertEqual(result[pin]['reason'], 'deployment-pin')
        scope = {(row['version_id'], row['digest']) for row in plan['base_retirement_scope']}
        self.assertIn((2, child), scope)
        self.assertNotIn((3, held), scope)
        self.assertNotIn((4, pin), scope)

    def test_double_404_allows_old_base_only_with_declared_pins_and_complete_graph(self):
        pin, base, child = (digest(name) for name in ("pin", "old-base", "old-child"))
        inv = {"remote-dev": {pin: make_rec(1, pin, [])},
               "remote-dev-base": {base: make_rec(2, base, []), child: make_rec(3, child, [])}}
        docs = {"remote-dev": {pin: img_manifest([digest("rt")])},
                "remote-dev-base": {base: idx_manifest([child]), child: img_manifest([digest("layer")])}}
        refs = {"remote-dev-base": {d: "api-and-fallback-unavailable" for d in (base, child)}}
        unknown = lc.classify_lifecycle(inv, docs, pins={pin}, referrers=refs, now=NOW)
        self.assertEqual(unknown["summary"]["remote-dev-base"]["hold"], 2)
        plan = lc.classify_lifecycle(inv, docs, pins={pin}, base_pins=set(), referrers=refs, now=NOW)
        self.assertEqual([row["version_id"] for row in plan["candidates"]], [2, 3])
        self.assertEqual([row["version_id"] for row in plan["base_retirement_scope"]], [2, 3])
        retained = lc.classify_lifecycle(inv, docs, pins={pin}, base_pins={base}, referrers=refs, now=NOW)
        self.assertEqual(retained["summary"]["remote-dev-base"]["protected"], 2)

    def test_private_pin_file_and_current_pr_check(self):
        pin = digest('private-base-pin')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'pins.json'
            path.write_text(json.dumps({'remote-dev-base': [pin]}))
            with mock.patch.dict('os.environ', {'GHCR_EXTRA_PINS_FILE': str(path)}):
                self.assertEqual(planner.extra_pins()['remote-dev-base'], {pin})
                path.write_text(json.dumps({'remote-dev-base': ['not-a-digest']}))
                with self.assertRaises(ValueError):
                    planner.extra_pins()
        row = {'tags': ['candidate-pr-3-cccccccccccc']}
        with mock.patch.object(planner, 'read_json', return_value=[[{'number': 3, 'state': 'open'}]]):
            self.assertFalse(planner.current_pr_is_closed(row))
        with mock.patch.object(planner, 'read_json', return_value=[[]]):
            self.assertTrue(planner.current_pr_is_closed(row))
        with mock.patch.object(planner, 'read_json', side_effect=ValueError('unavailable')):
            self.assertFalse(planner.current_pr_is_closed(row))

    def test_base_replan_cannot_expand_reviewed_identity_scope(self):
        allowed, newly_unheld = digest('allowed'), digest('newly-unheld')
        fresh = {'candidates': [
            {'package': 'remote-dev-base', 'version_id': 1, 'digest': allowed},
            {'package': 'remote-dev-base', 'version_id': 2, 'digest': newly_unheld},
        ]}
        self.assertEqual(planner.select_lifecycle_candidates(fresh, 'remote-dev-base', {(1, allowed)}), [1])
        self.assertEqual(planner.select_lifecycle_candidates(fresh, 'remote-dev-base', {(1, newly_unheld)}), [])

    def test_base_replan_preserves_dependencies_of_all_runtime_survivors(self):
        rt, base = digest('runtime-survivor'), digest('base-dependency')
        inventories = {'remote-dev': {rt: make_rec(1, rt, [])},
                       'remote-dev-base': {base: make_rec(2, base, [])}}
        manifests = {'remote-dev': {rt: img_manifest([digest('layer'), digest('rt')], base_digest=base)},
                     'remote-dev-base': {base: img_manifest([digest('layer')])}}
        refs = {'remote-dev': {rt: 'api-empty'}, 'remote-dev-base': {base: 'api-empty'}}
        before = lc.classify_lifecycle(inventories, manifests, referrers=refs, now=NOW)
        after = lc.classify_lifecycle(inventories, manifests, referrers=refs, now=NOW,
                                      all_runtime_retained=True)
        self.assertEqual(by_digest(before, 'remote-dev-base')[base]['status'], lc.CANDIDATE)
        self.assertEqual(by_digest(after, 'remote-dev-base')[base]['reason'], 'required-base-image')
        self.assertEqual(after['base_runtime_policy'], 'all-survivors')

    def test_subject_reference_does_not_create_retirement_cycle(self):
        subject, att = digest('candidate-subject'), digest('candidate-attestation')
        records = {subject: make_rec(1, subject, []), att: make_rec(2, att, [])}
        docs = {subject: img_manifest([digest('layer')]), att: att_manifest(subject)}
        graph = lc._inspect_package_manifests(records, docs)
        self.assertNotIn(att, graph['incoming_from'][subject])
        self.assertEqual(graph['subject_of'][att], subject)
        plan = lc.classify_lifecycle({'remote-dev': records, 'remote-dev-base': {}},
            {'remote-dev': docs, 'remote-dev-base': {}},
            referrers={'remote-dev': {subject: 'api-empty', att: 'api-empty'}}, now=NOW)
        rows = by_digest(plan, 'remote-dev')
        self.assertEqual(rows[subject]['status'], lc.CANDIDATE)
        self.assertEqual(rows[att]['status'], lc.CANDIDATE)
        self.assertLess(rows[subject]['deletion_order'], rows[att]['deletion_order'])
        import copy
        inventory = {'remote-dev': records, 'remote-dev-base': {}}
        live = copy.deepcopy(inventory)
        calls = []
        def request(method, version_id):
            calls.append((method, version_id))
            if method == 'DELETE':
                del live['remote-dev'][subject if version_id == 1 else att]
                return 204
            return 404
        retirement.apply_lifecycle_batch(plan, plan['plan_sha256'], [1, 2], inventory,
            graph, lambda: copy.deepcopy(live), lambda: None, lambda: None,
            lambda _: True, request, lambda _: True)
        self.assertEqual(calls, [('DELETE', 1), ('GET', 1), ('DELETE', 2), ('GET', 2)])

    def test_old_run_updated_later_does_not_change_edge_order(self):
        older, rollback, current = 'a' * 40, 'b' * 40, 'c' * 40
        runs = [
            {'head_sha': older, 'status': 'completed', 'conclusion': 'success',
             'created_at': '2026-09-01T00:00:00Z', 'updated_at': '2026-12-24T00:00:00Z'},
            {'head_sha': rollback, 'status': 'completed', 'conclusion': 'success',
             'created_at': '2026-12-19T00:00:00Z', 'updated_at': '2026-12-19T01:00:00Z'},
            {'head_sha': current, 'status': 'completed', 'conclusion': 'success',
             'created_at': '2026-12-20T00:00:00Z', 'updated_at': '2026-12-20T01:00:00Z'},
        ]
        timeline = lc._build_edge_timeline(runs)
        self.assertEqual(timeline[older]['role'], 'superseded-edge')
        self.assertEqual(timeline[rollback]['role'], 'rollback-pin')
        self.assertEqual(timeline[current]['role'], 'current-edge')

    def test_hold_cycle_never_enters_reviewed_base_scope(self):
        subject, att = digest('uncertain-base-subject'), digest('linked-base-attestation')
        records = {subject: make_rec(1, subject, []), att: make_rec(2, att, [])}
        manifests = {subject: img_manifest([digest('layer')]), att: att_manifest(subject)}
        plan = lc.classify_lifecycle({'remote-dev': {}, 'remote-dev-base': records},
            {'remote-dev': {}, 'remote-dev-base': manifests},
            referrers={'remote-dev-base': {subject: 'referrers-unverified', att: 'api-empty'}}, now=NOW)
        rows = by_digest(plan, 'remote-dev-base')
        self.assertEqual(rows[subject]['status'], lc.HOLD)
        self.assertNotIn((1, subject), {(r['version_id'], r['digest']) for r in plan['base_retirement_scope']})

    def test_protected_base_with_incomplete_refs_not_in_scope(self):
        runtime, base = digest('protected-runtime'), digest('unverified-base')
        inv = {'remote-dev': {runtime: make_rec(1, runtime, ['stable'])},
               'remote-dev-base': {base: make_rec(2, base, [])}}
        docs = {'remote-dev': {runtime: img_manifest([digest('base-layer'), digest('extra')], base_digest=base)},
                'remote-dev-base': {base: img_manifest([digest('base-layer')])}}
        plan = lc.classify_lifecycle(inv, docs, referrers={'remote-dev-base': {base: 'referrers-unverified'}}, now=NOW)
        self.assertEqual(by_digest(plan, 'remote-dev-base')[base]['status'], lc.PROTECTED)
        self.assertNotIn((2, base), {(r['version_id'], r['digest']) for r in plan['base_retirement_scope']})

    def test_preexisting_identity_hold_is_not_masked_by_base_protection(self):
        runtime, base = digest('runtime-with-base'), digest('unverified-release-base')
        inv = {'remote-dev': {runtime: make_rec(1, runtime, ['stable'])},
               'remote-dev-base': {base: make_rec(2, base, ['v9.9.9'])}}
        docs = {'remote-dev': {runtime: img_manifest([digest('layer'), digest('extra')], base_digest=base)},
                'remote-dev-base': {base: img_manifest([digest('layer')])}}
        plan = lc.classify_lifecycle(inv, docs, referrers={'remote-dev-base': {base: 'api-empty'}}, now=NOW)
        self.assertEqual(by_digest(plan, 'remote-dev-base')[base]['status'], lc.PROTECTED)
        self.assertNotIn((2, base), {(r['version_id'], r['digest']) for r in plan['base_retirement_scope']})

    def test_incomplete_original_base_graph_has_no_retirement_scope(self):
        runtime, base = digest('runtime-with-uninspected-base'), digest('uninspected-base')
        inv = {'remote-dev': {runtime: make_rec(1, runtime, ['stable'])},
               'remote-dev-base': {base: make_rec(2, base, [])}}
        docs = {'remote-dev': {runtime: img_manifest([digest('layer')], base_digest=base)},
                'remote-dev-base': {base: {'__error__': 'registry GET failed'}}}
        plan = lc.classify_lifecycle(inv, docs, referrers={'remote-dev-base': {base: 'api-empty'}}, now=NOW)
        self.assertEqual(by_digest(plan, 'remote-dev-base')[base]['status'], lc.PROTECTED)
        self.assertFalse(plan['summary']['remote-dev-base']['graph_complete'])
        self.assertEqual(plan['base_retirement_scope'], [])

    def test_orphan_attestation_can_be_replanned_after_subject_retirement(self):
        subject, att = digest('deleted-subject'), digest('surviving-attestation')
        records = {att: make_rec(2, att, [])}
        docs = {att: att_manifest(subject)}
        plan = lc.classify_lifecycle({'remote-dev': records, 'remote-dev-base': {}},
            {'remote-dev': docs, 'remote-dev-base': {}},
            referrers={'remote-dev': {att: 'api-empty'}}, now=NOW)
        self.assertEqual(by_digest(plan, 'remote-dev')[att]['status'], lc.CANDIDATE)

    def test_exact_30_day_boundary_and_missing_timestamp(self):
        exact, recent, old, missing = (digest(name) for name in ("exact", "recent", "old", "missing"))
        def timestamp(delta):
            return (NOW - delta).strftime("%Y-%m-%dT%H:%M:%SZ")
        records = {
            exact: make_rec(1, exact, [], timestamp(timedelta(days=30))),
            recent: make_rec(2, recent, [], timestamp(timedelta(days=30) - timedelta(seconds=1))),
            old: make_rec(3, old, [], timestamp(timedelta(days=30, seconds=1))),
            missing: make_rec(4, missing, [], ""),
        }
        docs = {d: img_manifest([digest(d)]) for d in records}
        plan = lc.classify_lifecycle({"remote-dev": records, "remote-dev-base": {}},
            {"remote-dev": docs, "remote-dev-base": {}},
            referrers={"remote-dev": {old: "api-empty"}}, now=NOW)
        result = by_digest(plan, "remote-dev")
        self.assertEqual(result[exact]["status"], lc.PROTECTED)
        self.assertEqual(result[recent]["status"], lc.PROTECTED)
        self.assertEqual(result[old]["status"], lc.CANDIDATE)
        self.assertEqual(result[missing]["reason"], "missing-created-at")

    def test_pr_open_closed_window_expired_and_alias_protection(self):
        d_open = digest("pr-open")
        d_win = digest("pr-win")
        d_exp = digest("pr-exp")
        d_aliased = digest("pr-aliased")
        d_pin = digest("old-deploy-pin")
        inventories = {
            "remote-dev": {
                d_open: make_rec(1, d_open, ["candidate-pr-1-aaaaaaaaaaaa"]),
                d_win: make_rec(2, d_win, ["candidate-pr-2-bbbbbbbbbbbb"]),
                d_exp: make_rec(3, d_exp, ["candidate-pr-3-cccccccccccc"]),
                d_aliased: make_rec(4, d_aliased, ["candidate-pr-3-dddddddddddd", "dev"]),
                d_pin: make_rec(5, d_pin, ["candidate-pr-3-eeeeeeeeeeee"], "2024-01-01T00:00:00Z"),
            },
            "remote-dev-base": {},
        }
        manifests = {
            "remote-dev": {d: img_manifest([digest("l:" + d)]) for d in inventories["remote-dev"]},
            "remote-dev-base": {},
        }
        prs = {
            1: {"number": 1, "state": "open"},
            2: {"number": 2, "state": "closed"},
            3: {"number": 3, "state": "closed"},
        }
        referrers = {"remote-dev": {d_exp: "api-empty", d_win: "api-empty"}, "remote-dev-base": {}}
        plan = lc.classify_lifecycle(inventories, manifests, referrers=referrers, prs=prs, pins={d_pin}, now=NOW)
        res = by_digest(plan, "remote-dev")
        self.assertEqual((res[d_open]["status"], res[d_open]["reason"]), (lc.PROTECTED, "open-pr"))
        self.assertEqual((res[d_win]["status"], res[d_win]["reason"]), (lc.CANDIDATE, "older-than-30-days"))
        self.assertEqual((res[d_exp]["status"], res[d_exp]["reason"]), (lc.CANDIDATE, "older-than-30-days"))
        self.assertEqual((res[d_aliased]["status"], res[d_aliased]["reason"]), (lc.PROTECTED, "current-dev"))
        self.assertEqual((res[d_pin]["status"], res[d_pin]["reason"]), (lc.PROTECTED, "deployment-pin"))

    def test_shared_child_transitive_closure_and_required_base(self):
        base_layer = digest("base-layer-1")
        rt_layer = digest("rt-layer-1")

        d_base_child = digest("base-child")
        d_base_idx = digest("base-idx")
        d_base_exp_idx = digest("base-exp-idx")
        d_base_exp_child = digest("base-exp-child")

        d_shared_child = digest("shared-child")
        d_prot_idx = digest("prot-idx")
        d_exp_idx = digest("exp-idx")
        d_exp_unshared = digest("exp-unshared")
        d_att_prot = digest("att-prot")

        inventories = {
            "remote-dev-base": {
                d_base_idx: make_rec(101, d_base_idx, []),
                d_base_child: make_rec(102, d_base_child, []),
                d_base_exp_idx: make_rec(103, d_base_exp_idx, []),
                d_base_exp_child: make_rec(104, d_base_exp_child, []),
            },
            "remote-dev": {
                d_prot_idx: make_rec(201, d_prot_idx, ["stable"]),
                d_shared_child: make_rec(202, d_shared_child, []),
                d_exp_idx: make_rec(203, d_exp_idx, ["candidate-pr-99-abcdabcdabcd"]),
                d_exp_unshared: make_rec(204, d_exp_unshared, []),
                d_att_prot: make_rec(205, d_att_prot, []),
            },
        }
        manifests = {
            "remote-dev-base": {
                d_base_idx: idx_manifest([d_base_child]),
                d_base_child: img_manifest([base_layer]),
                d_base_exp_idx: idx_manifest([d_base_exp_child]),
                d_base_exp_child: img_manifest([digest("unused-base-layer")]),
            },
            "remote-dev": {
                d_prot_idx: idx_manifest([d_shared_child]),
                d_shared_child: img_manifest([base_layer, rt_layer]),
                d_exp_idx: idx_manifest([d_shared_child, d_exp_unshared]),
                d_exp_unshared: img_manifest([digest("unused-rt-layer")]),
                d_att_prot: att_manifest(d_shared_child),
            },
        }
        edge_runs = [
            {"head_sha": "2" * 40, "status": "completed", "conclusion": "success", "created_at": "2026-11-01T00:00:00Z"},
            {"head_sha": "1" * 40, "status": "completed", "conclusion": "success", "created_at": "2026-11-05T00:00:00Z"},
            {"head_sha": "3" * 40, "status": "completed", "conclusion": "success", "created_at": "2026-11-10T00:00:00Z"},
            {"head_sha": "4" * 40, "status": "completed", "conclusion": "success", "created_at": "2026-12-21T00:00:00Z"},
        ]
        prs = {99: {"number": 99, "state": "closed"}}
        referrers = {
            "remote-dev": {d_exp_idx: "api-empty", d_exp_unshared: "api-empty"},
            "remote-dev-base": {d_base_exp_idx: "api-empty", d_base_exp_child: "api-empty"},
        }
        plan = lc.classify_lifecycle(
            inventories, manifests, referrers=referrers, edge_runs=edge_runs, prs=prs, now=NOW
        )
        rt = by_digest(plan, "remote-dev")
        base = by_digest(plan, "remote-dev-base")

        # Shared child and attestation of protected image stay PROTECTED
        self.assertEqual(rt[d_shared_child]["status"], lc.PROTECTED)
        self.assertEqual(rt[d_att_prot]["status"], lc.PROTECTED)
        # Expired index and its unshared child are CANDIDATE, parent ordered before child
        self.assertEqual(rt[d_exp_idx]["status"], lc.CANDIDATE)
        self.assertEqual(rt[d_exp_unshared]["status"], lc.CANDIDATE)
        self.assertLess(rt[d_exp_idx]["deletion_order"], rt[d_exp_unshared]["deletion_order"])
        # Base required by retained Runtime via layer-prefix match is PROTECTED
        self.assertEqual((base[d_base_child]["status"], base[d_base_child]["reason"]), (lc.PROTECTED, "required-base-image"))
        self.assertEqual((base[d_base_idx]["status"], base[d_base_idx]["reason"]), (lc.PROTECTED, "required-base-image"))
        # Old independent Base objects do not require Edge replacement history.
        self.assertEqual(base[d_base_exp_idx]["status"], lc.CANDIDATE)
        self.assertEqual(base[d_base_exp_child]["status"], lc.CANDIDATE)

    def test_untagged_with_refs_verified_orphan_and_unknown_object(self):
        d_parent = digest("parent")
        d_ref_child = digest("ref-child")
        d_orphan = digest("orphan")
        d_unknown = digest("unknown")
        inventories = {
            "remote-dev": {
                d_parent: make_rec(1, d_parent, ["stable"]),
                d_ref_child: make_rec(2, d_ref_child, []),
                d_orphan: make_rec(3, d_orphan, []),
                d_unknown: make_rec(4, d_unknown, []),
            },
            "remote-dev-base": {},
        }
        manifests = {
            "remote-dev": {
                d_parent: idx_manifest([d_ref_child]),
                d_ref_child: img_manifest([digest("l1")]),
                d_orphan: img_manifest([digest("l2")]),
                d_unknown: {"__error__": "unsupported manifest type"},
            },
            "remote-dev-base": {},
        }
        referrers = {"remote-dev": {d_orphan: "api-empty"}, "remote-dev-base": {}}
        plan = lc.classify_lifecycle(inventories, manifests, referrers=referrers, now=NOW)
        res = by_digest(plan, "remote-dev")
        self.assertEqual((res[d_ref_child]["status"], res[d_ref_child]["reason"]), (lc.PROTECTED, "retained-parent-reference"))
        # Incomplete graph due to d_unknown fails closed for d_orphan!
        self.assertEqual((res[d_orphan]["status"], res[d_orphan]["reason"]), (lc.HOLD, "incomplete-reference-evidence"))
        self.assertEqual((res[d_unknown]["status"], res[d_unknown]["reason"]), (lc.HOLD, "incomplete-reference-evidence"))

        # Now without unknown error, d_orphan is verified-orphan CANDIDATE
        del inventories["remote-dev"][d_unknown]
        del manifests["remote-dev"][d_unknown]
        plan2 = lc.classify_lifecycle(inventories, manifests, referrers=referrers, now=NOW)
        res2 = by_digest(plan2, "remote-dev")
        self.assertEqual((res2[d_orphan]["status"], res2[d_orphan]["reason"]), (lc.CANDIDATE, "older-than-30-days"))

    def test_missing_index_child_fails_closed(self):
        root, missing, candidate = digest("root-missing"), digest("missing-child"), digest("candidate")
        inventories = {"remote-dev": {root: make_rec(1, root, ["stable"]),
                                     candidate: make_rec(2, candidate, [])}, "remote-dev-base": {}}
        manifests = {"remote-dev": {root: idx_manifest([missing]),
                                    candidate: img_manifest([digest("layer")])}, "remote-dev-base": {}}
        plan = lc.classify_lifecycle(inventories, manifests,
                                     referrers={"remote-dev": {candidate: "api-empty"}}, now=NOW)
        self.assertFalse(plan["summary"]["remote-dev"]["graph_complete"])
        self.assertEqual(by_digest(plan, "remote-dev")[candidate]["status"], lc.HOLD)

    def test_index_descriptor_attestation_is_retained_with_subject(self):
        root, subject, att = digest("index"), digest("subject"), digest("attestation")
        index = idx_manifest([subject, att])
        index["manifests"][1]["annotations"] = {"vnd.docker.reference.digest": subject}
        records = {root: make_rec(1, root, []), subject: make_rec(2, subject, ["stable"]),
                   att: make_rec(3, att, [])}
        docs = {root: index, subject: img_manifest([digest("layer")]),
                att: img_manifest([digest("other-layer")])}
        plan = lc.classify_lifecycle({"remote-dev": records, "remote-dev-base": {}},
                                     {"remote-dev": docs, "remote-dev-base": {}}, now=NOW)
        self.assertEqual(by_digest(plan, "remote-dev")[att]["status"], lc.PROTECTED)

    def test_recent_attestation_keeps_older_subject(self):
        subject, att = digest("old-subject"), digest("recent-attestation")
        records = {subject: make_rec(1, subject, []),
                   att: make_rec(2, att, [], NOW.strftime("%Y-%m-%dT%H:%M:%SZ"))}
        docs = {subject: img_manifest([digest("layer")]), att: att_manifest(subject)}
        plan = lc.classify_lifecycle({"remote-dev": records, "remote-dev-base": {}},
                                     {"remote-dev": docs, "remote-dev-base": {}},
                                     referrers={"remote-dev": {subject: "api-empty"}}, now=NOW)
        self.assertEqual(by_digest(plan, "remote-dev")[subject]["status"], lc.PROTECTED)

    def test_same_sha_rebuild_uses_age(self):
        old, current = digest("old-digest"), digest("new-digest")
        sha = "a" * 40
        records = {old: make_rec(1, old, []), current: make_rec(2, current, ["edge", "sha-" + sha])}
        docs = {d: img_manifest([digest(d)]) for d in records}
        plan = lc.classify_lifecycle({"remote-dev": records, "remote-dev-base": {}},
                                     {"remote-dev": docs, "remote-dev-base": {}},
                                     referrers={"remote-dev": {old: "api-empty"}}, now=NOW)
        self.assertEqual(by_digest(plan, "remote-dev")[old]["status"], lc.CANDIDATE)
        self.assertEqual(by_digest(plan, "remote-dev")[current]["status"], lc.PROTECTED)

    def test_two_distinct_present_edges_survive_regardless_of_age(self):
        old, current = digest("old-tagged-rebuild"), digest("current")
        sha, later = "a" * 40, "b" * 40
        stable = digest("stable")
        records = {stable: make_rec(3, stable, ["v1.0.0"]),
                   old: make_rec(1, old, ["sha-" + sha]),
                   current: make_rec(2, current, ["edge", "sha-" + later])}
        docs = {d: img_manifest([digest(d)]) for d in records}
        runs = [
            {"head_sha": sha, "status": "completed", "conclusion": "success", "created_at": "2026-10-01T00:00:00Z"},
            {"head_sha": sha, "status": "completed", "conclusion": "success", "created_at": "2026-11-01T00:00:00Z"},
            {"head_sha": "c" * 40, "status": "completed", "conclusion": "success", "created_at": "2026-11-02T00:00:00Z"},
            {"head_sha": later, "status": "completed", "conclusion": "success", "created_at": "2026-11-03T00:00:00Z"},
        ]
        plan = lc.classify_lifecycle({"remote-dev": records}, {"remote-dev": docs},
                                     referrers={"remote-dev": {old: "api-empty"}}, edge_runs=runs, now=NOW,
                                     policy=lc.REMOTE_PROPOSAL,
                                     edge_deliveries=[(later, current), ("c"*40, current), (sha, old)])
        self.assertEqual(by_digest(plan, "remote-dev")[old]["reason"], "rollback-pin")

    def test_closed_pr_without_commit_history_and_unconfirmed_referrers(self):
        pr, orphan = digest("unverified-pr"), digest("unverified-referrers")
        records = {pr: make_rec(1, pr, ["candidate-pr-9-aaaaaaaaaaaa"]),
                   orphan: make_rec(2, orphan, [])}
        docs = {d: img_manifest([digest(d)]) for d in records}
        plan = lc.classify_lifecycle({"remote-dev": records, "remote-dev-base": {}},
                                     {"remote-dev": docs, "remote-dev-base": {}},
                                     prs={9: {"number": 9, "state": "closed", "closed_at": "2026-01-01T00:00:00Z"}},
                                     referrers={"remote-dev": {pr: "api-empty", orphan: "api-and-fallback-unavailable"}}, now=NOW)
        rows = by_digest(plan, "remote-dev")
        self.assertEqual(rows[pr]["reason"], "older-than-30-days")
        self.assertEqual(rows[orphan]["status"], lc.HOLD)
        no_pr_list = lc.classify_lifecycle({"remote-dev": records, "remote-dev-base": {}},
                                          {"remote-dev": docs, "remote-dev-base": {}},
                                          referrers={"remote-dev": {pr: "api-empty"}}, now=NOW)
        self.assertEqual(by_digest(no_pr_list, "remote-dev")[pr]["status"], lc.HOLD)

    def test_api_failure_incomplete_pagination_and_invalid_response(self):
        with self.assertRaises(ValueError):
            lc.parse_inventory_details([])
        with self.assertRaises(ValueError):
            lc.parse_inventory_details([[{"id": 1, "name": "bad", "metadata": {"container": {"tags": []}}}]])
        with self.assertRaises(ValueError):
            lc.parse_inventory_details([[{"id": i, "name": digest(str(i)), "metadata": {"container": {"tags": []}}} for i in range(1, 102)]])

    def test_inventory_drift_and_ghost_run_state_change_stop(self):
        orphan = 47900148398
        def fake_read_json(argv, timeout, label):
            if "git/ref/heads/main" in argv[-1]:
                return {"object": {"sha": "a" * 40}}
            if "status=queued" in argv[-1]:
                return [{"total_count": 1, "workflow_runs": [{"id": orphan}]}]
            return [{"total_count": 0, "workflow_runs": []}]

        with self.assertRaises(ValueError):
            retirement.quiet(fake_read_json, "a" * 40, 999999)

        # Exercise the actual post-plan preview inventory guard.
        pages = [[{"id": 1, "name": digest("x"), "metadata": {"container": {"tags": ["stable"]}}}]]
        r1, _ = lc.parse_inventory_details(pages)
        pages2 = [[{"id": 2, "name": digest("y"), "metadata": {"container": {"tags": ["stable"]}}}]]
        plan = {"summary": {pkg: {} for pkg in planner.PACKAGES}, "plan_sha256": "a" * 64}
        with (mock.patch.dict("os.environ", {"GITHUB_RUN_ID": "123"}, clear=True),
              mock.patch.object(sys, "argv", ["ghcr-cleanup-plan.py", "--runtime-reference-review", "--retirement-preview"]),
              mock.patch.object(planner, "owner_context", return_value="a" * 40),
              mock.patch.object(planner, "quiet"),
              mock.patch.object(planner, "inventory", side_effect=[pages, pages, pages2]),
              mock.patch.object(planner, "run_lifecycle_plan", return_value=(plan, {pkg: r1 for pkg in planner.PACKAGES}))):
            self.assertEqual(planner.main(), 1)

    def test_determinism_csv_export_and_read_only_apply_block(self):
        d1 = digest("pr-old")
        inventories = {
            "remote-dev": {d1: make_rec(1, d1, ["candidate-pr-5-abcdabcdabcd"], "2026-12-01T00:00:00Z")},
            "remote-dev-base": {},
        }
        manifests = {"remote-dev": {d1: img_manifest([digest("l1")])}, "remote-dev-base": {}}
        prs = {5: {"number": 5, "state": "closed"}}
        referrers = {"remote-dev": {d1: "api-empty"}, "remote-dev-base": {}}

        p1 = lc.classify_lifecycle(inventories, manifests, referrers=referrers, prs=prs, now=NOW, revision="a" * 40)
        p2 = lc.classify_lifecycle(inventories, manifests, referrers=referrers, prs=prs, now=NOW, revision="a" * 40)
        self.assertEqual(p1["plan_sha256"], p2["plan_sha256"])
        self.assertEqual(p1, p2)

        with tempfile.TemporaryDirectory() as tmp:
            lc.write_plan_artifacts(p1, tmp)
            for fname in ("retirement-plan.json", "retirement-candidates.csv", "protected-versions.csv", "hold-versions.csv"):
                self.assertTrue((Path(tmp) / fname).is_file())
            loaded = json.loads((Path(tmp) / "retirement-plan.json").read_text(encoding="utf-8"))
            self.assertEqual(loaded["plan_sha256"], p1["plan_sha256"])

        # Simulation / apply path cannot delete without owner_context
        with (
            mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "eXPerience83/remote-dev-containers"}, clear=True),
            mock.patch.object(sys, "argv", ["ghcr-cleanup-plan.py", "--runtime-reference-review", "--retirement-apply"]),
        ):
            self.assertEqual(planner.main(), 1)

    def test_protected_sha_not_overwritten_and_hold_runtime_protects_base(self):
        sha_cur = "0" * 40
        sha_unk = "f" * 40
        base_layer = digest("hold-base-layer")
        rt_layer = digest("hold-rt-layer")
        d_rt_dual = digest("rt-dual-sha")
        d_rt_hold = digest("rt-hold-ref")
        d_base_req = digest("base-req-by-hold")
        inventories = {
            "remote-dev": {
                d_rt_dual: make_rec(1, d_rt_dual, [f"sha-{sha_cur}", f"sha-{sha_unk}"]),
                d_rt_hold: make_rec(2, d_rt_hold, ["candidate-pr-55-abcdabcdabcd"]),
            },
            "remote-dev-base": {
                d_base_req: make_rec(3, d_base_req, []),
            },
        }
        manifests = {
            "remote-dev": {
                d_rt_dual: img_manifest([digest("l-dual")]),
                d_rt_hold: img_manifest([base_layer, rt_layer]),
            },
            "remote-dev-base": {
                d_base_req: img_manifest([base_layer]),
            },
        }
        edge_runs = [
            {"head_sha": "e" * 40, "status": "completed", "conclusion": "success", "created_at": "2026-11-01T00:00:00Z"},
            {"head_sha": "d" * 40, "status": "completed", "conclusion": "success", "created_at": "2026-11-02T00:00:00Z"},
            {"head_sha": sha_cur, "status": "completed", "conclusion": "success", "created_at": "2026-12-20T00:00:00Z"},
        ]
        prs = {55: {"number": 55, "state": "closed"}}
        referrers = {
            "remote-dev": {d_rt_hold: "referrers-present"},
            "remote-dev-base": {d_base_req: "api-empty"},
        }
        plan = lc.classify_lifecycle(
            inventories, manifests, referrers=referrers, edge_runs=edge_runs, prs=prs, now=NOW
        )
        rt = by_digest(plan, "remote-dev")
        base = by_digest(plan, "remote-dev-base")
        self.assertEqual((rt[d_rt_dual]["status"], rt[d_rt_dual]["reason"]), (lc.PROTECTED, "current-edge"))
        self.assertEqual((rt[d_rt_hold]["status"], rt[d_rt_hold]["reason"]), (lc.HOLD, "referrers-present"))
        self.assertEqual((base[d_base_req]["status"], base[d_base_req]["reason"]), (lc.PROTECTED, "required-base-image"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
