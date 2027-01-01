# GHCR lifecycle review

The weekly workflow covers the single Runtime package `remote-dev`.
Every version is retained through 30 days from UTC creation, inclusive.
Published Beta and Stable versions, active publication aliases, and the two
most recent distinct verified Edge deliveries stay protected beyond that
window with their OCI dependencies and attestations. `latest` belongs to
Stable. A target that cannot be reconciled with a versioned Stable root stays
on hold. The historical package `remote-dev-base` is outside periodic scope.

Edge is experimental. Ordinary retention applies regardless of any particular
installation. The missing December Edge is closed as a historical incident
([#269](https://github.com/eXPerience83/remote-dev-containers/issues/269#issuecomment-8217027997)).
The former deployed Edge and candidate `517cec` have no special pin. Release
and incident records remain available. Functional update and rollback testing
continues separately under the v0.5.0 roadmap.

The classifier verifies receipt digests for the latest two distinct successful
Edge deliveries, including rebuilds of the same commit. A missing required
delivery prevents processing because the channel roots cannot be reconciled.
An older `index-sha256-<hex>` tag follows its Edge digest only if a receipt
binds it to the exact `sha-<commit>` tag. Isolated or mismatched tags stay on
hold, including stages of an interrupted Beta or Stable promotion. A failed
Edge promotion holds its source target until reconciled by a later success.
Published version tags remain protected when an alias move is incomplete.
Unknown objects and their OCI closure stay on hold. Independent eligible
objects can proceed when the complete inventory and graph establish that
they do not affect retained objects. Missing subjects require a direct
manifest 404. Inventory drift, ambiguous channel roots or an incomplete OCI
graph stops the job.

The [weekly workflow](../.github/workflows/ghcr-simulation.yml) runs a diagnostic
with read-only permissions by default. Manual previews and same-repository
owner PRs are always read-only. The owner's manual `execution_check` and the
PR path rehearse the existing batch executor with no request transport and
record hypothetical removals in memory. The manual check shares the writer
lock with Edge, reusable Beta, Stable and the legacy manual apply.

After exact-head review and read-only validation, the owner can authorize
unattended retirement with the repository Actions variable
`GHCR_RUNTIME_PERIODIC_ENABLED=true`. Leave it unset until that decision.
Only a first-attempt scheduled run on the reviewed main workflow can use the
write job and its existing repository token. Ordinary previews use their
own group. Enabled scheduled runs share the publisher group with
`cancel-in-progress: false`. Actions allows one running and one pending member
and can replace the pending run. The group serializes participating workflows.
Keep other package writers out of the maintenance window.

Each scheduled write run builds a fresh plan with the same Runtime classifier
and passes its eligible identities to the existing batch executor. It checks
the current main revision, publisher history, receipts, releases, relevant PRs,
complete paginated inventory and retained manifests. Before mutation the
executor revalidates the candidate and referrer evidence. It removes one
version at a time in dependency order, confirms HTTP 204, verifies both
version and digest absence and checks the surviving inventory and protected
manifests. Insufficient API quota stops the next retirement before its DELETE.
An uncertain API result stops the run without retrying its DELETE. An interruption
can leave an untagged object whose origin can no longer be proved. The next fresh
plan holds that object and can still process independent candidates.
The separate two-package extraordinary workflow keeps its existing approvals.

News #791/#793 provide the pattern of a single-package preview. News Bulletin
and Shift Manager can reuse the classifier, executor checks and Actions lock
with their own package identity, publisher evidence and permissions when
their respective roadmaps authorize adoption.

The [one-off operation](https://github.com/eXPerience83/remote-dev-containers/actions/runs/52362407178)
retired 161 versions from each package. The surviving inventory includes three
versioned Stable roots and two distinct source-tagged Edge roots in each
package, with their platform manifests and attestations. In Runtime the
26 and 27 December receipts for the same source identify different digests.
The one-off selection retired the untagged 26 December index (1848054738).
The owner closed the incident without restoration after verifying that no
surviving root depends on the retired index. The weekly review stops while this
is a required delivery. Five historical pins were retired. The remaining
extraordinary pin identifies published Stable `v0.4.3`, which ordinary
retention protects through its version tag even after the Stable aliases move.
The one-off diagnostic is read-only and cannot authorize a new batch.

The one-off review in #269 used `--channel-review` with the exact local revision.
It keeps those channels and their closure without an age threshold. The two
superseded Edge roots and their platform manifests recorded in receipts
7647679860 and 7802014576 remain historical evidence. The same applies to
other former deployment or rollback references unless independently required.
It verifies two distinct Edge digests against the active aliases. A missing
explicit pin stops planning. A double 404 needs a complete inventory and graph,
verified roots and no incoming retained references. Uncertain items stay on hold.
Neither diagnostic supplies a deletion hash or Base retirement scope. The one-off
selection cannot be used by the scheduled workflow. Unattended deletion requires
passing CI, CodeRabbit, an independent ASTRA audit and explicit owner approval.

The owner-only workflow produces a read-only lifecycle review. Its public artifact
contains aggregate counts and the plan hash only; the full JSON and CSV contain
private Base metadata and belong in owner-restricted storage. The hash identifies
an exact plan; dispatching apply is the authorization to execute it.

The existing manual main workflow uses the following additional safeguards.
Versions at most 30 days old are retained, as are published final and beta
releases, the most recent successful main build with an image in either package,
current Edge and its identified rollback, open PR candidates, known deployment
pins, and their OCI and Base dependencies. Older versions require a complete graph and usable
referrer evidence. The planner checks open PR numbers against the full live
list. Older candidates need no historical commit lookup. A semantic release tag remains
protected even without a matching Release record. Unknown publication history
alone does not protect an old version. Incomplete graph or reference evidence
can still require HOLD. Edge replacement dates and PR closing dates do not
determine retention. Untagged status alone is not proof of eligibility: the
manifest, dependency and referrer checks still apply.

The reviewed plan also contains `base_retirement_scope`: exact old Base IDs and
digests that are either candidates or retained dependencies which could become
eligible after Runtime retirement. The executor uses the reviewed plan for
Runtime, then re-inventories and recalculates Base against every surviving
Runtime version, including candidates skipped during the first phase.
It can select only identities in that reviewed scope, using the original 30-day
cutoff; initially held or recent objects cannot become authorized merely because
a later query changes. If either initial graph is incomplete, the reviewed Base
scope is empty. Apply first checks package identity and visibility in the same
dispatch. The executor checks ordering, inventory, workflow activity and
referrers. It verifies all protected Runtime manifests and their children
before retirement and after each deletion, along with any explicit Base pins.
It reports HTTP 204 and verified absence separately. Runtime receipts identify
the public version ID. Base receipts identify the position in
`base_retirement_scope` of the approved private preview, starting at 1.
A changed snapshot, failed concurrency or pin check, or uncertain DELETE outcome
stops execution. A candidate whose PR has reopened or whose state cannot be
verified is skipped along with its required dependencies. Independent candidates can proceed. A DELETE
is never retried automatically. A successful DELETE can take time to propagate,
so the executor retries only the readbacks for up to 17 seconds of waiting.
Missing graph evidence and double 404 without the necessary package pin
confirmation remain HOLD. No complete record
of external deployments or selected rollback is inferred from registry tags.

Before execution the owner must identify the actual Runtime and Base rollback
digests and any directly deployed Base or Runtime digest not in the existing
Runtime pins. Preserve any such digest and its closure. The planner uses the
declared pin sets for both packages, including an explicitly empty Base set.
A double 404 from the referrers API and fallback tag is usable only with complete
graphs, all known pins present and no retained incoming references. The owner
must confirm those pin sets before apply. Review publication and license
evidence before treating a version as disposable.

If a required Runtime or Base digest is in the candidate or potential Base
scope, stop. For a restricted local diagnostic, create an owner-only JSON file
with `remote-dev` and `remote-dev-base` keys containing arrays of digest strings,
and set `GHCR_EXTRA_PINS_FILE` to its path. Never put private Base digests in
public workflow inputs or artifacts. Run the same revision locally using
`--runtime-reference-review --evidence-revision <full-HEAD> --output-dir <private-dir>`;
verify the exact plan hash and that each supplied pin and its closure are
protected. Reproduce the workflow preview without a pin file and compare hashes
before relying on its receipt. A workflow cannot access this local file: if
extra pins are needed, do not use workflow apply without an equivalent restricted
file handoff. A vetted local execution must load the same unchanged pin file and
recheck its hash-bound plan and guards before any deletion.

## Temporary maintenance window

The one-off operation in #269 additionally requires independent review of its
exact revision, fresh preview and separate authorization. The exception in #502
is limited to the two exact queued records after confirming their identities,
zero jobs and retirement of the dispatcher and worker. Recheck them and the
publisher states before writes. The weekly diagnostic has no such exception.

Do not disable workflows during preview. For the actual window, record the exact
state of `publish-edge-amd64.yml`, `publish-beta-amd64.yml`,
`release-stable-amd64.yml`,
`publish-pr-candidate-worker-amd64.yml`, and its indirect dispatcher
`publish-pr-candidate-amd64.yml` with the Actions workflow GET API. Also prevent
other package writers, including manual or external automation, from publishing.
Prevent PR reopen/close transitions throughout the window: the executor checks
current PR state immediately before deletion, but a check is not an atomic lock.
The old `publish-amd64.yml` is retired and must not be enabled. The source
recovery and image rescan workflows do not publish these images. The cleanup
workflow itself is also a writer when apply is dispatched: run only one copy.

Disable the workflows from that list that were active, using the Actions workflow
disable API. Install a shell `trap` before the first disable to re-enable exactly
those that were active, even after errors or interruption; leave previously
inactive workflows untouched. Verify each resulting state by GET. Drain and
check all queued, requested, pending, waiting and in-progress runs and jobs,
including already dispatched worker runs and Edge or Beta runs using their shared publisher. On main, any other observed active run
blocks preview and apply, including stale queued runs with zero jobs. If such a
run persists and GitHub cannot cancel it, restore the publishers and stop the
main procedure until GitHub clears the run. Check the registry inventory and
main SHA again after the window is established. Abort on any unexpected
writer, changed inventory, unverifiable state or missing pin; always restore the
recorded workflow states and verify restoration. Workflow disabling is not a
lock on credentials outside Actions, so the owner must also ensure no such
writer operates during the window.

The existing local `gh` credential has only `read:packages`; it cannot be
assumed to delete. The owner-dispatched workflow requests `packages: write` and
both packages are linked to this repository. The maintenance on 24 December
2026 verified successful retirement for both packages with that token. Check
that access still applies before future runs. A successful read alone does not
establish delete permission.
