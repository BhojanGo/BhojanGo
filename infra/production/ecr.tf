# The five images in this region, keep-last-10 (infra/scripts/ecr-lifecycle.json). Only where this state owns
# them (manage_ecr): in us-west-2 the repositories are QA's (infra/qa/ecr.tf) and production-us promotes the
# same digests; in ap-south-1 they are production-in's, filled by copying the digests from us-west-2. Images
# are pushed to each region: ECR registry replication is account-wide and the account is shared.
locals {
  images = toset(["core-api", "realtime", "worker", "web", "admin"])
}

resource "aws_ecr_repository" "image" {
  for_each             = var.manage_ecr ? local.images : toset([])
  name                 = "bhojango/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "image" {
  for_each   = aws_ecr_repository.image
  repository = each.value.name
  policy     = file("${path.module}/../scripts/ecr-lifecycle.json")
}
