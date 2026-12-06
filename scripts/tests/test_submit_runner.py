#!/usr/bin/env python3
"""Offline tests for the gated submission runner, its CLI, and the quota ledger.

Nothing here touches the network, a browser, the real quota ledger or a real clock:
the portal driver is a fake, the ledger lives in a temporary file, and the clock is
injected. That is the point -- the runner's value is that every refusal is testable.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SCRIPTS_DIR.parent
for _p in (str(REPO_ROOT), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import quota_ledger as ql  # noqa: E402
from scripts.submit import runner  # noqa: E402
from scripts.submit.contract import FillResult, GateSummary, SubmitOutcome  # noqa: E402

WIB = timezone(timedelta(hours=7))
IN_WINDOW = datetime(2026, 12, 6, 12, 0, 0, tzinfo=WIB)
WINDOW_OPENS = datetime(2026, 12, 6, 0, 0, 0, tzinfo=WIB)
WINDOW_CLOSES = datetime(2026, 12, 7, 0, 0, 0, tzinfo=WIB)

CLAIMS = {
    "submission_id": "SUB-000124",
    "team": "Garuda Null",
    "seed_domain": "slot124.xyz",
    "category_claim": "judol",
    "found_at": "2026-12-06T09:00:00+07:00",
    "claims": [{"item_code": "EVID_BASIC", "evidence_page": 2}],
    "ai_used": ["deepseek/deepseek-v4.1-flash:uncensored via Netra (api.netraruntime.com)"],
    "tools_used": ["curl"],
}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def make_submission(root: Path, submission_id: str = "SUB-000124", domain: str = "slot124.xyz") -> Path:
    """Build a minimal but complete submission directory."""
    directory = root / submission_id
    (directory / "evidence" / "updates").mkdir(parents=True, exist_ok=True)
    claims = dict(CLAIMS, submission_id=submission_id, seed_domain=domain)
    (directory / "claims.json").write_text(json.dumps(claims, indent=2), encoding="utf-8")
    (directory / "dossier.pdf").write_bytes(b"%PDF-1.7\n% fake dossier for tests\n")
    for name in ("headers.txt", "page.html", "shot.png"):
        (directory / "evidence" / name).write_bytes(f"{name} for {submission_id}".encode())
    (directory / "evidence" / "manifest.json").write_text(
        json.dumps({"files": ["headers.txt", "page.html", "shot.png"]}), encoding="utf-8")
    (directory / "evidence" / "updates" / "note.txt").write_text("top-up slot\n", encoding="utf-8")
    return directory


def gate_report(overrides: dict[str, str] | None = None, notes: list[str] | None = None) -> dict:
    gates = {g: "PASS" for g in runner.GATE_ORDER}
    gates.update(overrides or {})
    overall = "FAIL" if "FAIL" in gates.values() else ("WARN" if "WARN" in gates.values() else "PASS")
    return {"gates": gates, "overall": overall, "notes": list(notes or [])}


class FakePortalDriver:
    """Records what the runner asked it to do; never opens a browser."""

    def __init__(self, *, fill_ok: bool = True, confirmed: bool = True,
                 portal_id: str = "PORTAL-777") -> None:
        self.fill_ok = fill_ok
        self.confirmed = confirmed
        self.portal_id = portal_id
        self.prefill_calls: list[tuple] = []
        self.wait_calls = 0
        self.closed = False

    def inspect_form(self, url=None):
        return {"url": url, "fields": [], "suggested_selectors": {}}

    def prefill_submission(self, payload, submit_url=None):
        self.prefill_calls.append((payload.submission_id, payload.seed_domain, submit_url))
        if not self.fill_ok:
            return FillResult(ok=False, page_url=submit_url or "", filled_fields=(),
                              turnstile_detected=False, error="form not found")
        return FillResult(ok=True, page_url=submit_url or "https://imphnen.dev/submit",
                          filled_fields=("seed_domain", "claims", "dossier"),
                          turnstile_detected=True)

    def wait_for_confirmation(self, timeout_s: float = 300.0):
        self.wait_calls += 1
        if not self.confirmed:
            return SubmitOutcome(confirmed=False, portal_submission_id="", confirmation_url="",
                                 confirmation_text="", submitted_at="",
                                 notes="confirmation page never appeared")
        return SubmitOutcome(confirmed=True, portal_submission_id=self.portal_id,
                             confirmation_url="https://imphnen.dev/submissions/x",
                             confirmation_text="Submission received",
                             submitted_at="2026-12-06T12:00:30+07:00")

    def close(self):
        self.closed = True


class ScriptedInput:
    """Deterministic stdin: pops answers in order and records the prompts."""

    def __init__(self, answers) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError("no more scripted answers")
        return self.answers.pop(0)


class RecordingOutput:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, line: str = "") -> None:
        self.lines.append(str(line))

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


class TempLedgerCase(unittest.TestCase):
    """Shared fixture: a temp submission root plus a temp ledger state file."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.state = self.tmp / "state" / "quota.json"
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(json.dumps(json.loads(json.dumps(ql.TEMPLATE))), encoding="utf-8")
        self.root = self.tmp / "submissions"
        self.root.mkdir()
        self.out = RecordingOutput()

    def submission(self, submission_id: str = "SUB-000124", domain: str = "slot124.xyz") -> Path:
        return make_submission(self.root, submission_id, domain)

    def ledger(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def runner_kwargs(self, **overrides: Any) -> dict[str, Any]:
        kwargs: dict[str, Any] = dict(
            state_path=str(self.state),
            now=IN_WINDOW,
            interactive=False,
            output_fn=self.out,
            gate_runner=lambda *a, **k: gate_report(),
        )
        kwargs.update(overrides)
        return kwargs


# --------------------------------------------------------------------------- #
# 1. quota_ledger
# --------------------------------------------------------------------------- #
class TestQuotaLedgerWindow(TempLedgerCase):
    def test_default_window_is_the_live_imphnen_window(self) -> None:
        window = json.loads(json.dumps(ql.TEMPLATE))["window"]
        self.assertEqual(window["opens"], "2026-12-06T00:00:00+07:00")
        self.assertEqual(window["closes"], "2026-12-07T00:00:00+07:00")

    def test_template_accepts_inside_and_refuses_after_close(self) -> None:
        data = json.loads(json.dumps(ql.TEMPLATE))
        inside = ql.evaluate_check(data, "SUB-000124", now_dt=IN_WINDOW)
        self.assertTrue(inside["ok"], inside["reasons"])

        after = ql.evaluate_check(
            data, "SUB-000124", now_dt=datetime(2026, 12, 7, 0, 1, 0, tzinfo=WIB))
        self.assertFalse(after["ok"])
        self.assertTrue(any("2026-12-07" in r for r in after["reasons"]),
                        f"refusal must name the real close time: {after['reasons']}")

    def test_boundaries_are_half_open(self) -> None:
        data = json.loads(json.dumps(ql.TEMPLATE))
        self.assertTrue(ql.inside_window(data, WINDOW_OPENS))
        self.assertFalse(ql.inside_window(data, WINDOW_CLOSES))

    def test_cli_refusal_message_is_dynamic(self) -> None:
        argv = ["--state", str(self.state), "check", "--submission", "SUB-000124",
                "--now", "2026-12-07T00:01:00+07:00"]
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            rc = ql.main(argv)
        self.assertEqual(rc, 1)
        text = buf.getvalue()
        self.assertIn("REFUSED", text)
        self.assertIn("2026-12-07T00:00:00+07:00", text)
        self.assertNotIn("2026-12-05", text)


class TestQuotaLedgerDomainIdempotency(TempLedgerCase):
    def test_record_stores_domain_and_portal_id(self) -> None:
        argv = ["--state", str(self.state), "record", "--submission", "SUB-000124",
                "--domain", "https://WWW.Slot124.XYZ:8443/login", "--cluster", "CL-1",
                "--points", "18", "--portal-id", "PORTAL-1",
                "--now", "2026-12-06T12:00:00+07:00"]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ql.main(argv), 0)
        row = self.ledger()["submissions"][0]
        self.assertEqual(row["seed_domain"], "slot124.xyz")
        self.assertEqual(row["portal_submission_id"], "PORTAL-1")
        self.assertTrue(row["full_point"])

    def test_duplicate_seed_domain_is_refused_as_idempotent(self) -> None:
        argv = ["--state", str(self.state), "record", "--submission", "SUB-000124",
                "--domain", "slot124.xyz", "--now", "2026-12-06T12:00:00+07:00"]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ql.main(argv), 0)

        argv = ["--state", str(self.state), "check", "--submission", "SUB-000125",
                "--domain", "WWW.SLOT124.XYZ", "--now", "2026-12-06T13:00:00+07:00"]
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            rc = ql.main(argv)
        self.assertEqual(rc, 1, "a second submission of the same domain must be refused")
        text = buf.getvalue()
        self.assertIn("idempotent", text)
        self.assertIn("HB §5.3", text)
        self.assertIn("SUB-000124", text)
        self.assertIn("update", text)

    def test_evaluate_check_reports_the_duplicate_without_printing(self) -> None:
        data = json.loads(json.dumps(ql.TEMPLATE))
        ql.record_submission(str(self.state), data, submission_id="SUB-000124",
                            domain="slot124.xyz", at=IN_WINDOW)
        later = IN_WINDOW + timedelta(minutes=10)  # past the cooldown, so only the domain refuses
        result = ql.evaluate_check(data, "SUB-000125", domain="slot124.xyz", now_dt=later)
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["reasons"]), 1, result["reasons"])
        self.assertIn("slot124.xyz", result["reasons"][0])

    def test_same_submission_id_is_not_reported_as_a_domain_duplicate(self) -> None:
        data = json.loads(json.dumps(ql.TEMPLATE))
        ql.record_submission(str(self.state), data, submission_id="SUB-000124",
                            domain="slot124.xyz", at=IN_WINDOW)
        result = ql.evaluate_check(data, "SUB-000124", domain="slot124.xyz", now_dt=IN_WINDOW)
        self.assertTrue(any("SUB-000124 already recorded" in r for r in result["reasons"]))
        self.assertFalse(any("idempotent: no extra points" in r for r in result["reasons"]))

    def test_normalize_domain_covers_the_contract_cases(self) -> None:
        cases = {
            "https://WWW.Slot123.XYZ:8443/login?ref=1#top": "slot123.xyz",
            "http://example.co.id/path": "example.co.id",
            "www.sub.domain.net.": "sub.domain.net",
            "  UPPER.CASE.COM:443  ": "upper.case.com",
            "bare-domain.org": "bare-domain.org",
            "": "",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(ql.normalize_domain(raw), expected)
        with self.assertRaises(ValueError):
            ql.normalize_domain("localhost")


class TestQuotaLedgerUpdates(TempLedgerCase):
    def test_five_updates_allowed_and_the_sixth_refused(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            ql.main(["--state", str(self.state), "record", "--submission", "SUB-000124",
                     "--now", "2026-12-06T12:00:00+07:00"])
        for expected in range(1, 6):
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                rc = ql.main(["--state", str(self.state), "update", "--submission", "SUB-000124"])
            self.assertEqual(rc, 0)
            self.assertIn(f"{expected}/5", buf.getvalue())
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            rc = ql.main(["--state", str(self.state), "update", "--submission", "SUB-000124"])
        self.assertEqual(rc, 1)
        self.assertIn("REFUSED", buf.getvalue())
        self.assertEqual(self.ledger()["submissions"][0]["updates"], 5)

    def test_update_of_unrecorded_submission_is_refused(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                ql.main(["--state", str(self.state), "update", "--submission", "SUB-999"]), 1)


class TestQuotaLedgerBackwardsCompatibility(TempLedgerCase):
    def test_cluster_slots_and_full_point_cap(self) -> None:
        data = json.loads(json.dumps(ql.TEMPLATE))
        for n in range(6):
            data["submissions"].append({
                "submission_id": f"SUB-{n:06d}",
                "submitted_at": (IN_WINDOW - timedelta(days=1)).isoformat(timespec="seconds"),
                "cluster": "", "full_point": True, "updates": 0,
            })
        preview = ql.slot_info(data, "CL-9", IN_WINDOW)
        self.assertEqual(preview["full_point_count"], 6)
        self.assertEqual(preview["full_point_slot"], 7)
        self.assertEqual(preview["full_point_multiplier"], 1.0)
        self.assertEqual(preview["cluster_rank"], 1)
        self.assertEqual(preview["cluster_multiplier"], 1.0)
        self.assertTrue(preview["cluster_is_new"])

        data["submissions"] = [
            dict(row, full_point=False) for row in data["submissions"]
        ][:ql.FULL_POINT_LIMIT]
        for n in range(ql.FULL_POINT_LIMIT):
            data["submissions"].append({
                "submission_id": f"SUB-1{n:05d}",
                "submitted_at": (IN_WINDOW - timedelta(days=1)).isoformat(timespec="seconds"),
                "cluster": "", "full_point": True, "updates": 0,
            })
        spent = ql.slot_info(data, "", IN_WINDOW)
        self.assertEqual(spent["full_point_count"], ql.FULL_POINT_LIMIT)
        self.assertIsNone(spent["full_point_slot"], "past the cap there is no full-point slot")
        self.assertEqual(spent["full_point_multiplier"], 0.5)

    def test_status_and_init_still_work(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ql.main(["--state", str(self.state), "status",
                                      "--now", "2026-12-06T12:00:00+07:00"]), 0)
        text = out.getvalue()
        self.assertIn("submit window   : OPEN", text)
        self.assertIn("2026-12-06T00:00:00+07:00", text)

        fresh = self.tmp / "fresh.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ql.main(["--state", str(fresh), "init"]), 0)
        self.assertTrue(fresh.is_file())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ql.main(["--state", str(fresh), "init"]), 1)

    def test_ledger_writes_are_valid_json(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            ql.main(["--state", str(self.state), "record", "--submission", "SUB-000124",
                     "--now", "2026-12-06T12:00:00+07:00"])
        self.assertEqual(self.ledger()["submissions"][0]["submission_id"], "SUB-000124")
        self.assertEqual([p.name for p in self.state.parent.glob("*.tmp")], [])


# --------------------------------------------------------------------------- #
# 2. runner: gates, WARNs, escalation, cooldown
# --------------------------------------------------------------------------- #
class TestGateFailBlocks(TempLedgerCase):
    def test_gate_fail_raises_and_never_touches_the_driver(self) -> None:
        directory = self.submission()
        driver = FakePortalDriver()
        with self.assertRaises(runner.PreflightBlockedError) as ctx:
            runner.run_single(directory, driver, **self.runner_kwargs(
                gate_runner=lambda *a, **k: gate_report({"G4": "FAIL"},
                                                        ["G4: dossier.pdf has no text layer"])))
        self.assertIn("G4", str(ctx.exception))
        self.assertEqual(driver.prefill_calls, [])
        self.assertEqual(driver.wait_calls, 0)
        self.assertFalse((directory / "submitted.json").exists())
        self.assertEqual(self.ledger()["submissions"], [])

    def test_gate_fail_aborts_a_whole_queue_before_any_submit(self) -> None:
        first = self.submission("SUB-000124", "slot124.xyz")
        second = self.submission("SUB-000125", "slot125.xyz")
        driver = FakePortalDriver()
        seen: list[str] = []

        def gate_runner(submission_dir, **kwargs):
            seen.append(Path(submission_dir).name)
            if Path(submission_dir).name == "SUB-000125":
                return gate_report({"G5": "FAIL"}, ["G5: unredacted NIK on page 6"])
            return gate_report()

        with self.assertRaises(runner.PreflightBlockedError):
            runner.run_queue([first, second], driver, **self.runner_kwargs(
                gate_runner=gate_runner))
        self.assertEqual(seen, ["SUB-000124", "SUB-000125"])
        self.assertEqual(driver.prefill_calls, [],
                         "a later gate FAIL must stop the queue before item #1 is sent")

    def test_missing_dossier_and_claims_are_aborted(self) -> None:
        directory = self.submission()
        (directory / "dossier.pdf").unlink()
        with self.assertRaises(runner.SubmissionAbortedError):
            runner.load_payload(directory)
        (directory / "claims.json").unlink()
        with self.assertRaises(runner.SubmissionAbortedError):
            runner.load_payload(directory)

    def test_payload_reads_normalized_domain_and_absolute_paths(self) -> None:
        directory = self.submission()
        claims = json.loads((directory / "claims.json").read_text(encoding="utf-8"))
        claims["seed_domain"] = "https://WWW.Slot124.XYZ/path"
        (directory / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
        payload = runner.load_payload(directory, cluster="CL-7", points=18)
        self.assertEqual(payload.seed_domain, "slot124.xyz")
        self.assertEqual(payload.submission_id, "SUB-000124")
        self.assertTrue(payload.claims_path.is_absolute())
        self.assertTrue(payload.dossier_path.is_absolute())
        self.assertEqual(payload.cluster_id, "CL-7")
        self.assertEqual(payload.points, 18)


class TestWarnDecisions(TempLedgerCase):
    def warn_runner(self, directory: Path, *, prompts=None, interactive=True,
                    summary_note: str = "G1: quote verification and raw re-fetch are human work"):
        answers = ScriptedInput(prompts if prompts is not None else ["y", "re-fetched by hand"])
        kwargs = self.runner_kwargs(
            interactive=interactive,
            gate_runner=lambda *a, **k: gate_report({"G1": "WARN"}, [summary_note]),
            input_fn=answers,
            dry_run=True,
        )
        return kwargs, answers

    def test_unresolved_warn_blocks_when_not_interactive(self) -> None:
        directory = self.submission()
        kwargs, _ = self.warn_runner(directory, interactive=False)
        with self.assertRaises(runner.PreflightBlockedError) as ctx:
            runner.run_single(directory, FakePortalDriver(), **kwargs)
        self.assertIn("G1", str(ctx.exception))
        self.assertFalse((directory / "warn_decisions.json").exists())

    def test_interactive_approval_persists_and_is_reused(self) -> None:
        directory = self.submission()
        warn_gates = lambda *a, **k: gate_report({"G1": "WARN"}, [  # noqa: E731
            "G1: quote verification and raw re-fetch are human work"])

        summary = runner.preflight_submission(directory, gate_runner=warn_gates,
                                              state_path=str(self.state), now=IN_WINDOW)

        # persist=False must not create the decision file.
        runner.resolve_warnings(summary, interactive=True,
                                input_fn=ScriptedInput(["y", "checked by hand"]),
                                output_fn=self.out, persist=False)
        self.assertFalse((directory / "warn_decisions.json").exists())

        decisions = runner.resolve_warnings(summary, interactive=True,
                                            input_fn=ScriptedInput(["y", "checked by hand"]),
                                            output_fn=self.out)
        self.assertEqual([d.gate for d in decisions], ["G1"])
        self.assertEqual(decisions[0].reason, "checked by hand")
        saved = json.loads((directory / "warn_decisions.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["decisions"][0]["gate"], "G1")
        self.assertEqual(saved["decisions"][0]["notes_digest"], decisions[0].notes_digest)

        # Second run: no prompt at all, the saved decision covers the same WARN.
        silent = ScriptedInput([])
        reused = runner.resolve_warnings(summary, interactive=True, input_fn=silent,
                                         output_fn=self.out)
        self.assertEqual(silent.prompts, [], "an unchanged WARN must not be re-prompted")
        self.assertEqual([d.gate for d in reused], ["G1"])
        self.assertIn("reusing saved decision", self.out.text)

    def test_stale_decision_does_not_cover_a_new_warn(self) -> None:
        directory = self.submission()
        summary = runner.preflight_submission(
            directory,
            gate_runner=lambda *a, **k: gate_report({"G1": "WARN"}, ["G1: first warning text"]),
            state_path=str(self.state), now=IN_WINDOW)
        runner.resolve_warnings(summary, interactive=True,
                                input_fn=ScriptedInput(["y", "first"]), output_fn=self.out)

        changed = runner.preflight_submission(
            directory,
            gate_runner=lambda *a, **k: gate_report({"G1": "WARN"}, ["G1: different text now"]),
            state_path=str(self.state), now=IN_WINDOW)
        with self.assertRaises(runner.PreflightBlockedError):
            runner.resolve_warnings(changed, interactive=False, output_fn=self.out)

    def test_declining_a_warn_stops_the_run(self) -> None:
        directory = self.submission()
        summary = runner.preflight_submission(
            directory,
            gate_runner=lambda *a, **k: gate_report({"G5": "WARN"}, ["G5: possible PII"]),
            state_path=str(self.state), now=IN_WINDOW)
        with self.assertRaises(runner.PreflightBlockedError):
            runner.resolve_warnings(summary, interactive=True,
                                    input_fn=ScriptedInput(["n"]), output_fn=self.out)
        self.assertFalse((directory / "warn_decisions.json").exists())

    def test_approval_without_a_reason_is_refused(self) -> None:
        directory = self.submission()
        summary = runner.preflight_submission(
            directory,
            gate_runner=lambda *a, **k: gate_report({"G5": "WARN"}, ["G5: possible PII"]),
            state_path=str(self.state), now=IN_WINDOW)
        with self.assertRaises(runner.PreflightBlockedError) as ctx:
            runner.resolve_warnings(summary, interactive=True,
                                    input_fn=ScriptedInput(["y", "   "]), output_fn=self.out)
        self.assertIn("reason", str(ctx.exception))

    def test_warn_blocks_the_driver_on_a_real_run(self) -> None:
        directory = self.submission()
        driver = FakePortalDriver()
        with self.assertRaises(runner.PreflightBlockedError):
            runner.run_single(directory, driver, **self.runner_kwargs(
                gate_runner=lambda *a, **k: gate_report({"G1": "WARN"},
                                                        ["G1: quotes not re-fetched"])))
        self.assertEqual(driver.prefill_calls, [])


class TestEscalationGuard(TempLedgerCase):
    def _summary(self, directory: Path, *, cluster: str = "CL-401", full: int = 0) -> GateSummary:
        data = self.ledger()
        for n in range(full):
            data["submissions"].append({
                "submission_id": f"SUB-9{n:05d}",
                "submitted_at": (IN_WINDOW - timedelta(days=2)).isoformat(timespec="seconds"),
                "cluster": "", "full_point": True, "updates": 0,
            })
        self.state.write_text(json.dumps(data), encoding="utf-8")
        return runner.preflight_submission(
            directory, cluster=cluster, gate_runner=lambda *a, **k: gate_report(),
            state_path=str(self.state), now=IN_WINDOW)

    def test_new_cluster_slot_needs_confirmation(self) -> None:
        summary = self._summary(self.submission())
        self.assertTrue(runner.escalation_triggers(summary))
        with self.assertRaises(runner.PreflightBlockedError):
            runner.check_escalation_guard(summary, interactive=False, output_fn=self.out)
        # Explicit flag lets it through.
        runner.check_escalation_guard(summary, interactive=False, confirm_slot=True,
                                      output_fn=self.out)

    def test_interactive_confirmation_is_honoured(self) -> None:
        summary = self._summary(self.submission())
        answers = ScriptedInput(["y"])
        runner.check_escalation_guard(summary, interactive=True, input_fn=answers,
                                      output_fn=self.out)
        self.assertEqual(len(answers.prompts), 1)
        with self.assertRaises(runner.PreflightBlockedError):
            runner.check_escalation_guard(summary, interactive=True,
                                          input_fn=ScriptedInput(["n"]), output_fn=self.out)

    def test_overflow_and_cap_are_flagged(self) -> None:
        # Five clusters already counting -> this one lands at #6, i.e. x0.5.
        data = self.ledger()
        data["clusters"] = {f"CL-{n}": {"points": 10, "counts": True, "multiplier": 1.0}
                            for n in range(5)}
        self.state.write_text(json.dumps(data), encoding="utf-8")
        summary = runner.preflight_submission(
            self.submission(), cluster="CL-999",
            gate_runner=lambda *a, **k: gate_report(), state_path=str(self.state), now=IN_WINDOW)
        self.assertEqual(summary.slot_info["cluster_rank"], 6)
        self.assertEqual(summary.slot_info["cluster_multiplier"], 0.5)
        self.assertTrue(any("x0.5" in t for t in runner.escalation_triggers(summary)))

        capped = self._summary(self.submission("SUB-000200", "slot200.xyz"),
                               cluster="", full=ql.FULL_POINT_LIMIT)
        self.assertTrue(any("cap is spent" in t for t in runner.escalation_triggers(capped)))

    def test_an_update_never_asks_for_a_slot(self) -> None:
        directory = self.submission()
        with contextlib.redirect_stdout(io.StringIO()):
            ql.record_submission(str(self.state), self.ledger(), submission_id="SUB-000124",
                                 domain="slot124.xyz", at=IN_WINDOW)
        summary = runner.preflight_submission(
            directory, is_update=True, gate_runner=lambda *a, **k: gate_report(),
            state_path=str(self.state), now=IN_WINDOW)
        self.assertEqual(runner.escalation_triggers(summary), [])


class TestCooldown(TempLedgerCase):
    def test_cooldown_refuses_then_sleeps_with_injected_sleep(self) -> None:
        data = self.ledger()
        data["submissions"].append({
            "submission_id": "SUB-000100",
            "submitted_at": (IN_WINDOW - timedelta(seconds=120)).isoformat(timespec="seconds"),
            "cluster": "", "full_point": True, "updates": 0, "seed_domain": "slot100.xyz",
        })
        self.state.write_text(json.dumps(data), encoding="utf-8")

        with self.assertRaises(runner.CooldownActiveError) as ctx:
            runner.wait_for_cooldown(str(self.state), wait_cooldown=False,
                                     now_fn=lambda: IN_WINDOW, output_fn=self.out)
        self.assertIn("180", str(ctx.exception))

        slept: list[float] = []
        clock = {"t": IN_WINDOW}

        def fake_sleep(seconds: float) -> None:
            slept.append(seconds)
            clock["t"] = clock["t"] + timedelta(seconds=seconds)

        runner.wait_for_cooldown(str(self.state), wait_cooldown=True,
                                 now_fn=lambda: clock["t"], sleep_fn=fake_sleep,
                                 output_fn=self.out)
        self.assertEqual(sum(slept), 180.0)
        self.assertTrue(all(s <= 10.0 for s in slept), f"steps must be <=10s: {slept}")
        self.assertIn("cooldown: clear", self.out.text)

    def test_no_cooldown_returns_immediately(self) -> None:
        called: list[float] = []
        runner.wait_for_cooldown(str(self.state), wait_cooldown=False,
                                 now_fn=lambda: IN_WINDOW, sleep_fn=called.append,
                                 output_fn=self.out)
        self.assertEqual(called, [])


# --------------------------------------------------------------------------- #
# 3. runner: happy paths, updates, dry run
# --------------------------------------------------------------------------- #
class TestHappyPath(TempLedgerCase):
    def test_run_single_submits_finalizes_and_freezes(self) -> None:
        directory = self.submission()
        driver = FakePortalDriver(portal_id="PORTAL-555")
        result = runner.run_single(directory, driver, **self.runner_kwargs(
            cluster="", confirm_slot=True))

        self.assertEqual(result["status"], "submitted")
        self.assertEqual(result["portal_submission_id"], "PORTAL-555")
        self.assertEqual(len(driver.prefill_calls), 1)
        self.assertEqual(driver.prefill_calls[0][0], "SUB-000124")
        self.assertEqual(driver.wait_calls, 1)
        self.assertTrue(driver.closed is False)  # the CLI owns closing, not the runner

        submitted = json.loads((directory / "submitted.json").read_text(encoding="utf-8"))
        self.assertEqual(submitted["portal_submission_id"], "PORTAL-555")
        self.assertEqual(submitted["submitted_at"], "2026-12-06T12:00:30+07:00")
        self.assertEqual(len(submitted["hashes"]["claims.json"]), 64)
        self.assertEqual(len(submitted["hashes"]["dossier.pdf"]), 64)
        self.assertEqual(len(submitted["hashes"]["evidence/manifest.json"]), 64)
        self.assertEqual(submitted["updates"], [])

        ledger = self.ledger()
        self.assertEqual(len(ledger["submissions"]), 1)
        self.assertEqual(ledger["submissions"][0]["submission_id"], "SUB-000124")
        self.assertEqual(ledger["submissions"][0]["seed_domain"], "slot124.xyz")
        self.assertEqual(ledger["submissions"][0]["portal_submission_id"], "PORTAL-555")

        evidence = directory / "evidence"
        for name in ("headers.txt", "page.html", "shot.png", "manifest.json"):
            mode = stat.S_IMODE((evidence / name).stat().st_mode)
            self.assertEqual(mode & 0o222, 0, f"{name} must be frozen read-only")
        updates_mode = stat.S_IMODE((evidence / "updates" / "note.txt").stat().st_mode)
        self.assertTrue(updates_mode & 0o200, "evidence/updates/ must stay writable")
        with open(evidence / "updates" / "topup.txt", "w", encoding="utf-8") as fh:
            fh.write("a fifth top-up is still allowed\n")

    def test_unconfirmed_submission_records_nothing(self) -> None:
        directory = self.submission()
        driver = FakePortalDriver(confirmed=False)
        with self.assertRaises(runner.SubmissionAbortedError):
            runner.run_single(directory, driver, **self.runner_kwargs())
        self.assertFalse((directory / "submitted.json").exists())
        self.assertEqual(self.ledger()["submissions"], [])
        self.assertTrue(stat.S_IMODE((directory / "evidence" / "headers.txt").stat().st_mode) & 0o200)

    def test_failed_fill_aborts_without_touching_the_ledger(self) -> None:
        directory = self.submission()
        driver = FakePortalDriver(fill_ok=False)
        with self.assertRaises(runner.SubmissionAbortedError):
            runner.run_single(directory, driver, **self.runner_kwargs())
        self.assertEqual(driver.wait_calls, 0)
        self.assertEqual(self.ledger()["submissions"], [])

    def test_ledger_failure_prints_a_recovery_command(self) -> None:
        directory = self.submission()
        payload = runner.load_payload(directory)
        outcome = SubmitOutcome(confirmed=True, portal_submission_id="PORTAL-1",
                               confirmation_url="https://imphnen.dev/x",
                               confirmation_text="ok", submitted_at="2026-12-06T12:00:30+07:00")
        # A state path whose parent is an existing *file* cannot be written.
        broken = self.tmp / "not-a-dir"
        broken.write_text("x", encoding="utf-8")
        with self.assertRaises(Exception):
            runner.finalize_submission(payload, outcome, state_path=str(broken),
                                       now=IN_WINDOW, output_fn=self.out)
        text = self.out.text
        self.assertIn("RECOVERY:", text)
        self.assertIn("scripts/quota_ledger.py", text)
        self.assertIn("--submission SUB-000124", text)
        self.assertIn("--portal-id PORTAL-1", text)
        # The submission record still landed: the human needs it to resync.
        self.assertTrue((directory / "submitted.json").is_file())


class TestQueue(TempLedgerCase):
    def test_queue_processes_two_items_with_a_cooldown_between(self) -> None:
        first = self.submission("SUB-000124", "slot124.xyz")
        second = self.submission("SUB-000125", "slot125.xyz")
        driver = FakePortalDriver()
        slept: list[float] = []
        clock = {"t": IN_WINDOW}

        def fake_sleep(seconds: float) -> None:
            slept.append(seconds)
            clock["t"] = clock["t"] + timedelta(seconds=seconds)

        results = runner.run_queue(
            [first, second], driver,
            state_path=str(self.state), now=IN_WINDOW, interactive=False,
            confirm_slot=True, gate_runner=lambda *a, **k: gate_report(),
            output_fn=self.out, sleep_fn=fake_sleep, now_fn=lambda: clock["t"])

        self.assertEqual([r["status"] for r in results], ["submitted", "submitted"])
        self.assertEqual([c[0] for c in driver.prefill_calls], ["SUB-000124", "SUB-000125"])
        self.assertTrue(slept, "the second submission must wait out the cooldown")
        self.assertLessEqual(max(slept), 10.0)
        ledger = self.ledger()
        self.assertEqual([s["submission_id"] for s in ledger["submissions"]],
                         ["SUB-000124", "SUB-000125"])

    def test_empty_queue_is_refused(self) -> None:
        with self.assertRaises(runner.PreflightBlockedError):
            runner.run_queue([], FakePortalDriver(), state_path=str(self.state),
                             now=IN_WINDOW, output_fn=self.out)


class TestUpdate(TempLedgerCase):
    def _recorded(self) -> Path:
        directory = self.submission()
        data = self.ledger()
        ql.record_submission(str(self.state), data, submission_id="SUB-000124",
                             domain="slot124.xyz", cluster="CL-1", at=IN_WINDOW)
        # An update must be allowed even inside the 5-minute cooldown.
        return directory

    def test_run_update_skips_cooldown_and_appends_history(self) -> None:
        directory = self._recorded()
        driver = FakePortalDriver(portal_id="PORTAL-UPD")
        result = runner.run_update(directory, driver, state_path=str(self.state),
                                   now=IN_WINDOW, interactive=False,
                                   gate_runner=lambda *a, **k: gate_report(),
                                   output_fn=self.out)
        self.assertEqual(result["status"], "submitted")
        self.assertEqual(len(driver.prefill_calls), 1)

        ledger = self.ledger()
        self.assertEqual(ledger["submissions"][0]["updates"], 1)
        self.assertEqual(len(ledger["submissions"]), 1, "an update never adds a submission")

        submitted = json.loads((directory / "submitted.json").read_text(encoding="utf-8"))
        self.assertEqual(len(submitted["updates"]), 1)
        self.assertEqual(submitted["updates"][0]["portal_submission_id"], "PORTAL-UPD")
        self.assertEqual(submitted["portal_submission_id"], "PORTAL-UPD")

    def test_update_refused_after_five(self) -> None:
        directory = self._recorded()
        for _ in range(ql.MAX_UPDATES):
            runner.run_update(directory, FakePortalDriver(), state_path=str(self.state),
                              now=IN_WINDOW, interactive=False,
                              gate_runner=lambda *a, **k: gate_report(), output_fn=self.out)
        driver = FakePortalDriver()
        with self.assertRaises(runner.PreflightBlockedError) as ctx:
            runner.run_update(directory, driver, state_path=str(self.state),
                              now=IN_WINDOW, interactive=False,
                              gate_runner=lambda *a, **k: gate_report(), output_fn=self.out)
        self.assertIn("G7", str(ctx.exception))
        self.assertEqual(driver.prefill_calls, [])

    def test_update_of_unrecorded_submission_is_blocked_by_g7(self) -> None:
        directory = self.submission("SUB-000777", "slot777.xyz")
        with self.assertRaises(runner.PreflightBlockedError) as ctx:
            runner.run_update(directory, FakePortalDriver(), state_path=str(self.state),
                              now=IN_WINDOW, interactive=False,
                              gate_runner=lambda *a, **k: gate_report(), output_fn=self.out)
        self.assertIn("not in the ledger", str(ctx.exception))


class TestDryRun(TempLedgerCase):
    def test_dry_run_checks_everything_and_writes_nothing(self) -> None:
        directory = self.submission()
        driver = FakePortalDriver()
        before = self.state.read_text(encoding="utf-8")
        result = runner.run_single(directory, driver, **self.runner_kwargs(dry_run=True))

        self.assertEqual(result["status"], "dry_run")
        self.assertEqual(driver.prefill_calls, [], "dry run must never fill the form")
        self.assertEqual(driver.wait_calls, 0)
        self.assertFalse((directory / "submitted.json").exists())
        self.assertFalse((directory / "warn_decisions.json").exists())
        self.assertEqual(self.state.read_text(encoding="utf-8"), before,
                         "dry run must not mutate the ledger")
        self.assertTrue(stat.S_IMODE((directory / "evidence" / "headers.txt").stat().st_mode) & 0o200,
                        "dry run must not freeze evidence")

    def test_dry_run_still_blocks_on_a_gate_fail(self) -> None:
        directory = self.submission()
        with self.assertRaises(runner.PreflightBlockedError):
            runner.run_single(directory, FakePortalDriver(), **self.runner_kwargs(
                dry_run=True,
                gate_runner=lambda *a, **k: gate_report({"G0": "FAIL"}, ["G0: bad seed_domain"])))

    def test_dry_run_records_warn_decisions_so_the_next_run_can_be_unattended(self) -> None:
        """A WARN approval is human judgement, not a side effect: --dry-run keeps it."""
        directory = self.submission()
        before = self.state.read_text(encoding="utf-8")
        runner.run_single(directory, FakePortalDriver(), **self.runner_kwargs(
            dry_run=True, interactive=True,
            gate_runner=lambda *a, **k: gate_report({"G1": "WARN"}, ["G1: quotes not re-fetched"]),
            input_fn=ScriptedInput(["y", "re-fetched by hand"])))

        saved = json.loads((directory / "warn_decisions.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["decisions"][0]["reason"], "re-fetched by hand")
        self.assertEqual(self.state.read_text(encoding="utf-8"), before)
        self.assertFalse((directory / "submitted.json").exists())

        # The unattended re-run reuses the decision and never prompts.
        silent = ScriptedInput([])
        result = runner.run_single(directory, FakePortalDriver(), **self.runner_kwargs(
            dry_run=True, gate_runner=lambda *a, **k: gate_report(
                {"G1": "WARN"}, ["G1: quotes not re-fetched"]),
            input_fn=silent))
        self.assertEqual(silent.prompts, [])
        self.assertEqual(result["status"], "dry_run")


class TestGateReportMerge(unittest.TestCase):
    """run_gates.py's JSON omits G0/G2/G4/G5; its printed summary carries them."""

    def test_printed_summary_fills_in_the_missing_gates(self) -> None:
        stdout = ("G0  WARN\nG1  WARN\nG2  PASS\nG3  PASS\n"
                  "G4  WARN\nG5  WARN\nG6  PASS\nG7  PASS\n\nOVERALL: WARN\n")
        merged = runner.merge_stdout_gates({"G6": "PASS", "G3": "PASS", "G1": "WARN",
                                           "G7": "PASS"}, stdout)
        self.assertEqual(set(merged), set(runner.GATE_ORDER))
        self.assertEqual(merged["G0"], "WARN")
        self.assertEqual(merged["G4"], "WARN")

    def test_a_disagreement_never_softens_a_fail(self) -> None:
        merged = runner.merge_stdout_gates({"G0": "FAIL", "G1": "PASS"}, "G0  WARN\nG1  WARN\n")
        self.assertEqual(merged["G0"], "FAIL")
        self.assertEqual(merged["G1"], "WARN")

    def test_note_lines_are_not_read_as_statuses(self) -> None:
        merged = runner.merge_stdout_gates({}, "  - G6: gitleaks not installed\nG5  FAIL\n")
        self.assertEqual(merged, {"G5": "FAIL"})


# --------------------------------------------------------------------------- #
# 4. CLI smoke tests
# --------------------------------------------------------------------------- #
class TestCli(TempLedgerCase):
    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPTS_DIR / "auto_submit.py"), *args],
                              capture_output=True, text=True, cwd=str(REPO_ROOT))

    def test_top_level_help(self) -> None:
        proc = self._run("--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for command in ("inspect", "submit", "queue", "update"):
            self.assertIn(command, proc.stdout)

    def test_submit_help(self) -> None:
        proc = self._run("submit", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for flag in ("--submission", "--dry-run", "--confirm-slot", "--non-interactive",
                     "--wait-cooldown"):
            self.assertIn(flag, proc.stdout)

    def test_submit_dry_run_exit_code_and_output(self) -> None:
        directory = self.submission()
        # Real gate_runner is used here, so drive it through the CLI only for argument
        # handling: a submission with no dossier fails before any gate runs.
        proc = self._run("submit", "--submission", str(directory), "--state", str(self.state),
                         "--dry-run", "--non-interactive", "--now", "2026-12-06T12:00:00+07:00")
        self.assertIn(proc.returncode, (0, 1))
        self.assertNotIn("Traceback", proc.stdout + proc.stderr)

    def test_unknown_subcommand_is_a_usage_error(self) -> None:
        proc = self._run("nope")
        self.assertEqual(proc.returncode, 2)

    def test_missing_manifest_is_blocked(self) -> None:
        proc = self._run("queue", "--manifest", str(self.tmp / "nope.txt"),
                         "--state", str(self.state), "--dry-run", "--non-interactive")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("BLOCKED", proc.stderr)

    def test_portal_driver_is_lazy(self) -> None:
        """Importing auto_submit and running --help must not eagerly load portal.py."""
        probe = subprocess.run(
            [sys.executable, "-c",
             "import sys, scripts.auto_submit; "
             "assert 'scripts.submit.portal' not in sys.modules"],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)
        proc = self._run("--help")
        self.assertEqual(proc.returncode, 0)
        source = (SCRIPTS_DIR / "auto_submit.py").read_text(encoding="utf-8")
        self.assertIn("from scripts.submit.portal import CdpPortalDriver  # lazy on purpose",
                      source)

    def test_make_driver_wires_cdp_portal_driver(self) -> None:
        """After merging submit-cdp, make_driver instantiates CdpPortalDriver cleanly."""
        import scripts.auto_submit as auto_submit
        from scripts.submit.portal import CdpPortalDriver

        driver = auto_submit.make_driver(
            selectors=str(SCRIPTS_DIR / "submit" / "selectors.json"),
            profile_dir=str(self.tmp / "ext-profile"),
            cdp_port=9229,
        )
        self.assertIsInstance(driver, CdpPortalDriver)
        self.assertEqual(driver.cdp_port, 9229)

    def test_inspect_write_selectors_preserves_nested_schema(self) -> None:
        """--write-selectors merges suggested roles inside selectors.json['selectors']."""
        import argparse
        import scripts.auto_submit as auto_submit

        sel_file = self.tmp / "selectors.json"
        base = {
            "submit_url": "https://imphnen.dev/hackaton-anti-judol/submit",
            "login_path_fragment": "/hackaton-anti-judol/masuk",
            "selectors": {
                "seed_domain_input": ["input[name='seed_domain']"],
                "dossier_file_input": ["input[type='file'][accept*='pdf']"],
            },
        }
        sel_file.write_text(json.dumps(base, indent=2), encoding="utf-8")

        class _InspectDriver:
            def inspect_form(self, url=None):
                return {
                    "url": "https://imphnen.dev/hackaton-anti-judol/submit",
                    "suggested_selectors": {
                        "seed_domain_input": ["input#live-domain", "input[name='seed_domain']"],
                        "claims_file_input": ["input#live-claims"],
                    },
                }

            def close(self):
                pass

        orig_make_driver = auto_submit.make_driver
        auto_submit.make_driver = lambda *a, **kw: _InspectDriver()
        try:
            args = argparse.Namespace(
                url=None, selectors=str(sel_file), profile_dir=None,
                cdp_port=None, write_selectors=True,
            )
            rc = auto_submit.cmd_inspect(args)
        finally:
            auto_submit.make_driver = orig_make_driver

        self.assertEqual(rc, 0)
        saved = json.loads(sel_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["submit_url"], base["submit_url"])
        self.assertNotIn("seed_domain_input", saved)
        self.assertEqual(
            saved["selectors"]["seed_domain_input"],
            ["input#live-domain", "input[name='seed_domain']"],
        )
        self.assertEqual(saved["selectors"]["claims_file_input"], ["input#live-claims"])
        self.assertEqual(
            saved["selectors"]["dossier_file_input"],
            ["input[type='file'][accept*='pdf']"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
