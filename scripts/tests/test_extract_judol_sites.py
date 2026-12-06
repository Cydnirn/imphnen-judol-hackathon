"""Unit tests for scripts/extract_judol_sites.py."""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from extract_judol_sites import (  # noqa: E402
    CLEANED_COLUMNS,
    extract_pass1,
    is_false_positive,
    normalize_site_name,
    process_rows,
    run_pipeline,
)


def _names(komentar: str, komentar_clean: str = "") -> list[str]:
    return [n for n, _ in extract_pass1(komentar, komentar_clean)]


@pytest.mark.parametrize(
    ("comment", "expected"),
    [
        # Mathematical Unicode & fullwidth
        ("Makin yakin abis baca review lain tentang ✌✌𝐒𝐆𝐈𝟖𝟖.", "sgi88"),
        ("❤ 𝗪𝗘𝗧𝗢𝗡𝟴𝟴 ❤", "weton88"),
        ("░𝙈𝘼𝙉𝙐𝙏88░benar2 bikin aku jadi sultan", "manut88"),
        ("menang ! 𝑺𝑼𝑯𝑼𝟑𝟐𝟖 bikin hidup !", "suhu328"),
        ("Berkah rezeki hari ini berkat 𝐏𝐑𝐎𝐁𝐄𝐓𝟖𝟓𝟓,puji syukur!", "probet855"),
        ("𝐌𝐴𝙓 𝟥𝟹ทุกคนเคยล้มเหลวมาก่อน", "max33"),
        ("sis , ngeh kalo 𝘼𝙇𝙀𝙓𝙄𝙎17 sekeren . gila .", "alexis17"),
        # Combining marks
        ("Pengalaman saya di p͟͟u͟͟l͟͟a͟͟u͟͟777 selalu menyenangkan.", "pulau777"),
        ("main bareng temen p͓̽u͓̽l͓̽a͓̽u͓̽w͓̽i͓̽n͓̽ emang seru .", "pulauwin"),
        ("bosen , rame gara-gara p͎u͎l͎a͎u͎w͎i͎n͎ .", "pulauwin"),
        ("Gue nyari resep mie goreng, yang keluar malah iklan P͟͟U͟͟L͟͟A͟͟U͟͟W͟͟I͟͟N͟͟.", "pulauwin"),
        ("main pola ̠𝘼𝙇𝙀𝙓𝙄𝙎17 keren abis ! .", "alexis17"),
        # Spaced & glued letters
        ("dikasi jp pas modal haha makasi𝐏 𝐋 𝐔 𝐓 𝐎 𝟖 𝟖", "pluto88"),
        ("nggak diragukan , slot gacor . 𝗣 𝗟 𝗨 𝗧 𝗢 𝟴 𝟴", "pluto88"),
        ("kebanggaan gua nih kalau di tongkrongan! ⭐ A L E X I S 1 7 ⭐Top markotop", "alexis17"),
        ("Wow! ❤A L E X I S 1 7❤ emang paling top!", "alexis17"),
        ("𝐷 𝐎 𝑅 а 𝟽 𝟩menawarkan pendekatan berbeda keterlibatan daring .", "dora77"),
        # Cyrillic / Greek / Canadian / Yi / Enclosed homoglyphs
        ("semangat bosqu , terbaik λ l e x i s 1 7 ,", "alexis17"),
        ("sungguh ! 𝘿 о r 𝘈 𝟩 7 ketagihan berat , sulit berhenti !", "dora77"),
        ("D Е 𝙒 𝐀 𝘋 𝘖 𝘙 A emang bener-bener gachor", "dewadora"),
        ("Mulai hari dengan kesempatan baru di 🅱️UK𝐼𝑇 ８8𝟴", "bukit888"),
        ("akhirnya jepe juga di ʙ𝘜KꀤT 888", "bukit888"),
        ("Saya yakin b𝘜KꀤT 888, nggak akan mengecewakan", "bukit888"),
        ("ꗥ𝙈𝘼𝙉𝙐𝙏88ꗥMimpi besar, berani gagal, bangkit lagi", "manut88"),
        ("𝘈𝐻𝘔𝐀𝐷𝘛𝘖𝑇𝑂 bikin lupa masalah, hiburan yang hakiki!", "ahmadtoto"),
        # Separator & hyphen variants
        ("gua udah ga bisa bayangin hidup tanpa ALEXIS-17☯ sih", "alexis17"),
        ("Semua orang bilang ALEXIS⭐17⭐ tuh blessing banget!", "alexis17"),
        ("keren banget weton88-bikin happy", "weton88"),
        ("mantap mandalika-77- selalu gacor", "mandalika77"),
        # Spelled-out Indonesian numbers
        ("pikir , kelewat mikir sampe lupa pu lau tujuh tujuh tujuh !", "pulau777"),
        ("kemenangan menggiurkan pulau tujuh tujuh tujuh", "pulau777"),
        # Plain alphanumeric & gambling-affix compounds
        ("pantes tongkrongan maen alexis17", "alexis17"),
        ("hoki berlipat ganda ikutan pawpaw4d , rekomendasi banget !", "pawpaw4d"),
        ("Gue buka YouTube, yang direkomendasiin isinya PULAUWIN semua.", "pulauwin"),
    ],
)
def test_extract_pass1_obfuscations(comment: str, expected: str) -> None:
    names = _names(comment)
    assert expected in names, f"Expected {expected!r} in {names!r} for {comment!r}"


