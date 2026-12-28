"""Dry-run of the one-dispatch contract. No credentials, dispatch, polling or writes."""
from dataclasses import dataclass
import hashlib
import json
import re

OWNER = 16572400
APP = 367443821
WORKFLOWS = {
    ("Remote", "edge"): "publish-edge-amd64.yml",
    ("Remote", "stable"): "release-stable-amd64.yml",
    ("News", "edge"): "publish-edge-amd64.yml",
    ("News", "beta"): "publish-beta-amd64.yml",
    ("News", "stable"): "publish-stable-amd64.yml",
}
REPOSITORY = {"Remote": "remote-dev-containers", "News": "news-bulletin-playlist"}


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


def validate(request, run, main, observed_images, observed_sha256, *, accepted_edge=None):
    """Use the original owner run and immutable image identities, including at resume."""
    workflow = WORKFLOWS[request.consumer, request.channel]
    require(request.run > 0 and run["id"] == request.run and run["run_attempt"] == 1
            and run["actor"]["id"] == run["triggering_actor"]["id"] == OWNER
            and run["event"] == "workflow_dispatch" and run["head_branch"] == "main"
            and run["head_repository"]["full_name"] == "eXPerience83/" + REPOSITORY[request.consumer]
            and run["path"] == ".github/workflows/" + workflow, "Invalid owner dispatch")
    require(re.fullmatch("[a-f0-9]{40}", request.revision)
            and request.revision == run["head_sha"] == main, "Main changed")
    require(len(request.images) == (2 if request.consumer == "Remote" else 1)
            and observed_images == request.images and all(
                re.fullmatch("sha256:[a-f0-9]{64}", digest) for digest in request.images),
            "Candidate changed")
    require(re.fullmatch("[a-f0-9]{64}", request.policy_sha256)
            and re.fullmatch("[a-f0-9]{64}", request.candidate_sha256)
            and request.candidate_sha256 == observed_sha256, "Evidence changed")
    require(request.sources and request.sources == tuple(sorted(set(request.sources))),
            "Expected exact, distinct source pairs")
    if request.consumer == "Remote" and request.channel == "stable":
        require(accepted_edge == (request.revision, request.images), "Accepted Edge differs")


def assess(request, run, main, images, candidate, catalog, approved, *,
           accepted_edge=None, active=(), partial=False, outstanding=None, receipt=None):
    """Decide the next read-only phase; callers must authenticate run and evidence first.

    Catalog maps exact pairs to verified manifest hashes. Approved supplies only the
    independently reviewed missing pairs for this operation. No state here can publish.
    """
    validate(request, run, main, images, candidate, accepted_edge=accepted_edge)
    require(not active, "Concurrent operation or writer")
    require(not partial, "Reconcile interrupted promotion from original evidence")
    require(all(re.fullmatch("[a-f0-9]{64}", digest) for digest in catalog.values()),
            "Invalid catalog evidence")
    missing = set(request.sources) - catalog.keys()
    if outstanding is not None:
        require(outstanding["request"] == request.fingerprint()
                and outstanding["run"] > 0, "Mismatched recovery")
        if receipt is None:
            return "wait-for-exact-receipt", ()
        require(request.consumer == "Remote" and receipt["run"] == outstanding["run"]
                and receipt["request"] == request.fingerprint()
                and receipt["actor"] == APP and receipt["attempt"] == 1
                and receipt["status"] == "success" and receipt["evidence_valid"]
                and receipt["catalog"] == catalog, "Unverified or expired recovery")
        require(not missing and set(outstanding["missing"]) <= set(request.sources)
                and all(catalog.get(k) == approved.get(k) for k in outstanding["missing"]),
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
    if len(delta) > 5 or not missing <= approved.keys():
        return "manual-recovery-review", delta
    return "request-bounded-app-recovery", delta
