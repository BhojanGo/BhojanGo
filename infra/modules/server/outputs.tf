output "instance_id" {
  value = aws_instance.server.id
}

output "public_ip" {
  value = aws_eip.server.public_ip
}

output "backups_bucket" {
  value = aws_s3_bucket.backups.bucket
}

output "uploads_bucket" {
  value = aws_s3_bucket.uploads.bucket
}

output "alerts_topic_arn" {
  value = aws_sns_topic.alerts.arn
}

# What the server runs (tests read it).
output "compose" {
  value = local.compose
}

output "caddyfile" {
  value = local.caddyfile
}

output "server_conf" {
  value = local.server_conf
}

output "secrets_list" {
  value = local.secrets_list
}

output "config_files" {
  value = keys(local.config_files)
}

# Everything Srini adds at the registrar: each host to the Elastic IP; for SES, DKIM and the MAIL FROM records.
output "dns_records" {
  value = concat(
    [for h in local.all_hosts : { type = "A", host = h, value = aws_eip.server.public_ip, why = "site (Caddy)" }],
    var.ses_domain == "" ? [] : concat(
      [for t in try(aws_sesv2_email_identity.domain[0].dkim_signing_attributes[0].tokens, []) : {
        type = "CNAME", host = "${t}._domainkey.${var.ses_domain}", value = "${t}.dkim.amazonses.com", why = "SES DKIM"
      }],
      [
        { type = "MX", host = "mail.${var.ses_domain}", value = "10 feedback-smtp.${var.region}.amazonses.com", why = "SES MAIL FROM (bounces)" },
        { type = "TXT", host = "mail.${var.ses_domain}", value = "v=spf1 include:amazonses.com ~all", why = "SPF for the MAIL FROM domain" },
      ],
    ),
  )
}
