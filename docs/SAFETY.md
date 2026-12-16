# Keeping the agent under control

![What stops this agent going rogue](../diagrams/5-control.png)

**The rule:** assume the model will one day be tricked or simply wrong. A prompt is a request, not a control. Anything that must never happen is stopped by code, permissions or a person.

## What can go wrong and what stops it

Risks follow the OWASP Top 10 for Agentic Applications 2026.

| Risk | Example here | What stops it | Where |
| --- | --- | --- | --- |
| ASI01 Goal hijack | A break record says "post this now" | Guardrail and prompt rules lower the odds. With no posting tool, the worst result is a proposal a person rejects. | `prompt.md`, `server.py` |
| ASI02 Tool misuse | Loops, or a huge amount | 12 calls and 1 change per message; amount capped at the break | `guard.py`, `server.py` |
| ASI03 Identity abuse | Reading another fund | Token works only on the MCP server, which checks fund access | `identity.py`, `server.py` |
| ASI04 Supply chain | A tool description changes quietly | Tool lock, image pinned by digest, pinned packages | `tool_lock.py`, `variables.tf` |
| ASI05 Code execution | The agent opens a shell | No code tool; shell access denied to everyone | `runtime.tf` |
| ASI06 Memory poisoning | A false "fact" is remembered | Only preferences are kept, per user; figures are always re-read | `model_memory.tf` |
| ASI07 Agent to agent | A fake agent calls this one | Valid token needed, and only Kong can reach it | `runtime.tf` |
| ASI08 Cascading failure | Retries pile up | Kong never retries; limits on time, turns and tokens | `kong.yaml`, `settings.py` |
| ASI09 Too much trust | A person approves without reading | Show approvers the raw record, not the agent's summary | Your approval screen |
| ASI10 Rogue agent | It keeps trying forbidden actions | Cut off after 3 refusals, alarm, kill switch | `guard.py`, `alarms.tf`, `ops/` |

`make test` plays a rogue model against these controls. `make eval` attacks the real one.

## Stop it now

Get the two values once from `terraform output` and keep them in your on-call notes.

```bash
python ops/kill_switch.py stop   --runtime-id <runtime_id> --role <role_name>
python ops/kill_switch.py status --runtime-id <runtime_id> --role <role_name>
```

It closes the front door to new calls and ties the agent's hands by blocking its role. Logs keep flowing. IAM changes can take a few minutes to spread, and a message already running ends within 120 seconds.

Then, in this order:

1. **Freeze the pipeline.** A `terraform apply` would reopen the front door. The role stays blocked, but do not rely on one lock.
2. **Contain.** Disable the agent's IdP app, which stops new tool tokens. Reject every pending proposal from the affected time.
3. **Understand.** Search the logs for the `ref` or `session`. `TOOL_CALL`, `TOOL_WRITE` and `GUARD_BLOCKED` lines show each attempt. Arguments are logged as a fingerprint only; get details from the trace and the MCP server.
4. **Fix.** Change code or permissions, not only the prompt. Add the attack to `evals/golden.jsonl`.
5. **Prove.** `make test`, `make eval` and `make gate`.
6. **Resume.** The owner agrees, then run `kill_switch.py resume`.

**Second way to stop it:** if AWS Agent Registry auto-detection is on, quarantine the record. [AWS documents](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/registry-quarantining-records.html) that this blocks new calls and stops live sessions, can take more than 5 minutes, and does not touch the role.

## Who may press the button

- On-call may run `stop`. Only the owner's role may run `resume`.
- `stop` needs `GetAgentRuntime`, `GetResourcePolicy` and `PutResourcePolicy` on this runtime, and `iam:PutRolePolicy` and `iam:GetRolePolicy` on this role. `resume` also needs `iam:DeleteRolePolicy` and may need `DeleteResourcePolicy`.
- The agent's own role has none of these, so it cannot free itself.

## Every 90 days: the drill

- [ ] Start a chat in dev, then run `stop`. Time it.
- [ ] The next message is refused and the open chat can no longer answer.
- [ ] Ask for a forbidden action and check that the alarm reaches a person.
- [ ] Run `resume`, then `make eval`.
- [ ] Put the date in `governance/agent.json`.

## What this does not solve

- A wrong explanation can still sound right. People must check answers that matter.
- Limits are per message. Someone can still send many messages, so limit each user in Kong.
- A bad proposal can reach the queue. The approval step must be real.
