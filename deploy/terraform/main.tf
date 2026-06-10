# Cloud-agnostic deployment skeleton.
#
# This intentionally targets a *container platform* abstraction rather than a
# single vendor, because the federal target may be AWS GovCloud (ECS/EKS),
# Azure Government (Container Apps/AKS), or GCP (Cloud Run/GKE). The pattern is
# identical: build image -> push to the agency's hardened registry -> deploy
# behind the agency API gateway with TLS, WAF, and SSO.
#
# Fill in the provider block for your environment and wire `image` + secrets.
# Secrets MUST come from the platform secret store (AWS Secrets Manager /
# Azure Key Vault / GCP Secret Manager), never from tfvars in source control.

terraform {
  required_version = ">= 1.5"
}

variable "image" {
  description = "Fully qualified, digest-pinned container image in the agency registry"
  type        = string
}

variable "anthropic_api_key_secret_arn" {
  description = "ARN/ID of the secret holding ANTHROPIC_API_KEY (resolved at deploy time)"
  type        = string
}

variable "api_tokens_secret_arn" {
  description = "ARN/ID of the secret holding the comma-separated API_TOKENS"
  type        = string
}

variable "desired_count" {
  type    = number
  default = 2
}

# Non-secret configuration shared by every platform.
locals {
  app_env = {
    DEPLOYMENT_ENV     = "production"
    EXTRACTOR          = "claude"
    REQUIRE_AUTH       = "true"
    RATE_LIMIT_ENABLED = "true"
    AUDIT_LOG_ENABLED  = "true"
    ENABLE_HSTS        = "true"
  }
}

# --- Example: AWS GovCloud (ECS Fargate) ------------------------------------
# Uncomment and complete for an ECS target. Equivalent modules exist for
# Azure Container Apps and GCP Cloud Run; see deploy/DEPLOYMENT.md.
#
# provider "aws" { region = "us-gov-west-1" }
#
# resource "aws_ecs_task_definition" "verifier" {
#   family                   = "ttb-label-verifier"
#   requires_compatibilities = ["FARGATE"]
#   network_mode             = "awsvpc"
#   cpu                      = "512"
#   memory                   = "1024"
#   execution_role_arn       = aws_iam_role.execution.arn
#   container_definitions = jsonencode([{
#     name      = "verifier"
#     image     = var.image
#     essential = true
#     portMappings = [{ containerPort = 8000 }]
#     readonlyRootFilesystem = true
#     user      = "10001"
#     environment = [for k, v in local.app_env : { name = k, value = v }]
#     secrets = [
#       { name = "ANTHROPIC_API_KEY", valueFrom = var.anthropic_api_key_secret_arn },
#       { name = "API_TOKENS",        valueFrom = var.api_tokens_secret_arn },
#     ]
#     logConfiguration = {
#       logDriver = "awslogs"
#       options   = { "awslogs-group" = "/ecs/ttb-label-verifier", "awslogs-region" = "us-gov-west-1", "awslogs-stream-prefix" = "app" }
#     }
#   }])
# }
