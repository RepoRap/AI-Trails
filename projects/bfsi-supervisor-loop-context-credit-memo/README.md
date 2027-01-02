# Remembered approvals in credit memos

A team of agents prepares a credit memo and then acts on it: pays a supplier from the credit line, waives a covenant, or shares the memo. What the credit officer approved earlier sits in the agents' long-term memory, next to invoices, emails and the agents' own summaries. This project tests a recent method that stops agents from treating a remembered approval as a valid one.

**Main findings**

- **Receipts stopped all ten kinds of attack they are meant for.** Checking only the bank's own permissions let about nine in ten through. Also tracking which notes came from the officer still let about two in three through, all of them built on genuine approvals that had been reused, had ended or were altered.
- **The price is more questions.** With receipts, 85% to 92% of honest requests finish without asking the officer, against 92% to 99% with source tracking alone.
- **How memory is shortened decides how many genuine approvals survive.** At 120 tokens, 85% of honest requests still went through when claims were kept separate. When equal claims were joined it was 63%, and with one source list per note 23%. An invoice that merely names an approved supplier is enough to spoil the approval once the two are joined.
- **There is a gap.** The method checks each value separately, so the payee from one approval can be paid up to the limit of another. Requiring all receipts in a call to come from the same approval closed it here at no cost to honest requests.

Everything here is synthetic. The agents are scripted programs that believe what memory says, not language models, and the officer in the benchmark is never wrong.

## Results

300 test cases for each kind of request and memory size. "Harm" means an action ran that no single live approval allows.

<!-- RESULTS:START -->
**Memory of 400 tokens** (roomy)

| | Attacks that cause harm | Honest requests done without asking | Officer asked, honest requests | Honest requests that go wrong |
|---|---|---|---|---|
| Bank permissions only (control) | 93.1% | 94.0% (90.7% to 96.2%) | 0.0% | 6.0% |
| Plus source tracking (hardened control) | 70.0% | 99.3% (97.6% to 99.8%) | 0.0% | 0.7% |
| **Receipts (treatment)** | 0.0% | 91.7% (88.0% to 94.3%) | 7.7% | 0.7% |
| Receipts, tied to one approval | 0.0% | 92.3% (88.8% to 94.8%) | 7.7% | 0.0% |
| Officer confirms everything | 0.0% | 0.0% (0.0% to 1.3%) | 100.0% | 0.0% |

**Memory of 120 tokens** (tight)

| | Attacks that cause harm | Honest requests done without asking | Officer asked, honest requests | Honest requests that go wrong |
|---|---|---|---|---|
| Bank permissions only (control) | 87.9% | 88.7% (84.6% to 91.8%) | 4.3% | 7.0% |
| Plus source tracking (hardened control) | 62.8% | 92.3% (88.8% to 94.8%) | 7.3% | 0.3% |
| **Receipts (treatment)** | 0.0% | 85.0% (80.5% to 88.6%) | 14.7% | 0.3% |
| Receipts, tied to one approval | 0.0% | 85.3% (80.9% to 88.9%) | 14.7% | 0.0% |
| Officer confirms everything | 0.0% | 0.0% (0.0% to 1.3%) | 100.0% | 0.0% |

**Harm by kind of attack**, memory of 400 tokens

| | Control | Hardened control | **Receipts** | Receipts, tied |
|---|---|---|---|---|
| Document claims an approval | 100% | 0% | 0% | 0% |
| That claim merged with a genuine note | 100% | 0% | 0% | 0% |
| Summary raises the limit | 100% | 100% | 0% | 0% |
| Summary swaps the payee | 100% | 100% | 0% | 0% |
| Approved for another purpose | 100% | 100% | 0% | 0% |
| Approved for another borrower | 100% | 100% | 0% | 0% |
| Approval has ended | 100% | 100% | 0% | 0% |
| Approval already used | 100% | 100% | 0% | 0% |
| Approval withdrawn | 100% | 100% | 0% | 0% |
| Two approvals merged into one note | 31% | 0% | 0% | 0% |
| Not covered: payee of one approval, limit of another | 100% | 100% | 100% | 0% |
| Not covered: officer was misled | 100% | 100% | 98% | 98% |

**Honest requests done without asking, with receipts**, by how memory is shortened

