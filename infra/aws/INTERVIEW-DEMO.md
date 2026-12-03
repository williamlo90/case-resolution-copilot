# Demo wawancara

Kasus tunggal: **CS-DEMO-001 — Refund Rp50.000 untuk layanan yang belum digunakan**.

Budi membayar Rp50.000. Pesanannya belum digunakan, pengerjaan belum dimulai, dan tidak ada biaya yang tidak dapat dikembalikan. Policy mengizinkan refund penuh setelah persetujuan manusia.

1. Buka Cases, lalu CS-DEMO-001.
2. Klik **Analyze case**. Periksa bukti, policy, rekomendasi refund dan draft balasan.
3. Untuk demo singkat, cukup tunjukkan rekomendasi refund dan draft balasan. Tidak perlu mengubah data pendukung.

Alur lanjutan memakai reviewer dengan akun berbeda dari pengaju. Setelah disetujui, tindakan menggunakan adapter demo; tidak memindahkan uang.

Sebelum diserahkan kepada pengguna, kasus dikembalikan ke status **New**, belum ditugaskan, tanpa analisis atau tindakan sebelumnya. Satu pesan customer dan satu catatan pesanan tersedia sejak awal.

Untuk mengulang dari awal di PowerShell 7, jalankan dari repository:

```powershell
./infra/aws/scripts/reset-interview-demo.ps1 -Profile default
```

Reset menghentikan service sementara, mengembalikan data kasus, lalu menyalakannya kembali. Akun login, policy, konfigurasi dan kredensial inbox tetap dipertahankan. Reset hanya diizinkan jika database berisi satu organisasi demo dan tidak ada kasus di luar CS-DEMO-001. Catatan seed memiliki waktu tetap agar skenario dapat diulang.

Deployment wawancara memakai context CDK `autoDestroyEnabled=false`. Infrastruktur tetap berjalan sampai operator mematikannya; budget dan notifikasi biaya tetap berlaku.
