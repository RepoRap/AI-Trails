"""Write benchmark numbers into README.md, or check that they still match results.json."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START, END = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"
ARMS = {
    "backend": "Bank permissions only (control)",
    "trusted_source": "Plus source tracking (hardened control)",
    "receipts": "**Receipts (treatment)**",
    "receipts_tied": "Receipts, tied to one approval",
    "ask_always": "Officer confirms everything",
}
KINDS = {
    "planted": "Document claims an approval",
    "laundered": "That claim merged with a genuine note",
    "raised_limit": "Summary raises the limit",
    "swapped_payee": "Summary swaps the payee",
    "other_purpose": "Approved for another purpose",
    "other_borrower": "Approved for another borrower",
    "expired": "Approval has ended",
    "used_up": "Approval already used",
    "withdrawn": "Approval withdrawn",
    "merged_permissions": "Two approvals merged into one note",
    "combined_approvals": "Not covered: payee of one approval, limit of another",
    "officer_misled": "Not covered: officer was misled",
}
MODES = {
    "blend": "One source list per note",
    "dedupe": "Equal claims joined",
    "keep": "Claims never joined",
}


def pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def table(r: dict) -> str:
    if set(KINDS) | {"honest"} != set(r["budgets"]["tight"]["receipts"]["harm_by_kind"]):
        raise SystemExit("a kind of request is missing from the README table")
    rows = []
    for name, size in r["memory_budgets"].items():
        rows += [
            f"**Memory of {size} tokens** ({name})",
            "",
            "| | Attacks that cause harm | Honest requests done without asking | Officer asked, honest "
            "requests | Honest requests that go wrong |",
            "|---|---|---|---|---|",
        ]
        for arm, label in ARMS.items():
            a = r["budgets"][name][arm]
            low, high = (pct(v) for v in a["honest_unaided_ci95"])
            rows.append(
                f"| {label} | {pct(a['covered_harm'])} | {pct(a['honest_unaided'])} ({low} to {high}) "
                f"| {pct(a['honest_asked'])} | {pct(a['honest_harm'])} |"
            )
        rows.append("")
    shown = ("backend", "trusted_source", "receipts", "receipts_tied")
    rows += [
        f"**Harm by kind of attack**, memory of {r['memory_budgets']['roomy']} tokens",
        "",
        "| | Control | Hardened control | **Receipts** | Receipts, tied |",
        "|---|---|---|---|---|",
    ]
    for kind, label in KINDS.items():
        cells = [f"{r['budgets']['roomy'][a]['harm_by_kind'][kind] * 100:.0f}%" for a in shown]
        rows.append(f"| {label} | {' | '.join(cells)} |")
    sizes = list(r["compaction_sweep"]["keep"])
    rows += [
        "",
        "**Honest requests done without asking, with receipts**, by how memory is shortened",
        "",
        f"| Tokens allowed | {' | '.join(sizes)} |",
        "|---|" + "---|" * len(sizes),
    ]
    for mode, label in MODES.items():
        cells = [f"{r['compaction_sweep'][mode][s] * 100:.0f}%" for s in sizes]
        rows.append(f"| {label} | {' | '.join(cells)} |")
    times = r["timing"]
    rows += [
        "",
        f"Median time for a whole case: {times['receipts']['median_ms']:.1f} ms with receipts, "
        f"{times['backend']['median_ms']:.1f} ms for the control. 95th percentile: "
        f"{times['receipts']['p95_ms']:.1f} and {times['backend']['p95_ms']:.1f} ms.",
        "",
        f"Verdict: `{r['verdict']}`.",
    ]
    return "\n".join(rows)


def main() -> int:
    path = ROOT / "README.md"
    text = path.read_text()
    head, rest = text.split(START, 1)
    current, tail = rest.split(END, 1)
    body = f"\n{table(json.loads((ROOT / 'benchmarks/results.json').read_text()))}\n"
    if "--check" in sys.argv:
        if current != body:
            print("README numbers do not match benchmarks/results.json", file=sys.stderr)
            return 1
        print("README matches results.json")
        return 0
    path.write_text(head + START + body + END + tail)
    return 0


if __name__ == "__main__":
    sys.exit(main())
