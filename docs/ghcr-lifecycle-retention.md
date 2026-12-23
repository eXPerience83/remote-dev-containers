# GHCR lifecycle review

The owner-only workflow produces a read-only lifecycle review. Its public artifact
contains aggregate counts and the plan hash only; the full JSON and CSV output
contains private Base metadata and must stay in owner-restricted storage. The
plan hash identifies evidence, not permission to delete. Lifecycle apply is
not enabled and the workflow has no package write permission.

The reviewed PR candidate publisher emits `candidate-pr-N-<12 hex source SHA>`.
A matching repository commit-to-PR association is required; this includes old
PR commits and does not require the final PR head. Missing or contradictory
identity evidence is held. An untagged root without publication history is held:
a rebuild of the same source SHA can move tags to a different digest.

Index children are fetched by manifest digest, without downloading layers.
Missing or unlisted child manifests make the affected package graph incomplete;
this conservative implementation may hold more candidates than necessary.
Double 404 is an OCI absence observation, not proof about external references;
it is accepted only with a complete observed graph, no known incoming relation,
and the operator-confirmed Runtime pins present in the inventory. It remains a
hold for Base until corresponding pins can be confirmed.

Before enabling lifecycle apply, implement and review a separate exact-plan
executor with fresh inventory, graph, pins, publisher/concurrency and external
reference checks, an owner authorization independent of the plan hash,
sequential readback, and safe Runtime/Base and OCI dependency ordering. The two
known queued runs must be accounted for before any actual retirement. The
existing preview is not an authorization and no prior hash can be reused.
