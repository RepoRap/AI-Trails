# Innovation applied

**Source:** [arXiv 2611.02498](https://arxiv.org/abs/2611.02498), "Semantic Caches for LLM Web Services Leave Their Error Budget Unspent", Cui, Ma and Tang, preprint, 2026.

## 1. Rule

```
served error of a bin  = 0.8 * requests in bin * estimated wrong share / all requests
open the most low-risk bins such that
    sum of served error + 1.5 * its standard error  <=  0.75 * 2% * throttle
throttle = 1 + (allowed so far - spent so far) / allowance for 1,500 requests, kept between 0.25 and 1
spent    = max(errors the model expects, 4 * wrong answers found by audits)
```

Each audited error stands for four unaudited ones, because 20% of possible reuses are audited and 80% are served.

## 2. Toggle

| | Control | Treatment |
|---|---|---|
| Setting | `innovation_enabled=false` | `innovation_enabled=true` |
| Reuse when | Similarity is at least 0.90 | The risk bin is open and the request is not drawn for audit |
| Learns from outcomes | No | Yes |
| Knows its own error rate | No | Estimates it from audits |

## 3. Same as the paper

48 risk bins, a decision every 100 requests, the 20% audit rate, 75% target share, 1.5 bound width, prior strength 4, three bins at most per opening step, 3,000-request memory, ledger and its limits, free labels from ordinary calls, and pooled curves for notes with little history.

## 4. Different from the paper

- **Risk score.** The paper derives it from a bound this project did not have in full. Here it is the estimated chance of a wrong answer, from a logistic curve for the stored note or for its code, whichever is lower.
- **Prior.** The paper gives pooled curves a smaller share of the budget (0.65). This risk score has no budget term, so that setting has no counterpart.
- **Groups.** The paper groups paraphrases as they arrive. Here all notes with the same code form a group.
- **Storing notes.** A confirmed answer is stored again only if similarity is below 0.90. This is a reading of the paper's admission setting.
- **Side of the body.** Notes naming different sides are never compared. Every arm has this.
- **Budgets per hospital.** The paper leaves this open. Here each hospital has a separate cache and controller, so each one pays for its own start-up. The benchmark uses one hospital per stream and does not measure that cost.
- **Data.** Short generated notes and a hashed embedding, not the paper's public query sets.

The paper was read through an automated summary of the PDF. Formulas and settings were taken from that summary and not checked against the PDF line by line.

## 5. Why it did not pay off here

About a quarter of the notes are word-for-word repeats, which the simplest cache reuses for free. The controller audits a fifth of them, and its risk score does not always rank them as the safest. The extra reuse it finds among similar notes roughly makes up for that loss but no more. With 3% repeats the balance turns: it saved 15.7% of calls against 9.3% for the tuned cut-off.

Skipping audits for identical text recovers the savings and gives up the only signal that a stored answer has gone stale. A lower audit rate for repeats would sit in between. It was not tested.
