# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
ARG UBUNTU_VERSION=26.04
ARG UBUNTU_DIGEST=sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd
FROM ubuntu:${UBUNTU_VERSION}@${UBUNTU_DIGEST}

# Re-declare the pre-FROM arguments so they are available inside this build stage.
ARG UBUNTU_VERSION
ARG UBUNTU_DIGEST
ARG TARGETARCH
ARG BASE_VERSION=0.4.3
ARG PLAYWRIGHT_MCP_VERSION=0.0.88
ARG GH_VERSION=2.108.0
ARG GH_AMD64_SHA256=09e70fd99387e52be0194131aafbac111d3404970ccc0a936f77654bba5f691e
ARG GH_ARM64_SHA256=46bb1b078dc84ce817b6a14dc1eeb3e1d7c7e6c16f61a84b73ed8a2f4466df02
ARG TTYD_VERSION=1.7.7
ARG TTYD_AMD64_SHA256=8a217c968aba172e0dbf3f34447218dc015bc4d5e59bf51db2f2cd12b7be4f55
ARG TTYD_ARM64_SHA256=b38acadd89d1d396a0f5649aa52c539edbad07f4bc7348b27b4f4b7219dd4165
ARG MISE_VERSION=2026.12.13
ARG MISE_AMD64_SHA256=5f60bd854e7d8c8d48554dd4e15e10d62225755413b1e8fd3a08eebff482acdf
ARG MISE_ARM64_SHA256=cd01b6306bb8e9fc9d5620b8ef9715b48462e1d7e064b65a1bf0f32e3368535f
ARG PYTHON_VERSION=3.14.11
ARG PYTHON_315_VERSION=3.15.3
ARG NODE_VERSION=26.15.1
ARG NPM_VERSION=12.2.3
ARG UV_VERSION=0.14.0

LABEL org.opencontainers.image.title="Remote Dev Base" \
      org.opencontainers.image.description="Community remote development base for browser-hosted coding agents; third-party source access: https://github.com/eXPerience83/third-party-sources/releases" \
      org.opencontainers.image.version="${BASE_VERSION}" \
      org.opencontainers.image.base.name="docker.io/library/ubuntu:${UBUNTU_VERSION}@${UBUNTU_DIGEST}" \
      io.github.experience83.remote-dev.project-license="Apache-2.0" \
      io.github.experience83.remote-dev.license-scope="Remote Dev project code only; bundled components retain upstream terms" \
      io.github.experience83.remote-dev.third-party-notices="/usr/share/doc/remote-dev/third_party"

