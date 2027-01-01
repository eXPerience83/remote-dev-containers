#!/usr/bin/env python3
"""Tests for the strictly selected, simulated lifecycle retirement path."""
import copy
import hashlib
import json
import unittest
from unittest.mock import patch

import ghcr_retirement as retirement


def digest(label):
    return 'sha256:' + hashlib.sha256(label.encode()).hexdigest()


def fixture():
    root = digest('pr-root')
    row = {'package': 'remote-dev', 'version_id': 123, 'digest': root,
           'tags': ['candidate-pr-4-aaaaaaaaaaaa'], 'status': 'CANDIDATE',
           'reason': 'expired-closed-pr', 'object_type': 'oci-index', 'deletion_order': 1}
    plan = {'schema': 2, 'revision': 'a' * 40,
            'summary': {'remote-dev': {'graph_complete': True}}, 'candidates': [row],
            'protected': [], 'hold': []}
    plan['plan_sha256'] = hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    plan['generated_at'] = '2026-01-01T00:00:00Z'
    inventory = {'remote-dev': {root: {'version_id': 123, 'tags': tuple(row['tags'])}},
                 'remote-dev-base': {}}
    graph = {'incoming_from': {root: set()}, 'artifacts_for': {root: set()}, 'subject_of': {}}
    return plan, inventory, graph, root


class RuntimeExecutorRehearsalTests(unittest.TestCase):
    def setUp(self):
        self.plan, self.inventory, self.graph, self.root = fixture()
        del self.inventory["remote-dev-base"]
        del self.plan["plan_sha256"]
        self.plan.update(simulation_only=True, base_retirement_scope=[])

    def execute(self, **overrides):
        arguments = {
            "approved": None, "selection": [123], "package": "remote-dev",
            "fresh": lambda: copy.deepcopy(self.inventory),
            "check_quiet": lambda: None, "check_pins": lambda: None,
            "check_referrers": lambda _: True, "request": None, "registry_absent": None,
            "rehearsal": True,
        }
        return retirement.apply_lifecycle_batch(
            self.plan, inventories=self.inventory, runtime_graph=self.graph,
            **(arguments | overrides))

    def test_virtual_order_does_not_change_runtime_inventory(self):
        child = digest("child")
        self.plan["candidates"].append({"package": "remote-dev", "version_id": 124, "digest": child,
                                        "tags": [], "status": "CANDIDATE", "deletion_order": 2})
        self.inventory["remote-dev"][child] = {"version_id": 124, "tags": ()}
        self.graph["incoming_from"][child] = {self.root}
        before = copy.deepcopy(self.inventory)
        visited = []
        result = self.execute(selection=[124, 123], report=lambda _, row: visited.append(row["version_id"]))
        self.assertEqual(result, {"deleted": 0, "would_retire": 2, "skipped": 0})
        self.assertEqual(visited, [123, 124])
        self.assertEqual(self.inventory, before)

    def test_invalid_scope_and_rehearsal_transport_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "no write transport"):
            self.execute(request=lambda *_: self.fail("unexpected write transport"))
        with self.assertRaisesRegex(ValueError, "Runtime-only"):
            self.execute(package="remote-dev-base")
        self.inventory["remote-dev-base"] = {}
        with self.assertRaisesRegex(ValueError, "Runtime-only"):
            self.execute()

    def test_changed_inventory_and_referrers_stop_the_rehearsal(self):
        with self.assertRaisesRegex(ValueError, "inventory changed"):
            self.execute(fresh=lambda: {"remote-dev": {}})
        with self.assertRaisesRegex(ValueError, "referrer evidence changed"):
            self.execute(check_referrers=lambda _: False)
        with self.assertRaisesRegex(ValueError, "publisher is active"):
            self.execute(check_quiet=lambda: retirement.require(False, "publisher is active"))

    def test_periodic_transport_requires_activation_and_exact_scheduled_context(self):
        env = {
            "GHCR_RUNTIME_PERIODIC_ENABLED": "true",
            "GITHUB_REPOSITORY": retirement.REPOSITORY,
            "GITHUB_EVENT_NAME": "schedule",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_WORKFLOW_REF": f"{retirement.REPOSITORY}/.github/workflows/ghcr-simulation.yml@refs/heads/main",
            "GITHUB_SHA": self.plan["revision"],
        }
        def unexpected(*_):
            self.fail("unexpected write transport")

        for key in env:
            with self.subTest(key=key), patch.dict("os.environ", env | {key: ""}, clear=True):
                with self.assertRaisesRegex(ValueError, "requires activation"):
                    self.execute(periodic=True, rehearsal=False, request=unexpected, registry_absent=unexpected)

        live = copy.deepcopy(self.inventory)
        operations = []

        def request(method, version_id):
            operations.append((method, version_id))
            if method == "DELETE":
                del live["remote-dev"][self.root]
                return 204
            return 404

        with patch.dict("os.environ", env, clear=True):
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                self.execute(periodic=True, rehearsal=False, request=unexpected, registry_absent=unexpected,
                             fresh=lambda: {"remote-dev": {}})
            budget = iter((None, None, ValueError("insufficient API quota")))
            def exhaust_during_preflight(_):
                failure = next(budget)
                if failure:
                    raise failure
            with self.assertRaisesRegex(ValueError, "insufficient API quota"):
                self.execute(periodic=True, rehearsal=False, request=unexpected, registry_absent=unexpected,
                             wait_budget=exhaust_during_preflight)
            result = self.execute(periodic=True, rehearsal=False, request=request,
                                  registry_absent=lambda digest: digest not in live["remote-dev"],
                                  fresh=lambda: copy.deepcopy(live))
        self.assertEqual(result, {"deleted": 1, "skipped": 0})
        self.assertEqual(operations, [("DELETE", 123), ("GET", 123)])

    def test_a_rehearsal_plan_cannot_be_applied_with_a_self_calculated_hash(self):
        payload = {key: value for key, value in self.plan.items() if key != "generated_at"}
        approved = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.plan["plan_sha256"] = approved
        with self.assertRaisesRegex(ValueError, "invalid lifecycle plan hash"):
            self.execute(approved=approved, rehearsal=False,
                          request=lambda *_: self.fail("unexpected write"))


