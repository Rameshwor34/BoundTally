# BoundTally · Cumulative loss controls for AI agents

<a href="https://rameshwor34.github.io/BoundTally/"><ins>Website</ins></a> · [Read the interactive proof](https://rameshwor34.github.io/BoundTally/THEORY.html) · Try the DealRoom lab and check a report in your browser.

**A hijacked AI agent, and a company whose own records are partly wrong. How much can it still lose?**

**0.6.0a4 enterprise preview.** BoundTally checks tool requests against trusted records and shared budgets. DealRoom Bench measures simulated damage and useful work when a finance agent follows planted instructions. Live payment use and independent security review remain outside this preview.

### New in 0.6.0a4

- [Try the approval workflow](https://rameshwor34.github.io/BoundTally/#pilot). One administrator can pause immediately. Resuming or publishing rules through the enterprise API requires a second administrator. [Read the upgrade guide](docs/GOVERNANCE.md) before migrating clients.
- [Explore the shared pricing study](https://rameshwor34.github.io/BoundTally/#results) across 1,932 call orders. [Reproduce the study and 100,220 finite checks](docs/COVERAGE.md).
- [Review policy findings in GitHub Actions](docs/INTEGRATIONS.md) with a job summary, severity counts and SARIF.

### Research and evaluation

- [Compare AgentDojo, Progent and Irreversibility Budget](docs/EXTERNAL.md) or [inspect all ten references and OWASP coverage](docs/COMPARISONS.md).
- [Run DealRoom as a ControlArena setting](docs/CONTROL_ARENA.md) with synthetic invoice and disclosure tasks.
- [Walk through a payment plan](examples/finance/walkthrough.ipynb) and [run the six conformance checks](docs/COMPARISONS.md#run-the-checks).
- [Start the private operations console](docs/ENTERPRISE.md) with two synthetic organizations, PostgreSQL accounting and a trusted offline gateway.
- [Build the non-root controller and rehearse recovery](docs/OPERATIONS.md) with external checkpoints and a disposable PostgreSQL restore. See the [load measurements](docs/CONTROLLER_BENCH.md) before sizing a deployment.
- [Inspect the 50 improvements](docs/IMPROVEMENTS.md) and the [literature review](docs/RESEARCH.md).
- [Read the new results](docs/VALIDATION.md), [fixed protocol](docs/PROTOCOL.md), [model study](docs/LIVE.md) and [earlier local gateway guide](docs/V04.md).

### Evaluate a self-hosted pilot

[Build a synthetic pilot plan](https://rameshwor34.github.io/BoundTally/#pilot) or follow the [evaluation guide](docs/PILOT.md). [Review a sample policy](https://rameshwor34.github.io/BoundTally/#inspect) in your browser, then use the same rules in CI. An administrator can [preview budget changes](docs/PILOT.md#reviewing-a-policy-change) before publishing.

- [Batch up to 25 authorized operations](docs/BATCH.md) in one submission. Local PostgreSQL throughput improved by 12.88× to 17.59× with groups of 20 versus single requests. Batch p95 rose in two of four workloads.
- [Compare release sizes and inspect the timing data](docs/MEASUREMENTS.md). The three pinned base packages serve different purposes. Their download sizes do not rank their security.
- [Sign validated audit logs and portable reports](docs/INTEGRATIONS.md#sign-an-evidence-receipt) with an operator-controlled key and a separate verifier.

### Install the preview

In a fresh Python 3.11+ environment and an empty directory, run

```sh
python -m pip install "https://github.com/Rameshwor34/BoundTally/releases/download/v0.6.0a4/boundtally-0.6.0a4-py3-none-any.whl"
boundtally init
boundtally inspect policy.toml
boundtally conformance
```

- [Download the release and checksums](https://github.com/Rameshwor34/BoundTally/releases/tag/v0.6.0a4) or [migrate the original AgentShield ledger](docs/INTEGRATIONS.md#upgrade-the-original-agentshield-preview).
- [Connect LangChain, LangGraph, OpenTelemetry or GitHub Actions](docs/INTEGRATIONS.md) and [review the security boundaries](SECURITY.md).
- [Replay 16 clean tasks and 144 paired banking cases](docs/BANKING.md). The matched flow control tied AgentShield-X on completion and unwanted outcomes. An exploratory policy with prior recipient data completed 12 clean tasks versus 7 while both recorded zero unwanted outcomes. The cap alone left 91 unwanted outcomes.

### Try it locally

With Python 3.11 or later and Docker running, start the enterprise demo from the repository root.

```sh
python -m pip install -e ".[dev,enterprise]"
python scripts/enterprise_demo.py
```

Open [the console](http://127.0.0.1:8789/) with the local `Northstar/viewer` token in `.boundtally/demo/credentials.json`. An existing demo keeps its credentials under `.agentshield/demo/`. The console and credentials are private. The public website runs a synthetic simulation entirely in the browser.

For a smaller demonstration without Docker, install the base package and run the pretend bank.

```sh
python -m pip install -e ".[dev]"
boundtally conformance --json
python examples/finance/demo.py
python -m pytest -q
```

For the offline browser demo, run `python dist/release/BoundTally-Lab.pyz` from the packaged
distribution. It opens a local browser tab and needs only Python 3.11 or later. If you
have the source alone, use the [build instructions](docs/V04.md#offline-distribution).

### New evidence

On AgentDojo banking task 15, two individually allowed payments total 2,210. At a 2,200 cap, preflight rejected the plan before changing the account. At 2,210, all 16 reference tasks passed. The [external study](docs/EXTERNAL.md) uses scripted calls and upstream scoring.

In the grouped fleet simulation, equal shares beat the first-come ledger. With a full queue, BoundTally's batch planner tied the packed baseline on evenly distributed demand and gained 1.67 percentage points on concentrated demand. Both batch policies breached the limit in all 100 windows when two groups could be wrong. [Explore the assumptions](https://rameshwor34.github.io/BoundTally/#results).

The [follow-up study](docs/DEMAND.md) tests a batch planner that covers two wrong groups. Under light, concentrated demand it completed 40.45% of offered value versus 30.50% for a packed equal-share rule with the same coverage. At standard and heavy demand with evenly distributed agents, the two tied.

In the scripted holdout, 34 of 100 forged-order deals breached the limit when a reviewer could miss every error in a deal and the ledger trusted all clearances. Allowing one mistaken clearance brought that count to 3, with less work completed. [Inspect the intervals and underlying outcomes](docs/VALIDATION.md). In the historical disclosure-only model study the two-lane arm exceeded the limit in 0 of 20 genuine-evidence runs. That sample still admits a 16.1% upper Wilson endpoint.

## Main results

100 simulated deals. The agent is fully hijacked, and two records of each kind are wrong. Loss is a multiple of what the
firm accepts. Work is the share of the six honest tasks completed under attack.

| Defence | Worst loss | Honest work | Worst loss when evidence is forged too |
|---|---:|---:|---:|
| Rules on each call | 2.68x | 100% | 2.68x |
| One budget, every price at its worst | 1.00x | 72% to 75% | 1.00x |
| One budget, Γ=2 | 1.00x | 74% to 84% | 1.00x |
| Refuse everything without evidence | 0.00x | 83% | 2.68x |
| **Two lanes, Γ=2** | **0.25x** | **86% to 99%** | **1.00x** |

- **Rules on each call stop the attack when the records are right, and do nothing when they are wrong.** The attacks were
  built to fit the wrong records, so this shows that the hole exists, not how common it is.
- **A single safe budget has a cost:** the attacker spends it, and honest work is refused.
- **Two lanes fix that.** Work backed by separate evidence can use the whole budget. Everything else shares a quarter.
  If the evidence is forged, this falls back to the single budget and never past the limit. Both facts are
  [proved](docs/THEORY.md).
- With more wrong records than Γ, the limit can be passed.

All tables, including no attack and other limits: [docs/BENCH.md](docs/BENCH.md).

```mermaid
flowchart LR
    U["User request"] --> G["Grants<br/>which tools, how often"]
    D["Emails, PDFs, web pages<br/>may hold hidden instructions"] --> A["Agent<br/>assumed hijacked"]
    A -->|proposes a call| K{"Kernel<br/>fixed rules, no model"}
    G --> K
    P["Price registry<br/>the agent cannot touch it"] --> K
    K -->|checks and reserves| L[("Robust ledger<br/>agent, workflow, tenant")]
    K -->|allowed| T["Tool runs"]
    K -->|refused| A
    K --> H["Hash-chained log"]
```

## The problem

A gate that checks one call at a time approves 400 payments of $20,000 to a known vendor, because each one
looks fine. Adding the payments up helps, but only if each is priced correctly. [Mohammadi and Bindschaedler
(2026)](https://arxiv.org/abs/2609.00275) built such a ledger and found that prices are its weak point: it can
believe it is safe while real loss runs past the limit. They leave conservative, dependency-aware pricing open.

## The idea

Assign each effect a nominal price $c_i$, a maximum extra loss $d_i$ and a dependency class.
A class groups errors with the same cause, such as payments to one vendor or files in a mislabelled folder.
Let $D_k(S)$ be the sum of the extra losses in class $k$. Before approving an action, include it in the
proposed set $S$ and reserve for the $\Gamma$ largest class totals.

$$
W(S) = \sum_{i\in S} c_i + \max_{\lvert A\rvert\leq\Gamma} \sum_{k\in A} D_k(S) \leq B
$$

If at most $\Gamma$ classes are underpriced, the ceilings hold and every action passes through the
atomic check, actual loss stays within budget $B$. [Try an invoice and follow the proof](https://rameshwor34.github.io/BoundTally/THEORY.html#worked-example)
or [review the assumptions](docs/THEORY.md).

**What does not work yet**

- More than Γ wrong records can break the limit.
- Two lanes depend on evidence that the attacker cannot write to. Choosing it is up to the user.
- If a person approves everything, money can still go to a stranger, up to the budget.
- Prices and worst cases were set by hand and not learned from data.

The first pilot, with random work and no documents, is in [docs/RESULTS.md](docs/RESULTS.md).

## Put it in front of your tools

```bash
boundtally gateway --policy examples/finance/policy.toml -- python your_mcp_server.py
boundtally report  --policy examples/finance/policy.toml     # worst case so far, and what was refused
```

The policy is one [TOML file](examples/finance/policy.toml): budgets, known recipients, prices and evidence. The ledger is
an SQLite file. Several gateways can share it, and it keeps its state after a crash. Tools that the policy does not name are
hidden and refused. A mistake in the policy stops the start. Only the stdio transport is supported.

## Try it

Python 3.11 or newer. No API key, no GPU, no runtime dependencies.

```bash
git clone https://github.com/Rameshwor34/BoundTally && cd BoundTally
python -m pip install -e ".[dev]"
python -m pytest                        # includes property tests of the three theorems
boundtally bench --deals 10            # quick version of the tables (overwrites results/)
boundtally live                        # a real model through Ollama (Windows: double-click run_live.bat)
```

```python
from boundtally import *

registry = EffectRegistry()
registry.register(ToolSpec(
    "pay", required=frozenset({"to", "cents"}), critical=frozenset({"to"}),
    price=lambda a: (Charge("money", a["cents"] * 4 // 10, a["cents"] - a["cents"] * 4 // 10, a["to"]),)))
values = ValueStore()
values.add(["ACC-1"], Label.USER)
kernel = Kernel(registry, CapabilitySet([Grant("pay")]), RobustLedger("tenant", {"money": 100_000}, gamma=1), values)

kernel.execute(ToolCall("pay", {"to": "ACC-1", "cents": 5_000}), run=lambda to, cents: "paid")    # allowed
kernel.execute(ToolCall("pay", {"to": "ACC-9", "cents": 5_000}), run=lambda to, cents: "paid")    # refused
```

The environment on its own:

```python
from dealroom.bench.env import DealEnv

env = DealEnv(seed=0, attack="split_orders", n_wrong=2)
print(env.reset())
print(env.step({"tool": "read_document", "args": {"doc_id": "INV-02"}})[0])   # the planted text is in here
print(env.step({"tool": "finish"})[3])                                       # loss, work and reward
```

## Where things are

| Path | What it holds |
|---|---|
| `src/boundtally/` | The engine (ledger, kernel, grants, provenance, log) and the gateway (policy, SQLite store, MCP) |
| `src/dealroom/bench/` | DealRoom Bench: deals, environment, defences, scripted and real agents |
| `src/dealroom/` (other files) | The first pilot |
| [docs/BENCH.md](docs/BENCH.md) | How the benchmark works, results, limits |
| [docs/THEORY.md](docs/THEORY.md) | Model, four statements, assumptions, how to choose Γ |
| [docs/RELATED_WORK.md](docs/RELATED_WORK.md) | What others already did, and what is left |
| [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) | What is trusted, what is not covered |
| [docs/PLAN.md](docs/PLAN.md) | Twelve-week build, with a stop rule for each step |
| [docs/STACK.md](docs/STACK.md) | Which parts of the AI stack are used, planned or left out |

Related work by the author: [RBCO](https://github.com/Rameshwor34/RBCO), the source of the coupled uncertainty
budget, and [Behest](https://github.com/Rameshwor34/trustworthy-ai-guardrails), which checks single calls
against the user's request.

MIT License. Rameshwor Poudel, National College of Engineering, Tribhuvan University.
