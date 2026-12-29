# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
ARG BASE_IMAGE=remote-dev-base:local
FROM ${BASE_IMAGE}

ARG TARGETARCH
ARG CODEX_RELEASE_TAG=rust-v0.179.0
ARG CODEX_AMD64_SHA256=8b465d21c85547983e2b4c789f5c05075b746fcff7cd67455b65481c78c93e74
ARG CODEX_ARM64_SHA256=822d7addc8c196cb61a6e34a6f5f95bbd8a60932c348784e70d6535582097a04
ARG CODEX_CODE_MODE_HOST_AMD64_SHA256=38d6eed0a9bd7c7aad9d038c9a9c3bad36edf669b9523aec4723abef11b3763a
ARG CODEX_CODE_MODE_HOST_ARM64_SHA256=7dd644f82480a0b45ea7e0591b2a5153d3052d8493d952ef2dbd4d8562b20d35
ARG PROJECT_VERSION=0.4.3
ARG PROJECT_CHANNEL=local
ARG SOURCE_REVISION=local-untracked

LABEL org.opencontainers.image.title="Remote Dev" \
      org.opencontainers.image.description="Community browser-hosted remote development runtime with built-in Codex and optional vendor-installed agent roles; third-party source access: https://github.com/eXPerience83/third-party-sources/releases" \
      org.opencontainers.image.version="${PROJECT_VERSION}" \
      org.opencontainers.image.revision="${SOURCE_REVISION}" \
      org.opencontainers.image.documentation="https://github.com/eXPerience83/remote-dev-containers/blob/${SOURCE_REVISION}/third_party/README.md" \
      org.opencontainers.image.vendor="Community maintained; not affiliated with OpenAI or Google" \
      io.github.experience83.remote-dev.channel="${PROJECT_CHANNEL}" \
      io.github.experience83.remote-dev.project-license="Apache-2.0" \
      io.github.experience83.remote-dev.license-scope="Remote Dev project code only; bundled and runtime-installed components retain separate upstream terms" \
      io.github.experience83.remote-dev.third-party-notices="/usr/share/doc/remote-dev/third_party"

ENV HOME=/root \
    WORKSPACE=/workspace \
    CODEX_HOME=/root/.codex \
    GIT_CONFIG_GLOBAL=/root/.config/git/config \
    WEB_BIND=0.0.0.0 \
    WEB_PORT=7681 \
    WEB_BASE_PATH=/ \
    WEB_USERNAME=codex \
    WEB_MAX_CLIENTS=1 \
    WEB_CHECK_ORIGIN=1 \
    ALLOW_INSECURE_WEB=0 \
    REMOTE_DEV_ROLE=codex \
    START_MODE=menu \
    CODEX_CA_CERTIFICATE=

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# Codex CLI: exact release asset verified against a repository-controlled SHA-256.
RUN case "${TARGETARCH}" in \
      amd64) asset="codex-x86_64-unknown-linux-musl.tar.gz"; binary="codex-x86_64-unknown-linux-musl"; expected_sha="$CODEX_AMD64_SHA256" ;; \
      arm64) asset="codex-aarch64-unknown-linux-musl.tar.gz"; binary="codex-aarch64-unknown-linux-musl"; expected_sha="$CODEX_ARM64_SHA256" ;; \
      *) echo "Unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
    && workdir="$(mktemp -d)" \
    && cd "$workdir" \
    && curl --fail --silent --show-error --location --retry 3 --retry-all-errors --connect-timeout 10 --max-time 300 \
      "https://github.com/openai/codex/releases/download/${CODEX_RELEASE_TAG}/${asset}" -o codex.tar.gz \
    && printf '%s  %s\n' "$expected_sha" codex.tar.gz | sha256sum -c - \
    && tar -xzf codex.tar.gz \
    && install -m 0755 "$binary" /usr/local/bin/codex \
    && cd / \
    && rm -rf "$workdir"

