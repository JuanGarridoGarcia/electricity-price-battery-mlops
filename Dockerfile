# syntax=docker/dockerfile:1.7
# Adapted from credit-risk-mlops (commit 78df326), Dockerfile: one application image and a
# test stage (step 1.2, D-019).
# The builder stage installs the locked dependencies with uv; the final stage copies only
# the resulting environment, so uv, caches and build tools never reach the shipped image.
# Base images are pinned by version AND digest, each in a FROM line of its own: Dependabot
# reads only FROM lines (lesson E-085 of credit-risk-mlops; test T-29). The Python version
# must match .python-version (test T-18).

FROM astral/uv:0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb AS uv
FROM python:3.14.10-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS python-base
# LightGBM (D-046) needs the GNU OpenMP runtime, which the slim image does not have.
RUN apt-get update \
 && apt-get install --yes --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/*

# ---------------------------------------------------------------- builder
FROM python-base AS builder

COPY --from=uv /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /app

# 1) Dependencies only: this layer is reused while pyproject.toml and uv.lock do not change.
#    --no-default-groups: only the project's own dependencies, none of the groups.
#    The optional "extra_ca" secret is for networks behind a TLS-inspecting proxy, like the
#    cloud machine (`make build` passes it when DOCKER_BUILD_FLAGS says so); it is mounted
#    only during this RUN and never stored in a layer (test T-24).
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=secret,id=extra_ca \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    uv sync --frozen --no-default-groups --no-install-project

# 2) The project itself, installed as a regular (non-editable) package, as in production.
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=extra_ca \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    uv sync --frozen --no-default-groups --no-editable

# ---------------------------------------------------------------- builder (test)
FROM builder AS builder-test

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=extra_ca \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    uv sync --frozen --no-default-groups --group dev --no-editable

# ---------------------------------------------------------------- runtime
FROM python-base AS runtime

LABEL org.opencontainers.image.title="electricity-battery" \
      org.opencontainers.image.source="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops"

# pip is not needed to run the system, and the copy in the base image vendors libraries
# with known vulnerabilities (msgpack, setuptools, urllib3; Trivy, step 1.3): removed.
# Unprivileged user with a fixed id (test T-23). The data folder belongs to it, so a named
# volume mounted there takes that owner.
RUN python -m pip uninstall --yes --quiet pip \
 && groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /app/data && chown app:app /app/data

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
USER app
ENTRYPOINT ["electricity-battery"]
CMD ["version"]

# ---------------------------------------------------------------- test
# The tests against the project installed as a regular package, not the editable install
# used for development (test T-30): catches files missing from the package or a missing
# system library. Only the tests marked `image` run here (D-049): every module imports and
# one test per compiled library; the rest run once, in the CI's tests job. There is no
# src/ here. The hooks tests need git and pre-commit and run outside the image. Built only
# on demand (`make test-image`, CI); never shipped.
FROM python-base AS test
COPY --from=builder-test /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/tmp/data
WORKDIR /app
COPY pyproject.toml uv.lock .python-version Dockerfile .env.example ./
COPY docs/tests.md ./docs/tests.md
COPY .github ./.github
COPY .trivyignore.yaml ./
COPY tests ./tests
USER nobody
ENTRYPOINT []
CMD ["pytest", "tests/unit", "-m", "image", "-p", "no:cacheprovider"]
