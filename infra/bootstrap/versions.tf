# The one-off AWS setup of the daily flow (step 5.1, D-070, D-071, D-075). Juan runs it once,
# from AWS CloudShell in the new member account, with bootstrap.sh; see docs/daily.md.

terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      project    = "electricity-battery"
      managed-by = "terraform (infra/bootstrap)"
    }
  }
}
