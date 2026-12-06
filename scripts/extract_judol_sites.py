#!/usr/bin/env python3
"""Clean Indonesian gambling-comment datasets and extract normalized site names.

Reads a CSV with columns including `komentar`, `label`, and `komentar_clean`:
1. Drops every column except `komentar`, `label`, and `komentar_clean`.
2. Drops all rows with `label == 0` (retaining `label == 1` rows).
3. Extracts candidate gambling/judol site/brand names from each comment using a
   deterministic two-pass Unicode/homoglyph/pattern pipeline:
   - Pass 1 extracts styled/obfuscated Unicode spans (math, fullwidth,
     combining marks, Cyrillic/Greek/Canadian/Cherokee/Yi/small-cap/enclosed
     homoglyphs, spaced-out letters), Indonesian spelled-out numbers, plain
     alphanumeric brand+digit patterns (including hyphen/symbol separators),
     and gambling-affix brand compounds.
   - Pass 2 builds a corpus vocabulary of high-confidence brands from Pass 1
     to recover plain-text mentions of non-digit brands (e.g. `pulauwin`,
     `ahmadtoto`, `dewadora`) and unglue Indonesian prefixes/suffixes
     (e.g. `dialexis17` -> `alexis17`, `dora77menawarkan` -> `dora77`).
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
    "Λ": "a",
    "λ": "a",
    "Α": "a",
    "α": "a",
    "ά": "a",
    "Ά": "a",
    "Β": "b",
    "β": "b",
    "Ε": "e",
    "ε": "e",
    "έ": "e",
    "Ζ": "z",
    "Η": "h",
    "Ι": "i",
    "ι": "i",
    "Κ": "k",
    "κ": "k",
    "Μ": "m",
    "Ν": "n",
    "Ο": "o",
    "ο": "o",
    "ό": "o",
    "Ρ": "p",
    "ρ": "p",
    "Τ": "t",
    "τ": "t",
    "Υ": "u",
    "υ": "u",
    "Χ": "x",
    "χ": "x",
    "ω": "w",
    "Ω": "o",
    # Cyrillic
    "А": "a",
    "а": "a",
    "В": "b",
    "в": "b",
    "С": "c",
    "с": "c",
    "Е": "e",
    "е": "e",
    "Ё": "e",
    "ё": "e",
    "Н": "h",
    "н": "h",
    "І": "i",
    "і": "i",
    "Ј": "j",
    "ј": "j",
    "К": "k",
    "к": "k",
    "М": "m",
    "м": "m",
    "О": "o",
    "о": "o",
    "Р": "p",
    "р": "p",
    "Т": "t",
    "т": "t",
    "У": "y",
    "у": "y",
    "Х": "x",
    "х": "x",
    "Я": "r",
    "я": "r",
    "Ԝ": "w",
    "ԝ": "w",
    "Ѕ": "s",
    "ѕ": "s",
    "П": "n",
    "п": "n",
    "И": "n",
    "и": "n",
    "Ѵ": "v",
    "ѵ": "v",
    # Canadian Syllabics / Cherokee / Yi
    "ᗩ": "a",
    "ᗷ": "b",
    "ᗯ": "w",
    "ᑎ": "n",
    "ᒪ": "l",
    "ᑌ": "u",
    "ᑕ": "c",
    "ᗪ": "d",
    "ᗴ": "e",
    "ᖴ": "f",
    "ᘜ": "g",
    "ᕼ": "h",
    "ᓰ": "i",
    "ᒍ": "j",
    "ᘻ": "m",
    "ᗝ": "o",
    "ᑭ": "p",
    "ᖇ": "r",
    "ᔕ": "s",
    "ᐯ": "v",
    "᙭": "x",
    "ᖻ": "y",
    "ᘔ": "z",
    "Ꮤ": "w",
    "ꀤ": "i",
    # Latin small capitals & stroked/special Latin letters
    "ᴀ": "a",
    "ʙ": "b",
    "ᴄ": "c",
    "ᴅ": "d",
    "ᴇ": "e",
    "ꜰ": "f",
    "ɢ": "g",
    "ʜ": "h",
    "ɪ": "i",
    "ᴊ": "j",
    "ᴋ": "k",
    "ʟ": "l",
    "ᴍ": "m",
    "ɴ": "n",
    "ᴏ": "o",
    "ᴘ": "p",
    "ǫ": "q",
    "ʀ": "r",
    "ꜱ": "s",
    "ᴛ": "t",
    "ᴜ": "u",
    "ᴠ": "v",
    "ᴡ": "w",
    "ʏ": "y",
    "ᴢ": "z",
    "Ø": "o",
    "ø": "o",
    "Ł": "l",
    "ł": "l",
    "ⱥ": "a",
    "Ⱥ": "a",
    "Đ": "d",
    "đ": "d",
    "ı": "i",
    "ƒ": "f",
    "ß": "b",
    "ℓ": "l",
}

# Enclosed / circled / squared / dingbat digits & letters.
def _build_enclosed_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    # Negative Squared Latin Capital Letters A-Z (U+1F170..U+1F189)
    for i in range(26):
        ch = chr(ord("a") + i)
        mapping[chr(0x1F170 + i)] = ch  # 🅰..🆉
        mapping[chr(0x1F150 + i)] = ch  # 🅐..🅩 Negative Circled
        mapping[chr(0x1F130 + i)] = ch  # 🄰..🅉 Squared
        mapping[chr(0x1F1E6 + i)] = ch  # 🇦..🇿 Regional Indicator
        mapping[chr(0x24B6 + i)] = ch  # Ⓐ..Ⓩ Circled Capital
        mapping[chr(0x24D0 + i)] = ch  # ⓐ..ⓩ Circled Small
    # Dingbat / Circled digits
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

# Common Indonesian words that precede spelled-out brands and should NOT be merged
# into the brand stem (e.g., "cuan pu lau tujuh tujuh tujuh" -> stem "pulau", not "cuanpulau").
INDO_STOPWORDS = frozenset(
    {
        "ada", "adalah", "agak", "agar", "aja", "akan", "akhir", "akhirnya",
        "aku", "alhamdulillah", "allah", "aman", "amin", "anak", "aneh",
        "angan", "apa", "apalagi", "arah", "arahnya", "asik", "asli", "atau",
        "awal", "ayo", "baca", "bagi", "bagian", "bagus", "bahas", "bahkan",
        "baik", "bakal", "bang", "banget", "bangga", "bangkit", "bangun",
        "banyak", "bareng", "baru", "bawa", "bayangin", "beda", "bedanya",
        "begini", "begitu", "belajar", "beli", "belum", "benar", "bener",
        "beneran", "berani", "berasa", "berbagai", "berbeda", "berfaedah",
        "berhenti", "berhasil", "beri", "berikan", "berkat", "bermain",
        "bermodal", "besar", "besok", "betul", "bgt", "biar", "biasa", "bikin",
        "bilang", "bingung", "bisa", "blm", "bosen", "bos", "bosku", "bosqu",
        "bro", "buat", "buka", "bukan", "bukti", "buktinya", "bulan", "buru",
        "buset", "busett", "byk", "cara", "cari", "cek", "cepat", "cepet",
        "cerah", "cerahh", "cerita", "coba", "cobain", "cuan", "cukup", "cuma",
        "cuman", "dah", "dalam", "dan", "dapat", "dapet", "dari", "daring",
        "deh", "dekat", "dengan", "depo", "deposit", "dgn", "di", "dia",
        "dibiayai", "dikasih", "dikasi", "dimana", "dini", "diri", "disini",
        "doang", "doaku", "dong", "dpt", "duit", "dulu", "dunia", "eh",
        "emang", "enak", "enggak", "entar", "fix", "ga", "gacor", "gachor",
        "gagal", "gak", "gampang", "gas", "gaskeun", "gede", "gg", "gila",
        "gimana", "gini", "gitu", "gk", "goals", "gratis", "gua", "gue", "gw",
        "habis", "hadiah", "hadiahnya", "haha", "hahaha", "hahahah", "hakiki",
        "hanya", "hari", "harus", "hasil", "hasilnya", "hati", "hebat",
        "hiburan", "hidup", "hp", "iklan", "ikut", "ikutan", "impian", "indo",
        "info", "ingat", "ingin", "ini", "iseng", "isinya", "itu", "iya",
        "iyeu", "jadi", "jajan", "jalan", "jam", "jangan", "jarang", "jauh",
        "jelas", "jepe", "jepeee", "jg", "jga", "jika", "jp", "juga", "jujur",
        "juta", "ka", "kaget", "kagak", "kak", "kakak", "kalau", "kali",
        "kalian", "kalih", "kalo", "kamu", "kan", "kapan", "karena", "karna",
        "kasih", "kata", "katanya", "kaya", "kayak", "kayaknya", "ke",
        "kebanggaan", "kecil", "kejadian", "kelewat", "keliatan", "keluar",
        "kemarin", "kembali", "kemenangan", "kenal", "kenapa", "kenceng",
        "keren", "kerja", "kesempatan", "ketagihan", "keterlibatan", "ketemu",
        "ketinggalan", "kira", "kirain", "kita", "kl", "klo", "ko", "kok",
        "komentar", "kopi", "krn", "ku", "kurang", "lg", "lagi", "lah", "lain",
        "lama", "lancar", "langsung", "laris", "lebih", "lengkap", "lewat",
        "lihat", "link", "lo", "loh", "lu", "luar", "lucu", "lumayan", "lupa",
        "maen", "main", "mainnya", "makanya", "makasi", "makasih", "makin",
        "makswin", "malah", "malam", "malu", "mana", "mantap", "mantul",
        "mari", "mas", "masa", "masalah", "masih", "masuk", "mau", "maxwin",
        "mekswin", "meledak", "melulu", "memang", "memberikan", "menang",
        "menawarkan", "mending", "menggiurkan", "menit", "menyenangkan",
        "merasa", "mereka", "meuni", "mikir", "mimpi", "minta", "miracle",
        "modal", "mohon", "motor", "mu", "mudah", "mungkin", "mulu", "mulai",
        "nabung", "nagih", "naik", "nama", "nanti", "ngadain", "ngasih",
        "ngeh", "ngeslt", "nggak", "ngopi", "ngomong", "ngomongin", "nih",
        "nilai", "nilainya", "nonton", "nya", "nyaman", "nyantai", "nyari",
        "nyata", "nyesel", "oleh", "om", "orang", "padahal", "pagi", "paham",
        "pakai", "pake", "paling", "panggil", "panik", "pantes", "parah",
        "pas", "pasti", "paten", "pelan", "pendekatan", "pengalaman", "pengen",
        "penting", "percaya", "pergi", "perlu", "pernah", "pertama", "pes",
        "pikir", "pilihan", "pilih", "pisan", "pola", "pokoknya", "prediksi",
        "promosi", "proses", "puas", "puji", "punya", "pusing", "ragu",
        "rame", "rasa", "rasanya", "rata", "receh", "rekomendasi", "rela",
        "resep", "review", "rezeki", "ribet", "ringan", "ribu", "sabar",
        "saja", "salah", "sama", "sampe", "sampai", "sana", "sangat", "santai",
        "satu", "saya", "sdh", "sebagai", "sekarang", "secepat", "sedang",
        "sedikit", "segede", "sehari", "sekeren", "selalu", "selamat", "semua",
        "semangat", "semoga", "senang", "sendiri", "senyum", "seperti",
        "sering", "serius", "seru", "sesuai", "setiap", "si", "siapa", "siap",
        "sibuk", "sih", "sini", "sis", "situs", "skrg", "slot", "soalnya",
        "sob", "sport", "suaranya", "sudah", "suka", "sukses", "sulit",
        "sultan", "sungguh", "supaya", "syukur", "tadi", "tahu", "tahun",
        "tak", "tanpa", "tantangan", "tapi", "tau", "teman", "temen", "tempat",
        "tempatnya", "tenang", "tentang", "tentu", "terbaik", "terbaru",
        "terima", "ternyata", "terpercaya", "terus", "tetap", "tiada", "tiap",
        "tiba", "tidak", "tidur", "tinggal", "to", "tongkrongan", "top", "tp",
        "tpi", "tuh", "tunggu", "turun", "tv", "uang", "uda", "udah", "udh",
        "untuk", "untung", "upgrade", "utk", "waktu", "walau", "wd", "wede",
        "wajib", "wujudin", "ya", "yah", "yakin", "yang", "yg", "youtube",
        "yuk",
    }
)

# Indonesian reduplication stems that commonly appear with trailing `2` (e.g. `benar2`, `apa2`).
INDO_REDUPLICATION_STEMS = INDO_STOPWORDS | frozenset(
    {
        "benda", "bintang", "bisa", "bln", "bocil", "buah", "bunga", "burung",
        "cari", "cewek", "cowok", "dikit", "duduk", "enak", "gampang", "gara",
        "gaya", "goyang", "hal", "harga", "hp", "ibu", "ide", "ilmu", "info",
        "isi", "jalan", "jam", "janji", "jari", "jauh", "jelas", "jenis",
        "kabar", "kaki", "kaleng", "kamar", "kawan", "kerja", "kisah", "kota",
        "kuat", "kumpul", "lagi", "lagu", "langkah", "lirik", "makan", "macem",
        "macam", "malam", "mas", "mata", "meja", "menit", "minta", "muda",
        "muka", "murah", "nama", "nasib", "negara", "nge", "ngobrol", "nonton",
        "nyanyi", "obat", "omong", "pagi", "pakaian", "panas", "patah", "pecah",
        "pelan", "penuh", "pergi", "pesan", "pesta", "pindah", "pintu", "pohon",
        "potong", "pulang", "putar", "ramai", "rapi", "ribu", "rumah", "saat",
        "sakit", "salah", "santai", "saran", "sayang", "sebentar", "sedih",
        "sehat", "sekarang", "sempat", "sendiri", "sengaja", "senyum", "sepi",
        "seram", "serba", "sesuai", "setengah", "siang", "sifat", "sisa",
        "soal", "sore", "suara", "sudut", "suka", "susah", "tahu", "takut",
        "tambah", "tanda", "tangan", "tanya", "tarik", "tau", "tebak", "tegang",
        "teman", "temen", "tempat", "tenang", "tengah", "terang", "terbang",
        "terima", "tertawa", "terus", "tetangga", "tiap", "tiba", "tidur",
        "tinggi", "toko", "tolong", "tonton", "tua", "tugas", "tukar", "tulis",
        "tumbuh", "tunggu", "turun", "tutup", "uang", "ubah", "ucap", "ujian",
        "ulang", "umur", "undang", "untung", "urusan", "usaha", "utama",
        "warna", "warga", "waktu", "wajah", "wajar",
    }
)

# Generic gambling / leetspeak / game-provider terms that are NOT website names.
NON_BRAND_TERMS = frozenset(
    {
        # Generic gambling slang & leetspeak
        "s1tus", "s1tu5", "sl0t", "sl07", "gac0r", "g4c0r", "g4cor", "jud0l",
        "j4ckp0t", "m4xw1n", "maxw1n", "b0nus", "w3d3", "d3po", "dep0",
        "maxwin", "makswin", "mekswin", "maxwinn", "gacor", "gachor", "gacoor",
        "jackpot", "slotgacor", "situsgacor", "situsresmi", "situsterpercaya",
        "slotonline", "judionline", "judol", "togelonline", "casinogacor",
        "bandargacor", "linkgacor", "linkresmi", "linkalternatif",
        "deposit", "withdraw", "bandar", "agen", "member", "bonus", "promo",
        "cashback", "rollingan", "turnover", "newmember", "garansi",
        "scatter", "freespin", "buyspin", "sensational", "bigwin", "megawin",
        "superwin", "epicwin", "grandjackpot", "minorjackpot", "majorjackpot",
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
        "tembakikan", "arcade", "crash",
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

# Quantity / currency / multiplier false-positive patterns.
FP_PATTERNS = (
    re.compile(r"^\d+(?:k|rb|ribu|jt|juta|m|b|x|persen|jam|menit|mnt|detik|dtk|hari|hr|bln|bulan|thn|tahun|org|orang|kali|putaran|spin|ronde|level|lvl)$"),
    re.compile(r"^x\d+$"),
    re.compile(r"^(?:19|20)\d{2}$"),
    re.compile(r"^(?:jp|wd|depo|no|ke|v|ver|part|ep|eps|ch|vol|tgl|jam|min|top|hp|ps|pc|tv)\d+$"),
    re.compile(r"^\d+[a-z]$"),  # e.g. 2x, 5k, 1m
    re.compile(r"^[a-z]\d+$"),  # single letter + digits (too noisy, e.g. x100, v2)
)

# Regex for plain-text alphanumeric brand+digit or brand-sep-digit.
# Note: explicitly stops before hyphenated plain-letter words (e.g. weton88-bikin -> weton88).
PLAIN_ALNUM_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z]{2,20})(?:\s*[-_*•·⭐⚡☯🔥]+\s*|\s+)?(\d{1,4})([A-Za-z]{1,2})?(?![A-Za-z0-9])"
)
# Tighter pattern when there is whitespace between letters and digits:
# require digits to be typical gambling numbers (e.g. 17, 33, 77, 88, 99, 123, 138, 168, 188, 303, 328, 365, 369, 4d, 777, 855, 888, 999)
# or preceded by uppercase/styled text.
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


@dataclass
class Grapheme:
    raw: str
    ascii_char: str  # normalized lowercase ascii a-z0-9, or "" if separator
    kind: str  # "STYLED", "PLAIN_UPPER", "PLAIN_LOWER", "PLAIN_DIGIT", "SPACE", "HYPHEN", "SEP"


def _strip_combining(text: str) -> str:
    return "".join(c for c in text if not unicodedata.category(c).startswith("M"))


def _classify_grapheme(base: str, marks: str) -> Grapheme:
    raw = base + marks
    if base in INVISIBLE_CHARS:
        return Grapheme(raw, "", "INVISIBLE")
    if base.isspace():
        return Grapheme(raw, "", "SPACE")

    # 1. Enclosed / squared / circled / dingbat symbols
    if base in ENCLOSED_MAP:
        return Grapheme(raw, ENCLOSED_MAP[base], "STYLED")

    # 2. Explicit homoglyph map (Greek, Cyrillic, Canadian, Cherokee, Yi, small caps, stroked Latin)
    if base in HOMOGLYPH_MAP:
        return Grapheme(raw, HOMOGLYPH_MAP[base], "STYLED")

    # 3. Plain ASCII letters & digits
    if base.isascii() and base.isalnum():
        low = base.lower()
        if marks:
            # Plain ASCII letter decorated with combining marks (e.g. p͟͟, p͓̽, p͎)
            return Grapheme(raw, low, "STYLED")
        if base.isdigit():
            return Grapheme(raw, low, "PLAIN_DIGIT")
        if base.isupper():
            return Grapheme(raw, low, "PLAIN_UPPER")
        return Grapheme(raw, low, "PLAIN_LOWER")

    # 4. NFKC normalization for Mathematical Alphanumeric, Fullwidth, superscripts, etc.
    nfkc = unicodedata.normalize("NFKC", base)
    nfkc_stripped = _strip_combining(unicodedata.normalize("NFD", nfkc))
    if len(nfkc_stripped) == 1 and nfkc_stripped.isascii() and nfkc_stripped.isalnum():
        return Grapheme(raw, nfkc_stripped.lower(), "STYLED")

    # 5. Latin letters with diacritics (e.g. ü, Ã, ţ, ū, ų) via NFD base
    nfd_base = _strip_combining(unicodedata.normalize("NFD", base))
    if len(nfd_base) == 1 and nfd_base.isascii() and nfd_base.isalnum():
        return Grapheme(raw, nfd_base.lower(), "STYLED")

    # 6. Connectors (hyphen, underscore, dot, middle dot)
    if base in ("-", "_", "·", "⋅", "•", "–", "—"):
        return Grapheme(raw, "", "HYPHEN")

    return Grapheme(raw, "", "SEP")


def to_graphemes(text: str) -> list[Grapheme]:
    """Split raw text into classified grapheme clusters, stripping invisibles."""
    clusters: list[tuple[str, str]] = []
    for ch in text:
        if ch in INVISIBLE_CHARS:
            continue
        cat = unicodedata.category(ch)
        if cat.startswith("M"):
            if clusters and not clusters[-1][0].isspace():
                b, m = clusters[-1]
                clusters[-1] = (b, m + ch)
            # Standalone combining mark after space/start is ignored
            continue
        clusters.append((ch, ""))
    return [_classify_grapheme(b, m) for b, m in clusters]


def normalize_site_name(raw: str) -> str:
    """Convert any candidate string into pure lowercase ASCII domain label (a-z0-9)."""
    gs = to_graphemes(raw)
    return "".join(g.ascii_char for g in gs if g.ascii_char)


def is_false_positive(name: str, *, from_styled: bool = False) -> bool:
    """Return True if a normalized candidate is not a plausible gambling site name."""
    if not name or not (4 <= len(name) <= 30):
        return True
    if not name.isascii() or not name.isalnum():
        return True
    # Must contain at least 2 letters
    letter_count = sum(c.isalpha() for c in name)
    if letter_count < 2:
        return True
    if name in NON_BRAND_TERMS or name in INDO_STOPWORDS:
        return True
    for pat in FP_PATTERNS:
        if pat.match(name):
            return True
    # Indonesian reduplication with trailing '2': e.g. benar2, apa2, sering2
    if name.endswith("2") and name[:-1].isalpha():
        stem = name[:-1]
        if stem in INDO_REDUPLICATION_STEMS or len(stem) <= 3:
            return True
    # Purely alphabetic non-styled tokens must look like a brand (handled by caller too)
    if name.isalpha() and not from_styled:
        if len(name) < 6:
            return True
    # Digits-first tokens (like 2024slot or 100ribu) are rarely brand names unless styled
    if name[0].isdigit() and not from_styled:
        # Allow well-known patterns like 88slot, 777slot, 303bet if suffix is a brand suffix
        if not any(name.endswith(sfx) for sfx in BRAND_SUFFIXES):
            return True
    return False


def _extract_styled_spans(graphemes: list[Grapheme]) -> list[tuple[str, str]]:
    """Extract candidate site names from Unicode-styled / obfuscated runs.

    Respects style boundaries so `makasi𝐏 𝐋 𝐔 𝐓 𝐎 𝟖 𝟖` yields `pluto88` and
    `𝐷 𝐎 𝑅 а 𝟽 𝟩menawarkan` yields `dora77`, while allowing mixed-style
    brands such as `𝘼𝙇𝙀𝙓𝙄𝙎17`, `p͟͟u͟͟l͟͟a͟͟u͟͟777`, `🅱️UK𝐼𝑇 ８8𝟴`, `ʙ𝘜KꀤT 888`,
    `D Е 𝙒 𝐀 𝘋 𝘖 𝘙 A`, and `λ l e x i s 1 7`.
    """
    n = len(graphemes)
    # Build atomic "word chunks" separated by SPACE/SEP/HYPHEN, but split on
    # PLAIN_LOWER <-> STYLED transitions when the PLAIN_LOWER side is >= 2 chars.
    @dataclass
    class Chunk:
        text: str
        raw: str
        has_styled: bool
        is_digits: bool
        is_upper_only: bool
        is_single_char: bool
        start: int
        end: int  # exclusive

    def _next_non_alnum_len(idx: int, want_kind: str) -> int:
        j = idx
        while j < n and graphemes[j].kind == want_kind:
            j += 1
        return j - idx

    chunks: list[Chunk] = []
    i = 0
    while i < n:
        g = graphemes[i]
        if not g.ascii_char:
            i += 1
            continue

        # Collect a contiguous alphanumeric run, breaking at natural style boundaries
        # between multi-char plain lowercase words and styled spans.
        start = i
        buf_ascii: list[str] = []
        buf_raw: list[str] = []
        has_styled = False
        has_lower = False
        has_alpha = False
        has_digit = False

        while i < n and graphemes[i].ascii_char:
            cur = graphemes[i]
            # Check transition from multi-char plain lowercase word -> STYLED (e.g. makasi𝐏)
            if cur.kind == "STYLED" and buf_ascii and not has_styled and has_lower and len(buf_ascii) >= 2:
                break
            # Check transition from STYLED (or STYLED+digits) -> multi-char plain lowercase word
            # (e.g. 𝟽𝟩menawarkan, 𝐒𝐆𝐈𝟖𝟖bikin, 𝐏𝐋𝐔𝐓𝐎𝟖𝟖mantap)
            if cur.kind == "PLAIN_LOWER" and has_styled:
                lower_run = _next_non_alnum_len(i, "PLAIN_LOWER")
                # Look ahead: is this lowercase run followed by more STYLED chars? (e.g. 𝘿o𝙍𝘼)
                after = i + lower_run
                followed_by_styled = after < n and graphemes[after].kind == "STYLED"
                if lower_run >= 2 and not followed_by_styled:
                    break
                # Even a single lowercase char after digits+styled is usually a separate word
                if has_digit and lower_run >= 1 and not followed_by_styled:
                    # unless it's 'd' for 4d (like pawpaw4d)
                    if not (lower_run == 1 and cur.ascii_char == "d" and buf_ascii and buf_ascii[-1] == "4"):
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
        """Return 'SPACE', 'HYPHEN', or 'BREAK' for gap between adjacent chunks."""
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
        # Allow a single decorative emoji/symbol inside a brand like ALEXIS⭐17
        if len(gap) <= 2 and all(g.kind in {"SEP", "SPACE", "HYPHEN"} for g in gap):
            return "DECO"
        return "BREAK"

    results: list[tuple[str, str]] = []
    idx = 0
    m = len(chunks)
    while idx < m:
        c = chunks[idx]

        # Case A: Spaced single-character sequence (e.g. "𝐏 𝐋 𝐔 𝐓 𝐎 𝟖 𝟖", "D Е 𝙒 𝐀 𝘋 𝘖 𝘙 A",
        # "λ l e x i s 1 7", "A L E X I S 1 7", "𝘿 о r 𝘈 𝟩 7")
        if c.is_single_char:
            j = idx
            group = [c]
            while j + 1 < m:
                nxt = chunks[j + 1]
                gap = _gap_between(chunks[j], nxt)
                if gap in ("SPACE", "HYPHEN", "ADJACENT") and (
                    nxt.is_single_char
                    or (nxt.is_digits and len(nxt.text) <= 4)
                    or (nxt.has_styled and len(nxt.text) <= 3)
                ):
                    group.append(nxt)
                    j += 1
                else:
                    break
            has_any_styled = any(x.has_styled for x in group)
            total_text = "".join(x.text for x in group)
            # Accept if styled with >= 3 chunks OR plain single-char spaced with >= 5 chars
            if (has_any_styled and len(group) >= 3 and len(total_text) >= 4) or (
                not has_any_styled
                and len(group) >= 5
                and all(x.is_single_char for x in group[:4])
                and (any(ch.isdigit() for ch in total_text) or all(x.is_upper_only for x in group if not x.is_digits))
            ):
                raw_span = "".join(g.raw for g in graphemes[group[0].start : group[-1].end])
                if not is_false_positive(total_text, from_styled=True):
                    results.append((total_text, raw_span))
                idx = j + 1
                continue

        # Case B: Styled chunk (possibly merged with immediately adjacent styled/digit/upper chunks)
        if c.has_styled:
            j = idx
            group = [c]
            while j + 1 < m:
                nxt = chunks[j + 1]
                gap = _gap_between(chunks[j], nxt)
                if gap == "BREAK":
                    break
                # Stop merging if current group already ends in digits and next is plain non-digit word
                cur_ends_digit = group[-1].text[-1].isdigit()
                if cur_ends_digit and not nxt.has_styled and not nxt.is_digits:
                    break
                if nxt.has_styled and gap in ("ADJACENT", "SPACE", "HYPHEN", "DECO"):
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
            # Filter out full styled sentences (multiple Indonesian stopwords joined)
            if len(group) >= 2 and all(x.text in INDO_STOPWORDS for x in group):
                idx = j + 1
                continue
            # If styled chunk is actually a multi-word styled phrase without digits, check if each piece is a stopword
            if not is_false_positive(total_text, from_styled=True):
                results.append((total_text, raw_span))
            idx = j + 1
            continue

        idx += 1

    return results


def _extract_spelled_numbers(text: str) -> list[tuple[str, str]]:
    """Extract Indonesian spelled-out brand+number phrases like 'pu lau tujuh tujuh tujuh' -> 'pulau777'."""
    tokens = re.findall(r"[A-Za-z]+", text.lower())
    n = len(tokens)
    results: list[tuple[str, str]] = []
    i = 0
    while i < n:
        # Look for a run of >= 2 digit words (e.g. tujuh tujuh tujuh, delapan delapan)
        # or a teen word (e.g. tujuhbelas, tujuh belas).
        digits: list[str] = []
        j = i
        while j < n:
            tok = tokens[j]
            if tok in INDO_DIGIT_WORDS:
                # Handle "<digit> belas" -> teen (e.g. "tujuh belas" -> "17")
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
        # Require at least 2 digits (e.g. 777, 88, 17) to avoid "satu", "dua" false positives
        if len(num_str) >= 2 and i > 0:
            # Look back 1-2 tokens for the brand stem (handling split syllables like "pu lau")
            stem_tokens: list[str] = []
            k = i - 1
            while k >= max(0, i - 2):
                prev = tokens[k]
                if prev in INDO_STOPWORDS:
                    # Exception: split syllable like "pu" + "lau" (2-3 letter fragments)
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
    # Pre-normalize invisible chars and combining marks only for plain scanning
    # (styled spans are already extracted separately with style boundaries).
    results: list[tuple[str, str]] = []

    # 1. Alphanumeric & separator-split brands: alexis17, ALEXIS-17, ALEXIS⭐17, pawpaw4d, mandalika-77-
    for m in PLAIN_ALNUM_RE.finditer(text):
        letters, digits, tail = m.group(1), m.group(2), m.group(3) or ""
        raw = m.group(0)
        low_letters = letters.lower()
        # Check if there was whitespace separating letters and digits (e.g. "main 2" vs "bukit 888")
        sep_slice = raw[len(letters) : len(raw) - len(digits) - len(tail)]
        has_space_only = bool(sep_slice) and sep_slice.strip() == ""
        if has_space_only:
            # Only join space-separated word + number if word isn't a stopword AND number is a typical judol number
            if low_letters in INDO_STOPWORDS or (digits + tail.lower()) not in TYPICAL_JUDOL_NUMS:
                continue
        # Reject whole token if it is a known leetspeak / non-brand word (e.g. gac0r, s1tus, sl0t)
        full_low = f"{low_letters}{digits}{tail.lower()}"
        if full_low in NON_BRAND_TERMS:
            continue
        # Only keep trailing letters if it's a known suffix like '4d' (e.g. pawpaw4d);
        # otherwise a glued letter tail after digits (e.g. gac0r, j4ckp0t) is leetspeak or noise.
        if tail:
            if not (digits == "4" and tail.lower() == "d"):
                continue
        cand = f"{low_letters}{digits}{tail.lower()}"
        if not is_false_positive(cand, from_styled=False):
            results.append((cand, raw.strip()))

    # 2. Plain-text gambling-affix non-digit brand compounds (e.g. pulauwin, ahmadtoto, dewabet)
    for m in re.finditer(r"(?<![A-Za-z0-9])([A-Za-z]{6,24})(?![A-Za-z0-9])", text):
        raw = m.group(1)
        low = raw.lower()
        if low in NON_BRAND_TERMS or low in INDO_STOPWORDS:
            continue
        for sfx in BRAND_SUFFIXES:
            if low.endswith(sfx) and len(low) - len(sfx) >= 3:
                prefix = low[: -len(sfx)]
                if prefix not in {"slot", "situs", "link", "agen", "bandar", "judi", "game", "main", "menang", "dapat", "dapet", "auto", "anti", "super", "mega", "big", "epic", "max", "maks", "meks"}:
                    if not is_false_positive(low, from_styled=False):
                        results.append((low, raw))
                break

    return results


def extract_pass1(komentar: str, komentar_clean: str = "") -> list[tuple[str, str]]:
    """Run Pass 1 extractors on a single comment and return (normalized, raw) pairs."""
    text = komentar or ""
    graphemes = to_graphemes(text)

    found: list[tuple[str, str]] = []
    seen: set[str] = set()

    def _add(items: list[tuple[str, str]]) -> None:
        for norm, raw in items:
            if norm not in seen:
                seen.add(norm)
                found.append((norm, raw))

    # 1a. Styled / obfuscated / spaced spans on raw komentar
    _add(_extract_styled_spans(graphemes))
    # 1b. Spelled-out Indonesian numbers on raw komentar (and clean fallback)
    _add(_extract_spelled_numbers(text))
    if komentar_clean:
        _add(_extract_spelled_numbers(komentar_clean))
    # 1c. Plain alphanumeric & affix patterns on raw komentar
    _add(_extract_plain_patterns(text))

    return found


def _unglue_with_vocab(cand: str, vocab: list[str]) -> str:
    """If a candidate is a confirmed brand glued with a prefix/suffix, return the canonical brand.

    Examples: `dialexis17` -> `alexis17`, `sibukweton88` -> `weton88`,
    `dora77menawarkan` -> `dora77`.
    """
    if cand in vocab:
        return cand
    # Prefer longest matching confirmed brand
    for brand in vocab:
        if len(brand) < 5 or brand == cand:
            continue
        if cand.endswith(brand):
            prefix = cand[: -len(brand)]
            if prefix in ("di", "ke", "se", "yg", "si", "dr", "ni") or prefix in INDO_STOPWORDS:
                return brand
        if cand.startswith(brand):
            suffix = cand[len(brand) :]
            if suffix in INDO_STOPWORDS or (suffix.isalpha() and len(suffix) >= 3 and brand[-1].isdigit()):
                return brand
    return cand


def process_rows(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], dict[str, int], dict[str, list[str]]]:
    """Filter label=1 rows and run the two-pass extraction pipeline.

    Returns:
      - cleaned_rows: list of dicts with CLEANED_COLUMNS
      - site_counts: Counter-like dict of site_name -> row frequency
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

    # Build confirmed vocabulary sorted by length descending for ungluing
    confirmed_brands = sorted(
        (b for b, cnt in pass1_counts.items() if cnt >= 2 and len(b) >= 5),
        key=len,
        reverse=True,
    )
    # Non-digit brands discovered via obfuscation or high-confidence affixes
    nondigit_vocab = sorted(
        {
            b
            for b, cnt in pass1_counts.items()
            if b.isalpha() and len(b) >= 6 and (cnt >= 2 or styled_nondigit[b] >= 1)
        },
        key=len,
        reverse=True,
    )
    nondigit_pattern = (
        re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(b) for b in nondigit_vocab) + r")(?![a-z0-9])")
        if nondigit_vocab
        else None
    )

    # --- Pass 2: corpus refinement (ungluing + plain-text non-digit brand recovery) ---
    cleaned_rows: list[dict[str, str]] = []
    site_counts: Counter[str] = Counter()
    raw_variants: dict[str, list[str]] = defaultdict(list)

    for r, hits in zip(filtered, pass1_per_row):
        kom = r.get("komentar", "") or ""
        clean = r.get("komentar_clean", "") or ""

        row_sites: list[str] = []
        row_seen: set[str] = set()

        def _record(site: str, raw: str) -> None:
            if is_false_positive(site, from_styled=(site in confirmed_brands)):
                return
            if site not in row_seen:
                row_seen.add(site)
                row_sites.append(site)
            if raw and raw not in raw_variants[site] and len(raw_variants[site]) < 5:
                raw_variants[site].append(raw)

        for norm, raw in hits:
            canonical = _unglue_with_vocab(norm, confirmed_brands)
            _record(canonical, raw)

        # Recover plain-text mentions of corpus-confirmed non-digit brands (e.g. PULAUWIN)
        if nondigit_pattern is not None:
            for m in nondigit_pattern.finditer(kom.lower()):
                b = m.group(1)
                _record(b, kom[m.start() : m.end()])

        for site in row_sites:
            site_counts[site] += 1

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
