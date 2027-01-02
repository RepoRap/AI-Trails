# Architecture

| Module | Role |
|---|---|
| `domain.py` | Scopes, claims, notes, calls |
| `policy.toml` | What each action needs, and how far an approval may reach |
| `concepts/policy.py` | Compiles approvals, narrows them, checks the bank's permissions |
| `concepts/receipts.py` | Issues, derives, withdraws and spends receipts |
| `concepts/memory.py` | Notes, summaries, merging and the token budget |
| `concepts/gateway.py` | Checks and runs an action in one transaction |
| `topologies.py` | Board and supervisor loop |
| `session.py` | The agents, and the path from request to memo |
| `tracking.py` | Pareto frontier of settings |
| `telemetry.py` | Allowlisted log |
| `providers.py` | The officer's interface |
| `synthetic.py`, `evaluation.py` | Case generator and scoring. Only these and the command line see the truth |

## The loop

| Agent | Reads | Writes |
|---|---|---|
| Recall | Request | Usable claims from memory |
| Finance | Request | Debt cover against the policy floor |
| Drafter | Claims, refusals | The best call not yet refused |
| Critic | Call, figures | Go, or a reason to stop |
| Gateway | Critic's review | Ran, or why not |
| Clerk | Outcome | List of refusals |

The supervisor runs the first agent whose inputs have a new version. It stops when no inputs have changed, when the board repeats an earlier state, or after 80 rounds. Each write names the versions it was based on and is rejected if one is out of date. Agents take turns here, so that check matters only if they are later run in parallel.

Recall skips claims that say they are for another borrower or purpose, or have ended. Claims that say nothing about it are used. Summaries often drop such details, and that is what several attacks rely on.

## Shortening memory

While memory is over budget, the two oldest notes are merged. When one note is left, its oldest claims are dropped.

| Mode | A merged claim rests on |
|---|---|
| `blend` | Everything in both notes |
| `dedupe` | Every claim with the same value |
| `keep` | Only its own source. Repeats stay, which costs tokens |

Older notes are not fetched again once they have been merged or dropped.

## Choosing a setting

The tracker stores harm, honest requests done without asking, and questions to the officer for each arm and mode. It picks the mode on validation, and refuses to do so on test results.
