"""Validate ledger.json and innovations.json against their schemas (needs jsonschema)."""

import json
import sys
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    for name in ("innovations", "ledger"):
        data = json.loads((ROOT / f"{name}.json").read_text())
        schema = json.loads((ROOT / "schemas" / f"{name}.schema.json").read_text())
        jsonschema.Draft202012Validator(schema).validate(data)
    items = json.loads((ROOT / "innovations.json").read_text())["items"]
    for key in ("id", "title"):
        values = [i[key].lower() for i in items]
        if len(values) != len(set(values)):
            raise SystemExit(f"duplicate innovation {key}")
    print(f"index valid: {len(items)} innovations")
    return 0


if __name__ == "__main__":
    sys.exit(main())
