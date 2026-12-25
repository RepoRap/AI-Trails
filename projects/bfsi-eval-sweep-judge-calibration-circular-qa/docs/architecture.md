# Architecture

| Module | Job |
|---|---|
| `domain.py` | Generates the synthetic corpus, keeps splits apart, holds labels in a role-checked vault |
| `providers.py` | The offline lexical judge and the interface another judge would implement |
| `concepts/grounding.py` | Output schema and citation checks that run before the judge |
| `concepts/calibration.py` | Correction, interval, claim decision, label planning, agreement metrics |
| `topologies.py` | The sweep: threshold, calibration, attack suites, evaluation, decision |
| `tracking.py` | SQLite run registry and the one-configuration test lock |
| `telemetry.py` | Redacted JSONL events |
| `cli.py` | Commands and exit codes |

**Structure failures count as judge failures.** Malformed output and unknown citations are scored as judge rejections, so the measured error rates describe the whole checking pipeline, not only the judge.

**Shadow runs cannot release.** The control gate can be compared on the same test data in shadow mode, but only a `--release` run can return `RELEASE`, and that run takes the lock.

**The lock is per registry file.** Deleting the SQLite file removes it. A real deployment needs a store that evaluators cannot reset.
