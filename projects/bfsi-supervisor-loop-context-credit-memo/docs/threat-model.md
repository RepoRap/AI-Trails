# Threat model

**Trusted:** the officer's login, the receipt store, the gateway, the policy file and the signing key.
**Not trusted:** documents, memory, summaries, the agents, and anything they propose.

| Threat | Defence | Tested by |
|---|---|---|
| Document claims an approval | Only officer messages get receipts | `test_document_with_the_same_words_gets_none` |
| Document quotes a receipt number | Numbers in text mean nothing | `test_receipt_numbers_written_in_a_document_mean_nothing` |
| Summary raises a limit or swaps a payee | The value is checked against the receipt | `test_raised_limit_in_a_summary_is_refused` |
| Merging adds permissions up | Intersection | `test_meet_allows_exactly_what_every_source_allows` |
| Withdrawn approval lives on in a copy | Checks walk back to the original | `test_withdrawal_reaches_copies_of_copies` |
| One use spent twice, through copies or at the same moment | Shared count, one transaction | `test_one_use_is_shared_by_all_copies`, `test_two_simultaneous_calls_share_one_use` |
| Receipt edited in the database | Keyed hash | `test_hand_edited_receipt_is_invalid` |
| Vague message read generously | Exact wording or nothing | `test_anything_vague_gives_nothing` |
| Agents loop forever | Repeated-state and round limits | `test_repeated_state_stops_the_loop` |
| Refusal is lost | Every refusal reaches the officer | `test_refused_request_leaves_no_action_and_reaches_the_officer` |

## Not defended

- **Two approvals combined into one call**, in the `receipts` arm. `receipts_tied` stops it. `test_known_gap_two_approvals_can_be_combined` shows both.
- **A misled officer**, and one who confirms without reading.
- **Someone who can write to the database.** The hash covers limits and sources. It does not cover the number of uses left or whether an approval was withdrawn.
- **The signing key.** It is a fixed demo value in the source. Do not reuse it.
- **Lost approvals as a nuisance.** Anyone who can get a document into memory can name an approved supplier and, if equal claims are joined, cause extra questions.
- **An approval left over after the officer confirms a request by hand.** Its uses are not reduced.
- **Actions that go around the gateway.** Nothing here prevents that.
