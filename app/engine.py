"""In-memory search engine: BM25, BM25 + rating and TF-IDF (FR-04 to FR-11, FR-13)."""

from __future__ import annotations

import gzip
import math
import pickle
import re
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from app.config import Settings
from app.text import EN, ID, analyze_query, stem_en, stem_id, tokenize

MODELS = ("tfidf", "bm25", "bm25_rating")
SNIPPET_MAX = 160

_SENTENCE_RE = re.compile(r"[^.!?\n]+[.!?]?")
_WORD_RE = re.compile(r"\w+", re.UNICODE)
_B_TAG_RE = re.compile(r"</?b>", re.IGNORECASE)


@dataclass(frozen=True)
class Filters:
    kategori: frozenset[str] = frozenset()
    harga: str = "semua"
    sumber: str = "semua"

    def accepts(self, doc: dict) -> bool:
        if self.kategori and doc["kategori"] not in self.kategori:
            return False
        if self.harga == "gratis" and not doc["gratis"]:
            return False
        if self.harga == "berbayar" and doc["gratis"]:
            return False
        if self.sumber == "play" and doc["sumber"] != "Play Store":
            return False
        if self.sumber == "appstore" and doc["sumber"] != "App Store":
            return False
        return True


class _LangIndex:
    """Statistics for one language, derived from raw postings and current settings."""

    def __init__(self, postings, doc_ids, name_len, desc_len, settings: Settings):
        self.postings = postings
        w = settings.name_weight
        self.n = len(doc_ids)
        self.dl = {i: w * name_len[i] + desc_len[i] for i in doc_ids}
        self.avgdl = (sum(self.dl.values()) / self.n) if self.n else 1.0
        self.idf_bm25 = {
            t: math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in postings.items()
        }
        self.idf_tfidf = {t: math.log(self.n / len(p)) + 1.0 for t, p in postings.items()}
        norms = dict.fromkeys(doc_ids, 0.0)
        for term, plist in postings.items():
            idf = self.idf_tfidf[term]
            for i, tn, td in plist:
                norms[i] += ((1 + math.log(w * tn + td)) * idf) ** 2
        self.norm = {i: math.sqrt(v) or 1.0 for i, v in norms.items()}

    def bm25(self, terms: list[str], k1: float, b: float, w: float) -> dict[int, float]:
        scores: dict[int, float] = {}
        for term in set(terms):
            plist = self.postings.get(term)
            if not plist:
                continue
            idf = self.idf_bm25[term]
            for i, tn, td in plist:
                tf = w * tn + td
                denom = tf + k1 * (1 - b + b * self.dl[i] / self.avgdl)
                scores[i] = scores.get(i, 0.0) + idf * tf * (k1 + 1) / denom
        return scores

    def tfidf(self, terms: list[str], w: float) -> dict[int, float]:
        qtf: dict[str, int] = {}
        for t in terms:
            if t in self.postings:
                qtf[t] = qtf.get(t, 0) + 1
        if not qtf:
            return {}
        qvec = {t: (1 + math.log(c)) * self.idf_tfidf[t] for t, c in qtf.items()}
        qnorm = math.sqrt(sum(v * v for v in qvec.values())) or 1.0
        scores: dict[int, float] = {}
        for term, qw in qvec.items():
            idf = self.idf_tfidf[term]
            for i, tn, td in self.postings[term]:
                dw = (1 + math.log(w * tn + td)) * idf
                scores[i] = scores.get(i, 0.0) + qw * dw
        return {i: s / (qnorm * self.norm[i]) for i, s in scores.items()}


def _normalized(scores: dict[int, float]) -> dict[int, float]:
    top = max(scores.values(), default=0.0)
    return {i: s / top for i, s in scores.items() if s > 0} if top > 0 else {}


