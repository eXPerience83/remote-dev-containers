# Image release channels

Spanish version: [`releases.es.md`](releases.es.md)

Remote Dev uses one canonical runtime package:

```text
ghcr.io/experience83/remote-dev
```

See [sources and notices](../third_party/README.md#obtaining-third-party-source-files)
for the digest you pull. Keep the public source directions with the download
and record the index, runnable manifest and material changes for each delivery.

The permanent maturity order is:

```text
edge -> stable = latest
```

These concepts stay separate from human-readable build identity and immutable provenance. Stable v0.2.0 was first published on 2026-11-05, followed by v0.3.0 on 2026-11-22 (accepted scope and evidence: #346). Stable v0.3.1 was published on 2026-11-24 as the maintenance/security patch tracked in #377. Source preparation alone does **not** publish an image or move `stable`/`latest`. Edge retains its dated build identity.

For new stable releases, use the owner-dispatched Release Stable AMD64 workflow described below, with the exact reviewed version matching `versions.env`. The #380 publisher supports explicit owner-authorized publication after the read-only preflight and acceptance gates; dry run is optional and unchecked by default. The historical workflow was retired in place and the administrative inventory was reviewed in [#380](https://github.com/eXPerience83/remote-dev-containers/issues/380); preserve and recheck those controls before publication. Before creating a release tag, verify the effective `v*` tag immutability rules and every authorized GHCR writer; do not rerun obsolete publishers. Until authorized publication, preserve the last stable OCI indexes. Promotion is non-atomic: a partial failure requires inventory and reconciliation of all four aliases. Use `edge`/`edge-amd64` only for experimental testing.

## Identity layers

From strongest reproduction identity to most human-oriented label:

1. **OCI digest** — `@sha256:<digest>` is the exact immutable registry object and the strongest rollback/reproduction reference.
2. **Full source revision** — the complete Git commit SHA identifies the source tree. Published Edge revisions receive `sha-<full-sha>` tags; Beta uses its own version tag and digest.
3. **Build/release identity** — edge uses `edge-YYYY.MM.DD-<7-char-sha>`; beta uses `vMAJOR.MINOR.PATCH-beta.N`; stable uses exact `vMAJOR.MINOR.PATCH`; historical PR candidates keep their original identity.
4. **Channel** — `edge`, `beta` or `stable` is the mutable maturity pointer. `latest` is always an alias of `stable`.

The date in an edge identity is the UTC publication date. It is never treated as stronger evidence than the full source SHA or OCI digest.

Runtime diagnostics expose the build identity and channel separately, for example:

```text
Image version: edge-2026.09.04-22a3bda
Channel: edge
Source revision: 22a3bda...<full SHA>
```

## Canonical tag contract

| Tag/reference | Source | Movement | Intended use |
| --- | --- | --- | --- |
| `edge` / `edge-amd64` | Integrated `main` | Mutable after successful edge publication | Normal experimental deployment |
| `beta` / `beta-amd64` | Explicit opt-in Beta build | Mutable after an authorized newer Beta | Prerelease testing |
| `stable` / `stable-amd64` | Latest explicit stable SemVer release | Mutable only when a newer stable release is published | Stable deployment once available |
| `latest` | Exact same digest as `stable` | Moves only with `stable` | Conventional stable alias |
| `vMAJOR.MINOR.PATCH` | Exact stable release tag | Version-addressed | Named stable release |
| `vMAJOR.MINOR.PATCH-beta.N` | Exact Beta publication | Version-addressed | Named prerelease |
| `sha-<full-sha>` | One published Edge revision | Source-addressed | Integrated Edge source audit |
| `@sha256:<digest>` | Exact OCI manifest | Immutable | Exact validation/reproduction/rollback |

`latest` must never point to `dev` or `edge`.

Until multi-architecture runtime publication is supported, the generic channel tags and `*-amd64` forms resolve to the AMD64 build. The architecture-specific `edge-amd64` and future `stable-amd64` forms remain the recommended deployment selectors so an eventual architecture expansion can be explicit.

## Pre-merge validation

Use CI or local builds of the exact revision. The `dev` / `dev-amd64` and `candidate-pr-<PR>-<short-sha>` references are historical. Keep their digests and delivery evidence. PR comments no longer publish images.

Historical selectors such as `dev-amd64` can stop resolving when obsolete candidates are retired. Before relying on a new pull or redeployment, verify the intended revision and switch to `REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:edge-amd64` for integrated experimental builds or pin a retained image with `ghcr.io/experience83/remote-dev@sha256:<digest>`.

## Edge — integrated main

`edge` is the public experimental integrated channel for `main`.

The owner runs **Publish edge AMD64** manually from trusted `main` after CI. Merges and weekly scans do not publish images. Use local builds or Build AMD64 for development. Before Stable, dispatch Edge on the exact release commit and record acceptance of the published digest.

A successful edge publication embeds:

```text
edge-YYYY.MM.DD-<7-char-sha>
Channel: edge
```

and promotes the exact scanned digest to:

```text
ghcr.io/experience83/remote-dev:edge
ghcr.io/experience83/remote-dev:edge-amd64
ghcr.io/experience83/remote-dev:sha-<full-main-sha>
```

The dated string is an embedded build identity, not a SemVer tag and not a replacement for the full source SHA or digest.

The normal current deployment selector is:

```dotenv
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:edge-amd64
```

All enabled stack roles use the same intended image reference. The launcher remains password-free navigation-only; mutable Codex/Antigravity runtime state remains role-private and is not implied to be part of the edge image digest.

## Automated changelog provenance

`CHANGELOG.md` is a stable-release changelog, not one top-level section per CI build. `## [Unreleased]` accumulates reviewed changes until a stable SemVer release is prepared.

Two bounded automation owners may update machine-owned subsections under `Unreleased`:

### Grouped upstream refreshes

`.github/workflows/check-upstream.yml` owns bundled/runtime/tool pins such as Codex CLI, GitHub CLI, ttyd, mise, uv, six PR2 validation CLIs and selected Python/Node/npm lines.

When actual component versions change, the same review PR updates the bounded `### Automated upstream refreshes` area using repository old/new values. Checksum-only churn does not invent a fake user-facing application-version change. Re-running against the same baseline is deterministic and the automation never auto-merges the PR.

### Renovate image refreshes

Renovate has a separate ownership boundary.

- Ubuntu LTS tag/digest changes materially affect the produced runtime image and therefore update the bounded `### Renovate image refreshes` area.
- The hidden Ubuntu state anchor must match the committed Ubuntu version/digest in `versions.env` and `images/base/Dockerfile`.
- Renovate's replacement derives the user-facing old -> new identity from the actual current/proposed Ubuntu tag and immutable digest and advances the anchor in the same grouped `Ubuntu LTS base` PR.
- Recreating the same Renovate PR from the same base reproduces the same output; a later merged Ubuntu update appends a new machine-owned delta without overwriting prior entries or human text.
- GitHub Action SHA-only maintenance and the pinned Dockerfile frontend remain CI/build maintenance and are **not** mislabeled as bundled runtime application upgrades.
- Renovate remains `automerge: false`.

The repository validator enforces both automation boundaries offline. Human-authored changelog text outside their explicit markers is not an automation target.

## Beta AMD64 (#538)

After the native publication Environment has been configured, an authorized
owner can run **Publish Beta AMD64** on reviewed `main`, providing a positive
`beta_number`. The identity comes from `BASE_VERSION` in that checkout, for
example `v0.5.0-beta.1`. Dry run defaults to on. It builds and validates the
image locally and uploads the evidence. It does not request a real exception
or contact GHCR to publish. A separately authorized publication uses the same
build and native CRITICAL admission as Edge, with one Runtime package. It
creates the version tag in GHCR and moves only `beta` and `beta-amd64`.
`latest` remains Stable.

Use the Beta receipt, reviewed SHA and immutable digest for any downstream
test. Current GHCR retention protects version tags and the Beta aliases.
Before building a publication, the publisher reads public GHCR and refuses to
reuse a version tag, publish a Beta at or below an existing Beta, publish a
Beta whose base version is not above all published Stable versions, or proceed
when existing Beta aliases disagree. The dry run skips this registry check.
Edge and Beta share a non-cancelling publisher job lock. Reconcile any partial promotion by digest
only with separate owner authorization, preserving the reviewed digest, before
dispatching again. Beta applies the full source-archive check.
If Beta reports missing sources, collect each exact Ubuntu source package and
version from the failed source gate in the build log. After separate approval
to publish those sources, the owner can run [Archive missing Ubuntu sources](https://github.com/eXPerience83/third-party-sources/actions/workflows/archive-ubuntu.yml)
on Sources `main` with `distribution=ubuntu` and the exact `package` and
`version` for one missing pair per dispatch. Leave `publication_run` blank.
Confirm that every missing pair is publicly available in the catalog before
starting a fresh Beta candidate. Automated incident recovery also covers Beta when the exact publication-only
guard succeeded before the source-gated build failed. Dry runs skip that guard.

## Accepted beta baseline → first stable v0.2.0

**Intended v0.2.0 scope:** acceptance-tested AMD64 single-user/private-network core with bundled Codex and persistent role state. This is the first supported 0.x stable-channel release, not a declaration of 1.0 API compatibility. Antigravity remains optional/experimental. v0.2.0 does not imply public Internet exposure, enterprise tenant isolation, ARM64 runtime support or automatic removal of compatibility aliases.

The historical source `0.2.0-beta.1` was an acceptance phase, not a GitHub SemVer prerelease or a GHCR beta tag. Its real TrueNAS tools/roles/persistence acceptance was recorded under closed #121. The prepared `0.2.0` source cut alone does not move registry channels; the publisher accepts only exact stable `vMAJOR.MINOR.PATCH` tags on reviewed main, after which independent build/scans and digest checks are required.

1. Freeze the intended `main` candidate only after planned PRs are **rebased/updated to current `main` and validated on their exact final heads**, per `AGENTS.md`. Green checks on an outdated PR head do not validate the combined tree.
2. Require successful Build AMD64 **and** Publish edge AMD64 on the same source revision. Record the full source SHA, immutable published OCI digest of `ghcr.io/experience83/remote-dev`, dated `edge-YYYY.MM.DD-<sha>` image identity and candidate-specific notices, SBOM and Trivy evidence. The mutable `edge` tag alone is not sufficient.
3. Save the last-known-good digest and Custom App configuration before making changes. Deploy all enabled TrueNAS roles using the **same** `REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev@sha256:<digest>`; do not recreate datasets, alter ACLs, expand capabilities or mount broad host paths.
4. Execute same-revision `scripts/test-validation-tools.sh` for the six CLIs in a networkless, capability-free disposable container; require `remote-dev-base-verify`, notices, 53 commands, default Python 3.14 and explicit project Python 3.15 resolution. A `CAP_DAC_READ_SEARCH` workaround is **not** a beta acceptance pass.
5. Check browser authentication, launcher navigation, role isolation, Codex Start/Resume, experimental Antigravity when enabled, persistent state and actual session continuity across stop/start/recreation; publish no tokens or session identifiers.
6. Record objective evidence in #121 and reconcile #31, separating actual first-stable blockers from later features. Fix regressions via a new PR updated against current `main` and repeat exact-revision/digest acceptance.
7. **Stable cut:** after accepting the real TrueNAS functional evidence and reviewing other gates, set `BASE_VERSION` and the two Dockerfile defaults to `0.2.0` in one reviewed release PR (merged in #307), prepare the dated changelog, require its exact-head CI and merge into main. For future releases, obtain fresh exact-source Edge evidence and applicable deployment acceptance before the owner dispatch creates the protected tag. The historical cut used `v0.2.0`; the publisher rejects a tag that differs from `v${BASE_VERSION}` in its checked-out `versions.env`, and the stable workflow must build and scan its candidate and promote one verified digest to `v0.2.0`, `stable`, `stable-amd64` and `latest`.

## Stable and latest

Stable publication requires an exact `vMAJOR.MINOR.PATCH` tag matching
`versions.env` at the exact reviewed current `main` commit. Edge and Stable can share a source
SHA, but they build separate candidates with their own version and channel.

### Owner-dispatched release workflow (#380)

**Publication is manual.** The administrative transition is recorded in #380.
Dry run is optional (unchecked by default) and cannot create tags, publish images or releases.
A fresh owner dispatch after acceptance and residual-risk disposition requests publication.
Do not use the historical tag publisher as a workaround.

Once the workflow is on trusted `main` and the release cut has passed the
checklist below, use **Actions → Release Stable AMD64 → Run workflow**, on
the `main` branch:

| Input | Value |
| --- | --- |
| `release_ref` | Optional branch, tag or full commit SHA resolving to current reviewed `main`. Leave empty for current `main`. |
| `dry_run` | Unchecked: promote Stable images and prepare the draft after all gates pass. Checked: read-only validation only. |

The workflow derives the tag from `BASE_VERSION`, the source from the current `main`
dispatch and the Edge index from its verified promotion receipt. It records those
values in the run summary. No identifiers or tag commands are required.

The owner must record genuine deployment acceptance separately; an automatically
resolved digest does not prove TrueNAS testing. A reviewed publisher-only or
documentation-only delta may reuse prior functional deployment evidence with owner
approval, recording the tested SHA/digest separately from the fresh CI/Edge identity. The latest successful exact-main Build,
Edge and CodeQL runs must pass all required jobs. Edge uploads a small
`edge-promotion-receipt-<attempt>` artifact after successful promotion and
registry readback, containing the exact source, run/attempt and Runtime index
digest (schema 2). Stable verifies the receipt and Runtime `sha-<full-sha>` tag.
For historical receipts with two digests it also verifies the Base revision tag. If Edge has no receipt, the receipt has
expired, a later Edge run is pending/failed, or the resolved digest changes during dispatch, stop; obtain fresh evidence
and a new owner dispatch. Do not substitute the current mutable `edge` tag. This freshness
requirement applies through the last pre-promotion check, not after a successful
Stable promotion.

Dry run uses read-only GitHub access and authenticated read-only GHCR
inspection; it does not build or publish images, create refs or edit releases. It checks the known active
release-tag ruleset protecting updates/deletions while permitting new tags, verifies the Edge
receipt ZIP by artifact ID, run metadata and SHA-256, and rejects a visible
existing release, published version aliases, an older version or inconsistent Stable
aliases before any Stable publication. Draft releases may be invisible to the read-only
token; draft clearance remains pending until the contents-write duplicate check. A fresh owner dispatch is required; workflow
reruns and stale main SHAs are rejected.

After acceptance, the owner dispatches the publisher. Its guarded write sequence
is: read-only validation; draft-aware duplicate Release check and creation or
verification of the exact lightweight tag in the existing contents-write job;
independent Stable image build,
scan and guarded promotion in a packages-write job; then a separate contents-write finalization job that independently reads
all four aliases before creating and verifying the exact GitHub Release draft.
The finalization job automatically attaches `stable-publication-reports.zip` and
`stable-promotion-journal.zip` from the exact same run after verifying their
artifact hashes. It includes the source-access links and never overwrites an
existing asset with different bytes. A successful draft needs no manual file upload.
As in Pollen Levels, review the draft in GitHub Releases and click Publish release
manually. GHCR Stable aliases are already promoted by the authorized workflow;
publishing the GitHub draft does not move them again. No additional long-lived token
or GitHub App is intended. Immediately after the registry promotion guard, the
publisher rechecks the exact source, tag and current CI/Edge evidence before
the first alias write. This is not an atomic lock on main and GHCR: the owner
must pause merges and other Stable writers during the authorized publication
and finalization. A later Edge run can start after this last validation;
it cannot change the accepted evidence of a completed Stable promotion.

### Administrative transition gate

Before enabling writes or creating the protected release tag, the owner must
record a reviewed inventory of historical workflow identities/paths, triggers,
reruns, active jobs and both GHCR packages' writers in #380. The legacy
`.github/workflows/publish-amd64.yml` (workflow ID 318438492) must be explicitly
disabled and all obsolete write paths/in-flight runs controlled. The old file
remains at its original path as an inert workflow with no tag trigger, registry
access or write permission. Keep its existing workflow ID
disabled; do not enable or rerun it. Verify the ID, disabled state and no
unfinished runs on main after the migration. The new publisher checks this
state at preflight and immediately before promotion; the ruleset check does
not prove package writer ACLs.

Keep the active `v*` ruleset with update and deletion restrictions (and existing
non-fast-forward protection). Permit creation of new tags, as in the repository's
other release workflows, so the existing contents-write `GITHUB_TOKEN` can create
the exact tag. No new bypass actor, permission or long-lived token is needed.
The workflow rejects creation restrictions before attempting publication.
If the historical workflow cannot be proved retired, do not create the tag.
Do not remove or rename the inert workflow or relax its disabled state.
The connector's inability to inspect an administrative endpoint is not a pass.
Never test the gate by creating a real release tag or by moving an alias.

The publisher builds Runtime once with Base as an internal stage. Verify the
exact AMD64 child, notices, startup, authentication and isolation. Match the
Ubuntu digest pinned in `versions.env` against BuildKit provenance. SPDX and
Trivy cover the final image. The Chromium ZIP, binary and license records
establish provenance. Trivy does not scan Chromium from that ZIP.
The SPDX document passes `pyspdxtools` with wheels pinned by
`scripts/spdx-validator-requirements.lock.txt`. Installation uses
`pip --require-hashes` and wheels only. If the runner ABI changes, review and
validate the new wheel hashes before releasing. CRITICAL findings block promotion unless a current, explicit
exception covers the exact digests and reports.

If CRITICAL findings require an exception, the publisher opens **CRITICAL
review decision** automatically. Review the exact candidate and evidence in
the auxiliary workflow. Then open **Review deployments**, choose
`critical-review-publication` and approve with the comment empty, or reject. A decision
expires after 15 minutes. A valid approval gives the original job five minutes
to finish promotion, with a fresh check before every registry write. An
interruption requires reconciliation of any writes already completed.

Before enabling this policy, configure `critical-review-publication` with
`eXPerience83` as its sole reviewer, **Prevent self-review** enabled,
administrator bypass disabled, exactly the `main` branch allowed, and no
secrets. The build remains on the original runner. The publisher requires
`actions: write` for the dispatch and cancellation endpoints and
`deployments: read` for the protection checks. No extra token or service is
required. See the [operational CRITICAL review guide](critical-review-pilot.md).

Only the tested Runtime **OCI index** is published. Base is an internal stage. Previous
Base aliases belong to historical releases and are outside this promotion.

| Repository | Aliases |
| --- | --- |
| `ghcr.io/experience83/remote-dev` | `vMAJOR.MINOR.PATCH`, `stable`, `stable-amd64`, `latest` |

Use `ghcr.io/experience83/remote-dev:stable-amd64` as the stable AMD64 selector.

Before writing, the guard reads all four aliases and rejects version-tag
overwrites and downgrades. The publisher rejects workflow reruns. GHCR
promotion is non-atomic. A failed run can leave a subset of the four aliases
updated.

### If GitHub Release finalization fails

Do not rerun the publisher or rebuild images. Keep main and other writers
paused; inspect the original successful publish job, its source/tag and
accepted Edge digest, promotion journal and all four live alias digests.
If they match the exact scanned candidate, inspect the existing GitHub Release
for the protected tag first. If absent, the owner may separately authorize
manual draft creation; if present, verify its source and recorded digests. A draft
must remain a draft until the owner publishes it; a published release must not
be overwritten. Authorize correction only if needed. If any evidence is
missing or an alias differs, reconcile manually; do not create or edit a
Release first.

### Reconcile a partial promotion

1. Freeze all registry writers and historical reruns. Keep the logs,
   `stable-promotion-preflight.json`, promotion metadata and the accepted and
   candidate index digests. Inventory all four aliases from the table,
   recording prior and current digests or absence. Verify the Runtime index
   by digest and its content alias.
2. Identify completed writes, including the version tag. Restore a previous
   release's aliases from its recorded digest or complete the authorized
   promotion using the exact reviewed and scanned index. For historical
   two-package incidents, also reconcile the Base version tag and alias.
3. On the first release, aliases that were absent have no previous digest.
   Restoring absence requires operator approval and verification of every
   affected tag and dependency. Deleting a GHCR package version can delete
   every alias attached to the digest. If safe removal is unavailable, record
   the blocked state and leave the shared version intact.
4. Reread all four aliases after authorized reconciliation, including expected
   absences. Verify the guard's consistency requirements before deciding on
   another attempt.

See GitHub's [package-version deletion and restoration guidance](https://docs.github.com/en/packages/learn-github-packages/deleting-and-restoring-a-package).
Before a new release, administrators must verify the effective `v*` rules and the administrative transition gate above. Older tag workflows predate the guard.

## Operator channel choices

Use one maturity channel in normal deployment configuration and switch it only intentionally:

```dotenv
# Current integrated experimental build
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:edge-amd64

# Stable, once a stable release exists
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev:stable-amd64
```

For exact validation or rollback, pin the immutable digest instead:

```dotenv
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev@sha256:<digest>
```

Do not rely on a mutable tag or the human-readable edge date when exact reproduction matters.

## Stable-release checklist

Before the owner dispatch creates the **Git stable-version tag**, verify the exact reviewed `main` CI/Edge identity and applicable recorded deployment acceptance. For reviewed publisher-only changes the deployment evidence can remain on the previously tested runtime, not an asserted new digest. Check that:

1. Repository validation and the complete AMD64 build/smoke suite pass.
2. The intended administrator-owned TrueNAS root exists and the same-revision bootstrap/preflight succeed.
3. The reference TrueNAS Host Path layout satisfies the Generic/POSIX private-state ACL contract or an explicitly documented equivalent migration decision; run the host ACL audit where applicable.
4. Launcher and enabled agent services use the intended common image digest/reference while keeping disjoint writable/private mounts.
5. The password-free launcher origin/CSP/navigation behavior is verified; it has no agent state/password or container-engine socket and is bound only to the intended trusted/private network. A future central secure-entry design is not part of the current stable claim unless #181 explicitly changes that boundary first.
6. Codex and enabled Antigravity endpoints authenticate through their separate configuration entries; current support does not require those password values to differ or meet a project-imposed minimum length/composition policy.
7. Workspace/project, agent state, GitHub/Git/SSH state and intended runtime state persist across stop/start and recreation.
8. Codex device login, session Resume and the supported autonomous/guarded launch paths work on the target deployment.
9. If Antigravity is included in the support claim, its explicit vendor runtime path, current admission/integrity state and documented experimental support restrictions remain valid; #53 has no unresolved out-of-cycle blocker for the exact claim.
10. Optional external integrations included in the support claim retain their documented privacy/credential boundaries.
11. `CHANGELOG.md` has a dated stable section derived from the reviewed `Unreleased` content.
12. Repository/release evidence contains no credentials, private infrastructure paths or sensitive account/session data.
13. The active release tracker (#462 at this cut) has no unresolved issue that contradicts the stable support claim actually being made.

**After creating the reviewed Git tag: stable-candidate gates, promotion and post-publication acceptance** (in that order):

1. Build Runtime locally with internal Base. Bind the index and AMD64 manifest to the tagged SHA, version and channel. Verify startup, authentication and isolation.
2. Validate notices, SPDX, Chromium evidence and the candidate-bound Trivy report for Ubuntu and language packages. Block `CRITICAL` findings unless the candidate has a valid exception.
3. Check the local index, attestations and source availability. Check immutable Stable versions in the complete GHCR inventory as well as the aliases. A higher version left by a partial promotion blocks an older candidate even if all aliases are stale or absent. Repeat the check immediately before writing the immutable version tag. Push Runtime under `index-sha256-<hex>`, verify the digest and AMD64 child and read back the content alias before writing a version tag. Promote and verify the remaining aliases. Reconcile partial writes by digest.
4. Independently reread all four aliases, create and verify the exact GitHub Release draft, then review and publish it manually in GitHub Releases; verify the published release and latest designation. If a tag exists without a completed release or promotion was partial, reconcile the recorded digests before a new attempt; never blindly rebuild, overwrite or rerun the historical publisher.
5. Test the resulting stable image on TrueNAS under the operator's acceptance plan before declaring the release complete.

Optional/future #181/#170/#124/#95/#159/#71/#112/#121/#148/#151 work is not automatically a stable blocker unless the active release tracker or the corresponding issue identifies a concrete dependency for the release claim.

## Rollback

Record the tested OCI digest and full source revision before changing maturity channels or deploying a new image.

To roll back the image without changing persistent-layout semantics:

```dotenv
REMOTE_DEV_IMAGE=ghcr.io/experience83/remote-dev@sha256:<known-good-digest>
```

Then recreate all stack services from that exact reference.

Rollback must not broaden mounts or silently copy/migrate state. If a newer release changes an on-disk contract, follow the explicitly documented migration/rollback procedure for that contract rather than assuming an older image can safely reinterpret newer persistent data.

### Edge, Beta and Stable source recovery (#453)

A source check failure before export wakes inspection of the original manual owner dispatch. The pinned action checks the Edge, Beta or Stable run ID and the catalog. If sources are missing, it sends only that ID as `publication_run` to `third-party-sources/main`. Sources checks the same incident and remaining pairs before writing. Remote Dev validates the returned run ID and records the link. If recovery is still pending, the runner exits. Sources verifies the public files before appending the catalog. Check the linked run and the public catalog for the exact pairs before proceeding. The next publication validates coverage again. The owner must review publication state before dispatching again. The publisher rejects reruns.

If a push failed, keep the logs and check the Runtime index by digest and its `index-sha256-<hex>` alias. Compare `sha-<commit>`, `edge` and `edge-amd64` with the recorded values. Reconcile any changed tags first. If the upload was incomplete and tags are unchanged, keep the uploaded index and recheck sources before a fresh owner dispatch. For historical two-digest incidents also verify the Base index, content alias and tags. Use the digest and receipt for delivery identity.

The private Source-Recovery App must be installed only on `eXPerience83/third-party-sources` with Actions read/write and Metadata read-only. Configure `SOURCE_RECOVERY_CLIENT_ID` and `SOURCE_RECOVERY_PRIVATE_KEY` in Remote Dev and the exact bot ID variable `SOURCE_RECOVERY_APP_ACTOR_ID` in Sources. The App token is short-lived, explicitly limited to the archive repository and Actions write, revoked by the pinned official token action. No credentials in PRs or logs. The owner-only manual run of **Recover missing sources after a manual publication attempt** on main checks the explicitly scoped installation token's repository list, then performs an App-authenticated `dry_run: true` dispatch and verifies that the archive job was skipped. It never requests an Edge retry. This proves key/token capability and the issued token's repository scope, not the full installation scope or every granted App permission. Verify the complete installation and permission configuration in GitHub settings. No full-installation token is minted. The [24 December 2026 evidence](publication-evidence/2026-12-24.md) covers the historical second attempt. The current workflow binds recovery to `publication_run` and requires a fresh manual dispatch.

## GHCR maintenance: first bounded retirement (#269)

The owner-dispatched **GHCR cleanup** workflow on `main` defaults to `retirement_mode=preview`; its inventory job has read-only permissions. With `runtime_reference_review=true`, it checks manifests, incoming references, aliases and pins. It proposes only Runtime IDs 1225196851, 1283530770 and 1524228192, with their exact historical digests and tags; both children of the #312 index and every other version, including Base, are retained. The already-retired #324 is never selected again. Earlier #489 evidence, run 50023481203, inspected 692/692 Runtime manifests with no errors or incoming references to these roots. A double 404 from the referrers API and fallback tag is OCI evidence, not proof of no external consumers.

Before applying, ensure the mechanism PR has merged after CI and Full Review, publishers have finished, and explicitly review external deployments, rollback, evidence and retention obligations. Do not start new publishers during the operation. A valid preview prints `approval_sha256`, bound to the main SHA, batch and both inventories. Only the owner may start a **new** dispatch with `retirement_mode=apply`, `runtime_reference_review=true`, `approved_plan` set to that hash and `external_refs_reviewed=true`. Do not use Re-run for apply. The isolated write job revalidates the plan and uses only the native Packages API for those three exact IDs; no PAT, age rule, blob or child deletion. It checks inventories and pinned/alias manifest accessibility before and after each DELETE. Main changes, another active workflow, errors, denied access or ambiguous outcomes stop the batch without retry. These checks are not a global registry lock. If a batch is partly applied, reconcile the receipt and review again before any intervention; never blindly rerun. If all three roots are no longer active, preview issues no new approval. A successful preview neither authorizes nor proves deletion. The token must have effective package administration permission and the API may reject public versions under its limits. Record actual results and retain publication and source evidence separately.

Apply additionally requires `preview_run`, the ID of a successful run of the same workflow, owner and main revision, with the exact approval marker in its logs. Preserve the `GHCR_BASELINE` receipt before applying: it contains the public Runtime inventory and only the private Base inventory hash. Save logs before expiration; the Base hash detects changes but cannot reconstruct its inventory.

The `diagnostic` mode retains a full reference review without issuing approval, including after a partially retired batch. GitHub CLI may label lines `UNKNOWN STEP`; the verifier independently requires full-preview step success through the Jobs API.
