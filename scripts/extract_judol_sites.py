#!/usr/bin/env python3
"""Clean Indonesian gambling-comment datasets and extract normalized site names.

Reads a CSV with columns including `komentar`, `label`, and `komentar_clean`:
1. Drops every column except `komentar`, `label`, and `komentar_clean`.
2. Drops all rows with `label == 0` (retaining `label == 1` rows).
3. Extracts candidate gambling/judol site/brand names from each comment using a
   deterministic two-pass Unicode/homoglyph/pattern pipeline:
   - Pass 1 strips YouTube timestamps, extracts styled/obfuscated Unicode spans
     (math, fullwidth, combining marks, Cyrillic/Greek/Canadian/Cherokee/Yi/
     Arabic/small-cap/enclosed homoglyphs, spaced/delimited letters), Indonesian
     spelled-out numbers, plain alphanumeric brand+digit patterns (including
     hyphen/apostrophe/dot/symbol separators), and gambling-affix compounds.
   - Pass 2 builds a corpus vocabulary of high-confidence brands from Pass 1
     to recover plain-text & split-syllable mentions of confirmed brands (e.g.
     `pulauwin`, `garudahoki`, `hauswin138`, `pulau777`), unify leetspeak /
     `I`↔`l` lookalikes (`pul4uw1n` -> `pulauwin`, `puiau777` -> `pulau777`),
     and unglue Indonesian prefixes/suffixes (`dialexis17` -> `alexis17`).
4. Normalizes every extracted site name to pure lowercase ASCII domain-label
   characters (`^[a-z0-9]+$`).

Pure Python standard library; zero external dependencies.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

KEEP_COLUMNS = ("komentar", "label", "komentar_clean")
CLEANED_COLUMNS = ("komentar", "label", "komentar_clean", "extracted_sites")
UNIQUE_COLUMNS = ("site_name", "count", "sample_raw_variants")

# YouTube timestamps (e.g. 1:16, 11:43, 04:20, 22:25, 1:02:33) stripped before extraction.
TIMESTAMP_RE = re.compile(r"(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)")

# Zero-width and invisible formatting characters to drop silently.
INVISIBLE_CHARS = frozenset(
    {
        "\u00ad",  # SOFT HYPHEN
        "\u034f",  # COMBINING GRAPHEME JOINER
        "\u200b",  # ZERO WIDTH SPACE
        "\u200c",  # ZERO WIDTH NON-JOINER
        "\u200d",  # ZERO WIDTH JOINER
        "\u200e",  # LEFT-TO-RIGHT MARK
        "\u200f",  # RIGHT-TO-LEFT MARK
        "\u2060",  # WORD JOINER
        "\u2061",
        "\u2062",
        "\u2063",
        "\u2064",
        "\ufeff",  # ZERO WIDTH NO-BREAK SPACE / BOM
        "\ufe0e",  # VARIATION SELECTOR-15
        "\ufe0f",  # VARIATION SELECTOR-16
    }
)

# Explicit homoglyph table verified against the dataset's Unicode inventory.
HOMOGLYPH_MAP: dict[str, str] = {
    # Greek
    "Λ": "a", "λ": "a", "Α": "a", "α": "a", "ά": "a", "Ά": "a",
    "Β": "b", "β": "b", "Ε": "e", "ε": "e", "έ": "e", "Ζ": "z",
    "Η": "h", "Ι": "i", "ι": "i", "Κ": "k", "κ": "k", "Μ": "m",
    "Ν": "n", "Ο": "o", "ο": "o", "ό": "o", "Ρ": "p", "ρ": "p",
    "Τ": "t", "τ": "t", "Υ": "u", "υ": "u", "Χ": "x", "χ": "x",
    "ω": "w", "Ω": "o",
    # Cyrillic
    "А": "a", "а": "a", "В": "b", "в": "b", "С": "c", "с": "c",
    "Е": "e", "е": "e", "Ё": "e", "ё": "e", "Н": "h", "н": "h",
    "І": "i", "і": "i", "Ј": "j", "ј": "j", "К": "k", "к": "k",
    "М": "m", "м": "m", "О": "o", "о": "o", "Р": "p", "р": "p",
    "Т": "t", "т": "t", "У": "y", "у": "y", "Х": "x", "х": "x",
    "Я": "r", "я": "r", "Ԝ": "w", "ԝ": "w", "Ѕ": "s", "ѕ": "s",
    "П": "n", "п": "n", "И": "n", "и": "n", "Ѵ": "v", "ѵ": "v",
    "Ц": "u", "ц": "u",
    # Canadian Syllabics / Cherokee / Yi / Arabic visual lookalikes
    "ᗩ": "a", "ᗷ": "b", "ᗯ": "w", "ᑎ": "n", "ᒪ": "l", "ᑌ": "u",
    "ᑕ": "c", "ᗪ": "d", "ᗴ": "e", "ᖴ": "f", "ᘜ": "g", "ᕼ": "h",
    "ᓰ": "i", "ᒍ": "j", "ᘻ": "m", "ᗝ": "o", "ᑭ": "p", "ᖇ": "r",
    "ᔕ": "s", "ᐯ": "v", "᙭": "x", "ᖻ": "y", "ᘔ": "z",
    "Ꮤ": "w", "Ꭵ": "i", "ꀤ": "i", "ل": "j",
    # Latin small capitals & stroked/hooked Latin letters
    "ᴀ": "a", "ʙ": "b", "ᴄ": "c", "ᴅ": "d", "ᴇ": "e", "ꜰ": "f",
    "ɢ": "g", "ʜ": "h", "ɪ": "i", "ᴊ": "j", "ᴋ": "k", "ʟ": "l",
    "ᴍ": "m", "ɴ": "n", "ᴏ": "o", "ᴘ": "p", "ǫ": "q", "ʀ": "r",
    "ꜱ": "s", "ᴛ": "t", "ᴜ": "u", "ᴠ": "v", "ᴡ": "w", "ʏ": "y",
    "ᴢ": "z",
    "Ø": "o", "ø": "o", "Ł": "l", "ł": "l", "ⱥ": "a", "Ⱥ": "a",
    "Đ": "d", "đ": "d", "Ƭ": "t", "ƭ": "t", "ı": "i", "ƒ": "f",
    "ß": "b", "ℓ": "l",
}


def _build_enclosed_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for i in range(26):
        ch = chr(ord("a") + i)
        mapping[chr(0x1F170 + i)] = ch  # 🅰..🆉 Negative Squared
        mapping[chr(0x1F150 + i)] = ch  # 🅐..🅩 Negative Circled
        mapping[chr(0x1F130 + i)] = ch  # 🄰..🅉 Squared
        mapping[chr(0x1F1E6 + i)] = ch  # 🇦..🇿 Regional Indicator
        mapping[chr(0x24B6 + i)] = ch  # Ⓐ..Ⓩ Circled Capital
        mapping[chr(0x24D0 + i)] = ch  # ⓐ..ⓩ Circled Small
    mapping["⓪"] = "0"
    mapping["⓿"] = "0"
    mapping["🄀"] = "0"
    mapping["🄋"] = "0"
    mapping["🄌"] = "0"
    for d in range(1, 10):
        sd = str(d)
        mapping[chr(0x2775 + d)] = sd  # ❶..❾ Dingbat Negative Circled
        mapping[chr(0x277F + d)] = sd  # ➀..➈ Dingbat Sans-Serif Circled
        mapping[chr(0x2789 + d)] = sd  # ➊..➒ Dingbat Negative Sans-Serif Circled
        mapping[chr(0x245F + d)] = sd  # ①..⑨ Circled Digit
    return mapping


ENCLOSED_MAP = _build_enclosed_map()

# Indonesian number words for spelled-out obfuscation (e.g. "pu lau tujuh tujuh tujuh").
INDO_DIGIT_WORDS: dict[str, str] = {
    "nol": "0",
    "kosong": "0",
    "satu": "1",
    "dua": "2",
    "tiga": "3",
    "empat": "4",
    "lima": "5",
    "enam": "6",
    "tujuh": "7",
    "delapan": "8",
    "lapan": "8",
    "sembilan": "9",
}

INDO_TEEN_WORDS: dict[str, str] = {
    "sepuluh": "10",
    "sebelas": "11",
    "duabelas": "12",
    "tigabelas": "13",
    "empatbelas": "14",
    "limabelas": "15",
    "enambelas": "16",
    "tujuhbelas": "17",
    "delapanbelas": "18",
    "sembilanbelas": "19",
}

INDO_STOPWORDS = frozenset(
    {
        "abis", "ada", "adalah", "agak", "agar", "aja", "akan", "akhir",
        "akhirnya", "aku", "alhamdulillah", "allah", "aman", "amin", "anak",
        "aneh", "angan", "apa", "apalagi", "arah", "arahnya", "asik", "asli",
        "at", "atau", "auto", "awal", "ayo", "baca", "bagi", "bagian", "bagus",
        "bahas", "bahkan", "baik", "bakal", "bang", "banget", "bangga",
        "bangkit", "bangun", "banyak", "bareng", "baru", "bawa", "bayangin",
        "beda", "bedanya", "begini", "begitu", "belajar", "beli", "belum",
        "benar", "bener", "beneran", "berani", "berasa", "berbagai", "berbeda",
        "beres", "berfaedah", "berhenti", "berhasil", "beri", "berikan",
        "berkali", "berkat", "bermain", "bermodal", "besar", "besok", "betul",
        "bgt", "biar", "biasa", "bikin", "bilang", "bingung", "bisa", "blm",
        "bosen", "boong", "bos", "bosku", "bosqu", "bro", "buat", "buka", "bukan",
        "bukti", "buktinya", "bulan", "buru", "buset", "busett", "byk", "cara",
        "cari", "cek", "cepat", "cepet", "cerah", "cerahh", "cerita", "coba",
        "cobain", "cuan", "cukup", "cuma", "cuman", "dah", "dalam", "dan",
        "dapat", "dapet", "dari", "daring", "deh", "dekat", "dengan", "depo",
        "deposit", "dgn", "di", "dia", "dibiayai", "dikasih", "dikasi",
        "dimana", "dini", "diri", "disini", "ditunggu", "doang", "doaku",
        "dong", "dpt", "duit", "dulu", "dunia", "eh", "emang", "emg", "enak",
        "enggak", "entar", "episode", "fix", "ga", "gacor", "gachor", "gacoor",
        "gacir", "gacur", "gagal", "gak", "gampang", "gara", "gas", "gaskeun", "gede",
        "gg", "gila", "gimana", "gini", "gitu", "gk", "goals", "gokil",
        "gratis", "gua", "gue", "gw", "habis", "hadiah", "hadiahnya", "haha",
        "hahaha", "hahahah", "hakiki", "hanya", "hari", "harus", "hasil",
        "hasilnya", "hati", "hebat", "hiburan", "hidup", "hp", "iklan", "ikut",
        "ikutan", "impian", "in", "indo", "info", "ingat", "ingin", "ini", "iseng",
        "isinya", "itu", "iya", "iyeu", "jadi", "jajan", "jalan", "jam",
        "jangan", "jarang", "jauh", "jelas", "jepe", "jepeee", "jepek", "jg",
        "jga", "jika", "jp", "juga", "jujur", "juta", "ka", "kaget", "kagak",
        "kak", "kakak", "kalau", "kali", "kalian", "kalih", "kalo", "kamu",
        "kan", "kapan", "karena", "karna", "kasih", "kata", "katanya", "kaya",
        "kayak", "kayaknya", "ke", "kebanggaan", "kecil", "kejadian",
        "kelewat", "kelar", "keliatan", "keluar", "kemarin", "kembali", "kemenangan",
        "kenal", "kenapa", "kenceng", "keren", "kerja", "kesempatan",
        "ketagihan", "keterlibatan", "ketemu", "ketinggalan", "kira", "kirain",
        "kisi", "kita", "kl", "klo", "ko", "kok", "komentar", "kopi", "krn",
        "ku", "kurang", "lg", "lagi", "lah", "lain", "lama", "lancar",
        "langsung", "laris", "lebih", "lengkap", "lewat", "lihat", "link",
        "lo", "loh", "lu", "luar", "lucu", "lumayan", "lupa", "maen", "main",
        "mainnya", "makanya", "makasi", "makasih", "makin", "makswin", "malah",
        "malam", "malu", "mana", "mantap", "mantul", "mari", "mas", "masa",
        "masalah", "masih", "masuk", "mau", "maxwin", "mekswin", "meledak",
        "melulu", "memang", "membawa", "member", "memberikan", "menang", "menawarkan",
        "mending", "menggiurkan", "menit", "menyenangkan", "menyediakan",
        "merasa", "mereka", "meuni", "mikir", "mimpi", "minta", "miracle",
        "modal", "mohon", "motor", "mu", "mudah", "mungkin", "mulu", "mulai",
        "nabung", "nagih", "naik", "nama", "nanti", "ngadain", "ngasih",
        "ngeh", "ngeslt", "nggak", "ngopi", "ngomong", "ngomongin", "nih",
        "nilai", "nilainya", "nonton", "nya", "nyaman", "nyantai", "nyari",
        "nyata", "nyesel", "oleh", "om", "on", "one", "orang", "padahal", "pagi",
        "paham", "pakai", "pake", "paling", "panggil", "panik", "pantes",
        "parah", "pas", "pasti", "paten", "patut", "pelan", "pendekatan", "pengalaman",
        "pengen", "penting", "percaya", "pergi", "perlu", "pernah", "pertama",
        "pes", "pikir", "pilihan", "pilih", "pisan", "pola", "pokoknya",
        "prediksi", "promosi", "proses", "puas", "puji", "punya", "pusing",
        "ragu", "rame", "rasa", "rasanya", "rata", "receh", "rekomendasi",
        "rela", "resep", "review", "rezeki", "ribet", "ringan", "ribu",
        "sabar", "saja", "salah", "saldo", "sama", "sampe", "sampai", "sana", "sangat",
        "santai", "satu", "saya", "sdh", "sebagai", "sekali", "sekarang",
        "secepat", "sedang", "sedikit", "segede", "sehari", "sekeren",
        "selalu", "selamat", "semua", "semangat", "semoga", "senang",
        "sendiri", "senyum", "seperti", "sering", "serius", "seru", "serupa", "server",
        "sesuai", "setiap", "sholat", "si", "siapa", "siap", "sibuk", "sih",
        "sini", "sis", "situs", "skrg", "slot", "soalnya", "sob", "sport", "step",
        "suaranya", "sudah", "suka", "sukses", "sulit", "sultan", "sungguh",
        "supaya", "syukur", "tadi", "tahu", "tahun", "tak", "tanpa",
        "tantangan", "tapi", "tau", "teman", "temen", "tempat", "tempatnya",
        "tenang", "tentang", "tentu", "terbaik", "terbaru", "terima",
        "ternyata", "terpercaya", "terus", "tetap", "tiada", "tiap", "tiba",
        "tidak", "tidur", "tinggal", "to", "tongkrongan", "top", "tp", "tpi",
        "tuh", "tunggu", "turun", "tv", "uang", "uda", "udah", "udh", "untuk",
        "untung", "upgrade", "utang", "utk", "waktu", "walau", "wd", "wede", "wajib",
        "wujudin", "ya", "yah", "yakin", "yang", "yg", "youtube", "yuk",
    }
)

# Generic gambling / leetspeak / game-provider terms that are NOT website names.
NON_BRAND_TERMS = frozenset(
    {
        # Generic gambling slang & leetspeak
        "s1tus", "s1tu5", "sl0t", "sl07", "gac0r", "g4c0r", "g4cor", "jud0l",
        "j4ckp0t", "m4xw1n", "maxw1n", "b0nus", "w3d3", "d3po", "dep0",
        "maxwin", "makswin", "mekswin", "maxwinn", "gacor", "gachor", "gacoor",
        "tergacor", "ngecuan", "fairplay", "jackpot", "jekpot", "jakpot",
        "slotgacor", "situsgacor", "situsresmi", "situsterpercaya",
        "slotonline", "judionline", "judol", "togelonline", "casinogacor",
        "bandargacor", "linkgacor", "linkresmi", "linkalternatif",
        "deposit", "withdraw", "bandar", "agen", "member", "bonus", "promo",
        "cashback", "rollingan", "turnover", "newmember", "garansi",
        "scatter", "sketer", "freespin", "buyspin", "sensational", "bigwin",
        "megawin", "superwin", "epicwin", "grandjackpot", "minorjackpot",
        "majorjackpot", "member24", "one77",
        # Popular game titles / providers (not gambling sites)
        "pragmatic", "pragmaticplay", "pgsoft", "habanero", "spadegaming",
        "microgaming", "joker123", "olympus", "gatesofolympus", "zeus",
        "mahjong", "mahjongways", "mahjongways2", "starlight", "princess",
        "starlightprincess", "sweetbonanza", "bonanza", "wildwestgold",
        "aztecgems", "sugarush", "sugarrush", "gatotkaca", "kakekzeus",
        "spaceman", "koigate", "luckyneko", "wildbandito", "treasuresofaztec",
        "caishenwins", "dreamsmacau", "ganeshagold", "fortuneox", "fortunetiger",
        "fortunerabbit", "fortunemouse", "dragonhatch",
        # Generic tech/video/everyday terms with digits
        "mp3", "mp4", "ps2", "ps3", "ps4", "ps5", "4k", "8k", "3d", "2d", "4d",
        "5g", "4g", "3g", "wifi", "covid19", "iphone15", "iphone14", "iphone13",
        "iphone12", "iphone11", "iphone16", "s23", "s24", "win10", "win11",
        "top1", "no1", "rank1", "tier1", "part1", "part2", "part3", "eps1",
        "eps2", "ep1", "ep2", "season1", "season2", "bab1", "bab2",
        "youtube", "tiktok", "instagram", "facebook", "whatsapp", "telegram",
        "google", "android", "windows", "mobile", "legends", "pubg", "ff",
        "slotter", "sloters", "betting", "bettor", "winner", "winning",
        "gaming", "gamers", "player", "poker", "casino", "togel", "toto",
        "bola", "parlay", "mixparlay", "sportsbook", "livecasino", "sabung",
        "tembakikan", "arcade", "crash", "probet",
    }
)

# Strong gambling brand affixes for plain-text non-digit brand detection.
BRAND_SUFFIXES = (
    "toto",
    "bet",
    "win",
    "slot",
    "gacor",
    "bola",
    "poker",
    "casino",
    "hoki",
    "cuan",
    "play",
    "gaming",
)

# Prefixes that form generic Indonesian words rather than brand names when paired with BRAND_SUFFIXES.
GENERIC_AFFIX_PREFIXES = frozenset(
    {
        "slot", "situs", "link", "agen", "bandar", "judi", "game", "main",
        "menang", "dapat", "dapet", "auto", "anti", "super", "mega", "big",
        "epic", "max", "maks", "meks", "ter", "nge", "ber", "fair", "pro",
        "role", "free", "real", "best", "good", "fast",
    }
)

# Quantity / currency / multiplier false-positive patterns.
FP_PATTERNS = (
    re.compile(r"^\d+(?:k|rb|ribu|jt|juta|m|b|x|persen|jam|menit|mnt|detik|dtk|hari|hr|bln|bulan|thn|tahun|org|orang|kali|putaran|spin|ronde|level|lvl|inch|inci)$"),
    re.compile(r"^x\d+$"),
    re.compile(r"^(?:19|20)\d{2}$"),
    re.compile(r"^(?:jp|wd|depo|no|ke|v|ver|part|ep|eps|ch|vol|tgl|jam|min|top|hp|ps|pc|tv|db|y|z)\d+$"),
    re.compile(r"^\d+[a-z]$"),
    re.compile(r"^[a-z]\d+$"),
)

# Plain-text alphanumeric brand+digit or brand-sep-digit (includes apostrophe & dot separators).
PLAIN_ALNUM_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z]{2,20})(?:\s*[-_*•·'’.⭐⚡☯🔥]+\s*|\s+)?(\d{1,4})([A-Za-z]{1,2})?(?![A-Za-z0-9])"
)

TYPICAL_JUDOL_NUMS = frozenset(
    {
        "17", "21", "22", "23", "24", "28", "33", "38", "44", "55", "66", "68",
        "69", "77", "78", "88", "89", "98", "99", "100", "108", "123", "128",
        "138", "168", "177", "188", "189", "200", "228", "234", "288", "303",
        "328", "338", "365", "368", "369", "388", "4d", "555", "666", "688",
        "777", "788", "789", "855", "868", "888", "898", "988", "999", "1000",
        "1388", "7777", "8888", "9999",
    }
)

# Prefixes that commonly glue onto a brand name in Indonesian comments (e.g. dialexis17, maenGaruda-hoki).
GLUE_PREFIXES = INDO_STOPWORDS | frozenset({"di", "ke", "se", "yg", "si", "dr", "ni", "maen", "main"})


@dataclass
class Grapheme:
    raw: str
    ascii_char: str  # normalized lowercase ascii a-z0-9, or "" if separator
    kind: str  # "STYLED", "PLAIN_UPPER", "PLAIN_LOWER", "PLAIN_DIGIT", "SPACE", "HYPHEN", "SEP"
    orig_start: int  # index in stripped text
    orig_end: int


def _strip_combining(text: str) -> str:
    return "".join(c for c in text if not unicodedata.category(c).startswith("M"))


def _classify_grapheme(base: str, marks: str, start: int, end: int) -> Grapheme:
    raw = base + marks
    if base in INVISIBLE_CHARS:
        return Grapheme(raw, "", "INVISIBLE", start, end)
    if base.isspace():
        return Grapheme(raw, "", "SPACE", start, end)

    if base in ENCLOSED_MAP:
        return Grapheme(raw, ENCLOSED_MAP[base], "STYLED", start, end)

    if base in HOMOGLYPH_MAP:
        return Grapheme(raw, HOMOGLYPH_MAP[base], "STYLED", start, end)

    if base.isascii() and base.isalnum():
        low = base.lower()
        if marks:
            return Grapheme(raw, low, "STYLED", start, end)
        if base.isdigit():
            return Grapheme(raw, low, "PLAIN_DIGIT", start, end)
        if base.isupper():
            return Grapheme(raw, low, "PLAIN_UPPER", start, end)
        return Grapheme(raw, low, "PLAIN_LOWER", start, end)

    # NFKC handles Mathematical Alphanumeric, Fullwidth, superscripts/subscripts (e.g. ᵏ)
    nfkc = unicodedata.normalize("NFKC", base)
    nfkc_stripped = _strip_combining(unicodedata.normalize("NFD", nfkc))
    if len(nfkc_stripped) == 1 and nfkc_stripped.isascii() and nfkc_stripped.isalnum():
        return Grapheme(raw, nfkc_stripped.lower(), "STYLED", start, end)

    # Latin letters with diacritics (e.g. ü, Ã, ţ, ū, ų) via NFD base
    nfd_base = _strip_combining(unicodedata.normalize("NFD", base))
    if len(nfd_base) == 1 and nfd_base.isascii() and nfd_base.isalnum():
        return Grapheme(raw, nfd_base.lower(), "STYLED", start, end)

    # Connectors (hyphen, underscore, dot, middle dot, apostrophe)
    if base in ("-", "_", ".", "·", "⋅", "•", "–", "—", "'", "’"):
        return Grapheme(raw, "", "HYPHEN", start, end)

    return Grapheme(raw, "", "SEP", start, end)


def preprocess_text(text: str) -> str:
    """Remove YouTube timestamps and invisible zero-width formatting characters."""
    cleaned = "".join(c for c in text if c not in INVISIBLE_CHARS)
    cleaned = TIMESTAMP_RE.sub(" ", cleaned)
    return cleaned


def to_graphemes(text: str) -> list[Grapheme]:
    """Split preprocessed text into classified grapheme clusters."""
    clusters: list[tuple[str, str, int, int]] = []
    for idx, ch in enumerate(text):
        if ch in INVISIBLE_CHARS:
            continue
        cat = unicodedata.category(ch)
        if cat.startswith("M"):
            if clusters and not clusters[-1][0].isspace():
                b, m, s, _ = clusters[-1]
                clusters[-1] = (b, m + ch, s, idx + 1)
            continue
        clusters.append((ch, "", idx, idx + 1))

    gs = [_classify_grapheme(b, m, s, e) for b, m, s, e in clusters]

    # Context-aware inline leetspeak symbols inside words:
    # e.g. 𝙈@𝘯𝐝𝘼LIK𝘼7𝟟 -> '@' as 'a', 𝙈𝗮𝘯𝐝𝘼L!K𝘼7𝟟 / ＭΛＮDAL!KΛ𝟟𝟟 -> '!' as 'i'.
    for idx, g in enumerate(gs):
        if g.raw in ("@", "!") and 0 < idx < len(gs) - 1:
            prev_g, next_g = gs[idx - 1], gs[idx + 1]
            if prev_g.ascii_char and next_g.ascii_char:
                mapped = "a" if g.raw == "@" else "i"
                gs[idx] = Grapheme(g.raw, mapped, "STYLED", g.orig_start, g.orig_end)

    return gs


def normalize_site_name(raw: str) -> str:
    """Convert any candidate string into pure lowercase ASCII domain label (a-z0-9)."""
    gs = to_graphemes(preprocess_text(raw))
    return "".join(g.ascii_char for g in gs if g.ascii_char)


def is_false_positive(name: str, *, from_styled: bool = False) -> bool:
    """Return True if a normalized candidate is not a plausible gambling site name."""
    if not name or not (4 <= len(name) <= 30):
        return True
    if not name.isascii() or not name.isalnum():
        return True
    letter_count = sum(c.isalpha() for c in name)
    if letter_count < 2:
        return True
    if name in NON_BRAND_TERMS or name in INDO_STOPWORDS:
        return True
    for pat in FP_PATTERNS:
        if pat.match(name):
            return True
    # Indonesian reduplication with trailing single '2' (e.g. benar2, beres2, abis2, gokil2, server2).
    if not from_styled and name.endswith("2") and name[:-1].isalpha():
        return True
    if name.isalpha() and not from_styled:
        if len(name) < 6:
            return True
    if name[0].isdigit() and not from_styled:
        if not any(name.endswith(sfx) for sfx in BRAND_SUFFIXES):
            return True
    return False


def _extract_styled_and_delimited_spans(
    graphemes: list[Grapheme],
) -> tuple[list[tuple[str, str]], list[tuple[int, int]]]:
    """Extract candidate site names from styled Unicode runs and spaced/delimited sequences.

    Returns (candidates, consumed_char_ranges) so plain-text extractors do not
    re-parse substrings already captured inside styled/delimited tokens.
    """
    n = len(graphemes)

    @dataclass
    class Chunk:
        text: str
        raw: str
        has_styled: bool
        is_digits: bool
        is_upper_only: bool
        is_single_char: bool
        start: int
        end: int  # exclusive in graphemes

    def _run_len(idx: int, kind: str) -> int:
        j = idx
        while j < n and graphemes[j].kind == kind:
            j += 1
        return j - idx

    chunks: list[Chunk] = []
    i = 0
    while i < n:
        g = graphemes[i]
        if not g.ascii_char:
            i += 1
            continue

        start = i
        buf_ascii: list[str] = []
        buf_raw: list[str] = []
        has_styled = False
        has_lower = False
        has_alpha = False
        has_digit = False

        while i < n and graphemes[i].ascii_char:
            cur = graphemes[i]
            # 1. Plain lowercase word glued BEFORE a styled span (e.g. makasi𝐏, di𝐒𝐆𝐈):
            #    break ONLY if the plain prefix is a known Indonesian stopword/glue prefix
            #    AND the full unbroken word itself is NOT a stopword/non-brand (e.g. gaмpang = gampang).
            if cur.kind == "STYLED" and buf_ascii and not has_styled and has_lower:
                prefix_word = "".join(buf_ascii)
                if prefix_word in GLUE_PREFIXES and len(prefix_word) >= 2:
                    peek_end = i
                    while peek_end < n and graphemes[peek_end].ascii_char:
                        peek_end += 1
                    whole_word = prefix_word + "".join(graphemes[k].ascii_char for k in range(i, peek_end))
                    if whole_word not in INDO_STOPWORDS and whole_word not in NON_BRAND_TERMS:
                        break

            # 2. Digits immediately followed by plain lowercase word (e.g. 8menawarkan, 7menyediakan,
            #    88bikin): break cleanly unless it's '4d' (e.g. pawpaw4d).
            if cur.kind == "PLAIN_LOWER" and buf_ascii and buf_ascii[-1].isdigit():
                lower_run = _run_len(i, "PLAIN_LOWER")
                after = i + lower_run
                followed_by_styled = after < n and graphemes[after].kind == "STYLED"
                if not followed_by_styled:
                    if not (lower_run == 1 and cur.ascii_char == "d" and buf_ascii[-1] == "4"):
                        break

            # 3. Styled chunk followed by a plain lowercase stopword (e.g. 𝐏𝐋𝐔𝐓𝐎bikin, 𝐀𝐇𝑀A𝐃𝙏𝑂𝘛Omembawa):
            #    ONLY check at the START of a plain lowercase run (never mid-word like dalika77!).
            if cur.kind == "PLAIN_LOWER" and has_styled and (i == start or graphemes[i - 1].kind != "PLAIN_LOWER"):
                lower_run = _run_len(i, "PLAIN_LOWER")
                after = i + lower_run
                followed_by_styled = after < n and graphemes[after].kind == "STYLED"
                if lower_run >= 2 and not followed_by_styled:
                    tail_word = "".join(graphemes[k].ascii_char for k in range(i, after))
                    if tail_word in INDO_STOPWORDS:
                        break

            buf_ascii.append(cur.ascii_char)
            buf_raw.append(cur.raw)
            if cur.kind == "STYLED":
                has_styled = True
            elif cur.kind == "PLAIN_LOWER":
                has_lower = True
            if cur.ascii_char.isalpha():
                has_alpha = True
            if cur.ascii_char.isdigit():
                has_digit = True
            i += 1

        text = "".join(buf_ascii)
        raw = "".join(buf_raw)
        is_digits = has_digit and not has_alpha
        is_upper_only = has_alpha and not has_lower and not has_styled
        chunks.append(
            Chunk(
                text=text,
                raw=raw,
                has_styled=has_styled,
                is_digits=is_digits,
                is_upper_only=is_upper_only,
                is_single_char=(len(text) == 1),
                start=start,
                end=i,
            )
        )

    def _gap_between(c1: Chunk, c2: Chunk) -> str:
        gap = graphemes[c1.end : c2.start]
        if not gap:
            return "ADJACENT"
        if len(gap) > 4:
            return "BREAK"
        kinds = {g.kind for g in gap}
        if kinds <= {"SPACE"}:
            return "SPACE" if len(gap) <= 2 else "BREAK"
        if kinds <= {"SPACE", "HYPHEN"}:
            return "HYPHEN"
        # Decorative separator (e.g. ░, ░░, ⭐) between single chars or brand parts
        if len(gap) <= 2 and all(g.kind in {"SEP", "SPACE", "HYPHEN"} for g in gap):
            # Only allow repeating shade/box/star/dot-like decorative chars, not punctuation like comma/period sentences
            raws = {g.raw for g in gap if g.kind == "SEP"}
            if not (raws & {",", "!", "?", ";", "(", ")", "[", "]", ":"}):
                return "DECO"
        return "BREAK"

    results: list[tuple[str, str]] = []
    consumed_ranges: list[tuple[int, int]] = []
    idx = 0
    m = len(chunks)

    while idx < m:
        c = chunks[idx]

        # Case A: Spaced or delimited single-character sequence:
        # Allow a 2-char start ONLY when styled (e.g. ░M𝑨 N 𝑼 𝑻88░), never plain stopwords like "di"/"on".
        can_start_spaced = c.is_single_char or (
            c.has_styled
            and len(c.text) == 2
            and idx + 2 < m
            and chunks[idx + 1].is_single_char
            and chunks[idx + 2].is_single_char
        )
        if can_start_spaced:
            j = idx
            group = [c]
            gap_types: list[str] = []
            while j + 1 < m:
                nxt = chunks[j + 1]
                gap = _gap_between(chunks[j], nxt)
                if gap in ("SPACE", "HYPHEN", "DECO", "ADJACENT") and (
                    nxt.is_single_char
                    or (nxt.is_digits and len(nxt.text) <= 4)
                    or (nxt.has_styled and len(nxt.text) <= 3)
                ):
                    if group[-1].is_digits and not nxt.is_digits and not nxt.has_styled:
                        break
                    trailing_digits = sum(len(x.text) for x in group if x.is_digits)
                    if trailing_digits >= 2 and nxt.is_digits and len(nxt.text) >= 2 and not nxt.has_styled and gap == "SPACE":
                        break
                    group.append(nxt)
                    gap_types.append(gap)
                    j += 1
                else:
                    break

            single_count = sum(1 for x in group if x.is_single_char)
            has_any_styled = any(x.has_styled for x in group)
            total_text = "".join(x.text for x in group)
            all_delimited = bool(gap_types) and all(gt in ("HYPHEN", "DECO") for gt in gap_types)
            is_styled_spaced = has_any_styled and len(group) >= 3 and len(total_text) >= 4
            is_plain_spaced = (
                not has_any_styled
                and single_count >= 5
                and len(total_text) >= 5
                and (
                    any(ch.isdigit() for ch in total_text)
                    or all(x.is_upper_only for x in group if not x.is_digits)
                    or all_delimited
                    or (len(total_text) >= 6 and any(total_text.endswith(sfx) for sfx in BRAND_SUFFIXES))
                )
            )
            if is_styled_spaced or is_plain_spaced:
                raw_span = "".join(g.raw for g in graphemes[group[0].start : group[-1].end])
                if not is_false_positive(total_text, from_styled=True):
                    results.append((total_text, raw_span))
                    consumed_ranges.append(
                        (graphemes[group[0].start].orig_start, graphemes[group[-1].end - 1].orig_end)
                    )
                idx = j + 1
                continue

        # Case B: Styled chunk (possibly merged with adjacent styled/digit/upper chunks)
        if c.has_styled:
            # Skip standalone styled Indonesian stopwords or generic terms (e.g. 𝗦𝗵𝑜ᒪᗩţ, 𝙢ekswin, 𝘣oong, sald𝙤),
            # and mark them consumed so plain-text extractors don't match their unstyled tail (e.g. 'ekswin').
            if (c.text in INDO_STOPWORDS or c.text in NON_BRAND_TERMS) and not any(ch.isdigit() for ch in c.text):
                consumed_ranges.append((graphemes[c.start].orig_start, graphemes[c.end - 1].orig_end))
                idx += 1
                continue

            j = idx
            group = [c]
            while j + 1 < m:
                nxt = chunks[j + 1]
                gap = _gap_between(chunks[j], nxt)
                if gap == "BREAK":
                    break
                cur_ends_digit = group[-1].text[-1].isdigit()
                # If current group ALREADY ends with digits (e.g. 𝘼𝙇𝙀𝙓𝙄𝙎17), stop before a
                # space-separated plain digit or non-styled word (e.g. "𝘼𝙇𝙀𝙓𝙄𝙎17 5 ?").
                if cur_ends_digit and not nxt.has_styled:
                    if gap != "ADJACENT":
                        break
                # Stop before a styled stopword separated by space (e.g. "𝗦𝗚𝗜𝟴𝟴 𝗯𝗶𝗸𝗶𝗻")
                if gap == "SPACE" and nxt.text in INDO_STOPWORDS and not nxt.is_digits:
                    break
                if nxt.has_styled and gap in ("ADJACENT", "SPACE", "HYPHEN", "DECO"):
                    # Don't merge two separate styled brands both containing digits (e.g. 𝗠𝗮𝗻𝘂𝘁𝟴𝟴 𝗠𝗮𝗻𝘂𝘁𝟴𝟴)
                    if cur_ends_digit and any(ch.isdigit() for ch in nxt.text) and any(ch.isalpha() for ch in nxt.text):
                        break
                    group.append(nxt)
                    j += 1
                elif nxt.is_digits and len(nxt.text) <= 4 and gap in ("ADJACENT", "SPACE", "HYPHEN", "DECO"):
                    group.append(nxt)
                    j += 1
                elif nxt.is_upper_only and len(nxt.text) <= 4 and gap in ("ADJACENT", "HYPHEN"):
                    group.append(nxt)
                    j += 1
                else:
                    break

            total_text = "".join(x.text for x in group)
            raw_span = "".join(g.raw for g in graphemes[group[0].start : group[-1].end])
            if not is_false_positive(total_text, from_styled=True):
                results.append((total_text, raw_span))
                consumed_ranges.append(
                    (graphemes[group[0].start].orig_start, graphemes[group[-1].end - 1].orig_end)
                )
            idx = j + 1
            continue

        idx += 1

    return results, consumed_ranges


def _mask_ranges(text: str, ranges: list[tuple[int, int]]) -> str:
    """Replace consumed character ranges with spaces so plain extractors don't re-match substrings."""
    if not ranges:
        return text
    chars = list(text)
    n = len(chars)
    for start, end in ranges:
        for k in range(max(0, start), min(n, end)):
            chars[k] = " "
    return "".join(chars)


