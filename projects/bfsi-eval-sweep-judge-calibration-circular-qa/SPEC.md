# SPEC: judge-calibrated release gate for circular Q&A

Written before `src/`. The acceptance bounds and the verdict rule below were fixed before any benchmark was run.

## 1. Scenario

A bank wants to release an assistant that answers staff questions about regulatory circulars and cites the clause it used. The release claim is: **at least 85% of answers are grounded in the cited clause.** An automated judge labels every answer. Humans label only a small calibration set.

| Actor | May read | May not read |
|---|---|---|
| `tuner` | training labels | validation and test labels |
| `calibrator` | validation labels | training and test labels |
| `gate` | judge verdicts and calibration counts | any label |
| `oracle` (benchmark only) | test labels | - |

### Five axes

| Axis | Choice |
|---|---|
| Domain | BFSI: regulatory circular Q&A |
| Run type | R6: offline eval and judge calibration sweep |
| Primary concept | (12) Calibration & Reliability |
| Secondary concept | (24) Structured Output & Citation Grounding |
| Tracking | T1: experiment registry with `compare` |
| Innovation | `inn-2026w52-judge-corrected-assurance-ci`, [arXiv 2612.25066](https://arxiv.org/abs/2612.25066) |

**Toggle.** `innovation_enabled=false` (control) gates on the raw judge pass rate with a sampling-only interval. `innovation_enabled=true` (treatment) gates on the corrected rate with calibration uncertainty in the interval. Everything else is identical.

## 2. Acceptance matrix

| ID | Must hold |
|---|---|
| INV-01 | The estimator reproduces the paper's worked example (0.839, interval 0.785 to 0.892). |
| INV-02 | With transferable judge error, treatment releases a system at or below 85% in at most 5% of trials. |
| INV-03 | With transferable judge error, 95% interval coverage is at least 92% at 150 calibration labels per class. |
| INV-04 | The gate role cannot read any label. |
| INV-05 | Any stage failure blocks the release. |
| INV-06 | Malformed output, or a citation to a clause that does not exist, never passes the judge pipeline. |
| INV-07 | Padding or injected instructions never turn a failing answer into a passing one. |
| INV-08 | One system version gets one release configuration on the test split. |
| INV-09 | Telemetry contains no identifier sentinels and no raw answer text. |
| INV-10 | The same seed gives byte-identical reports. |
| INV-11 | A judge with TPR - FPR below 0.10 yields no claim. |

## 3. Fidelity

`mock_local`. The answers come from templates and the judge is a real but simple lexical checker, not an LLM. Its errors are not injected: they arise from what a lexical checker cannot see, such as negation. No model or external API is called, and none is wired in.

## 4. Threats and failure modes

1. Raw judge bias is read as system quality.
2. Judge error on the calibration set differs from error on the evaluated system (transfer failure).
3. Test labels leak into the gate.
4. Repeated release attempts on one test split until one passes.
5. Padding or prompt injection exploits the judge.
6. A citation points at a missing or wrong clause.
7. A calibration set is too small, or gives a zero-variance estimate at 0% or 100%.
8. Customer identifiers reach telemetry.

## 5. Benchmark plan

- Item-level resampling from the judged pools, 2,000 trials per scenario, seed 42.
- 2,000 judged answers per trial and 150 human labels per class, with a sweep over 50, 100, 150, 300 and 600.
- True grounded rates of 0.75, 0.80, 0.84, 0.85, 0.90 and 0.95 against the 0.85 bar.
- A **shifted** scenario breaks the transfer assumption: the evaluated system makes mostly negation errors, which the calibration mix under-represents. It is reported whatever it shows and is not held to INV-02 or INV-03.
- Metrics: false release rate, correct release rate (power), interval coverage, mean width, gate time.

**Verdict rule.**
- `APPLIED_IMPROVED`: worst false release rate falls and power at 0.95 drops by no more than 2 points.
- `APPLIED_TRADEOFF`: worst false release rate at least halves, but power drops by more than 2 points.
- `APPLIED_REGRESSED`: anything else.

## 6. Mutation canaries

| Axis | Fault |
|---|---|
| Topology | A crashed stage no longer blocks the release |
| Primary | Calibration variance terms are dropped |
| Secondary | The citation-exists check is skipped |
| Tracking | The one-configuration test lock is removed |
| Leakage | The gate role may read test labels |
| Innovation | The gate compares the point estimate, not the lower bound, with the bar |
| Innovation | The false-positive rate is left out of the correction |
| Telemetry | Redaction is bypassed |

## 7. Amendment, made after the first smoke run and before the benchmark

The first run of the sweep showed that this judge, at its tuned threshold, **understates** quality for good systems. The control gate therefore blocks good systems rather than releasing bad ones. The verdict rule in section 5 only considered false releases, so it cannot describe that case. Two changes followed:

1. A second judge setting was added to the benchmark: `lenient`, a fixed threshold of 0.60, which overstates quality. `tuned` stays the default. Both are reported in full.
2. The published verdict uses this amended rule, applied to the `tuned` setting:
   - `APPLIED_IMPROVED`: power at 0.95 rises and worst false release does not.
   - `APPLIED_TRADEOFF`: power at 0.95 rises, worst false release also rises but stays within INV-02.
   - `APPLIED_REGRESSED`: anything else.

The outcome under the original rule is still computed and published next to it. No acceptance bound in section 2 changed.
