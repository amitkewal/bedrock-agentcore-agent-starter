output "runtime_id" { value = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_id }
output "newest_version" { value = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_version }
output "live_version" { value = aws_bedrockagentcore_agent_runtime_endpoint.live.agent_runtime_version }
output "account_id" { value = local.account }
output "role_name" { value = aws_iam_role.agent.name }
