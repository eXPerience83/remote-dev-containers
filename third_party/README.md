# Third-party software and notices

Remote Dev project code is licensed under Apache-2.0. Software bundled into the images keeps its own upstream license, notices, trademarks and terms.

The source of truth for **distributed image components** is `third_party/inventory.json`. It lists components and their version sources and notice paths. To identify software distributed by the base and Codex images for this source revision, include entries with the applicable `image_scope` (`both`, `base` or `final`), excluding `optional` entries such as `chromium-headless-shell`. Optional entries track required notices, not shipped browser binaries. It is intentionally declarative: this project does not attempt to parse every possible Docker, shell or package-manager command. `versions.env` may additionally carry explicitly documented review metadata for optional software that is **not** distributed; such keys must be excluded deliberately from the image-inventory comparison and must not be represented as image/SBOM content.

## Inspecting a built image

```text
remote-dev-notices
remote-dev-notices --versions
remote-dev-notices --list
remote-dev-notices --check
```

The canonical path is `/usr/share/doc/remote-dev`.

Repository-preserved license and NOTICE files live below `third_party/components/`. Node.js and npm notices are copied from the exact installed runtime artifacts during the image build. Playwright MCP is included in both images. For the new experimental browser-free builds, Chromium Headless Shell is an optional vendor download, not included in either image. Published Stable v0.4.0 and earlier Edge builds with bundled Chromium are unaffected; consult the inventory for their exact source revision. Its complete reviewed archive notice is retained under `optional/chromium/`; all included and optional notice files must pass `remote-dev-notices --check`. The updater keeps the Chromium archive revision and version aligned with the pinned Playwright package and its architecture-specific SHA-256 manifests. The separate Playwright FFmpeg video helper is deliberately omitted; this does not assert that Chromium contains no embedded FFmpeg code. Ubuntu packages retain their package-provided files under `/usr/share/doc/<package>/copyright`. Distribution terms and inventory completeness remain subject to the human review in #53.

The Python runtime comes from architecture-specific `python-build-standalone` `install_only_stripped` artifacts recorded in `mise.lock`. Those compact artifacts omit the full distribution's top-level `PYTHON.json` and `licenses/` metadata, so `scripts/sync-python-runtime-notices.py` selects the matching full archive from the same immutable release, verifies its GitHub-published SHA-256 and extracts only the legal metadata. `scripts/compact-python-runtime-notices.py` then preserves a reviewable subset containing the Python version, target, license identifiers, extension-to-license relationships and referenced license paths instead of committing the complete build metadata. AMD64 and ARM64 must expose the same license texts. The exact install and full artifact URLs, sizes and hashes remain in `components/python-build-standalone/manifest.json`.

The current upstream full archives reference but omit the zlib-ng 2.2.4 and zstd 1.5.7 license files. Those two texts are supplemented from the exact official `python/cpython-source-deps` tags with reviewed SHA-256 values. Any other referenced-but-missing license makes synchronization fail rather than being guessed or silently omitted.

`standalone-artifact-inspection.md` and its JSON companion record a bounded inspection of the exact AMD64 and ARM64 GitHub CLI, Codex CLI, its code-mode host companion, ttyd, mise, uv, yq, shfmt and actionlint assets currently pinned by the repository. The inspection confirms whether each release archive carries separate legal files and whether an embedded file matches the version-specific notice preserved here. It is current-version evidence, not a generic dependency-license scanner.

`scripts/sync-standalone-artifact-inspection.py` refreshes this evidence only for those nine explicitly supported components. It downloads an asset only when its pinned version, URL, SHA-256 or preserved repository notice changed, verifies the repository-controlled digest before inspection, supports only the known `tar.gz` and raw-binary packaging forms and never extracts an archive into the filesystem. The daily upstream workflow runs it after updating pins and `mise.lock`, so the generated JSON and Markdown remain in the same reviewable pull request as the version change.

CI remains offline for this evidence: `scripts/validate-standalone-artifact-inspection.py` compares the committed report's component versions, asset URLs and SHA-256 values with `versions.env` and `mise.lock`. An update PR cannot pass validation with stale evidence, while ordinary builds do not redownload release assets.

`antigravity-cli-inspection.md` and its JSON companion record the separate pre-implementation inspection of Google's optional proprietary CLI. The dedicated read-only workflow downloads the current official installer into an ephemeral credential-free home, records bounded metadata for the installer and resulting executable, and uploads no vendor bytes. This evidence supports the no-redistribution and explicit vendor-install decision in `optional-agents.md`; Antigravity remains outside the image inventory and image SBOM because it is not bundled.

