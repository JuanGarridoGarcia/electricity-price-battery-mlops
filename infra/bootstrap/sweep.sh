#!/usr/bin/env bash
# What is left in AWS of a set of the project (D-100), by tag and by name. Changes nothing.
#
#   ./sweep.sh electricity-battery-rehearsal     # fails, naming it, if anything is left
#
# By tag: everything that carries `project = <name>`. By name too, because the tags of
# permissions, budgets and alarms are not all in that search, and because something made by
# hand carries no tag.
set -euo pipefail
name="${1:-}"
if [[ ! "$name" =~ ^electricity-battery(-[a-z][a-z0-9]{0,11})?$ ]]; then
  echo "Usage: $0 electricity-battery[-<copy>]"
  exit 2
fi
REGION="eu-north-1"
account="$(aws sts get-caller-identity --query Account --output text)"
found=()

# look <what> <command...>: the command prints the names found, or nothing. A search that
# fails stops the sweep: "nothing found" must mean that it looked.
look() {
  local what="$1" out item
  shift
  if ! out="$("$@")"; then
    echo "Stopped: could not look for ${what}." >&2
    exit 3
  fi
  for item in $out; do
    [[ "$item" == "None" ]] || found+=("${what}: ${item}")
  done
}

# The names of the real set start like those of its copies: each name is given whole, so
# sweeping one never reports the other.
look "tagged" aws resourcegroupstaggingapi get-resources --region "$REGION" \
  --tag-filters "Key=project,Values=${name}" \
  --query 'ResourceTagMappingList[].ResourceARN' --output text
look "bucket" aws s3api list-buckets \
  --query "Buckets[?Name=='${name}-state-${account}'].Name" --output text
look "role" aws iam list-roles \
  --query "Roles[?RoleName=='${name}-daily' || RoleName=='${name}-clock' || RoleName=='${name}-scheduler'].RoleName" \
  --output text
look "function" aws lambda list-functions --region "$REGION" \
  --query "Functions[?FunctionName=='${name}-clock'].FunctionName" --output text
look "log" aws logs describe-log-groups --region "$REGION" \
  --log-group-name-prefix "/aws/lambda/${name}-clock" \
  --query "logGroups[?logGroupName=='/aws/lambda/${name}-clock'].logGroupName" --output text
look "schedules" aws scheduler list-schedule-groups --region "$REGION" \
  --query "ScheduleGroups[?Name=='${name}'].Name" --output text
look "topic" aws sns list-topics --region "$REGION" \
  --query "Topics[?ends_with(TopicArn, ':${name}-alerts')].TopicArn" --output text
look "alarm" aws cloudwatch describe-alarms --region "$REGION" \
  --alarm-names "${name}-clock-failed" "${name}-clock-dropped" \
  --query 'MetricAlarms[].AlarmName' --output text
look "budget" aws budgets describe-budgets --account-id "$account" --region us-east-1 \
  --query "Budgets[?BudgetName=='${name}-monthly'].BudgetName" --output text
# Put by hand, never by Terraform (D-078): after destroying the real set it has to go too.
look "parameter" aws ssm describe-parameters --region "$REGION" \
  --parameter-filters "Key=Name,Values=/${name}/github-token" \
  --query 'Parameters[].Name' --output text

if ((${#found[@]})); then
  echo "Left in account ${account} of ${name}:"
  printf '  - %s\n' "${found[@]}"
  exit 1
fi
echo "Nothing left in account ${account} of ${name}."
