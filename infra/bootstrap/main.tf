data "aws_caller_identity" "current" {}

locals {
  # Every name starts with this one: a copy (D-100) shares none with the real set.
  name   = var.copy == "" ? "electricity-battery" : "electricity-battery-${var.copy}"
  real   = var.copy == ""
  bucket = "${local.name}-state-${data.aws_caller_identity.current.account_id}"
  # What the daily flow reads and writes (live/remote.py AREAS and live/snapshot.py); nothing else in the bucket.
  areas = ["landing/", "raw/", "quality/", "mlflow/", "live/", "snapshot/"]
  # Only the registry's old versions are deleted (D-061 cleanup, test T-251).
  deletable = "mlflow/artifacts/"
  subject = format(
    "repo:%s@%d/%s@%d:ref:refs/heads/main",
    var.github_owner, var.github_owner_id, var.github_repository, var.github_repository_id,
  )
}

# ------------------------------------------------------------------ the state bucket

resource "aws_s3_bucket" "state" {
  bucket = local.bucket
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# SSE-S3: encrypted at rest at no cost (a KMS key would cost 1 $ a month).
resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# No versions: every run rewrites files and old copies would only cost money (D-075).
resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Disabled"
  }
}

# A transfer cut half-way leaves parts that are billed and never seen: drop them after a day.
resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket     = aws_s3_bucket.state.id
  depends_on = [aws_s3_bucket_public_access_block.state]
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "OnlyEncryptedTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

# ------------------------------------------------------------------ GitHub's login

# No keys are stored anywhere: each run of the workflow gets a token from GitHub and trades
# it for credentials of one hour or three (D-070).
# An account holds only one provider for GitHub: a copy reads the real one and never owns it.
resource "aws_iam_openid_connect_provider" "github" {
  count          = local.real ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

moved {
  from = aws_iam_openid_connect_provider.github
  to   = aws_iam_openid_connect_provider.github[0]
}

data "aws_iam_openid_connect_provider" "github" {
  count = local.real ? 0 : 1
  url   = "https://token.actions.githubusercontent.com"
}

locals {
  github = one(concat(
    aws_iam_openid_connect_provider.github[*].arn,
    data.aws_iam_openid_connect_provider.github[*].arn,
  ))
}

resource "aws_iam_role" "daily" {
  name = "${local.name}-daily"
  # The morning job may last 150 minutes (T-34): its credentials must outlive it.
  max_session_duration = 4 * 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = local.github }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          # Only runs of the main branch of this repository, by its numbers.
          "token.actions.githubusercontent.com:sub" = local.subject
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "daily" {
  name = "state-bucket"
  role = aws_iam_role.daily.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "ListTheAreas"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = aws_s3_bucket.state.arn
        Condition = { StringLike = { "s3:prefix" = [for a in local.areas : "${a}*"] } }
      },
      {
        Sid    = "ReadAndWriteTheAreas"
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject",
          "s3:AbortMultipartUpload",
          "s3:ListMultipartUploadParts",
        ]
        Resource = [for a in local.areas : "${aws_s3_bucket.state.arn}/${a}*"]
      },
      {
        Sid      = "DeleteOldRegistryVersions"
        Effect   = "Allow"
        Action   = "s3:DeleteObject"
        Resource = "${aws_s3_bucket.state.arn}/${local.deletable}*"
      },
    ]
  })
}

# ------------------------------------------------------------------ the budget

# Counted before credits, so a cost shows even while credits pay it (D-075).
resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = format("%.2f", var.budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_types {
    include_credit = false
    include_refund = false
  }

  dynamic "notification" {
    for_each = [25, 50, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.budget_email]
    }
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }
}
