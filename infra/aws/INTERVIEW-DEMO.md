# Demo wawancara

Kasus tunggal: **CS-DEMO-001 — Pesanan saya sudah dikirim belum?**

Budi hanya menanyakan status pesanan. Catatan pesanan menyatakan **sudah dikirim**, dengan nomor resi **RESI-DEMO-001**. Petugas cukup menyampaikan informasi tersebut; tidak ada transaksi atau perubahan akun/pesanan.

1. Buka Cases, lalu CS-DEMO-001.
2. Klik **Analyze case**. Periksa bukti, policy, dan draft jawaban: pesanan sudah dikirim, nomor resi RESI-DEMO-001.
3. Jika ingin, buka **Conversation** dan catat balasannya. Tidak ada tahap approval supervisor untuk jawaban informasi ini.

Kasus finansial, perubahan akun, dan koreksi layanan tetap memakai aturan approval yang berlaku. Jalur informasi tidak dapat mengeksekusi perubahan tersebut.

Demo status pesanan cukup memakai **Analyze case → Create draft → Open Gmail draft** pada halaman Decision brief. Jawaban AI langsung ditampilkan; tombol Create draft menyimpan jawaban dan membuat draft Gmail dalam satu langkah, tanpa approval supervisor untuk informasi pesanan yang terverifikasi. Perubahan fakta, policy, versi kasus, atau isi balasan membatalkan otorisasi tersebut. Draft tetap tidak dikirim otomatis. **Record reply** hanya mencatat pesan di aplikasi.

Sebelum diserahkan kepada pengguna, kasus dikembalikan ke status **New**, belum ditugaskan, tanpa analisis atau tindakan sebelumnya. Satu pesan customer dan satu catatan pesanan tersedia sejak awal.

Untuk mengulang dari awal di PowerShell 7, jalankan dari repository:

```powershell
./infra/aws/scripts/reset-interview-demo.ps1 -Profile default
```

Reset menghentikan service sementara, mengembalikan data kasus, lalu menyalakannya kembali. Akun login, policy, konfigurasi dan kredensial inbox tetap dipertahankan. Reset hanya diizinkan jika database berisi satu organisasi demo dan tidak ada kasus di luar CS-DEMO-001. Catatan seed memiliki waktu tetap agar skenario dapat diulang.

Deployment wawancara memakai context CDK `autoDestroyEnabled=false`. Infrastruktur tetap berjalan sampai operator mematikannya; budget dan notifikasi biaya tetap berlaku.
