#!/usr/bin/env python3
"""One command that runs Gate G0-G7 for a submission directory.

  python3 scripts/run_gates.py --submission submissions/SUB-000123
  python3 scripts/run_gates.py --submission submissions/SUB-000123 --prepare

`--prepare` runs the build steps first (dossier PDF, evidence manifest, reuse
check), then every gate. Without it, the gates only read what already exists, so
the result is reproducible from the tree.

Exit code: 0 only when no gate is FAIL. WARN means a human must decide; the
specific decision is printed.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def sh(cmd: list[str], capture: bool = True) -> tuple[int, str]:
    p = subprocess.run(cmd, capture_output=capture, text=True, cwd=ROOT)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def section(title: str) -> None:
    print(f"\n=== {title} " + "=" * max(0, 70 - len(title)))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--submission", required=True)
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--now", help="override clock for the cooldown checks")
    ap.add_argument("--cluster", default="", help="cluster id for the quota ledger")
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)

    sub = args.submission.rstrip("/")
    claims = os.path.join(sub, "claims.json")
    pdf = os.path.join(sub, "dossier.pdf")
    gates: dict[str, str] = {}
    notes: list[str] = []

    if args.prepare:
        section("prepare: rebuild the dossier and re-hash the evidence")
        if os.path.isfile(os.path.join(sub, "dossier.md")):
            rc, out = sh([sys.executable, os.path.join(HERE, "build_dossier.py"),
                          "--submission", sub])
            print(out.rstrip())
            if rc != 0:
                gates["G4"] = "FAIL"
                notes.append("G4: build_dossier.py refused -- fix that before the gates mean anything")
        else:
            notes.append(f"prepare: no {sub}/dossier.md, so nothing was rebuilt")
        ev = os.path.join(sub, "evidence")
        if os.path.isdir(ev):
            rc, out = sh([sys.executable, os.path.join(HERE, "capture_evidence.py"),
                          "--dir", sub, "--check-reuse"])
            print(out.rstrip())
            if rc != 0:
                gates["G1"] = "FAIL"
                notes.append("G1: an artefact is byte-identical to another submission's")
        else:
            notes.append(f"prepare: no {ev}/, so the reuse check was skipped")

    section("G6 secrets and Netra key hygiene")
    rc, out = sh(["gitleaks", "detect", "--no-git", "--redact", "--exit-code", "7"])
    if rc == 127:
        gates["G6"] = "WARN"
        notes.append("G6: gitleaks not installed -- install it before the submission window")
    else:
        gates["G6"] = "PASS" if rc == 0 else "FAIL"
        print(out.strip()[-600:])
        if rc != 0:
            notes.append("G6: a secret pattern was found under the repository root")

    git_rc, tracked = sh(["git", "ls-files"])
    if git_rc == 0:
        tracked = tracked.splitlines()
        leaked = [f for f in tracked if f == ".env" or f.endswith("/.env")]
        print(f"tracked .env files: {leaked or 'none'}")
        if leaked:
            gates["G6"] = "FAIL"
            notes.append(f"G6: real env files are tracked: {leaked}")
    else:
        print("git: no commits yet -- nothing is tracked, so nothing can leak via git")

    section("G3 Netra AI usage proof")
    try:
        data = json.load(open(claims, encoding="utf-8"))
    except Exception as exc:
        print(f"cannot read {claims}: {exc}")
        return 2
    ai = " ".join(str(x) for x in data.get("ai_used") or []).lower()
    ok = "deepseek/deepseek-v4.1-flash:uncensored" in ai and "netra" in ai
    print(f"ai_used: {data.get('ai_used')}")
    gates["G3"] = "PASS" if ok else "FAIL"
    if not ok:
        notes.append("G3: ai_used must name the model and the Netra channel (HB §4.2)")
    log = os.path.join(sub, "evidence", "ai_calls.jsonl")
    if os.path.isfile(log):
        n = sum(1 for _ in open(log, encoding="utf-8"))
        print(f"local call log: {n} calls in {log}")
    else:
        notes.append("G3: no evidence/ai_calls.jsonl -- the dashboard log or this file must exist")

    section("G0/G2/G4/G5 submission validation")
    cmd = [sys.executable, os.path.join(HERE, "validate_submission.py"),
           "--claims", claims, "--pdf", pdf,
           "--catalogue", "docs/agents/CONTRACTS.md"]
    if args.now:
        cmd += ["--now", args.now]
    rc, out = sh(cmd)
    print(out.rstrip())
    for line in out.splitlines():
        parts = line.split()
        if len(parts) > 2 and parts[0] in ("G0", "G2", "G4", "G5"):
            level = None
            for token in parts[:8]:
                if token in ("PASS", "FAIL", "WARN"):
                    level = token
                    break
            if level == "FAIL":
                gates[parts[0]] = "FAIL"
            elif level == "WARN" and gates.get(parts[0]) != "FAIL":
                gates.setdefault(parts[0], "WARN")
            else:
                gates.setdefault(parts[0], "PASS")
    gates.setdefault("G1", "WARN")
    notes.append("G1: quote verification and raw re-fetch are human work -- see CONTRACTS §8")

    section("G7 cooldown, update quota and caps")
    state = "state/quota.json"
    cmd = [sys.executable, os.path.join(HERE, "quota_ledger.py"), "--state", state, "check",
           "--submission", data.get("submission_id", "?"), "--cluster", args.cluster or ""]
    if args.now:
        cmd += ["--now", args.now]
    rc, out = sh(cmd)
    print(out.rstrip())
    if "REFUSED" in out:
        gates["G7"] = "FAIL"
        notes.append("G7: the ledger refuses this submission -- see the reason above")
    else:
        gates["G7"] = "PASS"

    section("Summary")
    order = ["G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7"]
    worst = "PASS"
    for g in order:
        st = gates.get(g, "WARN")
        print(f"{g}  {st}")
        if st == "FAIL":
            worst = "FAIL"
        elif st == "WARN" and worst != "FAIL":
            worst = "WARN"
    print(f"\nOVERALL: {worst}")
    for n in notes:
        print("  - " + n)

    if args.json:
        json.dump({"submission": sub, "gates": gates, "overall": worst, "notes": notes},
                  open(args.json, "w", encoding="utf-8"), indent=2)
        print(f"wrote {args.json}")
    return 0 if worst == "PASS" else (1 if worst == "FAIL" else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
