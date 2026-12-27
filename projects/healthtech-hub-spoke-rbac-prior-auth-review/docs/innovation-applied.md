# Innovation applied

**Source:** [arXiv 2612.00103](https://arxiv.org/abs/2612.00103), "Execution-Bound Authorization for Delegated AI Agents", Akarma, Ali, Syed, Jan and Arief, presented at ICISC 2026, November 2026.

A permit signs the SHA-256 digest of one call in a single canonical form, together with the spoke, the delegation chain, the task, the policy version, the revocation counter, a one-time number, an expiry and, for determinations, a digest of the coverage record. The gateway recomputes the digest from the call it is about to run.

| | Control | Treatment |
|---|---|---|
| Toggle | `innovation_enabled=false` | `innovation_enabled=true` |
| Identity, chain, scope, policy, expiry, revocation | Checked | Checked |
| This exact call was approved | Not checked | Checked |
| Single use | No | Yes |
| Coverage unchanged since approval | Not checked | Checked |

**Same pattern as the paper.** The authors also report that their method admits two cases: calls altered before automatic approval, and permits signed with a stolen key. Both appear here.

**Different from the paper**

- One lock for the whole gateway instead of one per task, so throughput is lower. The paper measured this effect; this project did not.
- Request and permit are checked in a slightly different order. Every check still comes before the tool runs.
- `hardened_control`, the hub's check of the log after each call, one-use plan entries and the retry handling were added here.
- No formal proof. The paper's symbolic proofs cover its own protocol, not this code.
- Timings are not comparable: different hardware, signing steps and database settings.
