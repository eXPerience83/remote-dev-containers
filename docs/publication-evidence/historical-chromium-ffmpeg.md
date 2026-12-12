# Historical bundled Chromium / FFmpeg — AMD64 evidence, 2026-12-12

Tracking: #53, #462. This is a bounded record of the operator's non-executing inspection and staged source files. **Exact FFmpeg fork sources, DEPS and original notices are now publicly delivered; complete linked-work/relink materials and historical recipient access remain open.** No legal certification or change to current browser-free images.

## Exact historical artifacts

| Browser revision | Chromium version | Historical Remote Dev commit | Canonical Edge run | ZIP bytes | ZIP SHA-256 |
| --- | --- | --- | --- | ---: | --- |
| 1254 | 158.0.8127.18 | `2410fea167c14bbab6fecc4b3ea41177741a7146` | [43231907974](https://github.com/eXPerience83/remote-dev-containers/actions/runs/43231907974) | 131998580 | `18352d22cb0cdf520cbff2ad8c41391f0e02a72886cb53b0fde4bdfc4bd075d6` |
| 1255 | 159.0.8154.6 | `4b9dbcfe313db174932dfb24701b5e5c1a2c9591` | [44890871082](https://github.com/eXPerience83/remote-dev-containers/actions/runs/44890871082) | 131851262 | `77a6442fd3c8acd3bef9e1067fc26f5ef464277d22f0e8cb58dc3e4077a3e458` |

Original [1254 AMD64 archive](https://cdn.playwright.dev/builds/cft/158.0.8127.18/linux64/chrome-headless-shell-linux64.zip) and [1255 AMD64 archive](https://cdn.playwright.dev/builds/cft/159.0.8154.6/linux64/chrome-headless-shell-linux64.zip) matched the corresponding pinned archive manifests, per operator. Historical Stable v0.3.0, v0.3.1 and v0.4.0 also bundled revision 1255. This evidence does not establish ARM64 distribution or coverage.

| Revision | Executable bytes / SHA-256 | Original LICENSE.headless_shell bytes / SHA-256 |
| --- | --- | --- |
| 1254 | 216599888 / `41ff61e6e65b8d16b40631f4f094b46ec02f1a0f5375ae477c1d478f1fc2d89d` | 2342403 / `dd98ccbd268687cc52554f51179fe9781ea87bd94cb2afad803b24d6cc087217` |
| 1255 | 216255824 / `24eb0a14de64ab0c9c2e283a5512ca817db64af8fd853cdb4d818f19a8e23b9b` | 2293456 / `fe9fd59e07a27efa69c816d4726b68564df93cd4b666eb81ac75df9dd61e2f92` |

Both executables are stripped ELF64 x86-64 PIE. Neither ZIP contains libffmpeg.so; DT_NEEDED contains neither libffmpeg nor libav libraries, and no dynamic avcodec_/avformat_ symbols were found. The binaries contain Chromium FFmpeg decoder/demuxer identifiers and internal FFmpeg strings. Both original notices identify FFmpeg LGPL-2.1-or-later. The pinned fork GN files use a source_set for a non-component build. Together these observations strongly support embedded FFmpeg code, not a replaceable external shared library; actual vendor GN args have not been independently recovered. Do not rely on absence of dynamic symbols alone.

## Published source materials

| Revision | Fork commit (from exact Chromium DEPS) | Tarball bytes | SHA-256 |
| --- | --- | ---: | --- |
| 1254 | [42a2a7a2b2ceb0b1554af1e99a8cdaae189404bb](https://chromium.googlesource.com/chromium/third_party/ffmpeg/+/42a2a7a2b2ceb0b1554af1e99a8cdaae189404bb) | 19167289 | `70c42d833fd223daa9fd509a3e0ae7731e264f093885777fc987a35738622406` |
| 1255 | [50888952b9399d6f95316f19916d1a8ba31765d5](https://chromium.googlesource.com/chromium/third_party/ffmpeg/+/50888952b9399d6f95316f19916d1a8ba31765d5) | 19167587 | `bbe3dc3d94c4483a8d6cd66f5022c37c4ebb025992a3c22189df63578d59df6d` |

Operator staged exact fork tarballs, DEPS, original notices, ELF inspection records, README and SHA256SUMS in Exchange. DEPS SHA-256: 158.0.8127.18 `3cc6c8cf39333b06915b52ee89352fa0c74607929d74b8e9f41b868c6595be81`; 159.0.8154.6 `c3a944e29f04623e46235dd857da0f705b8678661e8f9356188084fdd402d9cd`. Forks include BUILD.gn, ffmpeg_options.gni, generated source lists and Chrome/Chromium Linux x64 configurations. These identities are operator-reported except for pinned ZIP identity and the accessible upstream revision 1254 tree `4321478b88307d7c56cda587d5a004161db3a922`. On 2026-12-12 the owner published the [source-only release](https://github.com/eXPerience83/third-party-sources/releases/tag/chromium-ffmpeg-rev1254-rev1255) (ID 479241855), checked anonymous public downloads against the SHA256SUMS (SHA-256 `b48cc3516728328908bce16501a14629a22476ce2bd9b5958b8bb3b6096ad8e2`), and confirmed Latest unchanged. The connector independently verified all seven asset names, sizes, digests and published state. The rev1254 notice digest above corrects the missing digit in the original operator transcript; it matches the actual public asset metadata. Download all seven assets and run `sha256sum -c SHA256SUMS`. See [manifest](https://github.com/eXPerience83/third-party-sources/blob/main/manifests/chromium-ffmpeg-rev1254-rev1255.json). The connector did not independently download the bytes.

## Remaining recipient access / relinking work

Under [LGPL 2.1 sections 4 and 6](https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html), providing library source alone is not sufficient for the linked executable case. Provide the exact corresponding fork, original notices and sufficient machine-readable linked work (source and/or objects) and build controls to let recipients modify FFmpeg and relink. A stock FFmpeg tarball, generic upstream homepage, or instructions to swap a non-existent libffmpeg.so do not meet that objective.

1. **Completed source subset publication:** exact forks, DEPS and notices published and anonymous hashes verified by owner; do not call this complete relink delivery.
2. Chromium source commits are [6449d9f9a6a906edff724b7b220199b3fde4615c](https://github.com/chromium/chromium/tree/6449d9f9a6a906edff724b7b220199b3fde4615c) (1254) and [98a2592026af8d673b9fa83b626ac68bdf4ae78a](https://github.com/chromium/chromium/tree/98a2592026af8d673b9fa83b626ac68bdf4ae78a) (1255), with exact DEPS published. Both upstream `infra/config/gn_args/gn_args.star` files define generic `headless_shell` with `no_codecs` (media_use_ffmpeg=false), which is not sufficient evidence for the distributed binary's FFmpeg-enabled build. Obtain actual vendor build recipe/flags and required link inputs, or an equivalent complete source-based route. Confirm the Chrome for Testing variant against actual artifacts rather than guess GN flags. The [official Linux build guide](https://chromium.googlesource.com/chromium/src/+/main/docs/linux/build_instructions.md) is a starting point only. Non-FFmpeg object files and full Chromium source checkout were not acquired by the operator. Verify the resulting route on the exact historical versions, including user modification of the library, before claiming sufficiency. If upstream cannot supply the needed inputs, record the gap and pursue an upstream request or targeted legal review, not a speculative compliance claim.
3. Provide a persistent public access path alongside historical binaries and notices, including additive directions on Stable v0.3.0/v0.3.1/v0.4.0 and historical Edge mapping. Preserve original versions and earlier-recipient access; deletion of old images is not a substitute for their distribution obligations.

New images keep Chromium optional and absent from the distributed layers; do not extend this historical archive to every vendor download. Preserve the existing publication gates. No new scanner, build workflow, or general licensing audit.
