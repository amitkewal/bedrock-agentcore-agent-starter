# Application Inference Profile: per-app cost tracking and access control for model calls.
resource "aws_bedrock_inference_profile" "agent" {
  name = "nav-agent-${var.environment}"
  model_source { copy_from = var.model_source_arn }
  tags = local.tags
}

resource "aws_bedrock_guardrail" "agent" {
  name                      = "nav-agent-${var.environment}"
  blocked_input_messaging   = "I can't help with that request."
  blocked_outputs_messaging = "I can't share that answer."

  content_policy_config {
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE" # this filter applies to input only
    }
    dynamic "filters_config" {
      for_each = toset(["HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"])
      content {
        type            = filters_config.value
        input_strength  = "MEDIUM"
        output_strength = "MEDIUM"
      }
    }
  }

  sensitive_information_policy_config {
    dynamic "pii_entities_config" {
      for_each = toset(["CREDIT_DEBIT_CARD_NUMBER", "PASSWORD", "AWS_SECRET_KEY"])
      content {
        type   = pii_entities_config.value
        action = "BLOCK"
      }
    }
  }
}

resource "aws_bedrock_guardrail_version" "agent" {
  guardrail_arn = aws_bedrock_guardrail.agent.guardrail_arn
  skip_destroy  = true # older runtime versions still point at it, so rollback keeps working
  lifecycle { replace_triggered_by = [aws_bedrock_guardrail.agent] }
}

# Conversation history for 30 days, plus long-term user preferences.
# NAV figures are never kept long term: they go stale, so the agent re-reads them from tools.
resource "aws_bedrockagentcore_memory" "agent" {
  name                  = local.name
  event_expiry_duration = 30
  encryption_key_arn    = var.kms_key_arn
}

resource "aws_bedrockagentcore_memory_strategy" "preferences" {
  name       = "user_preferences"
  memory_id  = aws_bedrockagentcore_memory.agent.id
  type       = "USER_PREFERENCE"
  namespaces = ["/preferences/{actorId}/"]
}
