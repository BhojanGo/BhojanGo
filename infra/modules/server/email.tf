# Production e-mail: SES in the country's own region (spec 03 §7), so one country's addresses never pass through
# the other. DKIM CNAMEs and the MAIL FROM records are outputs for the registrar.
resource "aws_sesv2_configuration_set" "main" {
  count                  = var.ses_domain == "" ? 0 : 1
  configuration_set_name = local.name
  reputation_options {
    reputation_metrics_enabled = true
  }
  suppression_options {
    suppressed_reasons = ["BOUNCE", "COMPLAINT"]
  }
}

resource "aws_sesv2_email_identity" "domain" {
  count                  = var.ses_domain == "" ? 0 : 1
  email_identity         = var.ses_domain
  configuration_set_name = aws_sesv2_configuration_set.main[0].configuration_set_name
}

resource "aws_sesv2_email_identity_mail_from_attributes" "domain" {
  count                  = var.ses_domain == "" ? 0 : 1
  email_identity         = aws_sesv2_email_identity.domain[0].email_identity
  mail_from_domain       = "mail.${var.ses_domain}"
  behavior_on_mx_failure = "USE_DEFAULT_VALUE"
}
