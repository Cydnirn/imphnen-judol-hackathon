#!/usr/bin/env python3
"""Hackathon 303 submission gate validator.

Mechanical part of Gates G0, G1, G2, G3, G4 and G5. It does not decide whether a
claim is *true* -- only whether the submission is structurally admissible and
internally consistent. A human still reads the evidence pages (G1) and the
cluster reasoning (G2).

Usage:
  python3 scripts/validate_submission.py \
      --claims submissions/SUB-000123/claims.json \
      --pdf    submissions/SUB-000123/dossier.pdf \
      --now    2026-12-05T15:02:00+07:00          # optional, default: real clock
      --catalogue docs/agents/CONTRACTS.md        # cross-check item_code table
      --json   /tmp/gate.json                     # machine-readable result

Exit codes: 0 all checks pass, 1 at least one FAIL, 2 bad invocation.
Requires: pdftotext and pdfinfo (poppler-utils) on PATH.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone

# --------------------------------------------------------------------------- #
# Lampiran A catalogue -- single source of truth for the validator.
# Mirrors docs/agents/CONTRACTS.md §3. Verified against the table by
# --catalogue. Do not edit one without the other.
# --------------------------------------------------------------------------- #
CATALOGUE: dict[str, tuple[int, str]] = {
    # A.1 Bukti dasar
    "EVID_BASIC": (1, "AUTO"),
    "EVID_ACTIVE": (1, "AUTO"),
    "EVID_KEYWORD": (1, "AUTO"),
    "EVID_FINGERPRINT": (1, "AUTO"),
    "LINK_ALT": (2, "AUTO"),
    # A.2 Klaster
    "KLASTER_SIG1": (1, "AUTO"),
    "KLASTER_SIG2": (2, "AUTO"),
    "KLASTER_3": (3, "AUTO"),
    "KLASTER_10": (3, "AUTO"),
    "KLASTER_DOSSIER": (3, "SEMI"),
    # A.3 Akses lebih dalam (DEEP_* excluded — not accepted by imphnen.dev)
    # A.4 Uang dan legal
    "LEGAL_CLAIM": (2, "AUTO"),
    "LEGAL_INCONSISTENT": (3, "SEMI"),
    "ADS_NETWORK": (3, "AUTO"),
    "ADS_REDIRECT": (3, "AUTO"),
    "ADS_AUDIT": (3, "AUTO"),
    "ADS_STORE": (3, "AUTO"),
    "PAY_BANK": (4, "SEMI"),
    "PAY_EWALLET": (4, "SEMI"),
    "PAY_QRIS": (4, "SEMI"),
    "PAY_VA": (4, "AUTO"),
    "PAY_MAP": (4, "SEMI"),
    "PAY_DOSSIER": (4, "JURI"),
    # A.5 Tindakan terverifikasi (milestone: highest wins, never summed)
    "ACT_TICKET": (3, "SEMI"),
    "ACT_ADUAN": (3, "SEMI"),
    "ACT_ACK": (4, "SEMI"),
    "ACT_AD": (5, "JURI"),
    "ACT_NXDOMAIN": (5, "AUTO"),
    "ACT_BLOCK": (5, "AUTO"),
    "ACT_MULTIRAIL": (5, "SEMI"),
    "ACT_FULL": (5, "JURI"),
}

CATEGORIES = {"judol", "penipuan", "ilegal_lain", "tidak_yakin"}
REQUIRED_KEYS = [
    "submission_id",
    "team",
    "seed_domain",
    "category_claim",
    "found_at",
    "claims",
    "cluster_claim",
    "tools_used",
    "ai_used",
    "contact",
]
MODEL_ID = "deepseek/deepseek-v4.1-flash:uncensored"
MAX_PDF_BYTES = 25 * 1024 * 1024
CLUSTER_CAP = 20
POINT5_REQUIRES = 4  # point 5 needs a valid 1..4 item in the same submission

# Lampiran D's ten-section dossier order, used by the G4 page-mapping check.
# The handbook allows a different order, so --pagemap can override any entry.
# A claim must sit on a page whose detected section number is in its allowed set.
SECTION_FOR = {
    "EVID_BASIC": {2, 3},
    "EVID_ACTIVE": {2, 3},
    "EVID_KEYWORD": {3},
    "EVID_FINGERPRINT": {3, 4},
    "LINK_ALT": {3, 4},
    "KLASTER_SIG1": {4},
    "KLASTER_SIG2": {4},
    "KLASTER_3": {4},
    "KLASTER_10": {4},
    "KLASTER_DOSSIER": {4},
    "PAY_BANK": {5},
    "PAY_EWALLET": {5},
    "PAY_QRIS": {5},
    "PAY_VA": {5},
    "PAY_MAP": {5},
    "PAY_DOSSIER": {5},
    "ADS_NETWORK": {6},
    "ADS_AUDIT": {6},
    "ADS_STORE": {6},
    "ADS_REDIRECT": {6, 7},
    "LEGAL_CLAIM": {8},
    "LEGAL_INCONSISTENT": {8},
    "ACT_TICKET": {9, 10},
    "ACT_ADUAN": {9, 10},
    "ACT_ACK": {9, 10},
    "ACT_AD": {9, 10},
    "ACT_NXDOMAIN": {9, 10},
    "ACT_BLOCK": {9, 10},
    "ACT_MULTIRAIL": {9, 10},
    "ACT_FULL": {9, 10},
}

# Two-label public suffixes seen in Indonesian / regional hostnames. Not a full
# PSL: enough to stop the common "subdomain counted as a new domain" error.
MULTI_SUFFIX = {
    "co.id", "ac.id", "or.id", "web.id", "sch.id", "go.id", "mil.id", "net.id",
    "biz.id", "my.id", "ponpes.id", "desa.id", "co.uk", "org.uk", "com.au",
    "co.jp", "com.sg", "com.my", "co.in", "com.br", "com.tr", "co.za",
    # Free-host registries (ADR-006). These must stay identical to
    # `scripts/crawler/schema.py`: this file dedupes `cluster_claim` for G2, and
    # two different opinions about what a registrable domain is would let a
    # cluster of *.pages.dev sites collapse into one "pages.dev" entry here while
    # the scanner counted them separately.
    "pages.dev", "blogspot.com", "vercel.app", "netlify.app", "github.io",
    "weebly.com", "web.app", "firebaseapp.com", "r2.dev", "workers.dev",
}

results: list[dict] = []


def add(gate: str, name: str, ok: bool | None, detail: str, level: str | None = None):
    """ok=True -> PASS, ok=False -> FAIL, ok=None -> WARN (needs a human)."""
    if level is None:
        level = "PASS" if ok is True else ("FAIL" if ok is False else "WARN")
    results.append({"gate": gate, "check": name, "level": level, "detail": detail})


def fail(gate, name, detail):
    add(gate, name, False, detail)


def ok(gate, name, detail):
    add(gate, name, True, detail)


def warn(gate, name, detail):
    add(gate, name, None, detail)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def run(cmd: list[str]) -> tuple[int, str, str]:
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def pdf_pages(path: str) -> int:
    rc, out, err = run(["pdfinfo", path])
    if rc != 0:
        raise RuntimeError(f"pdfinfo failed: {err.strip()}")
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    if not m:
        raise RuntimeError("pdfinfo produced no page count")
    return int(m.group(1))


def pdf_page_text(path: str, page: int) -> str:
    rc, out, err = run(["pdftotext", "-f", str(page), "-l", str(page), path, "-"])
    if rc != 0:
        raise RuntimeError(f"pdftotext page {page} failed: {err.strip()}")
    return out


def etld1(host: str) -> str:
    labels = [x for x in host.lower().strip(".").split(".") if x]
    if len(labels) <= 2:
        return ".".join(labels)
    last2 = ".".join(labels[-2:])
    return ".".join(labels[-3:]) if last2 in MULTI_SUFFIX else last2


def normalize_domain(value: str) -> tuple[str | None, list[str]]:
    """Return (normalized, problems). Mirrors HB §5.1 and Lampiran C item 1."""
    problems: list[str] = []
    raw = value
    if not isinstance(value, str) or not value.strip():
        return None, ["not a non-empty string"]
    v = value.strip()
    if v != v.lower():
        problems.append("contains uppercase")
    if "://" in v:
        problems.append("contains a scheme")
    if "/" in v:
        problems.append("contains a path")
    if ":" in v:
        problems.append("contains a port")
    v = v.lower().removeprefix("https://").removeprefix("http://").split("/")[0].split(":")[0]
    if v.startswith("www."):
        problems.append("has a www prefix")
        v = v[4:]
    v = v.strip(".")
    if not re.fullmatch(r"(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+", v):
        problems.append("is not a bare multi-label hostname")
    if v != raw:
        problems.append(f"normalizes to {v!r}")
    return v, problems


def parse_instant(value: str) -> datetime:
    v = value.strip()
    if v.endswith("Z"):
        v = v[:-1] + "+00:00"
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is None:
        raise ValueError("no UTC offset")
    return dt


def parse_catalogue_md(path: str) -> dict[str, tuple[int, str]]:
    """Read `| CODE | points | CLASS |` rows out of CONTRACTS.md."""
    found: dict[str, tuple[int, str]] = {}
    row = re.compile(r"^\|\s*([A-Z][A-Z0-9_]+)\s*\|\s*(\d)\s*\|\s*(AUTO|SEMI|JURI)\s*\|")
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = row.match(line.strip())
            if m and m.group(1) in CATALOGUE:
                found[m.group(1)] = (int(m.group(2)), m.group(3))
    return found


# --------------------------------------------------------------------------- #
# G0 -- claims schema and normalization
# --------------------------------------------------------------------------- #
def gate_g0(claims: dict, now: datetime, pages: int):
    missing = [k for k in REQUIRED_KEYS if k not in claims]
    if missing:
        fail("G0", "schema", f"missing required keys: {', '.join(missing)}")
    else:
        ok("G0", "schema", f"all {len(REQUIRED_KEYS)} required keys present")

    unknown_extra = [k for k in claims if k not in REQUIRED_KEYS]
    if unknown_extra:
        warn("G0", "schema:extra", f"keys not in Lampiran B (tolerated, harmless): {', '.join(unknown_extra)}")

    dom, problems = normalize_domain(claims.get("seed_domain", ""))
    if problems:
        fail("G0", "seed_domain", f"{claims.get('seed_domain')!r}: " + "; ".join(problems))
    else:
        ok("G0", "seed_domain", f"{dom} (lowercase, no www, no path, no port)")

    cat = claims.get("category_claim")
    if cat not in CATEGORIES:
        fail("G0", "category_claim", f"{cat!r} not in {sorted(CATEGORIES)}")
    else:
        ok("G0", "category_claim", cat)
        if cat == "tidak_yakin":
            warn("G0", "category_claim:tidak_yakin",
                 "escalation gate: the handbook asks for the reasoning in the summary (HB §13.11)")

    found_raw = claims.get("found_at")
    try:
        found_at = parse_instant(found_raw)
    except Exception as exc:
        fail("G0", "found_at", f"{found_raw!r} is not ISO 8601 with an offset ({exc})")
    else:
        age = now - found_at
        if age < timedelta(minutes=-5):
            fail("G0", "found_at", f"{found_raw} is {-age} in the future relative to --now")
        elif age > timedelta(hours=24):
            fail("G0", "found_at", f"{found_raw} is {age} old; the limit is 24h (HB §5.1)")
        else:
            ok("G0", "found_at", f"{found_raw} -> {age} before submit window check")

    cl = claims.get("claims")
    if not isinstance(cl, list) or not cl:
        fail("G0", "claims", "must be a non-empty array")
        return
    bad_codes, bad_pages, dupes = [], [], []
    seen = set()
    for i, item in enumerate(cl):
        if not isinstance(item, dict):
            bad_codes.append(f"#{i} is not an object")
            continue
        code = item.get("item_code")
        if code not in CATALOGUE:
            bad_codes.append(f"#{i} {code!r} not in Lampiran A")
            continue
        if code in seen:
            dupes.append(code)
        seen.add(code)
        pg = item.get("evidence_page")
        if not isinstance(pg, int) or pg < 1 or pg > pages:
            bad_pages.append(f"{code}->{pg!r}")
    if bad_codes:
        fail("G0", "claims:item_code", "; ".join(bad_codes))
    else:
        ok("G0", "claims:item_code", f"{len(cl)} claims, all codes recognised")
    if bad_pages:
        fail("G0", "claims:evidence_page",
             f"outside 1..{pages} (PDF has {pages} pages): " + ", ".join(bad_pages))
    else:
        ok("G0", "claims:evidence_page", f"every reference is inside 1..{pages}")
    if dupes:
        add("G0", "claims:duplicate", None,
            f"same item_code claimed twice (only the first counts): {', '.join(dupes)}")
    else:
        ok("G0", "claims:duplicate", "no duplicated item_code")


# --------------------------------------------------------------------------- #
# scoring maths (HB §6.1)
# --------------------------------------------------------------------------- #
def score(claims: list[dict]) -> dict:
    codes = [c["item_code"] for c in claims if c.get("item_code") in CATALOGUE]
    non_act = [c for c in codes if not c.startswith("ACT_")]
    acts = [c for c in codes if c.startswith("ACT_")]
    raw = sum(CATALOGUE[c][0] for c in set(codes))
    act_best = max((CATALOGUE[c][0] for c in acts), default=0)
    after_milestone = sum(CATALOGUE[c][0] for c in set(non_act)) + act_best
    return {
        "raw_sum": raw,
        "act_best": act_best,
        "act_claimed": sorted(set(acts)),
        "after_milestone": after_milestone,
        "capped": min(CLUSTER_CAP, after_milestone),
        "points5": sorted({c for c in codes if CATALOGUE[c][0] == 5}),
        "juri": sorted({c for c in codes if CATALOGUE[c][1] == "JURI"}),
        "auto": sorted({c for c in codes if CATALOGUE[c][1] == "AUTO"}),
        "low_valid": sorted({c for c in codes if CATALOGUE[c][0] <= POINT5_REQUIRES and c not in
                             {x for x in codes if CATALOGUE[x][0] == 5}}),
    }


def gate_g2(claims: dict, s: dict):
    if len(s["act_claimed"]) > 1:
        ok("G2", "ACT milestone", f"{', '.join(s['act_claimed'])} -> highest {s['act_best']} counts, not the sum")
    if s["points5"] and not [c for c in s["low_valid"] if CATALOGUE[c][0] <= 4]:
        fail("G2", "point 5 gate",
             f"{', '.join(s['points5'])} claimed without a valid 1-4 item (HB §6.1)")
    elif s["points5"]:
        ok("G2", "point 5 gate", "at least one valid 1-4 item present in the same submission")

    if s["juri"] and not s["auto"]:
        fail("G2", "JURI gate", f"{', '.join(s['juri'])} claimed with no valid AUTO item (HB §6.1)")
    elif s["juri"]:
        ok("G2", "JURI gate", f"{', '.join(s['juri'])} backed by AUTO: {', '.join(s['auto'][:4])}")

    cluster = claims.get("cluster_claim") or []
    if not isinstance(cluster, list) or not cluster:
        warn("G2", "cluster_claim", "empty -- no KLASTER_* claim can stand")
        return
    norm, problems, dup = [], [], []
    for entry in cluster:
        d, probs = normalize_domain(entry)
        if probs:
            problems.append(f"{entry!r}: {'; '.join(probs)}")
        if d:
            norm.append(d)
    grouped = {}
    for d in norm:
        grouped.setdefault(etld1(d), []).append(d)
    for base, members in grouped.items():
        if len(members) > 1:
            dup.append(f"{base} ({len(members)} hosts)")
    if problems:
        fail("G2", "cluster_claim:normalization", "; ".join(problems[:5]))
    else:
        ok("G2", "cluster_claim:normalization", f"{len(norm)} hosts, all normalizable")
    if dup:
        add("G2", "cluster_claim:etld+1", None,
            "counted more than once after eTLD+1 grouping: " + ", ".join(dup))
    else:
        ok("G2", "cluster_claim:etld+1", "no host repeats inside one registered domain")

    seed = claims.get("seed_domain", "")
    extra_sub = [d for d in norm if d != seed and d.endswith("." + seed)]
    if extra_sub:
        add("G2", "subdomain farming", None,
             f"seed subdomains as separate members (confirmation credit only, HB §13.6): {', '.join(extra_sub)}")
    distinct = len({etld1(d) for d in norm})
    codes = {c.get("item_code") for c in claims.get("claims") or []}
    need = 10 if "KLASTER_10" in codes else (3 if "KLASTER_3" in codes else 0)
    if need and distinct < need:
        fail("G2", "cluster size",
             f"{distinct} distinct registered domains after eTLD+1 dedup, but "
             f"{'KLASTER_10' if need == 10 else 'KLASTER_3'} claims at least {need} "
             f"-- shrink the claim or prove more domains")
    elif distinct < 3:
        warn("G2", "cluster size",
             f"{distinct} distinct registered domains; KLASTER_3 needs >=3")
    else:
        ok("G2", "cluster size", f"{distinct} distinct registered domains")


# --------------------------------------------------------------------------- #
# G3 -- Netra AI usage proof (HB §4.2)
# --------------------------------------------------------------------------- #
def gate_g3(claims: dict):
    ai = claims.get("ai_used")
    if not isinstance(ai, list) or not ai:
        fail("G3", "ai_used", "empty -- submission is incomplete without an AI usage trace (HB §4.2)")
        return
    blob = " ".join(str(x) for x in ai).lower()
    if MODEL_ID not in blob:
        fail("G3", "ai_used:model", f"does not name {MODEL_ID}")
    elif "netra" not in blob:
        fail("G3", "ai_used:channel", "names the model but not the Netra channel")
    else:
        ok("G3", "ai_used", f"names {MODEL_ID} via Netra")
    tools = claims.get("tools_used")
    if not isinstance(tools, list) or not tools:
        warn("G3", "tools_used", "empty -- needed for the Top-20 obligation (HB §7.3)")
    else:
        ok("G3", "tools_used", f"{len(tools)} tools recorded")


# --------------------------------------------------------------------------- #
# G4 -- dossier PDF integrity
# --------------------------------------------------------------------------- #
def gate_g4(path: str):
    size = os.path.getsize(path)
    if size > MAX_PDF_BYTES:
        fail("G4", "size", f"{size/1048576:.2f} MB > 25 MB (HB §5.2)")
    else:
        ok("G4", "size", f"{size/1048576:.2f} MB <= 25 MB")

    pages = pdf_pages(path)
    counts = []
    for p in range(1, pages + 1):
        counts.append(len(re.sub(r"\s+", "", pdf_page_text(path, p))))
    total = sum(counts)
    thin = [i + 1 for i, c in enumerate(counts) if c < 100]
    if total == 0:
        fail("G4", "text layer", f"no extractable text in {pages} pages -- image-only PDF")
    elif thin:
        fail("G4", "text layer", f"pages with almost no text (image-only): {thin}")
    elif total < 1000:
        warn("G4", "text layer", f"only {total} non-space chars across {pages} pages -- thin dossier")
    else:
        ok("G4", "text layer", f"{total} non-space chars across {pages} pages, min {min(counts)}/page")

    rc, out, err = run(["pdfinfo", path])
    if re.search(r"^Encrypted:\s+yes", out, re.M):
        warn("G4", "encryption", "PDF is encrypted; the committee pipeline may not extract text")
    return pages


SECTION_RE = re.compile(r"^\s*(10|[1-9])\.\s+[A-Z0-9]", re.M)


def page_sections(path: str, pages: int) -> dict[int, tuple[set[int], int | None]]:
    """Per page: (section numbers whose heading appears here, section carried in).

    A dossier page can legitimately hold the tail of one section and the head of
    the next, so both counts. `carried` is the highest heading seen on an earlier
    page -- the section still running when this page starts.
    """
    out: dict[int, tuple[set[int], int | None]] = {}
    running: int | None = None
    for p in range(1, pages + 1):
        here = {int(m.group(1)) for m in SECTION_RE.finditer(pdf_page_text(path, p))}
        out[p] = (here, running)
        if here:
            running = max(here)
    return out


def gate_g4_pagemap(path: str, pages: int, claims: list[dict], overrides: dict):
    if overrides.get("off"):
        warn("G4", "page mapping", "disabled by --pagemap; a human must then read every page")
        return
    seen = page_sections(path, pages)
    if not any(here for here, _ in seen.values()):
        warn("G4", "page mapping",
             "no numbered section headings found; claim-to-page mapping cannot be checked mechanically")
        return
    wrong, boundary = [], []
    for item in claims:
        code, page = item.get("item_code"), item.get("evidence_page")
        allowed = overrides.get(code) or SECTION_FOR.get(code)
        if not allowed or not isinstance(page, int) or page not in seen:
            continue
        here, carried = seen[page]
        if allowed & here:
            continue
        if carried is not None and carried in allowed:
            boundary.append(f"{code}->p{page} (continuation page of section {carried})")
        else:
            wrong.append(f"{code}->p{page} (page holds section {sorted(here) or carried or 'none'}, "
                         f"expected {sorted(allowed)})")
    if wrong:
        fail("G4", "page mapping", "evidence_page points at the wrong section: " + "; ".join(wrong))
    if boundary:
        warn("G4", "page mapping",
             "page is a section boundary -- confirm the evidence is on the upper part: "
             + "; ".join(boundary))
    if not wrong and not boundary:
        ok("G4", "page mapping", "every evidence_page sits on a page headed by its own section")


# --------------------------------------------------------------------------- #
# G5 -- anti-DQ and privacy
# --------------------------------------------------------------------------- #
# 16 digits, not glued to another identifier: ca-pub-4192837561029384 is an AdSense
# publisher id, ID2024339812001 is a QRIS NMID, 112233445566778 is a Meta Pixel.
NIK_RE = re.compile(r"(?<![\dA-Za-z-])(\d{16})(?![\dA-Za-z-])")
KNOWN_ID_RE = re.compile(r"(?i)(ca-pub-|pub-|gtm-|g-|ua-|aw-|fb-|nmid|id)\s*[:=#]?\s*\d{8,}")
PHONE_RE = re.compile(r"(?<!\d)(?:\+62|62|0)8[1-9][0-9][\s.-]?[0-9]{3,4}[\s.-]?[0-9]{3,5}(?!\d)")
CRED_RE = re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key|token)\b\s*[:=]\s*\S{6,}")
PAY_CONTEXT = re.compile(r"(?i)(e-?wallet|dana|ovo|gopay|shopeepay|qris|virtual account|\bva\b|deposit)")


def gate_g5(path: str, pages: int):
    hits = {"nik": [], "phone": [], "cred": []}
    for p in range(1, pages + 1):
        text = pdf_page_text(path, p)
        pay_page = bool(PAY_CONTEXT.search(text))
        scrubbed = KNOWN_ID_RE.sub(" ", text)
        for m in NIK_RE.finditer(scrubbed):
            hits["nik"].append((p, m.group(1)))
        for m in PHONE_RE.finditer(text):
            hits["phone"].append((p, m.group(0), pay_page))
        for m in CRED_RE.finditer(text):
            hits["cred"].append((p, m.group(0)[:24]))

    if hits["nik"]:
        add("G5", "PII:16-digit", None,
            "16-digit run found (NIK-shaped) on page(s) "
            + ", ".join(sorted({str(p) for p, _ in hits['nik']}))
            + " -- redact victim/user NIK per CONTEXT.md & Lampiran C #8")
    else:
        ok("G5", "PII:16-digit", "no NIK-shaped 16-digit run in the PDF")

    pay_phone = [h for h in hits["phone"] if h[2]]
    other_phone = [h for h in hits["phone"] if not h[2]]
    if pay_phone:
        ok("G5", "PII:phone(e-wallet)", f"{len(pay_phone)} phone-shaped value(s) on deposit pages -- allowed as PAY_* evidence (HB §12.1)")
    if other_phone:
        add("G5", "PII:phone(other)", None,
            "mobile number outside a deposit page on page(s) "
            + ", ".join(sorted({str(p) for p, _, _ in other_phone}))
            + " -- remove or justify (Lampiran C #8)")
    if not hits["phone"]:
        ok("G5", "PII:phone", "no mobile number in the PDF")

    if hits["cred"]:
        add("G5", "PII:credential", None,
            "key=value pair that looks like a live credential on page(s) "
            + ", ".join(sorted({str(p) for p, _ in hits['cred']}))
            + " -- redact raw credentials per CONTEXT.md & Lampiran C #8 (DEEP_* is not accepted)")
    else:
        ok("G5", "PII:credential", "no credential-shaped assignment in the PDF")


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Hackathon 303 gate validator (G0/G2/G3/G4/G5)")
    ap.add_argument("--claims", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--now", help="override 'now' (ISO 8601 with offset) for replay")
    ap.add_argument("--catalogue", help="CONTRACTS.md to cross-check the item_code table")
    ap.add_argument("--json", help="write the result as JSON here")
    ap.add_argument("--pagemap", help="JSON tile overrides: {\"CODE\": [4,5]} or \"CODE\": \"off\"")
    args = ap.parse_args(argv)

    for tool in ("pdfinfo", "pdftotext"):
        if not shutil.which(tool):
            print(f"FATAL: {tool} not on PATH (install poppler-utils)", file=sys.stderr)
            return 2
    for p in (args.claims, args.pdf):
        if not os.path.isfile(p):
            print(f"FATAL: no such file: {p}", file=sys.stderr)
            return 2

    now = parse_instant(args.now) if args.now else datetime.now(timezone.utc).astimezone()
    with open(args.claims, encoding="utf-8") as fh:
        try:
            claims = json.load(fh)
        except json.JSONDecodeError as exc:
            print(f"FATAL: {args.claims} is not valid JSON: {exc}", file=sys.stderr)
            return 2

    try:
        pages = gate_g4(args.pdf)
    except Exception as exc:
        print(f"FATAL: cannot read the PDF: {exc}", file=sys.stderr)
        return 2

    gate_g0(claims, now, pages)
    gate_g1_catalogue(args.catalogue)

    if isinstance(claims.get("claims"), list) and claims["claims"]:
        s = score(claims["claims"])
        gate_g2(claims, s)
        add("G2", "score (this submission)", None,
            f"raw {s['raw_sum']} -> ACT highest {s['act_best']} -> {s['after_milestone']} "
            f"-> capped {s['capped']}/20 (4-cluster and 60-submission caps are team-level, HB §6.1)")
    gate_g3(claims)
    gate_g5(args.pdf, pages)

    if isinstance(claims.get("claims"), list) and claims["claims"]:
        overrides = {}
        if args.pagemap:
            if not os.path.isfile(args.pagemap):
                fail("G4", "page mapping", f"{args.pagemap} not found")
            else:
                with open(args.pagemap, encoding="utf-8") as fh:
                    raw = json.load(fh)
                overrides = {"off": raw is False}
                for k, v in (raw or {}).items() if isinstance(raw, dict) else []:
                    overrides[k] = {int(v)} if isinstance(v, int) else (
                        {12} if v == "off" else {int(x) for x in v})
        gate_g4_pagemap(args.pdf, pages, claims["claims"], overrides)

    width = max(len(r["check"]) for r in results)
    print()
    print(f"{'GATE':4}  {'CHECK':<{width}}  LEVEL  DETAIL")
    print("-" * 100)
    for r in results:
        print(f"{r['gate']:4}  {r['check']:<{width}}  {r['level']:<5}  {r['detail']}")
    fails = [r for r in results if r["level"] == "FAIL"]
    warns = [r for r in results if r["level"] == "WARN"]
    print()
    print(f"RESULT: {len(results)-len(fails)-len(warns)} pass, {len(warns)} warn, {len(fails)} fail "
          f"(now={now.isoformat(timespec='seconds')})")
    if fails:
        print("BLOCKED. Fix every FAIL before submitting; WARN needs a human decision.")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"now": now.isoformat(), "claims": args.claims, "pdf": args.pdf,
                       "pages": pages, "results": results,
                       "verdict": "fail" if fails else "pass"}, fh, indent=2)
        print(f"wrote {args.json}")
    return 1 if fails else 0


def gate_g1_catalogue(path: str | None):
    """Cross-check the embedded catalogue against CONTRACTS.md (G0 completeness)."""
    if not path:
        return
    if not os.path.isfile(path):
        fail("G0", "catalogue:contract", f"{path} not found")
        return
    doc = parse_catalogue_md(path)
    missing = sorted(set(CATALOGUE) - set(doc))
    extra = sorted(set(doc) - set(CATALOGUE))
    mismatch = [c for c in sorted(set(doc) & set(CATALOGUE)) if doc[c] != CATALOGUE[c]]
    if missing or extra or mismatch:
        fail("G0", "catalogue:contract",
             f"missing={missing} extra={extra} "
             f"mismatch={[(c, doc[c], CATALOGUE[c]) for c in mismatch]}")
    else:
        ok("G0", "catalogue:contract", f"{len(doc)}/{len(CATALOGUE)} item_codes agree with {os.path.basename(path)}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
