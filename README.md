# AppFinder Search API

Layanan pencarian untuk AppFinder (FastAPI, Python 3.12). Ia mencari aplikasi mobile
dari kalimat kebutuhan berbahasa Indonesia atau Inggris, dengan ranking BM25 yang
digabung rating, di atas korpus 4.699 aplikasi (`data/corpus.csv`).

Frontend: repo `appfinder-web` (Next.js). Browser tidak pernah memanggil layanan ini
secara langsung; server Next.js yang memanggilnya.

## Menjalankan secara lokal

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-dev.txt
python -m app.build_index         # corpus.csv -> artifacts/index-<versi>.pkl.gz
uvicorn app.main:app --reload --port 8000
```

Lalu di `appfinder-web/.env.local`:

```bash
SEARCH_API_URL=http://localhost:8000
SEARCH_API_KEY=            # isi sama dengan API_KEY backend, bila dipakai
```

## Endpoint

| Endpoint | Fungsi |
|---|---|
| `GET /api/search` | `q` (1–200 karakter), `kategori` (boleh berulang, harus persis sama dengan `/api/kategori`), `harga` (`semua`/`gratis`/`berbayar`), `sumber` (`semua`/`play`/`appstore`), `hal` (≥1), `ukuran` (1–20, default 10), `model` (`tfidf`/`bm25`/`bm25_rating`, default `bm25_rating`, khusus evaluasi) |
| `GET /api/kategori` | `[{"nama": "...", "jumlah": n}]`, urut jumlah menurun |
| `GET /healthz` | `{"status":"ok","versi_korpus":"...","jumlah_dokumen":4699}`, atau 503 sebelum index dimuat |

Kesalahan: `400 parameter_tidak_valid`, `401 tidak_diizinkan` (bila `API_KEY` diset dan
header `X-Api-Key` salah), `429` dengan `Retry-After`, `503 layanan_belum_siap`,
`500 galat_server`.

## Cara kerja ranking

1. **Preprocessing** (`app/text.py`): huruf kecil, tanda baca dan emoji dibuang, lalu
   token. Dokumen `id` memakai stopword dan stemmer Sastrawi; dokumen `en` dan
   `unknown` memakai stopword Inggris dan stemmer Snowball.
2. **Index** (`app/build_index.py`): postings per bahasa yang menyimpan tf `nama` dan tf
   `deskripsi` secara terpisah, sehingga `NAME_WEIGHT`, `BM25_K1`, dan `BM25_B` bisa
   diubah tanpa build ulang.
3. **Query** diproses lewat dua jalur (Indonesia dan Inggris), masing-masing ke
   index bahasanya. Skor BM25 tiap jalur dibagi skor tertingginya, lalu digabung.
   Stopword kedua bahasa dibuang dari query agar kata seperti "jadi" atau "and" tidak
   mencocokkan dokumen bahasa lain.
4. **Skor akhir**: `α · BM25/max + (1 − α) · rating/5`. Dokumen tanpa rating memakai
   rata-rata rating korpus pada suku rating, tetapi di respons tetap `rating: null`.
   Urutan seri: rating lebih tinggi, lalu `doc_id` menaik.
5. **Cuplikan**: kalimat pertama yang memuat kata query, maksimal 160 karakter, dengan
   kata yang cocok dibungkus `<b>`. Tidak ada tag lain.

Hasil per query disimpan di cache LRU memori (`QUERY_CACHE_SIZE`).

## Konfigurasi (env)

Lihat `.env.example`. Semua opsional: `ALPHA` (0,8), `BM25_K1` (1,2), `BM25_B` (0,75),
`NAME_WEIGHT` (2), `RATE_LIMIT_PER_MIN` (30), `QUERY_CACHE_SIZE` (512), `INDEX_PATH`,
`API_KEY`.

Bila `API_KEY` diset, `/api/*` mewajibkan header `X-Api-Key`, dan header
`X-Client-IP` dari pemanggil itu dipakai untuk rate limit per pengunjung.

## Memperbarui korpus

1. Ganti `data/corpus.csv` (skrip pengumpul data ada di `data/collect/`).
2. Ubah `data/CORPUS_VERSION` (misalnya `2027-01-15`).
3. Commit dan push ke `main`. CI menjalankan lint, tes, dan build index. Lalu jalankan
   **Factory rebuild** di Settings Space Hugging Face; index dibangun ulang dari `main`.
   Versi baru tampil di `/healthz` dan `versi_korpus`.

## Evaluasi (P@5, P@10, MAP)

```bash
python -m eval.evaluate pool    # tulis eval/judgments.csv (top 10 tiap model)
# dua penilai mengisi kolom penilai_1 dan penilai_2 dengan 1 atau 0
python -m eval.evaluate score   # tabel P@5, P@10, MAP untuk tfidf, bm25, bm25_rating
```

`eval/queries.json` berisi draf 20 query (10 Indonesia, 10 Inggris).

## Tes

```bash
ruff check . && pytest -q
```

## Deploy (Hugging Face Spaces)

Layanan berjalan di Space Hugging Face bertipe Docker (CPU basic, gratis). Repo Space
hanya berisi dua file dari `deploy/hf-space/`: `README.md` (konfigurasi Space,
`app_port: 7860`) dan `Dockerfile`. Dockerfile mengambil kode dari branch `main` repo
GitHub ini, memasang dependensi, lalu membangun index saat build.

- Kode baru di `main` tidak ter-deploy otomatis. Jalankan **Factory rebuild** di
  Settings Space.
- Isi Secret `API_KEY` di Settings Space dengan nilai yang sama seperti
  `SEARCH_API_KEY` di Vercel. Buat nilainya dengan
  `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
- URL layanan: `https://<user>-<space>.hf.space` (isi ke `SEARCH_API_URL` di Vercel).

Space gratis tidur setelah sekitar 48 jam tanpa trafik. Workflow `keepalive.yml`
memanggil `/healthz` tiap 6 jam; isi repository variable `HEALTHZ_URL` dengan
`https://<user>-<space>.hf.space/healthz`. GitHub menonaktifkan workflow terjadwal
setelah 60 hari tanpa aktivitas repo, jadi aktifkan lagi dari tab Actions bila perlu.

Log berformat JSON per permintaan (metode, jalur, status, durasi, jumlah hasil), tanpa
isi query dan tanpa IP.
