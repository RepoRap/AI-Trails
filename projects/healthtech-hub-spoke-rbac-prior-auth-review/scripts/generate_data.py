"""Write or check the manifest of the seeded synthetic packets, and a small readable sample."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from permithub.synthetic import SEED, SIZES, generate  # noqa: E402

MANIFEST = ROOT / "data/manifest.json"
SAMPLE = ROOT / "data/sample_train.json"


def dump(split: str, limit: int | None = None) -> str:
    return json.dumps([c.model_dump() for c in generate(split)[:limit]], indent=1, sort_keys=True) + "\n"


def build() -> dict[str, object]:
    splits = {
        s: {
            "packets": n,
            "approve": sum(c.truth.decision == "approve" for c in generate(s)),
            "sha256": hashlib.sha256(dump(s).encode()).hexdigest(),
        }
        for s, n in SIZES.items()
    }
    return {
        "seed": SEED,
        "splits": splits,
        "sample_sha256": hashlib.sha256(dump("train", 5).encode()).hexdigest(),
    }


def main() -> int:
    manifest = build()
    if "--check" in sys.argv:
        same = json.loads(MANIFEST.read_text()) == manifest
        sample = hashlib.sha256(SAMPLE.read_bytes()).hexdigest() == manifest["sample_sha256"]
        print("data matches manifest" if same and sample else "data does not match manifest")
        return 0 if same and sample else 1
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n")
    SAMPLE.write_text(dump("train", 5))
    return 0


if __name__ == "__main__":
    sys.exit(main())
