#!/usr/bin/env python3
"""Build the dossier PDF from Markdown, one section per physical page.

Why one section per page: `claims.json` points at `evidence_page` integers, so
the mapping from "section 5 holds the payment table" to "page 5" has to be a
fact, not a hope. This builder gives every Lampiran D section its own A4 page with
`Halaman N / M` burnt into the footer, renders it with the local Chromium, then
verifies with pdfinfo that the page count matches the section count -- if any
section overflowed, the build FAILS instead of silently shifting every page
reference by one (the exact defect present in docs/contoh-submission.pdf, where
ACT_TICKET claims page 9 and the PDF ends at page 8).

  python3 scripts/build_dossier.py --submission submissions/SUB-000123
  python3 scripts/build_dossier.py --submission submissions/SUB-000123 --check-only

Input : submissions/<ID>/dossier.md   (## headings, Lampiran D section order)
Output: submissions/<ID>/dossier.pdf
        submissions/<ID>/dossier.page-map.json   (section -> page, sha256, pages)
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

DEFAULT_CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1254/chrome-linux64/chrome"
)
MAX_BYTES = 25 * 1024 * 1024

CSS = """
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body { font: 10.5pt/1.45 "DejaVu Sans", "Liberation Sans", Arial, sans-serif; color: #111; }
/* min-height, never a fixed height: a section that outgrows one page must spill
   onto a second page and make the page count differ, so the build fails loudly.
   Clipping with overflow:hidden would hide evidence and keep the count clean --
   the worst possible outcome for a dossier. */
.page {
  width: 210mm; min-height: 297mm; padding: 16mm 16mm 20mm 16mm;
  position: relative; page-break-after: always; background: #fff;
}
.page:last-child { page-break-after: auto; }
header.strip {
  display: flex; justify-content: space-between; font-size: 8pt;
  letter-spacing: .04em; text-transform: uppercase; color: #666;
  border-bottom: 1px solid #ddd; padding-bottom: 2mm; margin-bottom: 5mm;
}
footer.foot {
  position: absolute; left: 16mm; right: 16mm; bottom: 9mm;
  display: flex; justify-content: space-between;
  font-size: 8pt; color: #666; border-top: 1px solid #ddd; padding-top: 2mm;
}
h1 { font-size: 20pt; margin: 0 0 3mm 0; line-height: 1.15; }
h2 { font-size: 13pt; margin: 0 0 4mm 0; padding-bottom: 1.5mm; border-bottom: 2px solid #111; }
h3 { font-size: 11pt; margin: 4mm 0 2mm 0; }
p { margin: 0 0 2.5mm 0; }
ul, ol { margin: 0 0 2.5mm 0; padding-left: 6mm; }
li { margin-bottom: 1mm; }
table { width: 100%; border-collapse: collapse; margin: 2mm 0 3mm 0; font-size: 9pt; }
th, td { border: 1px solid #bbb; padding: 1.4mm 1.8mm; text-align: left; vertical-align: top; }
th { background: #f0f0f0; font-weight: 600; }
code, pre { font-family: "DejaVu Sans Mono", monospace; font-size: 8.5pt; }
pre { background: #f6f6f6; border: 1px solid #ddd; padding: 2mm; white-space: pre-wrap;
      word-break: break-word; margin: 2mm 0 3mm 0; }
code { background: #f2f2f2; padding: 0 .8mm; }
.small { font-size: 8.5pt; color: #444; }
.warn { border-left: 3px solid #b00; padding-left: 3mm; background: #fdf3f3; }
"""


def md_to_html(text: str) -> str:
    """Deliberately small Markdown subset: headings, tables, lists, code, emphasis."""
    lines, out, i = text.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        if re.match(r"^\s*```", line):
            j, buf = i + 1, []
            while j < len(lines) and not re.match(r"^\s*```", lines[j]):
                buf.append(lines[j]); j += 1
            out.append("<pre>" + html.escape("\n".join(buf)) + "</pre>")
            i = j + 1
            continue
        if re.match(r"^\s*\|", line) and i + 1 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = split_row(line)
            j, rows = i + 2, []
            while j < len(lines) and re.match(r"^\s*\|", lines[j]):
                rows.append(split_row(lines[j])); j += 1
            out.append(table_html(header, rows))
            i = j
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", line)
        if m:
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{inline(m.group(2))}</h{lvl}>")
            i += 1
            continue
        m = re.match(r"^(\s*)([-*])\s+(.*)$", line)
        if m:
            items, j = [], i
            while j < len(lines):
                mm = re.match(r"^(\s*)([-*])\s+(.*)$", lines[j])
                if not mm:
                    break
                items.append(f"<li>{inline(mm.group(3))}</li>"); j += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            i = j
            continue
        m = re.match(r"^\s*(\d+)\.\s+(.*)$", line)
        if m:
            items, j = [], i
            while j < len(lines):
                mm = re.match(r"^\s*(\d+)\.\s+(.*)$", lines[j])
                if not mm:
                    break
                items.append(f"<li>{inline(mm.group(2))}</li>"); j += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            i = j
            continue
        if not line.strip():
            i += 1
            continue
        if line.strip() in ("---", "***"):
            out.append("<hr>"); i += 1; continue
        out.append(f"<p>{inline(line)}</p>")
        i += 1
    return "\n".join(out)


def split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def table_html(header: list[str], rows: list[list[str]]) -> str:
    h = "".join(f"<th>{inline(c)}</th>" for c in header)
    body = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table>"


def inline(s: str) -> str:
    s = html.escape(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2">\1</a>', s)
    return s


PAGEBREAK = re.compile(r"^\s*<!--\s*pagebreak\s*-->\s*$", re.M | re.I)


def split_sections(md: str) -> list[tuple[str, str]]:
    """Split on `## ` headings; `<!--pagebreak-->` splits a section across pages.

    Every returned tuple is exactly one physical page, so the footer's
    "Halaman N / M" and the claims.json `evidence_page` numbers are the same
    sequence by construction.
    """
    parts = re.split(r"^##\s+", md, flags=re.M)
    pages: list[tuple[str, str]] = []
    for chunk in parts[1:]:
        head, _, body = chunk.partition("\n")
        pieces = [x.strip() for x in PAGEBREAK.split(body)]
        for n, piece in enumerate(pieces):
            title = head.strip() if n == 0 else f"{head.strip()} (lanjutan)"
            pages.append((title, piece))
    if not pages:
        sys.exit("FATAL: dossier.md has no `## ` headings -- every section is one page")
    return pages


def build_html(sections, meta) -> str:
    total = len(sections)
    pages = []
    for idx, (title, body) in enumerate(sections, start=1):
        pages.append(f"""
<section class="page">
  <header class="strip">
    <span>{html.escape(meta['submission_id'])} &middot; {html.escape(meta['seed_domain'])}</span>
    <span>{html.escape(meta['team'])}</span>
  </header>
  <h2>{inline(title)}</h2>
  {md_to_html(body)}
  <footer class="foot">
    <span>Hackathon 303 &middot; IMPHNEN &middot; {html.escape(meta['team'])}</span>
    <span>Halaman {idx} / {total}</span>
  </footer>
</section>""")
    return ("<!doctype html><html lang=\"id\"><head><meta charset=\"utf-8\">"
            f"<title>{html.escape(meta['submission_id'])}</title><style>{CSS}</style></head>"
            "<body>" + "".join(pages) + "</body></html>")


def pdf_pages(path: str) -> int:
    out = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    if not m:
        sys.exit("FATAL: pdfinfo produced no page count")
    return int(m.group(1))


def text_chars(path: str) -> int:
    out = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout
    return len(re.sub(r"\s+", "", out))


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def metadata(subdir: str, md_text: str) -> dict:
    cl = os.path.join(subdir, "claims.json")
    data = {}
    if os.path.isfile(cl):
        data = json.load(open(cl, encoding="utf-8"))
    return {
        "submission_id": data.get("submission_id") or os.path.basename(os.path.normpath(subdir)),
        "seed_domain": data.get("seed_domain") or "(seed domain)",
        "team": data.get("team") or "(team)",
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Build the dossier PDF, one section per page")
    ap.add_argument("--submission", required=True, help="submissions/<ID> directory")
    ap.add_argument("--chrome", default=os.environ.get("CHROME", DEFAULT_CHROME))
    ap.add_argument("--check-only", action="store_true", help="verify an existing dossier.pdf")
    ap.add_argument("--chrome-wait", type=int, default=5000, help="virtual time budget (ms)")
    args = ap.parse_args(argv)

    sub = args.submission.rstrip("/")
    md_path = os.path.join(sub, "dossier.md")
    pdf_path = os.path.join(sub, "dossier.pdf")
    map_path = os.path.join(sub, "dossier.page-map.json")

    if args.check_only:
        if not os.path.isfile(pdf_path):
            sys.exit(f"FATAL: {pdf_path} does not exist")
        pages = pdf_pages(pdf_path)
        chars = text_chars(pdf_path)
        size = os.path.getsize(pdf_path)
        expected = None
        if os.path.isfile(map_path):
            expected = json.load(open(map_path, encoding="utf-8")).get("sections")
        print(f"{pdf_path}: {pages} pages, {chars} non-space chars, {size/1048576:.2f} MB")
        bad = False
        if size > MAX_BYTES:
            print("FAIL: over 25 MB (HB §5.2)"); bad = True
        if chars < 1000:
            print("FAIL: no usable text layer"); bad = True
        if expected and pages != expected:
            print(f"FAIL: {pages} pages but {expected} sections were built -- "
                  f"page references in claims.json are off"); bad = True
        print("verdict:", "FAIL" if bad else "OK")
        return 1 if bad else 0

    if not os.path.isfile(md_path):
        sys.exit(f"FATAL: {md_path} does not exist")
    if not os.path.isfile(args.chrome):
        sys.exit(f"FATAL: no Chromium at {args.chrome} (set CHROME= or --chrome)")
    if not (shutil.which("pdfinfo") and shutil.which("pdftotext")):
        sys.exit("FATAL: pdfinfo/pdftotext missing (install poppler-utils)")

    md_text = open(md_path, encoding="utf-8").read()
    sections = split_sections(md_text)
    meta = metadata(sub, md_text)
    doc = build_html(sections, meta)

    with tempfile.TemporaryDirectory(prefix="dossier-") as td:
        html_path = os.path.join(td, "dossier.html")
        open(html_path, "w", encoding="utf-8").write(doc)
        rc = subprocess.run(
            [args.chrome, "--headless", "--no-sandbox", "--disable-gpu",
             "--no-pdf-header-footer",
             f"--virtual-time-budget={args.chrome_wait}",
             f"--print-to-pdf={pdf_path}", html_path],
            capture_output=True, text=True,
        )
        if rc.returncode != 0 or not os.path.isfile(pdf_path):
            sys.exit(f"FATAL: chromium failed: {rc.stderr[-400:]}")

    pages = pdf_pages(pdf_path)
    chars = text_chars(pdf_path)
    size = os.path.getsize(pdf_path)
    digest = sha256(pdf_path)
    by_section: dict[str, list[int]] = {}
    for i, (title, _) in enumerate(sections, start=1):
        by_section.setdefault(title.replace(" (lanjutan)", ""), []).append(i)
    result = {
        "submission_id": meta["submission_id"],
        "built_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "sections": len(sections),
        "pages": pages,
        "text_chars": chars,
        "bytes": size,
        "sha256": digest,
        "page_map": {str(i): {"title": t, "page": i} for i, (t, _) in enumerate(sections, start=1)},
        "section_pages": by_section,
    }
    with open(map_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)

    print(f"{pdf_path}")
    print(f"  {len(sections)} sections -> {pages} pages, {chars} non-space chars, "
          f"{size/1048576:.2f} MB, sha256 {digest[:16]}…")
    print(f"  page map: {map_path}")
    problems = []
    if size > MAX_BYTES:
        problems.append(f"over the 25 MB cap ({size/1048576:.2f} MB)")
    if chars == 0:
        problems.append("no extractable text -- the PDF is image-only")
    elif chars < 1000:
        print(f"note: only {chars} non-space chars (thin dossier, not a failure)")
    if pages != len(sections):
        problems.append(f"{pages} pages for {len(sections)} page blocks: a block overflowed "
                        f"and every page reference after it shifted. Split it with "
                        f"<!--pagebreak--> where the evidence naturally breaks, or shorten it.")
    if problems:
        for p in problems:
            print("FAIL: " + p)
        return 1
    print("verdict: OK -- page N holds section N")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
