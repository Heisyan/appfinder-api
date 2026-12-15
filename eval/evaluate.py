"""Offline evaluation: P@5, P@10 and MAP for tfidf, bm25 and bm25_rating.

Step 1, build a judging pool (top 10 of every model, merged):
    python -m eval.evaluate pool            -> eval/judgments.csv

Step 2, two people fill `penilai_1` and `penilai_2` with 1 (relevant) or 0.
A document counts as relevant when every filled judge column says 1.

Step 3, score:
    python -m eval.evaluate score
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from app.config import load_settings
from app.engine import MODELS, Filters, SearchEngine

HERE = Path(__file__).resolve().parent
QUERIES = HERE / "queries.json"
JUDGMENTS = HERE / "judgments.csv"
FIELDS = ["query", "doc_id", "nama", "sumber", "penilai_1", "penilai_2"]


def load_queries() -> list[str]:
    data = json.loads(QUERIES.read_text(encoding="utf-8"))
    return data["id"] + data["en"]


def top_ids(engine: SearchEngine, query: str, model: str, k: int) -> list[str]:
    _, hasil = engine.search(query, Filters(), 1, k, model)
    return [h["doc_id"] for h in hasil]


def cmd_pool(engine: SearchEngine, out: Path) -> None:
    existing: dict[tuple[str, str], dict] = {}
    if out.exists():
        with out.open(encoding="utf-8", newline="") as f:
            existing = {(r["query"], r["doc_id"]): r for r in csv.DictReader(f)}
    by_id = {d["doc_id"]: d for d in engine.docs}
    rows = []
    for q in load_queries():
        seen: list[str] = []
        for model in MODELS:
            seen += [i for i in top_ids(engine, q, model, 10) if i not in seen]
        for doc_id in seen:
            old = existing.get((q, doc_id), {})
            d = by_id[doc_id]
            rows.append({"query": q, "doc_id": doc_id, "nama": d["nama"], "sumber": d["sumber"],
                         "penilai_1": old.get("penilai_1", ""), "penilai_2": old.get("penilai_2", "")})
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} baris ditulis ke {out}")


def load_relevant(path: Path) -> dict[str, set[str]]:
    relevant: dict[str, set[str]] = {}
    judged = 0
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            marks = [r[c].strip() for c in ("penilai_1", "penilai_2") if r.get(c, "").strip()]
            if not marks:
                continue
            judged += 1
            if all(m == "1" for m in marks):
                relevant.setdefault(r["query"], set()).add(r["doc_id"])
    if not judged:
        sys.exit(f"Belum ada penilaian di {path}. Isi kolom penilai_1/penilai_2 dulu.")
    return relevant


def precision_at(ranked: list[str], rel: set[str], k: int) -> float:
    return sum(1 for d in ranked[:k] if d in rel) / k


def average_precision(ranked: list[str], rel: set[str]) -> float:
    if not rel:
        return 0.0
    hits, total = 0, 0.0
    for i, d in enumerate(ranked, 1):
        if d in rel:
            hits += 1
            total += hits / i
    return total / len(rel)


def cmd_score(engine: SearchEngine, path: Path) -> None:
    relevant = load_relevant(path)
    queries = load_queries()
    print(f"{'model':<12} {'P@5':>6} {'P@10':>6} {'MAP':>6}")
    for model in MODELS:
        p5 = p10 = ap = 0.0
        for q in queries:
            ranked = top_ids(engine, q, model, 10)
            rel = relevant.get(q, set())
            p5 += precision_at(ranked, rel, 5)
            p10 += precision_at(ranked, rel, 10)
            ap += average_precision(ranked, rel)
        n = len(queries)
        print(f"{model:<12} {p5 / n:>6.3f} {p10 / n:>6.3f} {ap / n:>6.3f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["pool", "score"])
    parser.add_argument("--file", type=Path, default=JUDGMENTS)
    args = parser.parse_args()
    settings = load_settings()
    engine = SearchEngine.load(settings.index_path, settings)
    if args.command == "pool":
        cmd_pool(engine, args.file)
    else:
        cmd_score(engine, args.file)


if __name__ == "__main__":
    main()
