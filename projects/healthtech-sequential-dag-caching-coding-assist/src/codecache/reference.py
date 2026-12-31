"""The embedding fitted on the training split, shared by the pipeline and the benchmark."""

from functools import lru_cache

from codecache.concepts.deid import deidentify
from codecache.concepts.embedding import Embedder
from codecache.synthetic import generate

TRAINING_NOTES = 4000


@lru_cache(maxsize=1)
def embedder() -> Embedder:
    stream = generate("train", 0, TRAINING_NOTES)
    return Embedder(deidentify(r.note, r.patient_name) for r in stream.requests)
