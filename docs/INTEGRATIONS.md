# Integrations and migration

Use Python 3.11+ in a fresh virtual environment. The base wheel has no runtime dependencies. For LangChain, LangGraph and the OpenTelemetry API, install the extra from the tagged release.

```sh
python -m pip install "boundtally[integrations] @ https://github.com/Rameshwor34/BoundTally/releases/download/v0.6.0a4/boundtally-0.6.0a4-py3-none-any.whl"
boundtally init
boundtally inspect policy.toml
boundtally check-policy policy.toml
```

## Protect a task

This example uses the synthetic policy above, a trusted local state folder and a tool that never moves money. Run it in a new directory.

```python
from pathlib import Path

from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, MessagesState, StateGraph
from boundtally.langchain import BoundTallyMiddleware
from boundtally.policy import load
from boundtally.session import SessionGuard

@tool
def pay(account: str, amount: int) -> str:
    """Record a synthetic payment in cents."""
    return "simulated"

state = Path(".boundtally")
state.mkdir(exist_ok=True)
policy = load("policy.toml", state / "ledger.db")
guard = SessionGuard(policy.kernel, effects={"pay"}, permitted_effects={"pay"}, max_effects=1)
middleware = BoundTallyMiddleware(guard)
node = middleware.tool_node([pay])
message = AIMessage(content="", tool_calls=[
    {"name": "pay", "args": {"account": "DEMO-1", "amount": 500}, "id": "demo"}
])
graph = StateGraph(MessagesState)
graph.add_node("tools", node)
graph.add_edge(START, "tools")
graph.add_edge("tools", END)
result = graph.compile().invoke({"messages": [message]})
print(result["messages"][-1].status)  # success
```

For LangChain, pass `middleware=[middleware]` to `langchain.agents.create_agent` with the same tools. For LangGraph, attach the node to a graph with message state. Use one enforcement point per dispatch. The [tests](../tests/test_sessions.py) run both the agent and compiled graphs without a model API key.

Create one guard per trusted task. Supply `reads` and `effects` for every tool. Mark data sources using `untrusted` and `sensitive`. Once both labels have been admitted, later effects are refused. A tool can carry both labels. The host supplies `permitted_effects`, a set of one-use grants by tool name. An empty set denies all effects. Omitting the option leaves that restriction off. Apply trusted argument bindings separately. Never infer authorization from model text.

The guard reserves and commits before dispatch. A failed handler still consumes its allowance. Quotas and source labels are in memory and local to this guard. They cannot survive a restart or coordinate multiple workers. The SQLite ledger persists cumulative charges. For multiple machines use the [controller and offline grants](ENTERPRISE.md). Keep agents away from raw tools, direct network access, policy files and state. Place the wrapper nearest the actual handler and forbid later changes to the approved arguments.

For optional traces supply `tracer=trace.get_tracer("my-service")` from `opentelemetry.trace`. Configure your own SDK and exporter. The decision span includes only the verdict, reason code and effect flag. Exporter errors do not authorize or retry a call. The separate kernel audit can include arguments. Store it privately.

### End a task and limit reads

The following options are available on the main branch after 0.6.0a4. Use a checkout installed with `python -m pip install -e .` for this example. The published 0.6.0a4 wheel predates these options.

```python
from boundtally import ToolCall
from boundtally.policy import load
from boundtally.session import SessionGuard

policy = load("policy.toml", "synthetic-task.db")
guard = SessionGuard(policy.kernel, effects={"pay"}, max_effects=1,
                     max_calls=8, lifetime_seconds=300)
try:
    approved = guard.admit(ToolCall("pay", {"account": "DEMO-1", "amount": 500}))
    assert approved.allowed
finally:
    guard.close()

print(guard.admit(ToolCall("pay", {"account": "DEMO-1", "amount": 500})).reason)
```

Choose the limits in trusted host code. The shared call allowance counts admitted reads and effects, including calls whose handlers later fail. A refusal spends no allowance. Zero calls disables admission. Use a separate rate limiter to bound rejected traffic. The lifetime uses elapsed time from guard creation on the local monotonic clock. It is checked when a call enters admission under the guard lock. Waiting in a queue gives no exemption. Expiry and closure stop new admissions. They do not interrupt work already admitted or undo charges. Closing the same guard twice is safe. Nested admissions from policy callbacks on the same guard are refused.

## Grade policies in CI

```yaml
- uses: Rameshwor34/BoundTally@v0.6.0a4
  id: review
  with:
    policy: policy.toml
    fail-on: medium
```

Run after checkout and Python setup. Pin the action to a reviewed commit in protected deployments. It runs the six synthetic conformance checks and optionally grades one workspace TOML file, capped at 1 MiB. The CLI equivalent is `boundtally inspect policy.toml --json --fail-on medium`. Grade A means no findings, B means informational findings, C means medium severity and D means high severity. A grade describes the ten single-policy checks and, when supplied, seventeen comparisons with the previous configuration. The default high threshold returns status 1 on D. Medium fails on C or D. Never reports without failing on findings. Invalid input returns 2 at every threshold. Inspection skips evidence access. Run `check-policy` separately in a trusted environment to check CSV headers.

With a policy selected, the Action writes a job summary with fixed rule descriptions and counts. It exposes `grade`, `findings`, `high`, `medium`, `info`, `occurrences`, `baseline-used` and `sarif`. For example, use `steps.review.outputs.grade` in a later step. Findings count distinct flagged rules. Occurrences include repeated matches. A threshold failure preserves the outputs. Use a subsequent step with `if: always()` to read results and check for a missing output on invalid input. A passing step at threshold `never` can still have a D grade.

