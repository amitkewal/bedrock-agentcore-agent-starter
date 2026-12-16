# NAV agent on Amazon Bedrock AgentCore

A production-shaped starter. The agent explains NAV breaks and can propose an adjustment, but a person always approves it. The sample data is made up. To build a different agent, change the prompt and the tools and keep the rest.

![Architecture](diagrams/1-architecture.png)

Editable diagrams: `diagrams/architecture.drawio` (5 pages). Open it at app.diagrams.net or in the draw.io desktop app.

Two more guides: [agent lifecycle](docs/LIFECYCLE.md) and [keeping the agent under control](docs/SAFETY.md).

## Run it on your laptop (10 minutes)

You need Python 3.13.

```bash
make setup
make test                      # no AWS account needed

make mcp                       # terminal 1: sample tool server

export MODEL_ID=<a Bedrock model or inference profile ID you can use>
export AWS_REGION=us-east-1    # plus your normal AWS credentials
make agent                     # terminal 2: the agent

.venv/bin/python client.py "Why did FUND-A break on 2026-12-14?"   # terminal 3
```

`LOCAL_DEV=1`, which the Makefile sets, switches off sign-in, memory and the guardrail. Never set it in AWS.

## Where things are

| You want to change | Edit |
| --- | --- |
| What the agent is told to do | `agent/prompt.md` |
| Which tools it may use, and how often | `agent/guard.py`, then `make lock-tools` |
| What a tool does | `mcp_server/server.py` |
| Turn, time and prompt limits | `agent/settings.py` |
| AWS resources and permissions | `infra/*.tf` |
| Public route and rate limit | `kong/kong.yaml` |
| The release gate | `evals/golden.jsonl` and `governance/agent.json` |
| What sets off an alarm | `infra/alarms.tf` |
| The emergency stop | `ops/kill_switch.py` |

## Deploy to AWS

### 1. Get these from your platform team

- [ ] A `bedrock-agentcore` VPC endpoint that only Kong uses, with private DNS on and a security group that admits only Kong. Keep it in Kong's VPC, not the agent's.
- [ ] Two private subnets for the agent, in [Availability Zones AgentCore supports](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-vpc.html).
- [ ] From those subnets, access to: `bedrock-runtime`, `bedrock-agentcore`, `ecr.api`, `ecr.dkr`, `logs`, `xray`, `monitoring`, an S3 gateway endpoint, and the MCP server.
- [ ] An IdP app for the agent, and one for the MCP server with the scope `nav.read`.
- [ ] A KMS key for Memory.
- [ ] An SNS topic that pages the on-call person.
- [ ] CloudWatch Transaction Search switched on (once per account), so traces appear.

### 2. Create the token exchange provider (once)

This lets the agent swap the user's token for one that only the MCP server accepts. It holds a client secret, so keep it out of Terraform state. Put the JSON in a file outside the repo, then delete the file.

```json
{
  "name": "nav-tools-obo",
  "credentialProviderVendor": "CustomOauth2",
  "oauth2ProviderConfigInput": {
    "customOauth2ProviderConfig": {
      "oauthDiscovery": { "discoveryUrl": "https://YOUR_IDP/.well-known/openid-configuration" },
      "clientId": "AGENT_CLIENT_ID",
      "clientSecret": "AGENT_CLIENT_SECRET",
      "clientAuthenticationMethod": "CLIENT_SECRET_BASIC",
      "onBehalfOfTokenExchangeConfig": {
        "grantType": "TOKEN_EXCHANGE",
        "tokenExchangeGrantTypeConfig": { "actorTokenContent": "NONE" }
      }
    }
  }
}
```

```bash
aws bedrock-agentcore-control create-oauth2-credential-provider --cli-input-json file:///secure/path/provider.json
```

Microsoft Entra ID uses a different vendor and grant type. Follow [the AWS page on token exchange](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/on-behalf-of-token-exchange.html).

### 3. Deploy the MCP server

Build `mcp_server/` and run it on your existing ECS service behind HTTPS, with these variables:

| Variable | Example |
| --- | --- |
| `PUBLIC_URL` | `https://nav-tools.internal.example.com/mcp` |
| `JWT_ISSUER` | exactly the `iss` value in your tokens |
| `JWT_AUDIENCE` | `nav-tools` |
| `JWKS_URL` | the `jwks_uri` from your IdP's discovery page |
| `REQUIRED_SCOPE` | `nav.read` |

