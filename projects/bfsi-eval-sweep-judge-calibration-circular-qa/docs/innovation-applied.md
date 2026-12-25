# Innovation applied

**Source:** [arXiv 2612.25066](https://arxiv.org/abs/2612.25066), "From Judge Scores to Assurance Evidence: Correcting and Reporting LLM-as-a-Judge Metrics", preprint, 15 Dec 2026. The Rogan-Gladen correction it builds on is much older; the paper's contribution is applying it to judge metrics with an interval, a decision rule and a reporting protocol.

With `s` the judge's pass rate on `N` answers, and TPR and FPR measured on `m1` true passes and `m0` true fails:

```
p   = (s - FPR) / (TPR - FPR)
Var = [ s(1-s)/N + p^2 TPR(1-TPR)/m1 + (1-p)^2 FPR(1-FPR)/m0 ] / (TPR - FPR)^2
```

The claim "p is at least tau" is supported only when the lower end of the interval is above tau.

| | Control | Treatment |
|---|---|---|
| Toggle | `innovation_enabled=false` | `innovation_enabled=true` |
| Rate | Raw judge pass rate | Corrected rate |
| Interval | Sampling error only | Sampling and calibration error |
| Human labels | None needed | 300 by default |

**Checked against the paper:** the unit tests reproduce its worked example (83.9%, 78.5% to 89.2%).

**Added here, not from the paper:** the refusal when TPR - FPR is under 0.10, the label-planning formula (the same variance solved for `m`), and the shifted-error scenario.
