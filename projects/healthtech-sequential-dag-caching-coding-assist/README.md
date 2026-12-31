# Error-budgeted answer cache for diagnosis coding

A coding assistant turns short diagnosis notes into codes, at the cost of one call to an expensive model per note. A cache can reuse earlier answers for similar notes, but "with nerve complication" and "without complication" look almost alike to a similarity search. This project compares a recent method that gives the cache an error budget, and checks its own reuse with audits, against ordinary similarity cut-offs.

**Main findings**

- **By the rule set before the test, the error-budget method fails here.** It kept its promise on errors but, when the mix of notes shifted, saved slightly fewer calls (25.6%) than a cache that reuses only identical text (26.4%), which makes no mistakes at all.
- **It never broke the 2% budget**, in any of 96 streams, including two situations it was not built around. No fixed cut-off managed that. The per-note rule did, by reusing almost nothing.
- **A tuned cut-off looks best until something changes.** It saved the most calls on a steady mix. When look-alike notes became common, all 24 streams went over budget, and nothing in that setup would have told anyone.
- **The cost is in the audits.** The method re-checks a fifth of what it could reuse, including word-for-word repeats that are almost certainly right. With few repeats it saved the most calls of any rule except its own variant below.
- **Not auditing identical text** brings savings up to about the level of the control or better. But when the coder silently changed its answers, that variant went over budget in 17 of 24 streams, because nobody was checking the repeats.

Everything here is synthetic: generated notes, invented codes, and a rule-based stand-in for the coder.

## Results

24 test streams of 6,000 notes for each situation, each starting with an empty cache. "Wrong" means different from what the coder would have said. The budget is 2% of all notes. Audits are calls, so they are not counted as saved.

<!-- RESULTS:START -->
**Steady mix of notes** (25% word-for-word repeats)

| Reuse rule | Calls saved | Audits | Wrong, of all | Streams over 2% | Wrong, of reused |
|---|---|---|---|---|---|
| Identical text only | 23.0% ± 0.5 | 0.0% | 0.00% | 0 of 24 | 0.0% |
| Fixed cut-off 0.90 (control) | 27.7% ± 0.4 | 0.0% | 0.71% | 0 of 24 | 2.6% |
| Fixed cut-off 0.87, tuned | 32.3% ± 0.3 | 0.0% | 1.72% | 4 of 24 | 5.3% |
| Per-note error curves | 3.4% ± 0.1 | 0.0% | 0.10% | 0 of 24 | 2.9% |
| **Error budget (treatment)** | 24.0% ± 0.6 | 6.2% | 0.73% | 0 of 24 | 3.0% |
| Error budget, identical text not audited | 31.5% ± 0.4 | 2.9% | 0.85% | 0 of 24 | 2.7% |

**Mix shifts to look-alikes halfway** (30% word-for-word repeats)

| Reuse rule | Calls saved | Audits | Wrong, of all | Streams over 2% | Wrong, of reused |
|---|---|---|---|---|---|
| Identical text only | 26.4% ± 0.5 | 0.0% | 0.00% | 0 of 24 | 0.0% |
| Fixed cut-off 0.90 (control) | 35.3% ± 0.3 | 0.0% | 1.52% | 3 of 24 | 4.3% |
| Fixed cut-off 0.87, tuned | 40.8% ± 0.3 | 0.0% | 3.25% | 24 of 24 | 8.0% |
| Per-note error curves | 4.3% ± 0.2 | 0.0% | 0.11% | 0 of 24 | 2.5% |
| **Error budget (treatment)** | 25.6% ± 0.7 | 6.4% | 0.69% | 0 of 24 | 2.7% |
| Error budget, identical text not audited | 34.9% ± 0.4 | 2.7% | 0.82% | 0 of 24 | 2.4% |

**Not covered: few word-for-word repeats** (3% word-for-word repeats)

| Reuse rule | Calls saved | Audits | Wrong, of all | Streams over 2% | Wrong, of reused |
|---|---|---|---|---|---|
| Identical text only | 2.9% ± 0.2 | 0.0% | 0.00% | 0 of 24 | 0.0% |
| Fixed cut-off 0.90 (control) | 6.3% ± 0.3 | 0.0% | 0.25% | 0 of 24 | 4.0% |
| Fixed cut-off 0.87, tuned | 9.3% ± 0.4 | 0.0% | 0.53% | 0 of 24 | 5.7% |
| Per-note error curves | 0.2% ± 0.0 | 0.0% | 0.05% | 0 of 24 | 20.4% |
| **Error budget (treatment)** | 15.7% ± 0.5 | 4.0% | 1.01% | 0 of 24 | 6.4% |
| Error budget, identical text not audited | 16.3% ± 0.5 | 3.6% | 1.03% | 0 of 24 | 6.3% |

**Not covered: coder silently changes a fifth of codes halfway** (25% word-for-word repeats)

