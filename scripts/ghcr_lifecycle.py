"""Deterministic lifecycle retention classifier and plan builder for GHCR."""

import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

import ghcr_runtime_graph as graph

RETENTION_DAYS = 30

PROTECTED = "PROTECTED"
CANDIDATE = "CANDIDATE"
HOLD = "HOLD"

PACKAGES = ("remote-dev-base", "remote-dev")


@dataclass(frozen=True)
class RetentionPolicy:
    runtime: str
    base: str | None
    grace: timedelta | None
    edge_count: int = 2
    simulation: bool = True


CURRENT = RetentionPolicy("remote-dev", "remote-dev-base", timedelta(days=RETENTION_DAYS), simulation=False)
REMOTE_PROPOSAL = RetentionPolicy("remote-dev", None, CURRENT.grace)
NEWS_PROPOSAL = RetentionPolicy("news-bulletin-playlist", None, CURRENT.grace)
# The one-off selection is diagnostic here. The scheduled job always uses REMOTE_PROPOSAL.
CHANNEL_REVIEW = RetentionPolicy("remote-dev", "remote-dev-base", None)
ABSENT_REFERRERS = {"api-empty", "fallback-empty"}
# A double 404 needs the additional pin and observed-graph checks below.

STABLE_TAG_RE = re.compile(r"^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
BETA_TAG_RE = re.compile(
    r"^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-[A-Za-z0-9.-]+$"
)
SHA_TAG_RE = re.compile(r"^sha-([0-9a-f]{40})$")
PR_CANDIDATE_TAG_RE = re.compile(r"^candidate-pr-([1-9][0-9]*)-([0-9a-f]{12})$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

CHANNEL_ALIASES = {
    "remote-dev": {
        "stable": "stable-release",
        "stable-amd64": "stable-release",
        "latest": "stable-release",
        "beta": "beta-release",
        "beta-amd64": "beta-release",
        "edge": "current-edge",
        "edge-amd64": "current-edge",
        "dev": "current-dev",
        "dev-amd64": "current-dev",
    },
    "remote-dev-base": {
        "stable": "stable-release",
        "stable-amd64": "stable-release",
        "latest": "stable-release",
        "beta": "beta-release",
        "beta-amd64": "beta-release",
        "edge": "current-edge",
        "edge-amd64": "current-edge",
    },
}

REASON_PRIORITY = {
    "stable-release": 100,
    "beta-release": 95,
    "version-tag": 94,
    "current-edge": 90,
    "current-dev": 85,
    "deployment-pin": 80,
    "rollback-pin": 75,
    "open-pr": 70,
    "edge-retention-window": 65,
    "pr-retention-window": 60,
    "required-base-image": 55,
    "retained-parent-reference": 50,
}


def parse_iso_datetime(value):
    """Parse an ISO-8601 UTC timestamp into a timezone-aware datetime."""
    if not isinstance(value, str) or not value:
        raise ValueError("missing or invalid ISO timestamp")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_inventory_details(pages):
    """Validate paginated GHCR package version rows and preserve timestamps."""
    if not isinstance(pages, list) or not pages:
        raise ValueError("invalid inventory pages")
    records = {}
    ids = set()
    tags = {}
    for page in pages:
        if not isinstance(page, list) or len(page) > 100:
            raise ValueError("invalid inventory page")
        for row in page:
            if not isinstance(row, dict):
                raise ValueError("invalid version record")
            version_id = row.get("id")
            digest = row.get("name")
            metadata = row.get("metadata")
            container = metadata.get("container") if isinstance(metadata, dict) else None
            aliases = container.get("tags") if isinstance(container, dict) else None
            if (
                type(version_id) is not int
                or version_id <= 0
                or not isinstance(digest, str)
                or not DIGEST_RE.fullmatch(digest)
            ):
                raise ValueError("invalid version identity")
            if not isinstance(aliases, list) or not all(
                isinstance(t, str) and t for t in aliases
            ):
                raise ValueError("invalid version tags")
            if version_id in ids or digest in records:
                raise ValueError("duplicate version identity")
            created_at = row.get("created_at", "")
            updated_at = row.get("updated_at", "")
            if created_at:
                parse_iso_datetime(created_at)
            if updated_at:
                parse_iso_datetime(updated_at)
            ids.add(version_id)
            records[digest] = {
                "version_id": version_id,
                "digest": digest,
                "tags": tuple(sorted(aliases)),
                "created_at": created_at,
                "updated_at": updated_at,
            }
            for tag in aliases:
                if tag in tags:
                    raise ValueError("duplicate tag in inventory")
                tags[tag] = digest
    if not records:
        raise ValueError("empty inventory")
    return records, tags


def _build_release_sets(releases):
    stable_tags = set()
    beta_tags = set()
    for rel in releases or ():
        if not isinstance(rel, dict) or rel.get("draft") is True:
            continue
        tag = rel.get("tag_name")
        if not isinstance(tag, str) or not tag:
            continue
        if rel.get("prerelease") is True or BETA_TAG_RE.fullmatch(tag):
            beta_tags.add(tag)
        elif STABLE_TAG_RE.fullmatch(tag):
            stable_tags.add(tag)
    return stable_tags, beta_tags


def _build_edge_timeline(edge_runs):
    """Build chronological [(sha, published_dt, iso_str)] from successful Edge runs."""
    by_sha = {}
    for run in edge_runs or ():
        if not isinstance(run, dict):
            continue
        if run.get("status") != "completed" or run.get("conclusion") != "success":
            continue
        sha = run.get("head_sha")
        # updated_at can change when old run artifacts are maintained and is
        # not publication order. Use the immutable run creation timestamp.
        ts = run.get("created_at")
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha) or not ts:
            continue
        dt = parse_iso_datetime(ts)
        prev = by_sha.get(sha)
        if prev is None or dt > prev[0]:
            by_sha[sha] = (dt, ts)
    ordered = sorted(
        ((sha, dt, ts) for sha, (dt, ts) in by_sha.items()),
        key=lambda item: (item[1], item[0]),
    )
    info = {}
    for idx, (sha, dt, ts) in enumerate(ordered):
        if idx == len(ordered) - 1:
            info[sha] = {"role": "current-edge", "superseded_at": None, "superseded_dt": None}
        elif idx == len(ordered) - 2:
            next_dt, next_ts = ordered[idx + 1][1], ordered[idx + 1][2]
            info[sha] = {"role": "rollback-pin", "superseded_at": next_ts, "superseded_dt": next_dt}
        else:
            next_dt, next_ts = ordered[idx + 1][1], ordered[idx + 1][2]
            info[sha] = {"role": "superseded-edge", "superseded_at": next_ts, "superseded_dt": next_dt}
    return info


def _inspect_package_manifests(records, manifests_map):
    """Parse manifest documents once per digest and build graph edges."""
    details = {}
    errors = {}
    children_of = {digest: set() for digest in records}
    incoming_from = {digest: set() for digest in records}
    subject_of = {}
    artifacts_for = {digest: set() for digest in records}

    # Uninventoried manifests can contain dependencies that cannot be mapped to
    # GHCR version IDs; keep the scope incomplete until that mapping is reviewed.
    for digest in set(manifests_map) - set(records):
        errors[digest] = "manifest-not-in-inventory"

    for digest in sorted(set(records) | set(manifests_map)):
        doc = manifests_map.get(digest)
        if doc is None:
            errors[digest] = "manifest-not-inspected"
            continue
        if isinstance(doc, dict) and "__error__" in doc:
            errors[digest] = str(doc["__error__"])
            continue
        try:
            info = graph.manifest_details(doc)
        except ValueError as exc:
            errors[digest] = str(exc)
            continue
        details[digest] = info
        # BuildKit records attestation subjects on the index descriptor, not
        # necessarily in the referenced manifest itself.
        for desc in doc.get("manifests", []):
            annotations = desc.get("annotations", {})
            subject = annotations.get("vnd.docker.reference.digest")
            child = desc.get("digest")
            if subject in records and child in records and subject != child:
                subject_of[child] = subject
                artifacts_for[subject].add(child)
        for child in info["children"]:
            if child not in manifests_map:
                errors[child] = "manifest-not-inspected"
        # Subject links are represented separately as subject -> artifact;
        # treating them as artifact -> subject creates an ordering cycle.
        for child in info["children"] | (info["refs"] - {info["subject"]}):
            if child in records and digest in records and child != digest:
                children_of[digest].add(child)
                incoming_from[child].add(digest)
        if info["subject"] and info["subject"] in records and info["subject"] != digest:
            subject_of[digest] = info["subject"]
            artifacts_for[info["subject"]].add(digest)

    return {
        "details": details,
        "errors": errors,
        "children_of": children_of,
        "incoming_from": incoming_from,
        "subject_of": subject_of,
        "artifacts_for": artifacts_for,
    }


def _set_protection(classifications, digest, reason, ref=None):
    cur = classifications.get(digest)
    if cur is not None and cur["status"] == PROTECTED:
        if ref:
            cur["relevant_references"].add(ref)
        if REASON_PRIORITY.get(reason, 0) > REASON_PRIORITY.get(cur["reason"], 0):
            cur["reason"] = reason
        return
    refs = set(cur["relevant_references"]) if cur else set()
    if ref:
        refs.add(ref)
    classifications[digest] = {
        "status": PROTECTED,
        "reason": reason,
        "relevant_references": refs,
        "had_hold": bool(cur and (cur["status"] == HOLD or cur.get("had_hold"))),
        "pr_number": cur.get("pr_number") if cur else None,
        "lifecycle_event_at": cur.get("lifecycle_event_at") if cur else None,
    }


def _set_hold(classifications, digest, reason, ref=None, pr_number=None):
    cur = classifications.get(digest)
    if cur is not None and cur["status"] == PROTECTED:
        if ref:
            cur["relevant_references"].add(ref)
        cur["had_hold"] = True
        return
    refs = set(cur["relevant_references"]) if cur else set()
    if ref:
        refs.add(ref)
    classifications[digest] = {
        "status": HOLD,
        "reason": reason,
        "relevant_references": refs,
        "had_hold": True,
        "pr_number": pr_number if pr_number is not None else (cur.get("pr_number") if cur else None),
        "lifecycle_event_at": cur.get("lifecycle_event_at") if cur else None,
    }


def _propagate_closure(records, pkg_graph, classifications):
    """Protect all transitive children and subject-linked evidence of PROTECTED/HOLD roots."""
    queue = [
        digest for digest, entry in classifications.items()
        if entry["status"] in {PROTECTED, HOLD}
    ]
    seen = set()
    while queue:
        parent = queue.pop(0)
        if parent in seen:
            continue
        seen.add(parent)
        neighbors = pkg_graph["children_of"].get(parent, set()) | pkg_graph["artifacts_for"].get(parent, set())
        subject = pkg_graph["subject_of"].get(parent)
        if subject:
            neighbors = neighbors | {subject}
        for child in sorted(neighbors):
            if child not in records:
                continue
            cur = classifications.get(child)
            if cur is not None and cur["status"] == HOLD:
                # Preserve the uncertainty instead of relabelling it as a
                # verified dependency when closure traverses a cycle.
                cur["relevant_references"].add(parent)
                queue.append(child)
            elif cur is None or cur["status"] != PROTECTED:
                _set_protection(classifications, child, "retained-parent-reference", ref=parent)
                queue.append(child)
            else:
                cur["relevant_references"].add(parent)


def _classify_tagged_roots(
    package,
    records,
    stable_tags,
    beta_tags,
    edge_info,
    edge_deliveries,
    prs,
    pins,
    policy,
    legacy_publications,
):
    classifications = {}
    aliases_map = CHANNEL_ALIASES[package if package == policy.base else "remote-dev"]
    recent = []
    verified = set(edge_deliveries or ())
    if policy == REMOTE_PROPOSAL:
        # A rebuild may move the same source tag to a different index.
        recent = list(dict.fromkeys(d for _, d in edge_deliveries or ()))[:policy.edge_count]
        if len(recent) != policy.edge_count:
            raise ValueError("Unresolved recent successful Edge delivery")
        if any(d not in records for d in recent):
            raise ValueError("A required Edge digest is absent; do not substitute an older delivery")
        for digest, reason in zip(recent, ("current-edge", "rollback-pin")):
            _set_protection(classifications, digest, reason)
    elif policy != CURRENT:
        by_sha = {tag[4:]: digest for digest, rec in records.items()
                  for tag in rec["tags"] if SHA_TAG_RE.fullmatch(tag)}
        for sha in reversed(edge_info):
            digest = by_sha.get(sha)
            if not digest and policy == CHANNEL_REVIEW:
                raise ValueError("Unresolved recent successful Edge tag")
            if digest and digest not in recent:
                recent.append(digest)
                if len(recent) == policy.edge_count:
                    break
    if policy in (REMOTE_PROPOSAL, CHANNEL_REVIEW):
        tags = {tag: digest for digest, rec in records.items() for tag in rec["tags"]}
        edge_aliases = {tags[t] for t in ("edge", "edge-amd64") if t in tags}
        if len(recent) != 2 or edge_aliases != {recent[0]}:
            raise ValueError("Cannot reconcile two distinct successful Edge deliveries and aliases")
        stable_roots = {digest for tag, digest in tags.items() if STABLE_TAG_RE.fullmatch(tag)}
        if not stable_roots:
            raise ValueError("Missing versioned Stable roots")
        if any(tags[t] not in stable_roots for t in ("stable", "stable-amd64") if t in tags):
            raise ValueError("Unresolved Stable alias")
    newest_pr = {}
    for digest, rec in records.items():
        for tag in rec["tags"]:
            match = PR_CANDIDATE_TAG_RE.fullmatch(tag)
            if policy != CURRENT and match and prs and int(match[1]) in prs:
                number = int(match[1])
                try:
                    created = parse_iso_datetime(rec["created_at"])
                except (KeyError, ValueError):
                    _set_hold(classifications, digest, "missing-created-at")
                    continue
                newest_pr[number] = max(newest_pr.get(number, created), created)

    for digest, rec in sorted(records.items()):
        tags = rec["tags"]
        if digest in pins:
            _set_protection(classifications, digest, "deployment-pin", ref="pinned-digest")

        for tag in tags:
            if tag in ("dev", "dev-amd64") and policy == CHANNEL_REVIEW:
                continue
            # The publisher stages the index by content before moving the channel.
            # A matching alias alone may be an interrupted promotion.
            if (policy == REMOTE_PROPOSAL and tag == "index-sha256-" + digest.removeprefix("sha256:")
                    and any(t.startswith("sha-") and (t[4:], digest) in verified for t in tags)):
                continue
            if policy == REMOTE_PROPOSAL and tag == "latest" and digest not in stable_roots:
                _set_hold(classifications, digest, "unresolved-stable-latest", ref="alias:latest")
            elif tag in aliases_map:
                _set_protection(classifications, digest, aliases_map[tag], ref=f"alias:{tag}")
            elif tag in stable_tags:
                _set_protection(classifications, digest, "stable-release", ref=f"release:{tag}")
            elif tag in beta_tags:
                _set_protection(classifications, digest, "beta-release", ref=f"release:{tag}")
            elif STABLE_TAG_RE.fullmatch(tag) or BETA_TAG_RE.fullmatch(tag):
                _set_protection(classifications, digest, "version-tag", ref=f"tag:{tag}")
            elif policy != CURRENT and re.fullmatch(r"beta-[0-9][A-Za-z0-9.]*-[0-9a-f]{40}", tag):
                _set_protection(classifications, digest, "beta-release", ref=f"tag:{tag}")
            elif (policy.runtime == NEWS_PROPOSAL.runtime and re.fullmatch(r"sha-[0-9a-f]{7}", tag)
                  and re.fullmatch(r"[0-9a-f]{40}", legacy_publications.get(tag, ""))
                  and legacy_publications[tag].startswith(tag[4:])):
                # The historical container workflow used seven hex digits. Only
                # a unique successful run resolves this tag; it was not Edge.
                continue
            elif policy != CURRENT and not (SHA_TAG_RE.fullmatch(tag) or PR_CANDIDATE_TAG_RE.fullmatch(tag)):
                _set_hold(classifications, digest, "unknown-tag", ref=f"tag:{tag}")

        # Check Edge sha-<40hex> and PR candidate-pr-<n>-<sha> tags
        edge_shas = [m.group(1) for tag in tags if (m := SHA_TAG_RE.fullmatch(tag))]
        pr_nums = {int(m.group(1)) for tag in tags if (m := PR_CANDIDATE_TAG_RE.fullmatch(tag))}

        if policy == CURRENT and classifications.get(digest, {}).get("status") == PROTECTED:
            continue
        for sha in edge_shas:
            if policy == CURRENT:
                info = edge_info.get(sha)
                if info and info["role"] in {"current-edge", "rollback-pin"}:
                    _set_protection(classifications, digest, info["role"], ref=f"edge:{sha}")
                continue
            info = (sha, digest) in verified if policy == REMOTE_PROPOSAL else edge_info.get(sha)
            if info and digest in recent:
                reason = "current-edge" if digest == recent[0] else "rollback-pin"
                _set_protection(classifications, digest, reason, ref=f"edge:{sha}")
            elif not info:
                _set_hold(classifications, digest, "unverified-publication", ref=f"edge:{sha}")

        if policy == CURRENT and classifications.get(digest, {}).get("status") == PROTECTED:
            continue
        # The publisher encodes the PR number. Open status is current evidence;
        # historical commit association is unnecessary for older candidates.
        if pr_nums and prs is None:
            _set_hold(classifications, digest, "incomplete-reference-evidence", ref="open-pr-list-unavailable")
            continue
        for pr_num in sorted(pr_nums):
            pr = prs.get(pr_num)
            if isinstance(pr, dict) and pr.get("state") == "open":
                if policy != CURRENT:
                    if not rec.get("created_at") or not pr.get("head", {}).get("sha"):
                        _set_hold(classifications, digest, "unverified-pr-head", pr_number=pr_num)
                        continue
                    if not re.fullmatch(r"[0-9a-f]{40}", pr["head"]["sha"]):
                        _set_hold(classifications, digest, "unverified-pr-head", pr_number=pr_num)
                        continue
                    if f"candidate-pr-{pr_num}-{pr['head']['sha'][:12]}" not in tags:
                        if parse_iso_datetime(rec["created_at"]) < newest_pr[pr_num]:
                            continue
                        _set_hold(classifications, digest, "unverified-pr-head", pr_number=pr_num)
                        continue
                _set_protection(classifications, digest, "open-pr", ref=f"pr:{pr_num}")
                classifications[digest]["pr_number"] = pr_num
            elif policy != CURRENT and (not pr or pr.get("state") != "closed"):
                _set_hold(classifications, digest, "unverified-pr-state", pr_number=pr_num)
            elif policy == CHANNEL_REVIEW and not pr.get("closed_at"):
                _set_hold(classifications, digest, "unverified-pr-state", pr_number=pr_num)

    return classifications


def _protect_required_bases(
    runtime_records,
    runtime_graph,
    runtime_cls,
    base_records,
    base_graph,
    base_cls,
    all_runtime_retained=False,
):
    """Protect Base dependencies of retained Runtime images."""
    retained_runtime = set(runtime_records) if all_runtime_retained else {
        d for d, entry in runtime_cls.items() if entry["status"] in {PROTECTED, HOLD}
    }
    # Index base image manifests by layer tuple and base tags
    base_by_layers = {}
    for b_digest, info in base_graph["details"].items():
        if info["object_type"] == "image-manifest" and info["layers"]:
            base_by_layers.setdefault(info["layers"], set()).add(b_digest)

    base_by_sha_or_ver = {}
    for b_digest, rec in base_records.items():
        for tag in rec["tags"]:
            if SHA_TAG_RE.fullmatch(tag) or STABLE_TAG_RE.fullmatch(tag) or BETA_TAG_RE.fullmatch(tag):
                base_by_sha_or_ver.setdefault(tag, set()).add(b_digest)

    for r_digest in sorted(retained_runtime):
        r_info = runtime_graph["details"].get(r_digest)
        r_rec = runtime_records[r_digest]
        # 1. Tag pairing (sha-<40hex> or release tag)
        for tag in r_rec["tags"]:
            for b_digest in base_by_sha_or_ver.get(tag, ()):
                _set_protection(base_cls, b_digest, "required-base-image", ref=f"runtime:{r_digest}")

        if not r_info:
            continue
        # 2. Explicit base_digest annotation
        if r_info["base_digest"] and r_info["base_digest"] in base_records:
            b_digest = r_info["base_digest"]
            _set_protection(base_cls, b_digest, "required-base-image", ref=f"runtime:{r_digest}")
            for parent in base_graph["incoming_from"].get(b_digest, ()):
                _set_protection(base_cls, parent, "required-base-image", ref=f"runtime:{r_digest}")

        # 3. Layer-prefix matching (Base layers are an exact non-empty prefix of Runtime layers)
        if r_info["object_type"] == "image-manifest" and r_info["layers"]:
            r_layers = r_info["layers"]
            for b_layers, b_digests in base_by_layers.items():
                if len(r_layers) > len(b_layers) and r_layers[: len(b_layers)] == b_layers:
                    for b_digest in b_digests:
                        _set_protection(base_cls, b_digest, "required-base-image", ref=f"runtime:{r_digest}")
                        for parent in base_graph["incoming_from"].get(b_digest, ()):
                            _set_protection(base_cls, parent, "required-base-image", ref=f"runtime:{r_digest}")


def _finalize_package_classifications(
    package,
    records,
    pkg_graph,
    classifications,
    referrers_map,
    graph_complete,
    runtime_graph_complete=True,
    pins_confirmed=False,
):
    """Validate graph and referrer evidence for age-eligible versions."""
    for digest in sorted(records):
        entry = classifications[digest]
        info = pkg_graph["details"].get(digest)
        object_type = info["object_type"] if info else "unknown"

        if entry["status"] == PROTECTED:
            continue

        # Incomplete graph fails closed for any non-protected object
        if not graph_complete or (package == "remote-dev-base" and not runtime_graph_complete):
            classifications[digest] = {
                "status": HOLD,
                "reason": "incomplete-reference-evidence",
                "relevant_references": entry["relevant_references"]
                | ({"graph-incomplete"})
                | ({f"prior-hold:{entry['reason']}"} if entry["status"] == HOLD else set()),
                "pr_number": entry.get("pr_number"),
                "lifecycle_event_at": entry.get("lifecycle_event_at"),
            }
            continue

        if object_type == "unknown":
            classifications[digest] = {
                "status": HOLD,
                "reason": "unknown-object-type",
                "relevant_references": entry["relevant_references"]
                | ({pkg_graph["errors"].get(digest, "unknown")}),
                "pr_number": entry.get("pr_number"),
                "lifecycle_event_at": entry.get("lifecycle_event_at"),
            }
            continue

        if entry["status"] == HOLD:
            continue

        # Check incoming references from non-candidate objects
        incoming = pkg_graph["incoming_from"].get(digest, set())
        non_candidate_parents = {p for p in incoming if classifications[p]["status"] != CANDIDATE}
        if non_candidate_parents:
            _set_protection(
                classifications, digest, "retained-parent-reference", ref=min(non_candidate_parents)
            )
            continue

        # Check OCI referrers evidence before allowing CANDIDATE
        ref_state = (referrers_map or {}).get(digest, "referrers-unverified")
        double_404_confirmed = (ref_state == "api-and-fallback-unavailable"
                                and pins_confirmed and graph_complete)
        if ref_state not in ABSENT_REFERRERS and not double_404_confirmed:
            classifications[digest] = {
                "status": HOLD,
                "reason": "referrers-present" if ref_state in {"referrers-present", "related-tag-present"} else "incomplete-reference-evidence",
                "relevant_references": entry["relevant_references"]
                | {f"referrers:{ref_state}"},
                "pr_number": entry.get("pr_number"),
                "lifecycle_event_at": entry.get("lifecycle_event_at"),
            }
            continue


def _order_candidates(package, records, pkg_graph, classifications):
    """Order candidates so parent indexes/roots are retired before unshared children."""
    cand_digests = sorted(
        d for d, entry in classifications.items() if entry["status"] == CANDIDATE
    )
    cand_set = set(cand_digests)
    depth = {}

    def get_depth(d, visiting=None):
        if d in depth:
            return depth[d]
        visiting = visiting or set()
        if d in visiting:
            return 0
        visiting.add(d)
        parents = (pkg_graph["incoming_from"].get(d, set()) & cand_set)
        if pkg_graph["subject_of"].get(d) in cand_set:
            parents = parents | {pkg_graph["subject_of"][d]}
        val = 0 if not parents else 1 + max(get_depth(p, visiting) for p in parents)
        depth[d] = val
        return val

    ordered = sorted(
        cand_digests,
        key=lambda d: (get_depth(d), records[d]["version_id"], d),
    )
    return ordered


def classify_lifecycle(
    inventories,
    manifests,
    referrers=None,
    graph_complete=None,
    releases=(),
    edge_runs=(),
    edge_deliveries=None,
    prs=None,
    pins=(),
    base_pins=None,
    all_runtime_retained=False,
    latest_main_sha=None,
    now=None,
    revision="",
    policy=CURRENT,
    legacy_publications=None,
    missing_subjects=None,
    partial_promotions=None,
    model_external_confirmation=False,
):
    """Classify the selected package inventory and build a deterministic retention plan."""
    now_dt = parse_iso_datetime(now) if isinstance(now, str) else (now or datetime.now(timezone.utc))
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    now_dt = now_dt.astimezone(timezone.utc)
    generated_at = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    stable_tags, beta_tags = _build_release_sets(releases)
    edge_info = _build_edge_timeline(edge_runs)
    pins_set = set(pins or ())
    runtime, base = policy.runtime, policy.base
    if edge_deliveries is not None and policy != REMOTE_PROPOSAL:
        raise ValueError("Edge delivery receipts are for weekly simulation only")
    if policy == CURRENT and (legacy_publications or missing_subjects or partial_promotions or model_external_confirmation):
        raise ValueError("Simulation evidence cannot authorize a live plan")
    missing_subjects = missing_subjects or {}
    packages = (runtime, base) if base else (runtime,)
    if set(inventories) != set(packages) or set(manifests) != set(packages):
        raise ValueError("inventory and manifest packages must match local policy")
    partial_promotions = partial_promotions or {}
    for package, pending in partial_promotions.items():
        if package not in packages or not set(pending) <= inventories[package].keys():
            raise ValueError("unresolved promotion outside observed inventory")
    if policy == REMOTE_PROPOSAL and (pins_set or base_pins or latest_main_sha or model_external_confirmation):
        raise ValueError("Periodic Runtime retention only accepts ordinary inventory evidence")
    if policy == CHANNEL_REVIEW and (pins_set or base_pins or latest_main_sha or model_external_confirmation):
        raise ValueError("The channel review only accepts observed roots and graph evidence")
    pins_confirmed = bool(pins_set) and pins_set <= set(inventories[runtime])
    base_pins_confirmed = (pins_confirmed and base_pins is not None
                           and base and set(base_pins) <= inventories[base].keys())
    referrers = referrers or {}
    graph_complete = graph_complete or {}

    pkg_graphs = {}
    pkg_cls = {}
    pkg_complete = {}

    for package in packages:
        records = inventories[package]
        pkg_graphs[package] = _inspect_package_manifests(records, manifests.get(package, {}))
        pkg_complete[package] = bool(
            graph_complete.get(package, True) and not pkg_graphs[package]["errors"]
        )
        pkg_cls[package] = _classify_tagged_roots(
            package,
            records,
            stable_tags,
            beta_tags,
            edge_info,
            edge_deliveries,
            prs,
            pins_set if package == runtime else set(base_pins or ()),
            policy,
            legacy_publications or {},
        )
        if policy != CURRENT:
            for digest in partial_promotions.get(package, ()):
                _set_hold(pkg_cls[package], digest, "incomplete-promotion", ref="promotion:unreconciled")
            for digest, info in pkg_graphs[package]["details"].items():
                if (info["subject"] and info["subject"] not in records
                        and info["subject"] not in missing_subjects.get(package, ())):
                    _set_hold(pkg_cls[package], digest, "unverified-orphan",
                              ref="subject:" + info["subject"])
        # The latest successful main build is protected when a matching image
        # was published under its immutable source-SHA tag.
        if latest_main_sha and re.fullmatch(r"[0-9a-f]{40}", latest_main_sha):
            for digest, rec in records.items():
                if f"sha-{latest_main_sha}" in rec["tags"]:
                    if policy == REMOTE_PROPOSAL and pkg_cls[package].get(digest, {}).get("status") == HOLD:
                        continue
                    _set_protection(pkg_cls[package], digest, "latest-successful-main")
        # Mark every sufficiently old, otherwise unclassified object before
        # traversing references. Recent objects and unknown timestamps fail safe.
        for digest, rec in records.items():
            try:
                created = parse_iso_datetime(rec.get("created_at"))
            except (TypeError, ValueError):
                _set_hold(pkg_cls[package], digest, "missing-created-at")
                continue
            if policy != CURRENT and (created > now_dt or not re.search(r"(?:Z|[+-]\d\d:\d\d)$", rec["created_at"])):
                _set_hold(pkg_cls[package], digest, "uncertain-created-at")
                continue
            if policy.grace is not None and now_dt - created <= policy.grace and pkg_cls[package].get(digest, {}).get("status") != HOLD:
                _set_protection(pkg_cls[package], digest, "recent-version")
            elif digest not in pkg_cls[package]:
                pkg_cls[package][digest] = {
                    "status": CANDIDATE, "reason": ("outside-retained-channels" if policy.grace is None
                                                   else f"older-than-{policy.grace.days}-days"),
                    "relevant_references": set(), "pr_number": None,
                    "lifecycle_event_at": None,
                }
        if policy == REMOTE_PROPOSAL:
            delivered = {digest for _, digest in edge_deliveries or ()}
            runtime_graph = pkg_graphs[package]
            for digest, rec in records.items():
                if pkg_cls[package][digest]["status"] != CANDIDATE:
                    continue
                if not (rec["tags"] or digest in delivered or runtime_graph["incoming_from"][digest]
                          or runtime_graph["subject_of"].get(digest)
                          or runtime_graph["details"].get(digest, {}).get("subject")
                          in missing_subjects.get(package, ())):
                    _set_hold(pkg_cls[package], digest, "unattributed-runtime-root")
        _propagate_closure(records, pkg_graphs[package], pkg_cls[package])

    # Finalize Runtime first so any Runtime moved to HOLD still protects its Base
    _finalize_package_classifications(
        runtime,
        inventories[runtime],
        pkg_graphs[runtime],
        pkg_cls[runtime],
        referrers.get(runtime, {}),
        pkg_complete[runtime],
        runtime_graph_complete=pkg_complete[runtime],
        pins_confirmed=policy in (REMOTE_PROPOSAL, CHANNEL_REVIEW) or (pins_confirmed and (policy == CURRENT or model_external_confirmation)),
    )
    _propagate_closure(inventories[runtime], pkg_graphs[runtime], pkg_cls[runtime])

    if base:
        # Cross-package Runtime -> Base protection (after Runtime finalization & closure)
        _protect_required_bases(
            inventories[runtime],
            pkg_graphs[runtime],
            pkg_cls[runtime],
            inventories[base],
            pkg_graphs[base],
            pkg_cls[base],
            all_runtime_retained=all_runtime_retained,
        )
        _propagate_closure(
            inventories[base],
            pkg_graphs[base],
            pkg_cls[base],
        )

        # Finalize untagged objects & referrer checks for Base
        _finalize_package_classifications(
            base,
            inventories[base],
            pkg_graphs[base],
            pkg_cls[base],
            referrers.get(base, {}),
            pkg_complete[base],
            runtime_graph_complete=pkg_complete[runtime],
            pins_confirmed=policy == CHANNEL_REVIEW or (base_pins_confirmed and (policy == CURRENT or model_external_confirmation)),
        )
        _propagate_closure(inventories[base], pkg_graphs[base], pkg_cls[base])

    candidates_out = []
    protected_out = []
    hold_out = []
    summary_by_package = {}
    order_counter = 1

    for package in packages:
        records = inventories[package]
        p_graph = pkg_graphs[package]
        p_cls = pkg_cls[package]
        counts = {PROTECTED: 0, CANDIDATE: 0, HOLD: 0}
        reason_counts = {}

        ordered_cands = _order_candidates(package, records, p_graph, p_cls)
        cand_order_map = {}
        for d in ordered_cands:
            cand_order_map[d] = order_counter
            order_counter += 1

        for digest in sorted(records, key=lambda d: (records[d]["version_id"], d)):
            rec = records[digest]
            entry = p_cls[digest]
            status = entry["status"]
            reason = entry["reason"]
            counts[status] += 1
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
            info = p_graph["details"].get(digest)
            obj_type = info["object_type"] if info else "unknown"
            retained_deps = sorted(
                c for c in p_graph["children_of"].get(digest, set())
                if p_cls.get(c, {}).get("status") != CANDIDATE
            )
            row = {
                "package": package,
                "version_id": rec["version_id"],
                "digest": digest,
                "tags": list(rec["tags"]),
                "object_type": obj_type,
                "published_at": rec["created_at"],
                "pr_number": entry.get("pr_number"),
                "lifecycle_event_at": entry.get("lifecycle_event_at"),
                "status": status,
                "reason": reason,
                "relevant_references": sorted(entry["relevant_references"]),
                "retained_dependencies": retained_deps,
            }
            if status == CANDIDATE:
                row["deletion_order"] = cand_order_map[digest]
                candidates_out.append(row)
            elif status == PROTECTED:
                protected_out.append(row)
            else:
                hold_out.append(row)

        summary_by_package[package] = {
            "versions": len(records),
            "protected": counts[PROTECTED],
            "candidate": counts[CANDIDATE],
            "hold": counts[HOLD],
            "graph_complete": pkg_complete[package],
            "reasons": dict(sorted(reason_counts.items())),
        }

    candidates_out.sort(key=lambda r: r["deletion_order"])
    # The reviewed plan includes the exact old Base identities that may become
    # eligible after Runtime retirement. HOLD and recent versions are excluded.
    base_scope = []
    for row in (candidates_out + protected_out if base and policy == CURRENT else []):
        # An uninspected manifest may conceal relationships to other objects,
        # so an incomplete original graph cannot authorize a Base scope.
        if not pkg_complete["remote-dev"] or not pkg_complete["remote-dev-base"]:
            break
        if row["package"] != "remote-dev-base":
            continue
        if row["status"] == PROTECTED and row["reason"] not in {"required-base-image", "retained-parent-reference"}:
            continue
        if pkg_cls["remote-dev-base"][row["digest"]].get("had_hold"):
            continue
        # A later replan cannot convert originally incomplete evidence into
        # authorization, even when closure made the object PROTECTED.
        state = referrers.get("remote-dev-base", {}).get(row["digest"])
        if state not in ABSENT_REFERRERS and not (
                base_pins_confirmed and state == "api-and-fallback-unavailable"):
            continue
        if not row["published_at"] or now_dt - parse_iso_datetime(row["published_at"]) <= timedelta(days=RETENTION_DAYS):
            continue
        base_scope.append({"version_id": row["version_id"], "digest": row["digest"]})
    base_scope.sort(key=lambda row: (row["version_id"], row["digest"]))
    canonical_payload = {
        "schema": 2,
        "base_retirement_scope": base_scope,
        "base_runtime_policy": "all-survivors" if all_runtime_retained else "retained-only",
        "revision": revision,
        "retention_policy": {
            "minimum_age_days": RETENTION_DAYS,
        },
        "summary": summary_by_package,
        "candidates": candidates_out,
        "protected": protected_out,
        "hold": hold_out,
    }
    if policy != CURRENT:
        # Simulations cannot supply an approval hash or a Base deletion scope.
        canonical_payload["retention_policy"] = {"grace_hours": None if policy.grace is None else policy.grace // timedelta(hours=1),
                                                  "edge_count": policy.edge_count}
        return {**canonical_payload, "simulation_only": True, "generated_at": generated_at,
                "hypothetical_external_confirmation": model_external_confirmation}
    plan_sha256 = hashlib.sha256(
        json.dumps(canonical_payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()

    return {
        **canonical_payload,
        "generated_at": generated_at,
        "plan_sha256": plan_sha256,
    }


def write_plan_artifacts(plan, output_dir):
    """Write retirement-plan.json and CSV exports for candidates, protected, and hold."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "retirement-plan.json").write_text(
        json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    fieldnames = [
        "package",
        "version_id",
        "digest",
        "tags",
        "object_type",
        "published_at",
        "pr_number",
        "lifecycle_event_at",
        "status",
        "reason",
        "relevant_references",
        "retained_dependencies",
        "deletion_order",
    ]
    for filename, key in (
        ("retirement-candidates.csv", "candidates"),
        ("protected-versions.csv", "protected"),
        ("hold-versions.csv", "hold"),
    ):
        with (out / filename).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in plan[key]:
                writer.writerow({
                    **row,
                    "tags": ";".join(row["tags"]),
                    "pr_number": "" if row["pr_number"] is None else row["pr_number"],
                    "lifecycle_event_at": row["lifecycle_event_at"] or "",
                    "relevant_references": ";".join(row["relevant_references"]),
                    "retained_dependencies": ";".join(row["retained_dependencies"]),
                    "deletion_order": row.get("deletion_order", ""),
                })
