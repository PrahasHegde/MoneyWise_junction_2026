"""Moneywise - AI personal finance coach. Run:  python main.py  -> http://localhost:8931
(PORT / HOST env vars override; use HOST=0.0.0.0 to open it from a phone on the same Wi-Fi.)"""
from __future__ import annotations

import os
import pathlib


def _load_dotenv(path: pathlib.Path) -> None:
    """Read KEY=value lines from .env (real environment variables win)."""
    if not path.exists():
        return
    for line in path.read_text("utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip().removeprefix("export ").strip(), v.strip().strip('"').strip("'"))


_load_dotenv(pathlib.Path(__file__).resolve().parent / ".env")

import logging  # noqa: E402
import mimetypes  # noqa: E402

# Windows can map .js to text/plain via the registry, which browsers refuse to run; pin the types we serve.
for _ext, _type in {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                    ".webmanifest": "application/manifest+json"}.items():
    mimetypes.add_type(_type, _ext)
import time  # noqa: E402
from typing import Literal  # noqa: E402

from fastapi import FastAPI, HTTPException, Query, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from coach import agent
from coach import analytics as A
from coach.data import customers, load_all

log = logging.getLogger("talousvalmentaja")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
WEB = pathlib.Path(__file__).resolve().parent / "web"
app = FastAPI(title="Moneywise – Personal Finance Coach", version="1.0.0")
STARTED = time.time()


@app.exception_handler(ValueError)
async def _bad_input(_: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(Exception)
async def _unexpected(request: Request, exc: Exception):
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse({"detail": "Something went wrong. Please try again."}, status_code=500)


def ok(x):
    return JSONResponse(A.clean(x))


def _check(cid: str):
    if cid not in {c["id"] for c in customers()}:
        raise HTTPException(404, f"unknown customer {cid}")


class ChatIn(BaseModel):
    customer_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, max_length=64)
    include_other_banks: bool = True


class ReclassIn(BaseModel):
    basket: Literal["regular", "irregular", "everyday"]
    category: str | None = Field(default=None, max_length=100)
    merchant: str | None = Field(default=None, max_length=100)


@app.get("/api/health")
def health():
    return {"status": "ok", "uptime_s": round(time.time() - STARTED), "customers": len(customers()),
            "ai_provider": agent.provider()}


@app.get("/api/status")
def status():
    p = agent.provider()
    return {"ai": p != "offline", "provider": p, "model": agent.model_name()}


@app.get("/api/customers")
def api_customers():
    return customers()


@app.get("/api/{cid}/overview")
def api_overview(cid: str):
    _check(cid)
    return ok(A.overview(cid))


@app.get("/api/{cid}/baskets")
def api_baskets(cid: str, period: str = "last_3_months", other_banks: bool = True):
    _check(cid)
    return ok(A.basket_summary(cid, period, other_banks))


@app.get("/api/{cid}/trend")
def api_trend(cid: str):
    _check(cid)
    return ok(A.monthly_trend(cid))


@app.get("/api/{cid}/explore")
def api_explore(cid: str, period: str = "last_3_months", group_by: str = "category", category: str | None = None,
                merchant: str | None = None, basket: str | None = None, other_banks: bool = True):
    _check(cid)
    try:
        return ok(A.query(cid, period=period, group_by=group_by, category=category, merchant=merchant,
                          basket=basket, include_other_banks=other_banks))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/{cid}/transactions")
def api_txns(cid: str, basket: str | None = None, q: str | None = Query(None, max_length=100),
             limit: int = Query(60, ge=1, le=500), period: str | None = None, other_banks: bool = True):
    _check(cid)
    return ok(A.transactions(cid, limit, basket, q, period=period, include_other_banks=other_banks))


@app.get("/api/{cid}/whatif")
def api_whatif(cid: str, reduce_pct: float = Query(20, ge=0, le=100), category: str | None = None,
               basket: str | None = None, annual_return: float = Query(0.03, ge=0, le=0.15)):
    _check(cid)
    return ok(A.what_if(cid, reduce_pct, category=category, basket=basket, annual_return=annual_return))


@app.get("/api/{cid}/categories")
def api_categories(cid: str):
    _check(cid)
    sp = A.spending(cid)
    g = sp.groupby(["category", "basket"])["spend"].sum().reset_index().sort_values("spend", ascending=False)
    return ok([{"category": r["category"], "basket": r["basket"]} for _, r in g.iterrows()])


@app.post("/api/{cid}/reclassify")
def api_reclassify(cid: str, body: ReclassIn):
    _check(cid)
    try:
        return ok(A.reclassify(cid, body.basket, body.category, body.merchant))
    except ValueError as e:
        raise HTTPException(400, str(e))


# Per-visitor limit on AI chat, so a public deployment can't run up the API bill.
CHAT_LIMIT = int(os.environ.get("CHAT_RATE_LIMIT", "20"))  # messages per visitor per minute; 0 = off
_chat_hits: dict[str, list[float]] = {}


def _rate_limited(request: Request) -> bool:
    if CHAT_LIMIT <= 0:
        return False
    fwd = request.headers.get("x-forwarded-for", "")  # set by Vercel and most proxies
    ip = fwd.split(",")[0].strip() or (request.client.host if request.client else "?")
    now = time.time()
    hits = [t for t in _chat_hits.get(ip, []) if now - t < 60]
    if len(_chat_hits) > 5000:  # bound memory
        _chat_hits.clear()
    _chat_hits[ip] = hits + [now]
    return len(hits) >= CHAT_LIMIT


@app.post("/api/chat")
def api_chat(body: ChatIn, request: Request):
    if _rate_limited(request):
        raise HTTPException(429, "You're sending messages very quickly. Please wait a minute and try again.")
    _check(body.customer_id)
    t = time.time()
    r = agent.chat(body.customer_id, body.message.strip(), body.session_id, body.include_other_banks)
    # log engine, tools and latency only - never message content or amounts
    log.info("chat engine=%s tools=%s %.1fs", r.get("engine"), ",".join(r.get("tools", [])), time.time() - t)
    return ok(r)


@app.get("/")
def index():
    # no-cache: a redeploy is picked up on the next visit, on phones too
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"], include_in_schema=False)
def api_not_found(rest: str):
    """Unknown /api paths get a JSON 404 instead of falling through to the static files."""
    raise HTTPException(404, "Not found")


app.mount("/", StaticFiles(directory=WEB), name="web")


def _lan_ip() -> str | None:
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no packet is sent; this just picks the outgoing interface
            return s.getsockname()[0]
    except OSError:
        return None


if __name__ == "__main__":
    import uvicorn
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8931"))
    load_all()  # build / load the dataset before serving
    for c in customers():  # warm the analytics cache so the first screen is instant
        A.overview(c["id"])
    print(f"\n  Moneywise on this computer:  http://localhost:{port}")
    if host == "0.0.0.0" and (ip := _lan_ip()):
        print(f"  On your phone (same Wi-Fi):  http://{ip}:{port}")
    elif host != "0.0.0.0":
        print("  To open it on a phone, start with HOST=0.0.0.0")
    print(f"  AI coach: {agent.provider()}\n")
    uvicorn.run(app, host=host, port=port)
