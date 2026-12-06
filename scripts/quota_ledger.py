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
import re
import sys
import tempfile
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
    "window": {"opens": "2026-12-06T00:00:00+07:00", "closes": "2026-12-07T00:00:00+07:00"},
    "submissions": [],
    "clusters": {},
}


class LedgerError(Exception):
    """A refused ledger mutation (cooldown, duplicate id, update quota spent)."""


def load(path: str) -> dict:
    if not os.path.isfile(path):
        return json.loads(json.dumps(TEMPLATE))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save(path: str, data: dict) -> None:
    """Write the ledger atomically: a half-written quota file loses the cooldown clock."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".quota.", suffix=".tmp", dir=directory)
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


def parse(ts: str) -> datetime:
    v = ts.replace("Z", "+00:00")
    d = datetime.fromisoformat(v)
    return d if d.tzinfo else d.replace(tzinfo=WIB)


_NOW_OVERRIDE: datetime | None = None


def now() -> datetime:
    """Real clock, unless --now was passed (replay/self-test)."""
    return _NOW_OVERRIDE or datetime.now(WIB)


_DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def normalize_domain(raw: str) -> str:
    """Bare hostname: lowercase, no scheme, no www, no path/port, no trailing dot.

    Returns "" for an empty value so callers can treat `--domain` as optional.
    Raises ValueError for a value that is not a bare multi-label hostname.
    """
    if not isinstance(raw, str):
        raise ValueError("domain must be a string")
    v = raw.strip().lower()
    if not v:
        return ""
    for scheme in ("https://", "http://", "//"):
        if v.startswith(scheme):
            v = v[len(scheme):]
            break
    v = re.split(r"[/?#]", v, maxsplit=1)[0]
    while v.startswith("www."):
        v = v[4:]
    v = re.split(r":", v, maxsplit=1)[0]
    v = v.strip(".")
    if not _DOMAIN_RE.fullmatch(v):
        raise ValueError(f"invalid bare hostname {raw!r} (normalized: {v!r})")
    return v


def window_bounds(data: dict) -> tuple[datetime | None, datetime | None]:
    w = data.get("window") or {}
    opens = parse(w["opens"]) if w.get("opens") else None
    closes = parse(w["closes"]) if w.get("closes") else None
    return opens, closes


def inside_window(data: dict, at: datetime | None = None) -> bool:
    """True when `at` sits inside the configured submit window (no window set -> True)."""
    opens, closes = window_bounds(data)
    if opens is None or closes is None:
        return True
    at = at or now()
    return opens <= at < closes


def find_submission(data: dict, submission_id: str) -> dict | None:
    for s in data.get("submissions", []):
        if s.get("submission_id") == submission_id:
            return s
    return None


def find_by_domain(data: dict, domain: str) -> dict | None:
    """Locate an already recorded submission by its seed domain (case-insensitive)."""
    target = (domain or "").strip().lower()
    if not target:
        return None
    for s in data.get("submissions", []):
        if str(s.get("seed_domain", "")).strip().lower() == target:
            return s
    return None


def last_new(data: dict) -> datetime | None:
    stamps = [parse(s["submitted_at"]) for s in data["submissions"] if s.get("submitted_at")]
    return max(stamps) if stamps else None


def cooldown_remaining(data: dict, at: datetime | None = None) -> timedelta:
    last = last_new(data)
    if last is None:
        return timedelta(0)
    return max(timedelta(0), last + COOLDOWN - (at or now()))


def full_point_count(data: dict) -> int:
    return sum(1 for s in data["submissions"] if s.get("full_point"))


def cluster_value(data: dict, cluster: str) -> tuple[int, float]:
    """Return (rank, multiplier) for this cluster if it were the next one."""
    known = [c for c in data["clusters"] if c != cluster and data["clusters"][c].get("counts")]
    rank = len(known) + 1
    return rank, (1.0 if rank <= FULL_CLUSTERS else 0.5)


def slot_info(data: dict, cluster: str = "", at: datetime | None = None) -> dict:
    """What spending this submission would cost, without mutating anything."""
    fp = full_point_count(data)
    info: dict = {
        "full_point_count": fp,
        "full_point_limit": FULL_POINT_LIMIT,
        "full_point_slot": fp + 1 if fp < FULL_POINT_LIMIT else None,
        "full_point_multiplier": 1.0 if fp < FULL_POINT_LIMIT else 0.5,
        "cooldown_seconds": cooldown_remaining(data, at).total_seconds(),
        "cluster": "",
        "cluster_rank": None,
        "cluster_multiplier": None,
        "cluster_is_new": False,
    }
    if cluster:
        existing = data["clusters"].get(cluster)
        already_counts = bool(existing and existing.get("counts"))
        rank, mult = cluster_value(data, cluster)
        info.update({
            "cluster": cluster,
            "cluster_rank": rank,
            "cluster_multiplier": mult if not already_counts else float(existing.get("multiplier", mult)),
            "cluster_is_new": not already_counts,
            "cluster_already_counting": already_counts,
        })
    return info


def evaluate_check(data: dict, submission_id: str, *, cluster: str = "", domain: str = "",
                   now_dt: datetime | None = None, ignore_cooldown: bool = False) -> dict:
    """Decide whether a *new* submission may be recorded, without printing or writing.

    Returns a dict with a boolean `ok`, human-readable `reasons` for a refusal, and
    the slot/cooldown numbers so callers can preview the cost of submitting.
    """
    at = now_dt or now()
    reasons: list[str] = []

    if not inside_window(data, at):
        opens, closes = window_bounds(data)
        reasons.append(
            f"outside the submit window {opens.isoformat()} .. {closes.isoformat()} WIB"
            if opens and closes else "outside the configured submit window"
        )

    cd = cooldown_remaining(data, at)
    if cd > timedelta(0) and not ignore_cooldown:
        reasons.append(f"cooldown: {cd} left before the next new submission (HB §5.3)")

    if find_submission(data, submission_id):
        reasons.append(f"{submission_id} already recorded -- re-submitting is idempotent; "
                       f"use `update` instead (HB §5.3)")

    norm = normalize_domain(domain)
    if norm:
        prior = find_by_domain(data, norm)
        if prior and prior.get("submission_id") != submission_id:
            reasons.append(f"{norm} is already recorded as {prior.get('submission_id')} -- "
                           f"re-submitting the same seed_domain is idempotent: no extra points "
                           f"and no cooldown cut; top up that submission with `update` instead "
                           f"(HB §5.3)")

    info = slot_info(data, cluster, at)
    return {
        "ok": not reasons,
        "reasons": reasons,
        "cooldown_seconds": info["cooldown_seconds"],
        "full_point_count": info["full_point_count"],
        "full_point_limit": info["full_point_limit"],
        "full_point_slot": info["full_point_slot"],
        "full_point_multiplier": info["full_point_multiplier"],
        "cluster_rank": info["cluster_rank"],
        "cluster_multiplier": info["cluster_multiplier"],
        "cluster_is_new": info["cluster_is_new"],
    }


def record_submission(state: str, data: dict, *, submission_id: str, cluster: str = "",
                      points: int = 0, domain: str = "", portal_submission_id: str = "",
                      at: datetime | None = None) -> dict:
    """Append a new submission to a loaded ledger and save it. Returns the new row."""
    at = at or now()
    fp = full_point_count(data)
    row = {
        "submission_id": submission_id,
        "submitted_at": at.isoformat(timespec="seconds"),
        "cluster": cluster or "",
        "full_point": fp < FULL_POINT_LIMIT,
        "updates": 0,
        "seed_domain": normalize_domain(domain),
        "portal_submission_id": portal_submission_id or "",
    }
    data.setdefault("submissions", []).append(row)
    if cluster:
        c = data.setdefault("clusters", {}).setdefault(
            cluster, {"points": 0, "counts": False, "multiplier": 1.0})
        if not c.get("counts"):
            rank = sum(1 for x in data["clusters"].values() if x.get("counts")) + 1
            c["counts"] = True
            c["multiplier"] = 1.0 if rank <= FULL_CLUSTERS else 0.5
        c["points"] = min(CLUSTER_CAP, c.get("points", 0) + (points or 0))
    save(state, data)
    return row


def record_update(state: str, data: dict, *, submission_id: str) -> dict:
    """Spend one evidence update (max 5, HB §5.3). Raises LedgerError when refused."""
    row = find_submission(data, submission_id)
    if row is None:
        raise LedgerError(f"{submission_id} is not recorded yet")
    if row.get("updates", 0) >= MAX_UPDATES:
        raise LedgerError(f"{submission_id} already used {MAX_UPDATES}/{MAX_UPDATES} updates (HB §5.3)")
    row["updates"] = row.get("updates", 0) + 1
    save(state, data)
    return row


def cmd_status(args) -> int:
    data = load(args.state)
    subs = data["submissions"]
    w = data.get("window", {})
    in_window = inside_window(data)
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
    try:
        domain = normalize_domain(getattr(args, "domain", "") or "")
    except ValueError as exc:
        print(f"REFUSED:\n  - {exc}")
        return 1
    result = evaluate_check(data, args.submission, cluster=args.cluster or "", domain=domain)
    fp = result["full_point_count"]
    if result["full_point_slot"]:
        slot = f"{result['full_point_slot']} of {FULL_POINT_LIMIT} -> full points"
    else:
        slot = f"cap spent ({fp}/{FULL_POINT_LIMIT}) -> this one scores x0.5"
    print(f"submission      : {args.submission}")
    if domain:
        print(f"seed_domain     : {domain}")
    print(f"full-point slot : {slot}")
    if args.cluster:
        rank, mult = result["cluster_rank"], result["cluster_multiplier"]
        print(f"cluster         : {args.cluster} would take counting slot #{rank} -> x{mult}"
              + ("" if mult == 1.0 else " (only the first 4 clusters count fully, HB §6.1)"))
    if result["reasons"]:
        print("\nREFUSED:")
        for b in result["reasons"]:
            print("  - " + b)
        return 1
    print("\nOK: clear to submit.")
    return 0


def cmd_record(args) -> int:
    data = load(args.state)
    rc = cmd_check(args)
    if rc != 0:
        return rc
    try:
        domain = normalize_domain(getattr(args, "domain", "") or "")
    except ValueError as exc:
        print(f"REFUSED:\n  - {exc}")
        return 1
    row = record_submission(
        args.state, data,
        submission_id=args.submission,
        cluster=args.cluster or "",
        points=args.points or 0,
        domain=domain,
        portal_submission_id=getattr(args, "portal_id", "") or "",
    )
    print(f"recorded {args.submission} at {row['submitted_at']}"
          f" ({'full' if row['full_point'] else 'x0.5'})")
    print(f"next new submission allowed after "
          f"{(now() + COOLDOWN).isoformat(timespec='seconds')}")
    return 0


def cmd_update(args) -> int:
    data = load(args.state)
    try:
        row = record_update(args.state, data, submission_id=args.submission)
    except LedgerError as exc:
        print(f"REFUSED: {exc}")
        return 1
    print(f"{args.submission}: evidence update {row['updates']}/{MAX_UPDATES} recorded; "
          f"the 5-minute cooldown is not consumed by an update")
    return 0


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
        p.add_argument("--domain", default="",
                       help="seed domain of this submission (idempotency + audit trail)")
        p.add_argument("--portal-id", dest="portal_id", default="",
                       help="submission id returned by imphnen.dev")
        p.set_defaults(fn=fn)
    p = common(sub.add_parser("update")); p.add_argument("--submission", required=True); p.set_defaults(fn=cmd_update)

    args = ap.parse_args(argv)
    global _NOW_OVERRIDE
    if getattr(args, "now", None):
        _NOW_OVERRIDE = parse(args.now)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