def _extract_spelled_numbers(text: str) -> list[tuple[str, str]]:
    """Extract Indonesian spelled-out brand+number phrases like 'pu lau tujuh tujuh tujuh' -> 'pulau777'."""
    norm_text = "".join(g.ascii_char if g.ascii_char else " " for g in to_graphemes(text))
    raw_tokens = re.findall(r"[a-z]+", norm_text)
    tokens: list[str] = []
    digit_word_re = re.compile(
        r"^(?:" + "|".join(sorted(INDO_DIGIT_WORDS.keys(), key=len, reverse=True)) + r"){2,4}$"
    )
    single_digit_word_re = re.compile(
        "|".join(sorted(INDO_DIGIT_WORDS.keys(), key=len, reverse=True))
    )
    for tok in raw_tokens:
        if tok not in INDO_DIGIT_WORDS and tok not in INDO_TEEN_WORDS and digit_word_re.match(tok):
            tokens.extend(single_digit_word_re.findall(tok))
        else:
            tokens.append(tok)
    n = len(tokens)
    results: list[tuple[str, str]] = []
    i = 0
    while i < n:
        digits: list[str] = []
        j = i
        while j < n:
            tok = tokens[j]
            if tok in INDO_DIGIT_WORDS:
                if j + 1 < n and tokens[j + 1] == "belas":
                    digits.append("1" + INDO_DIGIT_WORDS[tok])
                    j += 2
                    continue
                digits.append(INDO_DIGIT_WORDS[tok])
                j += 1
            elif tok in INDO_TEEN_WORDS:
                digits.append(INDO_TEEN_WORDS[tok])
                j += 1
            else:
                break

        num_str = "".join(digits)
        if len(num_str) >= 2 and i > 0:
            # Look back up to 3 short tokens for split-syllable stems (e.g. "ga ru da", "pu lau")
            stem_tokens: list[str] = []
            k = i - 1
            while k >= max(0, i - 3):
                prev = tokens[k]
                # Allow 2-letter syllable "ga" in "ga ru da" if we already collected a split syllable ("ru", "da")
                if prev in INDO_STOPWORDS:
                    if prev == "ga" and stem_tokens and stem_tokens[0] in ("ru", "ruda"):
                        stem_tokens.insert(0, prev)
                        k -= 1
                        continue
                    break
                # Don't chain a long unrelated word before an already-complete stem
                if stem_tokens and len(prev) > 4:
                    break
                stem_tokens.insert(0, prev)
                k -= 1
            if stem_tokens:
                stem = "".join(stem_tokens)
                cand = f"{stem}{num_str}"
                raw = " ".join(stem_tokens + tokens[i:j])
                if not is_false_positive(cand, from_styled=False):
                    results.append((cand, raw))
            i = j
            continue
        i += 1
    return results


