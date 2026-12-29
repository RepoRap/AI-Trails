# SPEC: drift-triggered rollback for a claims-triage canary

Written before `src/`. The acceptance matrix and the verdict rule were fixed before the test split was run. Shift sizes and settings may be adjusted on the validation split only. INV-03 was amended once; see section 9.

## 1. Scenario

A motor insurer is trying out a new fraud-triage model. Both models score every claim. The current model ("incumbent") decides most claims; the new one ("candidate") decides a 20% canary slice. Whether a claim was fraud is known only months later, so accuracy cannot be watched live. The inputs and the two scores can. When they shift, the canary is rolled back and a person looks.

| Actor | Role |
|---|---|
| Splitter | Assigns each claim to a model from a keyed hash of its number |
| Incumbent, candidate | Score claims. Neither can deny one |
| Monitor | Watches ten claim features and both scores |
| Controller | Rolls back on an alarm or on repeated candidate errors, and stays rolled back |
| Reviewer | The only one who can resume the canary |

Every claim ends as `fast_track` or `investigate`. There is no automatic denial.

### Five axes

| Axis | Choice |
|---|---|
| Domain | BFSI: claims fraud triage |
| Run type | R5: shadow, canary and replay |
| Primary concept | (10) Drift Detection |
| Secondary concept | (9) Telemetry Tracking: redacted, chained, replayable trace |
| Tracking | T9: data lineage and freshness |
| Innovation | `inn-2026w52-betting-drift-monitor`, [arXiv 2610.17399](https://arxiv.org/abs/2610.17399) |

**Why this innovation.** Three queued items share the top score of 8. The 2026-W52 digest recommends this one for a BFSI canary build, and R5 has not been used yet.

**Toggle.** `innovation_enabled=false` runs the windowed test; `innovation_enabled=true` runs the betting monitor. Splitter, models, calibration claims, breaker and trace are the same.

## 2. Arms

All arms see the same claims and the same calibration claims.

| Arm | Alarm rule |
|---|---|
| `ks` (control) | Kolmogorov-Smirnov test on each of 12 columns over the last 200 claims, every 25 claims, at 5% split across the columns |
| `psi` | Population stability index above 0.2 on any column, same window and schedule |
| `ks_tuned` | As `ks`, with the cut-off set on clean validation streams so that false alarms come about once per 2,000 claims |
| `betting` (treatment) | Shiryaev-Roberts e-detector, alarm at evidence 2,000, no tuning |

`ks_tuned` exists so that the treatment is not credited with what careful tuning gives anyway. It needs many clean streams that the treatment does not.

## 3. Method

After each claim `x`:

1. Bet: `payoff = f(x) - mean of f over the calibration claims`, then `evidence = (1 + evidence) * (1 + 0.5 * payoff)`.
2. Only then learn: every 10 claims, re-estimate where a shift may have started in the last 800 claims, pick at most 3 columns, and refit `f`, a ridge logistic classifier of "after" against "before" with values in [0, 1].

`f` never sees the current claim before betting on it, and never sees the calibration claims.

## 4. Acceptance matrix

| ID | Must hold |
|---|---|
| INV-01 | The bet on a claim is fixed before that claim is seen. |
| INV-02 | The learned function never depends on the calibration claims. |
| INV-03 | On clean streams the treatment's estimated run length is at least 1,800 claims, within 10% of the nominal 2,000. The estimate is total claims watched divided by false alarms, over 400 streams of up to 12,000 claims. |
| INV-04 | The canary slice is about 20%, stable per claim, and empty after rollback. |
| INV-05 | Rollback latches until a named reviewer resumes. |
| INV-06 | A candidate error falls back to the incumbent for that claim; repeated errors roll back. |
| INV-07 | Monitoring refuses to start if calibration claims are stale, overlap the training claims, or come from another feature version. |
| INV-08 | A repeated claim number gets its first answer and is not counted as new evidence. |
| INV-09 | A trace replays to the same decisions; an edited trace is refused. |
| INV-10 | Traces and telemetry hold no names, policy numbers or claim numbers. |
| INV-11 | Two runs with seed 42 are identical. |
| INV-12 | The tuned cut-off is chosen without reading the test split. |

## 5. Fidelity

`mock_local`. Claims are generated. The two triage models are real logistic regressions trained on generated claims. The monitors, tests and evidence arithmetic are full implementations. No language model or embedding is used; the paper's embedding and language-model monitors are not reproduced.

## 6. Threats and failure modes

1. Checking a fixed test again and again until it alarms by chance.
2. The monitor peeks at the claim it is betting on.
3. Too few calibration claims: the paper's guarantee holds only as their number grows.
4. Calibration claims overlap training claims or are out of date.
5. Resubmitted claims inflate the evidence.
6. The candidate changes silently on the vendor's side.
7. The candidate crashes or times out.
8. Someone edits the trace to hide an alarm.
9. Personal details reach logs.
10. A shift that the learned function cannot express, such as more spread with the same mean.
11. A harmless shift causes a needless rollback.

Threats 10 and 11 are not solved. They are run and reported.

## 7. Benchmark plan

- Clean streams: 400 test streams of up to 12,000 claims. Also 200 streams each with 30 and 100 calibration claims for the treatment.
- Shifted streams: 200 test streams per shift; the shift starts at claim 500 and runs last at most 1,500 claims more. Delay is counted over streams with no alarm before the shift; a missed shift counts as 1,500.
- **Covered shifts:** fraud ring (sparse), new form template (broad), silent candidate update, gradual fraud ring.
- **Reported, not covered:** spread only, harmless seasonal change.
- Each shift's effect on both models' fraud recall is measured, to show which shifts matter.

**Verdict rule**
- `APPLIED_REGRESSED`: INV-03 fails, or the treatment finds fewer than 90% of any covered shift.
- `APPLIED_IMPROVED`: neither of those, a longer clean run length than `ks`, and a mean delay no longer than `ks_tuned` on every covered shift.
- `APPLIED_TRADEOFF`: neither of the above.

`APPLIED_TRADEOFF` is the expected outcome.

## 8. Mutation canaries

| Axis | Fault |
|---|---|
| Topology | Rollback does not latch |
| Topology | Canary share is ignored |
| Primary | The correction for 12 columns is dropped |
| Secondary | The trace chain is not checked |
| Secondary | The telemetry allowlist is bypassed |
| Tracking | Overlap between calibration and training claims is not checked |
| Tracking | Stale calibration claims are accepted |
| Innovation | The monitor learns from a claim before betting on it |
| Innovation | The payoff is not centred on the calibration claims |
| Innovation | Evidence is not carried forward |

## 9. Amendment before the test run

Made after trial runs on the validation split and before the test split was run for the first time.

- **INV-03.** The first version asked for a lower 95% bound of at least 2,000 with runs cut at 6,000 claims. That cannot be met even by a correct detector: this kind of detector has a run length close to its nominal value, and cutting runs short lowers the average further. With 50,000 calibration claims the validation estimate was 2,058, plus or minus 188. The new rule allows 10% below nominal and does not penalise cut runs.
- **History** went from 400 to 800 claims, because silent candidate updates were found in only 70% of validation streams.
- No shift size was changed.
- The first trial runs measured the effect of each shift on the two models on one stream labelled `test`. No monitor run uses that stream and nothing was changed because of it. That table now uses the validation split.
