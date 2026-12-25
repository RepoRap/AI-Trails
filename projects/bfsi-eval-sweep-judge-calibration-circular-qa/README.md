# Judge-calibrated release gate for regulatory Q&A

A release gate for an assistant that answers questions about regulatory circulars. An automated judge scores the answers, and the gate corrects the judge's pass rate for the judge's own mistakes before it accepts the claim "at least 85% of answers are grounded in the cited clause".

**Main findings**

- When the judge makes the same kinds of mistakes on new answers as it did during calibration, the correction works: false releases stay under 5% and the interval covers the truth about 95% of the time.
- When the assistant starts making a different kind of mistake, **the corrected gate fails badly and gives no warning.** Recalibrate on answers from the system you are about to release.

Everything here is synthetic. The judge is a simple word-overlap checker, not an LLM, so the numbers show how the method behaves, not how any real model performs.

## Results

2,000 simulated release decisions per cell, 2,000 judged answers and 150 human labels per class in each.

<!-- RESULTS:START -->
| Judge setting | Measure | Control: raw rate | Treatment: corrected |
|---|---|---|---|
| tuned | False releases, worst case at or below the bar | 0.0% | 1.8% |
| tuned | Good system (95% grounded) released | 0.0% | 76.8% |
| tuned | **False releases when the error mix shifts** | 0.0% | 85.0% |
| tuned | Lowest 95% interval coverage | 0.0% | 94.8% |
| lenient | False releases, worst case at or below the bar | 100.0% | 3.9% |
| lenient | Good system (95% grounded) released | 100.0% | 100.0% |
| lenient | **False releases when the error mix shifts** | 100.0% | 100.0% |
| lenient | Lowest 95% interval coverage | 0.0% | 94.8% |

Human labels per class against the chance of releasing a 95% grounded system (tuned judge):

| Labels per class | 50 | 100 | 150 | 300 | 600 |
|---|---|---|---|---|---|
| Released | 21.1% | 55.4% | 77.0% | 97.1% | 99.9% |

Verdict: `APPLIED_TRADEOFF`. Under the rule first written in the spec it would be `APPLIED_REGRESSED`; see SPEC.md section 7.
<!-- RESULTS:END -->

- **tuned** is the default judge threshold, chosen on training data. It is harsh on paraphrases, so the raw rate reads low and the uncorrected gate blocks good systems.
- **lenient** accepts loosely matching answers, so the raw rate reads high and the uncorrected gate releases bad systems. It was added after the first run; SPEC.md section 7 explains why.
- The shifted mix has mostly inverted obligations ("shall not" for "shall"), which this judge cannot see and the calibration set under-represents.

## Innovation applied

The correction is from [From Judge Scores to Assurance Evidence](https://arxiv.org/abs/2612.25066) (Rizzuto and others, preprint, 15 Dec 2026). Details and the toggle are in [docs/innovation-applied.md](docs/innovation-applied.md).

| Axis | Choice |
|---|---|
| Domain | BFSI: regulatory circular Q&A |
| Run type | Offline eval and judge calibration sweep (R6) |
| Primary concept | Calibration & Reliability |
| Secondary concept | Structured Output & Citation Grounding |
| Tracking | Experiment registry with run comparison (T1) |
| Innovation | `inn-2026w52-judge-corrected-assurance-ci` |

## How it works

```mermaid
flowchart LR
    T[Training labels] --> TH[Pick judge threshold]
    V[Validation labels] --> CAL[Measure judge error rates]
    TH --> CAL
    A[Assistant answers] --> S[Check structure and citation]
    S --> J[Judge]
    TH --> J
    J --> C[Correct the pass rate]
    CAL --> C
    G[Attack suites on the judge] --> D{Release?}
    C --> D
    D -->|lower bound above the bar| R[Release]
    D -->|otherwise, or any crash| B[Block]
```

## Run it

Needs Python 3.12 or later. No API keys.

```bash
pip install -e ".[dev]"
judgegate evaluate --system assistant-strong            # shadow run, corrected gate
judgegate evaluate --system assistant-strong --control  # same answers, uncorrected gate
judgegate evaluate --system assistant-weak --release    # request a release; exit code 3 means blocked
judgegate runs
judgegate compare <run-id> <run-id>
judgegate plan --tpr 0.9 --fpr 0.2 --rate 0.85 --half-width 0.05
pytest
```

Each assistant version gets one release configuration on the test data. Asking again with different settings is refused with exit code 4.

## Limits

- The correction cannot detect that its own assumption has broken. No check in this project does either.
- More labels do not fix a small mismatch between calibration and test data. With 600 labels per class the tuned judge's interval coverage slips to 92-93%, because the narrower interval no longer hides that mismatch.
- The interval is approximate. It is least reliable with few labels or a judge close to 0% or 100% on either error rate.
- Answers come from templates, and each label treats answers as independent. Real answers cluster by document, which widens the true uncertainty.
- The paper's authors have not reviewed this implementation.

## More

[SPEC.md](SPEC.md) · [Architecture](docs/architecture.md) · [Threat model](docs/threat-model.md) · [Sandbox verification](docs/sandbox-verification.md)
