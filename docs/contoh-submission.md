SUB-000123|contoh-slot123.xyz TimGarudaNull
|     |     |     | HACKATHON |         | 303     | | BERANTAS | WEB ILEGAL            | DI  | INDO |
| --- | --- | --- | --------- | ------- | ------- | ---------- | --------------------- | --- | ---- |
|     |     |     |           | IMPHNEN |         | | didukung | AMD dan Netra Runtime |     |      |
|     |     |     |           |         | Dossier |            | Temuan                |     |      |
contoh-slot123.xyz
| Submission  |        | ID  |     | SUB-000123         |            |                |     |     |     |
| ----------- | ------ | --- | --- | ------------------ | ---------- | -------------- | --- | --- | --- |
| Tim         |        |     |     | Garuda             | Null (3    | anggota)       |     |     |     |
| Seed domain |        |     |     | contoh-slot123.xyz |            |                |     |     |     |
| Kategori    |        |     |     | Judi daring        |            |                |     |     |     |
| Waktu       | temuan |     |     | 5 Desember         | 2026,      | 14:20 WIB      |     |     |     |
| Waktu       | submit |     |     | 5 Desember         | 2026,      | 15:02 WIB      |     |     |     |
| Klaster     |        |     |     | CL-00441           | (12 domain | terverifikasi) |     |     |     |
Klasifikasi data Publik (tidak ada data pribadi di luar nama pemilik rekening)
Ringkasan
Situscontoh-slot123.xyzadalahportaljudidaringberbahasaIndonesiayangmenjalankanpermainanslot,kasino,
dantogel. Halamanutamamemuatkatakuncipromosi,tabelRTPharian,dantombolDeposit/Withdraw. Halaman
deposit menampilkan rekening bank, e-wallet, QRIS, dan virtual account yang menandakan payment gateway yang
dipakai. Melalui hash favicon, ID pelacak Google Analytics/AdSense, dan SAN sertifikat, situs ini terhubung ke 11
domain lain yang diyakini dioperasikan entitas yang sama. Laporan abuse sudah dikirim ke registrar dan hosting
| pada 5       | Desember | 2026     | pukul 16:02 | WIB.      |              |                   |     |     |            |
| ------------ | -------- | -------- | ----------- | --------- | ------------ | ----------------- | --- | --- | ---------- |
| Klaim        | item     | dan poin |             |           |              |                   |     |     |            |
| item_code    |          |          | Dasar       | klaim     |              |                   |     |     | Poin Bukti |
| EVID_BASIC   |          |          | Domain      | aktif     | + screenshot | + ringkasan       |     |     | 1 Hal. 3   |
| LINK_ALT     |          |          | Halaman     | link      | alternatif   | (7 mirror)        |     |     | 2 Hal. 4   |
| KLASTER_SIG2 |          |          | Favicon     | + tracker |              | + SAN cocok       |     |     | 2 Hal. 5   |
| KLASTER_3    |          |          | 12 domain,  |           | 3 kelas      | sinyal independen |     |     | 3 Hal. 5   |
PAY_BANK Rekening BCA a/n PT Sinar Kemenangan Digital 4 Hal. 6
| PAY_QRIS     |     |     | NMID    | QRIS                    | terdaftar |                  |     |     | 4 Hal. 6 |
| ------------ | --- | --- | ------- | ----------------------- | --------- | ---------------- | --- | --- | -------- |
| PAY_VA       |     |     | Prefix  | VA 3901                 | (gateway  | teridentifikasi) |     |     | 4 Hal. 6 |
| ADS_NETWORK  |     |     | AdSense | ca-pub-4192837561029384 |           |                  |     |     | 3 Hal. 7 |
| ADS_REDIRECT |     |     | Rantai  | iklan                   | 3 hop     | terdokumentasi   |     |     | 3 Hal. 7 |
DEEP_ENV .env dapat dibaca (nama dan nilai dilampirkan) 3 Hal. 8
| ACT_TICKET |            |             | Tiket    | abuse  | HS-2291-XYZ |                   |                     |     | 3 Hal. 9 |
| ---------- | ---------- | ----------- | -------- | ------ | ----------- | ----------------- | ------------------- | --- | -------- |
|            |            |             |          |        |             |                   | Total klaim         |     | 32       |
|            |            |             |          |        |             | Setelah           | cap 20 poin/klaster |     | 20       |
| Total di   | atas batas | cap. Sesuai | Handbook | Bagian | 6,          | skor yang berlaku | adalah 20.          |     |          |
| Pernyataan |            | integritas  |          |        |             |                   |                     |     |          |
• Seluruh bukti diambil langsung dari situs apa adanya. Tidak ada temuan yang dipotong, diringkas tanpa jejak,
atau disembunyikan.
• Screenshot tidak diedit. Tidak ada elemen DOM yang dimodifikasi saat pengambilan gambar.
• Data pribadi yang dicantumkan hanya nama pemilik rekening yang memang terpampang publik di halaman
deposit.
• DeepSeek Uncensored (Netra) digunakan untuk klasifikasi kategori, ekstraksi field pembayaran, dan penyusunan
ringkasan. Semua klaim tetap diverifikasi manual terhadap respons HTTP mentah.
Hackathon303|IMPHNEN|IMPHNEN2026 Halaman1/??

