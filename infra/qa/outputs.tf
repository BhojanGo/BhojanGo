output "dns_records" {
  description = "A records Srini adds at each domain's registrar (docs/runbooks/aws-qa.md): the 8 QA hosts to the Elastic IP."
  value = [for h in local.all_hosts : {
    type   = "A"
    domain = endswith(h, ".bhojango.in") ? "bhojango.in" : "bhojango.com"
    name   = trimsuffix(trimsuffix(h, ".bhojango.com"), ".bhojango.in")
    value  = aws_eip.server.public_ip
  }]
}

output "server_instance_id" {
  value = aws_instance.server.id
}

output "db_identifier" {
  value = aws_db_instance.main.identifier
}

output "uploads_bucket" {
  value = aws_s3_bucket.uploads.bucket
}

output "ecr_repositories" {
  value = { for k, r in aws_ecr_repository.image : k => r.repository_url }
}
