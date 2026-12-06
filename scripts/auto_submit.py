#!/usr/bin/env python3
"""Gated semi-automatic submission CLI for Hackathon 303 (imphnen.dev).

  python3 scripts/auto_submit.py --help
  python3 scripts/auto_submit.py inspect --url https://imphnen.dev/hackaton-anti-judol/submit
  python3 scripts/auto_submit.py submit --submission submissions/SUB-000124 --dry-run
  python3 scripts/auto_submit.py queue  --manifest queue.txt --confirm-slot
  python3 scripts/auto_submit.py update --submission submissions/SUB-000124 --portal-id ABC123

Nothing here bypasses the gates: `submit`, `queue` and `update` all run Gate G0-G7
first and refuse to touch the portal on a FAIL or an undecided WARN. `--dry-run`
does everything except the portal, so it is safe to run at any time.

The CDP driver is imported lazily, only for a live browser action, so this file
works (and its tests run) whether or not scripts/submit/portal.py exists yet.
"""

from __future__ import annotations

import argparse
import inspect
import json
import sys
from pathlib import Path
from typing import Optional

# Make `python3 scripts/auto_submit.py ...` work from the repo root without PYTHONPATH.
_HERE = Path(__file__).resolve().parent
ROOT = _HERE.parent
for _p in (str(ROOT), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from scripts.submit import runner  # noqa: E402

EXIT_OK = 0
EXIT_BLOCKED = 1
EXIT_USAGE = 2


# --------------------------------------------------------------------------- #
# Driver wiring (lazy: imported only for a live browser action)
# --------------------------------------------------------------------------- #
def make_driver(selectors: Optional[str] = None, profile_dir: Optional[str] = None,
                cdp_port: Optional[int] = None):
    """Build a CdpPortalDriver, passing only the arguments its constructor accepts.

    The driver lands on a sibling branch, so its signature is discovered at call time
    instead of being hard-coded here.
    """
    try:
        from scripts.submit.portal import CdpPortalDriver  # lazy on purpose
    except ImportError as exc:  # pragma: no cover - depends on the merged branch
        raise SystemExit(
            f"the live portal driver is not available ({exc}). "
            f"scripts/submit/portal.py must be merged in before a real submission; "
            f"--dry-run works without it."
        )

    wanted = {
        "selectors": selectors,
        "selectors_path": selectors,
        "profile_dir": profile_dir,
        "user_data_dir": profile_dir,
        "cdp_port": cdp_port,
        "port": cdp_port,
    }
    try:
        accepted = set(inspect.signature(CdpPortalDriver).parameters)
    except (TypeError, ValueError):  # pragma: no cover - exotic callables
        accepted = set()
    kwargs = {name: value for name, value in wanted.items()
              if value is not None and name in accepted}
    return CdpPortalDriver(**kwargs)


def _output(line: str = "") -> None:
    print(line, flush=True)


def _report(result: dict, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
        return
    gates = result.get("gates") or {}
    gate_text = " ".join(f"{g}={gates.get(g, 'MISSING')}" for g in runner.GATE_ORDER)
    _output("")
    _output(f"{result['status'].upper()}: {result['submission_id']} [{result['seed_domain']}] "
            f"gates {gate_text}")
    if result.get("portal_submission_id"):
        _output(f"  portal submission id : {result['portal_submission_id']}")
    if result.get("confirmation_url"):
        _output(f"  confirmation url     : {result['confirmation_url']}")
    if result.get("report_path"):
        _output(f"  submitted.json       : {result['report_path']}")


def _close(driver) -> None:
    if driver is None:
        return
    close = getattr(driver, "close", None)
    if callable(close):
        close()


# --------------------------------------------------------------------------- #
# Subtasks
# --------------------------------------------------------------------------- #
def cmd_inspect(args) -> int:
    driver = make_driver(args.selectors, args.profile_dir, args.cdp_port)
    try:
        report = driver.inspect_form(args.url)
    finally:
        _close(driver)
    print(json.dumps(report, indent=2, sort_keys=True))

    suggested = report.get("suggested_selectors") if isinstance(report, dict) else None
    if args.write_selectors and suggested:
        target = Path(args.selectors or (_HERE / "submit" / "selectors.json"))
        current: dict = {}
        if target.is_file():
            try:
                loaded = json.loads(target.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    current = loaded
            except json.JSONDecodeError:
                current = {}
        if isinstance(suggested, dict):
            selectors_map = current.get("selectors")
            if not isinstance(selectors_map, dict):
                selectors_map = {}
                current["selectors"] = selectors_map
            merged_roles = 0
            for role, candidates in suggested.items():
                if not isinstance(candidates, list) or not candidates:
                    continue
                existing = selectors_map.get(role)
                existing_list = existing if isinstance(existing, list) else []
                combined: list[str] = []
                for sel in [*candidates, *existing_list]:
                    if isinstance(sel, str) and sel and sel not in combined:
                        combined.append(sel)
                selectors_map[role] = combined
                merged_roles += 1
        else:  # pragma: no cover - defensive
            merged_roles = 0
        runner._write_json_atomic(target, current)
        print(f"merged {merged_roles} suggested selector role(s) into {target}", file=sys.stderr)
    elif args.write_selectors:
        print("no suggested_selectors in the report; the selectors file was left alone",
              file=sys.stderr)
    return EXIT_OK


def _run_guarded(fn, *, as_json: bool) -> int:
    """Run a runner entry point, mapping its refusals onto exit codes."""
    try:
        result = fn()
    except runner.PreflightBlockedError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return EXIT_BLOCKED
    except runner.CooldownActiveError as exc:
        print(f"COOLDOWN: {exc}", file=sys.stderr)
        return EXIT_BLOCKED
    except runner.SubmissionAbortedError as exc:
        print(f"ABORTED: {exc}", file=sys.stderr)
        return EXIT_BLOCKED
    except runner.LedgerError as exc:
        print(f"LEDGER: {exc}", file=sys.stderr)
        return EXIT_BLOCKED

    if isinstance(result, list):
        for item in result:
            _report(item, as_json=as_json)
        return EXIT_OK
    _report(result, as_json=as_json)
    return EXIT_OK


def cmd_submit(args) -> int:
    driver = None if args.dry_run else make_driver(args.selectors, args.profile_dir, args.cdp_port)
    try:
        return _run_guarded(lambda: runner.run_single(
            args.submission,
            driver,
            cluster=args.cluster,
            points=args.points,
            state_path=args.state,
            now=args.now,
            prepare=args.prepare,
            wait_cooldown=args.wait_cooldown,
            dry_run=args.dry_run,
            interactive=not args.non_interactive,
            confirm_slot=args.confirm_slot,
            submit_url=args.url,
        ), as_json=args.json)
    finally:
        _close(driver)


def cmd_queue(args) -> int:
    directories = list(args.submissions or [])
    if args.manifest:
        manifest = Path(args.manifest)
        if not manifest.is_file():
            print(f"BLOCKED: manifest not found: {manifest}", file=sys.stderr)
            return EXIT_BLOCKED
        for line in manifest.read_text(encoding="utf-8").splitlines():
            entry = line.strip()
            if entry and not entry.startswith("#"):
                directories.append(entry)
    if not directories:
        print("BLOCKED: no submissions given (use --submissions or --manifest)", file=sys.stderr)
        return EXIT_BLOCKED

    driver = None if args.dry_run else make_driver(args.selectors, args.profile_dir, args.cdp_port)
    try:
        return _run_guarded(lambda: runner.run_queue(
            directories,
            driver,
            cluster=args.cluster,
            points=args.points,
            state_path=args.state,
            now=args.now,
            prepare=args.prepare,
            dry_run=args.dry_run,
            interactive=not args.non_interactive,
            confirm_slot=args.confirm_slot,
            submit_url=args.url,
        ), as_json=args.json)
    finally:
        _close(driver)


def cmd_update(args) -> int:
    driver = None if args.dry_run else make_driver(args.selectors, args.profile_dir, args.cdp_port)
    try:
        return _run_guarded(lambda: runner.run_update(
            args.submission,
            driver,
            portal_submission_id=args.portal_id,
            state_path=args.state,
            now=args.now,
            prepare=args.prepare,
            dry_run=args.dry_run,
            interactive=not args.non_interactive,
            submit_url=args.url,
        ), as_json=args.json)
    finally:
        _close(driver)


# --------------------------------------------------------------------------- #
# Parser
# --------------------------------------------------------------------------- #
def _browser_flags(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
    p.add_argument("--selectors", default=None,
                   help="selectors JSON (default: scripts/submit/selectors.json)")
    p.add_argument("--profile-dir", dest="profile_dir", default=None,
                   help="Chromium profile directory for the CDP driver")
    p.add_argument("--cdp-port", dest="cdp_port", type=int, default=None,
                   help="CDP port of an already running browser")
    return p


def _gate_flags(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
    p.add_argument("--state", default=runner.DEFAULT_STATE,
                   help="quota ledger state file (default: state/quota.json)")
    p.add_argument("--now", default=None, help="override the clock (ISO 8601 with offset)")
    p.add_argument("--prepare", action="store_true",
                   help="rebuild the dossier and re-hash evidence before gating")
    p.add_argument("--dry-run", dest="dry_run", action="store_true",
                   help="run every check but never touch the portal or the ledger")
    p.add_argument("--non-interactive", dest="non_interactive", action="store_true",
                   help="never prompt: an undecided WARN or an unconfirmed slot is a hard stop")
    p.add_argument("--json", action="store_true", help="machine-readable result on stdout")
    return p


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="auto_submit.py",
        description="Gated semi-automatic submission runner for Hackathon 303 (imphnen.dev).",
        epilog="Every command refuses to touch the portal while a gate FAILs or a WARN is "
               "undecided. Start with --dry-run.",
    )
    ap.add_argument("--version", action="version", version="auto_submit 1.0")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("inspect", help="dump the submit form's suggested selectors")
    p.add_argument("--url", default=None, help="form URL to inspect")
    p.add_argument("--selectors", default=None)
    p.add_argument("--profile-dir", dest="profile_dir", default=None)
    p.add_argument("--cdp-port", dest="cdp_port", type=int, default=None)
    p.add_argument("--write-selectors", dest="write_selectors", action="store_true",
                   help="merge suggested_selectors into the selectors file")
    p.set_defaults(fn=cmd_inspect)

    p = _gate_flags(_browser_flags(sub.add_parser(
        "submit", help="preflight and submit one directory")))
    p.add_argument("--submission", required=True, help="submissions/<SUB-ID>")
    p.add_argument("--cluster", default="")
    p.add_argument("--points", type=int, default=0)
    p.add_argument("--wait-cooldown", dest="wait_cooldown", action="store_true",
                   help="sleep out the 5-minute cooldown instead of refusing")
    p.add_argument("--confirm-slot", dest="confirm_slot", action="store_true",
                   help="explicitly consent to spending a full-point cluster slot")
    p.add_argument("--url", default=None, help="submit page URL")
    p.set_defaults(fn=cmd_submit)

    p = _gate_flags(_browser_flags(sub.add_parser(
        "queue", help="preflight a batch, then submit it")))
    p.add_argument("--submissions", nargs="+", default=None, help="one or more submission dirs")
    p.add_argument("--manifest", default=None,
                   help="text file with one submission dir per line (blank lines and # ignored)")
    p.add_argument("--cluster", default="")
    p.add_argument("--points", type=int, default=0)
    p.add_argument("--confirm-slot", dest="confirm_slot", action="store_true",
                   help="explicitly consent to spending a full-point cluster slot")
    p.add_argument("--url", default=None, help="submit page URL")
    p.set_defaults(fn=cmd_queue)

    p = _gate_flags(_browser_flags(sub.add_parser(
        "update", help="top up an existing submission")))
    p.add_argument("--submission", required=True)
    p.add_argument("--portal-id", dest="portal_id", default="",
                   help="submission id returned by imphnen.dev (for the record)")
    p.add_argument("--url", default=None, help="submit page URL")
    p.set_defaults(fn=cmd_update)

    return ap


def main(argv: Optional[list] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return int(args.fn(args))
    except KeyboardInterrupt:
        print("interrupted: nothing after this point ran", file=sys.stderr)
        return EXIT_BLOCKED
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - one clear line beats a traceback for an operator
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_BLOCKED


if __name__ == "__main__":
    sys.exit(main())
