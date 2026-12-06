#!/usr/bin/env python3
"""Netra Runtime client with a hard 30 RPM ceiler (Handbook §4.1).

Purpose: every AI call the team makes during the hackathon goes through this
client, so the 30 RPM budget is shared instead of raced, and so each call leaves
a row in evidence/ai_calls.jsonl. That log is the usage trace Gate G3 and the
Top-20 tools list are built from (HB §4.2, §7.3).

  export NETRA_API_KEY=...                      # from the imphnen dashboard
  python3 scripts/netra_client.py ask --prompt "..." --tag classify
  python3 scripts/netra_client.py json --prompt-file prompt.txt --schema cluster.json
  python3 scripts/netra_client.py expand --seed contoh-slot123.xyz --n 20
  python3 scripts/netra_client.py usage log    # replay the local usage log
  python3 scripts/netra_client.py usage rpm    # measure the real throttle

The ceiling is 30 requests per rolling 60 s, enforced client-side before the
request leaves the machine. A 429 is retried with backoff -- the handbook says it
is not a penalty, so a retry is always cheaper than a dropped call.

No key is ever written to disk or printed. Only a truncated SHA-256 of the key
is logged, enough to tell two keys apart without holding a usable secret.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timezone

BASE = "https://api.netraruntime.com/v1"
MODEL = "deepseek/deepseek-v4.1-flash:uncensored"
RPM = 30
LOG_DEFAULT = "evidence/ai_calls.jsonl"

_calls: deque[float] = deque()


def key() -> str:
    k = os.environ.get("NETRA_API_KEY", "").strip()
    if not k:
        sys.exit("FATAL: NETRA_API_KEY is not set. Copy .env.example to .env and fill it in.")
    return k


def key_tag(k: str) -> str:
    return hashlib.sha256(k.encode()).hexdigest()[:8]


def throttle() -> None:
    """Block until a request may be sent, keeping the rolling window under RPM."""
    now = time.monotonic()
    while _calls and now - _calls[0] > 60:
        _calls.popleft()
    if len(_calls) >= RPM:
        wait = 60 - (now - _calls[0]) + 0.05
        print(f"[throttle] {len(_calls)} calls in the last 60 s; sleeping {wait:.1f}s", file=sys.stderr)
        time.sleep(wait)
    _calls.append(time.monotonic())


def post(path: str, payload: dict, *, retries: int = 4, timeout: int = 180) -> dict:
    k = key()
    body = json.dumps(payload).encode()
    delay = 2.0
    for attempt in range(1, retries + 1):
        throttle()
        req = urllib.request.Request(
            BASE + path,
            data=body,
            headers={
                "Authorization": "Bearer " + k,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:400]
            if exc.code == 429:
                wait = float(exc.headers.get("Retry-After") or delay)
                print(f"[429] rate limited (attempt {attempt}/{retries}); waiting {wait:.0f}s",
                      file=sys.stderr)
                time.sleep(wait)
                delay = min(delay * 2, 30)
                continue
            if 500 <= exc.code < 600 and attempt < retries:
                print(f"[{exc.code}] upstream error (attempt {attempt}/{retries}); retrying in {delay:.0f}s",
                      file=sys.stderr)
                time.sleep(delay)
                delay = min(delay * 2, 30)
                continue
            sys.exit(f"FATAL: HTTP {exc.code} from {BASE + path}: {detail}")
        except urllib.error.URLError as exc:
            if attempt < retries:
                print(f"[net] {exc.reason} (attempt {attempt}/{retries}); retrying in {delay:.0f}s",
                      file=sys.stderr)
                time.sleep(delay)
                delay = min(delay * 2, 30)
                continue
            sys.exit(f"FATAL: cannot reach {BASE}: {exc.reason}")
    sys.exit("FATAL: retries exhausted")


def ask(prompt: str, *, tag: str, system: str | None = None, temperature: float = 0.2,
        max_tokens: int = 4000, log: str | None = LOG_DEFAULT) -> dict:
    msgs = ([{"role": "system", "content": system}] if system else []) + [
        {"role": "user", "content": prompt}
    ]
    payload = {
        "model": MODEL,
        "messages": msgs,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    resp = post("/chat/completions", payload)
    elapsed = time.monotonic() - t0
    text = (resp.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    usage = resp.get("usage") or {}
    row = {
        "at": started.isoformat(timespec="seconds"),
        "tag": tag,
        "model": MODEL,
        "endpoint": BASE + "/chat/completions",
        "key_sha256_8": key_tag(key()),
        "prompt_chars": sum(len(m["content"]) for m in msgs),
        "completion_chars": len(text),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "elapsed_s": round(elapsed, 2),
    }
    if log:
        os.makedirs(os.path.dirname(log) or ".", exist_ok=True)
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"text": text, "usage": usage, "log": row}


def cmd_ask(args) -> int:
    prompt = args.prompt or (open(args.prompt_file, encoding="utf-8").read() if args.prompt_file else None)
    if not prompt:
        sys.exit("FATAL: pass --prompt or --prompt-file")
    out = ask(prompt, tag=args.tag, system=args.system, temperature=args.temperature,
              max_tokens=args.max_tokens, log=args.log)
    print(out["text"])
    print(f"\n[tokens] prompt {out['usage'].get('prompt_tokens')} / completion "
          f"{out['usage'].get('completion_tokens')} / {out['log']['elapsed_s']}s", file=sys.stderr)
    return 0


def cmd_json(args) -> int:
    prompt = args.prompt or open(args.prompt_file, encoding="utf-8").read()
    schema = open(args.schema, encoding="utf-8").read() if args.schema else ""
    system = ("Reply with one JSON object and nothing else -- no prose, no markdown fence. "
              "Use null rather than guessing a value you cannot see in the input.")
    if schema:
        system += "\nThe object must validate against this JSON Schema:\n" + schema
    out = ask(prompt, tag=args.tag or "json", system=system, temperature=0.0,
              max_tokens=args.max_tokens, log=args.log)
    text = out["text"].strip()
    if text.startswith("```"):
        text = text.split("```")[1].removeprefix("json").strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        print(text, file=sys.stderr)
        sys.exit(f"FATAL: model did not return valid JSON: {exc}")
    print(json.dumps(parsed, indent=2, ensure_ascii=False))
    return 0


KEYWORD_SYSTEM = (
    "You help an Indonesian anti-online-gambling investigation. Reply with a JSON array of "
    "bare domain names only: lowercase, no scheme, no path, no www, no numbering, no commentary. "
    "Do not invent domains you have seen in a list; derive plausible *search patterns* instead "
    "and phrase them as suffixes/prefixes a researcher would query. Never output real people's names."
)


def cmd_expand(args) -> int:
    prompt = (
        f"Seed domain: {args.seed}\n"
        f"Category: {args.category}\n"
        f"Give {args.n} keyword and domain-name patterns to search for other sites run by the same "
        f"operator. Cover: name series (e.g. <brand>-login, <brand>-rtp, <brand>88), TLD rotation, "
        f"Indonesian-language promo phrases, and APK naming. Output JSON only."
    )
    out = ask(prompt, tag="keyword-expand", system=KEYWORD_SYSTEM, temperature=0.5,
              max_tokens=1500, log=args.log)
    text = out["text"].strip()
    if text.startswith("```"):
        text = text.split("```")[1].removeprefix("json").strip()
    try:
        items = json.loads(text)
    except json.JSONDecodeError:
        items = [ln.strip("-• ").strip() for ln in text.splitlines() if ln.strip()]
    print(json.dumps({"seed": args.seed, "patterns": items}, indent=2, ensure_ascii=False))
    print(f"\n[warn] These are search hypotheses, not findings. Every domain still needs its own "
          f"evidence page before it can appear in a claim (HB §9.2 no. 14).", file=sys.stderr)
    return 0


def cmd_usage(args) -> int:
    if args.what == "rpm":
        print(f"issuing {RPM + 5} tiny calls to measure the throttle (this takes about 60 s)…")
        started = time.monotonic()
        n = 0
        for i in range(RPM + 5):
            ask("Reply with the single character: ok", tag="rpm-probe", max_tokens=8,
                log=args.log)
            n += 1
        elapsed = time.monotonic() - started
        print(f"{n} calls in {elapsed:.1f}s -> {n / elapsed * 60:.1f} RPM observed "
              f"(ceiling {RPM})")
        return 0

    if not os.path.isfile(args.log):
        print(f"no usage log at {args.log}")
        return 1
    rows = [json.loads(l) for l in open(args.log, encoding="utf-8") if l.strip()]
    by_tag: dict[str, int] = {}
    tok = 0
    for r in rows:
        by_tag[r.get("tag", "?")] = by_tag.get(r.get("tag", "?"), 0) + 1
        tok += (r.get("prompt_tokens") or 0) + (r.get("completion_tokens") or 0)
    print(f"{len(rows)} calls, {tok} tokens logged in {args.log}")
    print(f"first {rows[0]['at']}  last {rows[-1]['at']}")
    print("by tag: " + ", ".join(f"{k}={v}" for k, v in sorted(by_tag.items(), key=lambda x: -x[1])))
    print(f"key(s) seen: {', '.join(sorted({r.get('key_sha256_8','?') for r in rows}))} (sha256 prefix)")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Netra Runtime client, 30 RPM ceiling")
    ap.add_argument("--log", default=LOG_DEFAULT, help="JSONL usage log (default: evidence/ai_calls.jsonl)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ask"); p.add_argument("--prompt"); p.add_argument("--prompt-file")
    p.add_argument("--system"); p.add_argument("--tag", default="ask")
    p.add_argument("--temperature", type=float, default=0.2)
    p.add_argument("--max-tokens", type=int, default=4000); p.set_defaults(fn=cmd_ask)

    p = sub.add_parser("json"); p.add_argument("--prompt"); p.add_argument("--prompt-file")
    p.add_argument("--schema"); p.add_argument("--tag", default="json")
    p.add_argument("--max-tokens", type=int, default=4000); p.set_defaults(fn=cmd_json)

    p = sub.add_parser("expand"); p.add_argument("--seed", required=True)
    p.add_argument("--category", default="judol"); p.add_argument("--n", type=int, default=20)
    p.set_defaults(fn=cmd_expand)

    p = sub.add_parser("usage"); p.add_argument("what", choices=["log", "rpm"])
    p.set_defaults(fn=cmd_usage)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
