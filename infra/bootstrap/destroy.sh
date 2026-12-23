#!/usr/bin/env bash
# Destroys a set of the project in AWS (D-101): saves and checks a copy of its state first,
# asks for its exact name, removes everything and sweeps. Run it in AWS CloudShell.
#
#   ./destroy.sh electricity-battery-rehearsal you@example.com
#   ./destroy.sh electricity-battery you@example.com --real      # the live system
#
# The backup is a .tar.gz in BACKUP_DIR (the home of CloudShell, which holds 1 GB); download it
# (Actions > Download file) before leaving if you will need it.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
# shellcheck source=infra/bootstrap/common.sh
source ./common.sh

wanted="${1:-}"
email="${2:-}"
if [[ ! "$wanted" =~ ^electricity-battery(-[a-z][a-z0-9]{0,11})?$ || -z "$email" ]]; then
  echo "Usage: $0 electricity-battery-<copy> <address of the alerts>"
  exit 2
fi
if [[ "$wanted" == "electricity-battery" && "${3:-}" != "--real" ]]; then
  echo "Stopped: that is the live system. If it is what you mean, add --real."
  exit 1
fi
account="$(aws sts get-caller-identity --query Account --output text)"
copy="${wanted#electricity-battery}"
set_names "${copy#-}"
if ! state_in_bucket; then
  echo "Stopped: ${bucket} does not exist or holds no Terraform state. Nothing was deleted."
  exit 1
fi

# 1. The backup, checked: as many files and bytes as the bucket says, and an archive that opens
# and holds them all. Anything wrong stops here, with nothing deleted.
BACKUP_DIR="${BACKUP_DIR:-$HOME}"
backup="${BACKUP_DIR}/${name}-backup-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
echo "Saving a copy of ${bucket}..."
aws s3 sync "s3://${bucket}/" "${work}/" --only-show-errors --region "$REGION"
summary="$(aws s3 ls "s3://${bucket}/" --recursive --summarize --region "$REGION" | tail -n 2)"
there_files="$(sed -n 's/^ *Total Objects: *//p' <<<"$summary")"
there_bytes="$(sed -n 's/^ *Total Size: *//p' <<<"$summary")"
here_files="$(find "$work" -type f | wc -l)"
here_bytes="$(find "$work" -type f -printf '%s\n' | awk '{s += $1} END {printf "%d", s}')"
if [[ -z "$there_files" || "$here_files" != "$there_files" || "$here_bytes" != "$there_bytes" ]]; then
  echo "Stopped: the copy has ${here_files} files and ${here_bytes} bytes, and the bucket"
  echo "${there_files:-?} and ${there_bytes:-?}. Nothing was deleted."
  exit 1
fi
packed=0
if tar -C "$work" -czf "$backup" .; then
  packed="$(tar -tzf "$backup" | grep -vc '/$')" || true
fi
if [[ "$packed" != "$here_files" ]]; then
  echo "Stopped: the archive holds ${packed} of ${here_files} files. Nothing was deleted."
  echo "If the disk is full, set BACKUP_DIR to a folder with room (in CloudShell, /tmp) and"
  echo "download the file before leaving: /tmp does not outlive the session."
  exit 1
fi
echo "Saved ${here_files} files in ${backup}."

# 2. The name, typed.
echo "This destroys everything of ${name} in account ${account}, its data included."
if [[ -z "$copy" ]]; then
  echo "THIS IS THE LIVE SYSTEM: no plan will be made until it is created and seeded again."
fi
read -r -p "Type its exact name to go on: " answer || true  # no answer is not the name
if [[ "$answer" != "$name" ]]; then
  echo "Stopped: nothing was deleted. The backup stays in ${backup}."
  exit 1
fi

# 3. Terraform's state leaves the bucket (it cannot live in what it destroys); then the bucket
# is emptied, since AWS does not delete one with files, and everything goes.
install_terraform
use_bucket_state -reconfigure
rm -f "${name}.tfstate" "${name}.tfstate.backup"
use_local_state -migrate-state -force-copy
terraform plan -destroy -input=false -out="${work}/destroy.plan" \
  -var "budget_email=${email}" -var "copy=${copy}"
aws s3 rm "s3://${bucket}/" --recursive --only-show-errors --region "$REGION"
if ! terraform apply -input=false "${work}/destroy.plan"; then
  echo "Stopped half-way. What is left is written in ${here}/${name}.tfstate; go on with:"
  echo "  cd ${here} && TF_DATA_DIR=${TF_DATA_DIR} terraform destroy -var budget_email=${email} -var copy=${copy}"
  exit 1
fi
rm -f "${name}.tfstate" "${name}.tfstate.backup" backend.tf

# 4. The sweep: it fails if anything is left.
./sweep.sh "$name"