# Codex 0.147+ Code Mode uses a companion host process. Keep the existing
# outer-container isolation model and install only the matching official host
# beside /usr/local/bin/codex, where Codex resolves the legacy/sibling host.
RUN case "${TARGETARCH}" in \
      amd64) target="x86_64-unknown-linux-musl"; expected_sha="$CODEX_CODE_MODE_HOST_AMD64_SHA256" ;; \
      arm64) target="aarch64-unknown-linux-musl"; expected_sha="$CODEX_CODE_MODE_HOST_ARM64_SHA256" ;; \
      *) echo "Unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
    && asset="codex-code-mode-host-${target}.tar.gz" \
    && binary="codex-code-mode-host-${target}" \
    && workdir="$(mktemp -d)" \
    && cd "$workdir" \
    && curl --fail --silent --show-error --location --retry 3 --retry-all-errors --connect-timeout 10 --max-time 300 \
      "https://github.com/openai/codex/releases/download/${CODEX_RELEASE_TAG}/${asset}" -o code-mode-host.tar.gz \
    && printf '%s  %s\n' "$expected_sha" code-mode-host.tar.gz | sha256sum -c - \
    && member_count="$(tar -tzf code-mode-host.tar.gz | wc -l | tr -d ' ')" \
    && test "$member_count" = 1 \
    && test "$(tar -tzf code-mode-host.tar.gz)" = "$binary" \
    && tar -xzf code-mode-host.tar.gz \
    && install -m 0755 "$binary" /usr/local/bin/codex-code-mode-host \
    && cd / \
    && rm -rf "$workdir"

COPY scripts/start-remote-dev-web.sh /usr/local/bin/start-remote-dev-web
COPY scripts/start-codex-web.sh /usr/local/bin/start-codex-web
COPY scripts/attach-remote-dev-tmux.sh /usr/local/bin/attach-remote-dev-tmux
COPY scripts/run-direct-session.sh /usr/local/bin/run-direct-session
COPY scripts/run-codex.sh /usr/local/bin/run-codex
COPY --chown=0:0 --chmod=0555 scripts/remote-dev-browser-config.py /usr/local/bin/remote-dev-browser-config
RUN install -d -o 0 -g 0 -m 0755 /usr/share/remote-dev/agent-rules
COPY --chown=0:0 --chmod=0444 config/agent-rules/codex-openai-docs.md /usr/share/remote-dev/agent-rules/codex-openai-docs.md
COPY --chown=0:0 --chmod=0444 config/agent-rules/development-environment.md /usr/share/remote-dev/agent-rules/development-environment.md
COPY --chown=0:0 --chmod=0555 scripts/remote-dev-agent-guidance.py /usr/local/bin/remote-dev-agent-guidance
COPY scripts/validate-codex-project-boundary.py /usr/local/bin/validate-codex-project-boundary
COPY scripts/remote-dev-codex-runtime.py /usr/local/bin/remote-dev-codex-runtime
COPY scripts/remote-dev-prepare-development-scratch.py /usr/local/bin/remote-dev-prepare-development-scratch
COPY scripts/remote-dev-context7.py /usr/local/lib/remote-dev/remote-dev-context7.py
COPY --chown=0:0 --chmod=0444 scripts/remote_dev_context7_mcp_probe.py /usr/local/lib/remote-dev/remote_dev_context7_mcp_probe.py
COPY scripts/remote-dev-context7-entrypoint.sh /usr/local/bin/remote-dev-context7
COPY scripts/remote-dev-context7-device-login.py /usr/local/bin/remote-dev-context7-device-login
COPY scripts/remote-dev-context7-antigravity.py /usr/local/bin/remote-dev-context7-antigravity
COPY scripts/remote-dev-antigravity.sh /usr/local/bin/remote-dev-antigravity
COPY scripts/remote-dev-install-antigravity.sh /usr/local/bin/remote-dev-install-antigravity
COPY scripts/remote-dev-update-antigravity.sh /usr/local/bin/remote-dev-update-antigravity
COPY scripts/remote-dev-antigravity-oauth.py /usr/local/bin/remote-dev-antigravity-oauth
COPY scripts/remote-dev-antigravity-picker.py /usr/local/bin/remote-dev-antigravity-picker
COPY scripts/remote-dev-antigravity-policy.py /usr/local/bin/remote-dev-antigravity-policy
COPY scripts/run-antigravity.sh /usr/local/bin/run-antigravity
COPY scripts/remote-dev-launcher.py /usr/local/bin/remote-dev-launcher
COPY scripts/remote-dev-menu.sh /usr/local/bin/remote-dev-menu
COPY scripts/codex-menu.sh /usr/local/bin/codex-menu
COPY scripts/remote-dev-doctor.sh /usr/local/bin/remote-dev-doctor
COPY scripts/codex-doctor.sh /usr/local/bin/codex-doctor
COPY scripts/remote-dev-healthcheck.sh /usr/local/bin/remote-dev-healthcheck
COPY scripts/remote-dev-version.sh /usr/local/bin/remote-dev-version
COPY --chown=0:0 --chmod=0555 scripts/remote-dev-tools.py /usr/local/bin/remote-dev-tools
# COPY --chmod also applies to directories. Keep locks read-only and
# directories traversable without DAC capabilities in hardened containers.
RUN --network=none install -d -o 0 -g 0 -m 0755 \
      /usr/share/remote-dev/toolchains/go/1.27.4 \
      /usr/share/remote-dev/toolchains/go/1.27.5
