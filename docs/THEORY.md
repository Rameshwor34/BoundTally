# How BoundTally limits cumulative loss

**The decision is whether the next action fits alongside everything already approved.** A cost error can affect many payments to the same vendor. BoundTally groups those payments before calculating how much extra loss to reserve for.

The four results below cover containment, excess loss when more groups are wrong than expected, the capacity available for work backed by evidence, and the effect of human review. The first three assume fixed limits and no review findings. Each charge keeps the price and class assigned at admission. The fourth explains what changes when records are checked.

## The model

Consider one loss dimension, such as cents or disclosed records, in one accounting window. Let $B \ge 0$ be its budget. For an action with one charge $i$ in this dimension, define four quantities.

- $c_i \ge 0$ is its nominal charge.
- $d_i \ge 0$ is an upper bound on loss **in addition** to that charge.
- $k(i)$ is its dependency class, the group of actions that share a source of pricing error.
- $L_i \ge 0$ is its actual loss, which may be unknown at admission.

A trusted component assigns the first three quantities. Charges in one class can have different nominal amounts and deviations. If an action has several charges in this dimension, give each its own index and allocate the loss across them so their sum covers the action's loss. Reserve all of them together.

Let $\mathcal K$ be the finite set of reachable classes. Include in $U \subseteq \mathcal K$ every class whose nominal charges may understate loss at any point in the window. The model assumes

$$
L_i \le
\begin{cases}
c_i + d_i & k(i) \in U, \\
c_i & k(i) \notin U.
\end{cases}
$$

The ledger does not need to know which classes are in $U$. It uses a nonnegative integer $\Gamma$ for the number of wrong classes to cover. Two different classes that are wrong in succession count as two if both sets of charges remain in the window.

### From individual charges to a reservation

Let $S$ contain the indices of all charges covered by the window, including outstanding reservations. Repeated actions with the same price still count separately. Write $N(S)$ for total nominal charges, $L(S)$ for total allocated loss and $D_k(S)$ for the sum of the deviation bounds in class $k$.

$$
N(S) = \sum_{i \in S} c_i
$$

$$
L(S) = \sum_{i \in S} L_i
$$

$$
D_k(S) = \sum_{i \in S\,:\,k(i)=k} d_i
$$

For any set of classes $Q$, let $T_j(Q;S)$ be the sum of its $j$ largest class totals. Take all available totals if fewer than $j$ exist, and set $T_0(Q;S)=0$. Equivalently,

$$
T_j(Q;S) =
\max_{\substack{A \subseteq Q \\ |A| \le j}}
\sum_{k \in A} D_k(S).
$$

The **exposure** of $S$ is

$$
W(S) = N(S) + T_\Gamma(\mathcal K;S).
$$

The budget check admits a new action only when the updated exposure fits. For one new charge $i$, this means

$$
W(S \cup \{i\}) \le B
$$

This is a grouped version of the budgeted uncertainty model in Bertsimas and Sim, *The Price of Robustness* (2004). Here the ledger recalculates the bound before each admission. The implementation uses integer units. With $\Gamma=0$ it charges nominal prices. With $\Gamma$ at least the number of classes, it charges every action at its full ceiling.

### Worked example

Suppose $B=1{,}000$, $\Gamma=2$ and the nominal total is $620$. Three vendors have possible extra losses of $180$, $120$ and $40$. The first vendor's total could come from two invoices with deviations of $100$ and $80$. They share one risk, so both deviations count when that vendor is wrong.

$$
W(S) = 620 + 180 + 120 = 920.
$$

A new invoice for the first vendor has a nominal charge of $50$ and a possible extra loss of $50$. Recalculate both the nominal total and that vendor's deviation.

$$
670 + 230 + 120 = 1{,}020 > B.
$$

The invoice is refused. The ledger still has $80$ of headroom.

## Theorem 1. Loss stays within budget

Starting from an empty ledger, suppose $|U| \le \Gamma$ and every action passes an atomic check and reservation before it can take effect. At every admission step,

$$
L(S) \le W(S) \le B.
$$

This holds even when the agent knows $U$, chooses later actions in response to earlier decisions or runs many concurrent requests.

**Proof.** The empty ledger has exposure zero. Each successful reservation preserves the budget inequality. A refusal leaves the previous charges intact. Removing a charge for an action that certainly did not occur can only lower exposure. Atomic reservation means concurrent updates have a single order for this argument.

