# T-270: the clock of the daily flow (D-078), with a mock AWS provider (nothing is created).
# Run with `make infra-test`. The hours against src/electricity_battery/live/slots.py and the
# absence of the token's value are checked in tests/repo/test_infra.py.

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

run "the_clock_fires_at_the_slot_hours_in_madrid_time" {
  command = apply

  assert {
    condition = { for k, s in aws_scheduler_schedule.clock : k => s.schedule_expression } == {
      morning          = "cron(35 9 * * ? *)"
      "morning-relief" = "cron(20 10 * * ? *)"
      evening          = "cron(5 16 * * ? *)"
      keepalive        = "cron(17 6 ? * MON *)"
    }
    error_message = "The clock fires at 09:35, 10:20 and 16:05 every day and keeps the workflow enabled on Mondays."
  }
  assert {
    condition     = alltrue([for s in aws_scheduler_schedule.clock : s.schedule_expression_timezone == "Europe/Madrid"])
    error_message = "The hours are Madrid's, clock changes included."
  }
  assert {
    condition     = alltrue([for s in aws_scheduler_schedule.clock : one(s.flexible_time_window).mode == "OFF"])
    error_message = "The clock fires at the minute, not in a window."
  }
  assert {
    condition = alltrue([
      for s in aws_scheduler_schedule.clock :
      one(one(s.target).retry_policy).maximum_event_age_in_seconds <= 1200
    ])
    error_message = "Retries end within 20 minutes, while the slot is still open."
  }
  assert {
    condition = { for k, s in aws_scheduler_schedule.clock : k => jsondecode(one(s.target).input) } == {
      morning          = { action = "dispatch", slot = "morning" }
      "morning-relief" = { action = "dispatch", slot = "morning" }
      evening          = { action = "dispatch", slot = "evening" }
      keepalive        = { action = "enable" }
    }
    error_message = "Each schedule asks for its slot, and the Monday one for enabling the workflow."
  }
  assert {
    condition     = alltrue([for s in aws_scheduler_schedule.clock : one(s.target).arn == aws_lambda_function.clock.arn])
    error_message = "Every schedule starts the clock function."
  }
}

run "the_function_reads_only_the_token_and_writes_only_its_log" {
  command = apply

  assert {
    condition = (
      aws_lambda_function.clock.runtime == "python3.14" &&
      aws_lambda_function.clock.handler == "dispatch.handler" &&
      aws_lambda_function.clock.timeout <= 30
    )
    error_message = "The clock is dispatch.py on Python 3.14 and ends within 30 seconds."
  }
  assert {
    condition = aws_lambda_function.clock.environment[0].variables == tomap({
      GITHUB_REPOSITORY = "JuanGarridoGarcia/electricity-price-battery-mlops"
      TOKEN_PARAMETER   = "/electricity-battery/github-token"
    })
    error_message = "The function names this repository and the token's parameter, and holds no token."
  }
  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.clock.policy).Statement : s.Action
    ])) == toset(["ssm:GetParameter", "kms:Decrypt", "logs:CreateLogStream", "logs:PutLogEvents"])
    error_message = "The function may only read the token and write its log."
  }
  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.clock.policy).Statement : s.Resource if s.Action == "ssm:GetParameter"
    ]) == "arn:aws:ssm:eu-north-1:123456789012:parameter/electricity-battery/github-token"
    error_message = "The function reads one parameter: the token."
  }
  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.clock.policy).Statement : s.Condition.StringEquals["kms:ViaService"] if s.Action == "kms:Decrypt"
    ]) == "ssm.eu-north-1.amazonaws.com"
    error_message = "The function decrypts only through SSM."
  }
  assert {
    condition = (
      jsondecode(aws_iam_role_policy.scheduler.policy).Statement[0].Action == "lambda:InvokeFunction" &&
      jsondecode(aws_iam_role_policy.scheduler.policy).Statement[0].Resource == aws_lambda_function.clock.arn &&
      length(jsondecode(aws_iam_role_policy.scheduler.policy).Statement) == 1
    )
    error_message = "The scheduler may only start the clock function."
  }
}

run "an_email_tells_when_the_clock_fails" {
  command = apply

  assert {
    condition = (
      aws_sns_topic_subscription.alerts.protocol == "email" &&
      aws_sns_topic_subscription.alerts.endpoint == "alerts@example.com"
    )
    error_message = "The alarms go by email to the address of the budget."
  }
  assert {
    condition = alltrue([
      for a in [aws_cloudwatch_metric_alarm.clock_failed, aws_cloudwatch_metric_alarm.clock_dropped] :
      a.alarm_actions == toset([aws_sns_topic.alerts.arn]) && a.threshold == 0 && a.comparison_operator == "GreaterThanThreshold"
    ])
    error_message = "Any failure of the function or drop of the scheduler sends the email."
  }
  assert {
    condition = (
      aws_cloudwatch_metric_alarm.clock_failed.metric_name == "Errors" &&
      aws_cloudwatch_metric_alarm.clock_dropped.metric_name == "InvocationDroppedCount"
    )
    error_message = "One alarm watches the function's errors, the other the scheduler's drops."
  }
  assert {
    condition     = aws_cloudwatch_log_group.clock.retention_in_days == 30
    error_message = "The function's log is kept 30 days."
  }
  assert {
    condition = (
      aws_lambda_function_event_invoke_config.clock.maximum_event_age_in_seconds <= 1200 &&
      aws_lambda_function_event_invoke_config.clock.maximum_retry_attempts == 2
    )
    error_message = "A failed run is tried again twice, within 20 minutes."
  }
}
