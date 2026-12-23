#!/usr/bin/env python3
"""Tests for the strictly selected, simulated lifecycle retirement path."""
import copy
import hashlib
import json
import unittest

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


class LifecycleApplyTests(unittest.TestCase):
    def run_batch(self, plan, inventory, graph, selected, request, **overrides):
        retirement.apply_lifecycle_batch(
            plan, overrides.get('approved', plan['plan_sha256']), selected, inventory, graph,
            overrides.get('fresh', lambda: copy.deepcopy(inventory)),
            overrides.get('quiet', lambda: None), overrides.get('pins', lambda: None),
            overrides.get('referrers', lambda digest: True), request,
            overrides.get('absent', lambda digest: True))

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
        self.run_batch(plan, original, graph, [123], request, fresh=lambda: copy.deepcopy(actual))
        self.assertEqual(calls, [('DELETE', 123), ('GET', 123)])
        self.assertEqual(actual['remote-dev-base'], original['remote-dev-base'])

    def test_rejects_bad_hash_unknown_ids_and_dependency(self):
        for variant in ('hash', 'selection', 'incoming', 'attestation'):
            with self.subTest(variant=variant):
                plan, inventory, graph, root = fixture()
                calls = []
                if variant == 'incoming':
                    graph['incoming_from'][root].add(digest('parent'))
                if variant == 'attestation':
                    graph['artifacts_for'][root].add(digest('attestation'))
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
