#!/usr/bin/env bash
# One-off AWS setup of the daily flow (step 5.1, D-075). Run it in AWS CloudShell, signed in
# to the NEW member account (D-071), from a clone of the repository:
#
#   git clone https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops
#   cd electricity-price-battery-mlops/infra/bootstrap
#   ./bootstrap.sh you@example.com     # the address of the budget alerts
#
# It installs Terraform if CloudShell lacks it, shows the plan and waits for "yes", creates
# the bucket, GitHub's login, the role, the budget and the clock (D-078), and then moves
# Terraform's own state into the bucket (terraform/bootstrap.tfstate, out of the role's
# reach). Running it again changes nothing. No key or token is created or printed; the
# clock's GitHub token is stored by hand before (docs/daily.md).
set -euo pipefail

TERRAFORM_VERSION="1.17.3"
REGION="eu-north-1"
STATE_KEY="terraform/bootstrap.tfstate"
TOKEN_PARAMETER="/electricity-battery/github-token"
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
# CloudShell's home holds only 1 GB and the AWS provider takes about 800 MB unpacked: Terraform's
# working folder goes to /tmp, which is larger and is rebuilt by `terraform init` (E-073). The
# state stays here until it moves into the bucket.
export TF_DATA_DIR="${TF_DATA_DIR:-/tmp/electricity-battery-tfdata}"

email="${1:-}"
if [[ -z "$email" ]]; then
  read -r -p "Address for the budget alerts: " email
fi

account="$(aws sts get-caller-identity --query Account --output text)"
echo "Signed in to AWS account ${account}."
read -r -p "Is this the new member account of the project (D-071)? Type yes to go on: " answer
[[ "$answer" == "yes" ]] || { echo "Stopped: nothing was created."; exit 1; }

if ! command -v terraform >/dev/null || [[ "$(terraform version -json | grep -o '"terraform_version": *"[^"]*"' | grep -o '[0-9.]*')" != "$TERRAFORM_VERSION" ]]; then
  case "$(uname -m)" in
    x86_64) arch=amd64 ;;
    aarch64 | arm64) arch=arm64 ;;
    *) echo "Unknown machine $(uname -m)"; exit 1 ;;
  esac
  zip="terraform_${TERRAFORM_VERSION}_linux_${arch}.zip"
  base="https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}"
  work="$(mktemp -d)"
  curl -fsSL -o "${work}/${zip}" "${base}/${zip}"
  curl -fsSL -o "${work}/sums" "${base}/terraform_${TERRAFORM_VERSION}_SHA256SUMS"
  (cd "$work" && grep " ${zip}\$" sums | sha256sum -c -)
  mkdir -p "$HOME/bin"
  unzip -o -q "${work}/${zip}" terraform -d "$HOME/bin"
  rm -rf "$work"
  export PATH="$HOME/bin:$PATH"
fi
terraform version

bucket="electricity-battery-state-${account}"
backend=(-backend-config="bucket=${bucket}" -backend-config="key=${STATE_KEY}"
  -backend-config="region=${REGION}" -backend-config="use_lockfile=true")

if [[ ! -f backend.tf ]] && aws s3api head-bucket --bucket "$bucket" 2>/dev/null; then
  # Run before from another CloudShell (its home is wiped after 120 days unused).
  printf 'terraform {\n  backend "s3" {}\n}\n' > backend.tf
fi
if [[ -f backend.tf ]]; then
  # Run before: the state already lives in the bucket.
  terraform init -input=false "${backend[@]}"
else
  terraform init -input=false
fi

# The clock (D-078) reads a GitHub token that Juan stores by hand: without it, it would fail
# at its first hour. Only the parameter's name is read here, never its value.
if ! aws ssm describe-parameters --region "$REGION" \
  --parameter-filters "Key=Name,Values=${TOKEN_PARAMETER}" \
  --query 'Parameters[0].Name' --output text | grep -qx "$TOKEN_PARAMETER"; then
  echo "Stopped: the clock's GitHub token is not in SSM (${TOKEN_PARAMETER})."
  echo "Store it first as docs/daily.md says (section 4), then run this again."
  exit 1
fi

terraform apply -var "budget_email=${email}"

if [[ ! -f backend.tf ]]; then
  printf 'terraform {\n  backend "s3" {}\n}\n' > backend.tf
  terraform init -input=false -migrate-state -force-copy "${backend[@]}"
  rm -f terraform.tfstate terraform.tfstate.backup
fi

echo
echo "Done. In GitHub (Settings > Secrets and variables > Actions) add:"
echo "  - the variable AWS_ACCOUNT_ID = $(terraform output -raw account_id)"
echo "  - the secret ESIOS_API_TOKEN (your ESIOS token; never paste it in a chat)"
echo "  - the secret ENTSOE_API_TOKEN (your ENTSO-E token; never paste it in a chat)"
echo "Then seed the bucket and start the flow as docs/daily.md says."
echo "AWS sends a message to ${email} to confirm the clock's alarm (D-078): open it and confirm."
