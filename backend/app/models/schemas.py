from __future__ import annotations

from typing import Any, Optional
from pydantic import BaseModel, Field


class IssueSchema(BaseModel):
    code: str
    severity: str = Field(pattern="^(LOW|MEDIUM|HIGH)$")
    message: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    fix_hint: Optional[str] = None


class ActionTargetSchema(BaseModel):
    page_id: str
    url: str


class ActionProposalSchema(BaseModel):
    type: str
    target: ActionTargetSchema
    payload: dict[str, Any] = Field(default_factory=dict)
    rationale: Optional[str] = None
