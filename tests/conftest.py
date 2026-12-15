import pytest
from fastapi.testclient import TestClient

from app.build_index import build
from app.config import Settings
from app.engine import SearchEngine
from app.main import create_app

DOCS = [
    {"doc_id": "gp_a", "nama": "Catat Uang", "deskripsi": "Catat pengeluaran harian dengan mudah. Aman dan offline.",
     "sumber": "Play Store", "lang": "id", "kategori": "Keuangan", "rating": 4.5, "installs": "5.000+",
     "harga": 0.0, "gratis": True, "icon_url": "https://play-lh.googleusercontent.com/a", "store_url": "https://play.google.com/a"},
    {"doc_id": "gp_b", "nama": "Dompet Pintar", "deskripsi": "Aplikasi untuk mencatat pengeluaran bulanan.",
     "sumber": "Play Store", "lang": "id", "kategori": "Alat ", "rating": None, "installs": None,
     "harga": 15000.0, "gratis": False, "icon_url": "https://play-lh.googleusercontent.com/b", "store_url": "https://play.google.com/b"},
    {"doc_id": "ios_1", "nama": "Budget Tracker", "deskripsi": "Track your daily expenses. A simple budget tracker.",
     "sumber": "App Store", "lang": "en", "kategori": "Finance", "rating": 4.8, "installs": None,
     "harga": 0.0, "gratis": True, "icon_url": "https://is1-ssl.mzstatic.com/1", "store_url": "https://apps.apple.com/1"},
    {"doc_id": "ios_2", "nama": "Trail Maps", "deskripsi": "Offline maps for hiking. Download <b>trails</b> before you go.",
     "sumber": "App Store", "lang": "en", "kategori": "Navigation", "rating": 3.0, "installs": None,
     "harga": 2.99, "gratis": False, "icon_url": "https://is1-ssl.mzstatic.com/2", "store_url": "https://apps.apple.com/2"},
    {"doc_id": "ios_3", "nama": "Expense Diary", "deskripsi": "Write down every expense you make.",
     "sumber": "App Store", "lang": "en", "kategori": "Finance", "rating": 4.8, "installs": None,
     "harga": 0.0, "gratis": True, "icon_url": "https://is1-ssl.mzstatic.com/3", "store_url": "https://apps.apple.com/3"},
]


def make_settings(tmp_path, **overrides) -> Settings:
    base = dict(alpha=0.8, k1=1.2, b=0.75, name_weight=2.0, index_path=tmp_path / "index.pkl.gz",
                rate_limit_per_min=30, api_key=None, cache_size=16)
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def index():
    return build([dict(d) for d in DOCS], "test-1")


@pytest.fixture
def engine(index, tmp_path):
    return SearchEngine(index, make_settings(tmp_path))


@pytest.fixture
def make_client(index, tmp_path):
    import gzip
    import pickle

    path = tmp_path / "index.pkl.gz"
    with gzip.open(path, "wb") as f:
        pickle.dump(index, f)

    clients = []

    def factory(**overrides):
        app = create_app(make_settings(tmp_path, **overrides), load_in_background=False)
        client = TestClient(app)
        client.__enter__()  # runs the lifespan, which loads the index
        clients.append(client)
        return client

    yield factory
    for client in clients:
        client.__exit__(None, None, None)