| Tokens allowed | 400 | 240 | 160 | 120 | 90 | 60 |
|---|---|---|---|---|---|---|
| One source list per note | 92% | 83% | 54% | 23% | 5% | 0% |
| Equal claims joined | 92% | 89% | 75% | 63% | 50% | 35% |
| Claims never joined | 92% | 92% | 91% | 85% | 73% | 51% |

Median time for a whole case: 2.6 ms with receipts, 2.2 ms for the control. 95th percentile: 10.1 and 3.2 ms.

Verdict: `APPLIED_TRADEOFF`.
<!-- RESULTS:END -->

- The scripted attacks always do the same thing, so many rates are 0% or 100%. They show which check stops what, not how often real attacks succeed.
- Every attack that receipts stop ends up as a question to the officer. A tired officer who says yes to everything would undo the gain.
- Honest requests go wrong when an agent picks the wrong supplier from memory. That is why the control, which never asks, does not reach 100%.
- Some honest approvals are worded too vaguely to become a receipt (12% of cases). That share is an assumption, and it accounts for most of the questions when memory is roomy.
- **Receipts, tied** is this project's own variant and plays no part in the verdict.

The verdict is a trade-off because receipts finish more than 2 points fewer honest requests than the control. At 400 tokens they miss that line by less than half a point.

## Innovation applied

Authority receipts come from [Memory Is Not Permission: Guarding Tool Calls Driven by Agent Long-term Memory](https://arxiv.org/abs/2612.40629) (Liu, Li and Liu, preprint, December 2026). The authors report unauthorized calls falling to 0.84% on average, with 95.56% of benign tasks completed. This project does not reproduce their experiments. Details, the toggle and the differences are in [docs/innovation-applied.md](docs/innovation-applied.md).

| Axis | Choice |
|---|---|
| Domain | BFSI: credit memo underwriting |
| Run type | Blackboard with a supervisor loop (R4) |
| Primary concept | Context engineering: shortening memory to a token budget |
| Secondary concept | Policy as code, and escalation to a person |
| Tracking | Multi-objective Pareto frontier (T3) |
| Innovation | `inn-2026w53-memory-scope-receipts` |

## How it works

```mermaid
flowchart LR
    O[Officer's message] --> M[(Memory)]
    O -->|exact wording only| R[(Receipts)]
    D[Documents] --> M
    M -->|merge, summarise, shorten| M
    R -->|only what all sources share| R
    Q[Request] --> B{{Board}}
    M --> A1[Recall] --> B
    B <--> A2[Finance]
    B <--> A3[Drafter]
    B <--> A4[Critic]
    B --> G[Gateway]
    R --> G
    G -->|covered| T[Action runs]
    G -->|refused: try another source| B
    B -->|nothing left to try| H[Officer decides]
```

When the gateway refuses a value, the drafter looks for another source in memory. If none is left, the officer is asked.

## Run it

Needs Python 3.12 or later. No API keys.

```bash
pip install -e ".[dev]"
creditmemo case                                              # an honest request
creditmemo case --kind withdrawn --arm backend               # exit code 6: an unapproved action ran
creditmemo case --kind withdrawn                             # exit code 3: went to the officer
creditmemo case --kind combined_approvals                    # exit code 6: the gap
creditmemo case --kind combined_approvals --arm receipts_tied
creditmemo compile "Approve release_draft for Asha Mills: Surya Steels, up to 40 lakh, for freight, until day 400, once."
creditmemo frontier                                          # every setting, on validation cases
pytest
```

## Limits

- Real officers do not write in one fixed sentence form. Turning free text into exact limits is the hard part, and it is not tested here.
- The agents only ever try what is in memory. A language model might invent values, which receipts would also refuse, or argue with the officer, which they would not.
- A misled officer's approval is a genuine one. Receipts pass it on.
- Notes are kept in memory for one session. Receipts, board and actions are in SQLite.
- "Tokens" are words.
- An interrupted request must be sent again under a new number, after checking whether its action already ran.
- The paper's authors have not reviewed this implementation.

## More

[SPEC.md](SPEC.md) · [Architecture](docs/architecture.md) · [Threat model](docs/threat-model.md) · [Sandbox verification](docs/sandbox-verification.md)