class LifecycleApplyTests(unittest.TestCase):
    def test_quota_waits_for_reset_and_rechecks_before_continuing(self):
        states = iter([{"resources": {"core": {"remaining": 1, "limit": 5000, "reset": 110}}},
                       {"resources": {"core": {"remaining": 5000, "limit": 5000, "reset": 3700}}}])
        waits = []
        retirement.wait_for_request_budget(lambda *args: next(states), {"remote-dev": {}},
                                           now=lambda: 100, sleep=waits.append)
        self.assertEqual(waits, [12])

    def test_periodic_budget_does_not_wait_for_hourly_reset(self):
        quota = {"resources": {"core": {"remaining": 1, "limit": 1000, "reset": 3700}}}
        with self.assertRaisesRegex(ValueError, "stop before the next retirement"):
            retirement.wait_for_request_budget(lambda *args: quota, {"remote-dev": {}},
                                               wait=False, sleep=lambda _: self.fail("unexpected wait"))

    def test_budget_is_checked_before_each_delete_and_inventory_refreshed(self):
        plan, inventory, graph, root = fixture()
        actual = copy.deepcopy(inventory)
        events = []
        def request(method, version_id):
            events.append(method)
            if method == 'DELETE':
                del actual['remote-dev'][root]
                return 204
            return 404
        retirement.apply_lifecycle_batch(plan, plan['plan_sha256'], [123], inventory, graph,
            lambda: (events.append('inventory') or copy.deepcopy(actual)), lambda: None,
            lambda: None, lambda _: True, request, lambda _: True,
            wait_budget=lambda _: events.append('budget'))
        self.assertEqual(events.count('budget'), 2)
        self.assertIn('inventory', events[events.index('DELETE') + 1:])

    def run_batch(self, plan, inventory, graph, selected, request, **overrides):
        retirement.apply_lifecycle_batch(
            plan, overrides.get('approved', plan['plan_sha256']), selected, inventory, graph,
            overrides.get('fresh', lambda: copy.deepcopy(inventory)),
            overrides.get('quiet', lambda: None), overrides.get('pins', lambda: None),
            overrides.get('referrers', lambda digest: True), request,
            overrides.get('absent', lambda digest: True),
            report=overrides.get('report', lambda phase, row: None))

    def test_exact_selected_root_readback_and_preservation(self):
        plan, inventory, graph, root = fixture()
        original = copy.deepcopy(inventory)
        actual = copy.deepcopy(inventory)
        calls = []
        def request(method, version_id):
            calls.append((method, version_id))
            if method == 'DELETE':
                del actual['remote-dev'][root]
                return 204
            return 404
        phases = []
        self.run_batch(plan, original, graph, [123], request, fresh=lambda: copy.deepcopy(actual),
                       report=lambda phase, row: phases.append((phase, row['version_id'])))
        self.assertEqual(calls, [('DELETE', 123), ('GET', 123)])
        self.assertEqual(phases, [('DELETE HTTP 204', 123), ('verified absent', 123)])
        self.assertEqual(actual['remote-dev-base'], original['remote-dev-base'])

    def test_base_parent_and_child_are_retired_in_dependency_order(self):
        parent, child = digest('base-parent'), digest('base-child')
        rows = [dict(package='remote-dev-base', version_id=version_id, digest=d,
                     tags=[], status='CANDIDATE', reason='older-than-30-days',
                     object_type='oci-index' if d == parent else 'image-manifest', deletion_order=order)
                for d, version_id, order in ((parent, 200, 1), (child, 201, 2))]
        plan = dict(schema=2, revision='a' * 40,
                    summary={'remote-dev-base': {'graph_complete': True}},
                    candidates=rows, protected=[], hold=[])
        plan['plan_sha256'] = hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        plan['generated_at'] = '2026-01-01T00:00:00Z'
        inventory = {'remote-dev': {}, 'remote-dev-base': {
            parent: {'version_id': 200, 'tags': ()}, child: {'version_id': 201, 'tags': ()}}}
        actual = copy.deepcopy(inventory)
        dependencies = {'incoming_from': {parent: set(), child: {parent}},
                        'artifacts_for': {}, 'subject_of': {}}
        calls = []
        def request(method, version_id):
            calls.append((method, version_id))
            if method == 'DELETE':
                del actual['remote-dev-base'][parent if version_id == 200 else child]
                return 204
            return 404
        retirement.apply_lifecycle_batch(plan, plan['plan_sha256'], [201, 200], inventory,
            dependencies, lambda: copy.deepcopy(actual), lambda: None, lambda: None,
            lambda _: True, request, lambda _: True, package='remote-dev-base')
        self.assertEqual(calls, [('DELETE', 200), ('GET', 200), ('DELETE', 201), ('GET', 201)])

    def test_reopened_pr_and_its_child_are_skipped_independently(self):
        parent, child, other = (digest(name) for name in ('reopened', 'child', 'independent'))
        rows = [dict(package='remote-dev', version_id=i, digest=d, tags=[], status='CANDIDATE',
                     reason='older-than-30-days', object_type='image-manifest', deletion_order=i)
                for i, d in ((1, parent), (2, child), (3, other))]
        plan = dict(schema=2, revision='a' * 40, summary={'remote-dev': {'graph_complete': True}},
                    candidates=rows, protected=[], hold=[])
        plan['plan_sha256'] = hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        plan['generated_at'] = '2026-01-01T00:00:00Z'
        inventory = {'remote-dev': {d: {'version_id': i, 'tags': ()}
                                    for i, d in ((1, parent), (2, child), (3, other))},
                     'remote-dev-base': {}}
        actual = copy.deepcopy(inventory)
        graph = {'incoming_from': {parent: set(), child: {parent}, other: set()},
                 'artifacts_for': {}, 'subject_of': {}}
        calls = []
        def request(method, version_id):
            calls.append((method, version_id))
            if method == 'DELETE':
                del actual['remote-dev'][other]
                return 204
            return 404
        retirement.apply_lifecycle_batch(plan, plan['plan_sha256'], [1, 2, 3], inventory,
            graph, lambda: copy.deepcopy(actual), lambda: None, lambda: None, lambda _: True,
            request, lambda _: True, check_candidate=lambda row: row['digest'] != parent)
        self.assertEqual(calls, [('DELETE', 3), ('GET', 3)])
        self.assertEqual(set(actual['remote-dev']), {parent, child})

    def test_skipped_attestation_preserves_subject_and_independent_candidate_proceeds(self):
        subject, att, external, other = (digest(name) for name in ('subject', 'att', 'external', 'other'))
        rows = [dict(package='remote-dev', version_id=i, digest=d, tags=[], status='CANDIDATE',
                     reason='older-than-30-days', object_type='image-manifest', deletion_order=i)
                for i, d in ((1, subject), (2, att), (3, other))]
        plan = dict(schema=2, revision='a' * 40, summary={'remote-dev': {'graph_complete': True}},
                    candidates=rows, protected=[], hold=[])
        plan['plan_sha256'] = hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        plan['generated_at'] = '2026-01-01T00:00:00Z'
        inventory = {'remote-dev': {d: {'version_id': i, 'tags': ()}
                                    for i, d in ((1, subject), (2, att), (3, other), (4, external))},
                     'remote-dev-base': {}}
        actual = copy.deepcopy(inventory)
        graph = {'incoming_from': {subject: set(), att: {external}, other: set()},
                 'artifacts_for': {subject: {att}}, 'subject_of': {att: subject}}
        calls = []
        def request(method, version_id):
            calls.append((method, version_id))
            if method == 'DELETE':
                del actual['remote-dev'][other]
                return 204
            return 404
        result = retirement.apply_lifecycle_batch(plan, plan['plan_sha256'], [1, 2, 3], inventory,
            graph, lambda: copy.deepcopy(actual), lambda: None, lambda: None,
            lambda _: True, request, lambda _: True)
        self.assertEqual(calls, [('DELETE', 3), ('GET', 3)])
        self.assertEqual(result, {'deleted': 1, 'skipped': 2})

    def test_retained_attestation_skips_only_its_subject(self):
        plan, inventory, graph, root = fixture()
        graph['artifacts_for'][root].add(digest('retained-attestation'))
        calls = []
        result = retirement.apply_lifecycle_batch(plan, plan['plan_sha256'], [123], inventory,
            graph, lambda: copy.deepcopy(inventory), lambda: None, lambda: None,
            lambda _: True, lambda *args: calls.append(args), lambda _: True)
        self.assertEqual(calls, [])
        self.assertEqual(result, {'deleted': 0, 'skipped': 1})

    def test_delayed_readback_repeats_get_only(self):
        plan, inventory, graph, root = fixture()
        actual = copy.deepcopy(inventory)
        calls = []
        def request(method, vid):
            calls.append(method)
            if method == "DELETE":
                del actual["remote-dev"][root]
                return 204
            return 200 if len(calls) == 2 else 404
        registry = iter((False, True))
        with patch.object(retirement.time, "sleep"):
            self.run_batch(plan, inventory, graph, [123], request,
                           fresh=lambda: copy.deepcopy(actual), absent=lambda digest: next(registry))
        self.assertEqual(calls, ["DELETE", "GET", "GET", "GET"])

    def test_rejects_bad_hash_and_unknown_ids(self):
        for variant in ('hash', 'selection'):
            with self.subTest(variant=variant):
                plan, inventory, graph, root = fixture()
                calls = []
                with self.assertRaises(ValueError):
                    self.run_batch(plan, inventory, graph, [999 if variant == 'selection' else 123],
                                   lambda *args: calls.append(args),
                                   approved='0' * 64 if variant == 'hash' else plan['plan_sha256'])
                self.assertEqual(calls, [])

    def test_rejects_drift_referrers_and_failed_delete_without_retry(self):
        for variant in ('drift', 'referrers', 'delete'):
            with self.subTest(variant=variant):
                plan, inventory, graph, root = fixture()
                calls = []
                changed = copy.deepcopy(inventory)
                changed['remote-dev'][root]['tags'] = ('changed',)
                def request(method, version_id):
                    calls.append((method, version_id))
                    return 500
                with self.assertRaises(ValueError):
                    self.run_batch(plan, inventory, graph, [123], request,
                                   fresh=(lambda: changed if variant == 'drift' else copy.deepcopy(inventory)),
                                   referrers=lambda digest: variant != 'referrers')
                self.assertEqual(calls, [('DELETE', 123)] if variant == 'delete' else [])


if __name__ == '__main__':
    unittest.main()