Context7 follows the same non-distribution accounting boundary for its optional authentication CLI. `CONTEXT7_CLI_VERSION` and `CONTEXT7_CLI_SRI_SHA512` in `versions.env` record only the exact top-level CLI artifact whose transient `login --no-browser` surface Remote Dev has reviewed. The CLI is resolved/downloaded from the official public npm registry only after explicit user action and is removed afterward; it is intentionally absent from `third_party/inventory.json`, image notices and image SBOM content.

The broader human review is tracked by the standing six-month maintenance issue #53, with additional reviews before stable releases and when distribution terms, packaging, authentication or optional-agent policies change. The owner's **2026-11-14** support decision and the strict distinction between **no proprietary CLI redistribution** and **Google's separate third-party service-access terms** are documented in the [source-backed official-CLI remote-terminal policy](../docs/antigravity-remote-terminal-policy.md) ([español](../docs/antigravity-remote-terminal-policy.es.md)). This human optional-provider disposition is not a review of all current image license notices and does not advance `third_party/inventory.json.reviewed_on`.

## Maintenance contract

For a version update to a **distributed image component**, the same pull request must:

1. update `versions.env`;
2. update the matching entry in `third_party/inventory.json`;
3. review and replace any repository-preserved or artifact-derived license or NOTICE file whose upstream text changed;
4. refresh the bounded standalone-artifact report when GitHub CLI, Codex CLI, its code-mode host companion, ttyd, mise, uv, yq, shfmt or actionlint changes;
5. pass `scripts/validate-third-party-inventory.sh` and the component-specific notice validators;
6. build both images and pass `remote-dev-notices --check`.

The ttyd Linux release binaries use the upstream static native dependency recipe. The [native dependency notices](components/ttyd/NATIVE-NOTICES.txt) preserve the exact recipe-selected library versions and original license texts, separately from ttyd's own MIT license and the OSC52 client. A changed `TTYD_VERSION` requires manual review of the upstream build recipe, dependency notices and the `ttyd-native-dependencies` inventory version before the existing updater proceeds. Do not mechanically replace the ttyd version in the dependency notice provenance. The native notices also preserve the toolchain release's musl COPYRIGHT and matching GCC snapshot license and runtime exception texts. The compiler/toolchain itself is not shipped with ttyd; actual linked-file closure and applicability of the GCC runtime exception remain under #426 review. This is not a claim that the full GCC toolchain or its sources must be redistributed.

When a Python standalone artifact changes, review its exact release and build identity, Berkeley DB/CPython source references and any changed linked-module or patch requirements in the same dependency-update PR. Reuse the existing artifact manifest and notice review; archive only missing required sources and update the directions before distributing that version. A version match alone does not establish an unchanged build.

Explicit non-distributed review metadata is maintained separately from that image-inventory contract. Changing such a pin still requires the owning legal/privacy/supply-chain review and focused tests, but must not create a fake distributed-component inventory entry.

Renovate owns standard dependency references that it understands directly, such as Dockerfile frontend images, the Ubuntu base image and pinned GitHub Actions. The custom upstream workflow owns Codex, GitHub CLI, ttyd, mise, Python, Node.js, npm, uv and the six PR2 validation CLIs because those updates also require architecture-specific digests, runtime-lock regeneration and legal-inventory synchronization. It also owns detection/proposal of reviewed metadata for optional Context7 CLI and, once #83 is complete, Antigravity review evidence without turning either optional agent into image content. Each dependency has one automation owner.

The daily upstream workflow runs `scripts/update-third-party-inventory.py --write` after changing distributed version pins. For each already inventoried repository-sourced component it updates the exact source URL and downloads the legal document from the new version tag into the same pull request. When `mise.lock` changes the Python artifact, `scripts/regenerate-mise-lock.sh` regenerates and compacts the bounded Python legal metadata before the update commit is created. It then runs `scripts/sync-standalone-artifact-inspection.py` to refresh exact packaging evidence for any changed supported standalone asset. Downloads are restricted to explicitly approved HTTPS hosts and preserved notice paths are confined to `third_party/`.

Changed legal text and changed packaging evidence are never accepted silently: they remain visible in the pull-request diff for human review. The robot updates `refreshed_on` when it prepares new candidate documents; `reviewed_on` records a human review and is not changed automatically. If a version-specific URL cannot be derived safely, an upstream document cannot be downloaded, an artifact digest disagrees, AMD64 and ARM64 legal-file findings differ or a referenced license is missing, the maintenance workflow fails before creating an incoherent update commit.