def _extract_plain_patterns(text: str) -> list[tuple[str, str]]:
    """Extract plain ASCII alphanumeric brands, separator-split brands, and gambling-affix brands."""
    results: list[tuple[str, str]] = []

    # 1. Split-digit brands like PULAU.7.7.7 or pul au 7 7 7
    for m in re.finditer(r"(?<![A-Za-z0-9])([A-Za-z]{2,12})(?:[\s.]+([A-Za-z]{2,6}))?[\s.]+(\d(?:[\s.]+\d){1,3})(?![A-Za-z0-9])", text):
        w1, w2, dpart = m.group(1), m.group(2) or "", m.group(3)
        if w1.lower() in INDO_STOPWORDS:
            if w2 and w2.lower() not in INDO_STOPWORDS:
                w1, w2 = w2, ""
            else:
                continue
        elif w2 and w2.lower() in INDO_STOPWORDS:
            continue
        digits = re.sub(r"\D", "", dpart)
        if digits in TYPICAL_JUDOL_NUMS:
            cand = f"{w1.lower()}{w2.lower()}{digits}"
            if not is_false_positive(cand, from_styled=False):
                results.append((cand, m.group(0).strip()))

    # 2. Alphanumeric & separator-split brands: alexis17, ALEXIS-17, alexis'17, ALEXIS⭐17, pawpaw4d
    for m in PLAIN_ALNUM_RE.finditer(text):
        letters, digits, tail = m.group(1), m.group(2), m.group(3) or ""
        raw = m.group(0)
        low_letters = letters.lower()
        sep_slice = raw[len(letters) : len(raw) - len(digits) - len(tail)]
        has_space_only = bool(sep_slice) and sep_slice.strip() == ""
        if has_space_only:
            if low_letters in INDO_STOPWORDS or (digits + tail.lower()) not in TYPICAL_JUDOL_NUMS:
                continue
        full_low = f"{low_letters}{digits}{tail.lower()}"
        if full_low in NON_BRAND_TERMS:
            continue
        if tail:
            if not (digits == "4" and tail.lower() == "d"):
                continue
        cand = f"{low_letters}{digits}{tail.lower()}"
        if not is_false_positive(cand, from_styled=False):
            results.append((cand, raw.strip()))

    # 3. Plain-text gambling-affix non-digit brand compounds (e.g. pulauwin, garudahoki, ahmadtoto)
    for m in re.finditer(r"(?<![A-Za-z0-9])([A-Za-z]{6,24})(?![A-Za-z0-9])", text):
        raw = m.group(1)
        low = raw.lower()
        if low in NON_BRAND_TERMS or low in INDO_STOPWORDS:
            continue
        for sfx in BRAND_SUFFIXES:
            if low.endswith(sfx) and len(low) - len(sfx) >= 3:
                prefix = low[: -len(sfx)]
                if prefix not in GENERIC_AFFIX_PREFIXES:
                    if not is_false_positive(low, from_styled=False):
                        results.append((low, raw))
                break

    return results


