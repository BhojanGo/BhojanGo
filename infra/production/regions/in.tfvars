# India: ap-south-1 Mumbai, bhojango.in, Razorpay. Indian data stays in India: DR copies in ap-south-2 Hyderabad.
country    = "in"
region     = "ap-south-1"
dr_region  = "ap-south-2"
vpc_cidr   = "10.62.0.0/16"
manage_ecr = true # images are pushed here (copied by digest from us-west-2), never replicated
