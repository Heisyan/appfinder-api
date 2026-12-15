"""Gabungkan semua cache menjadi corpus.csv (tanpa request jaringan baru)."""
import json, os
import collect_appfinder as c

rows = c.collect_play(c.KEYWORDS)          # semua sudah ada di cache
rows += c.collect_appstore(c.KEYWORDS)     # semua sudah ada di cache
lk = json.load(open(os.path.join(c.CACHE, 'ios_lookup_us.json')))
n = 0
for tid, d in lk.items():
    if not d:
        continue
    desc = (d.get('description') or '').strip()
    rows.append({
        'doc_id': f'ios_{tid}', 'sumber': 'App Store', 'bahasa': c.guess_lang(desc),
        'nama': d.get('trackName') or '', 'deskripsi': desc,
        'kategori': d.get('primaryGenreName') or '',
        'rating': round(d['averageUserRating'], 2) if d.get('averageUserRating') else '',
        'jumlah_rating': d.get('userRatingCount') or '', 'installs': '',
        'harga': d.get('price') or 0, 'gratis': (d.get('price') or 0) == 0,
        'developer': d.get('artistName') or '',
        'icon_url': d.get('artworkUrl512') or d.get('artworkUrl100') or '',
        'store_url': d.get('trackViewUrl') or '', 'kata_kunci_asal': '(daftar ID dataset Kaggle 2017)'})
    n += 1
print('lookup rows', n)
c.write_corpus(rows)
