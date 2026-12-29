# Threat model

**Trusted:** the controller, the current model, the lineage database and the reviewer.
**Not trusted:** the candidate model, incoming claims, and anyone who can edit a stored trace.

| Threat | Defence | Tested by |
|---|---|---|
| Monitor peeks at the claim it bets on | Bet first, learn second | `test_bet_is_fixed_before_the_claim_is_seen` |
| Calibration claims leak into learning | Function built from the stream only | `test_learned_function_does_not_depend_on_calibration` |
| Calibration claims stale, reused from training, or from another feature version | Lineage check before start | `test_data_and_lineage.py` |
| Calibration claim turns up in the stream | Refused | `test_calibration_claim_in_the_stream_is_refused` |
| One odd claim sent many times to force a rollback | Repeats get the first answer | `test_resubmitted_claims_add_no_evidence` |
| Candidate crashes or returns nonsense | Fall back per claim, roll back on repeats | `test_repeated_candidate_errors_roll_back` |
| Canary resumed without a decision | A name is required | `test_only_a_named_reviewer_resumes` |
| Trace edited, cut or reordered | Hash chain with an end marker | `test_edited_trace_is_refused` |
| Trace rewritten with a new chain | Replay recomputes every state | `test_replay_notices_a_resealed_decision` |
| Personal details in logs | Keyed references, field allowlist | `test_logs_hold_no_personal_details` |

## Not defended

- **Shifts the function cannot express**, such as a change in spread.
- **Harmless shifts.** They trigger rollbacks too. A person has to judge.
- **Many different odd claims.** Someone who can file enough of them can force a rollback.
- **A slow attacker** who moves the claims little by little. Nothing here measures that.
- **A trace rewritten together with its features.** To catch that, keep the `trace_seal` from each run somewhere else.
- The reviewer's name is recorded, not verified. The hashing key is a fixed demo value; do not reuse it.
