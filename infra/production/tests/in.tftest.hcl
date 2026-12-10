# A `terraform plan` of production for one country with the AWS provider mocked (no credentials, nothing
# in AWS). Run with that country's tfvars, so the file Srini applies later is the one tested:
#   terraform init -backend=false && terraform test -var-file=regions/in.tfvars -filter=tests/in.tftest.hcl
mock_provider "aws" {
  override_during = plan
  mock_data "aws_availability_zones" {
    defaults = { names = ["zone-a", "zone-b", "zone-c"] }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_ssm_parameter" {
    defaults = { value = "ami-0123456789abcdef0" }
  }
  mock_resource "aws_db_instance" {
    defaults = {
      arn                = "arn:aws:rds:us-west-2:123456789012:db:mock"
      address            = "db.example.internal"
      master_user_secret = [{ secret_arn = "arn:aws:secretsmanager:us-west-2:123456789012:secret:rds!db-mock", kms_key_id = "", secret_status = "active" }]
    }
  }
  mock_resource "aws_elasticache_replication_group" {
    defaults = { primary_endpoint_address = "cache.example.internal" }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::mock" }
  }
  mock_resource "aws_iam_instance_profile" {
    defaults = { arn = "arn:aws:iam::123456789012:instance-profile/mock" }
  }
  mock_resource "aws_lb" {
    defaults = { arn = "arn:aws:elasticloadbalancing:us-west-2:123456789012:loadbalancer/app/mock/1", arn_suffix = "app/mock/1", dns_name = "mock.elb.amazonaws.com" }
  }
  mock_resource "aws_lb_target_group" {
    defaults = { arn = "arn:aws:elasticloadbalancing:us-west-2:123456789012:targetgroup/mock/1", arn_suffix = "targetgroup/mock/1" }
  }
  mock_resource "aws_kms_key" {
    defaults = { arn = "arn:aws:kms:us-west-2:123456789012:key/mock" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-west-2:123456789012:mock" }
  }
  mock_resource "aws_wafv2_web_acl" {
    defaults = { arn = "arn:aws:wafv2:us-west-2:123456789012:regional/webacl/mock/1" }
  }
  mock_resource "aws_acm_certificate" {
    defaults = {
      arn = "arn:aws:acm:us-west-2:123456789012:certificate/mock"
      domain_validation_options = [{
        domain_name          = "www.example", resource_record_name = "_x.www.example.",
        resource_record_type = "CNAME", resource_record_value = "_y.acm-validations.aws."
      }]
    }
  }
}

mock_provider "aws" {
  alias = "dr"
}

run "india_ap_south_1" {
  command = plan

  assert {
    condition     = aws_db_instance.main.engine == "postgres" && aws_db_instance.main.engine_version == "16" && aws_db_instance.main.instance_class == "db.t4g.small" && aws_db_instance.main.allocated_storage == 20 && aws_db_instance.main.storage_type == "gp3"
    error_message = "RDS PostgreSQL 16 db.t4g.small, 20 GB gp3"
  }
  assert {
    condition     = !aws_db_instance.main.multi_az && aws_db_instance.main.storage_encrypted && aws_db_instance.main.deletion_protection && aws_db_instance.main.backup_retention_period == 7 && !aws_db_instance.main.publicly_accessible && aws_db_instance.main.manage_master_user_password
    error_message = "Single-AZ, encrypted, deletion protected, 7-day point-in-time restore, private, RDS-managed password"
  }
  assert {
    condition     = aws_db_instance_automated_backups_replication.dr.retention_period == 7
    error_message = "Backups are copied to the DR region and kept 7 days"
  }
  assert {
    condition     = aws_elasticache_replication_group.main.engine == "valkey" && aws_elasticache_replication_group.main.node_type == "cache.t4g.micro" && aws_elasticache_replication_group.main.num_cache_clusters == 1 && aws_elasticache_replication_group.main.at_rest_encryption_enabled
    error_message = "ElastiCache Valkey cache.t4g.micro, one node, encrypted at rest"
  }
  assert {
    condition     = aws_launch_template.role["app"].instance_type == "t4g.medium" && aws_launch_template.role["worker"].instance_type == "t4g.small" && aws_autoscaling_group.role["app"].max_size == 4 && aws_autoscaling_group.role["worker"].max_size == 1
    error_message = "App t4g.medium (up to 4), one t4g.small worker"
  }
  assert {
    condition     = toset([for c in local.roles["app"].containers : c.name]) == toset(["core-api", "realtime", "web", "admin"]) && [for c in local.roles["worker"].containers : c.name] == ["worker"]
    error_message = "App instances run core-api, realtime, web and admin; the worker runs alone"
  }
  assert {
    condition     = alltrue([for k, lt in aws_launch_template.role : lt.metadata_options[0].http_tokens == "required" && lt.block_device_mappings[0].ebs[0].encrypted == "true" && lt.block_device_mappings[0].ebs[0].volume_size == 20])
    error_message = "IMDSv2 only and an encrypted 20 GB disk on every instance"
  }
  assert {
    condition     = aws_autoscaling_group.role["app"].min_size == 0 && aws_autoscaling_group.role["worker"].min_size == 0
    error_message = "No instances until the release images exist"
  }
  assert {
    condition     = length(aws_wafv2_web_acl.main.rule) == 3 && aws_wafv2_web_acl_association.main.resource_arn == aws_lb.main.arn
    error_message = "WAF with the 3 managed rule groups, on the ALB"
  }
  assert {
    condition     = aws_s3_bucket_public_access_block.uploads.block_public_acls && aws_s3_bucket_public_access_block.uploads.block_public_policy && aws_s3_bucket_public_access_block.uploads.restrict_public_buckets && aws_s3_bucket_versioning.uploads.versioning_configuration[0].status == "Enabled"
    error_message = "Uploads bucket is private and versioned"
  }
  assert {
    condition     = aws_iam_role.instance.permissions_boundary == "arn:aws:iam::123456789012:policy/bhojango-prod-boundary" && startswith(aws_iam_role.instance.name, "bhojango-prod-")
    error_message = "The instance role is bhojango-prod-* and carries the production permissions boundary"
  }
  assert {
    condition     = length(aws_lb_listener.https) == 0 && aws_lb_listener.http.default_action[0].type == "forward"
    error_message = "No HTTPS listener until the certificate is validated"
  }
  assert {
    condition     = alltrue([for n in concat([aws_vpc.main.tags["Name"], aws_lb.main.name, aws_db_instance.main.identifier, aws_s3_bucket.uploads.bucket, aws_elasticache_replication_group.main.replication_group_id, aws_wafv2_web_acl.main.name, aws_sns_topic.alerts.name, aws_iam_role.instance.name], [for t in aws_lb_target_group.service : t.name], [for g in aws_autoscaling_group.role : g.name]) : startswith(n, "bhojango-prod-")])
    error_message = "Every production resource is named bhojango-prod-*"
  }
  assert {
    condition     = alltrue([for t in aws_lb_target_group.service : length(t.name) <= 32]) && length(aws_lb.main.name) <= 32
    error_message = "ALB and target group names fit AWS's 32 characters"
  }

  assert {
    condition     = local.default_tags == { project = "bhojango", env = "production-in", country = "IN", managed_by = "terraform" }
    error_message = "Tagged project=bhojango, env=production-in"
  }
  assert {
    condition     = var.region == "ap-south-1" && var.dr_region == "ap-south-2"
    error_message = "IN runs in ap-south-1 with DR copies in ap-south-2 (same country)"
  }
  assert {
    condition     = aws_ssm_parameter.backend["DEPLOYMENT_COUNTRY"].value == "IN" && aws_ssm_parameter.backend["SES_REGION"].value == "ap-south-1" && startswith(aws_ssm_parameter.backend["DEPLOYMENT_COUNTRY"].name, "/bhojango/production-in/")
    error_message = "DEPLOYMENT_COUNTRY=IN, SES in ap-south-1, configuration under /bhojango/production-in/"
  }
  assert {
    condition     = aws_acm_certificate.main.domain_name == "www.bhojango.in" && toset(aws_acm_certificate.main.subject_alternative_names) == toset(["bhojango.in", "admin.bhojango.in", "api.bhojango.in", "rt.bhojango.in"])
    error_message = "The certificate covers www., the apex, admin., api. and rt. of bhojango.in"
  }
  assert {
    condition     = !anytrue([for n in concat([aws_acm_certificate.main.domain_name], tolist(aws_acm_certificate.main.subject_alternative_names)) : endswith(n, "bhojango.com")])
    error_message = "IN never claims the other country's domain"
  }
  assert {
    condition     = aws_sesv2_email_identity.domain.email_identity == "bhojango.in"
    error_message = "SES identity bhojango.in in ap-south-1"
  }
  assert {
    condition     = aws_db_instance.main.identifier == "bhojango-prod-in-db" && aws_db_instance.main.db_name == "bhojango_in" && aws_s3_bucket.uploads.bucket == "bhojango-prod-in-uploads"
    error_message = "Own database and uploads bucket"
  }
  assert {
    condition     = jsondecode(aws_ssm_parameter.web["CORE_INTERNAL_URLS"].value) == { IN = "http://127.0.0.1:8001" }
    error_message = "Production web and admin reach only their own country's core-api (spec 03 §5)"
  }
  assert {
    condition     = toset([for r in aws_ecr_repository.image : r.name]) == toset(["bhojango/core-api", "bhojango/realtime", "bhojango/worker", "bhojango/web", "bhojango/admin"]) && length(aws_ecr_lifecycle_policy.image) == 5
    error_message = "ap-south-1 has its own five repositories with the keep-last-10 rule"
  }
  assert {
    condition     = aws_ssm_parameter.backend["OTP_PROVIDER"].value == "local" && aws_ssm_parameter.backend["SMS_PROVIDER"].value == "live"
    error_message = "India makes its own codes and sends them through MSG91 (spec 03 §7)"
  }
}

run "https_after_certificate_validation" {
  command = plan
  variables {
    certificate_validated = true
    images_ready          = true
  }
  assert {
    condition     = length(aws_lb_listener.https) == 1 && length(aws_lb_listener_rule.host) == 4 && length(aws_lb_listener_rule.apex) == 1
    error_message = "HTTPS with the api./rt./www./admin. host rules and the apex redirect"
  }
  assert {
    condition     = alltrue([for svc, host in { core-api = "api", realtime = "realtime", web = "www", admin = "admin" } : flatten([for c in aws_lb_listener_rule.host[svc].condition : [for h in c.host_header : tolist(h.values)]]) == [local.hosts[host]]])
    error_message = "api. goes to core-api, rt. to realtime, www. to web and admin. to admin"
  }
  assert {
    condition     = aws_autoscaling_group.role["app"].min_size == 2 && aws_autoscaling_group.role["worker"].min_size == 1
    error_message = "Two app instances and one worker once the images exist"
  }
}
