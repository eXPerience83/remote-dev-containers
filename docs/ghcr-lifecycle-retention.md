# GHCR lifecycle review

The owner-only workflow produces a read-only lifecycle review. Its public artifact
contains aggregate counts and the plan hash only; the full JSON and CSV contain
private Base metadata and belong in owner-restricted storage. The hash identifies
an exact plan; dispatching apply is the authorization to execute it.

Versions at most 30 days old are retained, as are published final and beta
releases, matching images of the latest successful main build, current Edge and
its identified rollback, open PR candidates, known deployment pins, and their
OCI and Base dependencies. Older versions require a complete graph and usable
referrer evidence. Unverified release or PR identities and other concrete
uncertainties remain HOLD. Edge replacement dates and PR closing dates do not
determine retention. Untagged status alone is not proof of eligibility: the
manifest, dependency and referrer checks still apply.

The executor uses the reviewed plan for Runtime, then re-inventories and
recalculates the Base plan against the surviving Runtime. It checks version
identity, ordering, pins, referrers, inventory and workflow activity, and reads
back every deletion. A changed snapshot or uncertain response stops execution;
a DELETE is never retried automatically. Missing graph evidence and double 404
without the necessary package pin confirmation remain HOLD. No complete record
of external deployments or selected rollback is inferred from registry tags.

Before execution the owner must identify the actual Runtime and Base rollback
digests and any directly deployed Base or Runtime digest not in the existing
Runtime pins. Preserve any such digest and its closure. Confirm whether each
Base candidate with double-404 referrer evidence is used by external consumers;
unconfirmed Base objects stay HOLD. Review publication and license evidence
before treating a version as disposable.

## Temporary maintenance window

Do not disable workflows during preview. For the actual window, record the exact
state of `publish-edge-amd64.yml`, `release-stable-amd64.yml`,
`publish-pr-candidate-worker-amd64.yml`, and its indirect dispatcher
`publish-pr-candidate-amd64.yml` with the Actions workflow GET API. Also prevent
other package writers, including manual or external automation, from publishing.
The old `publish-amd64.yml` is retired and must not be enabled. The source
recovery and image rescan workflows do not publish these images. The cleanup
workflow itself is also a writer when apply is dispatched: run only one copy.

Disable only those four workflows that were active, using the Actions workflow
disable API. Install a shell `trap` before the first disable to re-enable exactly
those that were active, even after errors or interruption; leave previously
inactive workflows untouched. Verify each resulting state by GET. Drain and
check all queued, requested, pending, waiting and in-progress runs and jobs,
including already dispatched worker runs. The two known ghost runs may be
excluded only in the temporary #499 guard after its exact identity, original
queued timestamp and zero jobs are verified again. Check the registry inventory
and main SHA again after the window is established. Abort on any unexpected
writer, changed inventory, unverifiable state or missing pin; always restore the
recorded workflow states and verify restoration. Workflow disabling is not a
lock on credentials outside Actions, so the owner must also ensure no such
writer operates during the window.

The existing local `gh` credential has only `read:packages`; it cannot be
assumed to delete. The owner-dispatched workflow requests `packages: write` and
both packages are linked to this repository, but effective delete/admin access
must be established without a test DELETE. If it cannot be established, stop;
do not create credentials or infer permission from a successful read.
