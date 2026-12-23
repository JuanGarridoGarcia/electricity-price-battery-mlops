# T-250: the bootstrap of the daily flow, with a mock AWS provider (nothing is created).
# Run with `make infra-test`.

mock_provider "aws" {
  override_data {
    target = data.aws_caller_identity.current
    values = { account_id = "123456789012" }
  }
  # The provider checks that these are ARNs; the mock's random strings are not.
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/mock" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:eu-north-1:123456789012:mock" }
  }
  mock_resource "aws_lambda_function" {
    defaults = { arn = "arn:aws:lambda:eu-north-1:123456789012:function:mock" }
  }
}

variables {
  budget_email = "alerts@example.com"
}

run "the_bucket_is_private_encrypted_unversioned_and_cleans_cut_uploads" {
  command = apply

  assert {
    condition     = aws_s3_bucket.state.bucket == "electricity-battery-state-123456789012"
    error_message = "The bucket name must be the one the workflow derives from AWS_ACCOUNT_ID."
  }
  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.state.block_public_acls,
      aws_s3_bucket_public_access_block.state.block_public_policy,
      aws_s3_bucket_public_access_block.state.ignore_public_acls,
      aws_s3_bucket_public_access_block.state.restrict_public_buckets,
    ])
    error_message = "Every public access must be blocked."
  }
  assert {
    condition     = one(aws_s3_bucket_ownership_controls.state.rule).object_ownership == "BucketOwnerEnforced"
    error_message = "ACLs must be off."
  }
  assert {
    condition     = one(one(aws_s3_bucket_server_side_encryption_configuration.state.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256"
    error_message = "The bucket must be encrypted at rest (SSE-S3, free)."
  }
  assert {
    condition     = one(aws_s3_bucket_versioning.state.versioning_configuration).status == "Disabled"
    error_message = "No versioning (D-075)."
  }
  assert {
    condition     = one(one(aws_s3_bucket_lifecycle_configuration.state.rule).abort_incomplete_multipart_upload).days_after_initiation == 1
    error_message = "Incomplete uploads must be dropped after one day."
  }
  assert {
    condition = alltrue([
      for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement :
      s.Effect == "Deny" && s.Condition.Bool["aws:SecureTransport"] == "false"
    ])
    error_message = "The bucket policy only refuses transport without TLS."
  }
}

run "the_role_is_only_for_main_of_this_repository_by_its_numbers" {
  command = apply

  assert {
    condition     = one(aws_iam_openid_connect_provider.github).url == "https://token.actions.githubusercontent.com"
    error_message = "The login must be GitHub's OIDC."
  }
  assert {
    condition = jsondecode(aws_iam_role.daily.assume_role_policy).Statement[0].Condition.StringEquals == {
      "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
      "token.actions.githubusercontent.com:sub" = "repo:JuanGarridoGarcia@93251195/electricity-price-battery-mlops@1482778982:ref:refs/heads/main"
    }
    error_message = "Only the main branch of this repository, named with its ids, may assume the role."
  }
  assert {
    condition     = length(jsondecode(aws_iam_role.daily.assume_role_policy).Statement) == 1 && !can(jsondecode(aws_iam_role.daily.assume_role_policy).Statement[0].Condition.StringLike)
    error_message = "No other statement and no wildcard in the trust."
  }
  assert {
    condition     = aws_iam_role.daily.max_session_duration >= 150 * 60
    error_message = "The credentials must outlive the 150-minute morning job."
  }
}

run "the_role_reaches_only_the_areas_of_the_bucket" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_role_policy.daily.policy).Statement : [
        for r in flatten([s.Resource]) :
        r == aws_s3_bucket.state.arn || startswith(r, "${aws_s3_bucket.state.arn}/")
      ]
    ]))
    error_message = "Every permission names the state bucket and nothing else."
  }
  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_role_policy.daily.policy).Statement : [
        for a in flatten([s.Action]) : startswith(a, "s3:") && !strcontains(a, "*")
      ]
    ]))
    error_message = "Only named S3 actions, no wildcard."
  }
  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.daily.policy).Statement : s.Resource
      if contains(flatten([s.Action]), "s3:DeleteObject")
    ] == ["${aws_s3_bucket.state.arn}/mlflow/artifacts/*"]
    error_message = "Deleting is only allowed for old registry versions (T-251)."
  }
  assert {
    condition = sort(flatten([
      for s in jsondecode(aws_iam_role_policy.daily.policy).Statement : s.Resource
      if contains(flatten([s.Action]), "s3:PutObject")
    ])) == sort([for a in ["landing/", "raw/", "quality/", "mlflow/", "live/", "snapshot/"] : "${aws_s3_bucket.state.arn}/${a}*"])
    error_message = "Writes only go to the areas of live/remote.py and the snapshot."
  }
}

run "the_budget_is_one_dollar_before_credits_with_four_alerts" {
  command = apply

  assert {
    condition     = aws_budgets_budget.monthly.limit_amount == "1.00" && aws_budgets_budget.monthly.time_unit == "MONTHLY"
    error_message = "One dollar a month."
  }
  assert {
    condition     = !one(aws_budgets_budget.monthly.cost_types).include_credit
    error_message = "Costs are counted before credits."
  }
  assert {
    condition = toset([
      for n in aws_budgets_budget.monthly.notification : "${n.notification_type} ${n.threshold}"
    ]) == toset(["ACTUAL 25", "ACTUAL 50", "ACTUAL 100", "FORECASTED 100"])
    error_message = "Alerts at 25, 50 and 100 % of the actual cost and at 100 % of the forecast."
  }
  assert {
    condition     = alltrue([for n in aws_budgets_budget.monthly.notification : n.subscriber_email_addresses == toset(["alerts@example.com"])])
    error_message = "Every alert goes to the given address."
  }
}

run "a_budget_over_five_dollars_or_a_bad_address_is_refused" {
  command = plan

  variables {
    budget_email = "not-an-address"
    budget_usd   = 20
  }

  expect_failures = [var.budget_email, var.budget_usd]
}
