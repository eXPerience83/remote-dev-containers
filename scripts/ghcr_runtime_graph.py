"""Bounded read-only evidence for historical Runtime roots. No delete authority."""

import base64
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import hashlib
import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

HOST = "https://ghcr.io"
REPO = "experience83/remote-dev"
PREFIX = f"/v2/{REPO}"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
INDEX = {"application/vnd.oci.image.index.v1+json",
         "application/vnd.docker.distribution.manifest.list.v2+json"}
IMAGE = {"application/vnd.oci.image.manifest.v1+json",
         "application/vnd.docker.distribution.manifest.v2+json"}
ACCEPT = ", ".join(sorted(INDEX | IMAGE))
MAX_BYTES = 4 * 1024 * 1024
MAX_MANIFESTS = 1500
WORKERS = 4


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def is_digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def get(path, auth, accept):
    """Fixed host, GET only; never forward credentials on redirects."""
    require(path.startswith((PREFIX + "/", "/token?")), "invalid registry path")
    request = urllib.request.Request(HOST + path,
                                     headers={"Authorization": auth, "Accept": accept},
                                     method="GET")
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=15) as response:
            data = response.read(MAX_BYTES + 1)
            require(len(data) <= MAX_BYTES, "registry response exceeds bound")
            return response.status, response.headers, data
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return 404, {}, b""
        raise ValueError(f"registry HTTP {exc.code}") from None
    except (OSError, urllib.error.URLError, http.client.HTTPException):
        raise ValueError("registry GET failed") from None


def pull_token():
    actor, token = os.environ.get("GITHUB_ACTOR"), os.environ.get("GH_TOKEN")
    require(actor and token, "missing registry credentials")
    basic = base64.b64encode(f"{actor}:{token}".encode()).decode()
    query = urllib.parse.urlencode({"service": "ghcr.io", "scope": f"repository:{REPO}:pull"})
    status, _, raw = get("/token?" + query, "Basic " + basic, "application/json")
    require(status == 200, "registry token request failed")
    doc = json.loads(raw)
    bearer = doc.get("token") if isinstance(doc, dict) else None
    require(isinstance(bearer, str) and bearer and not any(c.isspace() for c in bearer),
            "invalid registry token")
    return "Bearer " + bearer


def descriptor(value):
    require(isinstance(value, dict) and is_digest(value.get("digest")), "invalid descriptor")
    return value["digest"]


def annotation_refs(value):
    annotations = value.get("annotations", {})
    require(isinstance(annotations, dict) and all(isinstance(v, str) for v in annotations.values()),
            "invalid annotations")
    return {d for v in annotations.values() for d in DIGEST.findall(v)}


def manifest_refs(doc):
    """Return traversable manifest children and all observed manifest references."""
    require(isinstance(doc, dict) and doc.get("schemaVersion") == 2, "unsupported manifest schema")
    kind = doc.get("mediaType")
    require(isinstance(kind, str) and kind in INDEX | IMAGE, "unsupported manifest type")
    children, refs = set(), annotation_refs(doc)
    if "subject" in doc:
        refs.add(descriptor(doc["subject"]))
        refs.update(annotation_refs(doc["subject"]))
    if kind in INDEX:
        items = doc.get("manifests")
        require(isinstance(items, list), "invalid index children")
        for item in items:
            children.add(descriptor(item))
            refs.update(annotation_refs(item))
        refs.update(children)
    else:
        descriptor(doc.get("config"))
        layers = doc.get("layers")
        require(isinstance(layers, list), "invalid image layers")
        for layer in layers:
            descriptor(layer)
            refs.update(annotation_refs(layer))
        refs.update(annotation_refs(doc["config"]))
    return children, refs


def fetch_manifest_document(digest, auth):
    require(is_digest(digest), "invalid manifest digest")
    status, _, raw = get(f"{PREFIX}/manifests/{digest}", auth, ACCEPT)
    require(status == 200, "manifest missing")
    require("sha256:" + hashlib.sha256(raw).hexdigest() == digest, "manifest digest mismatch")
    return json.loads(raw)


def fetch_manifest(digest, auth):
    return manifest_refs(fetch_manifest_document(digest, auth))