SUB-000123|contoh-slot123.xyz TimGarudaNull
| 1. Blok klaim | terstruktur |     | (claims.json) |     |     |
| ------------- | ----------- | --- | ------------- | --- | --- |
Blok berikut disalin persis dari claims.json yang dikirim bersama dossier. Pipeline panitia membandingkan setiap
klaim dengan halaman bukti di dokumen ini dan dengan hasil pengambilan ulang oleh server panitia.
{
| "submission_id":  | "SUB-000123",                |     |                  |     |     |
| ----------------- | ---------------------------- | --- | ---------------- | --- | --- |
| "team": "Garuda   | Null",                       |     |                  |     |     |
| "seed_domain":    | "contoh-slot123.xyz",        |     |                  |     |     |
| "category_claim": | "judol",                     |     |                  |     |     |
| "found_at":       | "2026-12-05T14:20:00+07:00", |     |                  |     |     |
| "claims":         | [                            |     |                  |     |     |
| {"item_code":     | "EVID_BASIC",                |     | "evidence_page": |     | 3}, |
| {"item_code":     | "LINK_ALT",                  |     | "evidence_page": |     | 4}, |
| {"item_code":     | "KLASTER_SIG2",              |     | "evidence_page": |     | 5}, |
| {"item_code":     | "KLASTER_3",                 |     | "evidence_page": |     | 5}, |
| {"item_code":     | "PAY_BANK",                  |     | "evidence_page": |     | 6}, |
| {"item_code":     | "PAY_QRIS",                  |     | "evidence_page": |     | 6}, |
| {"item_code":     | "PAY_VA",                    |     | "evidence_page": |     | 6}, |
| {"item_code":     | "ADS_NETWORK",               |     | "evidence_page": |     | 7}, |
| {"item_code":     | "ADS_REDIRECT",              |     | "evidence_page": |     | 7}, |
| {"item_code":     | "DEEP_ENV",                  |     | "evidence_page": |     | 8}, |
| {"item_code":     | "ACT_TICKET",                |     | "evidence_page": |     | 9,  |
| "ref_id":         | "HS-2291-XYZ"}               |     |                  |     |     |
],
| "cluster_claim":     | [   |                    |     |                     |     |
| -------------------- | --- | ------------------ | --- | ------------------- | --- |
| "slot123-login.com", |     | "slot123-rtp.net", |     | "hoki123-slot.com", |     |
| "gacor88-slot.net",  |     | "slot123-apk.com"  |     |                     |     |
],
| "tools_used": | ["curl",                                  | "crt.sh", | "urlscan.io", |     | "Google Ad Library"], |
| ------------- | ----------------------------------------- | --------- | ------------- | --- | --------------------- |
| "ai_used":    | ["deepseek/deepseek-v4.1-flash:uncensored |           |               |     | via api.netra.sh"],   |
| "contact":    | "ketua@example.com"                       |           |               |     |                       |
}
Klaimklasterhanyaberisi5domainkarenaketerbatasanruangdokumen. Anggotaklasterlengkap(12domain)diverifikasiolehpanitia
| dari sinyal yang | sama. |     |     |     |     |
| ---------------- | ----- | --- | --- | --- | --- |
Hackathon303|IMPHNEN|IMPHNEN2026 Halaman2/??

