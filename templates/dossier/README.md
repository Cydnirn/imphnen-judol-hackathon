# Template Dossier LaTeX — Hackathon 303

Template LaTeX siap pakai untuk menyusun dossier submission **Hackathon 303 — Berantas Web Ilegal di Indo** (IMPHNEN), mengacu pada `docs/contoh-submission.pdf` dan struktur **Lampiran D** pada `docs/handbook-hackathon-303.md`.

## 1. Mengisi Metadata Submission

Salin `templates/dossier/dossier.tex` ke direktori submission Anda (misalnya `submissions/SUB-000123/dossier.tex`), lalu ubah makro di blok **CUSTOMIZATION MACROS** pada bagian atas berkas:

```latex
\newcommand{\SubmissionID}{SUB-000123}
\newcommand{\TeamName}{Garuda Null}
\newcommand{\TeamMembers}{3 anggota}
\newcommand{\SeedDomain}{contoh-slot123.xyz}
\newcommand{\CategoryLabel}{Judi daring}
\newcommand{\FoundAt}{5 Desember 2026, 14:20 WIB}
\newcommand{\SubmittedAt}{5 Desember 2026, 15:02 WIB}
\newcommand{\SubmissionDate}{5 Desember 2026}
\newcommand{\ClusterLabel}{CL-00441 (12 domain terverifikasi)}
\newcommand{\DataClassification}{Publik (tidak ada data pribadi di luar nama pemilik rekening)}
\newcommand{\ContactEmail}{ketua@example.com}
```

> **Catatan keamanan (Gate G6):** Jangan pernah menaruh API key Netra, token, atau isi `.env` tim di makro metadata, teks dossier, ataupun metadata PDF.

## 2. Menyisipkan Screenshot

Gunakan makro `\screenshotbox{<path>}{<caption/judul>}{<metadata URL & waktu>}`:

- **Mode placeholder** (argumen pertama kosong atau berkas belum ada): menampilkan kotak berbingkai `[ SCREENSHOT PLACEHOLDER ]` lengkap dengan keterangan.
  ```latex
  \screenshotbox{}
    {Screenshot 01 \textbar\ halaman utama, viewport 1440x900, seluruh halaman}
    {URL: https://contoh-slot123.xyz/ \textbar\ diambil 5 Des 2026 14:21 WIB}
  ```
- **Mode gambar tersemat** (argumen pertama berisi path PNG/JPG yang valid): menampilkan gambar di dalam bingkai (otomatis diskalakan agar pas lebar halaman dan tinggi maksimal 8,2 cm) dengan caption dan metadata di bawahnya.
  ```latex
  \screenshotbox{evidence/shot-home.png}
    {Screenshot 01 \textbar\ halaman utama, viewport 1440x900}
    {URL: https://contoh-slot123.xyz/ \textbar\ diambil 5 Des 2026 14:21 WIB}
  ```

Pastikan setiap screenshot **tidak diedit** dan menampilkan **URL serta timestamp** sesuai Handbook §8 no. 1 & Lampiran C.

## 3. Kontrol Nomor Halaman (`evidence_page`)

Setiap angka `evidence_page` di `claims.json` dan di tabel halaman 1 **wajib merujuk pada nomor halaman fisik PDF** (Handbook §5.1, §9.1 no. 4). Template ini memakai `\clearpage` di awal setiap kelompok bukti:

| Halaman | Bagian |
|---|---|
| 1 | Sampul (metadata, ringkasan, tabel klaim, pernyataan integritas) |
| 2 | 1. Blok klaim terstruktur (`claims.json`) |
| 3 | 2. Bukti situs aktif saat diperiksa & 3. Elemen judi daring |
| 4 | 4. Klaster operator |
| 5 | 5. Instrumen pembayaran (halaman deposit publik) |
| 6 | 6. Jaringan iklan & pelacak, 7. Rantai pengalihan, 8. Klaim legal |
| 7 | 9. Pemeriksaan lebih dalam |
| 8 | 10. Laporan & tindakan, 11. Status efek, 12. Catatan penutup |

Jika sebuah bagian memanjang ke halaman berikutnya, cek ulang nomor halaman fisik PDF hasil kompilasi dan perbarui baik tabel halaman 1 maupun `claims.json`.

## 4. Kompilasi ke PDF

Jalankan `pdflatex` **2 kali** agar referensi `LastPage` pada footer (`Halaman N / M`) terselesaikan tanpa `??`:

```bash
pdflatex -interaction=nonstopmode -halt-on-error -output-directory=/tmp/dossier-out templates/dossier/dossier.tex
pdflatex -interaction=nonstopmode -halt-on-error -output-directory=/tmp/dossier-out templates/dossier/dossier.tex
```

Atau dengan `latexmk` (otomatis menjalankan pass yang dibutuhkan):

```bash
latexmk -pdf -interaction=nonstopmode -outdir=/tmp/dossier-out templates/dossier/dossier.tex
```

Salin berkas PDF akhir ke direktori submission Anda (misalnya `submissions/SUB-000123/dossier.pdf`).

## 5. Verifikasi Sebelum Submit (Gate G4)

Pastikan PDF memenuhi batas Handbook §5.2 (**≤25 MB**, **memiliki text layer**, **1 PDF**, tanpa `??`):

```bash
# 1. Cek jumlah halaman dan ukuran berkas (harus <= 26214400 bytes / 25 MB)
pdfinfo /tmp/dossier-out/dossier.pdf

# 2. Ekstrak text layer dan pastikan tidak ada "??" yang belum terselesaikan
pdftotext /tmp/dossier-out/dossier.pdf /tmp/dossier-out/dossier.txt
grep -n "??" /tmp/dossier-out/dossier.txt || echo "OK: tidak ada ??"

# 3. Pastikan setiap halaman memiliki teks (tidak kosong / bukan scan murni)
python3 -c '
text = open("/tmp/dossier-out/dossier.txt").read()
pages = [p.strip() for p in text.split("\x0c") if p.strip()]
print(f"Halaman berteks: {len(pages)}")
for i, p in enumerate(pages, 1):
    print(f"  Hal. {i}: {len(p)} karakter")
'
```
