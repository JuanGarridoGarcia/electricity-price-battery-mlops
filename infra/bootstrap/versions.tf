# The one-off AWS setup of the daily flow (step 5.1, D-070, D-071, D-075). Juan runs it once,
# from AWS CloudShell in the new member account, with bootstrap.sh; see docs/daily.md.

terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
    # Zips the clock's one Python file for Lambda (D-078).
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.8"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      project    = "electricity-battery"
      managed-by = "terraform infra/bootstrap"
    }
  }
}
