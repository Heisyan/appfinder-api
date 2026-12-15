"""AppFinder search API (FastAPI).

Endpoints: GET /api/search, GET /api/kategori, GET /healthz.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import sys
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.config import Settings, load_settings
from app.engine import MODELS, Filters, SearchEngine
from app.ratelimit import RateLimiter

HARGA = ("semua", "gratis", "berbayar")
SUMBER = ("semua", "play", "appstore")
MAX_QUERY = 200
MAX_PAGE_SIZE = 20

logger = logging.getLogger("appfinder")


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "level": record.levelname.lower(),
            "msg": record.getMessage(),
        }
        payload.update(getattr(record, "fields", {}))
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def _setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonFormatter())
    logger.handlers[:] = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logging.getLogger("uvicorn.access").disabled = True


class State:
    engine: SearchEngine | None = None
    load_error: str | None = None


def _load_engine(state: State, settings: Settings) -> None:
    started = time.perf_counter()
    try:
        state.engine = SearchEngine.load(settings.index_path, settings)
        logger.info(
            "index loaded",
            extra={
                "fields": {
                    "versi_korpus": state.engine.version,
                    "jumlah_dokumen": len(state.engine.docs),
                    "durasi_ms": round((time.perf_counter() - started) * 1000),
                }
            },
        )
    except Exception as exc:  # pragma: no cover - logged and surfaced via /healthz
        state.load_error = repr(exc)
        logger.exception("index load failed")


def create_app(settings: Settings | None = None, *, load_in_background: bool = True) -> FastAPI:
    settings = settings or load_settings()
    state = State()
    limiter = RateLimiter(settings.rate_limit_per_min)
    _setup_logging()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if load_in_background:
            threading.Thread(target=_load_engine, args=(state, settings), daemon=True).start()
        else:
            _load_engine(state, settings)
        yield

    app = FastAPI(
        title="AppFinder Search API",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.data = state

    def error(status: int, code: str, detail: str | None = None, headers=None) -> JSONResponse:
        body = {"kesalahan": code}
        if detail:
            body["detail"] = detail
        return JSONResponse(body, status_code=status, headers=headers)

    def client_ip(request: Request, trusted: bool) -> str:
        # The Next.js server forwards the browser's IP; only trust it from callers
        # holding the API key, otherwise everyone would share the web server's IP.
        if trusted:
            forwarded = request.headers.get("x-client-ip", "").strip()
            if forwarded:
                return forwarded
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        started = time.perf_counter()
        request.state.jumlah_hasil = None
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled error", extra={"fields": {"path": request.url.path}})
            response = error(500, "galat_server")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        fields = {
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "durasi_ms": round((time.perf_counter() - started) * 1000, 1),
        }
        if request.state.jumlah_hasil is not None:
            fields["jumlah_hasil"] = request.state.jumlah_hasil
        logger.info("request", extra={"fields": fields})
        return response

    def guard(request: Request, *, rate_limited: bool) -> JSONResponse | None:
        trusted = False
        if settings.api_key:
            given = request.headers.get("x-api-key", "")
            if not hmac.compare_digest(given.encode(), settings.api_key.encode()):
                return error(401, "tidak_diizinkan")
            trusted = True
        if rate_limited:
            wait = limiter.check(client_ip(request, trusted))
            if wait:
                return error(429, "terlalu_banyak_permintaan", headers={"Retry-After": str(wait)})
        if state.engine is None:
            return error(503, "layanan_belum_siap")
        return None

    @app.get("/healthz")
    def healthz():
        if state.engine is None:
            return error(503, "layanan_belum_siap")
        return {
            "status": "ok",
            "versi_korpus": state.engine.version,
            "jumlah_dokumen": len(state.engine.docs),
        }

    @app.get("/api/kategori")
    def kategori(request: Request):
        if (blocked := guard(request, rate_limited=False)) is not None:
            return blocked
        return [{"nama": nama, "jumlah": jumlah} for nama, jumlah in state.engine.categories]

    @app.get("/api/search")
    def search(request: Request):
        if (blocked := guard(request, rate_limited=True)) is not None:
            return blocked
        engine = state.engine
        params = request.query_params

        def invalid(detail: str) -> JSONResponse:
            return error(400, "parameter_tidak_valid", detail)

        q = " ".join(params.get("q", "").split())
        if not q:
            return invalid("q wajib diisi")
        if len(q) > MAX_QUERY:
            return invalid(f"q maksimal {MAX_QUERY} karakter")

        kategori = params.getlist("kategori")
        unknown = [k for k in kategori if k not in engine.category_set]
        if unknown:
            return invalid(f"kategori tidak dikenal: {unknown[0]}")

        harga = params.get("harga", "semua")
        if harga not in HARGA:
            return invalid("harga harus semua, gratis, atau berbayar")
        sumber = params.get("sumber", "semua")
        if sumber not in SUMBER:
            return invalid("sumber harus semua, play, atau appstore")
        model = params.get("model", "bm25_rating")
        if model not in MODELS:
            return invalid("model tidak dikenal")

        try:
            hal = int(params.get("hal", "1"))
            ukuran = int(params.get("ukuran", "10"))
        except ValueError:
            return invalid("hal dan ukuran harus angka")
        if hal < 1:
            return invalid("hal mulai dari 1")
        if not 1 <= ukuran <= MAX_PAGE_SIZE:
            return invalid(f"ukuran harus 1 sampai {MAX_PAGE_SIZE}")

        started = time.perf_counter()
        total, hasil = engine.search(
            q, Filters(frozenset(kategori), harga, sumber), hal, ukuran, model
        )
        request.state.jumlah_hasil = total
        return {
            "query": q,
            "total": total,
            "hal": hal,
            "ukuran": ukuran,
            "versi_korpus": engine.version,
            "waktu_ms": round((time.perf_counter() - started) * 1000, 1),
            "hasil": hasil,
        }

    return app


# On Vercel each instance starts cold, so load the index before the first request
# instead of answering 503 while a background thread loads it.
app = create_app(load_in_background=os.getenv("VERCEL") != "1")
