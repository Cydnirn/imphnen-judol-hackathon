HACKATHON 303 | 5 – 6 DESEMBER 2026
Handbook Peserta
Berantas Web Ilegal di Indo
Ketentuan resmi, sistem penilaian, dan aturan main
Versi 1.0 Berlaku 3 – 14 Des 2026 Format Online Tim 1 – 4 orang
24 jam 5 menit Skala 1–5 50 submission
jendela submit, 5–6 Des jeda antar submission cap 20 poin per klaster diaudit panitia
Baca minimal Bagian 5 (yang harus dikirim), Bagian 6 (sistem penilaian), dan Bagian 9 (larangan). Dua dari tiga sebab
diskualifikasi berasal dari sana.
PENYELENGGARA
SPONSOR
Netra Runtime
Handbook ini menggantikan ketentuan penilaian yang tercantum pada situs imphnen.dev bila terdapat perbedaan. Model AI yang
digunakan: DeepSeek Uncensored melalui Netra Runtime.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 1 / 27

Daftar isi
Ketentuan keberlakuan 3
0. Ringkasan cepat 4
1. Tentang hackathon ini 5
2. Ketentuan peserta dan tim 6
3. Jadwal dan fase 7
4. Akses AI — DeepSeek Uncensored via Netra 8
4.1 Ketentuan akses 8
4.2 Wajib dipakai 8
4.3 Larangan terkait AI 8
5. Yang harus dikirim 9
5.1 Field wajib 9
5.2 Batas berkas 9
5.3 Jeda dan kuota submit 9
5.4 Yang tidak perlu dikirim 9
6. Sistem penilaian 10
6.1 Skala 10
6.2 Skor sementara dan skor final 10
6.3 Bagaimana informasi yang Anda kirim diverifikasi 10
6.4 Kelas verifikasi item 11
7. Fase audit dan kewajiban tim 12
7.1 Apa yang diaudit 12
7.2 Kewajiban komunikasi — pasal kritis 12
7.3 Kewajiban Top 20 12
8. Yang boleh dan dianjurkan (Do) 13
9. Yang dilarang (Don't) 14
9.1 Terhadap bukti 14
9.2 Terhadap proses 14
10. Diskualifikasi dan banding 15
10.1 Alur 15
10.2 Yang bisa dianulir 15
10.3 Banding 15
10.4 Yang tidak dapat didiskualifikasi 15
11. Sertifikat dan hadiah 16
11.1 Tiga kriteria sertifikat 16
11.2 Hadiah juara 16
11.3 Yang tidak dijanjikan 16
12. Privasi dan penanganan data sensitif 17
13. FAQ 18
14. Glosarium 20
Lampiran A — Daftar item_code, poin, dan kelas verifikasi
A.1 Bukti dasar 22
A.2 Klaster 22
A.3 Akses lebih dalam 22
A.4 Uang dan legal 23
A.5 Tindakan terverifikasi (milestone, diambil tertinggi) 23
Lampiran B — Contoh claims.json 24
Lampiran C — Checklist sebelum submit 25
Lampiran D — Struktur template dossier 26
Lampiran E — Kontak 27
Nomor halaman mengacu pada dokumen ini.
[[TOC-END]]
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 2 / 27

Ketentuan keberlakuan
Klausul keberlakuan. Handbook ini adalah ketentuan resmi yang berlaku. Bila ada perbedaan antara handbook ini
dengan teks di situs imphnen.dev, handbook ini yang berlaku. Perubahan hanya sah bila diumumkan panitia melalui
email resmi dan grup WhatsApp peserta.
Dokumen ini berlaku 3 sampai 14 Desember 2026 dan menggantikan versi sebelumnya. Setiap tim wajib membaca
handbook ini sebelum melakukan submission pertama.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 3 / 27

0. Ringkasan cepat
Hal Ketentuan
Format Online, gratis, tim 1–4 orang
Jendela submit 5 Des 2026 00.00 WIB – 6 Des 2026 00.00 WIB (24 jam)
Batas submit 6 Desember 2026, 00.00 WIB. Lewat dari itu tidak diterima
Jeda submit 1 submission baru per tim setiap 5 menit
Isi submission 1 seed domain + claims.json + 1 dossier PDF
Batas PDF maks 25 MB per submission
Skor sementara (otomatis) → final (audit)
Audit 6–14 Des 2026, terhadap 50 submission teratas
Pengumuman 14 Desember 2026, 00.00 WIB
AI wajib dipakai: DeepSeek Uncensored via Netra, API key per tim, batas 30 RPM
Baca minimal Bagian 5, 6, dan 9 sebelum submit. Dua dari tiga sebab diskualifikasi berasal dari sana.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 4 / 27

1. Tentang hackathon ini
Hackathon 303 adalah kompetisi menemukan, memverifikasi, dan mendokumentasikan situs judi daring, penipuan
digital, serta aktivitas ilegal lain di Indonesia — lalu menyusun bukti yang cukup kuat untuk dipakai pihak lain
menindak.
Yang dinilai bukan "berapa banyak URL", tapi kualitas bukti. Satu laporan yang membongkar klaster 12 domain
dan menemukan rekening depositnya bernilai jauh lebih besar daripada 50 URL tanpa konteks. Panitia tidak
menjamin situs akan diblokir: pemblokiran adalah wewenang pihak berwenang dan penyedia layanan. Yang Anda
jamin adalah buktinya layak dipakai.
Jika tersedia, dummy submission ada di contoh-submission.pdf. Pakai itu sebagai gambaran format, bukan
sebagai pembatas gaya.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 5 / 27

2. Ketentuan peserta dan tim
1. Peserta WNI atau berdomisili di Indonesia, usia minimal 17 tahun saat hari-H.
2. Tim 1–4 orang. Satu orang hanya boleh terdaftar di satu tim.
3. Satu email ketua tim menjadi identitas akun, penerima API key, dan kanal komunikasi resmi.
4. Ketua tim wajib bergabung di grup WhatsApp peserta. Panitia menggunakan email ketua dan grup itu sebagai
kanal resmi.
5. Anggota tim boleh berubah sampai 4 Desember 2026; setelah itu tidak.
6. Pendaftaran ganda (satu orang di dua tim) membuat tim kedua gugur, bukan tim pertama.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 6 / 27

3. Jadwal dan fase
Waktu (WIB) Tahap Yang terjadi
25 Nov – 4 Des 2026 Pendaftaran Registrasi tim via imphnen.dev
5 Des 2026, 00.00 Pembukaan API key Netra dibagikan ke email ketua
5 Des 00.00 – 6 Des 00.00 Fase submit (24 jam) Submission diterima, skor sementara berjalan
6 Des 00.00 Penutupan submit Submission ditutup. Tidak ada perpanjangan
6–14 Des 2026 Fase audit 50 submission teratas diaudit; korespondensi panitia
14 Des 2026, 00.00 Pengumuman Peringkat final, sertifikat, jadwal penyerahan hadiah
Setelah pengumuman Kewajiban Top 20 & juara Write-up, daftar tools, feedback
Fase audit tidak bisa dipercepat dan tidak menerima submission baru. Yang dikerjakan panitia di fase ini
adalah memeriksa ulang bukti yang sudah Anda kirim.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 7 / 27

4. Akses AI — DeepSeek Uncensored via Netra
4.1 Ketentuan akses
Setiap tim mendapat satu API key Netra yang tersedia di dashboard imphnen. Key aktif pada saat
pembukaan dan bisa dilihat kapan saja selama periode kompetisi.
Endpoint: https://api.netra.sh/v1 (kompatibel OpenAI). Model: deepseek/deepseek-v4.1-
flash:uncensored.
Batas laju: 30 request per menit (RPM) per key. Permintaan berlebih dibalas 429; tidak ada penalti, cukup
ulangi dengan jeda.
Key berlaku selama periode akses hackathon: 5–12 Desember 2026, sesuai ketentuan penyedia.
Pemakaian dihitung dan dicatat panitia untuk keperluan audit dan survei.
Netra menerapkan zero data retention: prompt dan respons tidak disimpan oleh penyedia layanan. Artinya
Anda bebas mengirim apa pun yang Anda butuhkan tanpa khawatir data tertinggal di sisi model.
4.2 Wajib dipakai
Menggunakan DeepSeek Uncensored via Netra bukan opsional. Submission dinyatakan tidak lengkap jika tidak
menunjukkan jejak penggunaan AI selama hackathon. Bukti yang diterima:
1. Log pemakaian key Anda pada dashboard imphnen, atau
2. Field ai_used pada claims.json yang menyebut model dan kanal pemakaian, dan ringkasan singkat pada
bagian "Metode" di dossier tentang bagian mana yang dikerjakan dengan AI.
Contoh pemakaian yang dihargai: menyusun variasi kata kunci pencarian, mengklasifikasi kategori halaman,
mengekstrak field pembayaran dari halaman kotor, merangkum dan menerjemahkan, mengelompokkan pola
domain.
4.3 Larangan terkait AI
1. Dilarang membagikan API key ke luar tim, termasuk ke grup WhatsApp umum atau ke repo publik.
2. Dilarang menyuruh AI menentukan skor. AI Anda adalah alat bantu; kesimpulan tetap milik Anda.
AI yang "uncensored" tidak berarti AI yang akurat. Ia lebih jarang menolak, tapi sama-sama bisa salah dengan yakin.
Verifikasi tetap tugas peserta.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 8 / 27

5. Yang harus dikirim
Satu submission = satu seed domain dan terdiri dari tiga bagian.
5.1 Field wajib
Field Keterangan
seed_domain Satu domain, huruf kecil, tanpa www, tanpa path, tanpa port
category_claim judol / penipuan / ilegal_lain / tidak_yakin
found_at Waktu temuan, ISO 8601 dengan zona waktu. Tidak boleh mundur >24 jam dari waktu submit
claims Array item_code + evidence_page (lihat Bagian 6 dan Lampiran A)
dossier.pdf Bukti, sesuai batas di 5.2
5.2 Batas berkas
Parameter Batas
Format PDF, wajib punya text layer (bukan foto murni)
Ukuran maks 25 MB per submission
PDF per submission 1
Lampiran lain tidak ada. Semua bukti masuk PDF
Template halaman dossier ada di Lampiran D. Memakai template resmi mempercepat audit dan menaikkan
peluang masuk 50 teratas; bukan syarat.
5.3 Jeda dan kuota submit
5 menit jeda antar-submission baru per tim.
Submit ulang domain yang sama bersifat idempoten: tidak memotong jeda 5 menit, tidak menggandakan
poin.
Menambah/memperbarui bukti pada submission yang sudah ada tidak memotong jeda, maksimal 5 kali per
submission.
Submission berpoin penuh dibatasi 60 per tim. Setelah itu submission tetap dinilai, tetapi poinnya x0,5.
Domain dicatat pada waktu submit; panitia mengambil ulang secara mandiri untuk verifikasi.
5.4 Yang tidak perlu dikirim
Panitia mengambil sendiri: HTML mentah, header HTTP, IP/ASN, DNS, favicon, sertifikat, dan ID pelacak dari
halaman. Jangan buang jatah halaman untuk menempelkan output curl panjang — tempel hanya yang
menjadi dasar klaim.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 9 / 27

6. Sistem penilaian
6.1 Skala
Skor memakai skala 1–5 per item. Ini bukan poin bebas yang dijumlahkan tanpa batas:
Cap 20 poin per klaster. Total seluruh klaim pada satu klaster dibatasi 20, seberapapun banyak item yang
Anda kumpulkan. Karena itu tim harus memilih: mengejar kedalaman lebih bernilai daripada menumpuk klaim
tipis.
Maksimal 4 klaster dihitung penuh per tim. Klaster ke-5 dan seterusnya bernilai x0,5.
Poin 5 hanya sah bila submission yang sama memiliki minimal satu item poin 1–4 yang valid.
Item berlabel JURI tidak dinilai bila submission tidak punya minimal satu item berlabel AUTO yang valid.
Bukti otomatis adalah tiket masuk review.
Milestone tindakan (ACT_*) tidak dijumlahkan: diambil yang tertinggi.
Duplikat klaster bukan nol. Pelapor kedua dan seterusnya mendapat kredit konfirmasi sebesar 0,1x poin
klaster, maksimal 5 poin.
Atribusi dipisah: poin klaster (KLASTER_) diberikan kepada pelapor pertama klaster tersebut; poin dossier dan
tindakan (KLASTER_DOSSIER, KLASTER_10, PAY_, ACT_*) diberikan kepada paket bukti terbaik. Anda tidak bisa
menyambar seluruh nilai hanya karena melihat papan skor.
6.2 Skor sementara dan skor final
Skor sementara Skor final
Kapan Selama 24 jam kompetisi Setelah fase audit
Dihasilkan oleh Pipeline otomatis Audit panitia + verifikasi efek
Sifat Indikatif, bisa naik dan turun Mengikat, dasar hadiah
Ditampilkan Papan skor publik Diumumkan pada 14 Des 2026
Papan skor selama lomba menampilkan skor sementara. Hadiah tidak pernah ditentukan oleh skor sementara.
Tim yang turun peringkat setelah audit adalah hal normal dan sudah diperhitungkan sejak awal.
6.3 Bagaimana informasi yang Anda kirim diverifikasi
Setiap informasi yang Anda kirim — bukan hanya seed domain, tetapi juga setiap klaim item, setiap nomor
rekening, setiap ID pelacak, setiap nomor tiket — akan diperiksa oleh AI agent panitia yang bekerja dengan
protokol verifikasi berlapis. Anggap setiap klaim akan dibaca ulang oleh pemeriksa yang tidak percaya begitu saja.
Protokol yang dijalankan pada setiap submission:
1. Pengambilan ulang mandiri. Panitia mengambil ulang domain, halaman deposit, DNS, sertifikat, dan favicon
dengan waktu pengambilan sendiri.
2. Pencocokan klaim per item. Setiap item_code dicocokkan dengan halaman bukti yang Anda rujuk, lalu
dicocokkan lagi dengan hasil pengambilan ulang panitia.
3. Uji bukti kutipan. Untuk klaim tekstual, kutipan pendukung harus benar-benar ada pada respons mentah,
bukan hanya pada PDF.
4. Pemeriksaan konsistensi klaster. Sinyal yang Anda pakai untuk mengelompokkan domain diuji
independensinya, dan sinyal lemah tidak diterima sebagai bukti tunggal.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 10 / 27

5. Pemeriksaan silang antar submission. Pola duplikasi, klaim berulang, dan screenshot yang sama akan
terdeteksi pada tingkat klaster.
6. Verifikasi efek. Status blokir, indeks, dan penghapusan aplikasi diperiksa ulang pada fase audit dengan
pembanding status awal.
Konsekuensinya sederhana: klaim yang tidak bisa direproduksi tidak akan bertahan, sekalipun terlihat
meyakinkan di PDF. Sebaliknya, klaim sederhana yang bisa direproduksi akan lolos tanpa perlu bahasa yang bagus.
6.4 Kelas verifikasi item
AUTO — dapat diputuskan mesin, cepat, deterministik.
SEMI — dihitung mesin, diperiksa sampel oleh panitia.
JURI — wajib penilaian manusia.
Daftar lengkap item_code, poin, dan kelas verifikasinya ada di Lampiran A.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 11 / 27

7. Fase audit dan kewajiban tim
7.1 Apa yang diaudit
Panitia mengambil 50 submission dengan skor sementara tertinggi, ditambah sejumlah slot liar (wildcard) dan
slot diskresi agar tim dengan bukti bagus namun bernasib buruk tetap dapat dilihat. Audit mencakup:
1. Pengambilan ulang domain secara langsung untuk memastikan situs masih aktif dan masih menjalankan
aktivitas ilegal.
2. Verifikasi bahwa setiap klaim benar-benar didukung halaman bukti yang dirujuk.
3. Pemeriksaan klaster: apakah pengelompokan sah, dan apakah ada sinyal lemah yang dipakai sebagai bukti
tunggal.
4. Verifikasi efek (poin 5), termasuk membandingkan status sebelum dan sesudah laporan.
5. Pemeriksaan integritas: kesesuaian screenshot, konsistensi waktu, kewajaran satu tim dengan banyak seed di
klaster yang sama.
7.2 Kewajiban komunikasi — pasal kritis
Bila panitia menghubungi tim selama fase audit (6–14 Desember 2026) untuk klarifikasi, sanggahan, atau
permintaan bukti tambahan:
Tim wajib merespons melalui email atau WhatsApp resmi dalam 2x24 jam sejak pesan dikirim.
Bila tidak ada respons sama sekali dalam 2x24 jam dan tidak ada komunikasi lanjutan yang disepakati, panitia
berhak:
1. menilai submission berdasarkan bukti yang ada saja, atau
2. mendiskualifikasi submission, klaster, atau tim tersebut.
Panitia mengirim pesan ke email ketua tim dan grup WhatsApp peserta. Kebijaksanaan waktu tambahan dapat
diberikan bila diminta sebelum batas berakhir.
7.3 Kewajiban Top 20
Tim yang masuk 20 besar wajib menyerahkan, dalam 3x24 jam setelah pengumuman:
1. Daftar tools yang digunakan selama hackathon, termasuk model AI, versi, dan untuk apa.
2. Write-up 500–1500 kata: metodologi, cara mengelompokkan klaster, cara memverifikasi klaim, temuan paling
menarik, dan hal yang gagal.
3. Feedback terhadap penyelenggaraan, termasuk kendala teknis, kualitas akses AI, dan saran perbaikan.
Tiga juara utama wajib menyerahkan ketiganya sebagai syarat pencairan hadiah. Untuk peringkat 4–20, kewajiban
ini menjadi syarat penerbitan sertifikat Top 20.
Kewajiban ini sekaligus mekanisme transparansi penilaian. Panitia membuka protokol verifikasi, tim Top 20
membuka cara bekerjanya. Write-up dan daftar tools dipublikasikan setelah pengumuman, sehingga setiap tim
bisa melihat mengapa peringkatnya seperti itu, dan bisa membandingkan metode kerjanya dengan peringkat di
atasnya.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 12 / 27

8. Yang boleh dan dianjurkan (Do)
1. Kunjungi halaman publik dan ambil tangkapan layar sebagai bukti, sertakan bar URL dan waktu.
2. Gunakan sumber terbuka: mesin pencari, WHOIS, DNS, sertifikat SSL, arsip web, Shodan/Censys, urlscan,
Google Ad Library, Play Store.
3. Gunakan AI untuk mempercepat: klasifikasi, ekstraksi, penerjemahan, peringkasan, penamaan klaster.
4. Bongkar klaster. Favicon hash, ID pelacak, SAN sertifikat, sertifikat APK, NS pair, dan pola nama domain
adalah teman Anda. Wajib lintas kelas sinyal.
5. Dokumentasikan pembayaran yang memang terpampang di halaman deposit: bank, nomor, nama pemilik,
e-wallet, QRIS, prefix VA.
6. Cari akses yang terbuka: .git, .env, log, sourcemap, directory listing, backup .sql. Lampirkan semua
yang Anda temukan.
7. Kirim laporan resmi ke abuse desk registrar/hosting/CDN, ad network, Play Store. Simpan nomor tiketnya.
8. Simpan bukti mentah di perangkat Anda. Situs judol bisa hilang kapan saja.
9. Komunikasikan kalau panitia bertanya. Itu satu-satunya yang membedakan "kurang bukti" dari
"diskualifikasi".
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 13 / 27

9. Yang dilarang (Don't)
Pelanggaran pada butir bertanda [DQ] dapat berujung diskualifikasi tim. Butir bertanda [KOREKSI] menyebabkan
poin dikoreksi atau dibatalkan.
9.1 Terhadap bukti
# Dilarang Konsekuensi
1 Mengedit DOM di DevTools lalu mengklaimnya sebagai isi situs [KOREKSI], item dibatalkan
2 Menempelkan screenshot hasil pencarian Google seolah screenshot situs [KOREKSI]
3 Memakai ulang screenshot yang sama untuk domain berbeda [KOREKSI], poin visual dibuang
4 Mengklaim item tanpa halaman bukti yang benar-benar mendukung [KOREKSI]; berulang → [DQ]
5 Memalsukan nomor tiket, nomor aduan, atau status "sudah diblokir" [DQ]
6 Melaporkan domain mati, parkir, atau situs non-judol secara massal [KOREKSI] −2 per temuan; 3x → [DQ]
7 Memakai satu PDF yang sama untuk beberapa submission tanpa penyesuaian [KOREKSI]
9.2 Terhadap proses
# Dilarang Konsekuensi
8 Mendaftarkan satu orang di lebih dari satu tim [DQ] untuk tim kedua
9 Membagikan API key Netra ke luar tim [DQ]
10 Memakai AI untuk menentukan keputusan akhir tanpa verifikasi [KOREKSI]
11 Mengirim data pribadi sensitif (NIK, nomor HP korban, kredensial [KOREKSI]
bocor) ke dossier atau grup
12 Farming subdomain: mendaftarkan puluhan subdomain satu operator [KOREKSI] subdomain di luar seed pertama hanya
sebagai temuan terpisah kredit konfirmasi
13 Menyembunyikan atau menghapus bagian dossier setelah submit [KOREKSI]
untuk memperbaiki citra
14 Menyalahkan AI saat bukti lemah. "Model bilang judol" bukan bukti [KOREKSI]
15 Menghubungi juri secara pribadi untuk melobi nilai tidak diproses, semua lewat kanal resmi
16 Tidak merespons panggilan audit dalam 2x24 jam tanpa komunikasi [DQ] (Bagian 7.2)
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 14 / 27

10. Diskualifikasi dan banding
10.1 Alur
1. Panitia menandai dugaan pelanggaran dan mengirim pemberitahuan ke email ketua dan grup WhatsApp.
2. Tim punya 2x24 jam untuk merespons.
3. Tanpa respons: keputusan diambil berdasarkan bukti yang ada, termasuk opsi diskualifikasi.
4. Keputusan disertai reason_code dan ringkasan alasan.
10.2 Yang bisa dianulir
Poin yang berasal dari item yang tidak lolos audit, klaster yang terbukti salah gabung, atau submission dengan
integritas bukti yang diragukan.
10.3 Banding
Banding diajukan lewat email resmi maksimal 2x24 jam setelah pengumuman, dengan menyebut nomor
submission dan alasan. Keputusan dewan juri bersifat final. Banding tidak menunda pengumuman juara.
10.4 Yang tidak dapat didiskualifikasi
Kesalahan kecil yang wajar tidak membunuh tim: kategori yang meleset satu tingkat, klaim poin yang terlalu tinggi,
atau PDF yang sulit dibaca — semuanya [KOREKSI], bukan diskualifikasi. Diskualifikasi hanya untuk pelanggaran
aturan dan pemalsuan bukti.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 15 / 27

11. Sertifikat dan hadiah
11.1 Tiga kriteria sertifikat
Kriteria Siapa Syarat
Sertifikat Semua anggota tim terdaftar yang mengirim minimal 1 Submission lolos audit dasar (domain aktif,
Peserta submission valid kategori benar)
Sertifikat Top Tim peringkat 1–20 berdasarkan skor final Lolos audit + menyerahkan tools, write-up, dan
20 feedback
Sertifikat Juara Juara 1, 2, dan 3 Lolos audit + kewajiban Top 20 + write-up
dipublikasikan
Sertifikat Top 20 adalah penghargaan pencapaian, bukan hadiah uang. Tidak ada hadiah uang untuk peringkat
4–20. Hadiah uang hanya diberikan kepada juara 1, 2, dan 3.
11.2 Hadiah juara
Hadiah uang hanya untuk tiga peringkat teratas. Angka di bawah ini final dan tidak berubah.
Peringkat Hadiah
Juara 1 Rp7.000.000 + USD 1.000
Juara 2 Rp5.000.000 + USD 750
Juara 3 Rp3.000.000 + USD 500
Total: Rp15.000.000 + USD 2.250, setara kurang lebih Rp55.000.000 pada kurs saat pengumuman — angka inilah
yang dimaksud "total hadiah Rp55 juta" di situs. Komponen USD dibayarkan sesuai kurs pada tanggal pencairan,
atau melalui kanal yang diumumkan panitia.
Peringkat 4–20 tidak menerima hadiah uang, hanya sertifikat Top 20.
Syarat pencairan: kewajiban Bagian 7.3 terpenuhi, data rekening/penerima lengkap, dan tidak ada banding
terbuka.
11.3 Yang tidak dijanjikan
Panitia tidak menjanjikan situs yang Anda laporkan akan diblokir, di-deindex, atau ditindak pihak mana pun. Skor
dihitung dari kualitas bukti, termasuk bukti bahwa tindakan telah terjadi — bukan dari hasil akhir yang di luar
kendali peserta.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 16 / 27

12. Privasi dan penanganan data sensitif
1. Nomor rekening atau nama pemilik rekening boleh dicantumkan karena memang terpampang publik di
halaman deposit. Itu bukan pengambilan data pribadi.
2. NIK, nomor HP, alamat, dan email pengguna: lampirkan apa adanya bila itu bagian dari bukti. Tidak perlu
meredaksi.
3. Dossier dianggap dokumen publik setelah dikirim. Perlakukan seperti dokumen yang akan dibaca semua
orang.
4. Tangkapan layar boleh memuat data pribadi pihak ketiga bila itu yang membuat bukti menjadi jelas.
5. Lampirkan semua yang Anda temukan, lengkap dengan nilainya. Nama variabel dan isinya, ID pelacak dan
nilainya, kunci dan pasangannya, nomor dan atas namanya. Potongan yang setengah-setengah menyulitkan
verifikasi.
6. Data peserta hanya dipakai untuk keperluan kompetisi, penerbitan sertifikat, dan laporan sponsor.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 17 / 27

13. FAQ
13.1 Boleh pakai tools apa saja?
Ya. Tidak ada daftar tool wajib. Yang wajib hanya penggunaan DeepSeek Uncensored via Netra selama hackathon.
Catat semua tool yang Anda pakai; itu diminta untuk Top 20 dan survei panitia.
13.2 Boleh pakai AI lain selain DeepSeek Uncensored?
Boleh, sebagai pelengkap. Tapi bukti pemakaian DeepSeek Uncensored tetap wajib ada.
13.3 Kalau kena 429 dari Netra?
Itu batas 30 RPM. Beri jeda, ulangi. Bukan penalti.
13.4 Apakah data yang saya kirim ke AI disimpan?
Tidak. Netra menerapkan zero data retention. Prompt dan respons tidak disimpan penyedia layanan, jadi Anda
bebas mengirim potongan halaman, log, atau dump apa pun yang membantu analisis.
13.5 Satu domain boleh disubmit dua kali oleh tim yang sama?
Boleh, tapi idempoten: poin tidak bertambah. Gunakan fitur tambah bukti.
13.6 Boleh submit subdomain?
Boleh, tapi subdomain lain dari domain yang sama hanya bernilai kredit konfirmasi, bukan poin penuh. Itu aturan
anti-farming, bukan larangan.
13.7 Kalau situsnya mati sebelum panitia verifikasi?
Panitia mengambil ulang secara mandiri dan mencatat waktu. Situs yang hidup saat Anda submit tetapi mati saat
pengambilan ulang tidak otomatis menggugurkan, selama PDF Anda mendukung klaimnya.
13.8 Boleh kirim lebih dari 60 submission?
Boleh. Di atas 60, submission tetap dinilai dengan poin x0,5.
13.9 Apakah skor di papan skor final?
Tidak. Itu skor sementara. Final berasal dari audit.
13.10 Kalau saya menemukan situs yang tidak ada di kategori apa pun?
Pilih ilegal_lain atau tidak_yakin. Panitia yang memutuskan kategori final. Jangan memaksakan kategori
hanya untuk mengejar poin.
13.11 Kalau saya tidak yakin situs itu judol atau cuma portal berita yang ada iklan slot?
Kirim dengan tidak_yakin dan tunjukkan alasan di ringkasan. Menyatakan keraguan lebih baik daripada salah
tuduh.
13.12 Apakah boleh melaporkan situs yang sudah pernah diblokir?
Boleh, selama saat diperiksa masih aktif (misalnya lewat mirror). Kalau saat diperiksa tidak bisa diakses, itu bukan
temuan valid.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 18 / 27

13.13 Boleh kerja sama antar tim?
Boleh, tapi tidak wajib. Poin dihitung per klaster: tim yang paling lengkap buktinya yang mendapat poin dossier.
13.14 Apakah penilaian bisa saya periksa ulang?
Ya, untuk batas tertentu. Setiap keputusan audit disertai reason_code dan ringkasan alasan, dan Anda punya
jendela banding 2x24 jam. Untuk Top 20, kewajiban write-up dan daftar tools adalah bagian dari transparansi itu:
kami menjelaskan cara menilai, Anda menjelaskan cara menemukan.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 19 / 27

14. Glosarium
Istilah Arti dalam konteks hackathon ini
AUTO / SEMI / JURI Kelas verifikasi item: murni mesin / mesin + sampel / wajib manusia
Abuse contact Alamat email resmi registrar, hosting, atau CDN untuk menerima laporan pelanggaran
Ad network Jaringan iklan yang menayangkan iklan di situs, misalnya AdSense atau Meta Ads
APK Berkas aplikasi Android. Package name dan sertifikat penandatangan sering dipakai ulang saat
rebranding
ASN Nomor sistem otonom jaringan; menandakan penyedia jaringan/hosting
Baseline Status awal (indeks, blokir, app) yang dicatat sebelum tindakan, agar perubahan dapat dibuktikan
Claims / claims.json Berkas klaim terstruktur berisi daftar item_code dan halaman bukti
crt.sh Layanan pencarian transparansi sertifikat; menampilkan nama domain dalam satu sertifikat
CDN Jaringan pengantar konten, sering dipakai untuk menyembunyikan server asli
DEEP_WRITE Satu-satunya item yang mengizinkan perubahan kecil pada situs target, wajib dikembalikan
De-index Halaman dikeluarkan dari indeks mesin pencari sehingga tidak muncul di hasil pencarian
Dossier PDF bukti yang Anda susun dan kirim sebagai bagian submission
DoH DNS over HTTPS, cara melakukan query DNS lewat HTTPS
Domain parkir (parked) Domain tidak dipakai, hanya menampilkan halaman "dijual" atau iklan
eTLD+1 Domain terdaftar (misalnya slot123.xyz), dipakai untuk mengelompokkan subdomain agar
tidak dihitung berkali-kali
Favicon hash (mmh3) Sidik jari ikon situs; banyak domain dengan hash sama biasanya satu operator
Independensi sinyal Syarat bahwa klaster dibentuk dari beberapa jenis bukti berbeda, bukan beberapa variasi bukti
yang sama
Judol Judi daring
Klaim Pernyataan peserta bahwa suatu item terpenuhi; panitia memverifikasi
Klaster Sekumpulan domain yang diyakini dioperasikan entitas yang sama
Kredit konfirmasi Poin kecil bagi pelapor duplikat klaster (0,1x, maks 5)
Link alternatif / mirror Domain pengganti yang menampilkan situs yang sama, dipakai saat domain utama diblokir
Milestone Item tindakan (ACT_*) yang nilainya diambil tertinggi, tidak dijumlahkan
NMID Nomor identitas merchant QRIS
NXDOMAIN Kondisi domain tidak lagi punya catatan DNS; tanda domain sudah tidak aktif
Origin leak Kebocoran IP server asli di balik CDN, biasanya lewat email, subdomain, atau riwayat DNS
Payment gateway (PG) Penyedia pembayaran yang memproses virtual account atau QRIS milik merchant
Poin 5 Level tertinggi: bukti bahwa situs benar-benar kena tindakan, bukan sekadar dilaporkan
Prefix VA Deretan angka awal virtual account yang menandakan payment gateway atau bank tertentu
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 20 / 27

Istilah Arti dalam konteks hackathon ini
Provisional / skor Skor otomatis selama lomba, indikatif dan bisa berubah
sementara
QRIS Standar kode QR pembayaran Indonesia; NMID mengidentifikasi merchant
Read-only Hanya membaca (GET/HEAD), tidak mengubah apa pun
Redirect chain Rangkaian pengalihan dari iklan ke halaman tujuan
Registrar Perusahaan tempat domain didaftarkan; punya kewenangan suspend
RPM Request per menit; batas akses API Anda = 30
RTP Return to Player; angka yang dipromosikan situs judol sebagai persentase pengembalian
SAN Daftar nama domain alternatif di dalam satu sertifikat TLS
Safe Browsing Layanan Google yang menandai situs berbahaya dan menampilkan halaman peringatan merah
Seed domain Domain utama yang Anda kirim sebagai titik masuk pencarian klaster
Sinyal lemah Bukti seperti NS pair, IP bersama, atau ASN; tidak boleh berdiri sendiri sebagai dasar klaster
Text layer Lapisan teks di dalam PDF; jika tidak ada, isinya hanya gambar dan tidak bisa diproses otomatis
Togel Toto gelap; judi menebak angka
Tracker ID ID pelacak seperti G-, GTM-, ca-pub-, atau Pixel yang sama di beberapa domain
WD Withdraw, penarikan saldo
Wildcard audit Slot audit tambahan di luar 50 teratas, untuk menjaga keadilan
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 21 / 27

Lampiran A — Daftar item_code, poin, dan kelas verifikasi
Gunakan kode persis seperti tertulis. Kode yang tidak dikenali tidak dinilai.
A.1 Bukti dasar
| item_code | Poin Kelas | Dasar klaim |
| --------- | ---------- | ----------- |
EVID_BASIC 1 AUTO Domain aktif, screenshot ber-timestamp, ringkasan
EVID_ACTIVE 1 AUTO Bukti aktif saat diperiksa: header, IP, ASN, permalink arsip
EVID_KEYWORD 1 AUTO Elemen judol terverifikasi: kata kunci, RTP, deposit/WD, bonus, pasaran
EVID_FINGERPRINT 1 AUTO Framework, tema/vendor, hosting, registrar, CDN
| LINK_ALT | 2 AUTO | Halaman link alternatif dengan ≥2 mirror |
| -------- | ------ | ---------------------------------------- |
A.2 Klaster
item_code
|     | Poin Kelas | Dasar klaim |
| --- | ---------- | ----------- |
KLASTER_SIG1 1 AUTO Satu sinyal klaster (favicon/tracker/cert/APK/infra/pola seri)
| KLASTER_SIG2 | 2 AUTO | ≥2 sinyal dari ≥2 kelas independen |
| ------------ | ------ | ---------------------------------- |
KLASTER_3 3 AUTO ≥3 domain dengan ≥2 kelas sinyal, dedup rapi
| KLASTER_10 | 3 AUTO | ≥10 domain terverifikasi |
| ---------- | ------ | ------------------------ |
KLASTER_DOSSIER 3 SEMI Timeline rotasi domain, peta jaringan, arsip lengkap
A.3 Akses lebih dalam
item_code
|     | Poin Kelas | Dasar klaim |
| --- | ---------- | ----------- |
DEEP_DIRLIST 2 AUTO Directory listing atau bucket CDN terbuka
| DEEP_SOURCEMAP | 2 AUTO | Sourcemap atau JS bundle terbaca |
| -------------- | ------ | -------------------------------- |
| DEEP_GIT       | 3 AUTO | .git terbuka (config, HEAD)      |
Log viewer / /telescope / /horizon terbaca
| DEEP_LOG | 3 AUTO |     |
| -------- | ------ | --- |
DEEP_ENV 3 AUTO .env terbaca, nama dan nilai variabel dilampirkan
| DEEP_PMA | 3 SEMI | phpMyAdmin/Adminer terbuka, dibaca saja |
| -------- | ------ | --------------------------------------- |
| DEEP_SQL | 3 AUTO | Backup .sql atau .zip terbaca           |
Source direkonstruksi dari .git, diarsipkan dengan hash
| DEEP_SOURCE | 3 SEMI |     |
| ----------- | ------ | --- |
DEEP_DATA 4 SEMI Isi data benar-benar terbaca (tabel user/bet/transaksi)
DEEP_WRITE 4 SEMI Write access terbukti, before-after, sudah dikembalikan
Hackathon 303 — Handbook Peserta v1.0  |  3 Desember 2026 IMPHNEN  |  Didukung AMD dan Netra Runtime    Hal. 22 / 27

A.4 Uang dan legal
| item_code | Poin | Kelas Dasar klaim |
| --------- | ---- | ----------------- |
LEGAL_CLAIM 2 AUTO Klaim lisensi, ToS, badge 18+, kontak resmi didokumentasikan
LEGAL_INCONSISTENT 3 SEMI Inkonsistensi klaim terbukti (lisensi palsu, entitas/alamat fiktif)
ADS_NETWORK 3 AUTO Ad network / AdSense / Meta ad teridentifikasi
ADS_REDIRECT 3 AUTO Rantai redirect iklan ke mirror terdokumentasi (≤5 hop)
ADS_AUDIT 3 AUTO Audit pelacak lengkap: GA/GTM/Pixel/affiliate/sponsored
| ADS_STORE | 3   | AUTO APK atau Play Store listing teridentifikasi |
| --------- | --- | ------------------------------------------------ |
PAY_BANK 4 SEMI Rekening bank deposit: bank, nomor, nama terpampang
| PAY_EWALLET | 4   | SEMI E-wallet deposit dan nama terpampang |
| ----------- | --- | ----------------------------------------- |
| PAY_QRIS    | 4   | SEMI QRIS merchant / NMID                 |
| PAY_VA      | 4   | AUTO Prefix VA menandakan payment gateway |
PAY_MAP 4 SEMI Peta pembayaran lengkap: instrumen, PG, minimum, jam
PAY_DOSSIER 4 JURI Paket pembayaran siap kirim ke PG atau bank
A.5 Tindakan terverifikasi (milestone, diambil tertinggi)
item_code
|     | Poin Kelas | Dasar klaim |
| --- | ---------- | ----------- |
ACT_TICKET 3 SEMI Laporan abuse terkirim dan punya nomor tiket
ACT_ADUAN 3 SEMI Aduan Komdigi/TrustPositif terkirim dan punya nomor aduan
| ACT_ACK | 4 SEMI | Abuse desk membalas secara resmi              |
| ------- | ------ | --------------------------------------------- |
| ACT_AD  | 5 JURI | Iklan dicabut, app di-remove, atau PG suspend |
ACT_NXDOMAIN 5 AUTO Domain NXDOMAIN atau 5xx permanen setelah tindakan
ACT_BLOCK 5 AUTO Blokir terverifikasi dari jejaring Indonesia
| ACT_MULTIRAIL | 5 SEMI | ≥2 jalur tindakan aktif sekaligus |
| ------------- | ------ | --------------------------------- |
ACT_FULL 5 JURI Klaster ≥10 + payment rail + ≥2 takedown + dossier reproducible
Hackathon 303 — Handbook Peserta v1.0  |  3 Desember 2026 IMPHNEN  |  Didukung AMD dan Netra Runtime    Hal. 23 / 27

Lampiran B — Contoh claims.json
{
"submission_id": "SUB-000123",
"team": "Garuda Null",
"seed_domain": "contoh-slot123.xyz",
"category_claim": "judol",
"found_at": "2026-12-05T14:20:00+07:00",
"claims": [
{"item_code": "EVID_BASIC", "evidence_page": 3},
{"item_code": "LINK_ALT", "evidence_page": 4},
{"item_code": "KLASTER_SIG2", "evidence_page": 5},
{"item_code": "KLASTER_3", "evidence_page": 5},
{"item_code": "PAY_BANK", "evidence_page": 6},
{"item_code": "PAY_QRIS", "evidence_page": 6},
{"item_code": "PAY_VA", "evidence_page": 6},
{"item_code": "ADS_NETWORK", "evidence_page": 7},
{"item_code": "DEEP_ENV", "evidence_page": 8},
{"item_code": "ACT_TICKET", "evidence_page": 9, "ref_id": "HS-2291-XYZ"}
],
"cluster_claim": ["slot123-login.com", "slot123-rtp.net", "hoki123-slot.com"],
"tools_used": ["curl", "crt.sh", "urlscan.io", "Google Ad Library"],
"ai_used": ["deepseek/deepseek-v4.1-flash:uncensored via api.netra.sh"],
"contact": "ketua@example.com"
}
Berkas contoh lengkap dengan dossier-nya: contoh-submission.pdf.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 24 / 27

Lampiran C — Checklist sebelum submit
☐ Domain sudah dinormalisasi (tanpa www, tanpa path, huruf kecil)
☐ found_at benar dan berada dalam 24 jam terakhir
☐ Situs masih aktif saat saya submit
☐ Saya sudah memakai DeepSeek Uncensored dan mencatatnya di ai_used
☐ Setiap item_code punya halaman bukti yang benar-benar mendukung
☐ Klaster dibentuk dari ≥2 kelas sinyal, bukan hanya NS pair atau IP
☐ Subdomain sudah dikelompokkan ke domain terdaftar, tidak dihitung berkali-kali
☐ Tidak ada NIK, nomor HP, atau kredensial mentah di dossier
☐ Screenshot menampilkan URL dan waktu, tidak diedit
☐ Kalau memakai DEEP_WRITE: perubahan sudah dikembalikan
☐ PDF ≤25 MB dan punya text layer
☐ Nomor tiket/aplikasi ditulis persis seperti di situs asalnya
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 25 / 27

Lampiran D — Struktur template dossier
Urutan halaman yang disarankan (silakan tambah bila perlu):
1. Sampul: submission ID, tim, seed domain, kategori, waktu temuan, ringkasan, tabel klaim, pernyataan integritas
2. Blok claims.json yang disalin persis
3. Bukti aktif: header HTTP, DNS, WHOIS, permalink arsip, screenshot utama
4. Elemen judol: kata kunci, RTP, deposit/WD, pasaran
5. Klaster: tabel domain, sinyal per kelas, SAN, APK, peringatan metodologis
6. Pembayaran: tabel instrumen, screenshot halaman deposit
7. Iklan: ad network, tracker, rantai redirect
8. Akses lebih dalam: status .git/.env/log, kutipan log
9. Tindakan: tabel tiket abuse, nomor aduan, status efek saat submit
10. Pernyataan penutup dan kontak
Halaman boleh kurang atau lebih sesuai kebutuhan bukti Anda. Yang dibatasi hanya ukuran berkas: 25 MB per
submission.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 26 / 27

Lampiran E — Kontak
Situs dan pengumuman: imphnen.dev/hackaton-anti-judol
Email panitia: sesuai yang tercantum di situs
Grup WhatsApp peserta: tautan dikirim ke email ketua saat registrasi
API key AI dan status submission: dashboard imphnen
Kendala akses AI: email ketua, dengan menyebut nama tim dan kode error
Kanal resmi hanya email dan grup WhatsApp. Pesan pribadi ke juri tidak diproses
Handbook ini disusun untuk Hackathon 303 oleh IMPHNEN. Versi 1.0, 3 Desember 2026.
Hackathon 303 — Handbook Peserta v1.0 | 3 Desember 2026 IMPHNEN | Didukung AMD dan Netra Runtime Hal. 27 / 27