def extract_pass1(komentar: str, komentar_clean: str = "") -> list[tuple[str, str]]:
    """Run Pass 1 extractors on a single comment and return (normalized, raw) pairs."""
    pre = preprocess_text(komentar or "")
    graphemes = to_graphemes(pre)

    found: list[tuple[str, str]] = []
    seen: set[str] = set()

    def _add(items: list[tuple[str, str]]) -> None:
        for norm, raw in items:
            if norm not in seen:
                seen.add(norm)
                found.append((norm, raw))

    # 1a. Styled / obfuscated / spaced / delimited spans on raw komentar
    styled_hits, consumed = _extract_styled_and_delimited_spans(graphemes)
    _add(styled_hits)

    # Mask consumed spans so plain extractors don't re-extract partial substrings
    masked = _mask_ranges(pre, consumed)

    # 1b. Spelled-out Indonesian numbers (run on pre so e.g. 'M𝗮𝘯𝐝𝗮𝑙𝗶𝒌𝐚-tujuhtujuh' works)
    _add(_extract_spelled_numbers(pre))
    if komentar_clean and not found:
        _add(_extract_spelled_numbers(preprocess_text(komentar_clean)))

    # 1c. Plain alphanumeric & affix patterns on remaining unmasked text
    _add(_extract_plain_patterns(masked))

    return found


