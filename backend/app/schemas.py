"""Request bodies and the structured output of the model-based checker."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Lang = Literal["en", "zh"]


class BuildRequest(BaseModel):
    url: str = Field(max_length=300)


class ChatRequest(BaseModel):
    store: str = Field(max_length=253)
    message: str
    conversation_id: str | None = Field(default=None, max_length=64)
    # The visitor's interface language. English is the reference path.
    lang: Lang = "en"
    # Sent by the browser extension: the handle of the product page open in the
    # customer's tab, taken from its address. Unknown handles are ignored.
    viewing: str | None = Field(default=None, max_length=255)


ClaimKind = Literal["product", "price", "availability", "detail", "policy", "cart", "other"]


class Claim(BaseModel):
    """One statement of fact about the store, checked against the evidence."""

    statement: str = Field(
        description="The claim as the draft makes it: a short quote or close paraphrase, "
        "under 140 characters, in the language of the draft."
    )
    kind: ClaimKind = Field(description="What the claim is about.")
    supported: bool = Field(description="True only if the evidence states this.")
    source: str = Field(
        description="Where the evidence is: a product handle exactly as it appears in the "
        "evidence, or 'policy:returns', 'policy:shipping', 'cart', or 'store' for a statement "
        "supported by the store profile. Empty if unsupported."
    )
    problem: str = Field(
        description="For an unsupported claim: what the evidence says instead, or that it "
        "says nothing. Empty for a supported claim."
    )


class CheckResult(BaseModel):
    claims: list[Claim] = Field(
        description="Every statement of fact about this store in the draft, at most 12, most "
        "important first. Empty if the draft states no store facts."
    )