Adding the individual loss bounds gives

$$
L(S) \le N(S) + \sum_{k \in U} D_k(S).
$$

Since $U$ is one of the sets allowed in the definition of $T_\Gamma$, its sum cannot exceed that maximum. The admission invariant gives the final inequality.

### What the guarantee assumes

- **Coverage.** Every effect must pass through the same applicable ledgers. For several dimensions or parent budgets, check and reserve all affected balances together. Keep uncertain outcomes charged until non-execution is established.
- **Valid ceilings.** A loss above $c_i+d_i$ falls outside the model. A nominal estimate alone cannot justify a ceiling.
- **Correct grouping.** If a single cause affects three separately modeled classes, it counts as three wrong classes. Grouping them together requires accumulating all three deviations.
- **A defined window.** The guarantee concerns the charges covered by that window. A rolling window based on reservation times can differ from a window based on settlement times. Across $n$ disjoint windows with a fresh budget each time, total loss can reach $nB$.

### Choosing the number of errors to cover

The theorem requires no probability model. To estimate how often its premise might fail, suppose all $K=|\mathcal K|$ reachable classes are independently wrong with probabilities at most $q$. Then

$$
\Pr(|U|>\Gamma) \le \Pr(X>\Gamma),
$$

$$
X \sim \operatorname{Binomial}(K,q).
$$

One way to see this is to draw one independent uniform value per class. Counting values below each class's error probability gives the original error count. Raising every threshold to $q$ can only increase that count.

Count every class the agent can reach, including those it never used. Choosing the set after seeing the agent's actions can bias the estimate. Correlated errors require a justified grouping or a different probability model. Exceeding $\Gamma$ removes the guarantee without necessarily causing a breach.

## Theorem 2. Excess loss when more classes are wrong

Keep the admission rule and assumptions of Theorem 1 except that now $m=|U|>\Gamma$. Sort the **wrong classes only** so that their deviations satisfy $D_{u_1}(S) \ge \cdots \ge D_{u_m}(S)$. Then

$$
L(S) \le B + \sum_{j=\Gamma+1}^{m}D_{u_j}(S).
$$

**Proof.** In the loss bound from Theorem 1, separate the first $\Gamma$ wrong classes from the rest. The first group contributes at most $T_\Gamma(\mathcal K;S)$, since the ledger takes the largest totals across all classes. The nominal charges and that allowance fit within $B$. The remaining terms give the stated excess.

### When the bound can be reached

Consider an idealized payment model with no rounding. The nominal charge is a fraction $r$ of the payment amount, where $0 \le r \le 1$. The ceiling is the full amount. Suppose equal amounts $a>0$ go to each of $m$ wrong classes, every payment loses its full amount, and there are no other charges. Then

$$
W(S) = a\bigl(rm+(1-r)\Gamma\bigr),
$$

$$
L(S) = ma.
$$

If the exposure exactly fills a positive budget, the ratio is

$$
\frac{L(S)}{B} =
\frac{m}{rm+(1-r)\Gamma}.
$$

For $r=0.4$, $\Gamma=2$ and $m=3$, the loss is $1.25$ times the budget. This example concerns equal payment amounts. The [pilot results](RESULTS.md) also include other workloads and integer rounding.

### Splitting a payment within one class

Suppose the ceiling on each piece is its full amount $a_j$, so $d_j=a_j-\lceil r a_j\rceil$. With a fixed rate $r$ and nonnegative integer amounts $a_j$ that sum to $a$, rounding each nominal charge up gives

$$
\sum_j \lceil r a_j \rceil \ge \lceil r a \rceil.
$$

For any fixed choice of wrong classes, the charge for the pieces is either the same full amount $a$ or at least the original nominal amount. Taking the maximum over those choices preserves the inequality. Splitting cannot lower exposure when the class, rate, accounting window and applicable limits stay the same.

## Theorem 3. Reserving room for backed work

A single shared budget can be exhausted before legitimate work arrives. BoundTally applies two limits to distinguish requests with independent evidence from those without it.

- A **backed** action matches trusted evidence for the exact effect, such as an invoice with the same reference, account and amount. It uses the shared budget $B$.
- An **open** action uses that same budget and also counts against an open cap $C$, where $0 \le C \le B$.

Let $H$ be all backed work that needs to fit in the window. Assume all other actions are open, both lanes use the same window, prices, classes and $\Gamma$, and the ledgers start empty. If

