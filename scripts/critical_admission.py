"""An explicit, expiring owner decision for one exact set of scanned images."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time
import re
import http.client

OWNER = "eXPerience83"
OWNER_ID = 16572400
DECISION = re.compile(
    r"Accept CRITICAL ([0-9a-f]{64}) until (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z) because (.{1,400})"
)


def fingerprint(scope):
    return hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def decision(comment, digest, now, *, after=None):
    """Match the original, unedited owner comment and use UTC with an exclusive expiry."""
    user = comment["user"]
    match = DECISION.fullmatch(comment["body"])
    if (not isinstance(user, dict) or user.get("id") != OWNER_ID
            or user.get("login") != OWNER or user.get("type") != "User"
            or comment.get("author_association") != "OWNER" or not match or match[1] != digest
            or not match[3].strip() or comment["created_at"] != comment["updated_at"]):
        raise ValueError("An exact, justified owner decision is required")
    created = datetime.fromisoformat(comment["created_at"])
    expires = datetime.fromisoformat(match[2])
    if not created <= now < expires or (after is not None and created < after):
        raise ValueError("The decision is stale, premature or expired")
    return expires


class TemporaryUnavailable(ValueError):
    def __init__(self, wait):
        super().__init__("Owner decision temporarily unavailable")
        self.wait = wait


def read_comments(repository, suffix):
    """Read only from the fixed repository. Never execute text from an issue."""
    connection = http.client.HTTPSConnection("api.github.com", timeout=15)
    try:
        connection.request("GET", f"/repos/{repository}/issues/{suffix}",
                           headers={"Accept": "application/vnd.github+json", "User-Agent": "image-admission"})
        response = connection.getresponse()
        if response.status in (403, 429) or 500 <= response.status <= 599:
            delay = response.getheader("Retry-After")
            if delay and re.fullmatch(r"[0-9]{1,6}", delay):
                raise TemporaryUnavailable(max(15, int(delay)))
            if response.status >= 500 and not delay:
                raise TemporaryUnavailable(15)
        if response.status != 200:
            raise ValueError("Owner decision unavailable")
        raw = response.read(4 * 1024**2 + 1)
    finally:
        connection.close()
    if len(raw) > 4 * 1024**2:
        raise ValueError("Oversized decision response")
    return json.loads(raw)



def approve(repo, workflows, source, images, *, issue, recheck=False):
    """The owner can opt into a short live review of a fresh, non-reproducible build."""
    env = os.environ
    prefix = f"{repo}/.github/workflows/"
    workflow = env["GITHUB_WORKFLOW_REF"]
    sha = env["GITHUB_SHA"]
    run = env["GITHUB_RUN_ID"]
    if (env["GITHUB_REPOSITORY"] != repo or env["GITHUB_ACTOR_ID"] != str(OWNER_ID)
            or env["GITHUB_ACTOR"] != OWNER
            or env["GITHUB_TRIGGERING_ACTOR"] != OWNER or env["GITHUB_EVENT_NAME"] != "workflow_dispatch"
            or env["GITHUB_RUN_ATTEMPT"] != "1" or env["GITHUB_REF"] != "refs/heads/main"
            or workflow not in {f"{prefix}{name}@refs/heads/main" for name in workflows}
            or env["GITHUB_WORKFLOW_SHA"] != sha or not re.fullmatch(r"[a-f0-9]{40}", sha)
            or not re.fullmatch(r"[a-f0-9]{40}", source) or not re.fullmatch(r"[1-9][0-9]*", run)
            or not re.fullmatch(r"[1-9][0-9]*", issue)):
        raise ValueError("Expected the first owner dispatch on main and an explicit review issue")
    scope = {"repository": repo, "workflow": workflow, "policy": sha, "source": source,
             "run": run, "attempt": 1, "issue": issue, "images": images}
    digest = fingerprint(scope)
    receipt = Path(env["RUNNER_TEMP"]) / "critical-admission.json"
    if recheck:
        original = json.loads(receipt.read_bytes())
        if original["scope"] != scope:
            raise ValueError("The approved candidate changed")
        match = read_comments(repo, f"comments/{original['comment']}")
        if (match["id"] != original["comment"] or fingerprint(match["body"]) != original["body_sha256"]
                or match["issue_url"] != f"https://api.github.com/repos/{repo}/issues/{issue}"):
            raise ValueError("The original decision changed")
        expires = decision(match, digest, datetime.now(timezone.utc), after=datetime.fromisoformat(original["requested"]))
        print(f"Revalidated owner decision {match['id']} for {digest} until {expires.isoformat()}")
        return
    requested = datetime.now(timezone.utc).replace(microsecond=0)
    print(f"Review the exact reports for run {run}. For this attempt only, comment on issue #{issue}:")
    print(f"Accept CRITICAL {digest} until YYYY-MM-DDTHH:MM:SSZ because <justification>", flush=True)
    since = requested.isoformat().replace("+00:00", "Z")
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        try:
            comments = read_comments(repo, f"{issue}/comments?per_page=100&since={since}")
        except (TemporaryUnavailable, OSError, http.client.HTTPException) as error:
            wait = error.wait if isinstance(error, TemporaryUnavailable) else 15
            if wait >= deadline - time.monotonic():
                break
            time.sleep(wait)
            continue
        if time.monotonic() >= deadline:
            break
        if not isinstance(comments, list) or len(comments) >= 100:
            raise ValueError("Incomplete owner decision listing")
        matching = [
            c
            for c in comments
            if isinstance(c.get("user"), dict)
            and c["user"].get("id") == OWNER_ID
            and c["user"].get("login") == OWNER
            and c["body"].startswith("Accept CRITICAL " + digest)
        ]
        if len(matching) > 1:
            raise ValueError("Ambiguous owner decisions")
        if matching:
            comment = matching[0]
            if (type(comment["id"]) is not int or comment["id"] < 1
                    or comment["issue_url"] != f"https://api.github.com/repos/{repo}/issues/{issue}"):
                raise ValueError("Unexpected issue identity")
            expires = decision(comment, digest, datetime.now(timezone.utc), after=requested)
            evidence = {"scope": scope, "comment": comment["id"], "body_sha256": fingerprint(comment["body"]),
                        "requested": requested.isoformat(), "expires": expires.isoformat()}
            with receipt.open("x", encoding="utf-8") as handle:
                json.dump(evidence, handle, sort_keys=True)
            print(f"Owner decision {comment['id']} verified until {expires.isoformat()}")
            return
        time.sleep(min(15, max(0, deadline - time.monotonic())))
    raise ValueError("No matching owner decision within the review window")
