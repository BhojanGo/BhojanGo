# United States: us-west-2 Oregon, bhojango.com, Stripe. US data stays in the US: DR copies in us-east-2 Ohio.
country    = "us"
region     = "us-west-2"
dr_region  = "us-east-2"
vpc_cidr   = "10.61.0.0/16"
manage_ecr = false # QA owns the us-west-2 repositories; production-us deploys the same digests