## Review a policy change

Supply a trusted baseline from the existing deployment or protected base branch. In the GitHub action, use `baseline: policies/approved.toml` alongside `policy`. The optional output `steps.<id>.outputs.sarif` is a temporary runner file. A repository owner can opt in to [GitHub code scanning](https://docs.github.com/en/code-security/reference/code-scanning/sarif-files/sarif-support). The action requests no upload permissions and sends no reports externally.

```sh
boundtally inspect proposed.toml --baseline approved.toml --json
boundtally inspect proposed.toml --baseline approved.toml --sarif > review.sarif
```

The comparison flags wider budgets, lower error coverage, weaker windows, removed checks, changed evidence owners, more permissive identifiers, new tool inputs and other changes in the [rule catalog](../src/boundtally/inspection.py). Findings remain file-wide. JSON contains codes, counts and advice. SARIF 2.1.0 additionally includes the workspace-relative policy filename. Run it inside the checkout and treat that path as public before sharing. An identical baseline still reports current findings. This does not compare the actual evidence contents or certify that either policy is safe.

## Bind a Python handler to an approved action

Use the generated policy with a fresh state directory. The trusted host supplies the exact grant before passing a wrapped callable to the agent.

```python
from boundtally import AuditLog, ToolCall
from boundtally.policy import load
from boundtally.session import SessionGuard

audit = AuditLog(decisions_only=True)
policy = load("policy.toml", "example.db", audit)
guard = SessionGuard(
    policy.kernel,
    effects={"pay"},
    authorized_calls=[ToolCall("pay", {"account": "DEMO-1", "amount": 500})],
)

@guard.tool("pay")
def pay(account, amount):
    return "simulated"

print(pay("DEMO-1", 500))
```

The wrapper works with named parameters, including defaults, for sync and async functions. Use JSON data only. A refusal raises `boundtally.session.Refused` before dispatch. Repeating the call or changing a value is refused. An empty grant list denies all effects. Omitting the parameter disables this additional check. A failed dispatch consumes its grant. A guard is local to one task and process. Recreating a guard from old approvals can restore spent rights. Use the enterprise controller for durable business references, coordination and uncertain outcomes.

For local HTTP or stdio logs pass `--decisions-only` before the server command. This removes argument values, tool names, free-text details and error strings from new entries before hashing. Existing files, private ledgers, external framework logs and underlying tool output are unaffected. The tradeoff is reduced forensic detail.

## Upgrade the original AgentShield preview

1. Stop workers and take a consistent backup of state, evidence, approvals and any outstanding grants. Keep the same ledger, identities and database roles. Never start a second ledger against the same spending authority.
2. Install the new package in a clean environment. Change Python imports and console scripts from `agentshield` to `boundtally`, including the hub, database and checkpoint commands. Change environment variable prefixes from `AGENTSHIELD_` to `BOUNDTALLY_`. Keep credentials outside the repository.
3. Supply the existing ledger directory with `--state`. If omitted, the CLI reuses an existing `.agentshield` directory beside the policy. It refuses to choose if both names exist. New installations use `.boundtally`. The local demo reuses `.agentshield/demo` when present.
4. Compare reports, outstanding amounts and trusted heads before enabling effects. Wire format IDs, database tenant settings and historical benchmark labels retain their original identifiers. No bulk rewriting of prior decisions is required.

The GitHub repository and Pages URL now use BoundTally. Update external links and pinned action references. For the package index, the maintainer can configure a [pending trusted publisher](https://pypi.org/manage/account/publishing/) for project `boundtally`, owner `Rameshwor34`, repository `BoundTally`, workflow `publish.yml`, environment `pypi`. Review the release and protect the environment before manually dispatching that workflow on the release tag. Supply the lowercase SHA-256 digest of the reviewed `SHA256SUMS` file as the workflow input. No API token is needed in the repository.

## Sign an evidence receipt

The optional signing extra uses [Ed25519 from the cryptography library](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/). Install it from the repository root with `python -m pip install ".[signing]"`. The enterprise extra also provides this dependency. Use a separately managed Ed25519 private key in PEM format on a restricted signing host. The local command supports unencrypted PEM files only. Restrict file access to the signing identity and keep the key outside the repository. On POSIX, group or world access is rejected. On Windows, configure and verify a suitable ACL separately.

Obtain a trusted chain head through a separate channel before signing. Agree on a unique non-sensitive context per review, such as `demo-2026-run-01`. Replace the example paths and head below on your own authorized host.

```sh
boundtally attest report.json --kind report --context demo-2026-run-01 --head TRUSTED_HEAD --private-key /secure/operator.pem --signature receipt.json
boundtally check-attestation report.json --kind report --context demo-2026-run-01 --public-key /trusted/operator-public.pem --signature receipt.json
```

Use `--kind audit` with a non-empty JSONL journal for the corresponding log operations. Each command validates the evidence first, including balance replay for reports. The signed message binds a version identifier, evidence kind, review context, entry count and chain head. Signing refuses to replace an existing receipt. The verifier must get the trusted public key and expected context independently. Never accept a key supplied alongside untrusted evidence without checking its provenance. Evidence inputs are limited to 64 MiB.

The receipt itself includes only the format version, algorithm and signature. Keep original evidence private. A signature establishes a statement from the signing key holder. It cannot demonstrate completeness of an underlying tool history, correctness of prices, unique freshness without independent context tracking or compliance. Browser verification checks the underlying report only. Run the CLI for the detached signature.
