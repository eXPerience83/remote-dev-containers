#!/usr/bin/env python3
"""One-off, owner-authorized check of two already reviewed Runtime versions."""
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

# Temporary guard supplies the two narrowly checked orphan exceptions.
import ghcr_retirement as guard
import ghcr_runtime_graph as graph

sys.modules.pop('ghcr_retirement', None)
sys.path.insert(0, 'reviewed/scripts')
spec = importlib.util.spec_from_file_location('reviewed_planner', 'reviewed/scripts/ghcr-cleanup-plan.py')
planner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planner)
TARGETS = {
    1113251684: ('sha256:2a92b9a86701c47db1c30d642530bbc24bc0c1ebabf9b6905539cb6c62259ea5', 'candidate-pr-116-b31e96e48f2e'),
    1113277452: ('sha256:b79b1baf79a6e137206a97dd2ffa79361056a23f86b0ba5b2334e2d952d707f8', 'candidate-pr-116-f216191cfd4f'),
}
MAIN_SHA = '580471fa0d72fe798923e777a9a6a8a27aa7bbde'
WRITERS = ('publish-edge-amd64.yml', 'release-stable-amd64.yml',
           'publish-pr-candidate-worker-amd64.yml', 'publish-pr-candidate-amd64.yml')

def read_json(args, timeout, label):
    try:
        out = subprocess.run(args, timeout=timeout, check=True, capture_output=True, text=True)
        return json.loads(out.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError(f'{label} failed') from None

def main():
    guard.require(os.environ.get('GITHUB_REPOSITORY') == guard.REPOSITORY
                  and os.environ.get('GITHUB_REF') == guard.TEMP_REF
                  and os.environ.get('GITHUB_ACTOR') == guard.OWNER
                  and os.environ.get('GHCR_TRIGGERING_ACTOR') == guard.OWNER
                  and os.environ.get('GITHUB_RUN_ATTEMPT') == '1', 'untrusted dispatch')
    run_id = int(os.environ['GITHUB_RUN_ID'])
    revision = os.environ['GITHUB_SHA']
    auth = graph.pull_token()
    endpoint = 'users/eXPerience83/packages/container/remote-dev/versions/'
    before = read_json(['gh', 'api', 'rate_limit'], 30, 'rate limit')['resources']['core']['remaining']
    guard.require(before >= 250, 'insufficient request budget')
    for vid, (digest, tag) in TARGETS.items():
        guard.quiet(read_json, revision, run_id)
        for workflow in WRITERS:
            state = read_json(['gh', 'api', f'repos/{guard.REPOSITORY}/actions/workflows/{workflow}'],
                              30, 'writer state').get('state')
            guard.require(state == 'disabled_manually', 'writer not disabled; stop')
        main_ref = read_json(['gh', 'api', 'repos/eXPerience83/remote-dev-containers/git/ref/heads/main'], 30, 'main')
        guard.require(main_ref.get('object', {}).get('sha') == MAIN_SHA, 'main changed')
        pr = read_json(['gh', 'api', 'repos/eXPerience83/remote-dev-containers/pulls/116'], 30, 'PR')
        guard.require(pr.get('state') == 'closed' and pr.get('merged_at'), 'PR state changed')
        version = read_json(['gh', 'api', endpoint + str(vid)], 30, 'version')
        created = datetime.fromisoformat(version['created_at'].replace('Z', '+00:00'))
        guard.require(version.get('id') == vid and version.get('name') == digest
                      and version.get('metadata', {}).get('container', {}).get('tags') == [tag]
                      and (datetime.now(timezone.utc) - created).days > 30, 'identity changed')
        guard.require(digest not in planner.PRESERVED_RUNTIME_PINS, 'target is pinned')
        guard.verify_protected(planner.PRESERVED_RUNTIME_PINS, lambda d: graph.fetch_manifest(d, auth))
        # The complete graph in the previous private plan had no incoming links.
        # Since that plan, no new Runtime versions may have been published.
        recent = read_json(['gh', 'api', endpoint.rstrip('/') + '?per_page=100&state=active'], 30, 'recent versions')
        guard.require(isinstance(recent, list) and len(recent) == 100
                      and all(x.get('created_at', '') < '2026-12-24T04:06:36Z' for x in recent),
                      'new versions require graph review')
        status, headers, body = graph.get('/v2/experience83/remote-dev/tags/list?n=10000', auth, 'application/json')
        guard.require(status == 200 and not headers.get('Link'), 'tag listing unavailable or incomplete')
        listed = json.loads(body)
        guard.require(isinstance(listed.get('tags'), list), 'invalid tag listing')
        refs = graph.referrer_state(digest, listed['tags'], auth)
        guard.require(refs in guard.ABSENT_REFERRERS, 'referrers changed')
        guard.quiet(read_json, revision, run_id)
        guard.require(planner.lifecycle_request('DELETE', vid) == 204, 'DELETE not confirmed; stop')
        print(f'DELETE 204: {vid}', flush=True)
        guard.require(planner.lifecycle_request('GET', vid) == 404, 'version remains; stop')
        guard.require(graph.get(f'/v2/experience83/remote-dev/manifests/{digest}', auth, graph.ACCEPT)[0] == 404,
                      'manifest remains; stop')
        guard.verify_protected(planner.PRESERVED_RUNTIME_PINS, lambda d: graph.fetch_manifest(d, auth))
        print(f'Verified absent: {vid}', flush=True)
    after = read_json(['gh', 'api', 'rate_limit'], 30, 'rate limit')['resources']['core']['remaining']
    print(f'Core API requests consumed: {before - after}', flush=True)

if __name__ == '__main__':
    main()
