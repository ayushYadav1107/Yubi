"""HTTP API over the service layer.

    python -m bondengine serve --port 8000        # or: uvicorn bondengine.api:app

Interactive docs at /docs (Swagger UI) and /redoc. The schema is at /openapi.json.

Each endpoint is a thin adapter. Pydantic checks the request shape,
`bondengine.service` does the work, and the typed response model fixes the
contract the dashboard is built against. A problem with one row comes back
inside that row as `error`. A problem with the whole request is HTTP 422
with a `detail` message.

Configuration (environment variables):
  BONDENGINE_BONDS / _CURVE / _BIDS / _QUOTES   paths to the reference data
  BONDENGINE_CORS_ORIGINS                       comma-separated allowed origins
  BONDENGINE_MAX_ROWS                           maximum quotes per request (default 100000)
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal

import numpy as np
from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import __version__
from . import bench as bench_mod
from . import demand as dm
from . import service as svc
from .calendar import Roll
from .curve import CurveError, Interp, ZeroCurve, curve_from_dict, load_curve
from .daycount import DayCount
from .io import DEFAULTS, load_bonds
from .spreads import DEFAULT_KEYS, STANDARD_SCENARIOS
from .termsheet import PRESETS, Bond, QuoteBasis, Stub, TermSheetError, YieldConvention

log = logging.getLogger("bondengine.api")


# ===================================================================== config
def _env_path(key: str):
    return os.environ.get(f"BONDENGINE_{key.upper()}") or DEFAULTS[key]


def _cors_origins() -> list[str]:
    raw = os.environ.get("BONDENGINE_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [o.strip() for o in raw.split(",") if o.strip()]


def _max_rows() -> int:
    return int(os.environ.get("BONDENGINE_MAX_ROWS", "100000"))


@dataclass
class Market:
    """Reference data loaded once at startup and shared read-only by requests."""
    bonds: dict[str, Bond]
    curve: ZeroCurve
    bids: list[dm.Bid]
    quotes: list[svc.Quote]
    loaded_at: datetime
    curve_source: dict | None = None      # the quoted points the curve was built from


def load_market() -> Market:
    bonds = {b.bond_id: b for b in load_bonds(_env_path("bonds"))}
    curve_path = _env_path("curve")
    curve = load_curve(curve_path)                      # validates; errors name the file
    source = json.loads(Path(curve_path).read_text(encoding="utf-8"))
    return Market(bonds, curve, dm.load_bids(_env_path("bids")),
                  svc.load_quotes(_env_path("quotes")), datetime.now(timezone.utc), source)


# ===================================================================== models
class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, allow_inf_nan=False)


class _Out(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class QuoteIn(_In):
    bond_id: str = Field(min_length=1, max_length=64, examples=["GS-718-2033"])
    settlement: date | None = Field(None, description="defaults to the request-level settlement")
    clean_price: float | None = Field(None, gt=0, description="clean price per 100 face (quote basis)")
    yield_: float | None = Field(None, alias="yield", gt=-1.0, lt=10.0, description="decimal yield")


class PriceRequest(_In):
    quotes: list[QuoteIn] = Field(min_length=1, description="each row gives exactly one of clean_price / yield")
    settlement: date | None = Field(None, description="default settlement for rows without one")
    bonds: list[dict[str, Any]] | None = Field(
        None, max_length=10_000,
        description="ad-hoc term sheets (same JSON as data/termsheets); override registry ids for this request")

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "settlement": "2026-07-07",
        "quotes": [{"bond_id": "GS-718-2033", "clean_price": 99.10},
                   {"bond_id": "NBFC-925-2029", "yield": 0.09}]}]})


class CurvePoint(_In):
    tenor: str | float = Field(examples=["3M", "10Y", 2.5])
    rate: float = Field(gt=-0.5, lt=1.0, description="decimal")


class CurveIn(_In):
    name: str = Field("custom", max_length=64)
    as_of: date | None = None
    type: Literal["par", "zero"] = "par"
    frequency: Literal[1, 2, 4, 12] = 2
    interpolation: Interp = Interp.MONOTONE_CUBIC
    points: list[CurvePoint] = Field(min_length=1, max_length=200)


class AnalyticsRequest(PriceRequest):
    curve: CurveIn | None = Field(None, description="defaults to the server's reference curve")
    key_rates: list[float] | None = Field(None, min_length=1, max_length=40,
                                          description="key-rate tenors in years (strictly increasing)")


class BidIn(_In):
    bidder: str = Field(min_length=1, max_length=64)
    yield_: float = Field(alias="yield", gt=-1.0, lt=10.0)
    amount: float = Field(gt=0)
    time: int = Field(0, ge=0, description="arrival sequence; lower = earlier")


class BookBuildRequest(_In):
    bids: list[BidIn] | None = Field(None, max_length=100_000, description="defaults to the sample order book")
    issue_size: float = Field(gt=0, examples=[400])
    green_shoe: float = Field(0.0, ge=0, examples=[100])
    max_yield: float | None = Field(None, gt=-1.0, lt=10.0, description="issuer's yield cap")
    rule: dm.AllotmentRule = dm.AllotmentRule.YIELD_TIME
    lot_size: float | None = Field(None, gt=0)


class ElasticityRequest(_In):
    bond_id: str = Field(examples=["NBFC-925-2029"])
    settlement: date
    bids: list[BidIn] | None = Field(None, max_length=100_000, description="defaults to the sample order book")
    sizes: list[float] = Field([500.0], min_length=1, max_length=25)
    n_sims: int = Field(2000, ge=100, le=20_000)
    seed: int = 0


class BenchmarkRequest(_In):
    n: int = Field(20_000, ge=1_000, le=200_000)
    unique_bonds: int = Field(5_000, ge=100, le=50_000)
    seed: int = 7
    latency_samples: int = Field(200, ge=10, le=2_000)


# --------------------------------------------------------------- responses
class DatedAmount(_Out):
    date: date
    amount: float


class DatedPrice(_Out):
    date: date
    price: float


class TermSheet(_Out):
    bond_id: str
    issue_date: date
    maturity_date: date
    coupon_rate: float
    frequency: int
    day_count: DayCount
    face_value: float
    redemption_price: float
    calendar: str
    payment_roll: Roll
    maturity_roll: Roll
    redemption_accrual_adjusted: bool
    end_of_month: bool
    stub: Stub
    first_coupon_date: date | None
    penultimate_coupon_date: date | None
    amortization: list[DatedAmount]
    calls: list[DatedPrice]
    yield_convention: YieldConvention
    quote_basis: QuoteBasis
    compounding: int | None
    settlement_days: int
    record_days: int
    market: str
    meta: dict[str, Any]


class PriceRow(_Out):
    bond_id: str
    settlement: date | None = None
    input: Literal["price", "yield"] | None = None
    dirty: float | None = None
    clean: float | None = None
    accrued: float | None = None
    yield_: float | None = Field(None, alias="yield")
    macaulay: float | None = None
    modified: float | None = None
    convexity: float | None = None
    dv01: float | None = None
    yield_to_worst: float | None = None
    workout_date: date | None = None
    workout_kind: str | None = None
    error: str | None = None


class AnalyticsRow(PriceRow):
    z_spread_bp: float | None = None
    g_spread_bp: float | None = None
    effective_duration: float | None = None
    effective_convexity: float | None = None
    pv01: float | None = None
    key_rate_durations: dict[str, float | None] | None = None
    scenario_pnl: dict[str, float | None] | None = None


class BatchSummary(_Out):
    rows: int
    ok: int
    failed: int
    elapsed_ms: float


class PriceResponse(_Out):
    summary: BatchSummary
    rows: list[PriceRow]


class AnalyticsResponse(_Out):
    summary: BatchSummary
    curve: str
    key_rates: list[float]
    rows: list[AnalyticsRow]


class PeriodOut(_Out):
    index: int
    accrual_start: date
    accrual_end: date
    payment_date: date
    regular: bool
    outstanding: float
    coupon: float
    principal: float
    cash_flow: float
    receivable: bool | None


class ScheduleResponse(_Out):
    bond: TermSheet
    settlement: date | None
    accrued: float | None
    ex_coupon: bool | None
    periods: list[PeriodOut]


class ProfilePoint(_Out):
    yield_: float = Field(alias="yield")
    clean: float | None
    modified: float | None
    convexity: float | None


class ProfileResponse(_Out):
    bond_id: str
    settlement: date
    points: list[ProfilePoint]


class CurveNode(_Out):
    tenor: float
    zero: float


class CurveSample(_Out):
    tenor: float
    zero: float
    par: float
    forward_3m: float
    df: float


class CurveResponse(_Out):
    name: str
    as_of: date | None
    interpolation: Interp
    points: list[CurveNode]
    sampled: list[CurveSample]
    source: CurveIn | None = Field(None, description="the quoted points the curve was built from")


class AllotmentOut(_Out):
    bidder: str
    yield_: float = Field(alias="yield")
    amount: float
    time: int
    allotted: float


class DemandPoint(_Out):
    yield_: float = Field(alias="yield")
    cumulative: float


class BookBuildResponse(_Out):
    rule: dm.AllotmentRule
    cutoff_yield: float | None
    issue_size: float
    green_shoe: float
    total_allotted: float
    total_bids: float
    eligible_demand: float
    subscription: float
    fully_subscribed: bool
    weighted_avg_yield: float | None
    notes: list[str]
    allotments: list[AllotmentOut]
    demand_curve: list[DemandPoint]


class FitOut(_Out):
    elasticity: float | None
    se: float | None
    ci95: list[float]
    t_stat: float | None
    r2: float | None
    n: int
    intercept: float | None
    resid_std: float | None


class PricePoint(_Out):
    price: float
    quantity: float


class ClearingOut(_Out):
    size: float
    price: float
    yield_: float = Field(alias="yield")
    yield_ci95: list[float]
    price_ci95: list[float]


class ElasticityResponse(_Out):
    bond_id: str
    settlement: date
    fit: FitOut
    demand_yield_semi_elasticity: float | None
    points: list[PricePoint]
    clearing: list[ClearingOut]
    caveat: str


class Health(_Out):
    status: Literal["ok"]
    version: str


class Ready(_Out):
    status: Literal["ready"]
    version: str
    bonds: int
    curve: str
    bids: int
    sample_quotes: int
    loaded_at: datetime


class Meta(_Out):
    version: str
    max_rows: int
    markets: dict[str, dict[str, Any]]
    day_counts: list[str]
    rolls: list[str]
    stubs: list[str]
    yield_conventions: list[str]
    quote_bases: list[str]
    interpolations: list[str]
    allotment_rules: list[str]
    default_key_rates: list[float]
    scenarios: list[str]


# ==================================================================== helpers
def _market(request: Request) -> Market:
    return request.app.state.market


def _universe(m: Market, adhoc: list[dict] | None) -> dict[str, Bond]:
    if not adhoc:
        return m.bonds
    extra = [Bond.from_dict(d) for d in adhoc]
    ids = [b.bond_id for b in extra]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise svc.RequestError(f"duplicate bond_id(s) in request: {dupes}")
    return {**m.bonds, **dict(zip(ids, extra))}


def _quotes(req: PriceRequest) -> list[svc.Quote]:
    if len(req.quotes) > _max_rows():
        raise HTTPException(413, f"at most {_max_rows()} quotes per request")
    return [svc.Quote(q.bond_id, q.settlement or req.settlement, q.clean_price, q.yield_) for q in req.quotes]


def _bond(m: Market, bond_id: str) -> Bond:
    if bond_id not in m.bonds:
        raise HTTPException(404, f"unknown bond_id {bond_id!r}")
    return m.bonds[bond_id]


def _bids(m: Market, bids: list[BidIn] | None) -> list[dm.Bid]:
    if bids is None:
        return m.bids
    return [dm.Bid(b.bidder, b.yield_, b.amount, b.time) for b in bids]


def _summary(rows: list[dict], t0: float) -> dict:
    failed = sum(r.get("error") is not None for r in rows)
    return {"rows": len(rows), "ok": len(rows) - failed, "failed": failed,
            "elapsed_ms": (time.perf_counter() - t0) * 1e3}


CURVE_GRID = np.round(np.arange(1, 121) * 0.25, 2)          # 3M .. 30Y


def _curve_out(c: ZeroCurve, source: dict | None = None) -> dict:
    t = CURVE_GRID
    # 3M forward over (t - 3M, t]: stays inside the curve at the long end
    # (t, t + 3M] would run into flat extrapolation past the last pillar.
    zero, df, fwd = c.zero(t), c.df(t), c.forward(t - 0.25, t)
    par = [c.par_yield(float(x)) for x in t]
    src = {k: v for k, v in source.items() if k in CurveIn.model_fields} if source else None
    return {**c.to_dict(), "source": src, "sampled": [
        {"tenor": float(a), "zero": float(b), "par": float(p), "forward_3m": float(f), "df": float(d)}
        for a, b, p, f, d in zip(t, zero, par, fwd, df)]}


# ===================================================================== routes
api = APIRouter(prefix="/api/v1")


@api.get("/meta", response_model=Meta, tags=["reference data"],
         summary="Enumerations, presets and limits for building client forms")
def meta() -> dict:
    enum_values = lambda e: [x.value for x in e]   # noqa: E731
    return {
        "version": __version__, "max_rows": _max_rows(),
        "markets": {k: {f: (v.value if hasattr(v, "value") else v) for f, v in p.items()}
                    for k, p in PRESETS.items()},
        "day_counts": enum_values(DayCount), "rolls": enum_values(Roll), "stubs": enum_values(Stub),
        "yield_conventions": enum_values(YieldConvention), "quote_bases": enum_values(QuoteBasis),
        "interpolations": enum_values(Interp), "allotment_rules": enum_values(dm.AllotmentRule),
        "default_key_rates": list(DEFAULT_KEYS), "scenarios": list(STANDARD_SCENARIOS),
    }


@api.get("/bonds", response_model=list[TermSheet], tags=["reference data"], summary="All registered term sheets")
def list_bonds(request: Request) -> list[dict]:
    return [b.to_dict() for b in _market(request).bonds.values()]


@api.get("/bonds/{bond_id}", response_model=TermSheet, tags=["reference data"], summary="One term sheet")
def get_bond(bond_id: str, request: Request) -> dict:
    return _bond(_market(request), bond_id).to_dict()


@api.get("/bonds/{bond_id}/schedule", response_model=ScheduleResponse, tags=["reference data"],
         summary="Cash-flow schedule; with a settlement date also accrued interest and receivable flows")
def bond_schedule(bond_id: str, request: Request, settlement: date | None = None) -> dict:
    return svc.schedule_table(_bond(_market(request), bond_id), settlement)


@api.get("/bonds/{bond_id}/profile", response_model=ProfileResponse, tags=["analytics"],
         summary="Price, modified duration and convexity across a yield range")
def bond_profile(bond_id: str, request: Request, settlement: date,
                 y_min: float = Query(0.0, ge=-0.5, le=5.0), y_max: float = Query(0.20, ge=-0.5, le=5.0),
                 points: int = Query(81, ge=2, le=2001)) -> dict:
    return svc.price_yield_profile(_bond(_market(request), bond_id), settlement, y_min, y_max, points)


@api.get("/curve", response_model=CurveResponse, tags=["reference data"],
         summary="Reference zero curve with zero, par, 3M-forward and discount factors on a 3M grid")
def get_curve(request: Request) -> dict:
    m = _market(request)
    return _curve_out(m.curve, m.curve_source)


@api.post("/curve", response_model=CurveResponse, tags=["analytics"],
          summary="Bootstrap a custom par (or load a zero) curve and sample it")
def build_curve(body: CurveIn) -> dict:
    return _curve_out(curve_from_dict(body.model_dump()), body.model_dump(mode="json"))


@api.get("/samples/quotes", response_model=list[QuoteIn], response_model_exclude_none=True,
         tags=["reference data"], summary="Sample quotes, handy for pre-filling a client")
def sample_quotes(request: Request) -> list[dict]:
    return [{"bond_id": q.bond_id, "settlement": q.settlement, "clean_price": q.clean_price, "yield": q.yield_}
            for q in _market(request).quotes]


@api.get("/samples/bids", response_model=list[BidIn], tags=["reference data"], summary="Sample order book")
def sample_bids(request: Request) -> list[dict]:
    return [{"bidder": b.bidder, "yield": b.yield_, "amount": b.amount, "time": b.time}
            for b in _market(request).bids]


@api.post("/price", response_model=PriceResponse, tags=["pricing"],
          summary="Batch pricing: clean price -> yield (+ yield-to-worst), or yield -> price, with risk")
def price(body: PriceRequest, request: Request) -> dict:
    t0 = time.perf_counter()
    m = _market(request)
    rows = svc.price_quotes(_universe(m, body.bonds), _quotes(body)).rows
    return {"summary": _summary(rows, t0), "rows": rows}


@api.post("/analytics", response_model=AnalyticsResponse, tags=["analytics"],
          summary="Pricing plus Z/G-spread, effective duration/convexity, key-rate durations and scenario P&L")
def analytics(body: AnalyticsRequest, request: Request) -> dict:
    t0 = time.perf_counter()
    m = _market(request)
    curve = curve_from_dict(body.curve.model_dump()) if body.curve else m.curve
    keys = tuple(body.key_rates) if body.key_rates else DEFAULT_KEYS
    rows = svc.analytics(_universe(m, body.bonds), _quotes(body), curve, keys)
    return {"summary": _summary(rows, t0), "curve": curve.name, "key_rates": list(keys), "rows": rows}


@api.post("/bookbuild", response_model=BookBuildResponse, tags=["primary market"],
          summary="Allot a primary issue from a bid book (uniform cut-off yield)")
def bookbuild(body: BookBuildRequest, request: Request) -> dict:
    return svc.bookbuild(_bids(_market(request), body.bids), body.issue_size, body.green_shoe,
                         body.max_yield, body.rule.value, body.lot_size)


@api.post("/elasticity", response_model=ElasticityResponse, tags=["primary market"],
          summary="Fit price elasticity of demand and quote clearing yields with confidence bands")
def elasticity(body: ElasticityRequest, request: Request) -> dict:
    m = _market(request)
    return svc.elasticity_report(_bond(m, body.bond_id), body.settlement, _bids(m, body.bids),
                                 body.sizes, body.n_sims, body.seed)


@api.post("/benchmark", tags=["performance"],
          summary="Run the throughput/latency benchmark on synthetic bonds (CPU-heavy; bounded size)")
def benchmark(body: BenchmarkRequest) -> dict[str, Any]:
    return bench_mod.run(body.n, body.unique_bonds, body.seed, body.latency_samples)


# ======================================================================== app
_RID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
DOMAIN_ERRORS = (svc.RequestError, TermSheetError, CurveError, dm.DemandError)


def create_app(market: Market | None = None) -> FastAPI:
    """Build the app; pass `market` to serve custom reference data (tests)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.market = market or load_market()
        log.info("loaded %d bonds, curve %s", len(app.state.market.bonds), app.state.market.curve.name)
        yield

    app = FastAPI(
        title="Parity API", version=__version__, lifespan=lifespan,
        description="Parity: deterministic, high-throughput fixed-income pricing (yields, risk, curve spreads, "
                    "key-rate durations, scenarios, book building and demand elasticity), every number "
                    "checked against a 50-digit reference.",
        openapi_tags=[{"name": t} for t in
                      ("system", "reference data", "pricing", "analytics", "primary market", "performance")],
    )
    app.add_middleware(GZipMiddleware, minimum_size=2048)
    app.add_middleware(CORSMiddleware, allow_origins=_cors_origins(), allow_methods=["GET", "POST"],
                       allow_headers=["Content-Type", "X-Request-ID"],
                       expose_headers=["Server-Timing", "X-Request-ID"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id", "")
        rid = rid if _RID.match(rid) else uuid.uuid4().hex[:16]
        t0 = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - t0) * 1e3
        response.headers["Server-Timing"] = f"app;dur={ms:.2f}"
        response.headers["X-Request-ID"] = rid
        log.info("%s %s %d %.1fms rid=%s", request.method, request.url.path, response.status_code, ms, rid)
        return response

    async def domain_error(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    for cls in DOMAIN_ERRORS:
        app.add_exception_handler(cls, domain_error)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Drop the offending input: it may be NaN/inf (not JSON-encodable) or a large payload.
        errors = [{k: v for k, v in e.items() if k != "input"} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})

    @app.get("/health", response_model=Health, tags=["system"], summary="Liveness")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/ready", response_model=Ready, tags=["system"], summary="Readiness: reference data loaded")
    def ready(request: Request) -> dict:
        m = _market(request)
        return {"status": "ready", "version": __version__, "bonds": len(m.bonds), "curve": m.curve.name,
                "bids": len(m.bids), "sample_quotes": len(m.quotes), "loaded_at": m.loaded_at}

    app.include_router(api)
    return app


app = create_app()
