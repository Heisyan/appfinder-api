"""Build the versioned index artifact from corpus.csv (US09, FR-05, FR-06).

    python -m app.build_index [--corpus data/corpus.csv] [--out artifacts] [--version 2026-12-03]

Writes `artifacts/index-<version>.pkl.gz` and copies it to `artifacts/index.pkl.gz`,
which is what the service loads. Term frequencies for `nama` and `deskripsi` are
stored separately, so the name weight, k1 and b can change through env vars
without a rebuild.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import pickle
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

from app.config import ROOT
from app.text import EN, ID, analyze, doc_lang

FORMAT_VERSION = 1


def _rating(raw: str) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _price(raw: str) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def read_corpus(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    docs = []
    seen: set[str] = set()
    for row in rows:
        doc_id = row["doc_id"].strip()
        if not doc_id or doc_id in seen:
            continue
        seen.add(doc_id)
        harga = _price(row.get("harga", ""))
        docs.append(
            {
                "doc_id": doc_id,
                "nama": row["nama"].strip(),
                "deskripsi": row["deskripsi"].strip(),
                "sumber": row["sumber"].strip(),
                "lang": doc_lang(row.get("bahasa", "")),
                # Kept exactly as in the data (e.g. "Alat " with a trailing space).
                "kategori": row["kategori"],
                "rating": _rating(row.get("rating", "")),
                "installs": row.get("installs", "").strip() or None,
                "harga": harga,
                "gratis": row.get("gratis", "").strip().lower() in ("true", "1", "ya", "yes")
                or harga == 0,
                "icon_url": row["icon_url"].strip(),
                "store_url": row["store_url"].strip(),
            }
        )
    return docs


def build(docs: list[dict], version: str) -> dict:
    postings: dict[str, dict[str, list[tuple[int, int, int]]]] = {ID: {}, EN: {}}
    name_len: list[int] = []
    desc_len: list[int] = []
    for i, doc in enumerate(docs):
        lang = doc["lang"]
        name_tf = Counter(analyze(doc["nama"], lang))
        desc_tf = Counter(analyze(doc["deskripsi"], lang))
        name_len.append(sum(name_tf.values()))
        desc_len.append(sum(desc_tf.values()))
        for term in name_tf.keys() | desc_tf.keys():
            postings[lang].setdefault(term, []).append((i, name_tf[term], desc_tf[term]))
    return {
        "format": FORMAT_VERSION,
        "version": version,
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "docs": docs,
        "postings": postings,
        "name_len": name_len,
        "desc_len": desc_len,
    }


def default_version(corpus: Path) -> str:
    version_file = corpus.parent / "CORPUS_VERSION"
    if version_file.exists():
        return version_file.read_text(encoding="utf-8").strip()
    return hashlib.sha256(corpus.read_bytes()).hexdigest()[:12]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", type=Path, default=ROOT / "data" / "corpus.csv")
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts")
    parser.add_argument("--version", default=None)
    args = parser.parse_args(argv)

    started = time.perf_counter()
    version = args.version or default_version(args.corpus)
    docs = read_corpus(args.corpus)
    index = build(docs, version)

    args.out.mkdir(parents=True, exist_ok=True)
    versioned = args.out / f"index-{version}.pkl.gz"
    with gzip.open(versioned, "wb") as f:
        pickle.dump(index, f, protocol=pickle.HIGHEST_PROTOCOL)
    shutil.copyfile(versioned, args.out / "index.pkl.gz")

    terms = {lang: len(p) for lang, p in index["postings"].items()}
    print(
        f"index {version}: {len(docs)} docs, terms id={terms[ID]} en={terms[EN]}, "
        f"{versioned.stat().st_size / 1e6:.1f} MB, {time.perf_counter() - started:.1f}s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
