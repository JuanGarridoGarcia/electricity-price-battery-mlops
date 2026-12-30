# ------------------------------------------------------------------ the clock (D-078)

# GitHub's crons are delayed by hours or dropped (E-074). EventBridge Scheduler, in Madrid
# time, starts a small Lambda function at the hours of the slots; the function asks GitHub to
# run the daily workflow (`workflow_dispatch`, which starts within seconds) and, each Monday,
# keeps the workflow enabled. The function reads a fine-grained GitHub token (Actions only,
# this repository only) from SSM Parameter Store. The token is put there by hand
# (docs/daily.md): its value never passes through Terraform, so it is not in the state.

locals {
  clock_name      = "${local.name}-clock"
  token_parameter = "/${local.name}/github-token"
  # The slot hours of the daily flow (D-073), in Madrid time: test T-270 checks them
  # against the slots of src/electricity_battery/live/slots.py.
  clock_schedules = {
    morning        = { cron = "cron(35 9 * * ? *)", input = { action = "dispatch", slot = "morning" } }
    morning-relief = { cron = "cron(20 10 * * ? *)", input = { action = "dispatch", slot = "morning" } }
    evening        = { cron = "cron(5 16 * * ? *)", input = { action = "dispatch", slot = "evening" } }
    keepalive      = { cron = "cron(17 6 ? * MON *)", input = { action = "enable" } }
  }
  # Retries end within 20 minutes: a later run would come too late for its slot.
  clock_max_age_s = 1200
}

data "archive_file" "clock" {
  type        = "zip"
  source_file = "${path.module}/../../src/electricity_battery/live/dispatch.py"
  output_path = "${path.module}/.build/clock.zip"
}

resource "aws_cloudwatch_log_group" "clock" {
  name              = "/aws/lambda/${local.clock_name}"
  retention_in_days = 30
}

resource "aws_iam_role" "clock" {
  name = local.clock_name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

# The function may read the token and write its own log: nothing of the bucket.
resource "aws_iam_role_policy" "clock" {
  name = "token-and-log"
  role = aws_iam_role.clock.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadTheToken"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter${local.token_parameter}"
      },
      {
        Sid       = "DecryptItThroughSsm"
        Effect    = "Allow"
        Action    = "kms:Decrypt"
        Resource  = "*"
        Condition = { StringEquals = { "kms:ViaService" = "ssm.${var.region}.amazonaws.com" } }
      },
      {
        Sid      = "WriteItsLog"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.clock.arn}:*"
      },
    ]
  })
}

resource "aws_lambda_function" "clock" {
  function_name    = local.clock_name
  description      = "Asks GitHub to run the daily flow at its hour (D-078)."
  role             = aws_iam_role.clock.arn
  runtime          = "python3.14"
  handler          = "dispatch.handler"
  filename         = data.archive_file.clock.output_path
  source_code_hash = data.archive_file.clock.output_base64sha256
  architectures    = ["arm64"]
  memory_size      = 128
  timeout          = 30

  environment {
    variables = {
      GITHUB_REPOSITORY = "${var.github_owner}/${var.github_repository}"
      TOKEN_PARAMETER   = local.token_parameter
    }
  }

  depends_on = [aws_cloudwatch_log_group.clock, aws_iam_role_policy.clock]
}

# The scheduler starts the function without waiting for it: Lambda tries a failed run again
# (twice, within the same 20 minutes) and the alarm below sends an email.
resource "aws_lambda_function_event_invoke_config" "clock" {
  function_name                = aws_lambda_function.clock.function_name
  maximum_retry_attempts       = 2
  maximum_event_age_in_seconds = local.clock_max_age_s
}

resource "aws_iam_role" "scheduler" {
  name = "${local.name}-scheduler"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id } }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler" {
  name = "start-the-clock"
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = aws_lambda_function.clock.arn
    }]
  })
}

resource "aws_scheduler_schedule_group" "clock" {
  name = local.name
}

resource "aws_scheduler_schedule" "clock" {
  for_each   = local.clock_schedules
  name       = each.key
  group_name = aws_scheduler_schedule_group.clock.name
  # The clock of a copy never runs (D-101): GitHub hears only the real one.
  state = local.real ? "ENABLED" : "DISABLED"

  schedule_expression          = each.value.cron
  schedule_expression_timezone = "Europe/Madrid"

  # At the minute, not in a window.
  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.clock.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode(each.value.input)

    retry_policy {
      maximum_event_age_in_seconds = local.clock_max_age_s
      maximum_retry_attempts       = 3
    }
  }
}

# ------------------------------------------------------------------ the clock's alarm

# An email to the address of the budget when the function fails (a revoked or expired token,
# GitHub refusing) or the scheduler gives up on it. AWS asks to confirm the subscription once.
resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
}

resource "aws_sns_topic_subscription" "alerts" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.budget_email
}

resource "aws_cloudwatch_metric_alarm" "clock_failed" {
  alarm_name          = "${local.name}-clock-failed"
  alarm_description   = "The clock could not ask GitHub to run the daily flow (D-078): see the log /aws/lambda/${local.clock_name}."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.clock.function_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "clock_dropped" {
  alarm_name          = "${local.name}-clock-dropped"
  alarm_description   = "The scheduler gave up starting the clock (D-078)."
  namespace           = "AWS/Scheduler"
  metric_name         = "InvocationDroppedCount"
  dimensions          = { ScheduleGroup = aws_scheduler_schedule_group.clock.name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}
