# Who can change a loss limit?

**One administrator can stop new admissions. A second administrator must agree before a live controller can resume or apply different rules.** This separation covers policy publication. It does not require two new sign-offs for each request that already fits the approved policy.

[Try the synthetic walkthrough](https://rameshwor34.github.io/BoundTally/#pilot) · [Review deployment assumptions](THREAT_MODEL.md)

## Start with a safe rehearsal

Use a fresh [synthetic console](ENTERPRISE.md) with the private administrator accounts for the same organization. Use separate sessions. Keep credentials out of this website, proposals and screenshots. Existing synthetic demos retain their original settings. Never reuse a demo token in a deployment.

1. Sign in with the first administrator account and open **Policy**. Edit the daily payment limit in minor units and select **Preview impact**.
2. Check the affected catalog entries, six projected balances and pending reviews that will reset. Select **Submit for approval**. The active revision stays unchanged.
3. Sign out. Sign in as a different administrator for that organization. Compare the current and proposed values against the authorized change request. Expand modified entries to check recipients, evidence, offline permissions, amounts and actor lists.
4. Select **Approve and apply** or **Decline proposal**. The controller serializes the decision with other changes for the same organization. Check the revision and journal afterward.

A higher budget does not fix incorrect evidence. A lower limit can leave existing exposure above the new cap. A rule replacement removes clearance discounts and pending questions, retaining known pricing errors. Review these consequences even when the rule values look unchanged.

## Changes while someone reviews

Each organization has one pending proposal. Its lifetime is 15 minutes by the controller database clock. Expiry prevents approval and leaves the active policy unchanged.

| Event | Required response |
|---|---|
| The proposing account tries to approve | Use a distinct active administrator account. The proposer can withdraw. |
| The journal advances after the reviewer opens the proposal | Refresh and check the latest snapshot. |
| A balance, finding or review question changes the original impact | Withdraw or decline the proposal and submit a new preview. |
| The proposer loses admin access | Decline the old proposal and start again with active accounts. |
| A proposal expires | Review from scratch. An expired entry can be replaced. |
| Two administrators submit a decision concurrently | Only one decision can consume the proposal. Refresh to find the outcome. |
| An emergency pause succeeds | The pending proposal is canceled. New online work and offline allocations stop. Existing grants remain usable until their deadlines. |

Approving rules while paused leaves the organization paused. Resume is a separate proposal. Unresolved operations and offline reservations continue to count against the applicable limits. Read the [operating guide](OPERATIONS.md) before deciding whether a pause is sufficient.

## Integrate an administrative client

Send authenticated JSON requests through the private controller. Match the organization, actor and role from the trusted access configuration. Never include credentials inside a JSON body.

| Request | What to send or retain |
|---|---|
| GET `/api/state` | Read the current revision, rules and `dual_control`. Only admins receive proposed rules. |
| POST `/api/policy/preview` | Send the current revision and complete proposed rules. For a resume send `suspended: false` alone with the revision. Review the returned effective rules, impact and checkpoint. |
| POST `/api/policy/propose` | Send the same body and checkpoint. Save the proposal ID and expiry. A proposer may replace their own proposal using a fresh preview. |
| GET `/api/state` as the second administrator | Inspect `pending_policy`, including the proposer, expiry, exact rules, impact, approval eligibility and reviewer-specific checkpoint. |
| POST `/api/policy/decision` | Send `proposal` set to that ID, the second administrator's `checkpoint` and a boolean `approve`. The server applies the stored rules. The request cannot supply replacement rules. |
| POST `/api/policy` | For emergency pause send only the current revision and `suspended: true`. |

After a conflict or timeout, read the latest state. Do not substitute a fresh checkpoint into an old approval. A denial can itself advance the journal. The server calculates the decision again while holding the organization lock. A checkpoint binds the current view to the administrator and is meaningful only inside the authenticated workflow.

## Configure and operate the boundary

Non-synthetic configurations always use dual control. Supplying `dual_control: false` with external adapters is rejected. Configure two or more distinct active administrator actors for each organization that needs to publish or resume. Missing a second account leaves pause available but prevents proposing a change. Check existing actor names for case-only duplicates before upgrading. The configuration validator rejects those duplicates across all roles within an organization.

Fresh synthetic demos set `dual_control: true` and supply an additional `admin-west` identity. An older simulation without that setting retains direct publication for compatibility. In the Python authority, direct activation defaults to emergency pause only. The explicit `single_admin=True` option is for isolated trusted simulations. Restrict database access, deployment settings and direct Python access to the trusted service.

The control distinguishes administrator IDs. Independent people, secure enrollment, account recovery and absence of shared credentials remain operator responsibilities. Each request authenticates against one access-file snapshot. Changes during an in-flight request may take effect on the next request. Preserve the journal and protect backups, which can contain the full pending catalog. Never mix old and new controller writers. An older writer cannot enforce the new approval requirement.

The design follows [NIST guidance on separation of duty](https://csrc.nist.gov/glossary/term/separation_of_duty) and [OWASP transaction authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html). Independent control assessment is still required.