CI compares distributed tool version keys in `versions.env` with the declarative image inventory. Explicitly documented non-distributed review metadata such as `CONTEXT7_CLI_VERSION` and `CONTEXT7_CLI_SRI_SHA512` is excluded from that equality check and validated by its owning feature tests. A new **distributed** pinned tool still requires an explicit inventory entry; the validator does not implement a general-purpose Docker or shell parser.

Generated SPDX SBOM files describe the software included in the images. The optional Chromium executable is not added as an installed package or image file. `scripts/chromium-sbom-evidence.py` binds the SPDX to the exact image and checks the empty browser root and all saved Docker image layers for Chromium payloads. The separate `chromium-evidence-*.json` records the pinned archive URL/SHA-256, reviewed executable SHA-256 from the immutable build receipt, complete optional notice SHA-256 and number of checked layers. The image build inspects the verified archive and removes its extracted payload within the same RUN; the user installs it directly from the vendor. This is provenance, not a Chromium CVE scan or retrospective clearance of previous distributions. The full notice is preserved in `optional/chromium/` and required by the negative notice test. Generated inventories do not replace applicable upstream notices or human review in #53 and #426.

## Obtaining third-party source files

The public [third-party source archive](https://github.com/eXPerience83/third-party-sources/releases) provides original source files and checksum manifests without a GitHub account or fee. The links below refer to specific source sets, not to all versions of every image. These instructions are also available offline through the shared About & licenses menu or the command `remote-dev-notices`.

- **Ubuntu:** download the archive and checksum files from the [208-package Ubuntu source set](https://github.com/eXPerience83/third-party-sources/releases/tag/ubuntu-2406eb4b31c6). Compare the actual image's installed source package/version pairs with `source-pairs.tsv` and consult the [shared Ubuntu catalog](https://github.com/eXPerience83/third-party-sources/blob/main/catalog.json) for additional sets. The exact installed pairs can be obtained offline with:

  ```sh
  dpkg-query -W -f='${db:Status-Status}\t${source:Package}\t${source:Version}\n' \
    | awk -F '\t' '$1 == "installed" {print $2 "\t" $3}' \
    | LC_ALL=C sort -u
  ```

  Download the archive and `SHA256SUMS` into one directory and run `sha256sum -c SHA256SUMS`. After extraction, verify the individual source files with the included `SOURCE-SHA256SUMS`.
- **Python and Berkeley DB:** for the Astral standalone build release 20261026, download CPython 3.14.10, CPython 3.15.2, Berkeley DB 6.0.19 and the exact Astral build recipe/patch tree from [Python and Berkeley DB sources](https://github.com/eXPerience83/third-party-sources/releases/tag/python-build-standalone-20261026). Download all five assets and run `sha256sum -c SHA256SUMS`. The [version-specific source manifest](https://github.com/eXPerience83/third-party-sources/blob/main/manifests/python-build-standalone-20261026.json) records the source identities and the upstream build commit. Compare the image's Python versions (`remote-dev-notices --versions`) and its bundled `components/python-build-standalone/manifest.json` and `components/python-build-standalone-315/manifest.json` release identities with that manifest. The bundled Berkeley DB Sleepycat license clause 3 requires source-access information for the DB software and accompanying software that uses it. This archive supplies the identified original sources and build recipe for that set; other linked-module or historical obligations may require additional files.

If a shipped version or build identity is not represented, or a required source is missing or inaccessible, contact the maintainer through [source-access issue #426](https://github.com/eXPerience83/remote-dev-containers/issues/426). Do not substitute a newer source version. The published sets are verified for public retrieval, not a certification of complete corresponding-source coverage of all images. Applicable equivalent-access, relinking and retention requirements remain separate.

## Ubuntu source access

Treat Ubuntu's official base and APT packages as a platform for maintenance; each package retains its own terms. Keep the existing package copyright files and common licenses. [Microsoft's Linux legal metadata instructions](https://github.com/microsoft/containerregistry/blob/main/legal/Linux-Legal-Metadata.md) illustrate how to use native package metadata rather than maintain another manual inventory.

The existing Build/Edge/Stable workflows derive `ubuntu-sources-base.json` and `ubuntu-sources-remote-dev.json` from their validated SPDX reports, using only Python's standard library. Each contains the image identity reported by the SPDX, its SHA-256, exact Ubuntu source names and versions, the related binary SPDX IDs and version-specific Launchpad source release locators. Different versions remain distinct; missing source identity fails visibly. The same workflow step reads installed source package/version fields from the exact built image using `dpkg-query` in a disposable, read-only, network-disabled container with all capabilities dropped. It compares source/version multiplicities, including installed inherited packages, and fails on a mismatch. `dpkg_source_records_verified` is true only after that comparison; when regenerating from SPDX alone it is false. This checks the final installed package database, not every historical OCI layer or the source archives. It is not legal approval: `source_access_verified` remains false.

To reproduce it from a downloaded report:

```sh
python3 scripts/ubuntu-source-index.py sbom-publish-remote-dev.spdx.json ubuntu-sources-remote-dev.json
```

The [shared third-party source archive](https://github.com/eXPerience83/third-party-sources) contains the [initial published Ubuntu source set](https://github.com/eXPerience83/third-party-sources/releases/tag/ubuntu-2406eb4b31c6), 208 exact installed source versions matching Edge e5bf775 (base index digest `sha256:f866e9eb4695433104b26c8e79fb25bbb9dd911001135d4d0b053fa61b54f93c`; runtime index digest `sha256:888668c08aec448d37c2d8bf491d9a95c9fe40b6aade9cf80855b38c764f2dbc`). Maintainer terminal evidence on 2026-12-05 confirms all four public download hashes. This mapping covers installed Ubuntu source identities only, not the full image's corresponding-source obligations.

The existing Build/Edge/Stable steps also run `scripts/check-ubuntu-source-archive.py` against their native-verified indexes. It reads the shared public catalog and only small release manifests, verifies manifest hashes and probes the source archive URL without downloading its payload. The report `ubuntu-source-archive-comparison.json` records the union of matching installed source versions and unmatched pairs. Drafts and other distributions do not count; unavailable/invalid metadata produces an advisory `unknown` result, and new versions produce an `unmatched` warning when the catalog is available. This is a read-only discovery check, not an approval or publication gate; it deliberately leaves `source_access_verified` false. Retrieve only missing sources and review them before adding immutable shared archive entries. The owner still must resolve applicable missing source access before distributing any candidate or release.

For actual redistribution, use the exact image's index and [Ubuntu source retrieval guidance](https://ubuntu.com/project/docs/contributors/setup/get-the-source-of-a-package/) (APT source indexes, Launchpad and [Ubuntu Snapshot Service](https://snapshot.ubuntu.com/)) to locate the complete corresponding sources and verify their availability and applicable terms. An inherited version may have disappeared from the live archive or from the build-date snapshot. The final image's installed-package SPDX does not establish coverage of every inherited layer or non-APT component. Resolve missing versions, applicable source/relinking obligations and retention before distributing the relevant binary; use a separately retained source copy only where needed. GPLv3 section 6(d) allows third-party source servers with equivalent access and clear directions, but the distributor remains responsible; GPLv2 conditions differ ([GNU FAQ](https://www.gnu.org/licenses/gpl-faq.html)). Do not claim that a link, a successful HTTP request or an index alone is sufficient.

Keep exact published-image SPDX reports, source locators and digest mapping available alongside release information, not solely expiring Actions artifacts. The owner must establish the applicable public source-access mechanism before promotion; the Stable workflow rebuilds images and promotes tags before preparing a draft, so a prior Edge index or a private draft alone cannot satisfy that gate. Use the actual Stable reports when attaching evidence to its release. This change only generates evidence in existing reports; it does not change promotion or release permissions, automatically publish assets, download source archives, or close #426/#53. The [Canonical IP policy](https://canonical.com/legal/intellectual-property-policy) remains separate from individual package licenses.

## Distribution boundaries

The base image contains Ubuntu packages, GitHub CLI, ttyd, mise, Python, Node.js, npm, uv, the isolated Ruff/pytest/pre-commit CLI environments, Mike Farah yq, shfmt and actionlint. The final image adds OpenAI Codex CLI.

Antigravity CLI, Context7 CLI, Claude Code and similar vendor-governed/optional tools are not downloaded or redistributed by the current images. Context7 CLI may be downloaded transiently from npm only during explicit device authentication and is removed before the resulting key is adopted. Their policy is documented in the relevant optional-agent/integration documentation.

The standard OCI `org.opencontainers.image.licenses` annotation is not set to a project-only value, because the images aggregate software under multiple licenses. Custom labels identify the Remote Dev project license and the notice path without relicensing bundled components.

This inventory is an attribution and maintenance record, not legal advice.

PR2 Python CLI wheel/license closure is preserved under `components/python-clis/`, bound to native mise/uv graphs by `manifest.json`. Refresh with `scripts/sync-python-cli-notices.py --write`; the default invocation checks offline. Includes conditional graph packages conservatively and license files from virtualenv seed wheels. New distribution boundaries require #53 human review; `reviewed_on` is not advanced automatically.
