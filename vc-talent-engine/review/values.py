"""Typed decisions accepted from a reviewer."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Verdict = Literal["ADVANCE_REVIEW", "FOLLOW_UP", "CONFIRM_KO", "REPROCESS"]
Reason = Literal["EVIDENCE_VERIFIED", "MISSING_DATA", "CONFLICTING_EVIDENCE", "RUBRIC_CORRECTION"]


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    verdict: Verdict
    reason_code: Reason
    adjustment: int = Field(default=0, ge=-5, le=5, strict=True)
    rationale: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def check_correction(self):
        if (self.adjustment or self.verdict == "CONFIRM_KO") and not self.rationale:
            raise ValueError("rationale required")
        if self.adjustment and self.reason_code != "RUBRIC_CORRECTION":
            raise ValueError("score adjustment requires a rubric correction")
        return self
