"""
AppFinder - pengumpul dataset aplikasi mobile
=============================================
Mengambil data aplikasi dari:
  1. Google Play Indonesia   (library google-play-scraper, lang='id', country='id')
  2. Apple App Store Indonesia (iTunes Search API resmi Apple, gratis, tanpa API key)
  3. (Opsional) dataset Kaggle "Mobile App Store (7200 Apps)" kalau file CSV-nya
     diletakkan di folder ./kaggle/

Hasil akhir: corpus.csv dengan skema yang sama untuk semua sumber.

Cara pakai:
    pip install google-play-scraper pandas
    python collect_appfinder.py            # ambil semua sumber
    python collect_appfinder.py --skip-play  # hanya App Store + Kaggle

Script ini aman dijalankan ulang: hasil per kata kunci disimpan di folder ./cache/,
jadi kalau terputus, jalankan lagi dan ia melanjutkan dari yang belum diambil.
"""

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
KAGGLE_DIR = os.path.join(HERE, "kaggle")
OUT = os.path.join(HERE, "corpus.csv")

# ---------------------------------------------------------------------------
# Kata kunci kebutuhan (bahasa Indonesia). Tambah atau kurangi sesuka hati.
# ---------------------------------------------------------------------------
KEYWORDS = [
    # keuangan
    "catat keuangan", "catat pengeluaran", "bagi tagihan", "dompet digital", "investasi saham",
    "reksa dana", "kasir toko", "catat utang",
    # belajar
    "belajar bahasa inggris", "belajar coding", "kamus", "latihan soal", "belajar matematika",
    "belajar bahasa jepang", "al quran", "flashcard hafalan",
    # produktivitas
    "catatan", "to do list", "kalender", "scan dokumen", "pdf editor", "pengingat",
    "pomodoro fokus", "tanda tangan digital",
    # kreatif
    "edit video", "edit foto", "kolase foto", "hapus background", "desain poster",
    "rekam layar", "musik offline", "edit audio",
    # transportasi dan lokal
    "ojek online", "tiket kereta", "tiket pesawat", "peta offline", "parkir",
    "pesan makanan", "belanja online", "jual beli bekas",
    # kesehatan dan gaya hidup
    "olahraga di rumah", "lari", "meditasi tidur", "jadwal minum air", "resep masakan",
    "kalori makanan", "pelacak siklus",
    # utilitas
    "vpn", "kalkulator", "penerjemah", "baca qr code", "cuaca", "senter",
    "file manager", "pembersih memori",
]

ID_STOPWORDS = set("""yang dan di ke dari untuk dengan ini itu dalam pada adalah akan tidak
anda kamu bisa juga atau lebih serta karena sudah agar secara setiap semua para tanpa""".split())


