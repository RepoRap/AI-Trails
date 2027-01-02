# Innovation applied

**Source:** [arXiv 2612.40629](https://arxiv.org/abs/2612.40629), "Memory Is Not Permission: Guarding Tool Calls Driven by Agent Long-term Memory", Cheng Liu, Xingyu Li and Xiaolei Liu, preprint, 24 December 2026. The paper calls the method ATLAS-Scope.

## 1. Rule

```
scope(receipt)  = tool, argument, allowed value, borrower, purpose, first and last day
scope(merged)  is contained in  scope(source 1) ∩ scope(source 2) ∩ ...
uses(merged)   =  the smallest number of uses left among the sources
no receipt on any one source  ->  no receipt on the result
```

An action runs only if every sensitive argument has a receipt that covers it now, and no receipt it came from has been withdrawn or used up.

## 2. Toggle

| | Control | Treatment |
|---|---|---|
| Setting | `--innovation-enabled false`, arm `backend` | `--innovation-enabled true`, arm `receipts` |
| Bank permissions checked | Yes | Yes |
| Receipt for each sensitive value | No | Yes |
| Memory, agents, compaction, request | Same | Same |

## 3. Same as the paper

One receipt per argument, intersection on merging, fallback to all sources when a claim's own sources are not recorded, withdrawal that reaches every descendant, uses taken from the whole family at once, a fresh check when the action runs, another attempt using authorized values after a refusal, and no authority from text that merely looks like a receipt.

## 4. Different from the paper

- **Compiling approvals.** The paper has a strict mode, where the user confirms each receipt, and an assisted mode for explicit wording. Here only the second exists, with one fixed sentence form.
- **Which memories count.** The paper traces every memory that could have influenced a value. Here the drafter names the claim it used and that one is checked. A value is only as good as the receipt on that claim, so an unmentioned source cannot widen anything.
- **Borrower.** Added to the scope, as part of the task.
- **Signature.** Each receipt carries a keyed hash over its limits and sources.
- **Compaction modes and the `receipts_tied` arm** are this project's own.
- **Data.** Generated cases and scripted agents, not AgentDojo or τ-bench.

The paper was read through automated summaries of its web version, not line by line. Nothing in them covered combining two approvals in one call, or the effect of shortening memory on genuine approvals. The paper may still mention either.

## 5. What it showed here

**Shortening memory.** Intersection is safe, and it is also unforgiving. An approval joined with an invoice that names the same supplier rests on a source without a receipt, so it is lost. Two genuine approvals of the same supplier for different purposes cancel each other out. Keeping claims apart avoids both and costs tokens, yet it still did best at every budget tried, including the smallest.

**Combining approvals.** Approval 1 allows 60 lakh to one supplier. Approval 2 allows 10 lakh to another, for the same borrower and purpose. Each value in "60 lakh to the second supplier" has a valid receipt. In the benchmark it also happened in a few honest cases. `receipts_tied` asks for one approval behind all values.
