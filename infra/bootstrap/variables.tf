variable "region" {
  description = "Region of the state bucket (D-070)."
  type        = string
  default     = "eu-north-1"
}

# GitHub sends the owner and the repository with their numeric ids in the subject of its
# OIDC tokens (immutable subject claims, for repositories created after July 2026). The
# trust of the role names the ids too, so a renamed or re-created repository with the same
# name gets nothing. Both numbers are public: GET https://api.github.com/repos/<owner>/<repo>.
variable "github_owner" {
  description = "GitHub owner of the repository, as GitHub writes it."
  type        = string
  default     = "JuanGarridoGarcia"
}

variable "github_owner_id" {
  description = "Numeric id of the owner (owner.id in the GitHub API)."
  type        = number
  default     = 93251195
}

variable "github_repository" {
  description = "Name of the repository."
  type        = string
  default     = "electricity-price-battery-mlops"
}

variable "github_repository_id" {
  description = "Numeric id of the repository (id in the GitHub API)."
  type        = number
  default     = 1482778982
}

variable "budget_email" {
  description = "Where AWS sends the budget alerts. Given when running, never committed."
  type        = string

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.budget_email))
    error_message = "budget_email must be an email address."
  }
}

variable "budget_usd" {
  description = "Monthly budget in dollars, before credits (D-075): under 25 cents are expected (docs/aws.md)."
  type        = number
  default     = 1

  validation {
    condition     = var.budget_usd > 0 && var.budget_usd <= 5
    error_message = "The budget stays between 0 and 5 dollars a month: the project costs nothing."
  }
}

# D-101: destroying and creating is rehearsed with a copy in the same account. Empty: the real
# set, with the names it has had since the first day (test T-347).
variable "copy" {
  description = "Name of a rehearsal copy, for example \"rehearsal\"; empty for the real one."
  type        = string
  default     = ""

  validation {
    condition     = can(regex("^([a-z][a-z0-9]{0,11})?$", var.copy))
    error_message = "copy is empty or up to 12 lower-case letters and digits, starting with a letter."
  }
}