SUB-000123|contoh-slot123.xyz TimGarudaNull
| 2. Bukti | situs aktif | saat diperiksa |     |     |     |     |
| -------- | ----------- | -------------- | --- | --- | --- | --- |
Pengambilan ulang dilakukan panitia secara mandiri; data berikut adalah hasil pengambilan tim pada waktu yang
tercatat.
| $ curl -sSI | https://contoh-slot123.xyz/ |     |     |     |     |     |
| ----------- | --------------------------- | --- | --- | --- | --- | --- |
HTTP/2 200
| date: Sat,    | 05 Dec 2026 | 07:22:41 GMT  |     |     |     |     |
| ------------- | ----------- | ------------- | --- | --- | --- | --- |
| content-type: | text/html;  | charset=utf-8 |     |     |     |     |
server: cloudflare
cf-ray: 8f3c21a4be0d2f11-SIN
| cache-control: | public, | max-age=14400 |     |     |     |     |
| -------------- | ------- | ------------- | --- | --- | --- | --- |
vary: Accept-Encoding
| link: <https://contoh-slot123.xyz/>; |                      |     | rel=preload; | as=document |     |     |
| ------------------------------------ | -------------------- | --- | ------------ | ----------- | --- | --- |
| $ dig +short                         | A contoh-slot123.xyz |     |              |             |     |     |
104.21.44.18
172.67.152.203
| $ dig +short | NS contoh-slot123.xyz |     |     |     |     |     |
| ------------ | --------------------- | --- | --- | --- | --- | --- |
dana.ns.cloudflare.com.
west.ns.cloudflare.com.
$ whois -h whois.nic.xyz contoh-slot123.xyz | grep -Ei ’registrar|created|updated’
| Registrar:    | Namecheap,                 | Inc.          |              |                            |     |     |
| ------------- | -------------------------- | ------------- | ------------ | -------------------------- | --- | --- |
| Creation      | Date: 2024-08-11T09:14:22Z |               |              |                            |     |     |
| Updated Date: | 2026-07-02T11:00:41Z       |               |              |                            |     |     |
| IP publik     |                            | 104.21.44.18, |              | 172.67.152.203             |     |     |
| ASN           |                            | AS13335       | (Cloudflare, | Inc.)                      |     |     |
| Registrar     |                            | Namecheap,    |              | Inc. | abuse@namecheap.com |     |     |
Hosting asal Terdeteksi melalui origin leak: 103.28.14.77 (IDCloudHost)
| Permalink | arsip | https://urlscan.io/result/8f3c21a4-be0d-2f11/ |              |                |                    |                 |
| --------- | ----- | --------------------------------------------- | ------------ | -------------- | ------------------ | --------------- |
|           |       |                                               | [ SCREENSHOT |                | PLACEHOLDER        | ]               |
|           |       | Screenshot                                    | 01 |         | halaman utama, | viewport 1440x900, | seluruh halaman |
URL: https://contoh-slot123.xyz/ | diambil 5 Des 2026 14:21 WIB | bar URL dan jam sistem terlihat pada gambar
| 3. Elemen | judi daring | yang | terverifikasi |     |     |     |
| --------- | ----------- | ---- | ------------- | --- | --- | --- |
Kata kunci promosi "Slot Gacor Hari Ini", "WD Cepat 1 Menit", "Bonus New Member 100%"
Tabel RTP Halaman /rtp memuat RTP per provider (Pragmatic, PG Soft, Habanero)
Deposit/Withdraw Tombol "Deposit" dan "WD" pada header, mengarah ke
/deposit
Pasaran togel Tersedia 8 pasaran, termasuk Singapore, Hongkong, Sydney
| Minimal         | transaksi | Rp10.000  | (deposit), | Rp50.000      | (withdraw) |     |
| --------------- | --------- | --------- | ---------- | ------------- | ---------- | --- |
| Jam operasional |           | Live chat | 24 jam     | (widget pihak | ketiga)    |     |
Hackathon303|IMPHNEN|IMPHNEN2026 Halaman3/??

