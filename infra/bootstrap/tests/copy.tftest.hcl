# T-347: the rehearsal copy (D-101) shares nothing with the real set, and the names of the real
# set are the ones it has had since it was created. Mock provider: nothing is created.

mock_provider "aws" {
  override_data {
    target = data.aws_caller_identity.current
    values = { account_id = "123456789012" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/mock" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:eu-north-1:123456789012:mock" }
  }
  mock_resource "aws_lambda_function" {
    defaults = { arn = "arn:aws:lambda:eu-north-1:123456789012:function:mock" }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/created" }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/read" }
  }
}

variables {
  budget_email = "alerts@example.com"
}

run "the_real_names_never_change" {
  command = apply

  # Terraform replaces a resource whose name changes: for the bucket, that is losing it.
  assert {
    condition = [
      aws_s3_bucket.state.bucket,
      aws_iam_role.daily.name,
      aws_iam_role.clock.name,
      aws_iam_role.scheduler.name,
      aws_budgets_budget.monthly.name,
      aws_cloudwatch_log_group.clock.name,
      aws_lambda_function.clock.function_name,
      aws_lambda_function.clock.environment[0].variables.TOKEN_PARAMETER,
      aws_scheduler_schedule_group.clock.name,
      aws_sns_topic.alerts.name,
      aws_cloudwatch_metric_alarm.clock_failed.alarm_name,
      aws_cloudwatch_metric_alarm.clock_dropped.alarm_name,
      ] == [
      "electricity-battery-state-123456789012",
      "electricity-battery-daily",
      "electricity-battery-clock",
      "electricity-battery-scheduler",
      "electricity-battery-monthly",
      "/aws/lambda/electricity-battery-clock",
      "electricity-battery-clock",
      "/electricity-battery/github-token",
      "electricity-battery",
      "electricity-battery-alerts",
      "electricity-battery-clock-failed",
      "electricity-battery-clock-dropped",
    ]
    error_message = "A real name changed: Terraform would destroy the resource to make another."
  }
  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 1 && local.github == "arn:aws:iam::123456789012:oidc-provider/created"
    error_message = "The real set owns GitHub's login."
  }
  assert {
    condition     = alltrue([for s in aws_scheduler_schedule.clock : s.state == "ENABLED"])
    error_message = "The real clock runs."
  }
  assert {
    condition     = output.name == "electricity-battery"
    error_message = "The tag `project` of the real set does not change either."
  }
}

run "a_copy_shares_no_name_and_its_clock_is_off" {
  command = apply

  variables {
    copy = "rehearsal"
  }

  assert {
    condition = alltrue([
      for name in [
        aws_s3_bucket.state.bucket,
        aws_iam_role.daily.name,
        aws_iam_role.clock.name,
        aws_iam_role.scheduler.name,
        aws_budgets_budget.monthly.name,
        aws_lambda_function.clock.function_name,
        aws_scheduler_schedule_group.clock.name,
        aws_sns_topic.alerts.name,
        aws_cloudwatch_metric_alarm.clock_failed.alarm_name,
        aws_cloudwatch_metric_alarm.clock_dropped.alarm_name,
        trimprefix(aws_cloudwatch_log_group.clock.name, "/aws/lambda/"),
        trimprefix(aws_lambda_function.clock.environment[0].variables.TOKEN_PARAMETER, "/"),
        output.name,
      ] : startswith(name, "electricity-battery-rehearsal")
    ])
    error_message = "Every name of a copy carries the name of the copy."
  }
  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0 && local.github == "arn:aws:iam::123456789012:oidc-provider/read"
    error_message = "A copy reads GitHub's login and never owns it: destroying it must not cut the real flow."
  }
  assert {
    condition     = length(aws_scheduler_schedule.clock) == 4 && alltrue([for s in aws_scheduler_schedule.clock : s.state == "DISABLED"])
    error_message = "The clock of a copy is off."
  }
  assert {
    condition = alltrue(flatten([
      for policy in [aws_iam_role_policy.daily.policy, aws_iam_role_policy.clock.policy] : [
        for s in jsondecode(policy).Statement : [
          for r in flatten([s.Resource]) : r == "*" || strcontains(r, "electricity-battery-rehearsal") || strcontains(r, "mock") || startswith(r, aws_s3_bucket.state.arn) || startswith(r, aws_cloudwatch_log_group.clock.arn)
        ]
      ]
    ]))
    error_message = "The roles of a copy reach nothing of the real set."
  }
}

run "a_copy_with_a_strange_name_is_refused" {
  command = plan

  variables {
    copy = "Real-One"
  }

  expect_failures = [var.copy]
}