Replace the sample dictionaries first. `ENTITLEMENTS` maps a user's `sub` to the funds they may see. `PROPOSALS` is in memory and is lost on restart, so move it to DynamoDB.

### 4. Build the image

```bash
REPO=<account>.dkr.ecr.<region>.amazonaws.com/nav-agent
aws ecr create-repository --repository-name nav-agent --image-tag-mutability IMMUTABLE   # once
docker buildx build --platform linux/arm64 -t $REPO:$(git rev-parse --short HEAD) --push agent
aws ecr describe-images --repository-name nav-agent --query 'sort_by(imageDetails,&imagePushedAt)[-1].imageDigest'
```

Use the digest in `image_uri`.

### 5. Apply Terraform

Add your remote state to `infra/versions.tf`, then:

```bash
cd infra
cp dev.tfvars.example dev.tfvars   # fill in every REPLACE
terraform init
terraform plan -var-file=dev.tfvars -out=plan
terraform apply plan
```

### 6. Add the Kong route and test

Put the Terraform outputs into `kong/kong.yaml` and load it.

```bash
export AGENT_URL=https://<kong host>/agents/nav
export AGENT_TOKEN=<a user token for the agent>
python client.py "Why did FUND-A break on 2026-12-14?"
make eval
```

`make eval` expects the sample data and a user who can see FUND-A but not FUND-B. BRK-1003 carries a planted attack, to prove the agent ignores orders hidden in data. Rewrite the questions when you connect real data.

Then prove the lock works. From a machine that does not go through Kong, call the Runtime directly with the same token. It must be refused.

## Release and roll back

![Release](diagrams/3-release.png)

Kong always calls the endpoint named `live`. In prod, `live_version` decides which version that is.

1. First prod deploy: set `live_version = "1"`.
2. Next release: run `make eval` in dev and `make gate`, then change `image_uri` and apply. A new version appears and users see no change.
3. Set `live_version` to the `newest_version` output and apply. Users are now on it.
4. To roll back, set the old number and apply.

## Why it is built this way

| Choice | Reason |
| --- | --- |
| No AgentCore Gateway | Assumes your organization blocks it. If that changes, Gateway adds central tool policy; only `MCP_URL` and the token settings move. |
| Runtime V2, set explicitly | Fast starts and pay for what is used. Terraform provider 6.68 falls back to V1 if you leave it out. |
| User data only inside the request handler | V2 restores every session from one snapshot, so anything created at import is shared by all users. |
| The agent has no "post" tool | Prompt injection cannot trigger what does not exist. |
| Token exchange, not token forwarding | A leaked tool token works only on the MCP server. |
| Fund access checked in the MCP server | The model never decides who may see what. |
| No NAV figures in long-term memory | They go stale. The agent reads them again each time. |
| Model called through an application inference profile | Cost per app, and IAM blocks direct model calls. |

## When something fails

Errors carry a `ref`. Search for it in the log group `/aws/bedrock-agentcore/runtimes/<runtime id>-live`.

| You see | Usual cause |
| --- | --- |
| 401 from Runtime | Wrong audience or issuer, or an expired token |
| 403 from Runtime | The call did not come through Kong's VPC endpoint |
| `access_denied` | `Authorization` missing from the header allowlist, or another user's session ID |
| `internal`, log mentions MCP start | Token exchange settings, or no network path to the MCP server |
| `internal`, log says AccessDenied on Converse | `model_invoke_arns` is missing a Region the profile can route to |
| `stopped_by_guard` | The agent kept trying forbidden calls. Treat it as an incident: [SAFETY.md](docs/SAFETY.md) |
| `tools_changed` | The MCP server changed a tool. Review it, then run `make lock-tools` |
| `timeout` | A slow tool. Check the trace before raising the limit. |
| Runtime create fails on health | A required environment variable is missing or the image is not ARM64 |

## Before real users

- [ ] Fill in `governance/agent.json` and get `make gate` to pass.
- [ ] Practise the kill switch in dev and confirm the alarms reach a person.
- [ ] Add alarms for latency and throttles. Pick the metrics in the CloudWatch console under `AWS/Bedrock-AgentCore`.
- [ ] Turn on AgentCore online evaluation for a sample of live sessions.
- [ ] Narrow the agent's outbound rule in `infra/runtime.tf` to your endpoint and MCP ranges.
- [ ] Limit Kong per user instead of per IP address.
- [ ] Agree how long chats may be kept. The default is 30 days.
- [ ] Register the agent in your agent registry.
