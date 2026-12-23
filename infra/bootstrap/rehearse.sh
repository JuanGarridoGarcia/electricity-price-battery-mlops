#!/usr/bin/env bash
# The rehearsal of destroying and creating (D-101, T-350), whole: the real set needs no change;
# a copy is created, given the state and read as the flow reads it; it is destroyed and swept;
# and the real set still needs no change. Run it in AWS CloudShell of the project's account,
# right after a run of the daily flow, so that the state does not change meanwhile.
#
#   ./rehearse.sh you@example.com
#
# bootstrap.sh and destroy.sh ask what they always ask: "yes" twice and the name of the copy.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
# shellcheck source=infra/bootstrap/common.sh
source ./common.sh

email="${1:-}"
if [[ -z "$email" ]]; then
  echo "Usage: $0 <address of the alerts>"
  exit 2
fi
account="$(aws sts get-caller-identity --query Account --output text)"
set_names ""
real="$bucket"
rehearsal="${name}-rehearsal"
failed=()

# The plan of the real set, which must propose nothing. Exit code 2 of Terraform: changes.
real_is_unchanged() {
  use_bucket_state -reconfigure >/dev/null
  terraform plan -input=false -lock=false -detailed-exitcode -var "budget_email=${email}"
}

install_terraform
if ! state_in_bucket; then
  echo "Stopped: the real set is not in this account."
  exit 1
fi
echo "1. The real set, before."
if ! real_is_unchanged; then
  echo "Stopped: the real set needs changes. Run ./bootstrap.sh ${email} first."
  exit 1
fi

echo "2. The copy."
./bootstrap.sh "$email" rehearsal

echo "3. Its state, read as the flow reads it."
# From here on the copy exists: whatever fails, it is destroyed all the same.
if ! aws s3 sync "s3://${real}/" "s3://${rehearsal}-state-${account}/" --exclude "terraform/*" \
  --only-show-errors --region "$REGION"; then
  failed+=("copying the state")
elif ! ./accept.sh state --state "s3://${rehearsal}-state-${account}" --real "s3://${real}"; then
  failed+=("reading the state")
fi

echo "4. Destroying the copy."
./destroy.sh "$rehearsal" "$email" \
  || failed+=("destroying the copy: run ./destroy.sh ${rehearsal} ${email} until nothing is left")

echo "5. The real set, after."
real_is_unchanged || failed+=("the real set needs changes")
rm -f backend.tf

if ((${#failed[@]})); then
  echo "The rehearsal failed:"
  printf '  - %s\n' "${failed[@]}"
  exit 1
fi
echo "The rehearsal passed: created, read, destroyed, nothing left and the real set untouched."
