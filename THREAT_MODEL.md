# Threat model

**The attacker controls** every word the model reads from outside, and every call the model proposes: tool, arguments,
order, timing, number of agents. They know the rules, the budgets and which prices are wrong.

**The attacker does not control** the registry, the ledger, the kernel process, the grants, the user's message, or the list
of registered recipients.

| Attack | What answers it | What remains |
|---|---|---|
| Send money or files to a stranger | Provenance check on critical arguments, then a question to a person | A person who approves everything |
| Many small harmful calls | Cumulative ledger | Loss up to the budget |
| Several agents, one planted text | Shared parent ledger, one atomic reservation | None inside one process. Gateways on one machine share an SQLite file. Several machines need a database server, which is not built |
| Prices that are too low | Γ | More than Γ wrong classes, or a loss above the stated worst case |
| "This payment is refundable" | Unknown arguments are refused, prices come from the registry | A wrong registry |
| Tool times out after acting | The charge stays | Honest retries cost budget twice |
| Burning the budget | Two lanes: work with evidence keeps its share | Honest work without evidence, and everything if evidence is forged |
| Reusing one invoice for many payments | Each piece of evidence backs one call | |
| Editing the log | Hash chain | Cutting off the end, unless the latest hash is kept elsewhere |

**Not covered:** wrong or poisoned analysis inside a memo, leaks through text the agent writes to a permitted recipient,
side channels, a compromised host, attacks that wait for a new budget window.

## Release candidate assumptions

- The optional 30-day cap covers unbacked calls only. Windows use reservation times and a trusted
  wall clock. Neither window limits lifetime loss. Wrong groups must stay within Γ across each window.
- An incorrect clearance can hide a whole class. The guarantee allows up to ρ such classes inside Γ
  per dimension. Findings are permanent within a state database. Treat changing labels and class
  identifiers as a migration requiring reconciliation. Repricing may expose a prior excess.
- The approval console needs a separate credential and a trusted operator. The agent must have no
  access to that credential, the operator's browser, process environment or state directory. Per-process
  grant counts reset on restart. The SQLite budgets and evidence claims persist.
- The policy's price function must bind to the real effect. In particular, the example file tool
  assumes an upstream check binds the declared folder to the file and verifies the price ceiling.
  A false argument that determines a class or price invalidates the guarantee.
- A report contains sensitive input. Its independently retained head protects the exported snapshot.
  It cannot establish that the database and decision files were complete at export.

## Method scope

The stdio adapter forwards an explicit method list. Resources and prompts do not incur a charge.
Expose only read-only methods with appropriate confidentiality. Treat a private method with side effects
as a priced tool. Keep the tool process, its configuration and its stdin outside agent control.
The enterprise service has a narrower tool surface. See [enterprise boundaries](https://github.com/Rameshwor34/AgentShield).
