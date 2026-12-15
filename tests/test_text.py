from app.text import EN, ID, analyze, analyze_query, doc_lang, normalize, tokenize


def test_normalize_strips_case_punctuation_emoji_and_spaces():
    assert normalize("  Catat   Pengeluaran!! 💸 Harian, ya?  ") == "catat pengeluaran harian ya"


def test_normalize_strips_accents():
    assert normalize("Café Résumé") == "cafe resume"


def test_tokenize_drops_single_chars():
    assert tokenize("a b scan PDF x") == ["scan", "pdf"]


def test_indonesian_pipeline_removes_stopwords_and_stems():
    assert analyze("mencatat pengeluaran yang harian", ID) == ["catat", "keluar", "hari"]


def test_english_pipeline_removes_stopwords_and_stems():
    assert analyze("Tracking the daily expenses", EN) == ["track", "daili", "expens"]


def test_query_drops_stopwords_of_both_languages():
    assert analyze_query("scan dokumen jadi pdf", EN) == ["scan", "dokumen", "pdf"]
    assert "and" not in analyze_query("meditation and sleep", ID)


def test_unknown_language_is_english():
    assert doc_lang("unknown") == EN
    assert doc_lang("en") == EN
    assert doc_lang("id") == ID
