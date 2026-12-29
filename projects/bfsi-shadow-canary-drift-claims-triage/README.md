# Drift-triggered rollback for a claims-triage canary

A motor insurer tries out a new fraud-triage model on 20% of claims. Nobody knows for months which claims were fraud, so this project watches the claims and the model scores instead, and rolls the new model back when they shift. It compares a recent "betting" drift monitor with the usual windowed tests.

**Main findings**

- **By the rule set before the test, the betting monitor fails.** It had to find at least 90% of every covered shift. It found 173 of 194 silent changes to the candidate model (89.2%), and took longer than the KS test to find them.
- It was faster on the other three covered shifts, by a wide margin only for the sudden fraud ring.
- It needs plenty of calibration claims. With 1,000 it met its false-alarm target; with 30, the number used in the paper, false alarms came about 1.5 times as often as promised.
- It is nearly blind to a change in spread that leaves the average alone. The KS test finds that quickly.
- An ordinary KS test at the same false-alarm rate was a strong rival here. Its weak spot is the start: 18% of streams had a false alarm in the first 500 claims, against 3% for the betting monitor.
- **A shift is not the same as harm.** Every monitor also rolled back for a seasonal change that hurt neither model.

Everything here is synthetic: generated claims, and shifts chosen by the author.

## Results

200 test streams for each shift and 400 streams with no shift.

<!-- RESULTS:START -->
**No shift: how often does it raise a false alarm?**

| | KS test (control) | PSI | KS test, tuned | **Betting monitor** |
|---|---|---|---|---|
| Claims per false alarm | 2,120 | 26,703 | 2,261 | 2,079 |
| 95% range | 1,912 to 2,328 | 22,326 to 31,080 | 2,039 to 2,483 | 1,875 to 2,282 |
| False alarm within the first 500 claims | 18% | 1% | 17% | 3% |

**Shift at claim 500: how many claims until the alarm?** Average delay, then share found within 1,500 claims.

| | KS test (control) | PSI | KS test, tuned | **Betting monitor** |
|---|---|---|---|---|
| Fraud ring appears | 292 (100%) | 772 (82%) | 305 (100%) | 228 (100%) |
| New form template | 116 (100%) | 148 (100%) | 116 (100%) | 111 (100%) |
| Candidate silently changed | 302 (99%) | 1,150 (45%) | 315 (99%) | 496 (89%) |
| Fraud ring grows slowly | 384 (100%) | 514 (100%) | 386 (100%) | 357 (100%) |
| Not covered: more spread, same average | 146 (100%) | 138 (100%) | 148 (100%) | 1,031 (57%) |
| Harmless seasonal change | 151 (100%) | 317 (99%) | 152 (100%) | 115 (100%) |

**Calibration claims and false alarms, betting monitor.** The target is 2,000.

| Calibration claims | Claims per false alarm | 95% range |
|---|---|---|
| 30 | 1,371 | 1,181 to 1,561 |
| 100 | 1,690 | 1,456 to 1,925 |
| 1,000 | 2,079 | 1,875 to 2,282 |

**What each shift does to the models.** Share of fraud sent to an investigator.

| | Current model | Candidate |
|---|---|---|
| No shift | 61% | 82% |
| Fraud ring appears | 33% | 41% |
| New form template | 68% | 90% |
| Candidate silently changed | 61% | 74% |
| Fraud ring grows slowly | 22% | 26% |
| More spread, same average | 61% | 82% |
| Harmless seasonal change | 61% | 82% |

When the candidate silently changed, the betting monitor's alarm named the candidate's score 76% of the time. For the fraud ring it named garage distance 97% of the time.

Average time per claim: 40 microseconds for the betting monitor, 2 for the KS test.

Verdict: `APPLIED_REGRESSED`.
<!-- RESULTS:END -->

- **KS test (control)** compares the last 200 claims with the calibration claims, column by column, every 25 claims. **PSI** uses the same window with the common 0.2 cut-off.
- **KS test, tuned** has its cut-off set on 200 clean validation streams of 12,000 claims. Few teams have that much clean history. The untuned test happens to land near the same false-alarm rate at these settings, which would not hold for other windows or schedules.
- Delays leave out streams that had already raised a false alarm. A missed shift counts as 1,500 claims.
- Fraud recall falls sharply for the ring because its claims are built to look ordinary. A rollback does not fix that: the current model misses them too.

## Innovation applied

The monitor comes from [Learning to Detect Shifts in Unstructured Data Streams via Monitoring-by-Betting](https://arxiv.org/abs/2610.17399) (Zhou and others, preprint, 2026). After each claim it bets a little on "this claim looks like it came after a shift", using a function learned only from earlier claims. Winnings pile up when a shift is real. Details and the toggle are in [docs/innovation-applied.md](docs/innovation-applied.md).

| Axis | Choice |
|---|---|
| Domain | BFSI: claims fraud triage |
| Run type | Shadow, canary and replay (R5) |
| Primary concept | Drift Detection |
| Secondary concept | Telemetry Tracking |
| Tracking | Data lineage and freshness (T9) |
| Innovation | `inn-2026w52-betting-drift-monitor` |

## How it works

```mermaid
flowchart LR
    C[Claim] --> I[Current model]
    C --> N[Candidate model]
    I & N --> S{Canary slice?}
    S -->|80%| I2[Current model decides]
    S -->|20%| N2[Candidate decides]
    I2 & N2 --> D[Fast track or investigate]
    I & N -->|features and both scores| M[Drift monitor]
    L[Lineage check] -->|fit calibration claims| M
    M -->|alarm| R[Roll back]
    N -->|repeated errors| R
    R -->|named reviewer resumes| S
    D --> T[Chained trace]
    T --> P[Replay]
```

No claim is ever denied automatically. After a rollback the current model decides everything until a named person resumes the canary.

## Run it

Needs Python 3.12 or later. No API keys.

```bash
pip install -e ".[dev]"
canarywatch --out calm run --claims 800               # exit code 0: canary kept
canarywatch --out ring run --shift ring               # exit code 3: rolled back
canarywatch --out ring replay                         # same rollback, from the trace alone
canarywatch --out ring replay --arm control           # when would the KS test have acted?
canarywatch --out ring lineage                        # which data the monitor rests on
canarywatch --out old run --calibration-age 120       # exit code 4: calibration too old
pytest
```

## Limits

- One set of shift sizes. Other sizes could change which monitor wins.
- Claims are independent of each other. Real ones have weekly and seasonal patterns, which would cause extra alarms in every monitor here.
- The false-alarm guarantee holds only as the number of calibration claims grows. 1,000 was enough for these streams, not in general.
- The monitor sees at most three columns at a time, each in a straight line. Changes in spread or in how columns relate can slip through.
- The paper works on text and image embeddings. This project uses 12 numeric columns and does not reproduce its experiments.
- The trace holds claim features. It has no names or claim numbers, but it is still sensitive.
- The paper's authors have not reviewed this implementation.

## More

[SPEC.md](SPEC.md) · [Architecture](docs/architecture.md) · [Threat model](docs/threat-model.md) · [Sandbox verification](docs/sandbox-verification.md)
