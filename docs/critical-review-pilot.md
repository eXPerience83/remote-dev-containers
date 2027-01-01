# Native CRITICAL review pilot

[Español](critical-review-pilot.es.md) · [Remote #535](https://github.com/eXPerience83/remote-dev-containers/issues/535)

The historical pilot exercised a synthetic Edge publication from Actions. It used simulated data and had no registry access. The shared decision workflow
also handles [native publication review](releases.md) after the independently
reviewed integration is authorized. The pilot and operational review used separate Environments.

## Historical pilot design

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
review. GitHub documents a description for the bypass path.
The production path requires the Environment API to explicitly report
administrator bypass disabled and compares protection before and after the review. An approval proves the
authorized GitHub account recorded a decision. The history does not identify the
device or distinguish a browser action from an authorized account API call.

The Environment must report exactly one required-reviewer rule and one branch
policy rule. The separate branch-policy response must explicitly identify a
single branch named `main`. Some GitHub examples omit the policy's `type`
field. The review validator requires this field.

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
have no package write, contents write or publication commands. Keep the operational Environment free of secrets. GitHub
cannot scope `actions: write` to a single workflow. The token can dispatch and
cancel eligible runs and perform other Actions mutations in the repository. The retired pilot was restricted to trusted `main` and used a separate
Environment without secrets. Review publisher permissions separately. On a clean synthetic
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
to 15 more runner minutes. Use the operational validation runs to measure queue and review latency.

## Operational review

1. After approval to activate native publication, configure
   `critical-review-publication` with the owner as sole required reviewer
   and disable self-review and administrator bypass. Under **Deployment
   branches and tags**, choose **Selected branches and tags** and add exactly
   one Branch rule for `main`. Keep only the required-reviewer rule and that
   branch policy. Leave wait timers and other protection rules disabled,
   and keep the Environment free of secrets.
2. Start the intended publication from reviewed `main`. A complete report
   without CRITICAL findings proceeds without human intervention. When the
   original requests a review, open the exact auxiliary run, confirm the
   channel, SHA, digest, findings and scope, and check its evidence.
3. In **Review deployments**, choose `critical-review-publication`. Approve with
   the comment empty or choose **Reject**. The original validates the decision
   within 15 minutes and has five minutes from verification to finish promotion.
   If approval is missing or invalid, publication remains blocked. Resume
   after resolving the cause and reconciling any writes. For a partial Stable
   promotion, follow the [Stable reconciliation procedure](releases.md#reconcile-a-partial-promotion);
   request another owner dispatch only if its preflight permits it.
   To pause operational publication, stop new dispatches, cancel affected
   pending and in-progress publisher and review runs, and confirm they stopped.
   Keep the shared decision workflow available and retain existing evidence.

## Operational validation

The repository owner starts a fresh **Validate operational CRITICAL review**
run from reviewed `main` for each choice: inventory, approval and rejection.
For an approval or rejection test, open the exact auxiliary run linked by
the validator. Under **Review deployments**, select
`critical-review-publication` and approve with an empty comment or choose
**Reject**, matching the test option. Return to the original run and verify
that its validation job completed successfully. For the inventory test,
verify that its read-only job completed successfully. Runs started by
another account and reruns skip validation. See [the verified runs in #535](https://github.com/eXPerience83/remote-dev-containers/issues/535).
Historical synthetic pilot runs remain available in Actions.

## Validation before any rollout

Local tests use synthetic Trivy and gate evidence and simulated GitHub responses.
Run `python3 scripts/test_critical_review_pilot.py` from the repository root.
Build AMD64 runs the suite and lints the validation and decision workflows. Local results do not
establish GitHub behavior. Record live evidence of dispatch via `GITHUB_TOKEN`
with an exact run ID, the bot as actor, GitHub's pending-review notice and mobile
UX, branch restriction, disabled bypass, and native approval/rejection history
with `deployment: false`. Confirm that a skipped or rejected review has no
accepted history and that an admin cannot bypass the configured gate. If any of
these checks cannot be demonstrated, keep native publication activation
pending. The operational test can also measure queue delay and poll counts.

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
