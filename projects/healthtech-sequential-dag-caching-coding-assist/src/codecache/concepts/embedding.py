"""Hashed word and letter-group embedding with inverse document frequency from the training split."""

import hashlib
import math
import re
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache

import numpy as np

from codecache import config
from codecache.domain import Array


@lru_cache(maxsize=200_000)
def _slot(feature: str) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
    return int.from_bytes(digest[:4]) % config.DIMENSIONS, 1.0 if digest[4] & 1 else -1.0


def features(text: str) -> Counter[str]:
    words = re.findall(r"[a-z0-9/-]+", text)
    out: Counter[str] = Counter(f"w:{w}" for w in words)
    out.update(f"b:{a} {b}" for a, b in zip(words, words[1:], strict=False))
    joined = f" {' '.join(words)} "
    out.update(f"c:{joined[i : i + 3]}" for i in range(len(joined) - 2))
    return out


class Embedder:
    def __init__(self, corpus: Iterable[str]) -> None:
        seen: Counter[str] = Counter()
        self._documents = 0
        for text in corpus:
            seen.update(features(text).keys())
            self._documents += 1
        self._seen = seen

    def __call__(self, text: str) -> Array:
        vector = np.zeros(config.DIMENSIONS)
        for feature, count in features(text).items():
            slot, sign = _slot(feature)
            weight = math.log((1 + self._documents) / (1 + self._seen[feature])) + 1
            vector[slot] += sign * math.sqrt(count) * weight * (0.5 if feature[0] == "c" else 1.0)
        norm = float(np.linalg.norm(vector))
        return vector / norm if norm else vector
