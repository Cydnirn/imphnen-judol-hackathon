"""Shared data models and portal driver protocol for scripts.submit."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class SubmissionPayload:
    submission_dir: Path
    submission_id: str
    seed_domain: str
    claims_path: Path
    dossier_path: Path
    cluster_id: str = ""
    points: int = 0
    is_update: bool = False
    portal_submission_id: str = ""


@dataclass(frozen=True)
class FillResult:
    ok: bool
    page_url: str
    filled_fields: tuple[str, ...]
    turnstile_detected: bool
    warnings: tuple[str, ...] = ()
    error: str = ""


@dataclass(frozen=True)
class SubmitOutcome:
    confirmed: bool
    portal_submission_id: str
    confirmation_url: str
    confirmation_text: str
    submitted_at: str
    notes: str = ""


@dataclass(frozen=True)
class WarnDecision:
    gate: str
    approved: bool
    reason: str
    decided_at: str
    notes_digest: str = ""


@dataclass(frozen=True)
class GateSummary:
    payload: SubmissionPayload
    gates: dict[str, str]
    overall: str
    notes: tuple[str, ...]
    warn_gates: tuple[str, ...]
    fail_gates: tuple[str, ...]
    slot_info: dict[str, Any] = field(default_factory=dict)


class PortalDriver(Protocol):
    """Interface implemented by CdpPortalDriver and mocked in runner tests."""

    def inspect_form(self, url: str | None = None) -> dict[str, Any]: ...

    def prefill_submission(
        self, payload: SubmissionPayload, submit_url: str | None = None
    ) -> FillResult: ...

    def wait_for_confirmation(self, timeout_s: float = 300.0) -> SubmitOutcome: ...

    def close(self) -> None: ...
