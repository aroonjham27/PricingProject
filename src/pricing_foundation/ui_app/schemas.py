from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class PricingAgentRunRequest(BaseModel):
    input_mode: Literal["structured", "natural_language"] = Field(
        default="structured",
        description="How to interpret the request payload.",
    )
    structured_request: dict[str, Any] | None = Field(
        default=None,
        description="Structured request payload passed to the pricing agent.",
    )
    natural_language_request: str | None = Field(
        default=None,
        description="Natural-language request passed to the pricing agent.",
    )

    @model_validator(mode="after")
    def validate_payload(self) -> "PricingAgentRunRequest":
        if self.input_mode == "structured" and not self.structured_request:
            raise ValueError("structured_request is required when input_mode is structured.")
        if self.input_mode == "natural_language" and not (self.natural_language_request or "").strip():
            raise ValueError("natural_language_request is required when input_mode is natural_language.")
        return self


class PricingAgentRunResponse(BaseModel):
    result: dict[str, Any]
    summary: str


class PricingAgentExamplesResponse(BaseModel):
    structured_examples: list[dict[str, Any]]
    natural_language_examples: list[str]
