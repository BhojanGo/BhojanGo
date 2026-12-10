# Everything Srini adds at the registrar of this country's domain (bhojango.com or bhojango.in).
output "dns_records" {
  description = "Records for this country's domain: the four hosts to the ALB, certificate validation, SES."
  value = concat(
    [for k in ["www", "admin", "api", "realtime"] : {
      type = "CNAME", name = trimsuffix(local.hosts[k], ".${local.domain}"), value = aws_lb.main.dns_name, why = k
    }],
    [for o in aws_acm_certificate.main.domain_validation_options : {
      type  = o.resource_record_type, name = trimsuffix(o.resource_record_name, ".${local.domain}."),
      value = o.resource_record_value, why = "TLS certificate validation (${o.domain_name})"
    }],
    [for t in try(aws_sesv2_email_identity.domain.dkim_signing_attributes[0].tokens, []) : {
      type = "CNAME", name = "${t}._domainkey", value = "${t}.dkim.amazonses.com", why = "SES DKIM"
    }],
    [
      { type = "MX", name = "mail", value = "10 feedback-smtp.${var.region}.amazonses.com", why = "SES MAIL FROM (bounces)" },
      { type = "TXT", name = "mail", value = "v=spf1 include:amazonses.com ~all", why = "SPF for the MAIL FROM domain" },
    ],
  )
}

output "apex_note" {
  value = "The apex ${local.domain} needs an ALIAS/ANAME (or registrar forwarding to https://${local.hosts.www}): an apex cannot be a CNAME."
}

output "alb_dns_name" {
  value = aws_lb.main.dns_name
}

output "asg_names" {
  value = { for k, g in aws_autoscaling_group.role : k => g.name }
}

output "db_identifier" {
  value = aws_db_instance.main.identifier
}
