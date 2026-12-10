# The image repositories in us-west-2: CI builds each image once per commit on dev (linux/amd64 + arm64)
# and pushes it here by digest. QA deploys those digests; production-us promotes the same digests from
# these repositories, and production-in copies them to ap-south-1 (infra/production, manage_ecr). No
# registry replication: that is an account-wide setting (the account is shared with SaaradhiGo).
locals {
  images = toset(["core-api", "realtime", "worker", "web", "admin", "osrm"])
}

resource "aws_ecr_repository" "image" {
  for_each             = local.images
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
