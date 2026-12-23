# GHCR lifecycle review

The owner-only workflow produces a read-only lifecycle review. Its public artifact
contains aggregate counts and the plan hash only; the full JSON and CSV output
contains private Base metadata and must stay in owner-restricted storage. The
plan hash identifies evidence, not permission to delete. An owner-dispatched
apply job has package write permission only when explicit execution and external
reference confirmations are supplied.

The reviewed PR candidate publisher emits `candidate-pr-N-<12 hex source SHA>`.
A matching repository commit-to-PR association is required; this includes old
PR commits and does not require the final PR head. Missing or contradictory
identity evidence is held. Both untagged roots and expired SHA-tagged Edge roots
without digest-linked replacement evidence are held: a rebuild of the same
source SHA can move tags to a different digest.

Index children are fetched by manifest digest, without downloading layers.
Missing or unlisted child manifests make the affected package graph incomplete;
this conservative implementation may hold more candidates than necessary.
Double 404 is an OCI absence observation, not proof about external references;
it is accepted only with a complete observed graph, no known incoming relation,
and the operator-confirmed Runtime pins present in the inventory. It remains a
hold for Base until corresponding pins can be confirmed.

The initial executor accepts only explicitly selected, isolated Runtime roots of
closed PRs that are candidates in a newly recomputed plan. It does not delete
Base, Edge, children, attestations or uncertain objects. An owner must supply a
separate successful main preview run, its exact plan hash, selected Runtime IDs,
external-reference confirmation and an explicit execution confirmation. Before
and after each deletion, it checks concurrency and the full inventory; it also
checks referrers, Runtime pin closure and deletion readback. A changed inventory,
missing pin, unknown response or concurrent workflow stops the batch without a
retry. The two known queued runs must be resolved operationally before apply;
main has no exceptions for them. The hash alone is not authorization.
