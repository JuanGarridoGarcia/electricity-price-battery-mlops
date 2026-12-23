#!/usr/bin/env bash
# The acceptance of phase F7 on the real account, in AWS CloudShell of the project's account.
# It writes nothing in AWS. What each one checks is in src/electricity_battery/live/acceptance.py.
#
#   ./accept.sh snapshot --state s3://<bucket>                              # T-343
#   ./accept.sh fence --state s3://<bucket> --since 2026-12-29T18:00+01:00  # T-346
#   ./accept.sh cost --since 2026-12-29                                     # T-352
#
# (T-350, the rehearsal, is rehearse.sh.) CloudShell has an older Python and little disk: uv
# brings the project's Python to /tmp, and the package goes in without its libraries.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
place="${ACCEPT_DIR:-/tmp/electricity-battery-accept}"
if [[ ! -x "${place}/env/bin/python" ]]; then
  mkdir -p "$place"
  export UV_CACHE_DIR="${place}/cache" UV_PYTHON_INSTALL_DIR="${place}/python"
  if command -v uv >/dev/null; then
    uv=(uv)
  else
    python3 -m venv "${place}/uv"
    "${place}/uv/bin/pip" install --quiet uv
    uv=("${place}/uv/bin/uv")
  fi
  "${uv[@]}" venv --quiet --python "$(cat "${here}/../../.python-version")" "${place}/env"
  "${uv[@]}" pip install --quiet --python "${place}/env/bin/python" --no-deps "${here}/../.."
fi
"${place}/env/bin/python" -m electricity_battery.live.acceptance "$@"
