#!/usr/bin/env python3
"""Run the four passive-crawler stages in order and keep the run auditable.

One command, four child processes, every one of them a real CLI in
``scripts/crawler/``:

  1. seed_harvester.py     seed list -> candidate hosts            (work/seeds.jsonl)
  2. passive_fetcher.py    hosts -> headers/DNS/WHOIS/body         (work/fetched.jsonl)
  3. signal_extractor.py   raw fetch -> signals, triage, hash      (work/enriched.jsonl)
  4. dataset_compiler.py   enriched -> one row per eTLD+1          (--output-csv)

Why a wrapper instead of a shell script: each stage is invoked with
``sys.executable`` and ``check=True``, so a failure stops the run at the stage
that produced it. A crawl that silently continues after a dead fetch stage
produces a CSV full of empty columns, and an empty column is exactly what fails
G1 ("re-fetch reproduces the claim") at the worst possible moment.

Every intermediate file is kept under ``--work-dir``. The evidence directory a
run writes is the raw material for the dossier, and HB §8 no. 8 is explicit that
a site can vanish mid-competition: deleting the intermediate JSONL because the
CSV "already has the data" throws away the only copy of a page that may not
answer again.

Nothing here fetches anything itself and nothing here decides a claim. The
fetcher is expected to stay passive (GET/HEAD on the seed and follows), and
anything beyond that is a human decision per AGENTS.md §9.

Usage:
  python3 scripts/crawler/run_pipeline.py --input state/seeds/keywords.txt
  python3 scripts/crawler/run_pipeline.py \\
      --input state/seeds/a.txt --input state/seeds/b.txt \\
      --concurrency 8 --timeout 20 --capture-evidence \\
      --seed-source "netra-expand-2026-12-05"
"""

from __future__ import annotations

import argparse
import glob
import json
import subprocess
import sys
from pathlib import Path
from typing import Sequence

#: Filenames this wrapper expects each stage to write inside --work-dir.
SEEDS_FILE = "seeds.jsonl"
FETCHED_FILE = "fetched.jsonl"
ENRICHED_FILE = "enriched.jsonl"


def default_scripts_dir() -> Path:
    """Directory holding the four stage scripts (next to this file)."""
    return Path(__file__).resolve().parent


def shard_seed_files(work_dir: Path) -> list[Path]:
    """Seed shards a harvester may have written, in the naming it actually uses.

    ``seed_harvester.py --shard-size N --shards-dir D`` writes ``shard_001.jsonl``,
    ``shard_002.jsonl`` … into D (default ``state/shards``), so both the work dir
    and its ``shards`` subdirectory are searched. Sharding is optional: the
    fetcher parallelizes with ``--concurrency`` on one file, and this wrapper has
    no ``--shard-size`` flag, so a plain run takes the single-file path. Shards
    are honoured when they exist because a harvester run separately may have
    produced them, and re-fetching 40 000 hosts in one job is how a run times out.
    """
    found: list[Path] = []
    for directory in (work_dir / "shards", work_dir):
        for pattern in ("shard_*.jsonl", "seeds.*.jsonl"):
            for match in sorted(glob.glob(str(directory / pattern))):
                path = Path(match)
                if path.name == SEEDS_FILE or path in found:
                    continue
                found.append(path)
    return found


def fetch_jobs(work_dir: Path, seeds_path: Path) -> list[Path]:
    """Return the input files to feed the fetcher, one job per shard or one job."""
    shards = shard_seed_files(work_dir)
    return shards or [seeds_path]


