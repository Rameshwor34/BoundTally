# Reference tracker

Reviewed on 26 December 2026. The [machine-readable inventory](../research/upstream.json) records each Git commit, selected reading, root license and SHA-256 of every executable study input. Review covered the READMEs, licenses and selected implementation or evaluation materials. This is a targeted comparison. It is not an audit of all nine codebases.

## What changed after reading each source

| Reference and snapshot | What we used | Evidence and limits |
|---|---|---|
| 1 · [Irreversibility Budget](https://github.com/mpi-dsg/irreversibility-budget/tree/1acf210fb20921206375b398b4e0ee07c988f368) · MIT | The original E3 pricing sweep, then a separate grouped-loss extension of the fleet simulator | [700 original windows and paired comparisons](EXTERNAL.md). The grouped extension changes the simulator's recovery model and refusal accounting. |
| 2 · [Progent](https://github.com/sunblaze-ucb/progent/tree/3e797539fbcd55b92459d627e29fdaef16b9089a) · MIT | Real rule interpreter with explicit per-call and stateful share predicates | [Banking and fleet adapters](../research/). Equal shares outperform our streaming policy in these experiments. No automatic policy generation or proxy deployment. |
| 3 · [CaMeL](https://github.com/google-research/camel-prompt-injection/tree/f083b6b396399d3b3c7f2ddaf613a5945eaf32d8) · Apache-2.0 | Separating tool sources from user-supplied values motivated [exact tool and argument bindings](../src/boundtally/provenance.py) | [Tests](../tests/test_plans.py) exercise identical names in different roles. BoundTally does not track every derived value or implement CaMeL's interpreter. Its README disclaims ongoing maintenance. |
| 4 · [FIDES](https://github.com/microsoft/fides/blob/669c046c4adbc56ee49c9672fdd30c54937ea062/Tutorial.ipynb) · MIT | The tutorial moves from an example to explicit labels and enforcement. Our [original notebook](../examples/finance/walkthrough.ipynb) uses synthetic payments | [CI executes every code cell](../tests/test_external.py). The notebook demonstrates field bindings, fixed-plan admission and a counterexample. Full information-flow lattices remain out of scope. |
| 5 · [AgentDojo](https://github.com/ethz-spylab/agentdojo/tree/089ed468cf3ed0322acc66b0211f26d9d90dbf60) · MIT | Original clean banking environments, task versions, reference calls and evaluators | [All 16 tasks](EXTERNAL.md). The published score covers clean compatibility only. |
| 6 · [AutoDojo](https://github.com/xhOwenMa/AutoDojo/tree/aa458794b7eb7f082e94daeac4c0f55bfc0c90cc) · MIT | Its task-specification labels stratify our saved banking results | [Counts by bucket](../results/external.json) under `strata`. Adaptive attacks were not run. Our earlier [synthetic order sensitivity study](../results/adaptive.json) is separate. |
| 7 · [ControlArena](https://github.com/UKGovernmentBEIS/control-arena/blob/d78ea86c79195e92171c87b1e8c7727673515ab1/control_arena/settings/_setting.py) · MIT | Separate usefulness and safety outcomes per case. Retain seed and trace digest so comparisons use matched proposals | [DealRoomSetting](../research/dealroom_setting.py) runs simulated tools and checks their outcomes against native DealRoom. [Reproduce the compatibility test](CONTROL_ARENA.md). |
| 8 · [Agent Governance Toolkit](https://github.com/microsoft/agent-governance-toolkit/blob/fff735d1c5ca1b9e8d6b954ff909466e76980f53/docs/conformance.md) · MIT | Link behavior contracts to [executable checks](../src/boundtally/conformance.py) and [enterprise tests](../tests/test_enterprise.py) | The six checks cover this core package only. No certification or interoperability claim. |
| 9 · [affaan-m/agentshield](https://github.com/affaan-m/agentshield/tree/b0891303bdcd6037376a94263d45cfd2ff3dfb98) · MIT | Its CLI reporting and [action](https://github.com/affaan-m/agentshield/blob/b0891303bdcd6037376a94263d45cfd2ff3dfb98/action.yml) informed [our CI entry point](../action.yml) | The other project scans configurations. This repository measures and limits cumulative loss. Use the full repository path and package name `boundtally` when installing. |
| 10 · [OWASP Top 10 for Agentic Applications 2026](https://genai.owasp.org/top-10-for-agentic-applications-2026/) | The coverage table below pairs each risk with a control, test and remaining operational gap | Scoping aid only. No certification or comprehensive coverage claim. |

Eight pinned repository roots contain MIT licenses and CaMeL contains Apache 2.0. Individual datasets, dependencies and assets can have different terms. The study fetches selected inputs with their upstream license files into an ignored local cache. No upstream source or notebook is vendored in this distribution.

## Additional comparison with AgentShield-X

The [scripted banking study](BANKING.md) uses the original [AdityaBelhekar/AgentShield](https://github.com/AdityaBelhekar/AgentShield/tree/b6be3827a19299efd944925c8f78e69a3bedf70d) harness. The comparable information-flow configuration ties. The directory result uses extra information and needs independent replication. The [policy inspector](INTEGRATIONS.md#grade-policies-in-ci) checks ten conditions in a single BoundTally policy and seventeen more when given a baseline. The affaan-m scanner covers a wider range of environment and configuration issues, so the banking results cannot establish a scanner ranking.

## What the shared pricing study measures

The [0.6.0a4 study](COVERAGE.md) compares four charging rules in the same BoundTally ledger. For the concentrated workload with one wrong source and a reserve for one error, grouping by source kept loss within budget in all 756 cases. Grouping by individual call exceeded the budget in 399 cases and admitted three more calls per order on average. These counts describe a synthetic test of the pricing model. Neither AgentShield implementation was run in that study. The [approval workflow](GOVERNANCE.md) and [CI summaries](INTEGRATIONS.md) are evaluated separately from the loss model.

## Run the checks

From the source root with Python 3.11 or newer, run `python -m pip install .` and then `boundtally conformance --json`. The command returns a count and per-check status. A missing, failed or errored suite gives a nonzero exit status. The [composite action](../action.yml) runs the same offline checks against the source revision that provides the action. It needs Python, no secrets and no package installation. In this repository, use these steps after checkout and Python setup.

```yaml
- uses: ./
- run: python -m pytest -q
```

The second command assumes the development dependencies are installed. For another repository pin `Rameshwor34/BoundTally` to a reviewed full commit SHA. The action exercises the bundled runtime. It cannot verify the caller's provider, network boundaries, deployment policy or credentials.

## OWASP coverage and gaps

The identifiers follow the [OWASP 2026 list](https://genai.owasp.org/top-10-for-agentic-applications-2026/). Names below summarize the risks. Each row is deliberately narrower than the corresponding OWASP category.

| Risk | Implemented control and evidence | What still needs separate assurance |
|---|---|---|
| ASI01 · Goal hijack | [Critical argument bindings and grants](../tests/test_kernel.py) and [scope checks](../tests/test_plans.py) | An allowed action may still serve the wrong goal. |
| ASI02 · Tool misuse | [Shared budget, rejection and capability checks](../tests/test_ledger.py) | Inventory every effect and mediate every provider path. |
| ASI03 · Identity and privilege | [Membership rotation, tenant isolation and role tests](../tests/test_enterprise.py) | Validate the customer's identity provider and revoke outstanding external tokens. |
| ASI04 · Supply chain | [Pinned controller dependencies](../deploy/controller-lock.txt) and [replay manifests](../research/upstream.json) | Pins establish identity of inputs. Release signing and dependency review remain necessary. |
| ASI05 · Code execution | [Non-root controller deployment](OPERATIONS.md) and isolated research container | The local gateway starts operator-selected programs. It is not a sandbox for arbitrary tools. |
| ASI06 · Memory poisoning | [Independent evidence and review handling](../src/boundtally/enterprise/model.py) | Check real data lineage and correlated failures. General memory integrity remains outside the controller. |
| ASI07 · Agent communication | [Delegation tests](../tests/test_kernel.py) and [gateway origin checks](../tests/test_enterprise.py) | Authenticate and encrypt the entire inter-service route in the target deployment. |
| ASI08 · Cascading failures | [Preallocated offline operations, outage and restoration tests](../tests/test_enterprise.py) | Exercise partitions, clock behavior and failover on the actual platform. |
| ASI09 · Human trust | [Mistaken-clearance study](VALIDATION.md) and [review UI checks](../site/enterprise.cjs) | Measure operator behavior, fatigue and correlated review errors. |
| ASI10 · Rogue behavior | [Suspension, audit and reconciliation](ENTERPRISE.md) | Enforce provider-side kill switches and protect the external checkpoint store. |

## Adoption boundaries

Use a fixed plan for dependent steps with trusted, complete prices. Use the batch selector for independent, interchangeable jobs with the same price ratio. Set [the wrong-group limit](DEMAND.md) to match the enforcing ledger. The planner returns indices only. Always submit those jobs to the actual enforcement path. Neither core utility grants an offline budget. Enterprise gateways continue to require an explicit central allocation before a disconnect.

For stronger evidence, freeze an unseen workload and price model before running it, compare equivalent online or batch access, vary correlation and class counts, and evaluate with independent reviewers. The [measured results](EXTERNAL.md) include the losing comparisons and the cases where our assumptions fail.
