#!/usr/bin/env bash
# One command of the daily flow (step 5.3, D-082): inside the published image when the job
# pulled it (DAILY_IMAGE_PULL=ok, DAILY_IMAGE_DIGEST), otherwise with uv from the commit
# checked out; the run then raises the problem `image-pull` (T-288).
#
#   .github/scripts/daily-command.sh daily run --issues
#   .github/scripts/daily-command.sh site build --out _site
#
# In the image: the runner's user (so the runner can sync what it writes), the data folder
# at the same path (MLflow keeps absolute paths), the workspace (the site's folder), and the
# runner's AWS CLI lent read-only (the command calls `aws s3`; inside the image it would
# take it over the 3.0 GB of T-26). Secrets go by name (`-e NAME`), never by value (T-287).
set -euo pipefail

if [[ "${DAILY_IMAGE_PULL:-}" != "ok" ]]; then
  exec uv run --frozen --no-dev electricity-battery "$@"
fi

aws_dir="$(dirname "$(readlink -f "$(command -v aws)")")"
image_path="$(docker image inspect --format '{{range .Config.Env}}{{println .}}{{end}}' \
  "$DAILY_IMAGE_DIGEST" | sed -n 's/^PATH=//p')"
mkdir -p "$DATA_DIR"

exec docker run --rm \
  --user "$(id -u):$(id -g)" \
  --env HOME=/tmp \
  --env "PATH=${image_path}:${aws_dir}" \
  --env DATA_DIR \
  --env ESIOS_API_TOKEN --env ENTSOE_API_TOKEN --env GITHUB_TOKEN \
  --env GITHUB_REPOSITORY --env GITHUB_SERVER_URL --env GITHUB_RUN_ID \
  --env DAILY_STATE --env DAILY_TRIGGER --env DAILY_SLOT \
  --env DAILY_IMAGE_DIGEST --env DAILY_IMAGE_PULL \
  --env AWS_ACCESS_KEY_ID --env AWS_SECRET_ACCESS_KEY --env AWS_SESSION_TOKEN \
  --env AWS_REGION --env AWS_DEFAULT_REGION \
  --volume "${DATA_DIR}:${DATA_DIR}" \
  --volume "${aws_dir}:${aws_dir}:ro" \
  --volume "${GITHUB_WORKSPACE}:${GITHUB_WORKSPACE}" \
  --workdir "${GITHUB_WORKSPACE}" \
  "$DAILY_IMAGE_DIGEST" "$@"