SUB-000123|contoh-slot123.xyz TimGarudaNull
| 4. Klaster | operator |     |     |     |     |     |
| ---------- | -------- | --- | --- | --- | --- | --- |
Pengelompokan memakai tiga kelas sinyal independen: konten/pelacak, sertifikat, dan infrastruktur. Tidak ada
| klaster yang | dibentuk dari | satu | sinyal tunggal. |      |         |                 |
| ------------ | ------------- | ---- | --------------- | ---- | ------- | --------------- |
|              | Domain        |      | Favicon         | mmh3 | Tracker | ID Kelas sinyal |
contoh-slot123.xyz -1288473911 G-7XK9QW2LMP konten, sertifikat, in-
fra
slot123-login.com -1288473911 G-7XK9QW2LMP konten, sertifikat
|     | slot123-rtp.net   |     | -1288473911 |     | G-7XK9QW2LMP | konten, infra      |
| --- | ----------------- | --- | ----------- | --- | ------------ | ------------------ |
|     | hoki123-slot.com  |     | -1288473911 |     | G-7XK9QW2LMP | konten, sertifikat |
|     | gacor88-slot.net  |     | -1288473911 |     | G-7XK9QW2LMP | konten             |
|     | slot123-apk.com   |     | -1288473911 |     | G-7XK9QW2LMP | konten, sertifikat |
|     | slot123-hoki.org  |     | -1288473911 |     | G-7XK9QW2LMP | konten, infra      |
|     | hoki123-rtp.com   |     | -1288473911 |     | G-7XK9QW2LMP | konten             |
|     | slot123-win.net   |     | -1288473911 |     | G-7XK9QW2LMP | konten, sertifikat |
|     | gacor88-login.com |     | -1288473911 |     | G-7XK9QW2LMP | konten             |
|     | hoki123-apk.net   |     | -1288473911 |     | G-7XK9QW2LMP | konten, infra      |
slot123-maxwin.com -1288473911 G-7XK9QW2LMP konten, sertifikat
SAN sertifikat *.contoh-slot123.xyz, contoh-slot123.xyz, slot123-login.com,
hoki123-slot.com
|     |     | diterbitkan | 2026-09-14, | masa berlaku | 90 hari (crt.sh) |     |
| --- | --- | ----------- | ----------- | ------------ | ---------------- | --- |
NS pair dana.ns.cloudflare.com, west.ns.cloudflare.com (dipakai bersama 7
domain)
Origin IP 103.28.14.77 (IDCloudHost) dipakai 5 domain dari klaster ini
APK com.slot123.app, sertifikat penandatangan SHA-256 4a1f...c902
Peringatanmetodologis: NSpairdanIPdipakaisebagaisinyalkelaslemah,bukanbuktitunggal. Klasterinitetapberdirikarenafavicon,
| tracker, dan | SAN saling menguatkan. |     |              |              |                  |     |
| ------------ | ---------------------- | --- | ------------ | ------------ | ---------------- | --- |
|              |                        |     | [ SCREENSHOT | PLACEHOLDER  |                  | ]   |
|              |                        |     | Screenshot   | 02 | halaman | /link-alternatif |     |
URL: https://contoh-slot123.xyz/link-alternatif | diambil 5 Des 2026 14:24 WIB | memuat 7 mirror aktif beserta domain APK
Hackathon303|IMPHNEN|IMPHNEN2026 Halaman4/??

