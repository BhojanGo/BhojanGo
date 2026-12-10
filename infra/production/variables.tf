variable "country" {
  description = "us | in: which country's deployment this state describes (spec 03 §1)."
  type        = string
  validation {
    condition     = contains(["us", "in"], var.country)
    error_message = "country must be us or in."
  }
}

variable "region" {
  type = string
}

variable "dr_region" {
  description = "Where RDS automated backups are copied, in the same country: us-east-2 for the US, ap-south-2 for India."
  type        = string
}

variable "vpc_cidr" {
  type = string
}

variable "manage_ecr" {
  description = "Whether this state owns the image repositories of its region. us-west-2's are QA's (infra/qa/ecr.tf): CI pushes there and production-us promotes the same digests. ap-south-1's belong to production-in."
  type        = bool
}

variable "images_ready" {
  description = "True once the release images are recorded in <ssm_prefix>/deploy/. Until then both groups stay at 0 instances."
  type        = bool
  default     = false
}

variable "certificate_validated" {
  description = "False until Srini has added the ACM validation CNAMEs. While false the ALB serves HTTP only."
  type        = bool
  default     = false
}

variable "alert_email" {
  description = "Where CloudWatch alarms are emailed. Empty: alarms exist without a subscriber."
  type        = string
  default     = ""
}

variable "app_instance_type" {
  description = "Graviton (arm64). Each app instance runs core-api, realtime, web and admin (aws-plan.md §2)."
  type        = string
  default     = "t4g.medium"
}

variable "worker_instance_type" {
  type    = string
  default = "t4g.small"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.small"
}

variable "cache_node_type" {
  type    = string
  default = "cache.t4g.micro"
}