$$
W(H) \le B-C,
$$

then **every action in $H$ passes these budget checks**, regardless of arrival order. If $|U| \le \Gamma$, the loss from all open work is at most $C$.

**Proof.** For disjoint action sets $P$ and $Q$, nominal charges add. For any choice of up to $\Gamma$ wrong classes, the extra charge for each set is at most that set's own maximum. Maximizing the combined charge therefore gives

$$
W(P \cup Q) \le W(P)+W(Q).
$$

Just before a backed action $h$ arrives, let $H'$ be the backed actions already admitted and $A$ the admitted open actions. Write $P=H' \cup \{h\}$. Since $P \subseteq H$ and all charges are nonnegative, $W(P) \le W(H)$. The open cap gives $W(A) \le C$. Hence

$$
W(P \cup A) \le W(H)+C \le B.
$$

The backed action passes the shared check and needs no open allowance. Applying Theorem 1 to the open ledger gives $L(A) \le C$.

**Limits of availability.** This result concerns budget capacity for backed work considered on its own. An atomic batch can still fail if an open action in it exceeds the open cap. The result does not guarantee scheduling, valid permissions, reviewer availability or successful dispatch. If forged evidence lets hostile work into the backed lane, the headroom argument no longer holds. The shared bound in Theorem 1 still applies if its pricing and enforcement assumptions remain true. Protect the evidence source independently of the agent.

## Statement 4. Exposure after a review

Fix the current charges and partition the classes into three sets.

- $F$ contains classes found wrong. Charge their full deviations.
- $R$ contains classes a reviewer cleared.
- $Q$ contains classes still unchecked.

Now $\Gamma$ bounds the number of wrong classes **outside** $F$. Among those remaining errors, at most $\rho$ may be in $R$. Both limits are nonnegative integers. A cleared error uses one place in each allowance.

For readability, suppress $S$ in the class totals and write $T_j(X)$ for $T_j(X;S)$. Let $J=\min(\rho,\Gamma,|R|)$. The allowance for remaining errors is

$$
E_j = T_j(R) + T_{\Gamma-j}(Q),
$$

$$
E = \max_{0 \le j \le J} E_j.
$$

The maximum is over integers. The resulting bound is

$$
W_{\mathrm{checked}}(S)
= N(S) + \sum_{k \in F} D_k + E.
$$

**Proof.** Let $j$ be the actual number of wrong classes in $R$. Their deviations sum to at most $T_j(R)$. At most $\Gamma-j$ wrong classes remain in $Q$, contributing at most $T_{\Gamma-j}(Q)$. This $j$ is included in the maximum. Adding the nominal charges and the full deviations of $F$ proves the bound.

Conversely, for each allowed $j$, choose the largest $j$ cleared deviations and up to the largest $\Gamma-j$ unchecked deviations. This is a feasible choice. Thus the maximum is exact for the stated uncertainty set. Actual loss can be smaller if the selected charges cannot all reach their ceilings together.

### Why the implementation needs only two selections

A maximizing choice never needs more than the largest $\rho$ cleared deviations. Replacing a selected cleared class with a larger unselected cleared class preserves feasibility and cannot decrease the sum. Keep those $\rho$ candidates, combine them with all unchecked classes, and take the largest $\Gamma$ totals of the combined pool. The result is $E$. Classes in $F$ are charged separately throughout.

**A review can expose an existing overrun.** With two deviations of $60$, zero nominal charges, $\Gamma=1$ and $B=100$, initial exposure is $60$. Finding one class wrong adds its full deviation while leaving room for one remaining error. Exposure becomes $120$. The ledger must report the $20$ excess and refuse new charges that would remain over the applicable limit. It cannot reverse an earlier payment.

Recompute the bound for each affected window and lane. A clearance applies to every charge in its class. Reassess it when the underlying facts change. The availability result in Theorem 3 assumes fixed prices and does not promise capacity after a review changes the bound.

## Implementation and checks

The functions `robust_exposure` and `checked_exposure` implement the two calculations in the BoundTally ledger. The property tests in `tests/test_ledger.py` compare the ordinary bound with exhaustive class choices on small examples and check splitting, concurrent reservations and backed capacity. The tests in `tests/test_v04.py` enumerate admissible review assignments and check repricing across lanes.

These checks cover the implementation on generated examples. The proofs have not undergone independent review. See the [threat model](THREAT_MODEL.md) for the operational boundaries.