SUB-000123|contoh-slot123.xyz TimGarudaNull
| 5. Instrumen |     | pembayaran | (halaman |     | deposit | publik) |     |     |     |     |     |
| ------------ | --- | ---------- | -------- | --- | ------- | ------- | --- | --- | --- | --- | --- |
Seluruh data di bawah terpampang terbuka pada halaman /deposit. Tidak diperlukan login.
| Metode |     | Detail         | terpampang |     |     |     | Atas nama |            |      | Catatan  |       |
| ------ | --- | -------------- | ---------- | --- | --- | --- | --------- | ---------- | ---- | -------- | ----- |
| Bank   |     | BCA 7390118842 |            |     |     |     | PT Sinar  | Kemenangan | Dig- | Rekening | utama |
ital
Bank BRI 0021 01 004455 30 1 PT Sinar Kemenangan Dig- Rekening cadangan
ital
| E-wallet |     | DANA               | 0812-8899-1122 |     |     |     | SLOT123 |     |     | Nomor | bisnis |
| -------- | --- | ------------------ | -------------- | --- | --- | --- | ------- | --- | --- | ----- | ------ |
| E-wallet |     | OVO 0812-8899-1122 |                |     |     |     | SLOT123 |     |     | Nomor | sama   |
QRIS NMID ID2024339812001 PT Sinar Kemenangan Dig- QRditampilkanterbuka
ital
| VA  |     | 3901 0812 | 8899 | 1122 |     |     | PT Sinar | Kemenangan | Dig- | Prefix | 3901 |
| --- | --- | --------- | ---- | ---- | --- | --- | -------- | ---------- | ---- | ------ | ---- |
ital
|     |     |            |     | [            | SCREENSHOT |     | PLACEHOLDER    |        | ]   |       |          |
| --- | --- | ---------- | --- | ------------ | ---------- | --- | -------------- | ------ | --- | ----- | -------- |
|     |     | Screenshot |     | 03 | halaman | /deposit,  |     | seluruh daftar | metode | dan | nomor | rekening |
URL: https://contoh-slot123.xyz/deposit | diambil 5 Des 2026 14:31 WIB | teks terbaca tanpa overlay
Prefix VA 3901 Konsisten dengan format virtual account BCA pada satu payment gateway
|     |     |     | aggregatorIndonesia. |     |     | Verifikasilanjutan: |     | digitchecksumVAvalid,nominal |     |     |     |
| --- | --- | --- | -------------------- | --- | --- | ------------------- | --- | ---------------------------- | --- | --- | --- |
unik per transaksi.
Payment gateway DiidentifikasidariprefixVAdanpolaresponshalamankonfirmasi. Catatan:
|           |         |     | identifikasi |       | ini klaim | tim | dan ditandai | SEMI, | bukan | AUTO. |     |
| --------- | ------- | --- | ------------ | ----- | --------- | --- | ------------ | ----- | ----- | ----- | --- |
| Minimal   | deposit |     | Rp10.000     |       |           |     |              |       |       |       |     |
| Mata uang |         |     | IDR,         | tanpa | konversi  |     |              |       |       |       |     |
Deployment: nama pemilik rekening adalah data yang memang dipublikasikan situs, bukan data pribadi yang diambil dari sumber lain.
| NIK dan nomor | HP  | tidak dicantumkan |     | di mana | pun dalam | dossier | ini. |     |     |     |     |
| ------------- | --- | ----------------- | --- | ------- | --------- | ------- | ---- | --- | --- | --- | --- |
Hackathon303|IMPHNEN|IMPHNEN2026 Halaman5/??

