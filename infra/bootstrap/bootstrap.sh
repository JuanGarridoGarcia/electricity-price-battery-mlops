#!/usr/bin/env bash
# One-off AWS setup of the daily flow (step 5.1, D-075). Run it in AWS CloudShell, signed in
# to the NEW member account (D-071), from a clone of the repository:
#
#   git clone https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops
#   cd electricity-price-battery-mlops/infra/bootstrap
#   ./bootstrap.sh you@example.com     # the address of the budget alerts
#
# With a second argument it creates a rehearsal copy instead (D-101), which shares nothing with
# the real set and whose clock is off; destroy.sh removes it:
#
#   ./bootstrap.sh you@example.com rehearsal
#
# It installs Terraform if CloudShell lacks it, shows the plan and waits for "yes", creates
# the bucket, GitHub's login, the role, the budget and the clock (D-078), and then moves
# Terraform's own state into the bucket (terraform/bootstrap.tfstate, out of the role's
# reach). Running it again changes nothing. No key or token is created or printed; the
# clock's GitHub token is stored by hand before (docs/daily.md).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
# shellcheck source=infra/bootstrap/common.sh
source ./common.sh

email="${1:-}"
if [[ -z "$email" ]]; then
  read -r -p "Address for the budget alerts: " email
fi

account="$(aws sts get-caller-identity --query Account --output text)"
set_names "${2:-}"
echo "Signed in to AWS account ${account}. This creates or updates: ${name}."
read -r -p "Is this the member account of the project (D-071)? Type yes to go on: " answer
[[ "$answer" == "yes" ]] || { echo "Stopped: nothing was created."; exit 1; }

install_terraform

first=""
if state_in_bucket; then
  # Run before, perhaps from another CloudShell (its home is wiped after 120 days unused).
  use_bucket_state -reconfigure
else
  first="yes"
  use_local_state -reconfigure
fi

# The clock (D-078) reads a GitHub token that is stored by hand: without it, it would fail
# at its first hour. Only the parameter's name is read here, never its value. The clock of a
# copy is off and has no token.
token="/${name}/github-token"
if [[ -z "$copy" ]] && ! aws ssm describe-parameters --region "$REGION" \
  --parameter-filters "Key=Name,Values=${token}" \
  --query 'Parameters[0].Name' --output text | grep -qx "$token"; then
  echo "Stopped: the clock's GitHub token is not in SSM (${token})."
  echo "Store it first as docs/daily.md says (section 4), then run this again."
  exit 1
fi

terraform apply -var "budget_email=${email}" -var "copy=${copy}"

if [[ -n "$first" ]]; then
  use_bucket_state -migrate-state -force-copy
  rm -f "${name}.tfstate" "${name}.tfstate.backup"
fi

echo
if [[ -n "$copy" ]]; then
  echo "Done: ${name}, with its clock off. Remove it with: ./destroy.sh ${name} ${email}"
  exit 0
fi
echo "Done. In GitHub (Settings > Secrets and variables > Actions) add:"
echo "  - the variable AWS_ACCOUNT_ID = $(terraform output -raw account_id)"
echo "  - the secret ESIOS_API_TOKEN (your ESIOS token; never paste it anywhere else)"
echo "  - the secret ENTSOE_API_TOKEN (your ENTSO-E token; never paste it anywhere else)"
echo "Then seed the bucket and start the flow as docs/daily.md says."
echo "AWS sends a message to ${email} to confirm the clock's alarm (D-078): open it and confirm."
