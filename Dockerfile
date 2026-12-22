# syntax=docker/dockerfile:1.7
# Adapted from credit-risk-mlops (commit 78df326), Dockerfile: one application image and a
# test stage (step 1.2, D-019).
# The deps stage installs the locked dependencies with uv; the final stage copies only
# the resulting environment and installs the project's wheel, so uv, caches and build
# tools never reach the shipped image.
# Base images are pinned by version AND digest, each in a FROM line of its own: Dependabot
# reads only FROM lines (lesson E-085 of credit-risk-mlops; test T-29). The Python version
# must match .python-version (test T-18).

FROM astral/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 AS uv
FROM python:3.14.10-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS python-base
# LightGBM (D-046) needs the GNU OpenMP runtime, which the slim image does not have.
RUN apt-get update \
 && apt-get install --yes --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/*

# ---------------------------------------------------------------- dependencies
# The locked dependencies (about 2 GB, mostly PyTorch) live in a layer of their own that
# changes only with pyproject.toml or uv.lock. The project's own code goes in a separate
# small layer, so a change in src/ does not copy, export and cache the 2 GB again (D-059;
# measured 7 to 14 min of CI with code changes against 3 min 52 s without them).
FROM python-base AS deps

COPY --from=uv /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /app

# --no-default-groups: only the project's own dependencies, none of the groups.
# --no-install-project: the dependencies only; the project comes as a wheel (below).
# The optional "extra_ca" secret is for networks behind a TLS-inspecting proxy, like the
# cloud machine (`make build` passes it when DOCKER_BUILD_FLAGS says so); it is mounted
# only during this RUN and never stored in a layer (test T-24).
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=secret,id=extra_ca \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    uv sync --frozen --no-default-groups --no-install-project

# The same plus the dev group, for the test image.
FROM deps AS deps-test
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=secret,id=extra_ca \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    uv sync --frozen --no-default-groups --group dev --no-install-project

# ---------------------------------------------------------------- wheel
# The project itself, built as a regular (non-editable) wheel, as in production.
FROM deps AS wheel
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=extra_ca \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    uv build --wheel --out-dir /dist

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
COPY --from=deps /opt/venv /opt/venv
# The project's wheel on top, without dependencies (they are all in the layer above);
# uv and the wheel are mounted only for this RUN and never reach the image.
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=from=wheel,source=/dist,target=/dist \
    uv pip install --python /opt/venv/bin/python --no-deps --no-cache --compile-bytecode \
    /dist/*.whl
# The version of a published image (step 5.3, D-083), given by the CI's job `publish
# (image)`: the commit, the version (`<YYYY-MM-DD>-<7>`) and the commit's moment. Last, so
# that a new commit only changes this metadata; empty in images built for the tests.
ARG REVISION="" VERSION="" CREATED=""
LABEL org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.created="${CREATED}"
ENV ELECTRICITY_BATTERY_REVISION="${REVISION}" \
    ELECTRICITY_BATTERY_VERSION="${VERSION}"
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
COPY --from=deps-test /opt/venv /opt/venv
# The project's wheel on top, without dependencies (they are all in the layer above);
# uv and the wheel are mounted only for this RUN and never reach the image.
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=from=wheel,source=/dist,target=/dist \
    uv pip install --python /opt/venv/bin/python --no-deps --no-cache --compile-bytecode \
    /dist/*.whl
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