def build_commands(
    scripts_dir: Path,
    inputs: Sequence[str],
    output_csv: str,
    work_dir: Path,
    concurrency: int | None,
    timeout: int | None,
    capture_evidence: bool,
    seed_source: str | None,
) -> list[list[str]]:
    """Build the ordered argv lists for the four stages.

    Kept as a pure function so the argument spelling can be asserted in a test
    without spawning processes: a typo here would show up only as a stage that
    exits 2 at 03:00, mid-window.
    """
    py = sys.executable
    seeds_path = work_dir / SEEDS_FILE
    fetched_path = work_dir / FETCHED_FILE
    enriched_path = work_dir / ENRICHED_FILE
    summary_path = Path(output_csv).parent / "osint_crawl_summary.json"

    harvest = [py, str(scripts_dir / "seed_harvester.py"), "--output", str(seeds_path)]
    for item in inputs:
        harvest += ["--input", item]
    if seed_source:
        harvest += ["--seed-source", seed_source]

    fetch_in = seeds_path
    fetch_out = fetched_path
    fetch = [py, str(scripts_dir / "passive_fetcher.py"), "--output", str(fetch_out)]
    fetch += ["--input", str(fetch_in)]
    if concurrency:
        fetch += ["--concurrency", str(concurrency)]
    if timeout:
        fetch += ["--timeout", str(timeout)]
    if capture_evidence:
        # passive_fetcher.py names this --evidence-root and writes one
        # subdirectory per eTLD+1 under it.
        fetch += [
            "--capture-evidence",
            "--evidence-root",
            str(work_dir / "evidence"),
        ]

    extract = [
        py,
        str(scripts_dir / "signal_extractor.py"),
        "--input",
        str(fetched_path),
        "--output",
        str(enriched_path),
    ]

    compile_cmd = [
        py,
        str(scripts_dir / "dataset_compiler.py"),
        "--output",
        str(output_csv),
        "--summary",
        str(summary_path),
        "--inputs",
        str(enriched_path),
    ]

    return [harvest, fetch, extract, compile_cmd]


def plan_stages(
    commands: Sequence[Sequence[str]], work_dir: Path
) -> list[tuple[str, list[list[str]]]]:
    """Group the ordered stages into (name, jobs), splitting fetch per seed shard.

    Returns ``[("harvest", [cmd]), ("fetch", [cmd...]), ("extract", [cmd]),
    ("compile", [cmd])]``. Grouping rather than flattening is what lets the caller
    merge the fetched shards after the *fetch group* finishes, without counting
    list positions by hand — an off-by-one there would merge before the fetches
    ran, and the extractor would then read a stale file.

    The later stages consume the merged ``fetched.jsonl``, so the rest of the
    pipeline is unaware of sharding.
    """
    base = [list(cmd) for cmd in commands]
    if len(base) != 4:
        raise ValueError(f"expected 4 stage commands, got {len(base)}")
    harvest, fetch_template, extract, compile_cmd = base

    shards = shard_seed_files(work_dir)
    fetch_jobs: list[list[str]] = []
    if shards:
        for index, shard in enumerate(shards):
            cmd = list(fetch_template)
            cmd[cmd.index("--input") + 1] = str(shard)
            cmd[cmd.index("--output") + 1] = str(work_dir / f"fetched.{index:02d}.jsonl")
            fetch_jobs.append(cmd)
    else:
        fetch_jobs.append(fetch_template)

    return [
        ("harvest", [harvest]),
        ("fetch", fetch_jobs),
        ("extract", [extract]),
        ("compile", [compile_cmd]),
    ]


def run_stage(cmd: Sequence[str], cwd: Path) -> None:
    """Run one stage under the current interpreter; raise on a non-zero exit."""
    printable = " ".join(cmd)
    print(f"$ {printable}", flush=True)
    subprocess.run([str(part) for part in cmd], cwd=str(cwd), check=True)


def merge_fetched(work_dir: Path) -> None:
    """Concatenate per-shard fetched files into ``fetched.jsonl``."""
    shard_outputs = sorted(work_dir.glob("fetched.[0-9][0-9].jsonl"))
    if not shard_outputs:
        return
    target = work_dir / FETCHED_FILE
    with open(target, "w", encoding="utf-8") as out:
        for shard in shard_outputs:
            with open(shard, encoding="utf-8") as handle:
                for line in handle:
                    if line.strip():
                        out.write(line if line.endswith("\n") else line + "\n")


def check_scripts(scripts_dir: Path) -> list[str]:
    """Return the stage scripts that are missing, in pipeline order."""
    missing: list[str] = []
    for name in ("seed_harvester.py", "passive_fetcher.py", "signal_extractor.py", "dataset_compiler.py"):
        if not (scripts_dir / name).is_file():
            missing.append(str(scripts_dir / name))
    return missing


