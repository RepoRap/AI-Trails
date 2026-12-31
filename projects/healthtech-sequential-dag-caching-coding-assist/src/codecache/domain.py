"""Shared types."""

from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field

from codecache import config

Array = NDArray[np.float64]
Route = Literal["hit", "audit", "miss"]
Source = Literal["cache", "coder", "human"]


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Request(Frozen):
    request_id: str = Field(min_length=1, max_length=64)
    hospital: str = Field(pattern=r"^[a-z0-9-]{1,32}$")
    patient_name: str = Field(min_length=1, max_length=120)
    note: str = Field(min_length=1, max_length=config.MAX_NOTE_CHARS)


class Decision(Frozen):
    """What the cache proposes for one note. `cached` is set whenever a similar note exists."""

    route: Route
    cached: str | None = None
    entry: int | None = None
    similarity: float = 0.0
    risk: float = 1.0
    bin: int = config.BINS - 1


class Result(Frozen):
    request_ref: str
    code: str | None
    source: Source
    reason: str | None = None


JSON = dict[str, Any]
