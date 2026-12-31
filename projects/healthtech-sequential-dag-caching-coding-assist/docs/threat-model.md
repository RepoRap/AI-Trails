# Threat model

**Trusted:** the pipeline, its journal and the human coder.
**Not trusted:** note text, the coder's answers, and the similarity search.

| Threat | Defence | Tested by |
|---|---|---|
| Answer reused across hospitals | Separate cache per hospital | `test_answers_do_not_cross_hospitals` |
| Answer reused after a code-set update | Version is part of the cache scope | `test_answers_do_not_cross_code_set_versions` |
| Left and right confused | Never compared; final check on every answer | `test_look_alike_side_is_never_reused`, `test_wrong_side_from_the_coder_is_caught` |
| Identifiers sent, stored or logged | Removed first; doubtful notes go to a person | `test_identifiers_reach_neither_coder_nor_disk` |
| Identifiers hidden with odd characters | Text is normalised first | `test_disguised_identifiers_are_removed` |
| Patient's name is a clinical word | Refused | `test_name_that_is_a_clinical_word_is_refused` |
| Coder is down | Goes to a person, never to an unchecked cached answer | `test_coder_outage_goes_to_a_person` |
| Crash midway | Journal and replay | `test_resume_after_any_stage` |
| Request number reused for another note | Refused | `test_request_id_cannot_be_reused_for_another_note` |
| Audit costs hidden | Audits are counted as calls | `test_audits_are_paid_for` |
| Instructions inside a note | Text is only parsed, never obeyed | `test_text_that_asks_to_be_cached_is_only_text` |

The last test covers this rule-based coder only. A language model could be steered by note text, and the cache would then repeat its answer.

## Not defended

- **A coder that is wrong.** The cache repeats its mistakes.
- **Errors concentrated in one kind of note.** The budget is pooled. The README shows the split between two broad kinds.
- **Names of other people** written without a title, such as a relative, and names misspelt in the note.
- **Anyone with access to the journal file.** It holds de-identified notes and codes, unencrypted. De-identified is not anonymous.
- **Predictable audits.** The draw uses a fixed demo value. Use a secret one in real use, or someone could work out which requests are never checked.