def run_pipeline(
    inputs: Sequence[str],
    output_csv: str = "state/osint_crawl_dataset.csv",
    work_dir: str | Path = "state/crawler_run",
    concurrency: int | None = None,
    timeout: int | None = None,
    capture_evidence: bool = False,
    seed_source: str | None = None,
    scripts_dir: str | Path | None = None,
    cwd: str | Path | None = None,
) -> int:
    """Execute the four stages. Returns 0 on success, 2 on a setup problem."""
    scripts = Path(scripts_dir) if scripts_dir is not None else default_scripts_dir()
    missing = check_scripts(scripts)
    if missing:
        for path in missing:
            print(f"error: missing stage script: {path}", file=sys.stderr)
        print(
            "error: the pipeline needs all four stages; run the missing ones first "
            "(passive stages only: GET/HEAD on the seed, no writes to a target)",
            file=sys.stderr,
        )
        return 2

    for pattern in inputs:
        if any(ch in pattern for ch in "*?["):
            if not glob.glob(pattern, recursive=True):
                print(f"error: --input matched no files: {pattern}", file=sys.stderr)
                return 2
        elif not Path(pattern).exists():
            print(f"error: --input not found: {pattern}", file=sys.stderr)
            return 2

    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    (work / "evidence").mkdir(parents=True, exist_ok=True)
    Path(output_csv).parent.mkdir(parents=True, exist_ok=True)

    base = build_commands(
        scripts_dir=scripts,
        inputs=inputs,
        output_csv=output_csv,
        work_dir=work,
        concurrency=concurrency,
        timeout=timeout,
        capture_evidence=capture_evidence,
        seed_source=seed_source,
    )
    stages = plan_stages(base, work)
    run_cwd = Path(cwd) if cwd is not None else Path.cwd()

    try:
        for name, jobs in stages:
            for cmd in jobs:
                run_stage(cmd, run_cwd)
            if name == "fetch":
                # After every fetch job, before the extractor reads it.
                merge_fetched(work)
    except subprocess.CalledProcessError as exc:
        print(f"error: stage failed with exit {exc.returncode}: {' '.join(str(p) for p in exc.cmd)}",
              file=sys.stderr)
        return exc.returncode or 1
    except KeyboardInterrupt:
        print("interrupted: intermediate files are kept under "
              f"{work} (HB §8 no. 8)", file=sys.stderr)
        return 130

    summary_path = Path(output_csv).parent / "osint_crawl_summary.json"
    if summary_path.is_file():
        try:
            with open(summary_path, encoding="utf-8") as handle:
                summary = json.load(handle)
        except json.JSONDecodeError:
            summary = {}
        if summary:
            print(
                f"done: {summary.get('unique_etld1_rows', '?')} unique eTLD+1 rows, "
                f"{summary.get('multi_signal_candidates', '?')} multi-signal live candidates"
            )
            print(f"dataset: {output_csv}")
            print(f"summary: {summary_path}")
    else:
        print(f"warning: {summary_path} was not written by the compile stage", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_pipeline.py",
        description="Run seed_harvester -> passive_fetcher -> signal_extractor -> dataset_compiler.",
    )
    parser.add_argument(
        "--input",
        action="append",
        default=[],
        metavar="PATH",
        help="seed input file or glob (repeatable)",
    )
    parser.add_argument(
        "--output-csv",
        default="state/osint_crawl_dataset.csv",
        help="final dataset CSV (default: %(default)s)",
    )
    parser.add_argument(
        "--work-dir",
        default="state/crawler_run",
        help="intermediate files and evidence (default: %(default)s)",
    )
    parser.add_argument("--concurrency", type=int, default=None, help="fetcher worker count")
    parser.add_argument("--timeout", type=int, default=None, help="per-request timeout in seconds")
    parser.add_argument(
        "--capture-evidence",
        action="store_true",
        help="ask the fetcher to keep raw headers/body/DNS per host",
    )
    parser.add_argument("--seed-source", default=None, help="label recorded on every seed")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.input:
        parser.error("at least one --input is required")
    return run_pipeline(
        inputs=args.input,
        output_csv=args.output_csv,
        work_dir=args.work_dir,
        concurrency=args.concurrency,
        timeout=args.timeout,
        capture_evidence=args.capture_evidence,
        seed_source=args.seed_source,
    )


if __name__ == "__main__":
    sys.exit(main())
