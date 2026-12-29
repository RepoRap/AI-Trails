# Innovation applied

**Source:** [arXiv 2610.17399](https://arxiv.org/abs/2610.17399), "Learning to Detect Shifts in Unstructured Data Streams via Monitoring-by-Betting", Zhou, Ouyang, Xia, Subbaswamy, Prinster, Saria, Garcia-Agundez, Pollet, Yazdany, Vossler and Feng, preprint, 2026. The underlying theory is [E-detectors](https://arxiv.org/abs/2203.03532v3) (Shin, Ramdas and Rinaldo).

```
payoff   = f(claim) - average of f over the calibration claims
evidence = (1 + evidence) * (1 + 0.5 * payoff)
alarm when evidence >= 2,000
```

If `f` is fixed before the claim is seen and its clean average is known exactly, clean streams run at least 2,000 claims on average before a false alarm. The average is only estimated from calibration claims, so the promise is approximate.

| | Control | Treatment |
|---|---|---|
| Toggle | `innovation_enabled=false` | `innovation_enabled=true` |
| Rule | KS test on the last 200 claims, every 25 claims | Evidence updated on every claim |
| Direction of the shift | Any change in one column | Learned from the stream |
| False-alarm setting | 5% per check; the long-run rate is not controlled | Average claims per false alarm |

**Same as the paper:** the recursion, the centring on calibration claims, the 0.5 bet, a logistic function refitted on guessed before-and-after labels, a search over few columns, and no bets during a burn-in.

**Different from the paper**

- Numeric claim features, not embeddings or concepts proposed by a language model.
- The paper used 30 calibration claims. This project uses 1,000 and measures 30 and 100 as well.
- The function is refitted every 10 claims from the last 800.
- The penalty in the column search was chosen here.
- The baselines differ. The paper compares with monitors built on conformal p-values, not KS or PSI, so these results neither confirm nor contradict its claims.

**Why the silent model change is hard.** It moves only the candidate's score, by about a fifth of its usual spread. The KS test checks that column directly. The betting monitor first has to work out that this column matters.