COPY --chown=0:0 --chmod=0444 config/toolchains/go/1.27.4/mise.* /usr/share/remote-dev/toolchains/go/1.27.4/
COPY --chown=0:0 --chmod=0444 config/toolchains/go/1.27.5/mise.* /usr/share/remote-dev/toolchains/go/1.27.5/
COPY --chown=0:0 --chmod=0444 scripts/lib/exchange_mount.py /usr/local/lib/remote-dev/exchange_mount.py
COPY scripts/lib/remote-dev-runtime.sh /usr/local/lib/remote-dev/remote-dev-runtime.sh
COPY scripts/lib/antigravity-paths.sh /usr/local/lib/remote-dev/antigravity-paths.sh
COPY scripts/lib/antigravity-runtime /usr/local/lib/remote-dev/antigravity-runtime
COPY scripts/lib/format-short-revision.sh /usr/local/lib/remote-dev/format-short-revision.sh
COPY scripts/lib/remote-dev-image-identity.sh /usr/local/lib/remote-dev/remote-dev-image-identity.sh
COPY scripts/secure-persistent-state.sh /usr/local/bin/secure-persistent-state
COPY --chown=0:0 --chmod=0444 scripts/browser-mcp-smoke.mjs /usr/local/lib/remote-dev/browser-mcp-smoke.mjs
COPY scripts/smoke-test.sh /usr/local/bin/codex-smoke-test

