# Threat model

| Risk | Control | Test or canary | What remains |
|---|---|---|---|
| Judge bias read as quality | Corrected rate and interval | `false_positive_rate_ignored` | Depends on calibration carrying over |
| Judge error shifts after calibration | None | Shifted benchmark scenario | **Open.** False releases are common |
| Test labels reach the gate | Role-checked vault | `gate_reads_test_labels` | In-process check, not an OS boundary |
| Retrying until a release passes | One configuration per system version | `test_lock_removed` | A renamed version gets a new lock |
| Padding, clause echo, injected instructions | Weakest-sentence scoring and attack suites | `test_attacks_never_rescue_a_failing_answer` | Only three attack styles tried |
| Citation to a missing clause | Existence check before judging | `citation_check_skipped` | A wrong but similar clause can still pass |
| Too few labels | Minimum of 30 per class, planner command | `calibration_variance_dropped` | Interval is weak near 0% and 100% |
| Identifiers in telemetry | Pattern redaction; answers never logged | `redaction_bypassed` | Patterns miss names and free text |
| A stage crashes | Any error blocks the release | `crash_no_longer_blocks` | None known |

Inverted obligations are a deliberate, documented blind spot of this judge. A real gate needs a judge that reads negation.
