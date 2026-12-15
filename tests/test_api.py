def test_healthz(make_client):
    r = make_client().get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "versi_korpus": "test-1", "jumlah_dokumen": 5}


def test_search_response_shape(make_client):
    r = make_client().get("/api/search", params={"q": "  budget   tracker "})
    assert r.status_code == 200
    body = r.json()
    assert body["query"] == "budget tracker"
    assert body["total"] == 1 and body["hal"] == 1 and body["ukuran"] == 10
    assert body["versi_korpus"] == "test-1"
    item = body["hasil"][0]
    assert set(item) == {"doc_id", "nama", "sumber", "kategori", "rating", "installs", "harga",
                         "gratis", "icon_url", "store_url", "cuplikan", "skor"}
    assert item["installs"] is None and item["sumber"] == "App Store"


def test_repeated_kategori_and_filters(make_client):
    c = make_client()
    r = c.get("/api/search?q=pengeluaran+expense&kategori=Keuangan&kategori=Finance&harga=gratis")
    assert r.status_code == 200
    assert {h["doc_id"] for h in r.json()["hasil"]} == {"gp_a", "ios_1", "ios_3"}
    r = c.get("/api/search", params={"q": "pengeluaran", "kategori": "Alat "})
    assert r.json()["total"] == 1


def test_page_beyond_range_returns_empty_list_with_total(make_client):
    r = make_client().get("/api/search", params={"q": "expense", "hal": 99})
    assert r.status_code == 200 and r.json()["hasil"] == [] and r.json()["total"] >= 1


def test_invalid_parameters(make_client):
    c = make_client()
    cases = [
        {"q": ""},
        {"q": "   "},
        {"q": "x" * 201},
        {"q": "a", "harga": "murah"},
        {"q": "a", "sumber": "web"},
        {"q": "a", "kategori": "Tidak Ada"},
        {"q": "a", "kategori": "Alat"},  # exact match only
        {"q": "a", "hal": "0"},
        {"q": "a", "hal": "dua"},
        {"q": "a", "ukuran": "21"},
        {"q": "a", "model": "bert"},
    ]
    for params in cases:
        r = c.get("/api/search", params=params)
        assert r.status_code == 400, params
        assert r.json()["kesalahan"] == "parameter_tidak_valid"


def test_model_parameter(make_client):
    for model in ("tfidf", "bm25", "bm25_rating"):
        r = make_client().get("/api/search", params={"q": "budget", "model": model})
        assert r.status_code == 200


def test_kategori_endpoint(make_client):
    r = make_client().get("/api/kategori")
    assert r.status_code == 200
    data = r.json()
    assert data[0] == {"nama": "Finance", "jumlah": 2}
    assert {"nama": "Alat ", "jumlah": 1} in data


def test_rate_limit_returns_429_with_retry_after(make_client):
    c = make_client(rate_limit_per_min=2)
    assert c.get("/api/search?q=budget").status_code == 200
    assert c.get("/api/search?q=budget").status_code == 200
    r = c.get("/api/search?q=budget")
    assert r.status_code == 429
    assert 1 <= int(r.headers["Retry-After"]) <= 60
    # kategori is not rate limited
    assert c.get("/api/kategori").status_code == 200


def test_api_key_required_when_configured(make_client):
    c = make_client(api_key="s3cret", rate_limit_per_min=1)
    assert c.get("/api/search?q=budget").status_code == 401
    assert c.get("/healthz").status_code == 200
    h = {"X-Api-Key": "s3cret"}
    # forwarded client IPs are limited separately when the caller is trusted
    assert c.get("/api/search?q=budget", headers={**h, "X-Client-IP": "1.1.1.1"}).status_code == 200
    assert c.get("/api/search?q=budget", headers={**h, "X-Client-IP": "2.2.2.2"}).status_code == 200
    assert c.get("/api/search?q=budget", headers={**h, "X-Client-IP": "1.1.1.1"}).status_code == 429


def test_503_before_index_is_loaded(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.conftest import make_settings

    app = create_app(make_settings(tmp_path / "missing"), load_in_background=False)
    with TestClient(app) as c:
        assert c.get("/healthz").status_code == 503
        r = c.get("/api/search?q=budget")
        assert r.status_code == 503 and r.json() == {"kesalahan": "layanan_belum_siap"}
