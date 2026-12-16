# Agent lifecycle

![Agent lifecycle](../diagrams/4-lifecycle.png)

An agent moves to the next stage only when the proof exists. Its stage is kept in `governance/agent.json`, so each move is a reviewed commit. `make gate` refuses a prod release unless the stage is `pilot` or `live`.

| Stage | Do this | Proof to move on | Who decides |
| --- | --- | --- | --- |
| 1 `design` | Name an owner. Write the purpose, the risk tier and the `never` list. | Owner and risk tier approved | Business owner |
| 2 `build` | Write the prompt and tools. Give it the fewest tools that work. Run `make lock-tools`. | `make test` passes and tools are reviewed | Tech lead |
| 3 `prove` | Run the golden questions and attacks in dev. Practise the kill switch. | `make eval` passes in dev | Owner and security |
| 4 `pilot` | Set the stage to `pilot`, pass `make gate`, release to a small group. People check every answer. | Pilot results signed off | Owner |
| 5 `live` | Watch alarms. Review a sample of chats each week. | Review every 6 months, drill every 90 days | Owner |
| `paused` | The kill switch was used or a review was missed. | Fixed, proven, and the owner agrees | Owner |
| 6 `retired` | Follow the steps below. | Nothing can call it | Owner |

## What counts as a change

A new prompt, model, tool, tool description, limit or data source can all change behaviour. Each one goes back to stage 2 and through `make test`, `make eval` and `make gate`, even if it is one word.

## The life of one chat session

| State | What it means | Set in |
| --- | --- | --- |
| Snapshot | Taken once per version. Holds code and prompt, never user data. | `agent/app.py`, module level |
| Active | Its own microVM, answering one user. | |
| Idle | Waiting for the next message. Ends after 15 minutes. | `idle_runtime_session_timeout` |
| Stopped | microVM destroyed after 15 quiet minutes, 1 hour in total, a stop call or a failed health check. | `max_lifetime` |

If the same session ID is used again, a new microVM starts and the chat comes back from AgentCore Memory. The owner check is per microVM. Memory is also stored per user, so another user with the same ID sees an empty chat.

## Retiring the agent

1. Run `python ops/kill_switch.py stop ...`.
2. Remove the Kong route.
3. Disable the agent's IdP app and delete the `nav-tools-obo` credential provider.
4. Export the logs your retention rules require. `terraform destroy` deletes the `live` log group.
5. Run `terraform destroy`. This also deletes Memory, including chat history. Guardrail versions are kept on purpose, so delete those by hand.
6. Set the stage to `retired` and update your agent registry.
