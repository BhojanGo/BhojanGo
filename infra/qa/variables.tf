variable "region" {
  type    = string
  default = "us-west-2"
  validation {
    condition     = var.region == "us-west-2"
    error_message = "QA is in us-west-2 (Srini, 10 Dec); the QA deploy role allows no other region."
  }
}

variable "vpc_cidr" {
  type    = string
  default = "10.60.0.0/16"
}

variable "instance_type" {
  type    = string
  default = "t4g.medium"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "budget_name" {
  description = "The bhojango-monthly budget (infra/bootstrap/github-oidc.yml); its 100% action stops the QA server."
  type        = string
  default     = "bhojango-monthly"
}

variable "alert_email" {
  description = "Where the QA alarms are emailed. Empty: alarms exist without a subscriber."
  type        = string
  default     = ""
}
