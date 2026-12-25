"""Render ledger.json / innovations.json into the marker-bounded README blocks.

Only text between the AI-TRAILS markers is rewritten; everything else is left as is.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def replace_block(text: str, name: str, body: str) -> str:
    start, end = f"<!-- AI-TRAILS:{name}:START -->", f"<!-- AI-TRAILS:{name}:END -->"
    block = f"{start}\n{body.strip()}\n{end}"
    if text.count(start) != text.count(end) or text.count(start) > 1:
        raise SystemExit(f"malformed {name} markers in README.md; refusing to edit")
    if start not in text:
        return text.rstrip() + "\n\n" + block + "\n"
    head, rest = text.split(start, 1)
    _, tail = rest.split(end, 1)
    return head + block + tail


def portfolio(ledger: list[dict]) -> str:
    rows = ["## Portfolio", ""]
    published = [r for r in ledger if r["status"] == "PUBLISHED"]
    if not published:
        return "\n".join([*rows, "No published builds yet."])
    rows += ["| Date | Project | Domain | Innovation | Result | CI |", "|---|---|---|---|---|---|"]
    for r in reversed(published):
        rows.append(
            f"| {r['started_date_local']} | [{cell(r['project_slug'])}]({r['target_url']}) | {r['domain']} "
            f"| `{r['innovation_id']}` | {r.get('innovation_verdict', '-')} | {r['ci_status']} |"
        )
    rows += ["", "All data in every project is synthetic."]
    return "\n".join(rows)


def innovations(reg: dict) -> str:
    rows = ["## Innovation radar", ""]
    if reg["last_digest"]:
        rows += [f"Latest digest: [{reg['last_digest']}]({reg['last_digest']})", ""]
    live = [i for i in reg["items"] if i["status"] != "REJECTED"]
    if not live:
        return "\n".join([*rows, "Nothing indexed yet."])
    rows += ["| Innovation | Pillar | Score | Status |", "|---|---|---|---|"]
    for i in sorted(live, key=lambda x: (x["discovered_week"], x["score"]), reverse=True):
        rows.append(f"| [{cell(i['title'])}]({i['source_url']}) | {i['pillar']} | {i['score']} | {i['status']} |")
    return "\n".join(rows)


def main() -> int:
    readme = ROOT / "README.md"
    text = readme.read_text()
    text = replace_block(text, "PORTFOLIO", portfolio(json.loads((ROOT / "ledger.json").read_text())))
    text = replace_block(text, "INNOVATIONS", innovations(json.loads((ROOT / "innovations.json").read_text())))
    readme.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
