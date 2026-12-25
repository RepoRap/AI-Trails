"""Write or check the dataset manifest and a small readable sample.

The full pools are regenerated from the seed on every run. Only hashes and a sample are committed.
"""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from judgegate.domain import CORRECT_KINDS, WRONG_KINDS, Corpus, Split, build_corpus, pool_sha256

DATA = Path(__file__).resolve().parents[1] / "data"
SEED, PER_KIND = 42, 400


def split_overlap(corpus: Corpus) -> int:
    """Clauses, circulars or item ids that appear in more than one split."""
    overlap = 0
    keys = {}
    for split, pool in corpus.pools.items():
        keys[split] = {i.item_id for i in pool.items} | {i.circular_id for i in pool.items}
        keys[split] |= {c for i in pool.items for c in i.clauses.values()}
    for a, b in ((Split.TRAIN, Split.VAL), (Split.TRAIN, Split.TEST), (Split.VAL, Split.TEST)):
        overlap += len(keys[a] & keys[b])
    return overlap


def manifest(corpus: Corpus) -> dict[str, object]:
    return {
        "seed": SEED,
        "items_per_kind": PER_KIND,
        "kinds": list(CORRECT_KINDS + WRONG_KINDS),
        "synthetic": True,
        "splits": {
            s.value: {"items": len(p.items), "sha256": pool_sha256(p)} for s, p in corpus.pools.items()
        },
        "split_overlap": split_overlap(corpus),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    corpus = build_corpus(PER_KIND, SEED)
    current = manifest(corpus)
    path = DATA / "manifest.json"
    if args.check:
        if current != json.loads(path.read_text()) or current["split_overlap"] != 0:
            print("dataset does not match the committed manifest", file=sys.stderr)
            return 1
        print("dataset manifest verified")
        return 0
    path.write_text(json.dumps(current, indent=2) + "\n")
    sample = [asdict(i) for i in corpus.pools[Split.TRAIN].items[:25]]
    (DATA / "sample_train.json").write_text(json.dumps(sample, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
