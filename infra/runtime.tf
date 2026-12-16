resource "aws_bedrockagentcore_agent_runtime" "agent" {
  agent_runtime_name = local.name
  description        = "NAV break assistant"
  role_arn           = aws_iam_role.agent.arn
  platform_version   = "V2" # set it: provider 6.68 falls back to V1 when omitted

  agent_runtime_artifact {
    container_configuration {
      container_uri = var.image_uri
    }
  }

  network_configuration {
    network_mode = "VPC"
    network_mode_config {
      subnets         = var.private_subnet_ids
      security_groups = [aws_security_group.agent.id]
    }
  }

  # Runtime rejects any call without a valid token before our code runs.
  authorizer_configuration {
    custom_jwt_authorizer {
      discovery_url    = var.oidc_discovery_url
      allowed_audience = var.allowed_audience
    }
  }

  # Lets the agent read the user's `sub` claim.
  request_header_configuration {
    request_header_allowlist = ["Authorization"]
  }

  protocol_configuration {
    server_protocol = "HTTP"
  }

  lifecycle_configuration {
    idle_runtime_session_timeout = 900  # 15 minutes
    max_lifetime                 = 3600 # 1 hour
  }

  environment_variables = {
    MODEL_ID          = aws_bedrock_inference_profile.agent.arn
    MEMORY_ID         = aws_bedrockagentcore_memory.agent.id
    GUARDRAIL_ID      = aws_bedrock_guardrail.agent.guardrail_id
    GUARDRAIL_VERSION = aws_bedrock_guardrail_version.agent.version
    MCP_URL           = var.mcp_url
    MCP_SCOPE         = var.mcp_scope
    MCP_AUDIENCE      = var.mcp_audience
    OAUTH_PROVIDER    = var.oauth_provider
  }

  depends_on = [aws_iam_role_policy.agent]
}

# Callers always use "live". Releasing and rolling back means changing one number.
resource "aws_bedrockagentcore_agent_runtime_endpoint" "live" {
  name                  = "live"
  agent_runtime_id      = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_id
  agent_runtime_version = coalesce(var.live_version, aws_bedrockagentcore_agent_runtime.agent.agent_runtime_version)
  depends_on            = [aws_cloudwatch_log_group.live] # so our retention and alarms own the log group
}

# Only traffic through Kong's VPC endpoint may invoke the agent, even with a valid token.
data "aws_iam_policy_document" "only_kong" {
  statement {
    sid       = "AllowThroughKong"
    actions   = ["bedrock-agentcore:InvokeAgentRuntime"]
    resources = [aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn]
    principals {
      type        = "*"
      identifiers = ["*"] # required for JWT callers; the token is checked first
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceVpce"
      values   = [var.kong_vpce_id]
    }
  }
  statement {
    sid    = "DenyEverythingElse"
    effect = "Deny"
    actions = [
      "bedrock-agentcore:InvokeAgentRuntime",
      "bedrock-agentcore:InvokeAgentRuntimeForUser",
      "bedrock-agentcore:InvokeAgentRuntimeWithWebSocketStream",
      "bedrock-agentcore:InvokeAgentRuntimeWithWebSocketStreamForUser",
    ]
    resources = [aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "StringNotEquals"
      variable = "aws:SourceVpce"
      values   = [var.kong_vpce_id]
    }
  }
  statement {
    sid    = "NobodyGetsAShell" # not even through Kong
    effect = "Deny"
    actions = [
      "bedrock-agentcore:InvokeAgentRuntimeCommand",
      "bedrock-agentcore:InvokeAgentRuntimeCommandShell",
    ]
    resources = [aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
  }
}

resource "aws_bedrockagentcore_resource_policy" "only_kong" {
  resource_arn = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
  policy       = data.aws_iam_policy_document.only_kong.json
}

resource "aws_security_group" "agent" {
  name_prefix = "nav-agent-${var.environment}-"
  description = "NAV agent: outbound HTTPS only"
  vpc_id      = var.vpc_id
  lifecycle { create_before_destroy = true }
}

resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.agent.id
  description       = "HTTPS to VPC endpoints and the MCP server"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0" # narrow to your endpoint and MCP ranges
}
