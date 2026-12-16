variable "region" { type = string }
variable "environment" { type = string }

variable "tags" {
  type    = map(string)
  default = {}
}

variable "image_uri" {
  type        = string
  description = "ECR image, pinned by digest: <repo>@sha256:..."
  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.image_uri))
    error_message = "Pin the image by digest, not by tag."
  }
}

variable "live_version" {
  type        = string
  default     = null
  description = "Runtime version the 'live' endpoint serves. null = newest (dev). In prod, set a number."
}

# --- Model ---
variable "model_source_arn" {
  type        = string
  description = "ARN of the cross-Region inference profile or foundation model to copy from."
}

variable "model_invoke_arns" {
  type        = list(string)
  description = "Every foundation-model ARN that model_source_arn can route to (plus model_source_arn itself if it is an inference profile)."
}

# --- Network ---
variable "vpc_id" { type = string }

variable "private_subnet_ids" {
  type        = list(string)
  description = "Private subnets with endpoints or routes to the services listed in the README."
}

variable "kong_vpce_id" {
  type        = string
  description = "bedrock-agentcore interface endpoint used only by Kong. The only way in."
}

# --- Identity ---
variable "oidc_discovery_url" {
  type        = string
  description = "https://<issuer>/.well-known/openid-configuration"
}

variable "allowed_audience" {
  type        = list(string)
  description = "Audience of the tokens users send to this agent."
}

variable "oauth_provider" {
  type        = string
  description = "AgentCore Identity credential provider set up for on-behalf-of token exchange."
}

variable "mcp_scope" { type = string }
variable "mcp_audience" { type = string }

variable "mcp_url" {
  type = string
  validation {
    condition     = startswith(var.mcp_url, "https://")
    error_message = "The MCP server must be reached over HTTPS."
  }
}

variable "kms_key_arn" {
  type        = string
  description = "Customer managed key for Memory. Its key policy must allow AgentCore Memory to use it."
}

# --- Watching ---
variable "alarm_topic_arns" {
  type        = list(string)
  description = "SNS topics that page the on-call person."
}

variable "log_retention_days" {
  type    = number
  default = 365
}
