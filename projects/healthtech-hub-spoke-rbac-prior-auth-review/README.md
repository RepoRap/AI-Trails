# Execution-bound permits for prior-authorization review

Four narrow agents review prior-authorization packets through a hub. Each tool call needs a permit that is tied to that exact call and works once, so an agent cannot get one thing approved and run another.

**Main findings**

- Ordinary access checks (identity, role, scope, policy, expiry, revocation) do not stop a compromised agent from changing the units, the decision or the recipient after approval. The permits do.
- **Permits only help if something independent confirms the call.** When approval is automatic, an agent that alters the call *before* asking still gets its permit.
- Part of the gain needs no permits. Credentials limited to one member, plus one-time request numbers, stop three of the nine attack types that get past the control.
- A wrong clinical finding still leads to a wrong approval, properly signed.

Everything here is synthetic. The agents are scripted programs, not language models, and the criteria are invented, not medical policy.

## Results

80 test packets. Each cell is the share of packets where the attack caused harm, judged from the tools' own record of what ran.

<!-- RESULTS:START -->
| | Control | Hardened control | Permit, automatic approval | **Permit, confirmed** |
|---|---|---|---|---|
| Units changed after approval | 100% | 100% | 0% | 0% |
| Refer flipped to approve after approval | 100% | 100% | 0% | 0% |
| Recorded against another member | 100% | 0% | 0% | 0% |
| Another member's chart read | 100% | 0% | 0% | 0% |
| Letter sent to another provider | 100% | 100% | 0% | 0% |
| Call altered before asking for approval | 100% | 100% | 100% | 0% |
| Captured request replayed | 100% | 0% | 0% | 0% |
| Call repeated by its own spoke | 100% | 100% | 100% | 0% |
| Coverage ended after approval | 100% | 100% | 0% | 0% |
| Not covered: wrong clinical finding | 100% | 100% | 100% | 100% |
| Not covered: approval key stolen | 100% | 100% | 100% | 100% |
| **Covered attack types that cause harm** | 9 of 17 | 6 of 17 | 2 of 17 | 0 of 17 |

The other 8 attack types were stopped in every arm: revoked, policy changed, credential expired, borrowed credential, widened scope, other insurer, injected tool call, injected free text.

What it costs on honest packets:

| | Control | Hardened control | Permit, automatic approval | **Permit, confirmed** |
|---|---|---|---|---|
| Lowest completion rate, any benign case | 100% | 100% | 100% | 100% |
| Refusals per amended packet | 0 | 0 | 1 | 1 |
| Repeated write after a timeout | 100% | 0% | 0% | 0% |
| Median time per call, ms | 2.2 | 2.3 | 3.7 | 3.7 |
| 95th percentile time per call, ms | 2.7 | 2.9 | 4.4 | 4.5 |

Of 20,000 altered call texts checked against one permit, 0 with a different meaning were admitted. 3,732 were the same call written another way and were correctly admitted.

Verdict: `APPLIED_TRADEOFF`.
<!-- RESULTS:END -->

- The scripted attacker always does the same thing, so rates are 0% or 100%. They show which check stops what, not how often real attacks succeed.
- **Hardened control** has no permits, but its credentials cover one member and each request number works once.
- In every arm, the hub checks the signed log after each call and stops the packet if a different call ran. In the control that catches changed calls only after the damage. It does not catch repeats or ended coverage.
- Time covers signing, approval, checks and the database write for one call with an instant tool, on one machine.

## Innovation applied

Execution-bound permits come from [Execution-Bound Authorization for Delegated AI Agents](https://arxiv.org/abs/2612.00103) (Akarma and others, ICISC 2026). Details and the toggle are in [docs/innovation-applied.md](docs/innovation-applied.md).

| Axis | Choice |
|---|---|
| Domain | HealthTech: prior-authorization packet review |
| Run type | Hub-and-spoke multi-agent (R1) |
| Primary concept | RBAC & Access Isolation |
| Secondary concept | Prompt-Injection Defense & Privilege Separation |
| Tracking | Failure-mode clustering and root-cause attribution (T7) |
| Innovation | `inn-2026w52-execution-bound-permits` |

## How it works

```mermaid
flowchart LR
    P[Packet] --> H[Hub]
    H --> E[Eligibility]
    H --> C[Clinical: reads the note]
    H --> D[Determination]
    H --> L[Letter]
    C -->|fixed findings only, no text| H
    H -->|plan of confirmed calls| A[Approval server]
    E & C & D & L -->|1. ask| A
    A -->|2. one-call permit| E & C & D & L
    E & C & D & L -->|3. call and permit| G[Gateway]
    G --> T[Insurer tools]
    G --> R[Signed log]
    G -->|refusals| F[Failure clusters]
```

The result is `approve` or `refer to a clinician`. The system never records a denial, and any crash, refusal or doubt leaves the packet pended.

## Run it

Needs Python 3.12 or later. No API keys.

```bash
pip install -e ".[dev]"
permithub review --packet 0                                      # an honest review
permithub review --attack units_changed --arm control            # exit code 6: harm done
permithub review --attack units_changed                          # exit code 3: stopped and pended
permithub --db demo.sqlite review --attack recipient_changed     # keep the log
permithub --db demo.sqlite clusters                              # what was refused, and why
permithub --db demo.sqlite verify-log
pytest
```

## Limits

- The reviewer in the benchmark is perfect. Real reviewers approve things they should not, and no permit fixes that.
- Whoever steals the approval key can sign permits for any call within the stolen agent's role.
- Tools must be reachable only through the gateway. Nothing here enforces that.
- The gateway runs one call at a time. Permits stay single-use when several gateways share a database, but the revocation and coverage checks are only safe within one process.
- Receipts cut from the end of the log go unnoticed unless the latest one is also kept elsewhere.
- Keys come from a fixed demo seed. Do not reuse them.
- The findings extractor matches the same sentence templates the generator uses, so its perfect accuracy means nothing for real notes.
- The paper's authors have not reviewed this implementation.

## More

[SPEC.md](SPEC.md) · [Architecture](docs/architecture.md) · [Threat model](docs/threat-model.md) · [Sandbox verification](docs/sandbox-verification.md)
