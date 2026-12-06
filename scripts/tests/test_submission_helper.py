#!/usr/bin/env python3
"""Unit tests for scripts/submission_helper.py."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import submission_helper as sh  # noqa: E402


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    """Run submission_helper.main(argv) capturing stdout and stderr."""
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        rc = sh.main(argv)
    return rc, out_buf.getvalue(), err_buf.getvalue()


class TestNormalizeDomain(unittest.TestCase):
    def test_valid_normalizations(self) -> None:
        cases = {
            "https://WWW.Slot123.XYZ:8443/login?ref=1#top": "slot123.xyz",
            "http://example.co.id/path/to/page": "example.co.id",
            "www.sub.domain.net.": "sub.domain.net",
            "  UPPER.CASE.COM:443  ": "upper.case.com",
            "bare-domain.org": "bare-domain.org",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(sh.normalize_domain(raw), expected)

    def test_invalid_domains_rejected(self) -> None:
        for bad in ("", "   ", "localhost", "https://", "bad_host.com", "-dash.com", "a..b.com"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    sh.normalize_domain(bad)


class TestInitSubcommand(unittest.TestCase):
    def test_init_scaffolding_and_overwrite_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {"TEAM_NAME": "Tim Uji", "TEAM_CONTACT_EMAIL": "ketua@uji.id"}
            with mock.patch.dict(os.environ, env, clear=False):
                rc, out, err = run_cli([
                    "init",
                    "--id", "SUB-000999",
                    "--seed", "https://WWW.Demo-Slot.XYZ:443/daftar?a=1",
                    "--category", "judol",
                    "--base-dir", tmp,
                    "--found-at", "2026-12-05T10:00:00+07:00",
                    "--template", str(Path(tmp) / "nonexistent.tex"),
                ])
            self.assertEqual(rc, 0, err)
            sub_dir = Path(tmp) / "SUB-000999"
            self.assertTrue((sub_dir / "evidence").is_dir())
            self.assertTrue((sub_dir / "reports").is_dir())
            self.assertTrue((sub_dir / "evidence" / "manifest.json").is_file())
            self.assertTrue((sub_dir / "DOSSIER_NOTE.md").is_file())

            claims = json.loads((sub_dir / "claims.json").read_text(encoding="utf-8"))
            self.assertEqual(claims["submission_id"], "SUB-000999")
            self.assertEqual(claims["team"], "Tim Uji")
            self.assertEqual(claims["contact"], "ketua@uji.id")
            self.assertEqual(claims["seed_domain"], "demo-slot.xyz")
            self.assertEqual(claims["category_claim"], "judol")
            self.assertEqual(claims["found_at"], "2026-12-05T10:00:00+07:00")
            self.assertEqual(claims["ai_used"], [sh.DEFAULT_AI_USED])
            self.assertEqual(claims["claims"], [])
            self.assertEqual(claims["cluster_claim"], [])

            # Refuses overwrite without --force
            rc2, _, err2 = run_cli([
                "init",
                "--id", "SUB-000999",
                "--seed", "demo-slot.xyz",
                "--category", "judol",
                "--base-dir", tmp,
            ])
            self.assertNotEqual(rc2, 0)
            self.assertIn("already exists", err2)

            # Succeeds with --force and template macro substitution
            tpl = Path(tmp) / "dossier.tex"
            tpl.write_text(
                r"\newcommand{\SubmissionId}{PLACEHOLDER}" "\n"
                r"\newcommand{\SeedDomain}{PLACEHOLDER}" "\n"
                r"% {{TEAM}} / {{CATEGORY_CLAIM}}" "\n",
                encoding="utf-8",
            )
            rc3, _, err3 = run_cli([
                "init",
                "--id", "SUB-000999",
                "--seed", "demo-slot.xyz",
                "--category", "ilegal_lain",
                "--team", "Tim_Alpha",
                "--contact", "a@b.id",
                "--base-dir", tmp,
                "--template", str(tpl),
                "--force",
            ])
            self.assertEqual(rc3, 0, err3)
            tex = (sub_dir / "dossier.tex").read_text(encoding="utf-8")
            self.assertIn(r"\newcommand{\SubmissionId}{SUB-000999}", tex)
            self.assertIn(r"\newcommand{\SeedDomain}{demo-slot.xyz}", tex)
            self.assertIn(r"Tim\_Alpha", tex)
            self.assertIn(r"ilegal\_lain", tex)


class TestAddClaimSubcommand(unittest.TestCase):
    def _init_sub(self, tmp: str) -> Path:
        rc, _, err = run_cli([
            "init",
            "--id", "SUB-000101",
            "--seed", "contoh-target.xyz",
            "--category", "judol",
            "--team", "Tim Uji",
            "--contact", "lead@uji.id",
            "--base-dir", tmp,
        ])
        self.assertEqual(rc, 0, err)
        return Path(tmp) / "SUB-000101"

    def test_valid_invalid_refid_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sub = self._init_sub(tmp)

            # Valid claim
            rc, _, err = run_cli(["add-claim", "--submission", str(sub), "--code", "EVID_BASIC", "--page", "2"])
            self.assertEqual(rc, 0, err)

            # Invalid code rejected (including DEEP_* excluded on imphnen.dev)
            rc, _, err = run_cli(["add-claim", "--submission", str(sub), "--code", "NOT_A_CODE", "--page", "2"])
            self.assertNotEqual(rc, 0)
            self.assertIn("unknown item_code", err)

            rc_deep, _, err_deep = run_cli(["add-claim", "--submission", str(sub), "--code", "DEEP_ENV", "--page", "7"])
            self.assertNotEqual(rc_deep, 0)
            self.assertIn("unknown item_code", err_deep)

            # Page < 1 rejected
            rc, _, err = run_cli(["add-claim", "--submission", str(sub), "--code", "EVID_ACTIVE", "--page", "0"])
            self.assertNotEqual(rc, 0)
            self.assertIn("--page must be >= 1", err)

            # ACT_TICKET without --ref-id rejected
            rc, _, err = run_cli(["add-claim", "--submission", str(sub), "--code", "ACT_TICKET", "--page", "9"])
            self.assertNotEqual(rc, 0)
            self.assertIn("--ref-id", err)

            # ACT_ADUAN without --ref-id rejected
            rc, _, err = run_cli(["add-claim", "--submission", str(sub), "--code", "ACT_ADUAN", "--page", "9"])
            self.assertNotEqual(rc, 0)
            self.assertIn("--ref-id", err)

            # ACT_TICKET with --ref-id succeeds
            rc, _, err = run_cli([
                "add-claim", "--submission", str(sub),
                "--code", "ACT_TICKET", "--page", "9", "--ref-id", "TKT-1234",
            ])
            self.assertEqual(rc, 0, err)

            # Update idempotency (updating EVID_BASIC page 2 -> 3 keeps single entry)
            rc, _, err = run_cli(["add-claim", "--submission", str(sub), "--code", "EVID_BASIC", "--page", "3"])
            self.assertEqual(rc, 0, err)

            claims = json.loads((sub / "claims.json").read_text(encoding="utf-8"))["claims"]
            self.assertEqual(len(claims), 2)
            self.assertEqual(claims[0], {"item_code": "EVID_BASIC", "evidence_page": 3})
            self.assertEqual(claims[1], {"item_code": "ACT_TICKET", "evidence_page": 9, "ref_id": "TKT-1234"})


class TestAddClusterSubcommand(unittest.TestCase):
    def test_normalization_dedup_seed_exclusion_and_subdomain_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, _, err = run_cli([
                "init",
                "--id", "SUB-000102",
                "--seed", "target-slot.xyz",
                "--category", "judol",
                "--base-dir", tmp,
            ])
            self.assertEqual(rc, 0, err)
            sub = Path(tmp) / "SUB-000102"

            rc, _, err = run_cli([
                "add-cluster",
                "--submission", str(sub),
                "https://WWW.Target-Slot.xyz/login",   # seed itself -> excluded
                "https://mirror1.com/home",
                "WWW.MIRROR1.COM:8080/alt",            # duplicate -> deduped
                "mirror2.net",
                "sub.target-slot.xyz",                 # subdomain of seed -> warning
            ])
            self.assertEqual(rc, 0)
            self.assertIn("excluded seed_domain", err)
            self.assertIn("WARNING: subdomain-of-seed", err)

            cluster = json.loads((sub / "claims.json").read_text(encoding="utf-8"))["cluster_claim"]
            self.assertEqual(cluster, ["mirror1.com", "mirror2.net", "sub.target-slot.xyz"])


class TestManifestAndPreflight(unittest.TestCase):
    def test_manifest_generation_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, _, err = run_cli([
                "init",
                "--id", "SUB-000103",
                "--seed", "contoh-slot.xyz",
                "--category", "judol",
                "--base-dir", tmp,
            ])
            self.assertEqual(rc, 0, err)
            sub = Path(tmp) / "SUB-000103"
            ev = sub / "evidence"
            (ev / "b.txt").write_text("hello b\n", encoding="utf-8")
            (ev / "a.txt").write_text("hello a\n", encoding="utf-8")

            rc, _, err = run_cli(["manifest", "--submission", str(sub)])
            self.assertEqual(rc, 0, err)

            manifest = json.loads((ev / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(list(manifest["evidence"].keys()), ["a.txt", "b.txt"])
            self.assertNotIn("manifest.json", manifest["evidence"])
            for meta in manifest["evidence"].values():
                self.assertEqual(len(meta["sha256"]), 64)
                self.assertGreater(meta["bytes"], 0)
                self.assertTrue(meta["mtime_utc"].endswith("Z"))

            # Clean verification passes
            res_ok = sh.verify_manifest(sub)
            self.assertTrue(res_ok["ok"])
            self.assertEqual(res_ok["checked"], 2)

            # Tamper with a.txt -> preflight detects SHA-256 mismatch
            (ev / "a.txt").write_text("TAMPERED\n", encoding="utf-8")
            res_bad = sh.verify_manifest(sub)
            self.assertFalse(res_bad["ok"])
            self.assertEqual(len(res_bad["mismatched_files"]), 1)

            rc_pre, out_pre, _ = run_cli([
                "preflight",
                "--submission", str(sub),
                "--state", str(Path(tmp) / "no-quota.json"),
            ])
            self.assertNotEqual(rc_pre, 0)
            self.assertIn("SHA-256 mismatch", out_pre)
            self.assertIn("Lampiran C Pre-Submit Checklist", out_pre)


class TestScorePreviewMath(unittest.TestCase):
    def test_cap_20_matches_contoh_claims(self) -> None:
        contoh = json.loads(
            (sh.REPO_ROOT / "docs" / "contoh-claims.json").read_text(encoding="utf-8")
        )
        res = sh.compute_score(contoh["claims"])
        # docs/contoh-claims.json includes DEEP_ENV (3 pts), which is excluded by live imphnen.dev rules: 32 - 3 = 29
        self.assertEqual(res["raw_sum"], 29)
        self.assertEqual(res["act_best_points"], 3)
        self.assertEqual(res["subtotal"], 29)
        self.assertEqual(res["capped_score"], 20)
        self.assertTrue(res["point5_gate_ok"])
        self.assertTrue(res["juri_gate_ok"])

    def test_act_milestone_highest_only(self) -> None:
        claims = [
            {"item_code": "EVID_BASIC", "evidence_page": 2},
            {"item_code": "ACT_TICKET", "evidence_page": 9, "ref_id": "T1"},
            {"item_code": "ACT_ACK", "evidence_page": 9},
            {"item_code": "ACT_NXDOMAIN", "evidence_page": 9},
        ]
        res = sh.compute_score(claims)
        self.assertEqual(res["raw_sum"], 1 + 3 + 4 + 5)
        self.assertEqual(res["act_best_code"], "ACT_NXDOMAIN")
        self.assertEqual(res["act_best_points"], 5)
        self.assertEqual(set(res["act_superseded"]), {"ACT_TICKET", "ACT_ACK"})
        self.assertEqual(res["subtotal"], 1 + 5)
        self.assertEqual(res["capped_score"], 6)

    def test_point5_gate_blocks_without_low_item(self) -> None:
        claims = [
            {"item_code": "ACT_NXDOMAIN", "evidence_page": 9},
        ]
        res = sh.compute_score(claims)
        self.assertFalse(res["point5_gate_ok"])
        self.assertEqual(res["blocked"]["ACT_NXDOMAIN"], "blocked:point5-gate")
        self.assertEqual(res["subtotal"], 0)
        self.assertEqual(res["capped_score"], 0)

    def test_juri_gate_blocks_without_auto_item(self) -> None:
        claims = [
            {"item_code": "PAY_BANK", "evidence_page": 5},      # 4, SEMI
            {"item_code": "PAY_DOSSIER", "evidence_page": 5},   # 4, JURI
        ]
        res = sh.compute_score(claims)
        self.assertFalse(res["juri_gate_ok"])
        self.assertEqual(res["blocked"]["PAY_DOSSIER"], "blocked:juri-gate")
        self.assertEqual(res["subtotal"], 4)
        self.assertEqual(res["capped_score"], 4)

        # Adding an AUTO item unlocks PAY_DOSSIER
        claims.append({"item_code": "EVID_BASIC", "evidence_page": 2})  # 1, AUTO
        res2 = sh.compute_score(claims)
        self.assertTrue(res2["juri_gate_ok"])
        self.assertEqual(res2["subtotal"], 9)
        self.assertEqual(res2["capped_score"], 9)

    def test_score_preview_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sub = Path(tmp) / "SUB-SAMPLE"
            sub.mkdir()
            shutil.copy2(sh.REPO_ROOT / "docs" / "contoh-claims.json", sub / "claims.json")
            rc, out, err = run_cli(["score-preview", "--submission", str(sub)])
            self.assertEqual(rc, 0, err)
            self.assertIn("Raw total (unique) : 29", out)
            self.assertIn("Capped score       : 20 / 20", out)


@unittest.skipUnless(
    all(shutil.which(t) for t in ("pdflatex", "pdfinfo", "pdftotext")),
    "pdflatex/poppler-utils not installed",
)
class TestCompileTexSubcommand(unittest.TestCase):
    def test_compile_tex_and_pagemap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sub = Path(tmp) / "SUB-TEX"
            sub.mkdir()
            (sub / "dossier.tex").write_text(
                r"\documentclass{article}" "\n"
                r"\begin{document}" "\n"
                r"1. Blok klaim terstruktur" "\n"
                r"Contoh isi dossier untuk pengujian kompilasi PDF." "\n"
                r"\end{document}" "\n",
                encoding="utf-8",
            )
            rc, out, err = run_cli(["compile-tex", "--submission", str(sub)])
            self.assertEqual(rc, 0, err)
            self.assertTrue((sub / "dossier.pdf").is_file())
            self.assertTrue((sub / "dossier.page-map.json").is_file())
            pmap = json.loads((sub / "dossier.page-map.json").read_text(encoding="utf-8"))
            self.assertEqual(pmap["pages"], 1)
            self.assertGreater(pmap["text_chars"], 20)
            self.assertEqual(pmap["unresolved_ref_pages"], [])


if __name__ == "__main__":
    unittest.main()