class SearchEngine:
    def __init__(self, index: dict, settings: Settings):
        self.settings = settings
        self.version: str = index["version"]
        self.docs: list[dict] = index["docs"]
        rated = [d["rating"] for d in self.docs if d["rating"] is not None]
        # FR-08: documents without a rating use the corpus mean in the rating term.
        self.mean_rating = sum(rated) / len(rated) if rated else 0.0
        self.effective_rating = [
            d["rating"] if d["rating"] is not None else self.mean_rating for d in self.docs
        ]
        langs = {ID: [], EN: []}
        for i, d in enumerate(self.docs):
            langs[d["lang"]].append(i)
        self.langs = {
            lang: _LangIndex(
                index["postings"][lang], ids, index["name_len"], index["desc_len"], settings
            )
            for lang, ids in langs.items()
        }
        counts: dict[str, int] = {}
        for d in self.docs:
            counts[d["kategori"]] = counts.get(d["kategori"], 0) + 1
        self.categories = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        self.category_set = frozenset(counts)
        self._cache: OrderedDict[tuple, list[tuple[int, float]]] = OrderedDict()
        self._lock = Lock()

    @classmethod
    def load(cls, path: Path, settings: Settings) -> "SearchEngine":
        with gzip.open(path, "rb") as f:
            index = pickle.load(f)
        return cls(index, settings)

    # ---------------------------------------------------------------- ranking

    def rank(self, query: str, model: str = "bm25_rating") -> list[tuple[int, float]]:
        """All matching docs as (doc index, score), best first. Cached per query+model."""
        terms = {lang: tuple(analyze_query(query, lang)) for lang in (ID, EN)}
        key = (terms[ID], terms[EN], model)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        ranked = self._rank(terms, model)
        with self._lock:
            self._cache[key] = ranked
            if len(self._cache) > self.settings.cache_size:
                self._cache.popitem(last=False)
        return ranked

    def _rank(self, terms: dict[str, tuple[str, ...]], model: str) -> list[tuple[int, float]]:
        s = self.settings
        text: dict[int, float] = {}
        # FR-04: run both language paths against their own index, normalise each
        # by its own max score, then merge. Each doc lives in exactly one index.
        for lang, idx in self.langs.items():
            if model == "tfidf":
                raw = idx.tfidf(list(terms[lang]), s.name_weight)
            else:
                raw = idx.bm25(list(terms[lang]), s.k1, s.b, s.name_weight)
            text.update(_normalized(raw))

        if model == "bm25_rating":
            a = s.alpha
            scored = [
                (i, a * t + (1 - a) * self.effective_rating[i] / 5.0) for i, t in text.items()
            ]
        else:
            scored = list(text.items())
        # FR-10: ties broken by higher rating, then doc_id ascending.
        scored.sort(key=lambda x: (-x[1], -self.effective_rating[x[0]], self.docs[x[0]]["doc_id"]))
        return scored

    def search(
        self, query: str, filters: Filters, page: int, size: int, model: str = "bm25_rating"
    ) -> tuple[int, list[dict]]:
        ranked = self.rank(query, model)
        # FR-09: filters apply after scoring and before pagination.
        matches = [(i, sc) for i, sc in ranked if filters.accepts(self.docs[i])]
        start = (page - 1) * size
        page_items = matches[start : start + size]
        return len(matches), [self._result(i, sc, query) for i, sc in page_items]

    # ----------------------------------------------------------------- output

    def _result(self, i: int, score: float, query: str) -> dict:
        d = self.docs[i]
        return {
            "doc_id": d["doc_id"],
            "nama": d["nama"],
            "sumber": d["sumber"],
            "kategori": d["kategori"],
            "rating": d["rating"],
            "installs": d["installs"],
            "harga": d["harga"],
            "gratis": d["gratis"],
            "icon_url": d["icon_url"],
            "store_url": d["store_url"],
            "cuplikan": make_snippet(d["deskripsi"], query, d["lang"]),
            "skor": round(score, 4),
        }


def _stemmer(lang: str):
    return stem_id if lang == ID else stem_en


def make_snippet(description: str, query: str, lang: str, limit: int = SNIPPET_MAX) -> str:
    """FR-13: first sentence containing a query token, cut to `limit` chars,
    matching words wrapped in <b>. Output contains no other markup."""
    stem = _stemmer(lang)
    query_stems = set(analyze_query(query, lang))
    text = _B_TAG_RE.sub("", description)

    def is_match(word: str) -> bool:
        toks = tokenize(word)
        return bool(toks) and stem(toks[0]) in query_stems

    chosen = None
    for m in _SENTENCE_RE.finditer(text):
        sentence = " ".join(m.group().split())
        if sentence and any(is_match(w) for w in _WORD_RE.findall(sentence)):
            chosen = sentence
            break
    if chosen is None:
        chosen = " ".join(text.split())

    # Cut around the first match so the highlighted word is visible.
    first = next((w for w in _WORD_RE.finditer(chosen) if is_match(w.group())), None)
    start = 0
    if first and first.end() > limit - 1:
        start = max(0, first.start() - 40)
        while start > 0 and not chosen[start - 1].isspace():
            start -= 1
    prefix = "…" if start > 0 else ""
    budget = limit - len(prefix)
    body = chosen[start:]
    if len(body) > budget:
        cut = body[: budget - 1]
        if " " in cut[budget // 2 :]:
            cut = cut[: cut.rfind(" ")]
        body = cut.rstrip() + "…"
    snippet = prefix + body

    return _WORD_RE.sub(lambda m: f"<b>{m.group()}</b>" if is_match(m.group()) else m.group(), snippet)
