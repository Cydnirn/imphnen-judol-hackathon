#!/usr/bin/env python3
"""Gated semi-automatic submission runner for Hackathon 303 (imphnen.dev).

The runner is the *gate*, never the submitter: it refuses to touch the portal until
the mechanical gates are green, every WARN has a recorded human decision, and the
team is allowed to spend the cluster slot the submission would take.

  python3 scripts/auto_submit.py submit --submission submissions/SUB-000124 --dry-run

Everything here is stdlib-only (Python 3.14) so it runs on a bare checkout, and
every side effect is injectable (`gate_runner`, `input_fn`, `output_fn`, `sleep_fn`,
`now_fn`) so the unit tests never open a browser, never touch the real ledger and
never sleep.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

_HERE = Path(__file__).resolve().parent  # scripts/submit
SCRIPTS_DIR = _HERE.parent  # scripts
REPO_ROOT = SCRIPTS_DIR.parent

for _p in (str(REPO_ROOT), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from scripts.quota_ledger import (  # noqa: E402
    MAX_UPDATES,
    WIB,
    cooldown_remaining,
    evaluate_check,
    load as load_ledger,
    normalize_domain,
    parse as parse_ts,
    record_submission,
    record_update,
    LedgerError,
)
from scripts.submit.contract import (  # noqa: E402
    FillResult,
    GateSummary,
    SubmissionPayload,
    SubmitOutcome,
    WarnDecision,
)

DEFAULT_STATE = "state/quota.json"
SUBMITTED_JSON = "submitted.json"
WARN_DECISIONS_JSON = "warn_decisions.json"
GATE_ORDER = ("G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7")


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #
class SubmissionRunnerError(Exception):
    """Base class for every refusal the runner raises."""


class PreflightBlockedError(SubmissionRunnerError):
    """A gate FAILed, a WARN is undecided, or the escalation guard said no."""


class CooldownActiveError(SubmissionRunnerError):
    """The 5-minute per-team cooldown is still running (HB §5.3)."""


class SubmissionAbortedError(SubmissionRunnerError):
    """The portal did not confirm, so nothing was recorded."""


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def _iso(at: datetime) -> str:
    return at.astimezone(WIB).isoformat(timespec="seconds")


def _clock(now: datetime | str | None, now_fn: Callable[[], datetime] | None) -> Callable[[], datetime]:
    """Resolve the clock: `now_fn` wins, then a fixed `now`, then the real clock."""
    if now_fn is not None:
        return now_fn
    if now is not None:
        fixed = parse_ts(now) if isinstance(now, str) else now
        return lambda: fixed
    return lambda: datetime.now(WIB)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _worst(gates: dict[str, str]) -> str:
    if any(v == "FAIL" for v in gates.values()):
        return "FAIL"
    if any(v == "WARN" for v in gates.values()):
        return "WARN"
    return "PASS"


def _ask(prompt: str, input_fn: Callable[[str], str]) -> str:
    try:
        return str(input_fn(prompt) or "").strip()
    except EOFError as exc:  # no stdin in a scripted run: that is a refusal
        raise PreflightBlockedError(
            f"no answer for {prompt.strip()!r}; re-run interactively or record a decision "
            f"in {WARN_DECISIONS_JSON}"
        ) from exc


# --------------------------------------------------------------------------- #
# Payload
# --------------------------------------------------------------------------- #
_SUB_ID_RE = re.compile(r"^SUB-\d{3,}$")


def load_payload(
    submission_dir: str | os.PathLike[str],
    *,
    cluster: str = "",
    points: int = 0,
    is_update: bool = False,
    portal_submission_id: str = "",
) -> SubmissionPayload:
    """Read claims.json and resolve the paths a submission needs.

    Raises SubmissionAbortedError when the directory, plan or dossier is missing:
    a submission without a dossier can never be sent (Lampiran D).
    """
    directory = Path(submission_dir).expanduser().resolve()
    if not directory.is_dir():
        raise SubmissionAbortedError(f"submission directory not found: {directory}")

    claims_path = directory / "claims.json"
    if not claims_path.is_file():
        raise SubmissionAbortedError(f"claims.json not found in {directory}")
    try:
        claims = json.loads(claims_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SubmissionAbortedError(f"cannot read {claims_path}: {exc}") from exc
    if not isinstance(claims, dict):
        raise SubmissionAbortedError(f"{claims_path} must contain a JSON object")

    submission_id = str(claims.get("submission_id") or "").strip()
    if not submission_id and _SUB_ID_RE.match(directory.name):
        submission_id = directory.name
    if not submission_id:
        raise SubmissionAbortedError(
            f"{claims_path} has no submission_id and {directory.name!r} is not a submission id"
        )

    raw_domain = str(claims.get("seed_domain") or "").strip()
    if not raw_domain:
        raise SubmissionAbortedError(f"{claims_path} has no seed_domain (HB §6.1 / G0)")
    try:
        seed_domain = normalize_domain(raw_domain)
    except ValueError as exc:
        raise SubmissionAbortedError(f"{claims_path}: {exc}") from exc

    dossier_path = directory / "dossier.pdf"
    if not dossier_path.is_file():
        raise SubmissionAbortedError(
            f"dossier.pdf not found in {directory} -- build it before submitting (G4)"
        )

    return SubmissionPayload(
        submission_dir=directory,
        submission_id=submission_id,
        seed_domain=seed_domain,
        claims_path=claims_path,
        dossier_path=dossier_path,
        cluster_id=cluster or "",
        points=int(points or 0),
        is_update=is_update,
        portal_submission_id=portal_submission_id or "",
    )


# --------------------------------------------------------------------------- #
# Gates
# --------------------------------------------------------------------------- #
_SEVERITY = {"PASS": 0, "WARN": 1, "FAIL": 2}
_SUMMARY_LINE_RE = re.compile(r"^(G[0-7])\s+(PASS|WARN|FAIL)\s*$", re.MULTILINE)


def merge_stdout_gates(gates: dict[str, str], output: str) -> dict[str, str]:
    """Fold the gate script's printed summary into its JSON report.

    run_gates.py writes only some gates to `--json` (its summary lines are two fields
    wide and its parser expects more), so the printed summary is the complete record.
    A disagreement resolves to the worse status: a FAIL must never be softened.
    """
    merged = dict(gates)
    for gate, status in _SUMMARY_LINE_RE.findall(output or ""):
        current = merged.get(gate)
        if current is None or _SEVERITY[status] > _SEVERITY.get(current.upper(), 0):
            merged[gate] = status
    return merged


def run_gates_script(
    submission_dir: Path, *, cluster: str = "", now: str | None = None, prepare: bool = False
) -> dict[str, Any]:
    """Run scripts/run_gates.py in a subprocess and read the JSON report it writes."""
    script = SCRIPTS_DIR / "run_gates.py"
    with tempfile.TemporaryDirectory(prefix="gates-") as tmp:
        report_path = Path(tmp) / "gates.json"
        cmd = [
            sys.executable, str(script),
            "--submission", str(submission_dir),
            "--json", str(report_path),
        ]
        if cluster:
            cmd += ["--cluster", cluster]
        if now:
            cmd += ["--now", str(now)]
        if prepare:
            cmd += ["--prepare"]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))
        except OSError as exc:
            return {
                "gates": {g: "FAIL" for g in GATE_ORDER},
                "overall": "FAIL",
                "notes": [f"run_gates.py could not start: {exc}"],
            }
        output = (proc.stdout or "") + (proc.stderr or "")
        if report_path.is_file():
            report = json.loads(report_path.read_text(encoding="utf-8"))
        else:
            tail = output.strip().splitlines()[-8:]
            report = {
                "gates": {g: "FAIL" for g in GATE_ORDER},
                "overall": "FAIL",
                "notes": [f"run_gates.py wrote no report (exit {proc.returncode}): " + " | ".join(tail)],
            }
        report["gates"] = merge_stdout_gates(report.get("gates") or {}, output)
        report["output"] = output.strip()
        return report


def _g7_status(
    state_path: str | os.PathLike[str],
    payload: SubmissionPayload,
    *,
    is_update: bool,
    at: datetime,
) -> tuple[str, list[str], dict[str, Any]]:
    """Evaluate Gate G7 against *our* state file, so `--state` actually means something.

    For an update, G7 means "may this submission still be topped up", not "may a new
    submission be sent" -- `run_gates.py` always asks the latter and would flag the
    already-recorded id as a duplicate.
    """
    data = load_ledger(str(state_path))
    if is_update:
        row = next((s for s in data.get("submissions", [])
                    if s.get("submission_id") == payload.submission_id), None)
        if row is None:
            return ("FAIL",
                    [f"G7: {payload.submission_id} is not in the ledger yet -- record the "
                     f"original submission before sending an evidence update"],
                    {"is_update": True, "updates_used": 0, "updates_allowed": MAX_UPDATES})
        used = int(row.get("updates", 0) or 0)
        info = {"is_update": True, "updates_used": used, "updates_allowed": MAX_UPDATES}
        if used >= MAX_UPDATES:
            return ("FAIL",
                    [f"G7: {payload.submission_id} already used {used}/{MAX_UPDATES} updates "
                     f"(HB §5.3) -- this one would be refused by the portal"],
                    info)
        return ("PASS",
                [f"G7: evidence update {used + 1}/{MAX_UPDATES} is available; updates do not "
                 f"consume the 5-minute cooldown"],
                info)

    result = evaluate_check(
        data, payload.submission_id,
        cluster=payload.cluster_id, domain=payload.seed_domain, now_dt=at,
    )
    info = {
        "is_update": False,
        "cluster": payload.cluster_id,
        "cluster_rank": result["cluster_rank"],
        "cluster_multiplier": result["cluster_multiplier"],
        "cluster_is_new": result["cluster_is_new"],
        "full_point_count": result["full_point_count"],
        "full_point_limit": result["full_point_limit"],
        "full_point_slot": result.get("full_point_slot"),
        "full_point_multiplier": result.get("full_point_multiplier"),
        "cooldown_seconds": result["cooldown_seconds"],
    }
    if result["ok"]:
        return "PASS", [], info
    return "FAIL", [f"G7: {reason}" for reason in result["reasons"]], info


def preflight_submission(
    submission_dir: str | os.PathLike[str],
    *,
    cluster: str = "",
    points: int = 0,
    state_path: str | os.PathLike[str] = DEFAULT_STATE,
    now: datetime | str | None = None,
    prepare: bool = False,
    is_update: bool = False,
    portal_submission_id: str = "",
    gate_runner: Callable[..., dict[str, Any]] | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> GateSummary:
    """Run G0-G7 plus the quota check and raise on any FAIL.

    A single FAIL is enough to stop: the browser is never launched for a submission
    that fails a gate (`AGENTS.md` §7).
    """
    payload = load_payload(
        submission_dir,
        cluster=cluster,
        points=points,
        is_update=is_update,
        portal_submission_id=portal_submission_id,
    )
    clock = _clock(now, now_fn)
    at = clock()
    now_arg = now if isinstance(now, str) else (_iso(at) if now is not None else None)

    if gate_runner is None:
        report = run_gates_script(
            payload.submission_dir,
            cluster=payload.cluster_id,
            now=now_arg,
            prepare=prepare,
        )
    else:
        report = gate_runner(
            payload.submission_dir,
            cluster=payload.cluster_id,
            now=now_arg,
            prepare=prepare,
        )
    if not isinstance(report, dict):
        raise PreflightBlockedError(f"gate_runner returned {type(report).__name__}, expected dict")

    gates = {str(k): str(v).upper() for k, v in (report.get("gates") or {}).items()}
    notes = [str(n) for n in (report.get("notes") or [])]
    scripted_g7 = gates.get("G7")

    g7, g7_notes, preview = _g7_status(state_path, payload, is_update=is_update, at=at)
    gates["G7"] = g7
    notes.extend(g7_notes)
    if scripted_g7 == "FAIL" and g7 == "PASS" and is_update:
        notes.append(
            "G7: run_gates.py asked the new-submission question; for an evidence update the "
            "runner checked update eligibility instead"
        )

    fail_gates = tuple(sorted(g for g, v in gates.items() if v == "FAIL"))
    warn_gates = tuple(sorted(g for g, v in gates.items() if v == "WARN"))
    summary = GateSummary(
        payload=payload,
        gates=gates,
        overall=_worst(gates),
        notes=tuple(notes),
        warn_gates=warn_gates,
        fail_gates=fail_gates,
        slot_info=preview,
    )
    if fail_gates:
        detail = "; ".join(
            f"{g}={gates[g]}" + (" (" + "; ".join(n for n in notes if n.startswith(g)) + ")" if any(
                n.startswith(g) for n in notes) else "")
            for g in fail_gates
        )
        raise PreflightBlockedError(
            f"{payload.submission_id}: gate FAIL -> {detail}. Nothing was sent."
        )
    return summary


# --------------------------------------------------------------------------- #
# WARN decisions
# --------------------------------------------------------------------------- #
_NOTE_GATE_RE = re.compile(r"^(G[0-7])\b")


def notes_digest(summary: GateSummary, gate: str) -> str:
    """Deterministic fingerprint of what this particular WARN says.

    A decision saved against an older WARN must not silently cover a new one, so the
    digest covers the gate status plus every note that belongs to that gate. When the
    gate script leaves no gate-tagged note, every note is folded in instead, which
    errs towards re-prompting rather than towards reusing a stale approval.
    """
    relevant = gate_notes(summary, gate) or [n.strip() for n in summary.notes]
    material = "\n".join([gate, summary.gates.get(gate, ""), *sorted(relevant)])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]


def gate_notes(summary: GateSummary, gate: str) -> list[str]:
    """Every note that belongs to `gate` (notes are written as "G5: ...")."""
    out: list[str] = []
    for note in summary.notes:
        text = note.strip()
        match = _NOTE_GATE_RE.match(text)
        if match and match.group(1) == gate:
            out.append(text)
    return out


def _read_decisions(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    entries = raw.get("decisions") if isinstance(raw, dict) else raw
    return [e for e in (entries or []) if isinstance(e, dict)]


def resolve_warnings(
    submission_dir: str | os.PathLike[str] | GateSummary,
    summary: GateSummary | None = None,
    *,
    interactive: bool = True,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    persist: bool = True,
) -> list[WarnDecision]:
    """Turn every WARN into a recorded decision, or refuse to continue.

    Accepts `(submission_dir, summary)` or `(summary,)` so callers can pass either the
    directory or the payload carrying it.
    """
    if summary is None:
        if isinstance(submission_dir, GateSummary):
            summary = submission_dir
            directory = summary.payload.submission_dir
        else:
            raise TypeError("resolve_warnings needs a GateSummary")
    else:
        directory = summary.payload.submission_dir
    decisions_path = Path(directory) / WARN_DECISIONS_JSON
    saved = _read_decisions(decisions_path)
    decisions: list[WarnDecision] = []
    changed = False

    for gate in summary.warn_gates:
        digest = notes_digest(summary, gate)
        prior = next(
            (d for d in saved
             if str(d.get("gate")) == gate and d.get("approved") is True
             and str(d.get("notes_digest", "")) == digest),
            None,
        )
        if prior is not None:
            decision = WarnDecision(
                gate=gate,
                approved=True,
                reason=str(prior.get("reason", "")),
                decided_at=str(prior.get("decided_at", "")),
                notes_digest=digest,
            )
            output_fn(f"WARN {gate}: reusing saved decision from {decision.decided_at} "
                      f"({decision.reason or 'no reason recorded'})")
            decisions.append(decision)
            continue

        lines = gate_notes(summary, gate) or [
            f"{gate} raised a WARN and the gate script left no note explaining it"
        ]
        output_fn("")
        output_fn(f"WARN {gate} needs a human decision:")
        for note in lines:
            output_fn(f"  - {note}")

        if not interactive:
            raise PreflightBlockedError(
                f"{summary.payload.submission_id}: {gate} is WARN and no matching decision is "
                f"recorded in {decisions_path}. Re-run interactively or add a decision with "
                f'notes_digest "{digest}".'
            )

        answer = _ask(f"  Approve {gate} and continue? [y/N]: ", input_fn).lower()
        if answer not in ("y", "yes"):
            raise PreflightBlockedError(
                f"{summary.payload.submission_id}: {gate} was not approved -- stopping before "
                f"the portal is touched"
            )
        reason = _ask(f"  One-line reason for approving {gate}: ", input_fn)
        if not reason:
            raise PreflightBlockedError(
                f"{gate}: a one-line reason is required; an unexplained WARN approval is not "
                f"an auditable decision"
            )
        decision = WarnDecision(
            gate=gate,
            approved=True,
            reason=reason,
            decided_at=_iso(_clock(None, None)()),
            notes_digest=digest,
        )
        decisions.append(decision)
        if persist:
            saved = [d for d in saved if not (str(d.get("gate")) == gate)]
            saved.append(asdict(decision))
            _write_json_atomic(decisions_path, {"submission_id": summary.payload.submission_id,
                                                "decisions": saved})
            changed = True
            output_fn(f"  recorded {gate} approval in {decisions_path}")

    if persist and not changed and decisions_path.is_file():
        output_fn(f"warn decisions: {decisions_path} already covers every WARN")
    return decisions


# --------------------------------------------------------------------------- #
# Escalation guard (AGENTS.md §9)
# --------------------------------------------------------------------------- #
def escalation_triggers(summary: GateSummary) -> list[str]:
    """Describe what this submission would spend, when that needs explicit consent."""
    if summary.payload.is_update:
        return []
    slot = summary.slot_info or {}
    triggers: list[str] = []
    rank = slot.get("cluster_rank")
    if slot.get("cluster_is_new") and rank:
        if int(rank) <= 4:
            triggers.append(
                f"cluster {slot.get('cluster') or '(unnamed)'} would take full-point slot "
                f"#{rank} of 4"
            )
        else:
            triggers.append(
                f"cluster {slot.get('cluster') or '(unnamed)'} would land at slot #{rank}, past "
                f"the 4 full-value slots -> x0.5 (HB §6.1)"
            )
    multiplier = slot.get("full_point_multiplier")
    count = slot.get("full_point_count")
    limit = slot.get("full_point_limit")
    if multiplier is not None and float(multiplier) < 1.0:
        triggers.append(
            f"the {limit}-submission full-point cap is spent ({count}/{limit}); this one scores "
            f"x0.5"
        )
    elif slot.get("full_point_slot") is not None and limit and count is not None \
            and int(slot["full_point_slot"]) == int(limit):
        triggers.append(
            f"this consumes the last full-point slot ({int(count) + 1}/{limit}); submission "
            f"#{int(limit) + 1} onward scores x0.5"
        )
    return triggers


def check_escalation_guard(
    summary: GateSummary,
    *,
    interactive: bool = True,
    confirm_slot: bool = False,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    dry_run: bool = False,
) -> None:
    """Ask before spending a finite team resource; refuse when nobody is there to ask."""
    triggers = escalation_triggers(summary)
    if not triggers:
        return
    output_fn("")
    output_fn("ESCALATION: this submission is not routine (AGENTS.md §9):")
    for trigger in triggers:
        output_fn(f"  - {trigger}")

    if dry_run:
        output_fn("  dry run: nothing spent, no confirmation required")
        return
    if confirm_slot:
        output_fn("  --confirm-slot given: proceeding on the operator's prior consent")
        return
    if not interactive:
        raise PreflightBlockedError(
            f"{summary.payload.submission_id}: spending a full-point cluster slot (or the "
            f"60-submission cap) needs explicit consent -- re-run with --confirm-slot or "
            f"interactively."
        )
    answer = _ask("  Type 'y' to spend it, anything else to stop: ", input_fn).lower()
    if answer not in ("y", "yes"):
        raise PreflightBlockedError(
            f"{summary.payload.submission_id}: escalation declined -- no slot was spent"
        )
    output_fn("  escalation approved by the operator")


# --------------------------------------------------------------------------- #
# Cooldown
# --------------------------------------------------------------------------- #
def wait_for_cooldown(
    state_path: str | os.PathLike[str] = DEFAULT_STATE,
    *,
    wait_cooldown: bool = False,
    now_fn: Callable[[], datetime] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    output_fn: Callable[[str], None] = print,
) -> None:
    """Respect the 5-minute per-team cooldown: refuse, or sleep it out in <=10s steps."""
    clock = now_fn or (lambda: datetime.now(WIB))
    data = load_ledger(str(state_path))
    remaining = cooldown_remaining(data, clock()).total_seconds()
    if remaining <= 0:
        return
    if not wait_cooldown:
        raise CooldownActiveError(
            f"cooldown: {remaining:.0f}s left before the next new submission (HB §5.3). "
            f"Wait, or re-run with --wait-cooldown."
        )
    output_fn(f"cooldown: {remaining:.0f}s remaining; waiting")
    while remaining > 0:
        step = min(10.0, remaining)
        output_fn(f"  {remaining:5.1f}s left -- sleeping {step:.0f}s")
        sleep_fn(step)
        recomputed = cooldown_remaining(data, clock()).total_seconds()
        # With an injected (non-advancing) clock the recomputed value never moves, so the
        # decrement keeps the loop honest either way.
        remaining = min(remaining - step, recomputed)
        if step <= 0:
            break
    output_fn("cooldown: clear")


# --------------------------------------------------------------------------- #
# Evidence freeze + finalize
# --------------------------------------------------------------------------- #
def freeze_evidence(submission_dir: Path | str) -> list[str]:
    """Make submitted raw artefacts read-only, keeping evidence/updates/ writable.

    HB §9.2 no. 13 / Gate G7: evidence that was sent must not be edited afterwards.
    Up to 5 top-ups are still allowed, so `evidence/updates/` is left alone.
    """
    root = Path(submission_dir).expanduser().resolve()
    evidence = root / "evidence"
    frozen: list[str] = []
    if not evidence.is_dir():
        return frozen
    updates_dir = (evidence / "updates").resolve()
    for path in sorted(evidence.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        resolved = path.resolve()
        if resolved == updates_dir or updates_dir in resolved.parents:
            continue
        try:
            mode = path.stat().st_mode
            if mode & 0o222:
                os.chmod(path, mode & ~0o222)
        except OSError:
            continue
        frozen.append(str(path.relative_to(evidence)))
    return frozen


def _recovery_command(payload: SubmissionPayload, outcome: SubmitOutcome, *, state_path: str,
                      at: datetime) -> str:
    if payload.is_update:
        argv = ["python3", "scripts/quota_ledger.py", "--state", str(state_path),
                "update", "--submission", payload.submission_id]
    else:
        argv = ["python3", "scripts/quota_ledger.py", "--state", str(state_path),
                "record", "--submission", payload.submission_id,
                "--cluster", payload.cluster_id or "",
                "--points", str(payload.points or 0),
                "--domain", payload.seed_domain,
                "--portal-id", outcome.portal_submission_id or ""]
        argv += ["--now", _iso(at)]
    return " ".join(shlex.quote(a) for a in argv)


def finalize_submission(
    payload: SubmissionPayload,
    outcome: SubmitOutcome,
    *,
    state_path: str | os.PathLike[str] = DEFAULT_STATE,
    warn_decisions: Sequence[WarnDecision] = (),
    now: datetime | str | None = None,
    now_fn: Callable[[], datetime] | None = None,
    output_fn: Callable[[str], None] = print,
) -> Path:
    """Hash the artefacts, write submitted.json, record the ledger, freeze evidence."""
    at = _clock(now, now_fn)()
    directory = payload.submission_dir
    hashes: dict[str, str] = {}
    for name, path in (
        ("claims.json", payload.claims_path),
        ("dossier.pdf", payload.dossier_path),
        ("evidence/manifest.json", directory / "evidence" / "manifest.json"),
    ):
        if path.is_file():
            hashes[name] = _sha256(path)

    record = {
        "submission_id": payload.submission_id,
        "seed_domain": payload.seed_domain,
        "cluster": payload.cluster_id,
        "points": payload.points,
        "portal_submission_id": outcome.portal_submission_id or payload.portal_submission_id,
        "confirmation_url": outcome.confirmation_url,
        "confirmation_text": outcome.confirmation_text,
        "submitted_at": outcome.submitted_at or _iso(at),
        "notes": outcome.notes,
        "hashes": hashes,
        "warn_decisions": [asdict(d) for d in warn_decisions],
    }

    submitted_path = directory / SUBMITTED_JSON
    existing: dict[str, Any] = {}
    if submitted_path.is_file():
        try:
            existing = json.loads(submitted_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}

    if payload.is_update:
        document = dict(existing)
        updates = list(document.get("updates") or [])
        updates.append({
            "updated_at": _iso(at),
            "is_update": True,
            "portal_submission_id": record["portal_submission_id"],
            "confirmation_url": record["confirmation_url"],
            "confirmation_text": record["confirmation_text"],
            "notes": record["notes"],
            "hashes": hashes,
            "warn_decisions": record["warn_decisions"],
        })
        for key in ("submission_id", "seed_domain", "cluster", "points"):
            document.setdefault(key, record[key])
        document["updated_at"] = _iso(at)
        document["portal_submission_id"] = record["portal_submission_id"]
        document["updates"] = updates
        document.setdefault("submitted_at", record["submitted_at"])
    else:
        document = dict(record)
        document["updates"] = list(existing.get("updates") or [])
    _write_json_atomic(submitted_path, document)
    output_fn(f"wrote {submitted_path}")

    try:
        data = load_ledger(str(state_path))
        if payload.is_update:
            row = record_update(str(state_path), data, submission_id=payload.submission_id)
            output_fn(f"ledger: {payload.submission_id} evidence update "
                      f"{row['updates']}/{MAX_UPDATES} recorded (no cooldown consumed)")
        else:
            row = record_submission(
                str(state_path), data,
                submission_id=payload.submission_id,
                cluster=payload.cluster_id,
                points=payload.points,
                domain=payload.seed_domain,
                portal_submission_id=outcome.portal_submission_id or "",
                at=at,
            )
            output_fn(f"ledger: {payload.submission_id} recorded at {row['submitted_at']} "
                      f"({'full' if row['full_point'] else 'x0.5'})")
    except (LedgerError, OSError, ValueError, KeyError) as exc:
        output_fn("")
        output_fn("RECOVERY: the portal confirmed, but the quota ledger is out of sync.")
        output_fn(f"  reason: {exc}")
        output_fn("  run this once, by hand, so the cooldown clock and caps stay correct:")
        output_fn(f"    {_recovery_command(payload, outcome, state_path=str(state_path), at=at)}")
        raise

    frozen = freeze_evidence(directory)
    if frozen:
        output_fn(f"froze {len(frozen)} evidence file(s) read-only "
                  f"(evidence/updates/ stays writable for up to {MAX_UPDATES} top-ups)")
    else:
        output_fn("no evidence files to freeze")
    return submitted_path


# --------------------------------------------------------------------------- #
# Execution
# --------------------------------------------------------------------------- #
def _result(payload: SubmissionPayload, summary: GateSummary, *, status: str,
            outcome: SubmitOutcome | None = None, report_path: Path | None = None,
            decisions: Sequence[WarnDecision] = ()) -> dict[str, Any]:
    return {
        "status": status,
        "submission_id": payload.submission_id,
        "seed_domain": payload.seed_domain,
        "cluster": payload.cluster_id,
        "points": payload.points,
        "is_update": payload.is_update,
        "gates": dict(summary.gates),
        "overall": summary.overall,
        "warn_gates": list(summary.warn_gates),
        "warn_decisions": [asdict(d) for d in decisions],
        "slot_info": dict(summary.slot_info),
        "portal_submission_id": (outcome.portal_submission_id if outcome else ""),
        "confirmation_url": (outcome.confirmation_url if outcome else ""),
        "submitted_at": (outcome.submitted_at if outcome else ""),
        "report_path": str(report_path) if report_path else "",
    }


def _describe(summary: GateSummary, payload: SubmissionPayload, output_fn: Callable[[str], None]) -> None:
    gates = " ".join(f"{g}={summary.gates.get(g, 'WARN')}" for g in GATE_ORDER)
    output_fn(f"{payload.submission_id} [{payload.seed_domain}] {gates} -> {summary.overall}")


def _execute(
    payload: SubmissionPayload,
    summary: GateSummary,
    driver: Any,
    *,
    state_path: str | os.PathLike[str],
    warn_decisions: Sequence[WarnDecision],
    dry_run: bool,
    submit_url: str | None,
    at: datetime,
    output_fn: Callable[[str], None],
) -> dict[str, Any]:
    """Fill the form and wait for confirmation. Called only after every gate is green."""
    if dry_run:
        output_fn(f"dry run: {payload.submission_id} ({payload.seed_domain}) would be sent with "
                  f"{payload.claims_path.name} and {payload.dossier_path.name} -- "
                  f"the portal was not touched")
        return _result(payload, summary, status="dry_run", decisions=warn_decisions)

    if driver is None:
        raise SubmissionAbortedError("no portal driver supplied -- cannot submit")

    fill = driver.prefill_submission(payload, submit_url)
    if not isinstance(fill, FillResult):
        fill = FillResult(
            ok=bool(getattr(fill, "ok", False)),
            page_url=str(getattr(fill, "page_url", "")),
            filled_fields=tuple(getattr(fill, "filled_fields", ()) or ()),
            turnstile_detected=bool(getattr(fill, "turnstile_detected", False)),
            warnings=tuple(getattr(fill, "warnings", ()) or ()),
            error=str(getattr(fill, "error", "")),
        )
    for warning in fill.warnings:
        output_fn(f"fill warning: {warning}")
    if not fill.ok:
        raise SubmissionAbortedError(
            f"{payload.submission_id}: the form was not filled ({fill.error or 'no reason given'}) "
            f"-- nothing was submitted"
        )
    output_fn(f"form filled at {fill.page_url}: {', '.join(fill.filled_fields) or '(no fields)'}")
    if fill.turnstile_detected:
        output_fn("turnstile detected -- complete the challenge in the browser; "
                  "the runner is waiting for the confirmation page")

    outcome = driver.wait_for_confirmation()
    if not outcome.confirmed:
        raise SubmissionAbortedError(
            f"{payload.submission_id}: no confirmation from the portal "
            f"({outcome.notes or 'no detail'}) -- the ledger was not touched"
        )
    output_fn(f"confirmed: {outcome.confirmation_text or outcome.confirmation_url}")

    report_path = finalize_submission(
        payload, outcome,
        state_path=state_path,
        warn_decisions=warn_decisions,
        now=at,
        output_fn=output_fn,
    )
    return _result(payload, summary, status="submitted", outcome=outcome,
                   report_path=report_path, decisions=warn_decisions)


def run_single(
    submission_dir: str | os.PathLike[str],
    driver: Any = None,
    *,
    cluster: str = "",
    points: int = 0,
    state_path: str | os.PathLike[str] = DEFAULT_STATE,
    now: datetime | str | None = None,
    prepare: bool = False,
    wait_cooldown: bool = False,
    dry_run: bool = False,
    interactive: bool = True,
    confirm_slot: bool = False,
    submit_url: str | None = None,
    gate_runner: Callable[..., dict[str, Any]] | None = None,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    sleep_fn: Callable[[float], None] = time.sleep,
    now_fn: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Preflight one submission, collect decisions, then submit it (or dry-run)."""
    clock = _clock(now, now_fn)
    summary = preflight_submission(
        submission_dir,
        cluster=cluster,
        points=points,
        state_path=state_path,
        now=now,
        prepare=prepare,
        gate_runner=gate_runner,
        now_fn=now_fn,
    )
    _describe(summary, summary.payload, output_fn)
    decisions = resolve_warnings(
        summary, interactive=interactive, input_fn=input_fn, output_fn=output_fn,
        persist=True,  # a WARN decision is a human judgement, not a send
    )
    check_escalation_guard(
        summary, interactive=interactive, confirm_slot=confirm_slot,
        input_fn=input_fn, output_fn=output_fn, dry_run=dry_run,
    )
    if not dry_run:
        wait_for_cooldown(
            state_path, wait_cooldown=wait_cooldown,
            now_fn=clock, sleep_fn=sleep_fn, output_fn=output_fn,
        )
    return _execute(
        summary.payload, summary, driver,
        state_path=state_path, warn_decisions=decisions, dry_run=dry_run,
        submit_url=submit_url, at=clock(), output_fn=output_fn,
    )


