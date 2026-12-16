terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.68" # first release with platform_version
    }
  }
  # backend "s3" {}   # add your team's remote state here
}

provider "aws" {
  region = var.region
  default_tags { tags = local.tags }
}

data "aws_caller_identity" "me" {}
data "aws_partition" "this" {}

locals {
  name    = "nav_agent_${var.environment}" # AgentCore names allow letters, digits and _
  account = data.aws_caller_identity.me.account_id
  arn     = "arn:${data.aws_partition.this.partition}"
  tags    = merge(var.tags, { AppName = "nav-agent", Environment = var.environment })
}