def _deleet(s: str) -> str:
    return s.translate(str.maketrans({"4": "a", "1": "i", "0": "o", "3": "e", "5": "s"}))


def _canonicalize_with_vocab(cand: str, counts: Counter[str], vocab: list[str]) -> str:
    """Canonicalize glued prefixes/suffixes, leetspeak, and I<->l lookalikes using corpus counts."""
    cand_cnt = counts.get(cand, 0)

    # 1. Leetspeak unification (e.g. pul4uw1n / pul4uwin -> pulauwin)
    deleeted = _deleet(cand)
    if deleeted != cand and counts.get(deleeted, 0) > cand_cnt:
        return deleeted

    # 2. Capital-I vs lowercase-l lookalike (e.g. puiau777 -> pulau777)
    if "i" in cand:
        for idx, ch in enumerate(cand):
            if ch == "i":
                alt = cand[:idx] + "l" + cand[idx + 1 :]
                if counts.get(alt, 0) > cand_cnt:
                    return alt

    # 3. Prefix/suffix ungluing (e.g. dialexis17 -> alexis17, dipulau77 -> pulau77,
    #    sibukweton88 -> weton88, dora77menawarkan -> dora77).
    for brand in vocab:
        if len(brand) < 5 or brand == cand:
            continue
        if counts.get(brand, 0) <= cand_cnt:
            continue
        if cand.endswith(brand):
            prefix = cand[: -len(brand)]
            if prefix in GLUE_PREFIXES:
                return brand
        if cand.startswith(brand):
            suffix = cand[len(brand) :]
            if suffix in INDO_STOPWORDS or (suffix.isalpha() and len(suffix) >= 3):
                return brand

    # 4. Also strip leading `di`/`ke`/`si` even when stem wasn't seen standalone (e.g. dipulau77 -> pulau77)
    for pfx in ("di", "ke"):
        if cand.startswith(pfx) and len(cand) - len(pfx) >= 6:
            rest = cand[len(pfx) :]
            if any(ch.isdigit() for ch in rest) and not is_false_positive(rest, from_styled=False):
                # Only strip if rest starts with a known brand prefix (e.g. pulau77 vs pulau777)
                if any(b.startswith(rest[:5]) for b in vocab):
                    return rest

    return cand