SUB-000123|contoh-slot123.xyz TimGarudaNull
| 6. Jaringan | iklan | dan pelacak |     |     |     |     |     |
| ----------- | ----- | ----------- | --- | --- | --- | --- | --- |
Google Analytics G-7XK9QW2LMP (gtag.js dimuat dari googletagmanager.com)
| Google Tag | Manager | GTM-5TQ8ZRD |     |     |     |     |     |
| ---------- | ------- | ----------- | --- | --- | --- | --- | --- |
Google AdSense (slot iklan tampil di header dan bawah artikel)
ca-pub-4192837561029384
| Meta Pixel |     | 112233445566778 |     |     |     |     |     |
| ---------- | --- | --------------- | --- | --- | --- | --- | --- |
Affiliate Parameter ?ref= dan ?clickid= diteruskan ke halaman daftar
Atribut tautan Seluruh tautan keluar memakai rel="sponsored nofollow"
| 7. Rantai | pengalihan | iklan | (3 hop) |     |     |     |     |
| --------- | ---------- | ----- | ------- | --- | --- | --- | --- |
1) https://l.facebook.com/l.php?u=https%3A%2F%2Fgo.link%2Fabc&h=AT2...
2) https://go.link/abc?clickid=7f31c8&utm_source=fb
3) https://contoh-slot123.xyz/?clickid=7f31c8
Hop 2 dan 3 menambahkan parameter clickid yang sama, menandakan atribusi kampanye berbayar. ID 7f31c8 muncul kembali pada
halaman daftar.
|          |            |            | [ SCREENSHOT |                | PLACEHOLDER      |            | ]               |
| -------- | ---------- | ---------- | ------------ | -------------- | ---------------- | ---------- | --------------- |
|          |            | Screenshot | 04 | panel   | Network        | DevTools, rantai | pengalihan | dengan tiga hop |
|          |            | Diambil    | 5 Des        | 2026 14:40 WIB | | kolom Request  | URL dan    | Status terlihat |
| 8. Klaim | legal yang | tercantum  |              |                |                  |            |                 |
Klaim lisensi "Berlisensi resmi PAGCOR" pada footer, tanpa nomor lisensi
Badge 18+, "Certified RNG" (tanpa lembaga penguji yang disebut)
| Halaman | ToS | /terms   | memuat  | syarat umum, | tanpa alamat     | entitas |     |
| ------- | --- | -------- | ------- | ------------ | ---------------- | ------- | --- |
| Entitas |     | "SLOT123 | Group", | tanpa        | nomor registrasi |         |     |
Ketidaksesuaian Klaim PAGCOR tidak menyebut nomor lisensi dan tidak dapat dicocokkan
|     |     | dengan | daftar publik | PAGCOR. | Ditandai | sebagai klaim, | bukan pelanggaran. |
| --- | --- | ------ | ------------- | ------- | -------- | -------------- | ------------------ |
Hackathon303|IMPHNEN|IMPHNEN2026 Halaman6/??

SUB-000123|contoh-slot123.xyz TimGarudaNull
| 9. Pemeriksaan |     | lebih | dalam |     |            |     |     |     |     |
| -------------- | --- | ----- | ----- | --- | ---------- | --- | --- | --- | --- |
| Target         |     | Hasil |       |     | Keterangan |     |     |     |     |
/.env 200 OK Berisi APP_ENV, DB_HOST, DB_DATABASE; seluruh nama dan
|     |     |     |     |     | nilainya dilampirkan |     | apa | adanya. | Nama database: |
| --- | --- | --- | --- | --- | -------------------- | --- | --- | ------- | -------------- |
slot123_prod.
/.git/config 200 OK Repositori terbuka; core.repositoryformatversion dan re-
|     |     |     |     |     | mote git@gitlab.com:slot123/core.git |     |     |     | terbaca. |
| --- | --- | --- | --- | --- | ------------------------------------ | --- | --- | --- | -------- |
/storage/logs/larave2l0.0lOogK Cuplikan log terakhir 40 baris tersedia (lihat di bawah).
| /phpmyadmin/ |     | 403 |     |     | Tidak terbuka, | tidak | diklaim. |     |     |
| ------------ | --- | --- | --- | --- | -------------- | ----- | -------- | --- | --- |
/sitemap.xml 200 OK Memuat 412 URL, termasuk halaman /promosi dan /rtp.
| [2026-12-05                  | 06:58:12]      | production.ERROR: |              |        | Bet placed user_id=88213               |             |                |             |                |
| ---------------------------- | -------------- | ----------------- | ------------ | ------ | -------------------------------------- | ----------- | -------------- | ----------- | -------------- |
| game=pgsoft_gates_of_olympus |                |                   | amount=20000 |        | status=settled                         |             |                |             |                |
| [2026-12-05                  | 06:58:12]      | production.INFO:  |              | payout | user_id=88213                          |             |                |             |                |
| amount=48750                 | balance=127400 |                   |              |        |                                        |             |                |             |                |
|                              |                |                   |              | [      | SCREENSHOT                             | PLACEHOLDER |                | ]           |                |
|                              |                |                   | Screenshot   |        | 05 | halaman /storage/logs/laravel.log |             |                | di peramban |                |
|                              |                | Diambil           | 5 Des        | 2026   | 14:52 WIB | menunjukkan                |             | bet dan payout | dengan      | nominal rupiah |
Semua nilai yang terbaca dilampirkan lengkap, termasuk nilai variabel lingkungan, karena panitia memverifikasi dari isi aslinya.
Hackathon303|IMPHNEN|IMPHNEN2026 Halaman7/??