# Only these installed administrative Python programs use the image interpreter.
# Repository/build tooling retains its portable source shebang. Keep this bounded
# list aligned with the COPY destinations (test-admin-python-contract.py).
RUN --network=none \
    --mount=type=bind,source=scripts/test-agent-guidance.py,target=/tmp/test-agent-guidance.py,ro \
    --mount=type=bind,source=scripts/test-run-codex-policy.sh,target=/tmp/test-run-codex-policy,ro \
    --mount=type=bind,source=scripts/test-real-codex-project-trust.py,target=/tmp/test-real-codex-project-trust.py,ro \
    --mount=type=bind,source=scripts/test-run-codex-context7.sh,target=/tmp/test-run-codex-context7,ro \
    --mount=type=bind,source=scripts/remote-dev-context7-antigravity.py,target=/tmp/remote-dev-context7-antigravity.py,ro \
    --mount=type=bind,source=scripts/test-remote-dev-context7-antigravity.py,target=/tmp/test-remote-dev-context7-antigravity.py,ro \
    --mount=type=bind,source=scripts/test_remote_dev_context7_mcp_probe.py,target=/tmp/test_remote_dev_context7_mcp_probe.py,ro \
    --mount=type=bind,source=scripts/test_remote_dev_context7_mcp_wiring.py,target=/tmp/test_remote_dev_context7_mcp_wiring.py,ro \
    --mount=type=bind,source=scripts/test-remote-dev-menu.sh,target=/tmp/test-remote-dev-menu,ro \
    --mount=type=bind,source=scripts/test-role-neutral-runtime.sh,target=/tmp/test-role-neutral-runtime,ro \
    --mount=type=bind,source=scripts/test-project-collection-boundary.sh,target=/tmp/test-project-collection-boundary,ro \
    --mount=type=bind,source=scripts/test-run-direct-session-cwd.sh,target=/tmp/test-run-direct-session-cwd,ro \
    --mount=type=bind,source=scripts/test_validate_codex_project_boundary.py,target=/tmp/test_validate_codex_project_boundary.py,ro \
    --mount=type=bind,source=scripts/test-remote-dev-launcher.sh,target=/tmp/test-remote-dev-launcher,ro \
    --mount=type=bind,source=scripts/remote-dev-codex-runtime.py,target=/tmp/remote-dev-codex-runtime.py,ro \
    --mount=type=bind,source=scripts/test-remote-dev-codex-runtime.py,target=/tmp/test-remote-dev-codex-runtime.py,ro \
    --mount=type=bind,source=scripts/test-codex-code-mode-host.py,target=/tmp/test-codex-code-mode-host.py,ro \
    --mount=type=bind,source=scripts/remote-dev-antigravity-policy.py,target=/tmp/remote-dev-antigravity-policy.py,ro \
    --mount=type=bind,source=scripts/test-antigravity-approval-policy.py,target=/tmp/test-antigravity-approval-policy.py,ro \
    --mount=type=bind,source=scripts/test-run-antigravity-policy.sh,target=/tmp/test-run-antigravity-policy.sh,ro \
    --mount=type=bind,source=scripts/test-antigravity-oauth.py,target=/tmp/test-antigravity-oauth.py,ro \
    --mount=type=bind,source=scripts/test-antigravity-picker.py,target=/tmp/test-antigravity-picker.py,ro \
    --mount=type=bind,source=scripts/test-run-antigravity-picker.sh,target=/tmp/test-run-antigravity-picker.sh,ro \
    --mount=type=bind,source=scripts/test-antigravity-menu.sh,target=/tmp/test-antigravity-menu.sh,ro \
    --mount=type=bind,source=scripts/test-development-scratch.py,target=/tmp/test-development-scratch.py,ro \
    chmod 0755 \
      /usr/local/bin/start-remote-dev-web \
      /usr/local/bin/start-codex-web \
      /usr/local/bin/attach-remote-dev-tmux \
      /usr/local/bin/run-direct-session \
      /usr/local/bin/run-codex \
      /usr/local/bin/validate-codex-project-boundary \
      /usr/local/bin/remote-dev-codex-runtime \
      /usr/local/bin/remote-dev-prepare-development-scratch \
      /usr/local/bin/remote-dev-context7 \
      /usr/local/bin/remote-dev-context7-device-login \
      /usr/local/bin/remote-dev-context7-antigravity \
      /usr/local/bin/remote-dev-antigravity \
      /usr/local/bin/remote-dev-install-antigravity \
      /usr/local/bin/remote-dev-update-antigravity \
      /usr/local/bin/remote-dev-antigravity-oauth \
      /usr/local/bin/remote-dev-antigravity-picker \
      /usr/local/bin/remote-dev-antigravity-policy \
      /usr/local/bin/run-antigravity \
      /usr/local/bin/remote-dev-launcher \
      /usr/local/bin/remote-dev-menu \
      /usr/local/bin/codex-menu \
      /usr/local/bin/remote-dev-doctor \
      /usr/local/bin/codex-doctor \
      /usr/local/bin/remote-dev-healthcheck \
      /usr/local/bin/remote-dev-version \
      /usr/local/bin/remote-dev-tools \
      /usr/local/bin/secure-persistent-state \
      /usr/local/bin/codex-smoke-test \
    && chmod 0644 \
      /usr/local/lib/remote-dev/remote-dev-runtime.sh \
      /usr/local/lib/remote-dev/format-short-revision.sh \
      /usr/local/lib/remote-dev/remote-dev-image-identity.sh \
      /usr/local/lib/remote-dev/remote-dev-context7.py \
    && chmod 0444 \
      /usr/local/lib/remote-dev/antigravity-paths.sh \
      /usr/local/lib/remote-dev/antigravity-runtime/*.sh \
    && sed -i '1c\#!/usr/local/lib/remote-dev/python -I' \
      /usr/local/bin/remote-dev-tools \
      /usr/local/bin/remote-dev-agent-guidance \
      /usr/local/bin/remote-dev-browser-config \
      /usr/local/bin/remote-dev-launcher \
      /usr/local/bin/remote-dev-codex-runtime \
      /usr/local/bin/remote-dev-prepare-development-scratch \
      /usr/local/bin/validate-codex-project-boundary \
      /usr/local/bin/remote-dev-context7-device-login \
      /usr/local/bin/remote-dev-context7-antigravity \
      /usr/local/bin/remote-dev-antigravity-oauth \
      /usr/local/bin/remote-dev-antigravity-picker \
      /usr/local/bin/remote-dev-antigravity-policy \
      /usr/local/lib/remote-dev/remote-dev-context7.py \
    && /usr/local/lib/remote-dev/python -I -m py_compile \
      /usr/local/bin/remote-dev-tools \
      /usr/local/bin/remote-dev-agent-guidance \
      /usr/local/bin/remote-dev-browser-config \
      /usr/local/bin/remote-dev-launcher \
      /usr/local/bin/remote-dev-codex-runtime \
      /usr/local/bin/remote-dev-prepare-development-scratch \
      /usr/local/bin/validate-codex-project-boundary \
      /usr/local/lib/remote-dev/remote-dev-context7.py \
      /usr/local/bin/remote-dev-context7-device-login \
      /usr/local/bin/remote-dev-context7-antigravity \
      /usr/local/bin/remote-dev-antigravity-oauth \
      /usr/local/bin/remote-dev-antigravity-picker \
      /usr/local/bin/remote-dev-antigravity-policy \
      /tmp/test-antigravity-approval-policy.py \
      /tmp/test_validate_codex_project_boundary.py \
      /tmp/test-codex-code-mode-host.py \
      /tmp/test-development-scratch.py \
    && REMOTE_DEV_GUIDANCE_SOURCE=/usr/local/bin/remote-dev-agent-guidance \
      REMOTE_DEV_GUIDANCE_RULE=/usr/share/remote-dev/agent-rules/development-environment.md \
      python /tmp/test-agent-guidance.py \
    && python /tmp/test-remote-dev-codex-runtime.py \
    && REMOTE_DEV_DEVELOPMENT_SCRATCH_SOURCE=/usr/local/bin/remote-dev-prepare-development-scratch \
      python /tmp/test-development-scratch.py \
    && REMOTE_DEV_CODEX_PROJECT_BOUNDARY_VALIDATOR=/usr/local/bin/validate-codex-project-boundary \
      python /tmp/test_validate_codex_project_boundary.py \
    && REMOTE_DEV_RUNTIME_LIB=/usr/local/lib/remote-dev/remote-dev-runtime.sh bash /tmp/test-project-collection-boundary \
    && REMOTE_DEV_RUN_DIRECT_SESSION=/usr/local/bin/run-direct-session bash /tmp/test-run-direct-session-cwd \
    && REMOTE_DEV_CODEX_RUNTIME_ROOT=/tmp/nonexistent-codex-runtime /usr/local/bin/remote-dev-codex-runtime status --menu | grep -Eq '^Codex: bundled [0-9]+\.[0-9]+\.[0-9]+$' \
    && test -z "${REMOTE_DEV_CODEX_RUNTIME_ROOT:-}" \
    && context7_smoke_home="$(mktemp -d /root/.remote-dev-context7-smoke.XXXXXX)" \
    && CODEX_HOME="$context7_smoke_home" REMOTE_DEV_ROLE=codex /usr/local/bin/remote-dev-context7 install --yes --anonymous \
    && python -c 'import sys,tomllib; d=tomllib.load(open(sys.argv[1],"rb")); t=d.get("mcp_servers",{}).get("context7"); assert t == {"url":"https://mcp.context7.com/mcp","env_http_headers":{"CONTEXT7_API_KEY":"CONTEXT7_API_KEY"},"enabled":True,"required":False}' "$context7_smoke_home/config.toml" \
    && rm -rf "$context7_smoke_home" \
    && bash /tmp/test-run-codex-context7 \
    && python /tmp/test-remote-dev-context7-antigravity.py \
    && python /tmp/test_remote_dev_context7_mcp_probe.py \
    && REMOTE_DEV_MCP_WIRING_IMAGE_SMOKE=1 python /tmp/test_remote_dev_context7_mcp_wiring.py \
    && python /tmp/test-antigravity-approval-policy.py \
    && REMOTE_DEV_RUN_ANTIGRAVITY=/usr/local/bin/run-antigravity bash /tmp/test-run-antigravity-policy.sh \
    && python /tmp/test-antigravity-oauth.py \
    && REMOTE_DEV_ANTIGRAVITY_PICKER=/usr/local/bin/remote-dev-antigravity-picker python /tmp/test-antigravity-picker.py \
    && REMOTE_DEV_RUN_ANTIGRAVITY=/usr/local/bin/run-antigravity bash /tmp/test-run-antigravity-picker.sh \
    && REMOTE_DEV_MENU=/usr/local/bin/remote-dev-menu bash /tmp/test-antigravity-menu.sh \
    && REMOTE_DEV_RUNTIME_LIB=/usr/local/lib/remote-dev/remote-dev-runtime.sh bash /tmp/test-role-neutral-runtime \
    && REMOTE_DEV_LAUNCHER=/usr/local/bin/remote-dev-launcher bash /tmp/test-remote-dev-launcher \
    && REMOTE_DEV_MENU=/usr/local/bin/remote-dev-menu bash /tmp/test-remote-dev-menu \
    && bash /tmp/test-run-codex-policy \
    && python /tmp/test-real-codex-project-trust.py "$CODEX_RELEASE_TAG" \
    && real_policy_workspace="$(mktemp -d)" \
    && mkdir -p "$real_policy_workspace/project" \
    && WORKSPACE="$real_policy_workspace" run-codex --approval-mode autonomous --cd "$real_policy_workspace/project" --help >/dev/null \
    && WORKSPACE="$real_policy_workspace" run-codex --approval-mode guarded --cd "$real_policy_workspace/project" resume --help >/dev/null \
    && rm -rf "$real_policy_workspace" \
    && test -x /usr/local/bin/codex-code-mode-host \
    && python /tmp/test-codex-code-mode-host.py \
    && grep -Fx 'export REMOTE_DEV_ROLE=codex' /usr/local/bin/start-codex-web \
    && grep -Fx 'exec /usr/local/bin/start-remote-dev-web "$@"' /usr/local/bin/start-codex-web \
    && grep -Fx 'export REMOTE_DEV_ROLE=codex' /usr/local/bin/codex-menu \
    && grep -Fx 'exec /usr/local/bin/remote-dev-menu "$@"' /usr/local/bin/codex-menu \
    && grep -Fx 'export REMOTE_DEV_ROLE=codex' /usr/local/bin/codex-doctor \
    && grep -Fx 'exec /usr/local/bin/remote-dev-doctor "$@"' /usr/local/bin/codex-doctor \
    && grep -Fx 'readonly runtime_lib=/usr/local/lib/remote-dev/remote-dev-runtime.sh' /usr/local/bin/run-antigravity \
    && grep -Fx 'readonly policy_helper=/usr/local/bin/remote-dev-antigravity-policy' /usr/local/bin/run-antigravity \
    && grep -Fx 'readonly oauth_helper=/usr/local/bin/remote-dev-antigravity-oauth' /usr/local/bin/run-antigravity \
    && grep -Fx 'readonly picker_helper=/usr/local/bin/remote-dev-antigravity-picker' /usr/local/bin/run-antigravity \
    && run-codex --print-policy | grep -Fx 'Inner sandbox: disabled explicitly' \
    && run-codex --print-policy | grep -Fx 'Isolation boundary: outer container' \
    && run-codex --print-policy | grep -Fx 'Codex approval mode: autonomous' \
    && run-codex --print-policy | grep -Fx 'Codex approval policy: never' \
    && run-codex --print-policy | grep -Fx 'Mode source: default' \
    && REMOTE_DEV_ROLE=antigravity REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY=1 run-antigravity --print-policy | grep -Fx 'Antigravity approval mode: autonomous' \
    && REMOTE_DEV_ROLE=antigravity REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY=1 run-antigravity --print-policy | grep -Fx 'Mode source: default' \
    && REMOTE_DEV_ROLE=antigravity REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY=1 remote-dev-antigravity status --menu | grep -Fx 'Antigravity: not installed' \
    && printf '%s\n' 'exit 91' > /tmp/antigravity-bash-env \
    && printf '%s\n' '#!/bin/sh' 'exit 92' > /tmp/curl \
    && chmod 0755 /tmp/curl \
    && /usr/bin/env \
      BASH_ENV=/tmp/antigravity-bash-env \
      PATH=/tmp \
      'BASH_FUNC_curl%%=() { exit 93; }' \
      REMOTE_DEV_ROLE=antigravity \
      REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY=1 \
      /usr/local/bin/remote-dev-antigravity status --menu \
      | /usr/bin/grep -Fx 'Antigravity: not installed' \
    && rm -f /tmp/antigravity-bash-env /tmp/curl \
    && test ! -e /root/.local/bin/agy \
    && install -d -m 0755 /usr/share/remote-dev /usr/share/doc/codex-remote-dev \
    && ln -sfn ../remote-dev/LICENSE /usr/share/doc/codex-remote-dev/LICENSE \
    && ln -sfn ../remote-dev/third_party /usr/share/doc/codex-remote-dev/third_party \
    && printf '%s\n' \
      "SOURCE_REVISION=${SOURCE_REVISION}" \
      "PROJECT_VERSION=${PROJECT_VERSION}" \
      "PROJECT_CHANNEL=${PROJECT_CHANNEL}" \
      "TARGETARCH=${TARGETARCH}" \
      "CODEX_RELEASE_TAG=${CODEX_RELEASE_TAG}" \
      "CODEX_AMD64_SHA256=${CODEX_AMD64_SHA256}" \
      "CODEX_ARM64_SHA256=${CODEX_ARM64_SHA256}" \
      "CODEX_CODE_MODE_HOST_AMD64_SHA256=${CODEX_CODE_MODE_HOST_AMD64_SHA256}" \
      "CODEX_CODE_MODE_HOST_ARM64_SHA256=${CODEX_CODE_MODE_HOST_ARM64_SHA256}" \
      > /usr/share/doc/remote-dev/third_party/CODEX-BUILD.env \
    && remote-dev-notices --check \
    && printf '%s\n' "$PROJECT_VERSION" > /usr/share/remote-dev/image-version \
    && printf '%s\n' "$PROJECT_CHANNEL" > /usr/share/remote-dev/image-channel \
    && printf '%s\n' "$SOURCE_REVISION" > /usr/share/remote-dev/source-revision \
    && chmod 0444 \
      /usr/share/remote-dev/image-version \
      /usr/share/remote-dev/image-channel \
      /usr/share/remote-dev/source-revision \
      /usr/share/doc/remote-dev/third_party/CODEX-BUILD.env \
    && mkdir -p \
      /workspace \
      /root/.codex \
      /root/.config/gh \
      /root/.config/git \
      /root/.ssh \
      /root/.local/bin \
      /root/.local/state/mise \
      /root/.local/share/remote-dev/codex-runtime \
      /root/.local/share/remote-dev/antigravity \
      /root/.gemini/antigravity-cli \
      /root/.gemini/config \
    && /usr/local/bin/secure-persistent-state \
    && if REMOTE_DEV_ROLE=codex REMOTE_DEV_CODEX_RUNTIME_ROOT=/workspace /usr/local/bin/secure-persistent-state >/dev/null 2>&1; then \
      echo 'unsafe Codex runtime root was accepted' >&2; exit 1; \
    fi \
    && REMOTE_DEV_ROLE=antigravity /usr/local/bin/secure-persistent-state \
    && REMOTE_DEV_ROLE=launcher remote-dev-doctor | grep -Fx 'Role: launcher' \
    && REMOTE_DEV_ROLE=shell remote-dev-doctor | grep -Fx 'Role: shell' \
    && REMOTE_DEV_ROLE=antigravity REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY=1 remote-dev-doctor | grep -Fx 'Role: antigravity' \
    && REMOTE_DEV_SKIP_TMUX_SMOKE=1 codex-smoke-test "$PROJECT_VERSION" "$SOURCE_REVISION"

# Public publishers pass a unique run identity so a cached layer cannot skip
# the current public archive probe. Local/PR builds remain advisory.
ARG SOURCE_ARCHIVE_PUBLICATION_CHECK=
RUN --mount=type=bind,source=scripts/check-ubuntu-source-archive.py,target=/tmp/check-ubuntu-source-archive.py,ro \
    --mount=type=bind,source=scripts/capture-ubuntu-layer-sources.sh,target=/tmp/capture-ubuntu-layer-sources.sh,ro \
    if [[ -n "${SOURCE_ARCHIVE_PUBLICATION_CHECK}" ]]; then \
      /usr/local/lib/remote-dev/python -I -B /tmp/check-ubuntu-source-archive.py --native-installed; \
    fi

WORKDIR /workspace
EXPOSE 7680 7681 7682

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD remote-dev-healthcheck

ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/start-remote-dev-web"]
