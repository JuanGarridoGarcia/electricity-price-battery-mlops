#!/usr/bin/env bash
# The closed list of services of the project's AWS account (D-100): a service control policy
# that Juan sets from AWS CloudShell in the MANAGEMENT account of the organization.
#
#   ./fence.sh on <project account id>       # create or update the list and attach it
#   ./fence.sh off <project account id>      # the way back: detach it (takes seconds)
#   ./fence.sh status <project account id>
#
# Set it right after a run of the daily flow, so that a mistake has hours to be seen before
# the next one, and check it as docs/aws.md says (section 5).
set -euo pipefail

NAME="electricity-battery-fence"
here="$(cd "$(dirname "$0")" && pwd)"
action="${1:-}"
account="${2:-}"
if [[ ! "$action" =~ ^(on|off|status)$ || ! "$account" =~ ^[0-9]{12}$ ]]; then
  echo "Usage: $0 on|off|status <12-digit id of the project's account>"
  exit 2
fi

management="$(aws organizations describe-organization --query Organization.MasterAccountId --output text)"
me="$(aws sts get-caller-identity --query Account --output text)"
if [[ "$me" != "$management" ]]; then
  echo "Stopped: this is account ${me}; the list is set from the management account (${management})."
  exit 1
fi
if [[ "$account" == "$management" ]]; then
  echo "Stopped: ${account} is the management account, which these policies do not bind."
  exit 1
fi

policy="$(aws organizations list-policies --filter SERVICE_CONTROL_POLICY \
  --query "Policies[?Name=='${NAME}'].Id | [0]" --output text)"
attached="None"
if [[ "$policy" != "None" ]]; then
  attached="$(aws organizations list-policies-for-target --target-id "$account" \
    --filter SERVICE_CONTROL_POLICY --query "Policies[?Name=='${NAME}'].Id | [0]" --output text)"
fi

case "$action" in
  status)
    if [[ "$attached" == "None" ]]; then echo "Off on ${account}."; else echo "On on ${account} (${policy})."; fi
    ;;
  off)
    if [[ "$attached" == "None" ]]; then echo "Already off on ${account}."; exit 0; fi
    aws organizations detach-policy --policy-id "$policy" --target-id "$account"
    echo "Off: ${account} may use every service again."
    ;;
  on)
    aws organizations describe-account --account-id "$account" \
      --query 'Account.[Id,Name,Email]' --output text
    read -r -p "Set the closed list on this account? Type its id to go on: " answer
    [[ "$answer" == "$account" ]] || { echo "Stopped: nothing was changed."; exit 1; }
    root="$(aws organizations list-roots --query 'Roots[0].Id' --output text)"
    enabled="$(aws organizations list-roots \
      --query "Roots[0].PolicyTypes[?Type=='SERVICE_CONTROL_POLICY'].Status | [0]" --output text)"
    if [[ "$enabled" != "ENABLED" ]]; then
      # Enabling them changes nothing by itself: every account starts with "allow everything".
      aws organizations enable-policy-type --root-id "$root" \
        --policy-type SERVICE_CONTROL_POLICY >/dev/null
    fi
    if [[ "$policy" == "None" ]]; then
      policy="$(aws organizations create-policy --name "$NAME" --type SERVICE_CONTROL_POLICY \
        --description "Only the services of the electricity-battery project (D-100)" \
        --content "file://${here}/policy.json" --query Policy.PolicySummary.Id --output text)"
    else
      aws organizations update-policy --policy-id "$policy" \
        --content "file://${here}/policy.json" >/dev/null
    fi
    if [[ "$attached" == "None" ]]; then
      aws organizations attach-policy --policy-id "$policy" --target-id "$account"
    fi
    echo "On: ${account} may only use the services of the list, in Stockholm."
    echo "The way back: $0 off ${account}"
    ;;
esac