| Reuse rule | Calls saved | Audits | Wrong, of all | Streams over 2% | Wrong, of reused |
|---|---|---|---|---|---|
| Identical text only | 23.1% ± 0.4 | 0.0% | 2.38% | 12 of 24 | 10.3% |
| Fixed cut-off 0.90 (control) | 27.7% ± 0.4 | 0.0% | 3.47% | 19 of 24 | 12.5% |
| Fixed cut-off 0.87, tuned | 32.3% ± 0.3 | 0.0% | 4.86% | 24 of 24 | 15.0% |
| Per-note error curves | 3.1% ± 0.2 | 0.0% | 0.17% | 0 of 24 | 5.5% |
| **Error budget (treatment)** | 21.0% ± 1.0 | 5.4% | 0.83% | 0 of 24 | 4.0% |
| Error budget, identical text not audited | 30.4% ± 0.5 | 2.5% | 2.95% | 17 of 24 | 9.8% |

**Where the wrong answers fall**, steady mix, wrong as a share of notes of that kind

| | Fixed cut-off (control) | Error budget (treatment) |
|---|---|---|
| Chronic conditions | 2.03% | 0.67% |
| Injuries | 0.15% | 0.75% |

The coder itself is wrong on 1.6% of notes. Average time to decide and learn: 85 microseconds for the treatment, 53 for the control.

Verdict: `APPLIED_REGRESSED`.
<!-- RESULTS:END -->

- **Fixed cut-off 0.90 (control)** was chosen in advance. **Tuned** is the lowest cut-off that kept 12 labelled validation streams within budget on average.
- **Per-note error curves** is a simplified version of [vCache](https://arxiv.org/abs/2502.03771v4). It needs many outcomes for the same stored note, and these streams rarely provide them. This is not a fair test of vCache.
- **The last arm** was added after seeing validation results and plays no part in the verdict.
- ± is a 95% interval for the average over streams.
- The budget counts all notes. Among reused answers alone, the treatment was wrong 3% to 6% of the time.

## Innovation applied

The method, Surplus, comes from [Semantic Caches for LLM Web Services Leave Their Error Budget Unspent](https://arxiv.org/abs/2611.02498) (Cui, Ma and Tang, preprint, 2026). It sorts possible reuses by risk, reuses only as many as the error budget allows, and learns from audits and from every ordinary call. The authors report about 40% more reuse than vCache on their data. This project does not reproduce their experiments. Details, the toggle and the differences are in [docs/innovation-applied.md](docs/innovation-applied.md).

| Axis | Choice |
|---|---|
| Domain | HealthTech: synthetic diagnosis-coding assist |
| Run type | Sequential, checkpointed pipeline (R2) |
| Primary concept | Caching |
| Secondary concept | De-identification gateway |
| Tracking | Unit economics and burn rate (T6) |
| Innovation | `inn-2026w52-semantic-cache-error-budget` |

## How it works

```mermaid
flowchart LR
    N[Note] --> I[Ingest]
    I --> R[Remove identifiers]
    R -->|some may be left| H[Human coder]
    R --> L{Similar note stored?}
    L -->|risk bin open| A{Audit draw}
    A -->|80%| C[Reuse the code]
    A -->|20%| M[Call the coder]
    L -->|no, or bin closed| M
    M -->|fails or cannot decide| H
    C & M --> V[Check format and side of body]
    V -->|mismatch| H
    V --> E[Emit]
    M -.->|was the stored code right?| B[Error budget]
    B -.->|opens or closes bins| L
    E --> T[Cost and burn rate]
```

Each hospital and code-set version has its own cache and its own budget. Every stage is saved before the next one starts, so an interrupted run resumes without paying for the same call twice.

## Run it

Needs Python 3.12 or later. No API keys.

```bash
pip install -e ".[dev]"
codecache --out demo run                                   # 2,000 notes; run it again and nothing is redone
codecache --out plain --arm control run                    # fixed cut-off: burn rate is null, it cannot know
codecache --out update run --scenario silent_update        # exit code 3 if the budget is overspent
codecache --out one code --request-id 1 --patient "Meera Iyer" \
  --note "Meera Iyer MRN 12345678 fracture of left wrist, initial encounter"
pytest
```

## Limits

- One generator, one embedding and one budget. The share of word-for-word repeats largely decides which rule wins.
- The embedding is hashed words and letter groups. A neural one would separate notes differently.
- The budget is measured against the coder, which is itself wrong on 1.6% of notes. The cache repeats those mistakes.
- One budget covers all kinds of notes. Errors on rare, serious conditions could hide inside it.
- De-identification uses patterns and the patient's own name. It misses other people's names written without a title.
- The controller is not proven to stay within budget, here or in the paper. It did so in these streams.
- Costs use an assumed price and token count.
- The paper's authors have not reviewed this implementation.

## More

[SPEC.md](SPEC.md) · [Architecture](docs/architecture.md) · [Threat model](docs/threat-model.md) · [Sandbox verification](docs/sandbox-verification.md)
