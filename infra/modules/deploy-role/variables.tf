variable "env" {
  description = "qa, production-us or production-in."
  type        = string
}

variable "region" {
  description = "The environment's region: its server, its SSM parameters."
  type        = string
}

variable "oidc_provider_arn" {
  type = string
}

variable "github_repository" {
  type    = string
  default = "BhojanGo/BhojanGo"
}

variable "github_subject_repository" {
  description = "The sub claim's repository part (infra/bootstrap/github-infra.yml, GitHubSubjectRepository)."
  type        = string
  default     = "BhojanGo/BhojanGo"
}

variable "github_environments" {
  description = "GitHub environment names as they appear in the token (both spellings when the repo shows another case)."
  type        = list(string)
}

variable "workflow_ref" {
  description = "<workflow file>@<ref> allowed to assume the role, e.g. deploy.yml@refs/heads/dev."
  type        = string
}

variable "ecr_push_repositories" {
  description = "bhojango/* repositories this role may push to (QA: all it builds; production: web and admin only)."
  type        = list(string)
}