@pytest.mark.parametrize(
    "comment",
    [
        "langsung percaya lihat hasilnya",
        "Baru jepe 2 kali, wede lancar banget",
        "makswin brusan gates , gg banget",
        "gak pakai proses nya langsung wd",
        "cobain langsung ketagihan puas",
        "sering2 main modal 50k dapat 2jt x100",
        "s1tus gac0r sl0t bener2 mantap apa2 lancar",
        "buset tv segede gitu , main pes gawang gawang keliatan kalih",
    ],
)
def test_extract_pass1_rejects_false_positives(comment: str) -> None:
    assert _names(comment) == []


def test_normalize_site_name_domain_safe() -> None:
    assert normalize_site_name("𝗪𝗘𝗧𝗢𝗡𝟴𝟴") == "weton88"
    assert normalize_site_name("p͟͟u͟͟l͟͟a͟͟u͟͟777") == "pulau777"
    assert normalize_site_name("𝗣 𝗟 𝗨 𝗧 𝗢 𝟴 𝟴") == "pluto88"
    assert normalize_site_name("ALEXIS-17☯") == "alexis17"
    assert normalize_site_name("🅱️UK𝐼𝑇 ８8𝟴") == "bukit888"


@pytest.mark.parametrize(
    "bad",
    ["sering2", "benar2", "apa2", "100rb", "50k", "2jt", "2x", "x100", "s1tus", "gac0r", "sl0t", "maxwin", "ab1"],
)
def test_is_false_positive(bad: str) -> None:
    assert is_false_positive(bad) is True


def test_process_rows_filters_label0_and_unglues_pass2() -> None:
    rows = [
        {"video_id": "v1", "komentar": "komentar biasa alexis17", "label": "0", "komentar_clean": "komentar biasa"},
        {"video_id": "v2", "komentar": "main alexis17 gacor", "label": "1", "komentar_clean": "main alexis17"},
        {"video_id": "v3", "komentar": "gas alexis17 lagi", "label": "1", "komentar_clean": "gas alexis17"},
        {"video_id": "v4", "komentar": "coba dialexis17 enak", "label": "1", "komentar_clean": "coba dialexis17"},
        {"video_id": "v5", "komentar": "main weton88 mantap", "label": "1", "komentar_clean": "main weton88"},
        {"video_id": "v6", "komentar": "gas weton88 lagi", "label": "1", "komentar_clean": "gas weton88"},
        {"video_id": "v7", "komentar": "sibukweton88 nih", "label": "1", "komentar_clean": "sibukweton88"},
        {"video_id": "v8", "komentar": "langsung percaya lihat hasilnya", "label": "1", "komentar_clean": "langsung percaya"},
    ]
    cleaned, counts, variants = process_rows(rows)
    assert len(cleaned) == 7
    assert all(r["label"] == "1" for r in cleaned)
    assert all(tuple(r.keys()) == CLEANED_COLUMNS for r in cleaned)
    assert counts["alexis17"] == 3
    assert counts["weton88"] == 3
    assert "dialexis17" not in counts
    assert "sibukweton88" not in counts
    assert cleaned[-1]["extracted_sites"] == ""
    assert variants["alexis17"]


def test_run_pipeline_end_to_end(tmp_path: Path) -> None:
    inp = tmp_path / "in.csv"
    out_cleaned = tmp_path / "cleaned.csv"
    out_csv = tmp_path / "unique.csv"
    out_txt = tmp_path / "unique.txt"

    with inp.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["video_id", "title", "komentar", "label", "komentar_clean", "predicted_label"],
        )
        w.writeheader()
        w.writerow({"video_id": "1", "title": "t", "komentar": "skip me", "label": "0", "komentar_clean": "skip", "predicted_label": "0"})
        w.writerow({"video_id": "2", "title": "t", "komentar": "❤ 𝗪𝗘𝗧𝗢𝗡𝟴𝟴 ❤", "label": "1", "komentar_clean": "𝗪𝗘𝗧𝗢𝗡𝟴𝟴", "predicted_label": "1"})
        w.writerow({"video_id": "3", "title": "t", "komentar": "main p͟͟u͟͟l͟͟a͟͟u͟͟777 yuk", "label": "1", "komentar_clean": "main pulau777", "predicted_label": "1"})

    stats = run_pipeline(inp, out_cleaned, out_csv, out_txt)
    assert stats["total_input_rows"] == 3
    assert stats["kept_label1_rows"] == 2
    assert stats["dropped_label0_rows"] == 1
    assert stats["unique_sites"] == 2

    with out_cleaned.open("r", encoding="utf-8", newline="") as fh:
        r = csv.DictReader(fh)
        assert tuple(r.fieldnames or ()) == CLEANED_COLUMNS
        cleaned = list(r)
    assert len(cleaned) == 2
    assert cleaned[0]["extracted_sites"] == "weton88"
    assert cleaned[1]["extracted_sites"] == "pulau777"

    lines = [line.strip() for line in out_txt.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert set(lines) == {"weton88", "pulau777"}
    for s in lines:
        assert re.fullmatch(r"[a-z0-9]+", s)
