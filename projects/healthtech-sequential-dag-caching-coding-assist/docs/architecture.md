# Architecture

| Module | Role |
|---|---|
| `domain.py` | Request, decision and result types |
| `catalogue.py` | Vocabulary, invented codes, parser, side-of-body check |
| `concepts/deid.py` | Removes identifiers or refuses the note |
| `concepts/embedding.py` | Hashed word and letter-group vectors |
| `concepts/cache.py` | Stored answers, fixed cut-off, per-note rule |
| `concepts/curves.py` | Chance of a wrong answer by similarity |
| `concepts/surplus.py` | Error-budget controller and ledger |
| `topologies.py` | The six stages, journal and resume |
| `tracking.py` | Calls, tokens, cost and burn rate |
| `telemetry.py` | Allowlisted log |
| `providers.py` | The stand-in coder and a wrapper that makes it fail |
| `synthetic.py` | Note generator |

## Stages

| Stage | Saved to the journal |
|---|---|
| Ingest | Hashed request number, hospital, code-set version, note length |
| Redact | De-identified text, or why it was refused |
| Lookup | Proposed code, similarity, risk bin, and whether to reuse, audit or call |
| Code | The coder's answer and the number of calls |
| Verify | Whether the format and side of body match |
| Emit | Final result, written in one transaction with its cost |

## Resume

The cache and controller live in memory. On opening, the pipeline replays the journal in the order requests reached the cache and makes every decision again. The audit draw is a hash of the request, so it comes out the same. If a replayed decision differs from the saved one, the journal is refused. Stages already saved are read back, so no call is repeated. One call can still be lost: if the process dies after the coder answers but before the answer is saved, that call is made again.

Requests run one at a time. Opening a long journal takes about as long as the original run minus the coder's time.

## Burn rate

`wrong share among audits × reused answers ÷ (2% × requests)`. Above 1 means the budget is being overspent. An alert needs both the last 500 requests and the whole run to be above 1. A rule without audits has no burn rate, and the report says `null`, not zero.
