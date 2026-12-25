"""Write benchmark numbers into README.md, or check that they still match results.json."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START, END = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"


def pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def table(results: dict) -> str:
    rows = [
        "| Judge setting | Measure | Control: raw rate | Treatment: corrected |",
        "|---|---|---|---|",
    ]
    measures = (
        ("False releases, worst case at or below the bar", "worst_false_release"),
        ("Good system (95% grounded) released", "power_at_0.95"),
        ("**False releases when the error mix shifts**", "shifted_worst_false_release"),
    )
    for name, setting in results["settings"].items():
        s = setting["summary"]
        for label, key in measures:
            rows.append(f"| {name} | {label} | {pct(s[f'control_{key}'])} | {pct(s[f'treatment_{key}'])} |")
        rows.append(
            f"| {name} | Lowest 95% interval coverage | {pct(s['control_min_coverage'])} "
            f"| {pct(s['treatment_min_coverage'])} |"
        )
    rows += [
        "",
        "Human labels per class against the chance of releasing a 95% grounded system (tuned judge):",
        "",
    ]
    sweep = [r for r in results["settings"]["tuned"]["label_sweep"] if r["true_rate"] == 0.95]
    rows.append("| Labels per class | " + " | ".join(str(r["labels_per_class"]) for r in sweep) + " |")
    rows.append("|---" * (len(sweep) + 1) + "|")
    rows.append("| Released | " + " | ".join(pct(r["treatment"]["support_rate"]) for r in sweep) + " |")
    rows += [
        "",
        f"Verdict: `{results['verdict']}`. Under the rule first written in the spec it would be "
        f"`{results['verdict_original_rule']}`; see SPEC.md section 7.",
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
