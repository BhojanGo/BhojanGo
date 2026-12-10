resource "random_password" "db" {
  length  = 32
  special = false
}

resource "aws_db_subnet_group" "main" {
  name       = "${local.name}-db"
  subnet_ids = aws_subnet.private[*].id
}

# PostgreSQL 16 (PostGIS 3.4 on RDS; the migrations need postgis, pg_trgm and uuid-ossp, which the RDS
# master user may create: backend/migrations/versions/0003_extensions.py). 20 GB, encrypted, 7-day
# point-in-time restore, private. One instance, two databases (bhojango_us, bhojango_in) created by
# files/deploy.sh. In the server's AZ, so their traffic is free.
resource "aws_db_instance" "main" {
  identifier                 = "${local.name}-db"
  engine                     = "postgres"
  engine_version             = "16"
  instance_class             = var.db_instance_class
  allocated_storage          = 20
  max_allocated_storage      = 50
  storage_type               = "gp3"
  storage_encrypted          = true
  username                   = "bhojango"
  password                   = random_password.db.result
  multi_az                   = false
  availability_zone          = local.azs[0]
  publicly_accessible        = false
  db_subnet_group_name       = aws_db_subnet_group.main.name
  vpc_security_group_ids     = [aws_security_group.db.id]
  backup_retention_period    = 7
  deletion_protection        = true
  skip_final_snapshot        = false
  final_snapshot_identifier  = "${local.name}-db-final"
  auto_minor_version_upgrade = true
  copy_tags_to_snapshot      = true
}

# Uploads: one private, versioned, encrypted bucket; a prefix per country (us/, in/).
resource "aws_s3_bucket" "uploads" {
  bucket = "${local.name}-uploads"
}

resource "aws_s3_bucket_versioning" "uploads" {
  bucket = aws_s3_bucket.uploads.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "uploads" {
  bucket                  = aws_s3_bucket.uploads.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "uploads" {
  bucket = aws_s3_bucket.uploads.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id
  rule {
    id     = "noncurrent-30-days"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
}

# The country prefixes, so both exist from the start.
resource "aws_s3_object" "prefix" {
  for_each = local.countries
  bucket   = aws_s3_bucket.uploads.id
  key      = "${each.key}/"
  content  = ""
}