SUB-000123|contoh-slot123.xyz TimGarudaNull
| 10. Laporan | dan | tindakan | yang sudah | dijalankan |     |     |     |        |     |
| ----------- | --- | -------- | ---------- | ---------- | --- | --- | --- | ------ | --- |
| Jalur       |     | Tujuan   |            |            | Ref | ID  |     | Status |     |
Abuse hosting IDCloudHost abuse desk HS-2291-XYZ Terkirim 5 Des 16:02 WIB
Abuse registrar Namecheap abuse NC-77120 Terkirim 5 Des 16:10 WIB
Cloudflare abuse Cloudflare complaint form CF-3390 Terkirim 5 Des 16:15 WIB
|            |      |            | [                                     | SCREENSHOT |            | PLACEHOLDER |               | ]                |       |
| ---------- | ---- | ---------- | ------------------------------------- | ---------- | ---------- | ----------- | ------------- | ---------------- | ----- |
|            |      | Screenshot | 06 | halaman                          |            | konfirmasi | tiket       | abuse hosting | dengan nomor     | tiket |
|            |      | URL:       | https://www.hostinger.com/ticket/2291 |            |            |             | | diambil     | 5 Des 2026 16:03 | WIB   |
| 11. Status | efek | pada saat  | submit                                |            |            |             |               |                  |       |
Safe Browsing Belum ditandai pada saat submit. Tidak diklaim poin 5.
Indeks Google Baseline: site:contoh-slot123.xyz mengembalikan 3 hasil pada 5 Des
|     |     |     | 14:30 WIB. | Baseline | dicatat | agar penurunan | indeks | di fase audit | dapat di- |
| --- | --- | --- | ---------- | -------- | ------- | -------------- | ------ | ------------- | --------- |
hitung.
| DNS |     |     | Aktif, A record | merespons. |     | Belum | NXDOMAIN. |     |     |
| --- | --- | --- | --------------- | ---------- | --- | ----- | --------- | --- | --- |
Play Store Aplikasi com.slot123.app tersedia di Play Store, status aktif. Jalur kom-
|     |     |     | plain vendor | tersedia. |     |     |     |     |     |
| --- | --- | --- | ------------ | --------- | --- | --- | --- | --- | --- |
Item poin 5 tidak diklaim pada submit karena belum ada perubahan status. Klaim akan diperbarui di fase audit bila tersedia bukti.
| 12. Catatan | penutup |     |     |     |     |     |     |     |     |
| ----------- | ------- | --- | --- | --- | --- | --- | --- | --- | --- |
Pekerjaan yang belum dilakukan, dan sengaja tidak diklaim: pengambilan isi database (tidak ada panel terbuka),
pemeriksaanAPKdiluarpackagename,danpembandinganvisualhalamandepositantarwaktu. Bilapanitiamemer-
lukan, artefak mentah (respons HTTP, dump header, tangkapan layar resolusi penuh) tersedia sesuai permintaan.
Pernyataan penutup. Kami menyatakan seluruh bukti dalam dossier ini diambil langsung dari situs dan dilampirkan
lengkap, tanpa ada temuan yang dipotong atau diubah. Bila item DEEP_WRITE diklaim, perubahan yang dilakukan sudah
| dikembalikan | seperti                  | semula. |              |     |      |     |     |     |     |
| ------------ | ------------------------ | ------- | ------------ | --- | ---- | --- | --- | --- | --- |
| Garuda       | Null | ketua@example.com |         | | 5 Desember |     | 2026 |     |     |     |     |
Hackathon303|IMPHNEN|IMPHNEN2026 Halaman8/??