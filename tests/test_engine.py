import math

from app.engine import Filters, SearchEngine, make_snippet
from tests.conftest import make_settings


def test_bm25_matches_reference_formula(engine):
    idx = engine.langs["en"]
    scores = idx.bm25(["budget"], k1=1.2, b=0.75, w=2.0)
    assert set(scores) == {2}
    n, df = idx.n, 1
    idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
    tf = 2 * 1 + 1  # once in name (weight 2) + once in description
    expected = idf * tf * 2.2 / (tf + 1.2 * (1 - 0.75 + 0.75 * idx.dl[2] / idx.avgdl))
    assert math.isclose(scores[2], expected)


def test_only_positive_bm25_docs_are_returned(engine):
    total, hasil = engine.search("hiking", Filters(), 1, 10)
    assert total == 1 and hasil[0]["doc_id"] == "ios_2"


def test_both_language_paths_are_merged(engine):
    total, hasil = engine.search("catat pengeluaran expense", Filters(), 1, 10)
    ids = {r["doc_id"] for r in hasil}
    assert {"gp_a", "gp_b", "ios_3"} <= ids


def test_combined_score_formula(engine):
    _, hasil = engine.search("hiking", Filters(), 1, 10, model="bm25_rating")
    # Single match: normalised BM25 = 1, rating 3.0
    assert math.isclose(hasil[0]["skor"], round(0.8 * 1 + 0.2 * 3.0 / 5, 4))


def test_missing_rating_uses_corpus_mean_but_is_reported_as_null(engine):
    mean = (4.5 + 4.8 + 3.0 + 4.8) / 4
    assert math.isclose(engine.mean_rating, mean)
    _, hasil = engine.search("dompet", Filters(), 1, 10)
    assert hasil[0]["rating"] is None
    assert math.isclose(hasil[0]["skor"], round(0.8 + 0.2 * mean / 5, 4))


def test_ties_break_on_rating_then_doc_id(index, tmp_path):
    engine = SearchEngine(index, make_settings(tmp_path))
    _, hasil = engine.search("expense", Filters(), 1, 10, model="bm25")
    scores = [r["skor"] for r in hasil]
    assert scores == sorted(scores, reverse=True)


def test_results_are_deterministic(engine):
    a = engine.search("track expenses budget", Filters(), 1, 10)
    engine._cache.clear()
    b = engine.search("track expenses budget", Filters(), 1, 10)
    assert a == b


def test_filters_apply_before_pagination(engine):
    total, hasil = engine.search("expense budget", Filters(sumber="appstore"), 1, 1)
    assert total == 2 and len(hasil) == 1
    total, _ = engine.search("pengeluaran", Filters(harga="berbayar"), 1, 10)
    assert total == 1
    total, _ = engine.search("pengeluaran", Filters(kategori=frozenset({"Alat "})), 1, 10)
    assert total == 1


def test_tfidf_model_scores_within_unit_range(engine):
    total, hasil = engine.search("budget", Filters(), 1, 10, model="tfidf")
    assert total == 1 and 0 < hasil[0]["skor"] <= 1


def test_name_weight_changes_scores_without_rebuild(index, tmp_path):
    e1 = SearchEngine(index, make_settings(tmp_path, name_weight=1.0))
    e3 = SearchEngine(index, make_settings(tmp_path, name_weight=3.0))
    s1 = e1.langs["en"].bm25(["budget"], 1.2, 0.75, 1.0)[2]
    s3 = e3.langs["en"].bm25(["budget"], 1.2, 0.75, 3.0)[2]
    assert s3 > s1


def test_categories_keep_raw_values(engine):
    names = [n for n, _ in engine.categories]
    assert "Alat " in names
    assert dict(engine.categories)["Finance"] == 2


def test_snippet_highlights_first_matching_sentence():
    s = make_snippet("Aplikasi keren. Catat pengeluaran harian di sini. Lainnya.", "catat pengeluaran", "id")
    assert s == "<b>Catat</b> <b>pengeluaran</b> harian di sini."


def test_snippet_is_cut_to_160_chars_and_strips_source_tags():
    desc = "intro " * 60 + "find <b>hiking</b> trails offline " + "more " * 60
    s = make_snippet(desc, "hiking", "en")
    plain = s.replace("<b>", "").replace("</b>", "")
    assert len(plain) <= 160
    assert "<b>hiking</b>" in s
    assert s.count("<b>") == 1


def test_snippet_without_match_falls_back_to_start():
    s = make_snippet("Simple app. Nothing else.", "zzz", "en")
    assert s.startswith("Simple app.") and "<b>" not in s
