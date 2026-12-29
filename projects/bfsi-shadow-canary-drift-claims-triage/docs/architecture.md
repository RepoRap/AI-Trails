# Architecture

| Module | Role |
|---|---|
| `domain.py` | Claim and decision types, column order, keyed claim references |
| `providers.py` | The two triage models, and a wrapper that makes one fail or change |
| `concepts/learning.py` | Logistic regression and the search for where a shift began |
| `concepts/monitors.py` | Betting monitor, KS test, PSI |
| `topologies.py` | Splitter, shadow scoring, rollback, resume, replay |
| `tracking.py` | Which data each monitor rests on, and whether it is fit for use |
| `telemetry.py` | Allowlisted telemetry and the chained trace |
| `synthetic.py` | Claim generator and shifts |

## One claim

1. A claim number seen before gets its earlier answer and goes no further.
2. Both models score the claim. If the candidate fails, the current model decides.
3. A keyed hash of the claim number picks the deciding model.
4. The claim is answered using the state from before it arrived.
5. The monitor sees the ten features and both scores. An alarm, or three candidate errors in 50 claims, rolls back from the next claim on.
6. The step is added to the trace.

## Which data feeds what

| Data | Used for |
|---|---|
| Training claims | Both models; scaling of the monitor's columns |
| Calibration claims | The payoff's centre; the reference sample for KS and PSI. Never used for learning |
| Stream | The function the monitor bets with, always from earlier claims |

Claims whose candidate score is missing are not shown to the monitor. If failures depend on the kind of claim, the monitor's view is skewed until the error limit trips.

The two models do not generate text, so telemetry uses its own `claims.*` names and not the OpenTelemetry `gen_ai.*` ones.
