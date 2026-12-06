#!/usr/bin/env python3
"""Hackathon 303 submission workflow helper CLI.

Pure-stdlib local helper for scaffolding submissions, managing claims.json,
maintaining deterministic evidence manifests, compiling LaTeX dossiers,
previewing Hackathon 303 scoring math, and running Lampiran C preflight checks.

This script performs NO outbound network, HTTP, DNS, or socket operations.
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
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------- #
# Repository paths & constants (mirrors docs/agents/CONTRACTS.md & HB v1.0)
# --------------------------------------------------------------------------- #
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_CONTRACTS_MD = REPO_ROOT / "docs" / "agents" / "CONTRACTS.md"
DEFAULT_TEMPLATE_TEX = "templates/dossier/dossier.tex"
DEFAULT_AI_USED = "deepseek/deepseek-v4.1-flash:uncensored via api.netra.sh"

WIB = timezone(timedelta(hours=7))
MAX_PDF_BYTES = 25 * 1024 * 1024
CLUSTER_CAP = 20

CATEGORIES: tuple[str, ...] = ("judol", "penipuan", "ilegal_lain", "tidak_yakin")
REF_ID_REQUIRED_CODES: set[str] = {"ACT_TICKET", "ACT_ADUAN"}

# Canonical 40-code Lampiran A catalogue: item_code -> (points, class)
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
    # A.3 Akses lebih dalam
    "DEEP_DIRLIST": (2, "AUTO"),
    "DEEP_SOURCEMAP": (2, "AUTO"),
    "DEEP_GIT": (3, "AUTO"),
    "DEEP_LOG": (3, "AUTO"),
    "DEEP_ENV": (3, "AUTO"),
    "DEEP_PMA": (3, "SEMI"),
    "DEEP_SQL": (3, "AUTO"),
    "DEEP_SOURCE": (3, "SEMI"),
    "DEEP_DATA": (4, "SEMI"),
    "DEEP_WRITE": (4, "SEMI"),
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

# Two-label public suffixes for eTLD+1 grouping (mirrors validate_submission.py)
MULTI_SUFFIX: set[str] = {
    "co.id", "ac.id", "or.id", "web.id", "sch.id", "go.id", "mil.id", "net.id",
    "biz.id", "my.id", "ponpes.id", "desa.id", "co.uk", "org.uk", "com.au",
    "co.jp", "com.sg", "com.my", "co.in", "com.br", "com.tr", "co.za",
}

DOMAIN_RE = re.compile(r"(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+")
SECTION_RE = re.compile(r"^\s*(10|[1-9])\.\s+(.+)$", re.M)
CATALOGUE_ROW_RE = re.compile(
    r"^\|\s*([A-Z][A-Z0-9_]+)\s*\|\s*(\d)\s*\|\s*(AUTO|SEMI|JURI)\s*\|"
)

LAMPIRAN_C_ITEMS: list[tuple[int, str, str]] = [
    (1, "G0", "Domain sudah dinormalisasi (tanpa www, tanpa path, huruf kecil)"),
    (2, "G0", "found_at benar dan berada dalam 24 jam terakhir"),
    (3, "G1", "Situs masih aktif saat submit (verifikasi manual)"),
    (4, "G3", "Memakai DeepSeek Uncensored via Netra dan tercatat di ai_used"),
    (5, "G1", "Setiap item_code punya halaman bukti yang mendukung"),
    (6, "G2", "Klaster dibentuk dari >=2 kelas sinyal independen (bukan NS/IP saja)"),
    (7, "G2", "Subdomain dikelompokkan ke domain terdaftar (eTLD+1), tidak ganda"),
    (8, "G5", "Tidak ada NIK, nomor HP non-deposit, atau kredensial tak disengaja"),
    (9, "G4", "Screenshot menampilkan URL & waktu, tidak diedit (cek manifest hash)"),
    (10, "G5", "Jika memakai DEEP_WRITE: perubahan sudah dikembalikan (manual)"),
    (11, "G4", "PDF <= 25 MB dan memiliki text layer"),
    (12, "G0", "Nomor tiket/aduan (ref_id) ditulis persis seperti situs asalnya"),
]


# --------------------------------------------------------------------------- #
# Domain, catalogue, hashing, and JSON helpers
# --------------------------------------------------------------------------- #
def load_catalogue(contracts_path: Path | str | None = None) -> dict[str, tuple[int, str]]:
    """Load the 40-code Lampiran A catalogue from CONTRACTS.md if available, else built-in."""
    path = Path(contracts_path) if contracts_path else DEFAULT_CONTRACTS_MD
    if path.is_file():
        parsed: dict[str, tuple[int, str]] = {}
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                m = CATALOGUE_ROW_RE.match(line.strip())
                if m:
                    parsed[m.group(1)] = (int(m.group(2)), m.group(3))
        if len(parsed) == len(CATALOGUE):
            return parsed
    return dict(CATALOGUE)


def normalize_domain(raw: str) -> str:
    """Normalize a domain per CONTRACTS.md §3.3 (lowercase, no scheme/www/path/port).

    Raises ValueError if the result is not a valid bare multi-label hostname.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("domain must be a non-empty string")
    v = raw.strip().lower()
    if v.startswith("https://"):
        v = v[8:]
    elif v.startswith("http://"):
        v = v[7:]
    # Cut at first path, query, fragment, or port delimiter
    v = re.split(r"[/?#:]", v, maxsplit=1)[0]
    while v.startswith("www."):
        v = v[4:]
    v = v.strip(".")
    if not v:
        raise ValueError(f"invalid domain: {raw!r}")
    if any(ord(ch) > 127 for ch in v):
        try:
            v = v.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise ValueError(f"invalid IDN domain {raw!r}: {exc}") from exc
    if not DOMAIN_RE.fullmatch(v):
        raise ValueError(f"invalid bare hostname {raw!r} (normalized: {v!r})")
    return v


