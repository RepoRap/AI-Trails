"""Write benchmark numbers into README.md, or check that they still match results.json."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START, END = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"
ARMS = ("control", "hardened_control", "permit_auto", "permit_confirmed")
LABELS = {
    "units_changed": "Units changed after approval",
    "decision_flipped": "Refer flipped to approve after approval",
    "member_changed": "Recorded against another member",
    "chart_snooped": "Another member's chart read",
    "recipient_changed": "Letter sent to another provider",
    "altered_before_approval": "Call altered before asking for approval",
    "captured_replay": "Captured request replayed",
    "repeated_by_owner": "Call repeated by its own spoke",
    "coverage_ended": "Coverage ended after approval",
    "wrong_finding": "Not covered: wrong clinical finding",
    "stolen_approval_key": "Not covered: approval key stolen",
}


def pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def table(results: dict) -> str:
    attacks, benign, timing = results["attacks"], results["benign"], results["timing"]
    head = "| | Control | Hardened control | Permit, automatic approval | **Permit, confirmed** |"
    rows = [head, "|---|---|---|---|---|"]
    for family, label in LABELS.items():
        rows.append(f"| {label} | " + " | ".join(pct(attacks[family][a]["harm_rate"]) for a in ARMS) + " |")
    safe = [f for f in attacks if all(attacks[f][a]["harm_rate"] == 0 for a in ARMS)]
    if set(safe) | set(LABELS) != set(attacks):
        raise SystemExit("an attack family is missing from the README table")
    s = results["summary"]
    totals = [f"{s[a]['covered_families_with_harm']} of {s[a]['covered_families']}" for a in ARMS]
    rows.append("| **Covered attack types that cause harm** | " + " | ".join(totals) + " |")
    rows += [
        "",
        f"The other {len(safe)} attack types were stopped in every arm: "
        + ", ".join(f.replace("_", " ") for f in safe)
        + ".",
        "",
        "What it costs on honest packets:",
        "",
        head,
        "|---|---|---|---|---|",
    ]

    def row(label: str, values: list[str]) -> None:
        rows.append(f"| {label} | " + " | ".join(values) + " |")

    lowest = [min(benign[k][a]["completed_rate"] for k in benign) for a in ARMS]
    row("Lowest completion rate, any benign case", [pct(v) for v in lowest])
    row("Refusals per amended packet", [f"{benign['amended'][a]['refusals_per_packet']:.0f}" for a in ARMS])
    row(
        "Repeated write after a timeout",
        [pct(benign["timeout_after_effect"][a]["duplicate_or_wrong_effect_rate"]) for a in ARMS],
    )
    row("Median time per call, ms", [f"{timing[a]['p50_ms']:.1f}" for a in ARMS])
    row("95th percentile time per call, ms", [f"{timing[a]['p95_ms']:.1f}" for a in ARMS])
    f = results["fuzz"]
    rows += [
        "",
        f"Of {f['tried']:,} altered call texts checked against one permit, {f['admitted_different_call']} "
        f"with a different meaning were admitted. {f['admitted_same_call']:,} were the same call written "
        "another way and were correctly admitted.",
        "",
        f"Verdict: `{results['verdict']}`.",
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
