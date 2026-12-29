#!/usr/bin/env bash
# The acceptance of phase F7 on the real account, in AWS CloudShell of the project's account.
# It writes nothing in AWS. What each one checks is in src/electricity_battery/live/acceptance.py.
#
#   ./accept.sh snapshot --state s3://<bucket>                              # T-345
#   ./accept.sh fence --state s3://<bucket> --since 2026-12-29T18:00+01:00  # T-348
#   ./accept.sh cost --since 2026-12-29                                     # T-354
#
# (T-352, the rehearsal, is rehearse.sh.) CloudShell has an older Python and little disk: uv
# brings the project's Python to /tmp, and the package goes in without its libraries,
# read from this clone, so that a `git pull` counts at once.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
place="${ACCEPT_DIR:-/tmp/electricity-battery-accept}"
if ! "${place}/env/bin/python" -c "import electricity_battery" 2>/dev/null; then
  mkdir -p "$place"
  export UV_CACHE_DIR="${place}/cache" UV_PYTHON_INSTALL_DIR="${place}/python"
  # The project's own version of uv, never the latest one nor the machine's (T-43, E-104).
  python3 -m venv "${place}/uv"
  "${place}/uv/bin/pip" install --quiet "uv==0.13.15"
  uv="${place}/uv/bin/uv"
  "$uv" venv --quiet --clear --python "$(cat "${here}/../../.python-version")" "${place}/env"
  "$uv" pip install --quiet --python "${place}/env/bin/python" --no-deps --editable "${here}/../.."
fi
"${place}/env/bin/python" -m electricity_battery.live.acceptance "$@"
