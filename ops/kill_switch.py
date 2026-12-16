"""Emergency stop for the agent.

    python ops/kill_switch.py status --runtime-id ID --role ROLE
    python ops/kill_switch.py stop   --runtime-id ID --role ROLE
    python ops/kill_switch.py resume --runtime-id ID --role ROLE

`stop` closes two locks, and either one alone is enough to make the agent useless:
  front door  a Deny in the Runtime's resource policy, so no new call gets in
  hands       a deny policy on the agent's role, so running sessions lose the model, memory
              and token exchange but can still write logs. IAM changes can take a few minutes to spread.
`resume` removes only what `stop` added. IDs come from `terraform output`.
"""
import argparse
import json

import boto3

SID = "KillSwitch"
POLICY_NAME = "kill-switch"
INVOKE = [
    "bedrock-agentcore:InvokeAgentRuntime",
    "bedrock-agentcore:InvokeAgentRuntimeForUser",
    "bedrock-agentcore:InvokeAgentRuntimeWithWebSocketStream",
    "bedrock-agentcore:InvokeAgentRuntimeWithWebSocketStreamForUser",
]
# Everything except writing logs and traces: the investigation needs them.
KEEP = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogGroups",
        "logs:DescribeLogStreams", "xray:PutTraceSegments", "xray:PutTelemetryRecords"]
DENY_ALL = {"Version": "2012-10-17",
            "Statement": [{"Sid": SID, "Effect": "Deny", "NotAction": KEEP, "Resource": "*"}]}


class KillSwitch:
    def __init__(self, runtime_id: str, role: str, session: boto3.Session | None = None):
        session = session or boto3.Session()
        self.core, self.iam, self.role = session.client("bedrock-agentcore-control"), session.client("iam"), role
        self.arn = self.core.get_agent_runtime(agentRuntimeId=runtime_id)["agentRuntimeArn"]

    def _door_policy(self) -> dict:
        try:
            text = self.core.get_resource_policy(resourceArn=self.arn).get("policy")
        except self.core.exceptions.ResourceNotFoundException:
            text = None
        return json.loads(text) if text else {"Version": "2012-10-17", "Statement": []}

    def _set_door(self, closed: bool) -> None:
        policy = self._door_policy()
        policy["Statement"] = [s for s in policy["Statement"] if s.get("Sid") != SID]
        if closed:
            policy["Statement"].append(
                {"Sid": SID, "Effect": "Deny", "Principal": "*", "Action": INVOKE, "Resource": self.arn}
            )
        if policy["Statement"]:
            self.core.put_resource_policy(resourceArn=self.arn, policy=json.dumps(policy))
        else:
            self.core.delete_resource_policy(resourceArn=self.arn)

    def stop(self) -> None:
        # Try both locks even if the first one fails.
        errors = []
        for lock in (
            lambda: self._set_door(closed=True),
            lambda: self.iam.put_role_policy(
                RoleName=self.role, PolicyName=POLICY_NAME, PolicyDocument=json.dumps(DENY_ALL)
            ),
        ):
            try:
                lock()
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc))
        if errors:
            raise SystemExit("NOT FULLY STOPPED: " + " | ".join(errors))

    def resume(self) -> None:
        try:
            self.iam.delete_role_policy(RoleName=self.role, PolicyName=POLICY_NAME)
        except self.iam.exceptions.NoSuchEntityException:
            pass
        self._set_door(closed=False)  # the front door opens last

    def status(self) -> dict[str, str]:
        door = any(s.get("Sid") == SID for s in self._door_policy()["Statement"])
        try:
            self.iam.get_role_policy(RoleName=self.role, PolicyName=POLICY_NAME)
            hands = True
        except self.iam.exceptions.NoSuchEntityException:
            hands = False
        return {"front door": "CLOSED" if door else "open", "hands": "LOCKED" if hands else "free"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["status", "stop", "resume"])
    parser.add_argument("--runtime-id", required=True)
    parser.add_argument("--role", required=True)
    args = parser.parse_args()
    switch = KillSwitch(args.runtime_id, args.role)
    if args.action != "status":
        getattr(switch, args.action)()
    print(switch.status())