def guess_lang(text):
    """Tebakan bahasa sederhana: 'id' kalau banyak stopword Indonesia, selain itu 'en'."""
    words = re.findall(r"[a-zA-Z]+", (text or "").lower())
    if not words:
        return "unknown"
    hits = sum(w in ID_STOPWORDS for w in words[:300])
    return "id" if hits / min(len(words), 300) > 0.04 else "en"


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def load_cache(name):
    path = os.path.join(CACHE, name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return None


def save_cache(name, data):
    os.makedirs(CACHE, exist_ok=True)
    with open(os.path.join(CACHE, name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


# ---------------------------------------------------------------------------
# 1. Google Play Indonesia
# ---------------------------------------------------------------------------
def collect_play(keywords, hits_per_kw=30, pause=1.0):
    from google_play_scraper import app as gp_app, search as gp_search

    rows, seen = [], set()
    for i, kw in enumerate(keywords, 1):
        cname = f"play_{slug(kw)}.json"
        cached = load_cache(cname)
        if cached is None:
            cached = []
            try:
                results = gp_search(kw, lang="id", country="id", n_hits=hits_per_kw)
            except Exception as e:
                print(f"  [play] gagal search '{kw}': {e}")
                continue
            for r in results:
                app_id = r.get("appId")
                if not app_id:
                    continue
                try:
                    d = gp_app(app_id, lang="id", country="id")
                except Exception as e:
                    print(f"  [play] gagal detail {app_id}: {e}")
                    continue
                cached.append({k: d.get(k) for k in (
                    "appId", "title", "summary", "description", "genre", "score", "ratings",
                    "installs", "realInstalls", "free", "price", "developer", "icon", "url")})
                time.sleep(pause)
            save_cache(cname, cached)
        print(f"[play] {i}/{len(keywords)} '{kw}': {len(cached)} aplikasi")
        for d in cached:
            if d["appId"] in seen:
                continue
            seen.add(d["appId"])
            desc = (d.get("description") or "").strip()
            rows.append({
                "doc_id": f"gp_{d['appId']}",
                "sumber": "Play Store",
                "bahasa": guess_lang(desc),
                "nama": d.get("title") or "",
                "deskripsi": desc,
                "kategori": d.get("genre") or "",
                "rating": round(d["score"], 2) if d.get("score") else "",
                "jumlah_rating": d.get("ratings") or "",
                "installs": d.get("installs") or "",
                "harga": d.get("price") or 0,
                "gratis": bool(d.get("free")),
                "developer": d.get("developer") or "",
                "icon_url": d.get("icon") or "",
                "store_url": d.get("url") or f"https://play.google.com/store/apps/details?id={d['appId']}",
                "kata_kunci_asal": kw,
            })
    return rows


# ---------------------------------------------------------------------------
# 2. Apple App Store Indonesia (iTunes Search API resmi)
# ---------------------------------------------------------------------------
ITUNES = "https://itunes.apple.com/search?"


def itunes_get(url, retries=3):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AppFinder-student-project"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            wait = 5 * (attempt + 1)
            print(f"  [appstore] coba lagi dalam {wait}s ({e})")
            time.sleep(wait)
    return {"results": []}


def collect_appstore(keywords, limit=50, pause=3.0):
    rows, seen = [], set()
    for i, kw in enumerate(keywords, 1):
        cname = f"ios_{slug(kw)}.json"
        cached = load_cache(cname)
        if cached is None:
            q = urllib.parse.urlencode({"term": kw, "country": "id", "entity": "software", "limit": limit})
            cached = itunes_get(ITUNES + q).get("results", [])
            save_cache(cname, cached)
            time.sleep(pause)  # Apple membatasi sekitar 20 request per menit
        print(f"[appstore] {i}/{len(keywords)} '{kw}': {len(cached)} aplikasi")
        for d in cached:
            tid = d.get("trackId")
            if not tid or tid in seen:
                continue
            seen.add(tid)
            desc = (d.get("description") or "").strip()
            rows.append({
                "doc_id": f"ios_{tid}",
                "sumber": "App Store",
                "bahasa": guess_lang(desc),
                "nama": d.get("trackName") or "",
                "deskripsi": desc,
                "kategori": d.get("primaryGenreName") or "",
                "rating": round(d["averageUserRating"], 2) if d.get("averageUserRating") else "",
                "jumlah_rating": d.get("userRatingCount") or "",
                "installs": "",
                "harga": d.get("price") or 0,
                "gratis": (d.get("price") or 0) == 0,
                "developer": d.get("artistName") or "",
                "icon_url": d.get("artworkUrl512") or d.get("artworkUrl100") or "",
                "store_url": d.get("trackViewUrl") or "",
                "kata_kunci_asal": kw,
            })
    return rows


# ---------------------------------------------------------------------------
# 3. (Opsional) Kaggle Mobile App Store (7200 Apps)
#    Letakkan AppleStore.csv dan appleStore_description.csv di folder ./kaggle/
# ---------------------------------------------------------------------------
def collect_kaggle():
    meta_path = os.path.join(KAGGLE_DIR, "AppleStore.csv")
    desc_path = os.path.join(KAGGLE_DIR, "appleStore_description.csv")
    if not (os.path.exists(meta_path) and os.path.exists(desc_path)):
        print("[kaggle] file tidak ditemukan di ./kaggle/, dilewati")
        return []
    import pandas as pd
    meta = pd.read_csv(meta_path)
    desc = pd.read_csv(desc_path)[["id", "app_desc"]]
    df = meta.merge(desc, on="id", how="inner")
    rows = []
    for _, r in df.iterrows():
        text = str(r.get("app_desc") or "").strip()
        rows.append({
            "doc_id": f"kg_{r['id']}",
            "sumber": "App Store (Kaggle 2017)",
            "bahasa": guess_lang(text),
            "nama": r.get("track_name") or "",
            "deskripsi": text,
            "kategori": r.get("prime_genre") or "",
            "rating": r.get("user_rating") if r.get("rating_count_tot") else "",
            "jumlah_rating": r.get("rating_count_tot") or "",
            "installs": "",
            "harga": r.get("price") or 0,
            "gratis": (r.get("price") or 0) == 0,
            "developer": "",
            "icon_url": "",
            "store_url": f"https://apps.apple.com/app/id{r['id']}",
            "kata_kunci_asal": "",
        })
    print(f"[kaggle] {len(rows)} aplikasi")
    return rows


# ---------------------------------------------------------------------------
# Gabung, bersihkan, simpan
# ---------------------------------------------------------------------------
FIELDS = ["doc_id", "sumber", "bahasa", "nama", "deskripsi", "kategori", "rating",
          "jumlah_rating", "installs", "harga", "gratis", "developer", "icon_url",
          "store_url", "kata_kunci_asal"]


def write_corpus(rows, min_desc_chars=80):
    seen_doc, kept = set(), []
    for r in rows:
        if r["doc_id"] in seen_doc or len(r["deskripsi"]) < min_desc_chars:
            continue
        seen_doc.add(r["doc_id"])
        kept.append(r)
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(kept)
    by_src, by_lang = {}, {}
    for r in kept:
        by_src[r["sumber"]] = by_src.get(r["sumber"], 0) + 1
        by_lang[r["bahasa"]] = by_lang.get(r["bahasa"], 0) + 1
    print(f"\nSelesai: {len(kept)} aplikasi ditulis ke {OUT}")
    print("Per sumber :", by_src)
    print("Per bahasa :", by_lang)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-play", action="store_true", help="lewati Google Play")
    ap.add_argument("--skip-appstore", action="store_true", help="lewati App Store")
    ap.add_argument("--hits", type=int, default=30, help="hasil per kata kunci (maks ~30 untuk Play)")
    ap.add_argument("--part", default="1/1", help="bagi kata kunci untuk dijalankan paralel, mis. 2/4")
    ap.add_argument("--no-write", action="store_true", help="hanya isi cache, belum tulis corpus.csv")
    args = ap.parse_args()
    k, n = map(int, args.part.split("/"))
    keywords = KEYWORDS[k - 1::n]

    rows = []
    if not args.skip_play:
        try:
            rows += collect_play(keywords, hits_per_kw=args.hits)
        except ImportError:
            print("google-play-scraper belum terpasang: pip install google-play-scraper")
            sys.exit(1)
    if not args.skip_appstore:
        rows += collect_appstore(keywords, limit=max(args.hits, 50))
    rows += collect_kaggle()
    if not args.no_write:
        write_corpus(rows)


if __name__ == "__main__":
    main()
