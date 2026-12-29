"""Write benchmark numbers into README.md, or check that they still match results.json."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START, END = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"
ARMS = ("ks", "psi", "ks_tuned", "betting")
HEAD = "| | KS test (control) | PSI | KS test, tuned | **Betting monitor** |"
LABELS = {
    "ring": "Fraud ring appears",
    "template": "New form template",
    "silent_update": "Candidate silently changed",
    "ramp": "Fraud ring grows slowly",
    "spread": "Not covered: more spread, same average",
    "seasonal": "Harmless seasonal change",
}


def pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def table(r: dict) -> str:
    clean, shifts, effects = r["clean"], r["shifts"], r["model_effects"]
    rows = ["**No shift: how often does it raise a false alarm?**", "", HEAD, "|---|---|---|---|---|"]

    def row(label: str, values: list[str]) -> None:
        rows.append(f"| {label} | " + " | ".join(values) + " |")

    row("Claims per false alarm", [f"{clean[a]['claims_per_false_alarm']:,.0f}" for a in ARMS])
    row("95% range", [f"{clean[a]['low_95']:,.0f} to {clean[a]['high_95']:,.0f}" for a in ARMS])
    total = clean["betting"]["streams"] // 2
    early = [1 - shifts["ring"][a]["streams_counted"] / total for a in ARMS]
    row("False alarm within the first 500 claims", [pct(v) for v in early])
    rows += [
        "",
        "**Shift at claim 500: how many claims until the alarm?** Average delay, then share found within "
        "1,500 claims.",
        "",
        HEAD,
        "|---|---|---|---|---|",
    ]
    if set(LABELS) != set(shifts):
        raise SystemExit("a shift is missing from the README table")
    for shift, label in LABELS.items():
        cells = [f"{shifts[shift][a]['mean_delay']:,.0f} ({pct(shifts[shift][a]['found'])})" for a in ARMS]
        row(label, cells)
    rows += [
        "",
        "**Calibration claims and false alarms, betting monitor.** The target is 2,000.",
        "",
        "| Calibration claims | Claims per false alarm | 95% range |",
        "|---|---|---|",
    ]
    for size, v in r["betting_by_calibration_size"].items():
        span = f"{v['low_95']:,.0f} to {v['high_95']:,.0f}"
        rows.append(f"| {int(size):,} | {v['claims_per_false_alarm']:,.0f} | {span} |")
    rows += [
        "",
        "**What each shift does to the models.** Share of fraud sent to an investigator.",
        "",
        "| | Current model | Candidate |",
        "|---|---|---|",
    ]
    for name, label in {"none": "No shift", **LABELS}.items():
        e = effects[name]
        text = label.removeprefix("Not covered: ").capitalize()
        rows.append(f"| {text} | {pct(e['incumbent_recall'])} | {pct(e['candidate_recall'])} |")
    named = shifts["silent_update"]["betting"]["names_moved_column"]
    rows += [
        "",
        f"When the candidate silently changed, the betting monitor's alarm named the candidate's score "
        f"{pct(named)} of the time. For the fraud ring it named garage distance "
        f"{pct(shifts['ring']['betting']['names_moved_column'])} of the time.",
        "",
        f"Average time per claim: {r['timing']['betting']['mean_us']:.0f} microseconds for the betting "
        f"monitor, {r['timing']['ks']['mean_us']:.0f} for the KS test.",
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
