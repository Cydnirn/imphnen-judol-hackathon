#!/usr/bin/env python3
"""Capture reproducible evidence for one seed domain.

Every artifact is written under submissions/<SUBMISSION_ID>/evidence/ and hashed
into evidence/manifest.json, so a claim can be re-derived from the raw bytes
later (Gate G1) and the same screenshot cannot silently be reused for a second
domain (Handbook §9.1 no. 3 -> [KOREKSI]).

Captures, in this order:
  1. headers.txt   curl -sSIL, with the capture instant and the final URL
  2. dns.txt       A / AAAA / NS / MX / TXT / CNAME
  3. whois.txt     registrar, dates, status, name servers (trimmed)
  4. page.html     the raw body as served (bytes, unmodified)
  5. shot.png      Chromium screenshot, with URL + timestamp burned into a
                   caption strip *added below* the viewport -- never by editing
                   the page (Handbook §9.1 no. 1)

Usage:
  python3 scripts/capture_evidence.py --submission SUB-000123 --domain contoh-slot123.xyz
  python3 scripts/capture_evidence.py --dir submissions/SUB-000123 --check-reuse

Requires: curl, dig, whois, sha256sum; Chromium/Chrome for the screenshot and
ImageMagick (`magick`) for the caption strip.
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
from datetime import datetime, timezone, timedelta

WIB = timezone(timedelta(hours=7))
DEFAULT_CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1254/chrome-linux64/chrome"
)
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/158.0.0.0 Safari/537.36")


def run(cmd: list[str], timeout: int = 45) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except FileNotFoundError:
        return 127, "", f"{cmd[0]} not found"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def now_stamp() -> tuple[datetime, str]:
    t = datetime.now(WIB)
    return t, t.strftime("%Y-%m-%dT%H:%M:%S%z")


def capture_headers(domain: str, out: str, stamp: str) -> str:
    url = f"https://{domain}/"
    rc, body, err = run(["curl", "-sSIL", "--max-time", "25", "-A", UA, url])
    if rc != 0 or not body.strip():
        url = f"http://{domain}/"
        rc, body, err = run(["curl", "-sSIL", "--max-time", "25", "-A", UA, url])
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(f"# captured_at: {stamp}\n# command: curl -sSIL -A '<UA>' {url}\n")
        fh.write(f"# exit: {rc} {err.strip()}\n\n{body}")
    return url


def capture_dns(domain: str, out: str, stamp: str) -> None:
    lines = [f"# captured_at: {stamp}", f"# domain: {domain}", ""]
    for rr in ("A", "AAAA", "CNAME", "NS", "MX", "TXT"):
        rc, body, _ = run(["dig", "+short", "+time=5", "+tries=2", rr, domain, "@1.1.1.1"])
        lines.append(f"$ dig +short {rr} {domain}")
        lines.append(body.strip() or "(empty)")
        lines.append("")
    rc, body, _ = run(["dig", "+short", "NS", domain, "@8.8.8.8"])
    lines += [f"$ dig +short NS {domain} @8.8.8.8", body.strip() or "(empty)", ""]
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def capture_whois(domain: str, out: str, stamp: str) -> None:
    rc, body, err = run(["whois", domain], timeout=90)
    keep = re.compile(
        r"(?i)^\s*(domain name|registrar|registrar url|creation date|created|updated date|"
        r"expiry|registry expiry|registrant organization|name server|domain status|"
        r"status|registrant country|dnssec)\s*:"
    )
    lines = [f"# captured_at: {stamp}", f"# exit: {rc} {err.strip()}", ""]
    seen = 0
    for line in body.splitlines():
        if keep.match(line):
            lines.append(line.rstrip())
            seen += 1
    if not seen:
        lines.append("(no matching fields -- TLD may be redacted; keep the raw response separately)")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def capture_body(url: str, out: str) -> tuple[int, str]:
    rc, body, err = run(["curl", "-sSL", "--max-time", "30", "-A", UA, url])
    with open(out, "wb") as fh:
        fh.write(body.encode("utf-8", "replace"))
    return rc, err.strip()


def capture_shot(url: str, out: str, chrome: str, stamp: str, digest: str) -> bool:
    if not os.path.isfile(chrome):
        return False
    raw = out.replace(".png", ".raw.png")
    rc, _, err = run([chrome, "--headless", "--no-sandbox", "--disable-gpu",
                      "--hide-scrollbars", "--window-size=1440,900",
                      "--virtual-time-budget=15000", "--screenshot=" + raw,
                      "--user-data-dir=/tmp/h303-shot", url], timeout=90)
    if rc != 0 or not os.path.isfile(raw):
        return False
    if shutil.which("magick"):
        caption = (f"{url}   |   {stamp}   |   body sha256 {digest[:16]}")
        rc, _, _ = run(["magick", raw, "-background", "#111111", "-fill", "#f5f5f5",
                        "-pointsize", "18", "-gravity", "west",
                        "label:" + caption, "-gravity", "center",
                        "-append", out], timeout=60)
        if rc == 0 and os.path.isfile(out):
            os.remove(raw)
            return True
    os.replace(raw, out)
    return True


def manifest_for(workdir: str) -> dict:
    ev = os.path.join(workdir, "evidence")
    files = {}
    for name in sorted(os.listdir(ev)) if os.path.isdir(ev) else []:
        p = os.path.join(ev, name)
        if os.path.isfile(p) and name != "manifest.json":
            files[name] = {"sha256": sha256_file(p), "bytes": os.path.getsize(p)}
    return files


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Capture reproducible evidence for one seed domain")
    ap.add_argument("--submission", help="submission id, e.g. SUB-000123")
    ap.add_argument("--domain", help="bare seed domain, no scheme/path")
    ap.add_argument("--out-root", default="submissions")
    ap.add_argument("--chrome", default=os.environ.get("CHROME", DEFAULT_CHROME))
    ap.add_argument("--dir", help="existing submissions/<ID> directory: only re-hash")
    ap.add_argument("--check-reuse", action="store_true",
                    help="compare this evidence dir against every other submission")
    args = ap.parse_args(argv)

    if args.dir:
        workdir = args.dir
    else:
        if not (args.submission and args.domain):
            ap.error("pass --submission and --domain, or --dir")
        dom = args.domain.strip().lower().removeprefix("https://").removeprefix("http://").strip("/")
        if "/" in dom or ":" in dom or dom.startswith("www."):
            print(f"FATAL: {args.domain!r} is not a bare seed domain (HB §5.1)", file=sys.stderr)
            return 2
        workdir = os.path.join(args.out_root, args.submission)
        os.makedirs(os.path.join(workdir, "evidence"), exist_ok=True)
        ev = os.path.join(workdir, "evidence")
        t, stamp = now_stamp()

        print(f"[1/5] headers   {dom}")
        url = capture_headers(dom, os.path.join(ev, "headers.txt"), stamp)
        print(f"[2/5] dns       {dom}")
        capture_dns(dom, os.path.join(ev, "dns.txt"), stamp)
        print(f"[3/5] whois     {dom}")
        capture_whois(dom, os.path.join(ev, "whois.txt"), stamp)
        print(f"[4/5] body      {url}")
        rc, err = capture_body(url, os.path.join(ev, "page.html"))
        digest = sha256_file(os.path.join(ev, "page.html"))
        print(f"      {os.path.getsize(os.path.join(ev,'page.html'))} bytes, sha256 {digest[:16]}… rc={rc} {err}")
        print("[5/5] screenshot")
        got = capture_shot(url, os.path.join(ev, "shot.png"), args.chrome, stamp, digest)
        print(f"      {'ok' if got else 'SKIPPED (no chromium at --chrome)'}")

    files = manifest_for(workdir)
    manifest = {
        "submission_id": os.path.basename(os.path.normpath(workdir)),
        "captured_at": datetime.now(WIB).isoformat(timespec="seconds"),
        "evidence": files,
    }
    with open(os.path.join(workdir, "evidence", "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    print(f"\nwrote {len(files)} artifacts + manifest.json under {workdir}/evidence/")

    if args.check_reuse:
        return check_reuse(workdir)
    return 0


def check_reuse(workdir: str) -> int:
    """HB §9.1 no. 3: one screenshot may not appear under two domains."""
    root = os.path.dirname(os.path.normpath(workdir))
    mine = manifest_for(workdir)
    bad = 0
    for other in sorted(os.listdir(root)):
        od = os.path.join(root, other)
        if other == os.path.basename(os.path.normpath(workdir)) or not os.path.isdir(od):
            continue
        theirs = manifest_for(od)
        for name, meta in mine.items():
            for oname, ometa in theirs.items():
                if meta["sha256"] == ometa["sha256"]:
                    print(f"FAIL: {name} is byte-identical to {other}/{oname} (HB §9.1 no. 3)")
                    bad += 1
    print("reuse check: " + ("FAIL" if bad else "clean -- no artifact repeats across submissions"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