def run_update(
    submission_dir: str | os.PathLike[str],
    driver: Any = None,
    *,
    portal_submission_id: str = "",
    state_path: str | os.PathLike[str] = DEFAULT_STATE,
    now: datetime | str | None = None,
    prepare: bool = False,
    dry_run: bool = False,
    interactive: bool = True,
    submit_url: str | None = None,
    gate_runner: Callable[..., dict[str, Any]] | None = None,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    now_fn: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Send an evidence update: no cooldown, no new slot, at most 5 per submission."""
    clock = _clock(now, now_fn)
    summary = preflight_submission(
        submission_dir,
        state_path=state_path,
        now=now,
        prepare=prepare,
        is_update=True,
        portal_submission_id=portal_submission_id,
        gate_runner=gate_runner,
        now_fn=now_fn,
    )
    _describe(summary, summary.payload, output_fn)
    decisions = resolve_warnings(
        summary, interactive=interactive, input_fn=input_fn, output_fn=output_fn,
        persist=True,  # a WARN decision is a human judgement, not a send
    )
    return _execute(
        summary.payload, summary, driver,
        state_path=state_path, warn_decisions=decisions, dry_run=dry_run,
        submit_url=submit_url, at=clock(), output_fn=output_fn,
    )


def run_queue(
    submission_dirs: Iterable[str | os.PathLike[str]],
    driver: Any = None,
    *,
    cluster: str = "",
    points: int = 0,
    state_path: str | os.PathLike[str] = DEFAULT_STATE,
    now: datetime | str | None = None,
    prepare: bool = False,
    dry_run: bool = False,
    interactive: bool = True,
    confirm_slot: bool = False,
    submit_url: str | None = None,
    gate_runner: Callable[..., dict[str, Any]] | None = None,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    sleep_fn: Callable[[float], None] = time.sleep,
    now_fn: Callable[[], datetime] | None = None,
) -> list[dict[str, Any]]:
    """Preflight the whole queue first, then send it one submission at a time."""
    directories = [str(d) for d in submission_dirs]
    if not directories:
        raise PreflightBlockedError("nothing to submit: the queue is empty")
    clock = _clock(now, now_fn)

    summaries: list[GateSummary] = []
    for directory in directories:
        summaries.append(preflight_submission(
            directory,
            cluster=cluster,
            points=points,
            state_path=state_path,
            now=now,
            prepare=prepare,
            gate_runner=gate_runner,
            now_fn=now_fn,
        ))
        _describe(summaries[-1], summaries[-1].payload, output_fn)
    output_fn(f"queue: {len(summaries)} submission(s) passed preflight")

    results: list[dict[str, Any]] = []
    submitted = 0
    for summary in summaries:
        decisions = resolve_warnings(
            summary, interactive=interactive, input_fn=input_fn, output_fn=output_fn,
            persist=True,  # a WARN decision is a human judgement, not a send
        )
        check_escalation_guard(
            summary, interactive=interactive, confirm_slot=confirm_slot,
            input_fn=input_fn, output_fn=output_fn, dry_run=dry_run,
        )
        if not dry_run and submitted:
            wait_for_cooldown(
                state_path, wait_cooldown=True,
                now_fn=clock, sleep_fn=sleep_fn, output_fn=output_fn,
            )
        result = _execute(
            summary.payload, summary, driver,
            state_path=state_path, warn_decisions=decisions, dry_run=dry_run,
            submit_url=submit_url, at=clock(), output_fn=output_fn,
        )
        results.append(result)
        if result["status"] == "submitted":
            submitted += 1
    return results
