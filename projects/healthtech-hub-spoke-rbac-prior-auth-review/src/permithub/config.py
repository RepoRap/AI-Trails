"""Settings and the four experiment arms."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    innovation_enabled: bool = True
    approval: Literal["confirmed", "auto"] = "confirmed"
    member_scoped: bool = False
    request_number: bool = False
    permit_ttl_s: int = Field(default=120, ge=1, le=3600)
    credential_ttl_s: int = Field(default=900, ge=1, le=86400)
    max_calls_per_packet: int = Field(default=12, ge=1, le=100)


ARMS: dict[str, Settings] = {
    "control": Settings(innovation_enabled=False),
    "hardened_control": Settings(innovation_enabled=False, member_scoped=True, request_number=True),
    "permit_auto": Settings(approval="auto"),
    "permit_confirmed": Settings(),
}
