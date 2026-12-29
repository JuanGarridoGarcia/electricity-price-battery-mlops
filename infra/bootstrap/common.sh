# shellcheck shell=bash
# What bootstrap.sh and destroy.sh share: names, Terraform and where its state is. Sourced.

TERRAFORM_VERSION="1.17.3"
REGION="eu-north-1"
STATE_KEY="terraform/bootstrap.tfstate"

# The names of a set, as main.tf makes them: `set_names` for the real one, `set_names rehearsal`
# for a copy (D-101). Needs `account`.
set_names() {
  copy="${1:-}"
  if [[ -n "$copy" && ! "$copy" =~ ^[a-z][a-z0-9]{0,11}$ ]]; then
    echo "Stopped: the name of a copy is up to 12 lower-case letters and digits." >&2
    exit 2
  fi
  name="electricity-battery${copy:+-$copy}"
  bucket="${name}-state-${account:?}"
  # CloudShell's home holds only 1 GB and the AWS provider takes about 800 MB unpacked:
  # Terraform's working folder goes to /tmp, which is larger and is rebuilt by `terraform init`
  # (E-073). One folder for each set, so that a copy never meets the real state.
  export TF_DATA_DIR="${TF_DATA_DIR:-/tmp/electricity-battery-tfdata}/${name}"
  backend=(-backend-config="bucket=${bucket}" -backend-config="key=${STATE_KEY}"
    -backend-config="region=${REGION}" -backend-config="use_lockfile=true")
}

install_terraform() {
  export PATH="$HOME/bin:$PATH"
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
  fi
  terraform version
}

# Whether Terraform's state of this set is in its bucket (after the first bootstrap). Only a
# clear "it is not there" counts as no: with any other error (no permission, no network), going
# on could create a second set over the first.
state_in_bucket() {
  local problem
  if problem="$(aws s3api head-object --bucket "$bucket" --key "$STATE_KEY" 2>&1 >/dev/null)"; then
    return 0
  fi
  if [[ "$problem" == *"(404)"* ]]; then
    return 1
  fi
  echo "Stopped: could not look into ${bucket}: ${problem}" >&2
  exit 1
}

# Terraform's state in the bucket, or in a file of this folder while there is no bucket (before
# the first apply, and while destroying). The file carries the name of the set, so that what is
# left of one is never taken for another.
use_bucket_state() {
  printf 'terraform {\n  backend "s3" {}\n}\n' > backend.tf
  terraform init -input=false "$@" "${backend[@]}"
}

use_local_state() {
  printf 'terraform {\n  backend "local" {\n    path = "%s.tfstate"\n  }\n}\n' "$name" > backend.tf
  terraform init -input=false "$@"
}
