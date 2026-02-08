from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


OnboardingStep = Literal[
    "PROJECT_CREATED",
    "SCAN_RUNNING",
    "SCAN_DONE",
    "SCAN_FAILED",
    "READY",
]


class OnboardingStatusResponse(BaseModel):
    step: OnboardingStep
    progress: int
    error: str | None = None
    job_id: str | None = None
    pages_scanned: int = 0
    actions_generated: int = 0


class QuickScanResponse(BaseModel):
    job_id: str
    status: str
    max_urls: int
    message: str
