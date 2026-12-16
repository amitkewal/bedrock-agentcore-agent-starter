data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["bedrock-agentcore.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account]
    }
    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["${local.arn}:bedrock-agentcore:${var.region}:${local.account}:*"]
    }
  }
}

resource "aws_iam_role" "agent" {
  name               = "nav-agent-${var.environment}"
  assume_role_policy = data.aws_iam_policy_document.trust.json
}

locals {
  ecr_repo  = split("@", split("amazonaws.com/", var.image_uri)[1])[0]
  ecr_host  = split(".", var.image_uri) # <account>.dkr.ecr.<region>.amazonaws.com/...
  core      = "${local.arn}:bedrock-agentcore:${var.region}:${local.account}"
  log_group = "${local.arn}:logs:${var.region}:${local.account}:log-group"
}

data "aws_iam_policy_document" "agent" {
  statement {
    sid       = "CallModelThroughProfile"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = [aws_bedrock_inference_profile.agent.arn]
  }
  statement {
    sid       = "OnlyViaThatProfile" # direct model calls are refused
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = var.model_invoke_arns
    condition {
      test     = "StringEquals"
      variable = "bedrock:InferenceProfileArn"
      values   = [aws_bedrock_inference_profile.agent.arn]
    }
  }
  statement {
    sid       = "Guardrail"
    actions   = ["bedrock:ApplyGuardrail"]
    resources = [aws_bedrock_guardrail.agent.guardrail_arn]
  }
  statement {
    sid = "Memory"
    actions = [
      "bedrock-agentcore:CreateEvent",
      "bedrock-agentcore:GetEvent",
      "bedrock-agentcore:ListEvents",
      "bedrock-agentcore:DeleteEvent",
      "bedrock-agentcore:RetrieveMemoryRecords",
    ]
    resources = [aws_bedrockagentcore_memory.agent.arn]
  }
  statement {
    sid = "WorkloadToken"
    actions = [
      "bedrock-agentcore:GetWorkloadAccessToken",
      "bedrock-agentcore:GetWorkloadAccessTokenForJWT",
    ]
    resources = [
      "${local.core}:workload-identity-directory/default",
      "${local.core}:workload-identity-directory/default/workload-identity/${local.name}-*",
    ]
  }
  statement {
    sid     = "TokenExchange"
    actions = ["bedrock-agentcore:GetResourceOauth2Token"]
    resources = [
      "${local.core}:workload-identity-directory/default",
      "${local.core}:workload-identity-directory/default/workload-identity/${local.name}-*",
      "${local.core}:token-vault/default",
      "${local.core}:token-vault/default/oauth2credentialprovider/${var.oauth_provider}",
    ]
  }
  statement {
    sid       = "TokenExchangeClientSecret"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = ["${local.arn}:secretsmanager:${var.region}:${local.account}:secret:bedrock-agentcore-identity!default/oauth2/${var.oauth_provider}*"]
  }
  statement {
    sid       = "PullImage"
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    resources = ["${local.arn}:ecr:${local.ecr_host[3]}:${local.ecr_host[0]}:repository/${local.ecr_repo}"]
  }
  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid       = "LogGroups"
    actions   = ["logs:CreateLogGroup", "logs:DescribeLogStreams"]
    resources = ["${local.log_group}:/aws/bedrock-agentcore/runtimes/*"]
  }
  statement {
    sid       = "ListLogGroups"
    actions   = ["logs:DescribeLogGroups"]
    resources = ["${local.log_group}:*"]
  }
  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${local.log_group}:/aws/bedrock-agentcore/runtimes/*:log-stream:*"]
  }
  statement {
    sid       = "Traces"
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"]
    resources = ["*"]
  }
  statement {
    sid       = "Metrics"
    actions   = ["cloudwatch:PutMetricData"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "cloudwatch:namespace"
      values   = ["bedrock-agentcore"]
    }
  }
}

resource "aws_iam_role_policy" "agent" {
  name   = "agent"
  role   = aws_iam_role.agent.id
  policy = data.aws_iam_policy_document.agent.json
}
