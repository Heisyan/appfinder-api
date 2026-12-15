"""Ambil deskripsi terbaru dari iTunes Lookup API untuk daftar ID aplikasi (dataset applestoreR/Kaggle)."""
import csv, json, os, time, urllib.request
ids = [r['id'] for r in csv.DictReader(open('applestore_ids_nongame.csv'))]
ids = list(dict.fromkeys(str(int(float(i))) for i in ids))
os.makedirs('cache', exist_ok=True)
out = 'cache/ios_lookup_us.json'
done = json.load(open(out)) if os.path.exists(out) else {}
for start in range(0, len(ids), 150):
    batch = [i for i in ids[start:start+150] if i not in done]
    if not batch: continue
    url = 'https://itunes.apple.com/lookup?country=us&entity=software&id=' + ','.join(batch)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'AppFinder-student-project'}), timeout=60) as r:
                res = json.loads(r.read().decode())['results']; break
        except Exception as e:
            print('retry', e); time.sleep(10 * (attempt + 1)); res = None
    if res is None: continue
    got = {str(x['trackId']): x for x in res if x.get('trackId')}
    for i in batch: done[i] = got.get(i)
    json.dump(done, open(out, 'w'))
    print(f'{start+len(batch)}/{len(ids)} batch ok, ditemukan {len(got)}/{len(batch)}', flush=True)
    time.sleep(3.5)
print('selesai', sum(1 for v in done.values() if v))