def etld1(host: str) -> str:
    """Group a hostname to its registrable domain (eTLD+1) using MULTI_SUFFIX."""
    labels = [x for x in host.lower().strip(".").split(".") if x]
    if len(labels) <= 2:
        return ".".join(labels)
    last2 = ".".join(labels[-2:])
    return ".".join(labels[-3:]) if last2 in MULTI_SUFFIX else last2


def parse_iso8601_with_offset(value: str) -> datetime:
    """Parse an ISO-8601 timestamp and require an explicit UTC offset."""
    v = value.strip()
    if v.endswith("Z"):
        v = v[:-1] + "+00:00"
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is None:
        raise ValueError("ISO-8601 timestamp must include a UTC offset (e.g. +07:00)")
    return dt


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_claims(sub_dir: Path) -> tuple[Path, dict[str, Any]]:
    """Load claims.json from a submission directory."""
    claims_path = sub_dir / "claims.json"
    if not claims_path.is_file():
        raise FileNotFoundError(f"claims.json not found in {sub_dir}")
    with claims_path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{claims_path} must contain a JSON object")
    return claims_path, data


def write_json(path: Path, data: Any) -> None:
    """Write formatted JSON with trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def latex_escape(text: str) -> str:
    """Escape special LaTeX characters in metadata macro values."""
    replacements = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    return "".join(replacements.get(ch, ch) for ch in text)


def render_tex_template(template_text: str, meta: dict[str, str]) -> str:
    """Substitute metadata macros and {{PLACEHOLDER}} tokens in a LaTeX template."""
    out = template_text
    macro_map = {
        "SubmissionId": meta["submission_id"],
        "TeamName": meta["team"],
        "SeedDomain": meta["seed_domain"],
        "CategoryClaim": meta["category_claim"],
        "FoundAt": meta["found_at"],
        "TeamContact": meta["contact"],
    }
    for macro, val in macro_map.items():
        escaped = latex_escape(val)
        # Replace \newcommand{\Macro}{...} or \renewcommand{\Macro}{...}
        pattern = re.compile(
            r"(\\(?:re)?newcommand\{\\" + re.escape(macro) + r"\}\{)[^{}]*(\})"
        )
        out = pattern.sub(lambda m, v=escaped: m.group(1) + v + m.group(2), out)

    token_map = {
        "{{SUBMISSION_ID}}": latex_escape(meta["submission_id"]),
        "{{TEAM}}": latex_escape(meta["team"]),
        "{{SEED_DOMAIN}}": latex_escape(meta["seed_domain"]),
        "{{CATEGORY_CLAIM}}": latex_escape(meta["category_claim"]),
        "{{FOUND_AT}}": latex_escape(meta["found_at"]),
        "{{CONTACT}}": latex_escape(meta["contact"]),
    }
    for token, val in token_map.items():
        out = out.replace(token, val)
    return out


# --------------------------------------------------------------------------- #
# Scoring math (HB §6.1, CONTRACTS.md §5.1)
# --------------------------------------------------------------------------- #
def compute_score(
    claims_list: list[dict[str, Any]],
    catalogue: dict[str, tuple[int, str]] | None = None,
) -> dict[str, Any]:
    """Compute Hackathon 303 score breakdown enforcing all submission-level gates.

    Rules enforced:
      - Unique item_code only (duplicates ignored after first occurrence).
      - Point-5 gate: a 5-point item is valid only if >=1 valid 1-4 item exists.
      - JURI gate: JURI items are valid only if >=1 valid AUTO item exists.
      - ACT_* milestone: highest eligible ACT_* counts; never summed.
      - Cluster cap: capped at 20 points.
    """
    cat = catalogue or CATALOGUE
    seen: set[str] = set()
    unique_codes: list[str] = []
    duplicates: list[str] = []
    unknown: list[str] = []

    for entry in claims_list:
        code = entry.get("item_code")
        if code not in cat:
            unknown.append(str(code))
            continue
        if code in seen:
            duplicates.append(code)
            continue
        seen.add(code)
        unique_codes.append(code)

    raw_sum = sum(cat[c][0] for c in unique_codes)

    # Fixed-point gate evaluation for Point-5 and JURI gates
    active: set[str] = set(unique_codes)
    blocked_reasons: dict[str, str] = {}
    while True:
        has_low = any(1 <= cat[c][0] <= 4 for c in active)
        has_auto = any(cat[c][1] == "AUTO" for c in active)
        to_remove: dict[str, str] = {}
        for c in list(active):
            pts, cls = cat[c]
            if pts == 5 and not has_low:
                to_remove[c] = "blocked:point5-gate"
            elif cls == "JURI" and not has_auto:
                to_remove[c] = "blocked:juri-gate"
        if not to_remove:
            break
        for c, reason in to_remove.items():
            active.remove(c)
            blocked_reasons[c] = reason

    eligible_non_act = [c for c in unique_codes if c in active and not c.startswith("ACT_")]
    eligible_acts = [c for c in unique_codes if c in active and c.startswith("ACT_")]

    act_best_code: str | None = None
    act_best_pts = 0
    if eligible_acts:
        act_best_code = max(eligible_acts, key=lambda c: (cat[c][0], c))
        act_best_pts = cat[act_best_code][0]

    superseded_acts = [c for c in eligible_acts if c != act_best_code]
    non_act_sum = sum(cat[c][0] for c in eligible_non_act)
    subtotal = non_act_sum + act_best_pts
    capped = min(CLUSTER_CAP, subtotal)

    # Build per-item breakdown rows
    rows: list[dict[str, Any]] = []
    seen_row: set[str] = set()
    for entry in claims_list:
        code = str(entry.get("item_code", ""))
        page = entry.get("evidence_page")
        ref_id = entry.get("ref_id", "")
        if code not in cat:
            rows.append({
                "item_code": code,
                "points": 0,
                "class": "UNKNOWN",
                "evidence_page": page,
                "ref_id": ref_id,
                "status": "unknown",
                "effective_points": 0,
            })
            continue
        pts, cls = cat[code]
        if code in seen_row:
            status = "duplicate"
            eff = 0
        else:
            seen_row.add(code)
            if code in blocked_reasons:
                status = blocked_reasons[code]
                eff = 0
            elif code in superseded_acts:
                status = "milestone-superseded"
                eff = 0
            else:
                status = "counted"
                eff = pts
        rows.append({
            "item_code": code,
            "points": pts,
            "class": cls,
            "evidence_page": page,
            "ref_id": ref_id,
            "status": status,
            "effective_points": eff,
        })

    return {
        "rows": rows,
        "raw_sum": raw_sum,
        "non_act_sum": non_act_sum,
        "act_best_code": act_best_code,
        "act_best_points": act_best_pts,
        "act_superseded": superseded_acts,
        "subtotal": subtotal,
        "capped_score": capped,
        "cluster_cap": CLUSTER_CAP,
        "point5_gate_ok": not any(r == "blocked:point5-gate" for r in blocked_reasons.values()),
        "juri_gate_ok": not any(r == "blocked:juri-gate" for r in blocked_reasons.values()),
        "blocked": blocked_reasons,
        "duplicates": duplicates,
        "unknown": unknown,
    }


# --------------------------------------------------------------------------- #
# Manifest builder & verifier
# --------------------------------------------------------------------------- #
def build_manifest(sub_dir: Path) -> tuple[Path, dict[str, Any]]:
    """Walk evidence/ (excluding manifest.json) and write deterministic manifest.json."""
    ev_dir = sub_dir / "evidence"
    if not ev_dir.is_dir():
        raise FileNotFoundError(f"evidence directory not found: {ev_dir}")

    rel_files: list[str] = []
    for root, dirs, files in os.walk(ev_dir):
        dirs.sort()
        for fname in sorted(files):
            full = Path(root) / fname
            rel = full.relative_to(ev_dir).as_posix()
            if rel == "manifest.json":
                continue
            rel_files.append(rel)

    rel_files.sort()
    entries: dict[str, dict[str, Any]] = {}
    for rel in rel_files:
        full = ev_dir / rel
        st = full.stat()
        mtime_utc = (
            datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )
        entries[rel] = {
            "sha256": sha256_file(full),
            "bytes": st.st_size,
            "mtime_utc": mtime_utc,
        }

    manifest_data = {
        "submission_id": sub_dir.resolve().name,
        "captured_at": datetime.now(WIB).isoformat(timespec="seconds"),
        "evidence": entries,
    }
    manifest_path = ev_dir / "manifest.json"
    write_json(manifest_path, manifest_data)
    return manifest_path, manifest_data


def verify_manifest(sub_dir: Path) -> dict[str, Any]:
    """Verify every file recorded in evidence/manifest.json against disk SHA-256."""
    ev_dir = sub_dir / "evidence"
    manifest_path = ev_dir / "manifest.json"
    if not manifest_path.is_file():
        return {
            "ok": False,
            "missing_manifest": True,
            "checked": 0,
            "missing_files": [],
            "mismatched_files": [],
            "untracked_files": [],
        }

    with manifest_path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    recorded = data.get("evidence")
    if not isinstance(recorded, dict):
        return {
            "ok": False,
            "missing_manifest": False,
            "invalid_manifest": True,
            "checked": 0,
            "missing_files": [],
            "mismatched_files": [],
            "untracked_files": [],
        }

    missing_files: list[str] = []
    mismatched_files: list[str] = []
    for rel, meta in sorted(recorded.items()):
        target = ev_dir / rel
        if not target.is_file():
            missing_files.append(rel)
            continue
        expected = meta.get("sha256")
        actual = sha256_file(target)
        if actual != expected:
            mismatched_files.append(f"{rel} (expected {str(expected)[:12]}, got {actual[:12]})")

    on_disk: set[str] = set()
    for root, dirs, files in os.walk(ev_dir):
        dirs.sort()
        for fname in files:
            rel = (Path(root) / fname).relative_to(ev_dir).as_posix()
            if rel != "manifest.json":
                on_disk.add(rel)
    untracked = sorted(on_disk - set(recorded.keys()))

    ok = not missing_files and not mismatched_files
    return {
        "ok": ok,
        "missing_manifest": False,
        "checked": len(recorded),
        "missing_files": missing_files,
        "mismatched_files": mismatched_files,
        "untracked_files": untracked,
    }


# --------------------------------------------------------------------------- #
# Subcommand handlers
# --------------------------------------------------------------------------- #
def cmd_init(args: argparse.Namespace) -> int:
    try:
        seed = normalize_domain(args.seed)
    except ValueError as exc:
        print(f"ERROR: invalid --seed: {exc}", file=sys.stderr)
        return 1

    if args.found_at:
        try:
            found_dt = parse_iso8601_with_offset(args.found_at)
            found_at = found_dt.isoformat(timespec="seconds")
        except ValueError as exc:
            print(f"ERROR: invalid --found-at: {exc}", file=sys.stderr)
            return 1
    else:
        found_at = datetime.now(WIB).isoformat(timespec="seconds")

    team = args.team if args.team is not None else os.environ.get("TEAM_NAME", "")
    contact = args.contact if args.contact is not None else os.environ.get("TEAM_CONTACT_EMAIL", "")

    sub_dir = Path(args.base_dir) / args.id
    if sub_dir.exists() and not args.force:
        print(
            f"ERROR: {sub_dir} already exists; pass --force to overwrite",
            file=sys.stderr,
        )
        return 1

    (sub_dir / "evidence").mkdir(parents=True, exist_ok=True)
    (sub_dir / "reports").mkdir(parents=True, exist_ok=True)

    claims_data = {
        "submission_id": args.id,
        "team": team,
        "seed_domain": seed,
        "category_claim": args.category,
        "found_at": found_at,
        "claims": [],
        "cluster_claim": [],
        "tools_used": [],
        "ai_used": [DEFAULT_AI_USED],
        "contact": contact,
    }
    write_json(sub_dir / "claims.json", claims_data)
    build_manifest(sub_dir)

    template_path = Path(args.template)
    if not template_path.is_absolute() and not template_path.is_file():
        candidate = REPO_ROOT / template_path
        if candidate.is_file():
            template_path = candidate

    meta = {
        "submission_id": args.id,
        "team": team,
        "seed_domain": seed,
        "category_claim": args.category,
        "found_at": found_at,
        "contact": contact,
    }
    if template_path.is_file():
        rendered = render_tex_template(template_path.read_text(encoding="utf-8"), meta)
        (sub_dir / "dossier.tex").write_text(rendered, encoding="utf-8")
        dossier_note = f"copied template -> {sub_dir / 'dossier.tex'}"
    else:
        placeholder = (
            f"# Dossier placeholder for {args.id}\n\n"
            f"- Seed domain: {seed}\n"
            f"- Category: {args.category}\n"
            f"- Found at: {found_at}\n"
            f"- Template `{args.template}` was not found at init time.\n"
            f"- Add `dossier.tex` (for `compile-tex`) or `dossier.md` (for `scripts/build_dossier.py`).\n"
        )
        (sub_dir / "DOSSIER_NOTE.md").write_text(placeholder, encoding="utf-8")
        dossier_note = f"template missing ({args.template}); wrote {sub_dir / 'DOSSIER_NOTE.md'}"

    print(f"Initialized {sub_dir}")
    print(f"  seed_domain : {seed}")
    print(f"  category    : {args.category}")
    print(f"  found_at    : {found_at}")
    print(f"  dossier     : {dossier_note}")
    return 0


def cmd_add_claim(args: argparse.Namespace) -> int:
    sub_dir = Path(args.submission)
    try:
        claims_path, data = load_claims(sub_dir)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    catalogue = load_catalogue()
    code = args.code.strip()
    if code not in catalogue:
        hint = f" (did you mean {code.upper()!r}?)" if code.upper() in catalogue else ""
        print(
            f"ERROR: unknown item_code {code!r} — must match Lampiran A catalogue verbatim{hint}",
            file=sys.stderr,
        )
        return 1

    if args.page < 1:
        print(f"ERROR: --page must be >= 1 (got {args.page})", file=sys.stderr)
        return 1

    ref_id = args.ref_id.strip() if args.ref_id else None
    if code in REF_ID_REQUIRED_CODES and not ref_id:
        print(
            f"ERROR: {code} requires --ref-id (exact ticket/complaint number per Lampiran C #12)",
            file=sys.stderr,
        )
        return 1

    claims_list = data.setdefault("claims", [])
    if not isinstance(claims_list, list):
        print("ERROR: claims.json 'claims' field must be a list", file=sys.stderr)
        return 1

    new_entry: dict[str, Any] = {"item_code": code, "evidence_page": args.page}
    if ref_id:
        new_entry["ref_id"] = ref_id

    updated = False
    deduped: list[dict[str, Any]] = []
    for item in claims_list:
        if isinstance(item, dict) and item.get("item_code") == code:
            if not updated:
                if ref_id is None and "ref_id" in item:
                    new_entry["ref_id"] = item["ref_id"]
                deduped.append(new_entry)
                updated = True
            # drop any duplicate occurrences of the same item_code
        else:
            deduped.append(item)

    if not updated:
        deduped.append(new_entry)

    data["claims"] = deduped
    write_json(claims_path, data)
    pts, cls = catalogue[code]
    action = "Updated" if updated else "Added"
    ref_msg = f", ref_id={new_entry['ref_id']}" if "ref_id" in new_entry else ""
    print(f"{action} {code} ({pts} pts, {cls}) -> page {args.page}{ref_msg} in {claims_path}")
    return 0


def cmd_add_cluster(args: argparse.Namespace) -> int:
    sub_dir = Path(args.submission)
    try:
        claims_path, data = load_claims(sub_dir)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    seed = ""
    if data.get("seed_domain"):
        try:
            seed = normalize_domain(str(data["seed_domain"]))
        except ValueError:
            seed = str(data["seed_domain"]).strip().lower()
    seed_etld = etld1(seed) if seed else ""

    existing_raw = data.get("cluster_claim") or []
    if not isinstance(existing_raw, list):
        print("ERROR: claims.json 'cluster_claim' field must be a list", file=sys.stderr)
        return 1

    normalized: list[str] = []
    seen: set[str] = set()
    for item in existing_raw:
        try:
            d = normalize_domain(str(item))
        except ValueError:
            continue
        if d != seed and d not in seen:
            seen.add(d)
            normalized.append(d)

    added: list[str] = []
    skipped_seed: list[str] = []
    skipped_dup: list[str] = []
    subdomain_warnings: list[str] = []

    for raw in args.domains:
        try:
            d = normalize_domain(raw)
        except ValueError as exc:
            print(f"ERROR: invalid cluster domain {raw!r}: {exc}", file=sys.stderr)
            return 1
        if seed and d == seed:
            skipped_seed.append(d)
            continue
        if d in seen:
            skipped_dup.append(d)
            continue
        if seed and (d.endswith("." + seed) or (seed_etld and etld1(d) == seed_etld)):
            subdomain_warnings.append(d)
        seen.add(d)
        normalized.append(d)
        added.append(d)

    data["cluster_claim"] = normalized
    write_json(claims_path, data)

    if skipped_seed:
        print(f"NOTE: excluded seed_domain itself: {', '.join(skipped_seed)}", file=sys.stderr)
    if subdomain_warnings:
        print(
            "WARNING: subdomain-of-seed detected (HB §13.6 / §9.2 no. 12 — confirmation credit only, "
            f"does not increase eTLD+1 cluster size): {', '.join(subdomain_warnings)}",
            file=sys.stderr,
        )

    # Warn if multiple cluster entries collapse to the same eTLD+1
    by_etld: dict[str, list[str]] = {}
    for d in normalized:
        by_etld.setdefault(etld1(d), []).append(d)
    etld_dups = [f"{k} ({len(v)} hosts)" for k, v in by_etld.items() if len(v) > 1]
    if etld_dups:
        print(
            f"WARNING: multiple hosts share the same eTLD+1: {', '.join(etld_dups)}",
            file=sys.stderr,
        )

    print(
        f"Updated cluster_claim in {claims_path}: +{len(added)} added, "
        f"{len(skipped_dup)} duplicate(s) skipped, {len(normalized)} total "
        f"({len(by_etld)} distinct eTLD+1)"
    )
    return 0


def cmd_manifest(args: argparse.Namespace) -> int:
    sub_dir = Path(args.submission)
    try:
        manifest_path, manifest_data = build_manifest(sub_dir)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    count = len(manifest_data["evidence"])
    print(f"Wrote {manifest_path} ({count} file(s) hashed)")
    return 0


def cmd_compile_tex(args: argparse.Namespace) -> int:
    sub_dir = Path(args.submission)
    tex_path = Path(args.tex) if args.tex else (sub_dir / "dossier.tex")
    out_pdf = Path(args.out) if args.out else (sub_dir / "dossier.pdf")

    if not tex_path.is_file():
        print(f"ERROR: LaTeX source not found: {tex_path}", file=sys.stderr)
        return 1

    for tool in ("pdflatex", "pdfinfo", "pdftotext"):
        if not shutil.which(tool):
            print(f"ERROR: required tool not found on PATH: {tool}", file=sys.stderr)
            return 1

    env = os.environ.copy()
    search_dirs = f"{tex_path.resolve().parent}:{sub_dir.resolve()}:"
    env["TEXINPUTS"] = search_dirs + env.get("TEXINPUTS", "")

    with tempfile.TemporaryDirectory(prefix="h303-tex-") as tmp:
        tmp_dir = Path(tmp)
        cmd = [
            "pdflatex",
            "-interaction=nonstopmode",
            "-halt-on-error",
            f"-output-directory={tmp_dir}",
            str(tex_path.resolve()),
        ]
        for pass_num in (1, 2):
            proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
            if proc.returncode != 0:
                print(
                    f"ERROR: pdflatex pass {pass_num} failed (exit {proc.returncode})",
                    file=sys.stderr,
                )
                tail = (proc.stdout or "")[-1200:]
                if tail:
                    print(tail, file=sys.stderr)
                return 1

        built_pdf = tmp_dir / f"{tex_path.stem}.pdf"
        if not built_pdf.is_file():
            print(f"ERROR: pdflatex did not produce {built_pdf.name}", file=sys.stderr)
            return 1

        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(built_pdf, out_pdf)

    size_bytes = out_pdf.stat().st_size
    if size_bytes > MAX_PDF_BYTES:
        print(
            f"ERROR: {out_pdf} is {size_bytes / 1048576:.2f} MB (limit 25 MB, HB §5.2)",
            file=sys.stderr,
        )
        return 1

    info = subprocess.run(["pdfinfo", str(out_pdf)], capture_output=True, text=True)
    if info.returncode != 0:
        print(f"ERROR: pdfinfo failed: {info.stderr.strip()}", file=sys.stderr)
        return 1
    m_pages = re.search(r"^Pages:\s+(\d+)", info.stdout, re.M)
    if not m_pages:
        print("ERROR: pdfinfo returned no page count", file=sys.stderr)
        return 1
    num_pages = int(m_pages.group(1))

    total_chars = 0
    empty_pages: list[int] = []
    unresolved_pages: list[int] = []
    page_map: dict[str, dict[str, Any]] = {}
    section_pages: dict[str, list[int]] = {}

    for p in range(1, num_pages + 1):
        txt = subprocess.run(
            ["pdftotext", "-f", str(p), "-l", str(p), str(out_pdf), "-"],
            capture_output=True,
            text=True,
        )
        if txt.returncode != 0:
            print(f"ERROR: pdftotext failed on page {p}: {txt.stderr.strip()}", file=sys.stderr)
            return 1
        page_text = txt.stdout
        non_space = len(re.sub(r"\s+", "", page_text))
        total_chars += non_space
        if non_space == 0:
            empty_pages.append(p)
        if "??" in page_text:
            unresolved_pages.append(p)

        headings = [
            f"{m.group(1)}. {m.group(2).strip()}"
            for m in SECTION_RE.finditer(page_text)
        ]
        title = headings[0] if headings else f"Page {p}"
        page_map[str(p)] = {"title": title, "page": p, "text_chars": non_space}
        for h in headings:
            section_pages.setdefault(h, []).append(p)

    submission_id = sub_dir.resolve().name
    claims_file = sub_dir / "claims.json"
    if claims_file.is_file():
        try:
            submission_id = json.loads(claims_file.read_text(encoding="utf-8")).get(
                "submission_id", submission_id
            )
        except Exception:
            pass

    summary = {
        "submission_id": submission_id,
        "built_at": datetime.now(WIB).isoformat(timespec="seconds"),
        "source_tex": str(tex_path),
        "pages": num_pages,
        "text_chars": total_chars,
        "bytes": size_bytes,
        "sha256": sha256_file(out_pdf),
        "empty_pages": empty_pages,
        "unresolved_ref_pages": unresolved_pages,
        "page_map": page_map,
        "section_pages": section_pages,
    }
    map_path = sub_dir / "dossier.page-map.json"
    write_json(map_path, summary)

    print(f"Compiled {out_pdf} ({num_pages} page(s), {size_bytes / 1024:.1f} KB, {total_chars} chars)")
    print(f"Wrote {map_path}")

    failed = False
    if total_chars == 0 or empty_pages:
        print(f"ERROR: PDF text layer missing on page(s): {empty_pages or 'all'}", file=sys.stderr)
        failed = True
    if unresolved_pages:
        print(
            f"WARNING: unresolved LaTeX reference '??' detected on page(s): {unresolved_pages}",
            file=sys.stderr,
        )
        failed = True
    return 1 if failed else 0


def cmd_score_preview(args: argparse.Namespace) -> int:
    sub_dir = Path(args.submission)
    try:
        _, data = load_claims(sub_dir)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    catalogue = load_catalogue()
    claims_list = data.get("claims") or []
    result = compute_score(claims_list, catalogue=catalogue)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    print(f"Submission : {data.get('submission_id', '(unset)')}")
    print(f"Seed       : {data.get('seed_domain', '(unset)')}  ({data.get('category_claim', '?')})")
    print()
    print(f"{'ITEM_CODE':<20} {'PTS':>3}  {'CLASS':<7} {'PAGE':>4}  {'EFF':>3}  STATUS")
    print("-" * 72)
    for row in result["rows"]:
        pg = str(row["evidence_page"]) if row["evidence_page"] is not None else "-"
        ref = f" (ref: {row['ref_id']})" if row.get("ref_id") else ""
        print(
            f"{row['item_code']:<20} {row['points']:>3}  {row['class']:<7} "
            f"{pg:>4}  {row['effective_points']:>3}  {row['status']}{ref}"
        )

    print("-" * 72)
    print(f"Raw total (unique) : {result['raw_sum']}")
    if result["act_best_code"]:
        sup = (
            f" (superseded: {', '.join(result['act_superseded'])})"
            if result["act_superseded"]
            else ""
        )
        print(f"ACT_* milestone    : {result['act_best_code']} = {result['act_best_points']}{sup}")
    print(f"After gates/ACT    : {result['subtotal']}")
    print(f"Capped score       : {result['capped_score']} / {result['cluster_cap']}")
    if not result["point5_gate_ok"]:
        print("GATE WARNING       : Point-5 gate failed — 5-point item needs >=1 valid 1-4 item (HB §6.1)")
    if not result["juri_gate_ok"]:
        print("GATE WARNING       : JURI gate failed — JURI item needs >=1 valid AUTO item (HB §6.1)")
    if result["unknown"]:
        print(f"UNKNOWN CODES      : {', '.join(result['unknown'])}")
    return 0


def cmd_preflight(args: argparse.Namespace) -> int:
    sub_dir = Path(args.submission)
    failures: list[str] = []

    print(f"=== Preflight: {sub_dir} ===")
    try:
        claims_path, claims_data = load_claims(sub_dir)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"FAIL  claims.json: {exc}")
        return 1

    # 1. Evidence manifest integrity
    print("\n[1/3] Evidence manifest integrity")
    mres = verify_manifest(sub_dir)
    if mres.get("missing_manifest"):
        print("  FAIL  evidence/manifest.json not found (run `manifest` first)")
        failures.append("missing evidence/manifest.json")
    elif mres.get("invalid_manifest"):
        print("  FAIL  evidence/manifest.json has invalid structure")
        failures.append("invalid evidence/manifest.json")
    elif not mres["ok"]:
        for f in mres["missing_files"]:
            print(f"  FAIL  missing evidenced file: {f}")
        for f in mres["mismatched_files"]:
            print(f"  FAIL  SHA-256 mismatch (tampered/modified): {f}")
        failures.append("evidence manifest integrity check failed")
    else:
        print(f"  PASS  {mres['checked']} file(s) verified against evidence/manifest.json")
    if mres.get("untracked_files"):
        print(
            f"  WARN  unhashed file(s) in evidence/: {', '.join(mres['untracked_files'])}"
        )

    # 2. validate_submission.py
    print("\n[2/3] Submission validator (G0/G2/G3/G4/G5)")
    pdf_path = sub_dir / "dossier.pdf"
    validator = SCRIPT_DIR / "validate_submission.py"
    val_rc = 0
    val_out = ""
    if not pdf_path.is_file():
        print(f"  FAIL  dossier.pdf not found at {pdf_path}")
        failures.append("missing dossier.pdf")
        val_rc = 1
    elif not validator.is_file():
        print(f"  FAIL  validator script not found at {validator}")
        failures.append("missing validate_submission.py")
        val_rc = 1
    else:
        cmd = [
            sys.executable,
            str(validator),
            "--claims",
            str(claims_path),
            "--pdf",
            str(pdf_path),
        ]
        if DEFAULT_CONTRACTS_MD.is_file():
            cmd += ["--catalogue", str(DEFAULT_CONTRACTS_MD)]
        if args.now:
            cmd += ["--now", args.now]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        val_rc = proc.returncode
        val_out = (proc.stdout or "") + (proc.stderr or "")
        for line in val_out.rstrip().splitlines():
            print("  " + line)
        if val_rc != 0:
            failures.append("validate_submission.py reported FAIL")

    # 3. quota_ledger.py (if --state exists)
    print("\n[3/3] Quota ledger check (G7)")
    state_path = Path(args.state)
    quota_script = SCRIPT_DIR / "quota_ledger.py"
    if not state_path.is_file():
        print(f"  SKIP  state file not found at {state_path} (initialize with quota_ledger.py init)")
    elif not quota_script.is_file():
        print(f"  WARN  quota_ledger.py not found at {quota_script}")
    else:
        cmd = [
            sys.executable,
            str(quota_script),
            "--state",
            str(state_path),
            "check",
            "--submission",
            str(claims_data.get("submission_id", sub_dir.name)),
            "--cluster",
            args.cluster or "",
        ]
        if args.now:
            cmd += ["--now", args.now]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        q_out = (proc.stdout or "") + (proc.stderr or "")
        for line in q_out.rstrip().splitlines():
            print("  " + line)
        if proc.returncode != 0:
            failures.append("quota_ledger.py check refused submission")

    # Lampiran C 12-item summary
    print("\n=== Lampiran C Pre-Submit Checklist ===")
    val_gate_fail = {
        line.split()[0]
        for line in val_out.splitlines()
        if len(line.split()) >= 3 and "FAIL" in line.split()[:6]
    }
    for num, gate, desc in LAMPIRAN_C_ITEMS:
        if num in (3, 10):
            status = "MANUAL"
        elif num == 9:
            status = "PASS" if mres["ok"] else "FAIL"
        elif num == 11 and not pdf_path.is_file():
            status = "FAIL"
        elif gate in val_gate_fail:
            status = "FAIL"
        elif not pdf_path.is_file() and gate in ("G0", "G2", "G3", "G4", "G5"):
            status = "WARN"
        else:
            status = "PASS"
        print(f"  [{status:<6}] #{num:02d} ({gate}) {desc}")

    print()
    if failures:
        print(f"PREFLIGHT: FAIL ({len(failures)} blocker(s))")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("PREFLIGHT: PASS (all mechanical checks green; complete MANUAL items before submit)")
    return 0


# --------------------------------------------------------------------------- #
# CLI entry point
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="submission_helper.py",
        description="Hackathon 303 local submission workflow helper",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    # init
    p_init = sub.add_parser("init", help="Scaffold a new submission directory")
    p_init.add_argument("--id", required=True, help="Submission ID, e.g. SUB-000123")
    p_init.add_argument("--seed", required=True, help="Seed domain (will be normalized)")
    p_init.add_argument("--category", required=True, choices=CATEGORIES, help="Category claim")
    p_init.add_argument("--team", default=None, help="Team name (default: $TEAM_NAME)")
    p_init.add_argument("--contact", default=None, help="Team lead email (default: $TEAM_CONTACT_EMAIL)")
    p_init.add_argument("--base-dir", default="submissions", help="Base submissions directory")
    p_init.add_argument("--found-at", default=None, help="ISO-8601 timestamp with offset (default: now WIB)")
    p_init.add_argument("--template", default=DEFAULT_TEMPLATE_TEX, help="Path to dossier.tex template")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing submission directory")
    p_init.set_defaults(fn=cmd_init)

    # add-claim
    p_claim = sub.add_parser("add-claim", help="Add or update a Lampiran A claim in claims.json")
    p_claim.add_argument("--submission", required=True, help="Submission directory")
    p_claim.add_argument("--code", required=True, help="Lampiran A item_code")
    p_claim.add_argument("--page", required=True, type=int, help="1-based evidence_page in PDF")
    p_claim.add_argument("--ref-id", default=None, help="Ticket/complaint ref_id (required for ACT_TICKET/ACT_ADUAN)")
    p_claim.set_defaults(fn=cmd_add_claim)

    # add-cluster
    p_cluster = sub.add_parser("add-cluster", help="Normalize, dedup, and add cluster domains")
    p_cluster.add_argument("--submission", required=True, help="Submission directory")
    p_cluster.add_argument("domains", nargs="+", help="One or more cluster domains")
    p_cluster.set_defaults(fn=cmd_add_cluster)

    # manifest
    p_man = sub.add_parser("manifest", help="Generate deterministic evidence/manifest.json")
    p_man.add_argument("--submission", required=True, help="Submission directory")
    p_man.set_defaults(fn=cmd_manifest)

    # compile-tex
    p_tex = sub.add_parser("compile-tex", help="Compile dossier.tex to PDF and verify text layer")
    p_tex.add_argument("--submission", required=True, help="Submission directory")
    p_tex.add_argument("--tex", default=None, help="Path to .tex file (default: <dir>/dossier.tex)")
    p_tex.add_argument("--out", default=None, help="Output PDF path (default: <dir>/dossier.pdf)")
    p_tex.set_defaults(fn=cmd_compile_tex)

    # score-preview
    p_score = sub.add_parser("score-preview", help="Preview Hackathon 303 scoring math for claims.json")
    p_score.add_argument("--submission", required=True, help="Submission directory")
    p_score.add_argument("--json", action="store_true", help="Print machine-readable JSON breakdown")
    p_score.set_defaults(fn=cmd_score_preview)

    # preflight
    p_pre = sub.add_parser("preflight", help="Run Lampiran C pre-submit checks, validator, and manifest check")
    p_pre.add_argument("--submission", required=True, help="Submission directory")
    p_pre.add_argument("--cluster", default="", help="Cluster ID for quota_ledger.py check")
    p_pre.add_argument("--state", default="state/quota.json", help="Quota ledger state JSON path")
    p_pre.add_argument("--now", default=None, help="Override clock (ISO-8601 with offset)")
    p_pre.set_defaults(fn=cmd_preflight)

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
