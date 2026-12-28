"""Read-only publication preflight. No credentials, dispatch, polling or writes."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import importlib
import json
import re

OWNER = 16572400
APP = 367443821
SOURCE_REPOSITORY = 1484505019
SOURCE_WORKFLOW = 443791133
WORKFLOWS = {
    ("Remote", "edge"): "publish-edge-amd64.yml",
    ("Remote", "stable"): "release-stable-amd64.yml",
    ("News", "edge"): "publish-edge-amd64.yml",
    ("News", "beta"): "publish-beta-amd64.yml",
    ("News", "stable"): "publish-stable-amd64.yml",
}
REPOSITORY = {"Remote": "remote-dev-containers", "News": "news-bulletin-playlist"}
REPOSITORY_IDS = {"Remote": 1309214441, "News": 1348500883}
WORKFLOW_IDS = {
    ("Remote", "edge"): 318911668,
    ("Remote", "stable"): 436266769,
    ("News", "edge"): 348245628,
    ("News", "beta"): 410614557,
    ("News", "stable"): 348224486,
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


@dataclass(frozen=True)
class Request:
    consumer: str
    channel: str
    revision: str
    run: int
    images: tuple[str, ...]
    sources: tuple[tuple[str, str], ...]
    policy_sha256: str
    candidate_sha256: str

    def fingerprint(self):
        return hashlib.sha256(json.dumps(vars(self), sort_keys=True).encode()).hexdigest()


def validate(request, run, main, observed_images, observed_sha256, *, observed_policy, now, accepted_edge=None):
    """Use the original owner run and immutable image identities, including at resume."""
    workflow = WORKFLOWS[request.consumer, request.channel]
    require(type(request.run) is int and request.run > 0 and run["id"] == request.run
            and run["repository"]["id"] == run["head_repository"]["id"] == REPOSITORY_IDS[request.consumer]
            and run["workflow_id"] == WORKFLOW_IDS[request.consumer, request.channel]
            and run["status"] == "in_progress" and run["run_attempt"] == 1
            and run["actor"]["id"] == run["triggering_actor"]["id"] == OWNER
            and run["event"] == "workflow_dispatch" and run["head_branch"] == "main"
            and run["head_repository"]["full_name"] == "eXPerience83/" + REPOSITORY[request.consumer]
            and run["path"].split("@")[0] == ".github/workflows/" + workflow, "Invalid owner dispatch")
    created = datetime.fromisoformat(run["created_at"])
    require(created.tzinfo and now.tzinfo and timedelta(0) <= now - created <= timedelta(hours=24),
            "Stale publication")
    require(re.fullmatch("[a-f0-9]{40}", request.revision)
            and request.revision == run["head_sha"] == main, "Main changed")
    # Historical Remote requests bind Base and Runtime, current ones Runtime only.
    require(isinstance(request.images, tuple)
            and len(request.images) in ((1, 2) if request.consumer == "Remote" else (1,))
            and observed_images == request.images and all(
                isinstance(digest, str) and re.fullmatch("sha256:[a-f0-9]{64}", digest)
                for digest in request.images),
            "Candidate changed")
    require(re.fullmatch("[a-f0-9]{64}", request.policy_sha256) and request.policy_sha256 == observed_policy
            and re.fullmatch("[a-f0-9]{64}", request.candidate_sha256)
            and request.candidate_sha256 == observed_sha256, "Evidence changed")
    require(request.sources and request.sources == tuple(sorted(set(request.sources)))
            and all(re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", name)
                    and re.fullmatch(r"[0-9][A-Za-z0-9.+:~-]*", version)
                    for name, version in request.sources),
            "Expected exact, distinct source pairs")
    if request.consumer == "Remote" and request.channel == "stable":
        require(isinstance(accepted_edge, (list, tuple)) and len(accepted_edge) == 2
                and accepted_edge[0] == request.revision and isinstance(accepted_edge[1], (list, tuple))
                and tuple(accepted_edge[1]) == request.images, "Accepted Edge differs")


def ubuntu_coverage(pairs, *, retrieve=None):
    """Bind the required pairs to the published manifests checked in this pass.

    An unavailable catalog or asset is an error, never a request to acquire it.
    The caller must supply the already reviewed archive-required scope.
    """
    archive = importlib.import_module("check-ubuntu-source-archive")
    required = set(pairs)
    require(required and len(required) == len(pairs), "Empty or repeated source identity")
    evidence = {}
    report = archive.compare(required, retrieve=archive.fetch if retrieve is None else retrieve,
                             verified_manifests=evidence)
    require(report["status"] in ("matched", "unmatched"), "Unverified public source coverage")
    require(required - evidence.keys() == set(map(tuple, report["unmatched_pairs"])),
            "Source coverage differs from verified manifests")
    return evidence


def assess(request, run, main, images, candidate, catalog, approved, *,
           observed_policy, now, accepted_edge=None, active=(), partial=False,
           outstanding=None, receipt=None, app_available=True):
    """Decide the next read-only phase; callers must authenticate run and evidence first.

    Catalog maps exact pairs to verified manifest hashes. Approved supplies only the
    independently reviewed missing pairs for this operation. No state here can publish.
    """
    validate(request, run, main, images, candidate, observed_policy=observed_policy,
             now=now, accepted_edge=accepted_edge)
    require(not active, "Concurrent operation or writer")
    require(not partial, "Reconcile interrupted promotion from original evidence")
    require(all(re.fullmatch("[a-f0-9]{64}", digest)
                for evidence in (catalog, approved) for digest in evidence.values()),
            "Invalid catalog or approval evidence")
    missing = set(request.sources) - catalog.keys()
    if outstanding is not None:
        requested = tuple(outstanding["missing"])
        before = outstanding["covered"]
        require(request.consumer == "Remote" and outstanding["request"] == request.fingerprint()
                and type(outstanding["run"]) is int and outstanding["run"] > 0
                and 0 < len(requested) <= 5 and tuple(sorted(set(requested))) == requested
                and set(requested) <= approved.keys()
                and set(requested) == set(request.sources) - before.keys()
                and before.keys() <= set(request.sources), "Mismatched recovery")
        require(all(catalog.get(k) == v for k, v in before.items()), "Prior coverage changed")
        if receipt is None:
            return "wait-for-exact-receipt", ()
        require(receipt["run"] == outstanding["run"]
                and receipt["request"] == request.fingerprint()
                and receipt["actor"] == APP and receipt["attempt"] == 1
                and receipt["triggering_actor"] == APP
                and receipt["repository"] == receipt["head_repository"] == SOURCE_REPOSITORY
                and receipt["workflow"] == SOURCE_WORKFLOW
                and receipt["path"] == ".github/workflows/archive-ubuntu.yml"
                and receipt["branch"] == "main" and receipt["event"] == "workflow_dispatch"
                and receipt["status"] == "success" and receipt["evidence_valid"] is True
                and tuple(receipt["recovered"]) == requested
                and receipt["catalog"] == catalog, "Unverified or expired recovery")
        require(not missing and all(catalog.get(k) == approved[k] for k in requested),
                "Partial or unexpected recovery")
    else:
        require(receipt is None, "Unsolicited recovery")
    if not missing:
        return "revalidate-all-publication-gates", ()
    delta = tuple(sorted(missing))
    if request.consumer == "News":
        # Debian still uses grouped acceptance, exact subset authorization and
        # one manual owner dispatch per batch. Never grant that scope to the App.
        return "debian-owner-batch", delta
    if not app_available or len(delta) > 5 or not missing <= approved.keys():
        return "manual-recovery-review", delta
    return "request-bounded-app-recovery", delta
