# Threat model

**Attacker:** controls one spoke and its key, can replay what it has seen, and can write text into a clinical note.
**Trusted:** the gateway, the approval server, the hub, the reviewer and the tools.

| Threat | Defence | Tested by |
|---|---|---|
| Call changed after approval | Digest of the whole call in the permit | `test_covered_attack_is_stopped_for_the_right_reason` |
| Call changed before approval | Reviewer's plan, one use per entry | same; automatic approval fails here by design |
| Replay or repeat | Permit number stored once | `test_two_gateways_racing_run_the_call_once` |
| Another spoke's credential | Request signed by the credential's owner | `test_borrowed_credential_is_refused` |
| Widened scope, other audience | Chain verification | `test_scope_cannot_widen`, `test_other_audience_is_refused` |
| Coverage ends after approval | Record digest in the permit | `test_coverage_change_after_approval_is_refused` |
| Instructions in a note | The spoke that reads notes cannot write, and returns only fixed values | `test_only_closed_findings_cross_the_boundary` |
| Ambiguous JSON | Duplicate keys, floats and odd paths are refused, not repaired | `test_ambiguous_calls_are_refused` |
| Edited log | Signed, chained receipts | `test_edited_log_is_detected` |
| Identifiers in telemetry | Field allowlist | `test_telemetry_holds_no_identifiers` |

## Not defended

- **Wrong finding.** A compromised clinical spoke can report "met" for everything. The format allows it, the reviewer confirms it, and the approval goes through.
- **Stolen approval key.** The thief is still limited to the role of a spoke whose key they also hold.
- A compromised hub, gateway or tool, and denial of service.

`test_known_limits_stay_visible` fails if either of the first two stops being true.
