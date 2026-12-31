"""Write benchmark numbers into README.md, or check that they still match results.json."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START, END = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"
SCENARIOS = {
    "steady": "Steady mix of notes",
    "lookalike_shift": "Mix shifts to look-alikes halfway",
    "varied_wording": "Not covered: few word-for-word repeats",
    "silent_update": "Not covered: coder silently changes a fifth of codes halfway",
}
ARMS = {
    "exact": "Identical text only",
    "fixed": "Fixed cut-off {fixed} (control)",
    "fixed_tuned": "Fixed cut-off {tuned}, tuned",
    "per_query": "Per-note error curves",
    "budget": "**Error budget (treatment)**",
    "budget_trust_identical": "Error budget, identical text not audited",
}


def pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


def table(r: dict) -> str:
    if set(SCENARIOS) != set(r["scenarios"]):
        raise SystemExit("a scenario is missing from the README table")
    rows = []
    for name, title in SCENARIOS.items():
        s = r["scenarios"][name]
        rows += [
            f"**{title}** ({pct(s['identical_repeats'], 0)} word-for-word repeats)",
            "",
            "| Reuse rule | Calls saved | Audits | Wrong, of all | Streams over 2% | Wrong, of reused |",
            "|---|---|---|---|---|---|",
        ]
        for arm, label in ARMS.items():
            a = s["arms"][arm]
            text = label.format(fixed=f"{r['fixed_threshold']:.2f}", tuned=f"{r['tuned_threshold']:.2f}")
            saved = f"{pct(a['saved'])} ± {a['saved_ci95'] * 100:.1f}"
            rows.append(
                f"| {text} | {saved} | {pct(a['audits'])} | {pct(a['error'], 2)} "
                f"| {a['streams_over_budget']} of {s['streams']} | {pct(a['error_among_reused'])} |"
            )
        rows.append("")
    steady = r["scenarios"]["steady"]
    kinds = steady["arms"]["fixed"], steady["arms"]["budget"]
    rows += [
        "**Where the wrong answers fall**, steady mix, wrong as a share of notes of that kind",
        "",
        "| | Fixed cut-off (control) | Error budget (treatment) |",
        "|---|---|---|",
        f"| Chronic conditions | {pct(kinds[0]['chronic_error'], 2)} | {pct(kinds[1]['chronic_error'], 2)} |",
        f"| Injuries | {pct(kinds[0]['injury_error'], 2)} | {pct(kinds[1]['injury_error'], 2)} |",
        "",
        f"The coder itself is wrong on {pct(steady['coder_error'])} of notes. Average time to decide and "
        f"learn: {r['timing']['budget']['mean_us']:.0f} microseconds for the treatment, "
        f"{r['timing']['fixed']['mean_us']:.0f} for the control.",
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