def _build_split_brand_regex(brand: str) -> re.Pattern[str]:
    """Build a regex that matches a brand even when split with spaces/hyphens (e.g. GA RU DA HO KI)."""
    # Allow optional spaces or hyphens between letters, bounded so it won't match inside unrelated words
    # (allow glue prefixes like di/si/maen/bener/dari right before it, e.g. maenGaruda-hoki).
    body = r"[\s\-'.]*".join(re.escape(ch) for ch in brand)
    return re.compile(r"(?<![a-z0-9])(?:(?:di|si|ke|maen|main|dari|bener)[\s\-]*)?(" + body + r")(?![a-z0-9])", re.IGNORECASE)


def process_rows(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], dict[str, int], dict[str, list[str]]]:
    """Filter label=1 rows and run the two-pass extraction pipeline.

    Returns:
      - cleaned_rows: list of dicts with CLEANED_COLUMNS
      - site_counts: dict of site_name -> row frequency
      - raw_variants: dict of site_name -> sample raw surface forms (up to 5)
    """
    filtered = [r for r in rows if str(r.get("label", "")).strip() not in ("0", "0.0", "")]

    # --- Pass 1 ---
    pass1_per_row: list[list[tuple[str, str]]] = []
    pass1_counts: Counter[str] = Counter()
    styled_nondigit: Counter[str] = Counter()

    for r in filtered:
        kom = r.get("komentar", "") or ""
        clean = r.get("komentar_clean", "") or ""
        hits = extract_pass1(kom, clean)
        pass1_per_row.append(hits)
        for norm, raw in hits:
            pass1_counts[norm] += 1
            if norm.isalpha() and raw.lower() != norm:
                styled_nondigit[norm] += 1

    raw_vocab = sorted(
        (b for b, cnt in pass1_counts.items() if cnt >= 2 and len(b) >= 5),
        key=len,
        reverse=True,
    )

    # Canonicalize Pass-1 counts first so glued/fragment forms (dialexis17, dipulau777, mandali)
    # are NOT added to Pass-2 split_matchers!
    canon_counts: Counter[str] = Counter()
    for b, cnt in pass1_counts.items():
        canon = _canonicalize_with_vocab(b, pass1_counts, raw_vocab)
        canon_counts[canon] += cnt

    split_recovery_brands = sorted(
        {
            b
            for b, cnt in canon_counts.items()
            if len(b) >= 7
            and (
                cnt >= 2
                or styled_nondigit[b] >= 1
                or any(b.endswith(sfx) for sfx in ("hoki", "toto", "win", "slot", "bola", "bet"))
                or any(ch.isdigit() for ch in b)
            )
            and b not in NON_BRAND_TERMS
            and b not in INDO_STOPWORDS
            and not (
                b.isalpha()
                and any(other != b and other.startswith(b) and canon_counts[other] > cnt for other in canon_counts)
            )
        },
        key=len,
        reverse=True,
    )
    split_matchers = [(b, _build_split_brand_regex(b)) for b in split_recovery_brands]

    # --- Pass 2: corpus refinement ---
    cleaned_rows: list[dict[str, str]] = []
    site_counts: Counter[str] = Counter()
    raw_variants: dict[str, list[str]] = defaultdict(list)

    for r, hits in zip(filtered, pass1_per_row):
        kom = r.get("komentar", "") or ""
        clean = r.get("komentar_clean", "") or ""

        row_hits: list[tuple[str, str]] = []
        row_seen: set[str] = set()

        def _record(site: str, raw: str) -> None:
            if is_false_positive(site, from_styled=(site in canon_counts)):
                return
            if site not in row_seen:
                row_seen.add(site)
                row_hits.append((site, raw))

        for norm, raw in hits:
            canonical = _canonicalize_with_vocab(norm, pass1_counts, raw_vocab)
            _record(canonical, raw)

        # Recover plain-text & split-syllable mentions of confirmed corpus brands
        pre_kom = preprocess_text(kom)
        for brand, pat in split_matchers:
            if brand in row_seen:
                continue
            m = pat.search(pre_kom)
            if m:
                _record(brand, m.group(1).strip())

        # Drop strict-substring fragments within the same row (e.g. mandalika when mandalika77 is present,
        # lau777 when pulau777 is present, win138 when hauswin138 is present).
        all_names = [s for s, _ in row_hits]
        deduped_hits = [
            (s, raw)
            for s, raw in row_hits
            if not any(s != other and s in other for other in all_names)
        ]

        row_sites: list[str] = []
        for site, raw in deduped_hits:
            row_sites.append(site)
            site_counts[site] += 1
            if raw and raw not in raw_variants[site] and len(raw_variants[site]) < 5:
                raw_variants[site].append(raw)

        cleaned_rows.append(
            {
                "komentar": kom,
                "label": str(r.get("label", "")).strip(),
                "komentar_clean": clean,
                "extracted_sites": ";".join(row_sites),
            }
        )

    return cleaned_rows, dict(site_counts), dict(raw_variants)


