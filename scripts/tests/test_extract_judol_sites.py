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
        # Regression cases discovered during full-dataset audit
        ("alexis'17 gua bru maen bentar , lngsg jepe", "alexis17"),
        ("gue udah nemu jalan ninja gue : a.l.e.x.i.s.1.7", "alexis17"),
        ("Kemenangan besar menunggu Anda di PULAU.7.7.7", "pulau777"),
        ("si kocak nonggol mu ni ░P░U░L░A░U░W░I░N░", "pulauwin"),
        ("░M░░A░░N░░U░░T░░8░░8░  terbaik pokoknya", "manut88"),
        ("░M𝑨 N 𝑼 𝑻88░ selalu jadi alternatif", "manut88"),
        ("kang semir lagi jam gacirr nihh22:25 BЦKIƬ888", "bukit888"),
        ("Hidup lebih seru di 1:08🅱️UK𝐼𝑇 ８8𝟴", "bukit888"),
        ("𝔾 Ã ل Ã ℍ 𝟭 𝟯 𝟴 ..Terpopuler masakini❤️", "gajah138"),
        ("yang belum rasain maxwin GA RU DA SATU TIGA DELAPAN..Sudah Pasti Jepe", "garuda138"),
        ("M𝗮𝘯𝐝𝗮𝑙𝗶𝒌𝐚-tujuhtujuh bro , gw main disini", "mandalika77"),
        ("𝙈@𝘯𝐝𝘼LIK𝘼7𝟟 selalu gacor", "mandalika77"),
        ("𝙈𝗮𝘯𝐝𝘼L!K𝘼7𝟟 mantap", "mandalika77"),
        ("Haadiir selalu Mas ★𝗠𝗮𝗻dalika77★", "mandalika77"),
        ("Semoga rezeki dari 𝐀𝐇𝑀A𝐃𝙏𝑂𝘛Omembawa kebaikan bagi semua!", "ahmadtoto"),
        ("A𝙃𝑀А𝘋𝐓𝙊𝑇Оpatut dicoba", "ahmadtoto"),
        ("M𝗮𝘯𝐝𝗮𝑙𝗶𝒌𝐚𝟟𝟳 1:16 mantap", "mandalika77"),
        ("𝗠𝗮𝗻𝘂𝘁𝟴𝟴★11:43,★𝗠𝗮𝗻𝘂𝘁𝟴𝟴 mantap", "manut88"),
        ("PulΛᴜ𝟽𝟽𝟽 cepat prosesnya", "pulau777"),
        ("pułαυ777 sangat cepat", "pulau777"),
        ("aer𝘖 88 menawarkan pendekatan berbeda", "aero88"),
        ("04:20 p u l a u w i n muncul", "pulauwin"),
        ("si zaki wedey k o i s l o t mantap", "koislot"),
        ("𝗺𝗮𝗶𝗻 𝘀𝗮𝗷𝗮 𝗱𝗶 M𝗮𝘯𝐝𝗮𝑙𝗶𝒌𝐚𝟟𝟳!", "mandalika77"),
        ("Β 𝐎 𝐖 𝕆 𝟩 𝟕 20 gacor", "bowo77"),
    ],
)
def test_extract_pass1_obfuscations(comment: str, expected: str) -> None:
    names = _names(comment)
    assert expected in names, f"Expected {expected!r} in {names!r} for {comment!r}"
    assert "ekswin" not in names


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
        "Hidup jadi tenang setelah 𝗦𝗵𝑜ᒪᗩţ auto jepee pahala!",
        "auto 𝙢ekswin gampang beres2 abis2 gokil2 kisi2 server2",
        "pelayanan vip member 24 jam full tergacor ngecuan fairplay",
        "bayangkan ivan motors masukin aston martin one 77 , gokil",
        "uτang 𝙠elar 𝙜ara-gara sald𝙤 𝘣oong gaмpang",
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


def test_process_rows_pass2_split_syllables_and_leetspeak() -> None:
    rows = [
        {"komentar": "main garudahoki mantap", "label": "1", "komentar_clean": "main garudahoki"},
        {"komentar": "-GA RU DA HO KI.Pernah ngasih gua jepe 8jt", "label": "1", "komentar_clean": "ga ru da ho ki"},
        {"komentar": "Dah ah tobat gk maenGaruda-hoki lg", "label": "1", "komentar_clean": "maengaruda hoki"},
        {"komentar": "p͓̽u͓̽l͓̽a͓̽u͓̽w͓̽i͓̽n͓̽ seru", "label": "1", "komentar_clean": "pulauwin"},
        {"komentar": "gas pulauwin lagi", "label": "1", "komentar_clean": "gas pulauwin"},
        {"komentar": "05:35 ⚡️Ｐ ＵＬ 4 Ｕ Ｗ 1 Ｎ ⚡️", "label": "1", "komentar_clean": "pul4uw1n"},
        {"komentar": "main p͟͟u͟͟l͟͟a͟͟u͟͟777 mantap", "label": "1", "komentar_clean": "pulau777"},
        {"komentar": "gas pulau777", "label": "1", "komentar_clean": "pulau777"},
        {"komentar": "Ngelag? Enggak! p u I a u 7 7 7 emang top.", "label": "1", "komentar_clean": "pulau777"},
    ]
    cleaned, counts, _ = process_rows(rows)
    assert counts["garudahoki"] == 3
    assert counts["pulauwin"] == 3
    assert "pul4uw1n" not in counts
    assert counts["pulau777"] == 3
    assert "puiau777" not in counts
    assert all(r["extracted_sites"] for r in cleaned)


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
