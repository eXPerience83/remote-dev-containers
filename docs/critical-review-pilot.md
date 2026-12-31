# Native CRITICAL review pilot

[Español](critical-review-pilot.es.md) · [Remote #535](https://github.com/eXPerience83/remote-dev-containers/issues/535)

The pilot exercises a synthetic Edge publication from Actions. It uses no real
image or vulnerability and has no registry access. The shared decision workflow
also handles [native publication review](releases.md) after the independently
reviewed integration is authorized. The two paths use separate Environments.

## Design

The original job prepares the summary and uploads its evidence. For CRITICAL
findings it dispatches a single auxiliary workflow with the bound Markdown
summary, capped at 32 KiB. An ungated auxiliary job verifies the summary hash,
displays the risk and links to the original evidence before the gated job asks
for a decision. GitHub only guarantees a job summary after that job finishes,
so the original runner can keep waiting without hiding the risk summary.
The gated job runs a deadline check. GitHub documents that
`environment.deployment: false` keeps required reviewers and suppresses the
GitHub deployment record. The original job uses the run ID returned by the
dispatch API pinned to `2026-03-10`. It never discovers a run by searching
names or selecting the latest run.

The request binds the repository, workflow, channel, SHA, original run and
first attempt, digest, exact bytes of the scan and supporting evidence,
reference, proposed reason and deadline. The original job checks the child
run's repository, workflow path, SHA, branch, dispatch actor, first attempt, run
title and freshness. A successful child job alone cannot authorize a write.
The review history must show exactly one empty-comment approval by the owner's
numeric account for the configured Environment. The check rejects a reported
bypass or a bypass comment and requires matching protection before and after the
review. GitHub documents a description for the bypass path. Verify the actual
history behavior and disable admin bypass in Settings before trying the pilot.
The production path requires the Environment API to explicitly report
administrator bypass disabled and compares protection before and after the review. An approval proves the
authorized GitHub account recorded a decision. The history does not identify the
device or distinguish a browser action from an authorized account API call.

The Environment must report exactly one required-reviewer rule and one branch
policy rule. The separate branch-policy response must explicitly identify a
single branch named `main`. Some GitHub examples omit the policy's `type`
field. The pilot blocks if GitHub omits it, so verify this field during the
live test.

The report shows new, unchanged and removed findings against the synthetic
reference, installed versions, known patches, evidence hashes and the proposed
reason. GitHub's review history does not expose a decision timestamp. The
receipt records when the original job verified approval, which must occur before
the **15-minute** deadline. That verification starts a separate **5-minute**
window for simulated promotion. Immediately before each simulated operation, the
job rechecks the candidate and evidence, current main, original run, review run,
rules, approval and expiry. A 15-minute window includes queueing and polling, so
approve early enough for the final check. The decision does not carry over to a
new run or rerun.

The synthetic gates model the ordering and result of independent checks. The
Trivy validator itself checks the report schema, coverage and exact image ID.
The actual publishers keep the smoke, licenses
and notices, source match, SPDX/SBOM, integrity and BuildKit provenance checks.
A CRITICAL decision cannot override any of them. Preserve the registry readback
and the existing admission rechecks directly before the content push and every
alias write. Stable also has version/immutability guards and separate tag and
draft-release authorization. An Edge decision cannot authorize Stable or a
different digest. A publication summary states when there is no verified comparison reference.
The proposed reason must explain the exact residual risk and patch status.

| Design | Consequence |
| --- | --- |
| Auxiliary native review | Mobile browser flow with no manual ID, expiry or text. The original runner retains the image. Dispatch and cancellation require repository-wide Actions write for the calling job. |
| Environment on the publisher | GitHub applies it before a job starts. Reaching it after analysis would need a separate job and an OCI transfer, staging push or rebuild. |
| Owner manual dispatch with request ID and preset reason | The original job could use Actions read and check the owner and exact request on the manual dispatch. The owner would need to locate the workflow and transfer the ID. Rejection, notification and private-plan compatibility would need their own design. |

The pilot token has `contents: read`, `deployments: read` and `actions: write`
for the synthetic job. The auxiliary workflow has no requested repository
permissions and no checkout. The synthetic original and the shared auxiliary
have no package write, contents write or publication commands. Keep both
Environments free of secrets. GitHub
cannot scope `actions: write` to a single workflow. The token can dispatch and
cancel eligible runs and perform other Actions mutations in the repository. Keep
the pilot on trusted `main`, keep its Environment free of secrets, and review
the publisher permission separately before activating it. On a clean synthetic
report the script makes zero review API calls.

Review adds up to 15 minutes on the original runner, plus two short auxiliary
jobs. GitHub queues the gated job without a runner while it awaits review. With
30-second polling and four simulated writes, a normal late approval takes about
60 Actions and metadata API requests total. Each check fails closed on API
errors or limits. There is no extra service, token, dependency, OCI transfer or
paid feature for public Remote. Six recent successful Edge runs took roughly
9–13 minutes end to end. Both operational image jobs allow 120 minutes. Keep at
least 20 minutes plus overhead available before requesting 15 minutes of review
and 5 minutes of promotion. A 30-minute review with the same promotion window
would need at least 35 minutes plus overhead, up to 30 additional polls, and up
to 15 more runner minutes. Consider it only after measuring the 15-minute pilot.

## Operational review

1. After approval to activate native publication, configure
   `critical-review-publication` with the same reviewer and branch rules as
   the synthetic Environment below. Keep the two Environments distinct.
2. Start the intended publication from reviewed `main`. A complete report
   without CRITICAL findings proceeds without human intervention. When the
   original requests a review, open the exact auxiliary run, confirm the
   channel, SHA, digest, findings and scope, and check its evidence.
3. In **Review deployments**, choose `critical-review-publication`. Approve with
   the comment empty or choose **Reject**. The original validates the decision
   within 15 minutes and has five minutes from verification to finish promotion.
   If approval is missing or invalid, publication remains blocked. Resume with
   after resolving the cause and reconciling any writes. For a partial Stable
   promotion, follow the [Stable reconciliation procedure](releases.md#reconcile-a-partial-promotion);
   request another owner dispatch only if its preflight permits it.
   To pause operational publication, stop new dispatches, cancel affected
   pending and in-progress publisher and review runs, and confirm they stopped.
   Keep the shared decision workflow available and retain existing evidence.

## Synthetic runbook

1. After separate approval to make the synthetic workflows available on
   `main`, open **Settings → Environments**. Create `critical-review-pilot`.
   Set **Required reviewers** to only `eXPerience83`, enable **Prevent
   self-review**, disable **Allow administrators to bypass configured protection
   rules** and allow only the branch `main` via **Selected branches and tags**
   (branch, no tag rule). Leave other protection rules and Environment secrets
   unset. The owner starts the original run. The bot dispatches the gated run so
   self-review prevention can stay enabled.
2. In **Actions → CRITICAL review pilot (synthetic Edge) → Run workflow**, select
   `main` and `clean`. Expect four simulated writes and no auxiliary review.
3. Start a fresh run with `critical`. On the phone, open the GitHub Actions
   notification or open **Actions → CRITICAL review decision** in
   your mobile browser. Read the findings, changes, patches, justification and deadline in the
   auxiliary **Summary**. Its link opens the original run and the
   **synthetic-edge-evidence** artifact.
4. Return to the auxiliary run and choose **Review deployments**. Select
   `critical-review-pilot` and choose **Approve and deploy**, leaving the
   comment empty. For the rejection test, choose **Reject** on a fresh original
   run. Approval should yield four simulated writes and an exact `receipt.json`
   in **synthetic-edge-decision** on the original run. Rejection yields no
   simulated writes. A verified native rejection records `rejection.json`.
   The auxiliary run ID is recorded for checking GitHub's
   native review history against the receipt.
5. Repeat with no decision for 15 minutes, then with the original run cancelled
   while the auxiliary run is waiting. The original must never write in either
   test. Cleanup tries to cancel only the identified auxiliary attempt. If the
   runner dies, the API is unavailable or the dispatch response is lost, check
   the exact auxiliary run in Actions and cancel it manually if still pending.
   An expired request cannot produce an accepted receipt. To recover, fix the
   reported problem and start a fresh original run. **Re-run jobs** cannot
   reuse approval. To stop the experiment, cancel only its pending synthetic
   runs and stop dispatching the pilot. The shared decision workflow must
   remain available for operational approvals.

## Validation before any rollout

Local tests use synthetic Trivy and gate evidence and simulated GitHub responses.
Run `python3 scripts/test_critical_review_pilot.py` from the repository root.
Build AMD64 runs the suite and lints the two workflow files. Local results do not
establish GitHub behavior. Record live evidence of dispatch via `GITHUB_TOKEN`
with an exact run ID, the bot as actor, GitHub's pending-review notice and mobile
UX, branch restriction, disabled bypass, and native approval/rejection history
with `deployment: false`. Confirm that a skipped or rejected review has no
accepted history and that an admin cannot bypass the configured gate. If any of
these checks cannot be demonstrated, keep native publication activation
pending. The no-registry pilot can also measure queue delay and poll counts.

For News Bulletin, reuse the exact-digest and independent evidence contract
after checking the repository's plan and publication channels. For Shift
Manager, evaluate this only for an authorized publication flow. Its private CI
and distribution authorization are separate. GitHub Free, Pro and Team do not
provide required environment reviewers for private repositories. Confirm plan
and support for any private target before proposing reuse. A constrained manual
dispatch may warrant a separate evaluation there. See the [portfolio policy](https://github.com/eXPerience83/eXPerience-DEV/issues/13).

Official GitHub references [dispatch API](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event) ·
[workflow token triggers](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow) ·
[review history API](https://docs.github.com/en/rest/actions/workflow-runs#get-the-review-history-for-a-workflow-run) ·
[environments without deployments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/control-deployments#using-environments-without-deployments) ·
[environment settings and plans](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) ·
[review and bypass controls](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments).
