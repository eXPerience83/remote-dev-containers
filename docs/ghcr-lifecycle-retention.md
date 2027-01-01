# GHCR lifecycle review

The weekly diagnostic uses read-only permissions and retains versions for 30
days inclusive. Stable, Beta, latest and the two most recent distinct successful
Edge deliveries remain protected beyond the cutoff, with their OCI dependencies.
It reads only `remote-dev` and reports Runtime totals. It stops if an Edge, Beta,
Stable or manual cleanup run is active, or if the inventory, publisher history,
Edge receipts, releases, relevant PRs, published main, referrers or subject
evidence changes during review. A failed Edge promotion holds its source target
until a later successful promotion of the same source. The historical Base
package is outside the weekly job. Missing subjects need a direct manifest 404.

The weekly review verifies the promotion receipts for the latest two distinct
Edge deliveries, including rebuilds of the same commit. A missing receipt
or absent required digest stops the review. An older `index-sha256-<hex>` alias follows its
Edge digest only if a receipt binds that exact digest to the `sha-<commit>`
tag. An isolated or mismatched alias stays on hold, including a Beta or Stable
promotion interrupted before its version tag. A published Beta or Stable
version is protected even when alias movement is incomplete. An old untagged
root without an attributable delivery or observed OCI parent or subject stays
on hold.

The tracked [Runtime pin registry](../scripts/ghcr-runtime-pins.json) contains
the public deployment and rollback digests available to Actions. Its deployment
is the index verified across the three services in [#468](https://github.com/eXPerience83/remote-dev-containers/issues/468#issuecomment-8217645178).
The prior rollback remains listed as a required reference. [#269](https://github.com/eXPerience83/remote-dev-containers/issues/269#issuecomment-8217027997)
records its absence from GHCR. A missing required pin leaves all otherwise
eligible versions on hold and is counted separately in the read-only run.
Present pins and their OCI closure stay protected. Change this registry only
with reviewed operator evidence and explicit owner authorization to release a
required reference. Keep private Base or infrastructure metadata out of it.

The previous Edge at `sha256:517cec64418ee2a7350d43479ccedbdb664d20cfdd095f6e5274742203c73b32`
is protected as a rollback candidate. Its [publication](https://github.com/eXPerience83/remote-dev-containers/actions/runs/52072872370)
binds it to `feab7cbb4acdceda7ce0973454fbec85b4d441d0`. Public reads verified
the exact index, AMD64 manifest and config, and attestation digest. The
TrueNAS Compose file is identical to that of the deployed `7f04c29` Edge.
Role entrypoints and mount/ACL setup files are unchanged. The intervening
revisions changed runtime management and the tool and project menus. Check
the persistent runtime, role authentication and session recovery in an
authorized isolated rollback test before accepting the candidate. Keep the
deployed digest as the baseline for a future change. Replacing the obsolete
reference in the `rollback` list requires an explicit owner decision after
that acceptance. Until then, protect the candidate and keep the absence
blocker. No restoration of the obsolete digest is required.

The [weekly workflow](../.github/workflows/ghcr-simulation.yml) has only read
permissions. It supports a full manual preview on main and a read-only
simulation on owner-authored same-repository PRs that change the planner.
The owner's manual `execution_check` uses the same classifier and revalidates
the same inventory under the GitHub Actions concurrency group used by Edge,
reusable Beta, Stable and the legacy manual apply. Standard Actions concurrency
allows one running and one pending member. A later arrival can replace the
pending run, while a running publication is never canceled by this group.
The ordinary weekly and PR simulations use a separate group to avoid that
effect on publishers. The manual check remains read-only even under the
shared lock and emits no deletion approval. The manual lock check and PR
simulation rehearse the existing batch executor with no request transport.
They use the real Runtime inventory and evidence to validate the eligible set
and dependency ordering, recording hypothetical removals only in memory.
A missing required reference stops the rehearsal before the batch.

A future periodic writer must acquire the shared group and use this same
Runtime review before mutation. Reuse the existing dependency ordering and
per-operation checks in `ghcr_retirement.apply_lifecycle_batch`: refresh the
inventory and active writers, confirm retained and rollback manifests and
referrers, verify candidate identity and PR state, and stop on changed or
unknown evidence. Revalidate under the lock immediately before each
authorized removal. The lock covers these Actions workflows. It cannot
exclude external writers, which require separate confirmation. The manual
two-package procedure remains separate from periodic retention.

News #791/#793 provide the pattern of a single-package preview with read-only
permissions and a separate on-demand check. News Bulletin and Shift Manager
can reuse the classify, revalidate and report pattern and the shared Actions
lock with their own package, writer and reference registries. Channel rules,
permissions and rollout evidence remain repository-specific.

The [one-off operation](https://github.com/eXPerience83/remote-dev-containers/actions/runs/52362407178)
retired 161 versions from each package. The surviving inventory includes three
versioned Stable roots and two distinct source-tagged Edge roots in each
package, with their platform manifests and attestations. In Runtime the
26 and 27 December receipts for the same source identify different digests.
The one-off selection retired the untagged 26 December index (1848054738).
The owner closed the incident without restoration after verifying that no
surviving root depends on the retired index. The weekly review stops while this
is a required delivery. Five historical pins were retired. The
remaining recorded pin is still protected. Use the ordinary 30-day policy for
future work. The one-off diagnostic is read-only and cannot authorize a new batch.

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
