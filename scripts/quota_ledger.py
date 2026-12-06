#!/usr/bin/env python3
"""Team-level submission ledger: cooldown, update quota, full-point caps, clusters.

The handbook puts four limits on the *team*, not on a submission (HB §5.3, §6.1):

  5 minutes between new submissions          -> one owner submits at a time
  5 evidence updates per submission allowed  -> counted per submission_id
  60 full-point submissions                  -> number 61 onward scores x0.5
  4 clusters at full value                   -> cluster 5+ scores x0.5
  20 points per cluster                      -> reported per cluster row

This script is the bookkeeping gate (G7). It refuses to let you submit past the
cooldown and it tells you, before you send, what the submission is actually worth.

State lives in state/quota.json (git-ignored: it contains submission ids and
timestamps, which are cheap to rebuild and noisy to commit).

  python3 scripts/quota_ledger.py init
  python3 scripts/quota_ledger.py status
  python3 scripts/quota_ledger.py check  --submission SUB-000124 --cluster CL-00441
  python3 scripts/quota_ledger.py record --submission SUB-000124 --cluster CL-00441 \
          --prune   # --prune marks this submission as the full-point one (default)
  python3 scripts/quota_ledger.py update --submission SUB-000124
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7))
DEFAULT = "state/quota.json"
COOLDOWN = timedelta(minutes=5)
MAX_UPDATES = 5
FULL_POINT_LIMIT = 60
FULL_CLUSTERS = 4
CLUSTER_CAP = 20

TEMPLATE = {
    "team": "",
    "window": {"opens": "2026-12-05T00:00:00+07:00", "closes": "2026-12-06T00:00:00+07:00"},
    "submissions": [],
    "clusters": {},
}


def load(path: str) -> dict:
    if not os.path.isfile(path):
        return json.loads(json.dumps(TEMPLATE))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


def parse(ts: str) -> datetime:
    v = ts.replace("Z", "+00:00")
    d = datetime.fromisoformat(v)
    return d if d.tzinfo else d.replace(tzinfo=WIB)


_NOW_OVERRIDE: datetime | None = None


def now() -> datetime:
    """Real clock, unless --now was passed (replay/self-test)."""
    return _NOW_OVERRIDE or datetime.now(WIB)


def last_new(data: dict) -> datetime | None:
    stamps = [parse(s["submitted_at"]) for s in data["submissions"] if s.get("submitted_at")]
    return max(stamps) if stamps else None


def cooldown_remaining(data: dict) -> timedelta:
    last = last_new(data)
    if last is None:
        return timedelta(0)
    return max(timedelta(0), last + COOLDOWN - now())


def full_point_count(data: dict) -> int:
    return sum(1 for s in data["submissions"] if s.get("full_point"))


def cluster_value(data: dict, cluster: str) -> tuple[int, float]:
    """Return (rank, multiplier) for this cluster if it were the next one."""
    known = [c for c in data["clusters"] if c != cluster and data["clusters"][c].get("counts")]
    rank = len(known) + 1
    return rank, (1.0 if rank <= FULL_CLUSTERS else 0.5)


def cmd_status(args) -> int:
    data = load(args.state)
    subs = data["submissions"]
    w = data.get("window", {})
    in_window = True
    if w.get("opens"):
        in_window = parse(w["opens"]) <= now() < parse(w["closes"])
    print(f"team            : {data.get('team') or '(unset)'}")
    print(f"now             : {now().isoformat(timespec='seconds')}")
    print(f"submit window   : {'OPEN' if in_window else 'CLOSED / not yet open'} "
          f"({w.get('opens')} .. {w.get('closes')})")
    print(f"submissions     : {len(subs)} recorded, {full_point_count(data)} full-point "
          f"(cap {FULL_POINT_LIMIT}; after that x0.5)")
    cd = cooldown_remaining(data)
    print(f"cooldown        : {'READY' if cd == timedelta(0) else f'{cd} remaining'}")
    half = sum(1 for c in data["clusters"].values() if c.get("counts") and c.get("multiplier") == 0.5)
    print(f"clusters        : {len(data['clusters'])} tracked "
          f"({min(FULL_CLUSTERS, len(data['clusters']))} at x1.0, {half} at x0.5)")
    for cid, c in sorted(data["clusters"].items()):
        mult = c.get("multiplier", 1.0)
        print(f"  {cid:<12} points {c.get('points', 0):>2}/{CLUSTER_CAP}  x{mult}  "
              f"{'counts' if c.get('counts') else 'overflow (x0.5)'}")
    if subs:
        print("last 5:")
        for s in subs[-5:]:
            print(f"  {s['submission_id']:<14} {s['submitted_at']}  {s.get('cluster','-'):<12} "
                  f"{'full' if s.get('full_point') else 'half'}  updates {s.get('updates',0)}/{MAX_UPDATES}")
    return 0


def cmd_check(args) -> int:
    data = load(args.state)
    bad = []
    w = data.get("window", {})
    if w.get("opens") and not (parse(w["opens"]) <= now() < parse(w["closes"])):
        bad.append("outside the submit window 2026-12-05 00:00 .. 2026-12-06 00:00 WIB")
    cd = cooldown_remaining(data)
    if cd > timedelta(0):
        bad.append(f"cooldown: {cd} left before the next new submission (HB §5.3)")
    dup = [s for s in data["submissions"] if s["submission_id"] == args.submission]
    if dup:
        bad.append(f"{args.submission} already recorded -- re-submitting is idempotent; "
                   f"use `update` instead (HB §5.3)")
    fp = full_point_count(data)
    if fp < FULL_POINT_LIMIT:
        slot = f"{fp + 1} of {FULL_POINT_LIMIT} -> full points"
    else:
        slot = f"cap spent ({fp}/{FULL_POINT_LIMIT}) -> this one scores x0.5"
    print(f"submission      : {args.submission}")
    print(f"full-point slot : {slot}")
    if args.cluster:
        rank, mult = cluster_value(data, args.cluster)
        print(f"cluster         : {args.cluster} would take counting slot #{rank} -> x{mult}"
              + ("" if mult == 1.0 else " (only the first 4 clusters count fully, HB §6.1)"))
    if bad:
        print("\nREFUSED:")
        for b in bad:
            print("  - " + b)
        return 1
    print("\nOK: clear to submit.")
    return 0


def cmd_record(args) -> int:
    data = load(args.state)
    rc = cmd_check(args)
    if rc != 0:
        return rc
    fp = full_point_count(data)
    full = fp < FULL_POINT_LIMIT
    data["submissions"].append({
        "submission_id": args.submission,
        "submitted_at": now().isoformat(timespec="seconds"),
        "cluster": args.cluster or "",
        "full_point": full,
        "updates": 0,
    })
    if args.cluster:
        c = data["clusters"].setdefault(args.cluster, {"points": 0, "counts": False, "multiplier": 1.0})
        if not c.get("counts"):
            rank = sum(1 for x in data["clusters"].values() if x.get("counts")) + 1
            c["counts"] = True
            c["multiplier"] = 1.0 if rank <= FULL_CLUSTERS else 0.5
        c["points"] = min(CLUSTER_CAP, c.get("points", 0) + (args.points or 0))
    save(args.state, data)
    print(f"recorded {args.submission} at {now().isoformat(timespec='seconds')}"
          f" ({'full' if full else 'x0.5'})")
    print(f"next new submission allowed after "
          f"{(now() + COOLDOWN).isoformat(timespec='seconds')}")
    return 0


def cmd_update(args) -> int:
    data = load(args.state)
    for s in data["submissions"]:
        if s["submission_id"] == args.submission:
            if s["updates"] >= MAX_UPDATES:
                print(f"REFUSED: {args.submission} already used {MAX_UPDATES}/{MAX_UPDATES} updates (HB §5.3)")
                return 1
            s["updates"] += 1
            save(args.state, data)
            print(f"{args.submission}: evidence update {s['updates']}/{MAX_UPDATES} recorded; "
                  f"the 5-minute cooldown is not consumed by an update")
            return 0
    print(f"REFUSED: {args.submission} is not recorded yet")
    return 1


def cmd_init(args) -> int:
    if os.path.isfile(args.state) and not args.force:
        print(f"{args.state} exists; pass --force to reset")
        return 1
    save(args.state, json.loads(json.dumps(TEMPLATE)))
    print(f"wrote {args.state}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Hackathon 303 quota and cooldown ledger")
    ap.add_argument("--state", default=DEFAULT)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--now", help="override the clock (ISO 8601 with offset), for replay")
        return p

    p = common(sub.add_parser("init")); p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_init)
    p = common(sub.add_parser("status")); p.set_defaults(fn=cmd_status)
    for name, fn in (("check", cmd_check), ("record", cmd_record)):
        p = common(sub.add_parser(name))
        p.add_argument("--submission", required=True)
        p.add_argument("--cluster", default="")
        p.add_argument("--points", type=int, default=0)
        p.set_defaults(fn=fn)
    p = common(sub.add_parser("update")); p.add_argument("--submission", required=True); p.set_defaults(fn=cmd_update)

    args = ap.parse_args(argv)
    global _NOW_OVERRIDE
    if getattr(args, "now", None):
        _NOW_OVERRIDE = parse(args.now)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