ENV DEBIAN_FRONTEND=noninteractive \
    TZ=Etc/UTC \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    HOME=/root \
    TERM=xterm-256color \
    COLORTERM=truecolor \
    REMOTE_DEV_UBUNTU_VERSION=${UBUNTU_VERSION} \
    MISE_NOT_FOUND_AUTO_INSTALL=false \
    MISE_NOT_FOUND_SYSTEM_FALLBACK=false \
    MISE_DATA_DIR=/opt/remote-dev/mise \
    MISE_CACHE_DIR=/opt/remote-dev/mise-cache \
    MISE_SYSTEM_CONFIG_DIR=/etc/mise \
    MISE_SYSTEM_CONFIG_FILE=/etc/mise/config.toml \
    PATH=/opt/remote-dev/mise/shims:/opt/remote-dev/mise/bin:/root/.local/bin:${PATH} \
    GH_CONFIG_DIR=/root/.config/gh \
    GH_HOST=github.com \
    GH_PAGER=cat \
    GH_NO_UPDATE_NOTIFIER=1 \
    GH_NO_EXTENSION_UPDATE_NOTIFIER=1 \
    DO_NOT_TRACK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/remote-dev/playwright-browsers

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# APT repositories are moving inputs even when the Ubuntu image digest is pinned.
# Final images follow current Ubuntu security revisions, then pass smoke tests and
# vulnerability scans before public tags are promoted.
# Retain the original and first APT transaction source identities: upgrading
# packages does not remove their earlier bytes from the inherited image layers.
# Request both inherited shadow packages explicitly so APT applies security
# updates even when the pinned Ubuntu image still ships an older revision.
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    --mount=type=bind,source=scripts/capture-ubuntu-layer-sources.sh,target=/tmp/capture-ubuntu-layer-sources.sh,ro \
    install -d -m 0755 /usr/share/remote-dev \
    && /bin/bash /tmp/capture-ubuntu-layer-sources.sh > /usr/share/remote-dev/ubuntu-layer-notices.tsv \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        bind9-dnsutils \
        build-essential \
        bzip2 \
        ca-certificates \
        curl \
        fd-find \
        file \
        fzf \
        gettext-base \
        git \
        git-lfs \
        gzip \
        iproute2 \
        jq \
        less \
        libbz2-dev \
        libffi-dev \
        liblzma-dev \
        libreadline-dev \
        libsqlite3-dev \
        libssl-dev \
        login.defs \
        lsof \
        nano \
        netcat-openbsd \
        openssh-client \
        openssl \
        passwd \
        patch \
        pkg-config \
        procps \
        ripgrep \
        rsync \
        shellcheck \
        sqlite3 \
        tar \
        tini \
        tmux \
        tree \
        tzdata \
        unzip \
        wget \
        xz-utils \
        zip \
        zlib1g-dev \
        zstd \
    && ln -sf /usr/bin/fdfind /usr/local/bin/fd \
    && git lfs install --system \
    && /bin/bash /tmp/capture-ubuntu-layer-sources.sh >> /usr/share/remote-dev/ubuntu-layer-notices.tsv \
    && cut -f1-3 /usr/share/remote-dev/ubuntu-layer-notices.tsv > /usr/share/remote-dev/ubuntu-layer-sources.tsv \
    && rm -rf /var/lib/apt/lists/*

# Compare the effective inputs before downloading tools, while Python is unavailable.
RUN --mount=type=bind,source=scripts,target=/src/scripts,ro \
    --mount=type=bind,source=third_party,target=/src/third_party,ro \
    --mount=type=bind,source=versions.env,target=/src/versions.env,ro \
    REMOTE_DEV_BUILD_ARCH="${TARGETARCH}" \
    REMOTE_DEV_GH_VERSION="${GH_VERSION}" \
    REMOTE_DEV_GH_AMD64_SHA256="${GH_AMD64_SHA256}" \
    REMOTE_DEV_MISE_AMD64_SHA256="${MISE_AMD64_SHA256}" \
    REMOTE_DEV_NODE_VERSION="${NODE_VERSION}" \
    REMOTE_DEV_NPM_VERSION="${NPM_VERSION}" \
    REMOTE_DEV_UV_VERSION="${UV_VERSION}" \
    REMOTE_DEV_TTYD_VERSION="${TTYD_VERSION}" \
    REMOTE_DEV_MISE_VERSION="${MISE_VERSION}" \
    REMOTE_DEV_PLAYWRIGHT_MCP_VERSION="${PLAYWRIGHT_MCP_VERSION}" \
    REMOTE_DEV_PYTHON_VERSION="${PYTHON_VERSION}" \
    REMOTE_DEV_PYTHON_315_VERSION="${PYTHON_315_VERSION}" \
    bash /src/scripts/validate-third-party-inventory.sh --build-inputs

# GitHub CLI: exact release asset verified against a repository-controlled SHA-256.
RUN case "${TARGETARCH}" in \
      amd64) gh_arch=amd64; expected_sha="$GH_AMD64_SHA256" ;; \
      arm64) gh_arch=arm64; expected_sha="$GH_ARM64_SHA256" ;; \
      *) echo "Unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
    && workdir="$(mktemp -d)" \
    && cd "$workdir" \
    && archive="gh_${GH_VERSION}_linux_${gh_arch}.tar.gz" \
    && curl --fail --silent --show-error --location --retry 3 --retry-all-errors --connect-timeout 10 --max-time 300 \
      "https://github.com/cli/cli/releases/download/v${GH_VERSION}/${archive}" -o "$archive" \
    && printf '%s  %s\n' "$expected_sha" "$archive" | sha256sum -c - \
    && tar -xzf "$archive" \
    && install -m 0755 "gh_${GH_VERSION}_linux_${gh_arch}/bin/gh" /usr/local/bin/gh \
    && cd / \
    && rm -rf "$workdir"

# ttyd: exact release asset verified against a repository-controlled SHA-256.
RUN case "${TARGETARCH}" in \
      amd64) ttyd_arch=x86_64; expected_sha="$TTYD_AMD64_SHA256" ;; \
      arm64) ttyd_arch=aarch64; expected_sha="$TTYD_ARM64_SHA256" ;; \
      *) echo "Unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
    && workdir="$(mktemp -d)" \
    && cd "$workdir" \
    && asset="ttyd.${ttyd_arch}" \
    && curl --fail --silent --show-error --location --retry 3 --retry-all-errors --connect-timeout 10 --max-time 300 \
      "https://github.com/tsl0922/ttyd/releases/download/${TTYD_VERSION}/${asset}" -o "$asset" \
    && printf '%s  %s\n' "$expected_sha" "$asset" | sha256sum -c - \
    && install -m 0755 "$asset" /usr/local/bin/ttyd \
    && cd / \
    && rm -rf "$workdir"

# mise: exact release asset verified against a repository-controlled SHA-256.
RUN case "${TARGETARCH}" in \
      amd64) mise_arch=x64; expected_sha="$MISE_AMD64_SHA256" ;; \
      arm64) mise_arch=arm64; expected_sha="$MISE_ARM64_SHA256" ;; \
      *) echo "Unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
    && workdir="$(mktemp -d)" \
    && cd "$workdir" \
    && asset="mise-v${MISE_VERSION}-linux-${mise_arch}" \
    && curl --fail --silent --show-error --location --retry 3 --retry-all-errors --connect-timeout 10 --max-time 300 \
      "https://github.com/jdx/mise/releases/download/v${MISE_VERSION}/${asset}" -o mise \
    && printf '%s  %s\n' "$expected_sha" mise | sha256sum -c - \
    && install -m 0755 mise /usr/local/bin/mise \
    && cd / \
    && rm -rf "$workdir"

# Runtime config and resolved artifacts are immutable build inputs. Create the
# system-config directory explicitly before COPY: BuildKit applies COPY --chmod
# to an implicitly-created destination directory, which made /etc/mise mode 0444
# in pushed images and prevented unprivileged runtimes from traversing it.
RUN install -d -o 0 -g 0 -m 0755 \
      "$MISE_SYSTEM_CONFIG_DIR" \
      "$MISE_DATA_DIR" \
      "$MISE_CACHE_DIR"
# Keep canonical system names so mise can discover them even if an image consumer
# drops env overrides; preserve repository-named copies for existing readers.
COPY --chmod=0444 mise.toml /etc/mise/config.toml
COPY --chmod=0444 mise.lock /etc/mise/config.lock
COPY --chmod=0444 mise.toml mise.lock /etc/mise/
COPY .mise/locks/ /etc/mise/.mise/locks/

# Keep Python 3.14 as the image default while bundling 3.15 for explicit project use.
# Bind administrative Python once, from this neutral build CWD, to the exact
# immutable installed runtime. Rebuilds follow the pin; runtime never calls mise.
# Validate the mounted inventory with the locked Python before installing npm.
RUN --mount=type=bind,source=scripts,target=/src/scripts,ro \
    --mount=type=bind,source=third_party,target=/src/third_party,ro \
    --mount=type=bind,source=versions.env,target=/src/versions.env,ro \
    --mount=type=bind,source=config/playwright-browser-archives.json,target=/src/config/playwright-browser-archives.json,ro \
    --mount=type=bind,source=mise.lock,target=/src/mise.lock,ro \
    --mount=type=bind,source=images/base/Dockerfile,target=/src/images/base/Dockerfile,ro \
    --mount=type=bind,source=images/codex/Dockerfile,target=/src/images/codex/Dockerfile,ro \
    test "$(stat -c '%a' "$MISE_SYSTEM_CONFIG_DIR")" = 755 \
    && UV_CACHE_DIR="$MISE_CACHE_DIR/uv" mise install --locked \
    && PATH="$MISE_DATA_DIR/installs/python/$PYTHON_VERSION/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    bash /src/scripts/validate-third-party-inventory.sh \
    && npm_sri="$(jq -er --arg version "$NPM_VERSION" \
      '.components[] | select(.id == "npm-cli" and .version == $version) | .notices[] | select(.path == "components/native/NPM-NOTICES.txt") | .integrity' \
      /src/third_party/inventory.json)" \
    && curl --fail --silent --show-error --location --proto '=https' --retry 3 --connect-timeout 10 --max-time 300 \
      "https://registry.npmjs.org/npm/-/npm-${NPM_VERSION}.tgz" -o /tmp/npm.tgz \
    && test "sha512-$(openssl dgst -sha512 -binary /tmp/npm.tgz | openssl base64 -A)" = "$npm_sri" \
    && npm install --global --ignore-scripts --no-audit --no-fund /tmp/npm.tgz \
    && rm -f /tmp/npm.tgz \
    && install -d -o 0 -g 0 -m 0755 /usr/local/lib/remote-dev \
    && admin_python="$(realpath "$(mise which python)")" \
    && test "${admin_python%/*}" = "$MISE_DATA_DIR/installs/python/$PYTHON_VERSION/bin" \
    && test -f "$admin_python" && test -x "$admin_python" \
    && node_binary="$(realpath "$(mise which node)")" \
    && test "${node_binary%/*}" = "$MISE_DATA_DIR/installs/node/$NODE_VERSION/bin" \
    && test -x "$node_binary" \
    && ln -s "$node_binary" /usr/local/lib/remote-dev/node \
    && test -x /usr/local/lib/remote-dev/node \
    && test -x "$MISE_DATA_DIR/installs/python/$PYTHON_315_VERSION/bin/python3.15" \
    && test "$("$MISE_DATA_DIR/installs/python/$PYTHON_315_VERSION/bin/python3.15" --version)" = "Python $PYTHON_315_VERSION" \
    && ln -s "$admin_python" /usr/local/lib/remote-dev/python \
    && /usr/local/lib/remote-dev/python -I --version \
    && python --version \
    && test "$(python3 --version)" = "$(python --version)" \
    && node --version \
    && test "$(npm --version)" = "$NPM_VERSION" \
    && test "$(npx --version)" = "$NPM_VERSION" \
    && uv --version \
    && test "$(uv --version | awk '{print $2}')" = "${UV_VERSION}" \
    && for security_python in \
      "$MISE_DATA_DIR/installs/python/$PYTHON_VERSION/bin/python3" \
      "$MISE_DATA_DIR/installs/python/$PYTHON_315_VERSION/bin/python3"; do \
        "$security_python" -I -c 'import pip; v=tuple(map(int,pip.__version__.split(".")[:3])); assert v >= (26,2,2), f"insecure pip {pip.__version__}"' || exit; \
        "$security_python" -I -m pip --version || exit; \
      done \
    && rm -rf "${MISE_CACHE_DIR:?}"/*

# Ship Playwright and native libraries, but no browser executable or archive.
# The verified ZIP is inspected only during this single build step; its
# receipt and complete license survive, not the extracted executable.
# The operator installs the matching browser explicitly into external storage.
RUN install -d -m 0755 /opt/remote-dev/playwright "$PLAYWRIGHT_BROWSERS_PATH" \
    && install -d -m 0755 /usr/share/remote-dev
COPY --chown=0:0 --chmod=0444 config/playwright-package.json /opt/remote-dev/playwright/package.json
COPY --chown=0:0 --chmod=0444 config/playwright-package-lock.json /opt/remote-dev/playwright/package-lock.json
COPY --chown=0:0 --chmod=0444 config/playwright-browser-archives.json /usr/share/remote-dev/browser-archives.json
COPY --chown=0:0 --chmod=0444 scripts/playwright_archive_download.py /usr/local/bin/playwright_archive_download.py
COPY --chown=0:0 --chmod=0555 scripts/install-verified-playwright-browser.py /usr/local/bin/install-verified-playwright-browser
RUN test "$(node -p 'require("/opt/remote-dev/playwright/package.json").dependencies["@playwright/mcp"]')" = "$PLAYWRIGHT_MCP_VERSION" \
    && PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm ci \
      --prefix /opt/remote-dev/playwright --omit=dev --ignore-scripts \
      --no-audit --no-fund \
    && /opt/remote-dev/playwright/node_modules/.bin/playwright install-deps \
      chromium-headless-shell \
    && /usr/local/lib/remote-dev/python -I \
      /usr/local/bin/install-verified-playwright-browser --arch "$TARGETARCH" --record-integrity \
    && test -z "$(find "$PLAYWRIGHT_BROWSERS_PATH" -mindepth 1 -print -quit)" \
    && test -x /opt/remote-dev/playwright/node_modules/.bin/playwright-mcp \
    && ln -s /opt/remote-dev/playwright/node_modules/.bin/playwright /usr/local/bin/playwright \
    && playwright --version \
    && rm -rf /var/lib/apt/lists/*

RUN install -d -o 0 -g 0 -m 0755 /usr/share/remote-dev
COPY --chown=0:0 --chmod=0444 config/playwright-mcp.json /usr/share/remote-dev/playwright-mcp.json
COPY --chown=0:0 --chmod=0444 scripts/remote-dev-browser-sandbox.py /usr/local/lib/remote-dev/browser-sandbox.py
COPY --chown=0:0 --chmod=0444 scripts/browser-sandbox-runtime-probe.py /usr/local/lib/remote-dev/browser-sandbox-runtime-probe.py
COPY --chown=0:0 --chmod=0555 scripts/remote-dev-playwright-mcp.sh /usr/local/bin/remote-dev-playwright-mcp

# Keep project and bundled-component terms inspectable in both the repository and
# the built image. Runtime archives contribute their own license files here.
# Create the parent explicitly: COPY --chmod=0444 otherwise creates it as 0444,
# which prevents traversal when CAP_DAC_OVERRIDE/CAP_DAC_READ_SEARCH are dropped.
RUN install -d -o 0 -g 0 -m 0755 /usr/share/doc/remote-dev
COPY --chmod=0444 LICENSE /usr/share/doc/remote-dev/LICENSE
COPY third_party/ /usr/share/doc/remote-dev/third_party/
COPY scripts/copy-runtime-notices.sh /usr/local/bin/copy-runtime-notices
COPY scripts/remote-dev-notices.sh /usr/local/bin/remote-dev-notices
# The optional Chromium license and receipt were preserved during the
# verified archive inspection; no browser bytes are copied into this layer.
RUN --mount=type=bind,source=scripts/print-locked-runtime-artifacts.py,target=/tmp/print-locked-runtime-artifacts.py,ro \
    test "$(stat -c '%u:%g %a' /usr/share/doc/remote-dev)" = '0:0 755' \
    && locked_runtime_manifest="$(python /tmp/print-locked-runtime-artifacts.py /etc/mise/mise.lock "${TARGETARCH}")" \
    && for expected in \
      "PYTHON_VERSION=${PYTHON_VERSION}" \
      "PYTHON_315_VERSION=${PYTHON_315_VERSION}" \
      "NODE_VERSION=${NODE_VERSION}" \
      "UV_VERSION=${UV_VERSION}"; do \
        if ! grep -Fqx -- "$expected" <<< "$locked_runtime_manifest"; then \
          echo "ERROR: build argument disagrees with mise.lock: $expected" >&2; \
          exit 1; \
        fi; \
      done \
    && printf '%s\n' \
      "TARGETARCH=${TARGETARCH}" \
      "BASE_VERSION=${BASE_VERSION}" \
      "UBUNTU_VERSION=${UBUNTU_VERSION}" \
      "UBUNTU_DIGEST=${UBUNTU_DIGEST}" \
      "GH_VERSION=${GH_VERSION}" \
      "GH_AMD64_SHA256=${GH_AMD64_SHA256}" \
      "GH_ARM64_SHA256=${GH_ARM64_SHA256}" \
      "TTYD_VERSION=${TTYD_VERSION}" \
      "TTYD_AMD64_SHA256=${TTYD_AMD64_SHA256}" \
      "TTYD_ARM64_SHA256=${TTYD_ARM64_SHA256}" \
      "MISE_VERSION=${MISE_VERSION}" \
      "MISE_AMD64_SHA256=${MISE_AMD64_SHA256}" \
      "MISE_ARM64_SHA256=${MISE_ARM64_SHA256}" \
      "NPM_VERSION=${NPM_VERSION}" \
      "PLAYWRIGHT_MCP_VERSION=${PLAYWRIGHT_MCP_VERSION}" \
      > /usr/share/doc/remote-dev/third_party/BUILD-VERSIONS.env \
    && printf '%s\n' "$locked_runtime_manifest" \
      >> /usr/share/doc/remote-dev/third_party/BUILD-VERSIONS.env \
    && chmod 0755 /usr/local/bin/copy-runtime-notices /usr/local/bin/remote-dev-notices \
    && copy-runtime-notices \
    && remote-dev-notices --check

COPY config/tmux.conf /etc/tmux.conf
RUN install -d -o 0 -g 0 -m 0755 \
      /usr/local/lib/remote-dev \
      /usr/share/remote-dev \
      /usr/share/remote-dev/ttyd
COPY --chown=0:0 --chmod=0444 config/common-tool-baseline.txt /usr/share/remote-dev/common-tool-baseline.txt
COPY --chown=0:0 --chmod=0444 scripts/common-tool-baseline.sh /usr/local/lib/remote-dev/common-tool-baseline.sh
COPY --chown=0:0 --chmod=0444 web/ttyd-osc52/dist/index.html /usr/share/remote-dev/ttyd/index.html
COPY scripts/base-verify.sh /usr/local/bin/remote-dev-base-verify
RUN chmod 0644 /etc/tmux.conf \
    && chmod 0755 /usr/local/bin/remote-dev-base-verify \
    && remote-dev-base-verify

# Public publishers pass a unique run identity so a cached layer cannot skip
# the current public archive probe. Local/PR builds remain advisory.
ARG SOURCE_ARCHIVE_PUBLICATION_CHECK=
RUN --mount=type=bind,source=scripts/check-ubuntu-source-archive.py,target=/tmp/check-ubuntu-source-archive.py,ro \
    --mount=type=bind,source=scripts/capture-ubuntu-layer-sources.sh,target=/tmp/capture-ubuntu-layer-sources.sh,ro \
    if [[ -n "${SOURCE_ARCHIVE_PUBLICATION_CHECK}" ]]; then \
      /usr/local/lib/remote-dev/python -I -B /tmp/check-ubuntu-source-archive.py --native-installed; \
    fi

WORKDIR /workspace
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["bash", "--login"]
