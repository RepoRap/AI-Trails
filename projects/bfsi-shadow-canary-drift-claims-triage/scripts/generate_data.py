"""Write or check the manifest of the seeded synthetic claims, and a small readable sample."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from canarywatch.config import CALIBRATION_CLAIMS, SEED  # noqa: E402
from canarywatch.domain import array_digest  # noqa: E402
from canarywatch.synthetic import SHIFTS, SPLITS, generate  # noqa: E402

MANIFEST = ROOT / "data/manifest.json"
SAMPLE = ROOT / "data/sample_train.json"
SIZES = {"train": 6000, "calibration": CALIBRATION_CLAIMS, "validation": 2000, "test": 2000}


def sample() -> str:
    batch = generate("train", 0, SIZES["train"])
    return json.dumps([batch.claim(i).model_dump() for i in range(5)], indent=1, sort_keys=True) + "\n"


def describe(split: str, shift: str | None = None) -> dict[str, object]:
    batch = generate(split, 0, SIZES[split], shift, 500)
    return {
        "claims": len(batch.features),
        "fraud": int(batch.fraud.sum()),
        "sha256": array_digest(batch.features),
    }


def build() -> dict[str, object]:
    numbers = {s: set(generate(s, 0, n).claim_numbers()) for s, n in SIZES.items()}
    if len(set.union(*numbers.values())) != sum(SIZES.values()):
        raise SystemExit("splits overlap")
    return {
        "seed": SEED,
        "note": "stream 0 of each split; other streams differ only in the stream number",
        "splits": {s: describe(s) for s in SPLITS},
        "shifted_test_stream_0": {s: describe("test", s) for s in SHIFTS},
        "sample_sha256": hashlib.sha256(sample().encode()).hexdigest(),
    }


def main() -> int:
    manifest = build()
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
