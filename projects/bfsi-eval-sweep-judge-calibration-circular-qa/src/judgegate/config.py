"""Gate configuration."""

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field


class GateConfig(BaseModel):
    """Everything that can change a release decision."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    innovation_enabled: bool = True
    tau: float = Field(default=0.85, gt=0, lt=1)
    confidence: float = Field(default=0.95, gt=0.5, lt=1)
    n_eval: int = Field(default=2000, ge=100)
    calibration_per_class: int = Field(default=150, ge=30)
    min_separation: float = Field(default=0.10, gt=0, lt=1)
    seed: int = 42

    def digest(self) -> str:
        """Stable hash used by the registry to detect a changed configuration."""
        payload = json.dumps(self.model_dump(), sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()
