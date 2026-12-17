data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  name       = "bhojango-qa"
  ssm_prefix = "/bhojango/qa"
  azs        = slice(data.aws_availability_zones.available.names, 0, 2)

  # The two country stacks on the one server (spec 03 §1, §3). Valkey database numbers per country:
  # core-api (also the worker and kitchen heartbeats), realtime, and the event bus, as compose and production
  # use 0/3/5 for one country.
  countries = {
    us = { code = "US", other = "IN", domain = "bhojango.com", db = "bhojango_us", valkey = { core = 0, realtime = 3, bus = 5 } }
    in = { code = "IN", other = "US", domain = "bhojango.in", db = "bhojango_in", valkey = { core = 1, realtime = 4, bus = 6 } }
  }
  # spec 03 §3 markets.json "qa": web, admin, api and realtime per country: 8 hosts.
  hosts = {
    for c, v in local.countries : c => {
      web      = "qa.${v.domain}"
      admin    = "admin.qa.${v.domain}"
      api      = "api.qa.${v.domain}"
      realtime = "rt.qa.${v.domain}"
    }
  }
  all_hosts = flatten([for c, h in local.hosts : [h.web, h.admin, h.api, h.realtime]])
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = local.name }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = local.name }
}

# The server in a public subnet; RDS in two private subnets (a DB subnet group needs two AZs) with no route
# to the internet.
resource "aws_subnet" "public" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index)
  availability_zone = local.azs[count.index]
  tags              = { Name = "${local.name}-public-${count.index}" }
}

resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index + 10)
  availability_zone = local.azs[count.index]
  tags              = { Name = "${local.name}-private-${count.index}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
  tags = { Name = "${local.name}-public" }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# 80 and 443 only, straight to Caddy. No SSH: access is SSM Session Manager.
resource "aws_security_group" "server" {
  name        = "${local.name}-server"
  description = "QA server: Caddy on 80 and 443 only"
  vpc_id      = aws_vpc.main.id
  dynamic "ingress" {
    for_each = [80, 443]
    content {
      description = "Caddy"
      from_port   = ingress.value
      to_port     = ingress.value
      protocol    = "tcp"
      cidr_blocks = ["0.0.0.0/0"]
    }
  }
  egress {
    description = "ECR, SSM, Lets Encrypt, providers"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "db" {
  name        = "${local.name}-db"
  description = "QA database: Postgres from the QA server only"
  vpc_id      = aws_vpc.main.id
  ingress {
    description     = "Postgres from the QA server"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.server.id]
  }
}
