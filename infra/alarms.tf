# The log group AgentCore writes to for the "live" endpoint.
resource "aws_cloudwatch_log_group" "live" {
  name              = "/aws/bedrock-agentcore/runtimes/${aws_bedrockagentcore_agent_runtime.agent.agent_runtime_id}-live"
  retention_in_days = var.log_retention_days
}

# Words the agent code logs, how many in 5 minutes are too many, and what they mean.
locals {
  signals = {
    GUARD_STOPPED = { threshold = 1, meaning = "The agent kept trying forbidden actions and was cut off" }
    TOOLS_CHANGED = { threshold = 1, meaning = "A tool definition on the MCP server no longer matches the reviewed one" }
    GUARD_BLOCKED = { threshold = 5, meaning = "Many tool calls refused" }
    TOOL_WRITE    = { threshold = 10, meaning = "Unusually many adjustment proposals" }
    TURN_FAILED   = { threshold = 5, meaning = "Turns are failing or timing out" }
  }
}

resource "aws_cloudwatch_log_metric_filter" "signal" {
  for_each       = local.signals
  name           = "${local.name}-${each.key}"
  log_group_name = aws_cloudwatch_log_group.live.name
  pattern        = "\"${each.key}\""
  metric_transformation {
    namespace = "NavAgent/${var.environment}"
    name      = each.key
    value     = "1"
  }
}

resource "aws_cloudwatch_metric_alarm" "signal" {
  for_each            = local.signals
  alarm_name          = "${local.name}-${each.key}"
  alarm_description   = "${each.value.meaning}. Runbook: docs/SAFETY.md"
  namespace           = "NavAgent/${var.environment}"
  metric_name         = each.key
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = each.value.threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = var.alarm_topic_arns
}
