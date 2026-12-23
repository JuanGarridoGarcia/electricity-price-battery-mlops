"""T-344, T-345: the closed list of services of the project's AWS account (D-100)."""

import fnmatch
import json
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "infra"
POLICY = INFRA / "fence" / "policy.json"
HOME = "eu-north-1"
MAX_CHARACTERS = 10_240  # AWS Organizations, since May 2026 (5,120 before)

# The service that creates each kind of resource of the bootstrap. A kind that is not here
# fails the test: whoever adds it decides whether the list needs its service too.
SERVICE_OF = {
    "aws_budgets_": "budgets:ModifyBudget",
    "aws_cloudwatch_log_": "logs:CreateLogGroup",
    "aws_cloudwatch_metric_alarm": "cloudwatch:PutMetricAlarm",
    "aws_iam_": "iam:CreateRole",
    "aws_lambda_": "lambda:CreateFunction",
    "aws_s3_": "s3:CreateBucket",
    "aws_scheduler_": "scheduler:CreateSchedule",
    "aws_sns_": "sns:CreateTopic",
}
# Global services: AWS runs them from us-east-1 whatever the region of the caller.
GLOBAL = ("iam", "sts", "budgets")


def statements() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = json.loads(POLICY.read_text())["Statement"]
    return found


def denied(action: str, region: str = HOME) -> bool:
    """Whether the policy denies `action` in `region` (it has only Deny statements)."""

    def named(patterns: list[str]) -> bool:
        return any(fnmatch.fnmatchcase(action.lower(), p.lower()) for p in patterns)

    for statement in statements():
        hit = named(statement["Action"]) if "Action" in statement else None
        if hit is None:
            hit = not named(statement["NotAction"])
        outside = statement.get("Condition", {}).get("StringNotEquals", {})
        if outside and region == outside["aws:RequestedRegion"]:
            hit = False
        if hit:
            return True
    return False


def actions_of_the_project() -> set[str]:
    """What the Terraform files create and what they let the flow and the clock do."""
    text = "\n".join(p.read_text() for p in sorted((INFRA / "bootstrap").glob("*.tf")))
    kinds = set(re.findall(r'^resource "(aws_\w+)"', text, flags=re.MULTILINE))
    assert kinds
    unknown = [k for k in kinds if not any(k.startswith(p) for p in SERVICE_OF)]
    assert not unknown, f"say which service creates {unknown}, and add it to the list if needed"
    created = {a for p, a in SERVICE_OF.items() if any(k.startswith(p) for k in kinds)}
    services = "s3|ssm|kms|logs|lambda|sts|sns|scheduler"
    granted = set(re.findall(rf'"((?:{services}):[A-Z]\w+)"', text))
    assert {"s3:GetObject", "s3:PutObject", "ssm:GetParameter", "lambda:InvokeFunction"} <= granted
    return created | granted


# T-344
def test_the_list_allows_all_that_the_project_uses() -> None:
    for action in sorted(actions_of_the_project()):
        assert not denied(action), action
        if action.split(":")[0] in GLOBAL:
            assert not denied(action, "us-east-1"), action


# T-344
@pytest.mark.parametrize(
    "action",
    [
        "ec2:RunInstances",
        "ec2:CreateNatGateway",
        "ec2:AllocateAddress",
        "elasticloadbalancing:CreateLoadBalancer",
        "rds:CreateDBInstance",
        "redshift:CreateCluster",
        "dynamodb:CreateTable",
        "elasticache:CreateCacheCluster",
        "sagemaker:CreateNotebookInstance",
        "bedrock:InvokeModel",
        "ecs:RunTask",
        "ecr:CreateRepository",
        "eks:CreateCluster",
        "batch:SubmitJob",
        "lightsail:CreateInstances",
        "apprunner:CreateService",
        "aws-marketplace:Subscribe",
        "savingsplans:CreateSavingsPlan",
        "route53domains:RegisterDomain",
        "supportplans:StartSupportPlanUpdate",
        "organizations:LeaveOrganization",
        # Allowed services, but what they bill by the hour or by the month.
        "lambda:CreateCapacityProvider",
        "lambda:PutProvisionedConcurrencyConfig",
        "kms:CreateKey",
    ],
)
def test_the_list_blocks_what_costs_money(action: str) -> None:
    assert denied(action)
    assert denied(action, "us-east-1")


# T-344
def test_the_list_blocks_the_other_regions() -> None:
    for action in ("lambda:CreateFunction", "s3:CreateBucket", "s3:PutObject", "logs:PutLogEvents"):
        assert not denied(action)
        for region in ("us-east-1", "eu-west-1", "ap-southeast-2"):
            assert denied(action, region), (action, region)


# T-345
def test_the_list_never_locks_juan_out() -> None:
    for action in (
        "iam:PutRolePolicy", "iam:CreateRole", "sts:AssumeRole", "signin:AuthorizeOAuth2Access",
        "account:GetAccountInformation", "budgets:ViewBudget", "billing:GetBillingData",
        "ce:GetCostAndUsage", "payments:ListPaymentPreferences", "support:CreateCase",
        "health:DescribeEvents",
    ):  # fmt: skip
        assert not denied(action), action
        assert not denied(action, "us-east-1"), action
    for action in ("cloudshell:CreateEnvironment", "s3:ListAllMyBuckets", "tag:GetResources"):
        assert not denied(action), action


# T-345
def test_the_list_is_a_policy_that_aws_accepts() -> None:
    text = POLICY.read_text()
    assert len(text) <= MAX_CHARACTERS
    policy = json.loads(text)
    assert set(policy) == {"Version", "Statement"}
    assert policy["Version"] == "2012-10-17"
    sids = [s["Sid"] for s in policy["Statement"]]
    assert len(set(sids)) == len(sids)
    for statement in policy["Statement"]:
        assert re.fullmatch(r"[A-Za-z0-9]+", statement["Sid"])
        assert statement["Effect"] == "Deny"  # it only takes away
        assert statement["Resource"] == "*"
        assert ("Action" in statement) != ("NotAction" in statement)
        for action in statement.get("Action", statement.get("NotAction")):
            assert re.fullmatch(r"[a-z0-9-]+:(\*|[A-Z][A-Za-z0-9]*\*?)", action), action
