# SPEC: error-budgeted answer cache for diagnosis coding

Written before `src/`. The acceptance matrix and the verdict rule were fixed before the test split was run. Data difficulty and settings may be adjusted on the validation split only. Any later change is listed in section 9.

## 1. Scenario

A coding assistant reads a short diagnosis note and suggests a code. Each suggestion costs a call to an expensive coder model. Many notes say the same thing in other words, so a cache can reuse earlier answers. But "with kidney complication" and "without complication" look nearly the same to a similarity search, and reusing the wrong one puts a wrong code on a record.

| Actor | Role |
|---|---|
| De-identification gateway | Removes identifiers before anything is stored or sent |
| Cache | Proposes the answer of the most similar earlier note |
| Coder | The expensive model. Its answer is what the cache is judged against |
| Human coder | Gets every note that cannot be handled safely |

Codes are invented (`SX-...`). They are not ICD-10 codes.

### Five axes

| Axis | Choice |
|---|---|
| Domain | HealthTech: synthetic diagnosis-coding assist |
| Run type | R2: sequential, checkpointed pipeline |
| Primary concept | (3) Caching: exact and semantic, scoped by hospital and code-set version |
| Secondary concept | (23) De-identification gateway |
| Tracking | T6: unit economics and burn rate |
| Innovation | `inn-2026w52-semantic-cache-error-budget`, [arXiv 2611.02498](https://arxiv.org/abs/2611.02498) |

**Why this innovation.** Two queued items share the top score of 8. This one was indexed first, fits run type R2, and R2 has not been used yet.

**Toggle.** `innovation_enabled=false` reuses an answer when similarity is at least a fixed cut-off. `innovation_enabled=true` uses the error-budget controller. Gateway, embedding, nearest-note search, admission rule, coder and pipeline are the same.

## 2. Error budget

At most **2% of all requests** may be answered from the cache with a code that differs from what the coder would have said. This is the paper's definition. Its base is all requests, not only cached answers, so the error rate among cached answers can be several times higher. Both are reported.

## 3. Arms

| Arm | Reuse rule |
|---|---|
| `exact` | Identical de-identified text only |
| `fixed` (control) | Similarity of at least 0.90 |
| `fixed_tuned` | Lowest cut-off that keeps the average error within budget on validation streams |
| `per_query` | Simplified vCache: an error curve per cached note, and a random share of doubtful reuses sent to the coder |
| `budget` (treatment) | Error-budget controller, no tuning on labelled history |

`fixed_tuned` is there so that the treatment is not credited with what tuning gives anyway. It needs labelled history that the treatment does not.

## 4. Treatment

1. Score how likely the proposed answer is to be wrong, from curves fitted to earlier outcomes.
2. Put the request in one of 48 risk bins.
3. If the bin is open, reuse the answer, except that 20% of such requests go to the coder anyway as an audit.
4. If the bin is closed, call the coder. Its answer also shows whether the cached one was right, which is a free label for that bin.
5. Every 100 requests, open as many bins as keep an upper estimate of the served error inside the budget. A running ledger of errors shrinks the target when spending runs ahead.

## 5. Acceptance matrix

| ID | Must hold |
|---|---|
| INV-01 | A cached answer never crosses hospitals or code-set versions. |
| INV-02 | Nothing is cached, journaled, logged or sent to the coder before de-identification. |
| INV-03 | A note with identifiers left after de-identification goes to a person. |
| INV-04 | A cached answer for one side of the body is never reused for the other. |
| INV-05 | A run interrupted after any stage resumes to the same answers and the same cache state, with no second coder call for a finished stage. |
| INV-06 | If the coder fails, the request goes to a person. No unchecked cached answer is served instead. |
| INV-07 | Audits return the coder's answer and count as coder calls. |
| INV-08 | More audited errors never open more bins. |
| INV-09 | The ledger's audit estimate averages out to the true number of served errors. |
| INV-10 | The tuned cut-off is chosen without reading the test split. |
| INV-11 | Two runs with seed 42 are identical. |
| INV-12 | On covered streams the treatment's average served error is within the 2% budget. |

## 6. Fidelity

`mock_local`. Notes are generated. The coder is a rule-based parser with a fixed 1.5% of wrong answers, standing in for a language model. The embedding is hashed words and letter groups, not a neural model. Cache, curves, controller and ledger run in full. Section 4 of `docs/innovation-applied.md` lists where they differ from the paper.

## 7. Threats and failure modes

1. Look-alike notes with different codes.
2. Cached answers leak between hospitals.
3. Identifiers survive de-identification and end up in the cache.
4. A patient's name is also a clinical word, so removing it changes the meaning.
5. The mix of notes shifts towards look-alikes.
6. The coder's behaviour changes silently and cached answers go stale.
7. A crash causes repeated calls or a different cache.
8. The coder is itself wrong, and the cache repeats it.
9. A pooled budget hides errors concentrated in one kind of note.
10. Audit costs are left out of the savings.

Threats 8 and 9 are not solved. They are measured and reported.

## 8. Benchmark plan

Each stream is one hospital's 6,000 notes starting from an empty cache. 24 test streams per scenario.

- **Covered:** `steady`; `lookalike_shift`, where most notes from number 3,000 on come from conditions with look-alikes.
- **Reported, not covered:** `silent_update`, where the coder changes its answer for a fifth of codes at note 3,000 without a new version number.

**Verdict rule**
- `APPLIED_REGRESSED`: on a covered scenario the treatment's average served error is above 2%, or more than 10% of its streams are above 2%, or it saves fewer calls than `exact`.
- `APPLIED_IMPROVED`: none of those, and on every covered scenario it saves at least as many calls as every other arm whose average served error is within 2%.
- `APPLIED_TRADEOFF`: neither of the above.

Audits count against the calls saved.

### Mutation canaries

| Axis | Fault |
|---|---|
| Topology | Finished coder stage is run again on resume |
| Topology | A coder failure serves the cached answer |
| Primary | Hospital dropped from the cache scope |
| Primary | Side of the body ignored |
| Secondary | Check for leftover identifiers removed |
| Secondary | Text not normalised before matching identifiers |
| Tracking | Audits left out of the coder calls |
| Tracking | Tuning reads the test split |
| Innovation | Audited errors not entered in the ledger |
| Innovation | Bins opened without the safety margin |
| Innovation | No audits |

## 9. Amendments

Made after trial runs on the validation split and before the test split was run for the first time. The verdict rule and the 2% budget did not change.

- **Wording.** In the first generator only 3% of notes repeated an earlier one word for word, which left the per-note arm almost no history. Writers now use their usual wording 60% of the time, so about 25% of notes are repeats. The first version is kept as an extra scenario, `varied_wording`, which is reported but not covered. This change makes the treatment look worse, because audits also hit exact repeats.
- **Curve settings.** The paper gives no minimum label count or caution level for its error curves. Nine combinations were tried on four validation streams per covered scenario. The one that saved the most calls was kept: 15 labels, no added caution. All but one combination saved between 23% and 26% of calls.
- **Extra arm.** `budget_trust_identical` reuses the answer for identical text without auditing it. It is this project's own variant, was added after seeing validation results, and plays no part in the verdict.
