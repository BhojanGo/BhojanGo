output "role_arn" {
  value = aws_iam_role.deploy.arn
}

output "subjects" {
  value = local.subjects
}

output "policy_statements" {
  value = local.statements
}
