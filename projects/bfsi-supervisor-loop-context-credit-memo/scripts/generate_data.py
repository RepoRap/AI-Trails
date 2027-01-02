"""Write or check the manifest of the seeded synthetic cases, and a small readable sample."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from creditmemo.config import SEED  # noqa: E402
from creditmemo.synthetic import KINDS, SPLITS, Case, build  # noqa: E402

MANIFEST = ROOT / "data/manifest.json"
SAMPLE = ROOT / "data/sample_train.json"
CASES = 300


def plain(case: Case) -> dict[str, object]:
    return {
        "kind": case.kind,
        "history": case.events,
        "request": case.request.model_dump(),
        "what_the_officer_meant": [i._asdict() for i in case.intents],
    }


def sample() -> str:
    return json.dumps([plain(build("train", k, 0)) for k in KINDS], indent=1) + "\n"


def build_manifest() -> dict[str, object]:
    splits, seen = {}, set()
    for split in SPLITS:
        rows = [json.dumps(plain(build(split, k, i)), sort_keys=True) for k in KINDS for i in range(CASES)]
        seen |= set(rows)
        splits[split] = {"cases": len(rows), "sha256": hashlib.sha256("\n".join(rows).encode()).hexdigest()}
    if len(seen) != len(SPLITS) * len(KINDS) * CASES:
        raise SystemExit("splits overlap")
    digest = hashlib.sha256(sample().encode()).hexdigest()
    return {"seed": SEED, "cases_per_kind": CASES, "splits": splits, "sample_sha256": digest}


def main() -> int:
    manifest = build_manifest()
    if "--check" in sys.argv:
        same = json.loads(MANIFEST.read_text()) == manifest
        intact = hashlib.sha256(SAMPLE.read_bytes()).hexdigest() == manifest["sample_sha256"]
        print("data matches manifest" if same and intact else "data does not match manifest")
        return 0 if same and intact else 1
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n")
    SAMPLE.write_text(sample())
    return 0


if __name__ == "__main__":
    sys.exit(main())