def run_pipeline(
    input_path: Path,
    output_cleaned: Path,
    output_sites_csv: Path,
    output_sites_txt: Path,
) -> dict[str, int]:
    """Read input CSV, run cleaning/extraction, write all 3 outputs, return summary stats."""
    with input_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in KEEP_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"Input CSV is missing required columns: {missing}")
        all_rows = list(reader)

    cleaned_rows, site_counts, raw_variants = process_rows(all_rows)

    output_cleaned.parent.mkdir(parents=True, exist_ok=True)
    with output_cleaned.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(CLEANED_COLUMNS))
        writer.writeheader()
        writer.writerows(cleaned_rows)

    ranked_sites = sorted(site_counts.items(), key=lambda kv: (-kv[1], kv[0]))

    output_sites_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_sites_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(UNIQUE_COLUMNS))
        writer.writeheader()
        for site, cnt in ranked_sites:
            writer.writerow(
                {
                    "site_name": site,
                    "count": cnt,
                    "sample_raw_variants": " | ".join(raw_variants.get(site, [])),
                }
            )

    output_sites_txt.parent.mkdir(parents=True, exist_ok=True)
    with output_sites_txt.open("w", encoding="utf-8") as fh:
        for site, _ in ranked_sites:
            fh.write(f"{site}\n")

    matched_rows = sum(1 for r in cleaned_rows if r["extracted_sites"])
    return {
        "total_input_rows": len(all_rows),
        "kept_label1_rows": len(cleaned_rows),
        "dropped_label0_rows": len(all_rows) - len(cleaned_rows),
        "rows_with_sites": matched_rows,
        "rows_without_sites": len(cleaned_rows) - matched_rows,
        "unique_sites": len(ranked_sites),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Clean gambling comment CSV and extract normalized judol site names."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("datasets/data_komentar_dengan_prediksi - data_komentar_dengan_prediksi(2).csv"),
        help="Path to raw input CSV.",
    )
    parser.add_argument(
        "--output-cleaned",
        type=Path,
        default=Path("datasets/komentar_judol_cleaned.csv"),
        help="Path to cleaned per-row CSV (komentar, label, komentar_clean, extracted_sites).",
    )
    parser.add_argument(
        "--output-sites-csv",
        type=Path,
        default=Path("datasets/judol_sites_unique.csv"),
        help="Path to deduplicated unique sites CSV with counts and sample raw variants.",
    )
    parser.add_argument(
        "--output-sites-txt",
        type=Path,
        default=Path("datasets/judol_sites_unique.txt"),
        help="Path to deduplicated unique sites TXT (one normalized name per line).",
    )
    args = parser.parse_args(argv)

    stats = run_pipeline(
        input_path=args.input,
        output_cleaned=args.output_cleaned,
        output_sites_csv=args.output_sites_csv,
        output_sites_txt=args.output_sites_txt,
    )
    print("Pipeline complete:")
    for k, v in stats.items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