def referrer_state(digest, tags, auth):
    """OCI API or fallback tag; conservative even when fallback is absent."""
    require(is_digest(digest), "invalid referrer target")
    status, headers, raw = get(f"{PREFIX}/referrers/{digest}", auth,
                               "application/vnd.oci.image.index.v1+json")
    prefix = digest.replace(":", "-")
    related_tags = [tag for tag in tags if tag == prefix or tag.startswith(prefix + ".")]
    if related_tags:
        return "related-tag-present"
    if status == 404:
        status, _, raw = get(f"{PREFIX}/manifests/{prefix}", auth, ACCEPT)
        if status == 404:
            # Older API/fallback missing is not proof of no other referrers.
            return "api-and-fallback-unavailable"
        origin = "fallback"
    else:
        origin = "api"
    require(status == 200, "referrers query failed")
    doc = json.loads(raw)
    require(isinstance(doc, dict) and doc.get("schemaVersion") == 2
            and doc.get("mediaType") == "application/vnd.oci.image.index.v1+json"
            and isinstance(doc.get("manifests"), list), "invalid referrers index")
    for item in doc["manifests"]:
        descriptor(item)
    if doc["manifests"]:
        return "referrers-present"
    if origin == "api" and headers.get("Link"):
        return "referrers-pagination-unverified"
    return origin + "-empty"


def inspect_graph(records, targets, inspect):
    """One traversal of active Runtime inventory and reachable index children."""
    pending = set(records)
    seen, errors = set(), Counter()
    incoming = {digest: set() for digest in targets}
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        while pending:
            require(len(seen | pending) <= MAX_MANIFESTS, "manifest scan exceeds bound")
            batch = sorted(pending)[:WORKERS * 4]
            pending.difference_update(batch)
            futures = {digest: pool.submit(inspect, digest) for digest in batch}
            for digest, future in futures.items():
                seen.add(digest)
                try:
                    children, refs = future.result()
                except ValueError as exc:
                    reason = str(exc)
                    # Only fixed diagnostics; never echo arbitrary response data.
                    if reason not in {"manifest missing", "manifest digest mismatch",
                                      "unsupported manifest schema", "unsupported manifest type",
                                      "invalid descriptor", "invalid annotations",
                                      "invalid index children", "invalid image layers",
                                      "registry GET failed", "registry response exceeds bound"} and not re.fullmatch(r"registry HTTP [0-9]{3}", reason):
                        reason = "invalid manifest or response"
                    errors[reason] += 1
                    continue
                for target in refs & incoming.keys():
                    incoming[target].add(digest)
                pending.update(children - seen - set(batch))
    return {"inspected": len(seen), "unverified": sum(errors.values()),
            "unverified_reasons": dict(sorted(errors.items())),
            "complete_observed_graph": not errors,
            "incoming": {digest: len(parents) for digest, parents in incoming.items()}}


def runtime_review(records, tags, historical, identities, fetch_inventory, pins):
    """Report evidence only; all targets remain HOLD and no writer is provided."""
    targets = {expected for vid, (expected, _, _) in identities.items()
               if historical[str(vid)]["reason"] == "identity-and-manifest-match"}
    if not targets:
        return {"status": "HOLD", "reason": "no-matching-roots", "candidate": 0}
    auth = pull_token()
    graph = inspect_graph(set(records) | pins, targets, lambda digest: fetch_manifest(digest, auth))
    results = {}
    for vid, (digest, _, _) in identities.items():
        state = "identity-not-verified"
        if digest in targets:
            try:
                state = referrer_state(digest, tags, auth)
            except ValueError:
                state = "referrers-unverified"
        results[str(vid)] = {"status": "HOLD", "incoming_manifest_count": graph["incoming"].get(digest),
                             "referrers": state, "protected_pin": digest in pins}
    fresh_records, fresh_tags = fetch_inventory()
    stable = records == fresh_records and tags == fresh_tags
    return {"status": "HOLD", "candidate": 0, "inspected": graph["inspected"],
            "unverified": graph["unverified"], "unverified_reasons": graph["unverified_reasons"],
            "complete_observed_graph": graph["complete_observed_graph"],
            "protected_pins_not_listed": len(pins - records.keys()),
            "inventory_unchanged": stable, "rollback_selection_confirmed": False,
            "historical_roots": results}
