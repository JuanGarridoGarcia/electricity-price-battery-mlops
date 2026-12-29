output "account_id" {
  description = "Goes into GitHub as the repository variable AWS_ACCOUNT_ID."
  value       = data.aws_caller_identity.current.account_id
}

output "bucket" {
  description = "The state bucket; the workflow derives the same name from AWS_ACCOUNT_ID."
  value       = aws_s3_bucket.state.bucket
}

output "role_arn" {
  description = "The role the workflow assumes."
  value       = aws_iam_role.daily.arn
}

output "name" {
  description = "How every resource of this set starts, and the value of its tag `project`."
  value       = local.name
}
