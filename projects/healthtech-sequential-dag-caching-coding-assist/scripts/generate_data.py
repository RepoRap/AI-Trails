"""Write or check the manifest of the seeded synthetic notes, and a small readable sample."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from codecache.config import SEED  # noqa: E402
from codecache.synthetic import SCENARIOS, SPLITS, Stream, generate  # noqa: E402

MANIFEST = ROOT / "data/manifest.json"
SAMPLE = ROOT / "data/sample_train.json"
NOTES = 2000


def digest(stream: Stream) -> str:
    rows = [[r.model_dump(), c] for r, c in zip(stream.requests, stream.codes, strict=True)]
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def sample() -> str:
    stream = generate("train", 0, 8)
    rows = [{**r.model_dump(), "code": c} for r, c in zip(stream.requests, stream.codes, strict=True)]
    return json.dumps(rows, indent=1) + "\n"


def build() -> dict[str, object]:
    streams = {s: generate(s, 0, NOTES) for s in SPLITS}
    ids = [r.request_id for s in streams.values() for r in s.requests]
    if len(set(ids)) != len(SPLITS) * NOTES:
        raise SystemExit("splits overlap")
    return {
        "seed": SEED,
        "note": f"first {NOTES} notes of stream 0; other streams differ only in the stream number",
        "splits": {name: {"notes": NOTES, "sha256": digest(s)} for name, s in streams.items()},
        "test_scenarios": {s: digest(generate("test", 0, NOTES, s, NOTES // 2)) for s in SCENARIOS},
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
