"""Fitting Room Link: a shareable virtual fitting room for small fashion sellers.

A seller uploads a few product photos and gets a link to share with customers.
A shopper opens the link, adds one photo (with consent) and taps items to see them on.

Run:  uvicorn app.main:app --port 8790     (CLOTHSY_API_KEY in env or .env; without a key it runs in mock mode)
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import re
import secrets
import statistics
import time
import uuid

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageDraw

from .clothsy import Clothsy, ClothsyError, idem_key, load_key
from .imaging import load, person_checks, to_jpeg, trim_garment

ROOT = os.path.dirname(__file__)
DATA = os.environ.get("FRL_DATA", os.path.join(os.path.dirname(ROOT), "data"))
CATALOGS = os.path.join(DATA, "catalogs")
os.makedirs(CATALOGS, exist_ok=True)

KEY = load_key()
api = Clothsy(KEY) if KEY else None
MODE = "live" if api else "mock"

log = logging.getLogger("uvicorn.error")
app = FastAPI(title="Fitting Room Link")
app.mount("/static", StaticFiles(directory=os.path.join(ROOT, "static")), name="static")

persons: dict[str, dict] = {}     # pid -> {"jpeg": bytes, "img_id": str|None}
tryons: dict[str, dict] = {}      # tid -> state
latencies: list[float] = []       # seconds, successful live try-ons only
cache_hits = 0
MAX_UPLOAD = 15 * 1024 * 1024
PHOTO_TTL = 3600                  # forget shopper photos after an hour
RESULT_TTL = 23 * 3600            # Clothsy result links die after 24 h, so never reuse older ones
DAILY_CAP = int(os.environ.get("FRL_DAILY_CAP", "40"))      # hard stop on credits per rolling day
PER_VISITOR = int(os.environ.get("FRL_PER_VISITOR", "12"))  # try-ons per visitor per hour
RETRY_WAIT = 5.0
POLL_WAIT = 2.0
starts: list[tuple[float, str]] = []                         # (time, visitor)


def prune():
    now = time.time()
    for k in [k for k, v in persons.items() if now - v["ts"] > PHOTO_TTL]:
        del persons[k]
    for k in [k for k, v in tryons.items() if now - v["t0"] > RESULT_TTL]:
        del tryons[k]
    starts[:] = [x for x in starts if now - x[0] < 86400]


def spend_guard(visitor: str):
    now = time.time()
    if len(starts) >= DAILY_CAP:
        raise HTTPException(429, "Today's demo try-ons are used up. Please come back tomorrow.")
    if sum(1 for t, v in starts if v == visitor and now - t < 3600) >= PER_VISITOR:
        raise HTTPException(429, "You've reached the hourly try-on limit. Please try again later.")
    starts.append((now, visitor))


# ----------------------------------------------------------------------------- catalogs
def _catalog_dirs():
    yield os.path.join(ROOT, "demo")          # bundled demo catalog (slug "demo")
    yield CATALOGS


def catalog_path(slug: str) -> str:
    if not re.fullmatch(r"[a-z0-9-]{3,40}", slug):
        raise HTTPException(404, "no such catalog")
    if slug == "demo":
        return os.path.join(ROOT, "demo")
    p = os.path.join(CATALOGS, slug)
    if not os.path.isdir(p):
        raise HTTPException(404, "no such catalog")
    return p


def read_catalog(slug: str) -> dict:
    p = catalog_path(slug)
    meta = json.load(open(os.path.join(p, "catalog.json"), encoding="utf-8"))
    for it in meta["items"]:
        it["img"] = f"/media/{slug}/{it['file']}"
    return meta


@app.get("/api/catalog/{slug}")
def get_catalog(slug: str):
    return read_catalog(slug)


@app.post("/api/catalog")
async def create_catalog(name: str = Form(...), titles: list[str] = Form(...), files: list[UploadFile] = File(...)):
    if not (1 <= len(files) <= 24) or len(files) != len(titles):
        raise HTTPException(400, "send 1-24 product photos, each with a title")
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "shop"
    slug = f"{slug}-{secrets.token_hex(3)}"
    p = os.path.join(CATALOGS, slug)
    os.makedirs(p)
    items = []
    for i, (f, title) in enumerate(zip(files, titles)):
        raw = await f.read()
        if len(raw) > MAX_UPLOAD:
            raise HTTPException(413, "photo too large")
        img = trim_garment(load(raw))
        fn = f"item{i:02d}.jpg"
        open(os.path.join(p, fn), "wb").write(to_jpeg(img))
        items.append({"id": f"item{i:02d}", "title": title.strip()[:120] or f"Item {i + 1}", "file": fn})
    json.dump({"name": name.strip()[:60], "items": items}, open(os.path.join(p, "catalog.json"), "w", encoding="utf-8"))
    return {"slug": slug, "url": f"/c/{slug}"}


@app.get("/media/{slug}/{file}")
def media(slug: str, file: str):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(jpg|jpeg|png)", file):
        raise HTTPException(404)
    path = os.path.join(catalog_path(slug), file)
    if not os.path.exists(path):
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=86400"})


# ----------------------------------------------------------------------------- shopper photo
@app.post("/api/person")
async def person(file: UploadFile = File(...), consent: bool = Form(False)):
    if not consent:
        raise HTTPException(403, "Please confirm you are an adult and agree to your photo being processed.")
    prune()
    raw = await file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "That photo is too large. Use one under 15 MB.")
    try:
        img = load(raw)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "That file isn't a photo we can read. Use a JPEG or PNG.")
    checks = person_checks(img)
    blocked = any(c["level"] == "block" for c in checks)
    jpeg = to_jpeg(img)
    pid = hashlib.sha256(jpeg).hexdigest()[:32]
    persons[pid] = {"jpeg": jpeg, "img_id": None, "ts": time.time()}
    if not blocked and api:
        try:
            persons[pid]["img_id"] = await api.upload(jpeg)        # once; reused for every garment
        except ClothsyError as e:
            raise HTTPException(e.status if e.status < 500 else 502, e.message or e.code)
    return {"pid": pid, "checks": checks, "blocked": blocked, "size": img.size}


# ----------------------------------------------------------------------------- try-ons
def _garment(slug: str, item_id: str) -> tuple[bytes, str]:
    meta = read_catalog(slug)
    it = next((x for x in meta["items"] if x["id"] == item_id), None)
    if not it:
        raise HTTPException(404, "no such item")
    return open(os.path.join(catalog_path(slug), it["file"]), "rb").read(), it["title"]


@app.post("/api/tryon")
async def start_tryon(body: dict, request: Request):
    global cache_hits
    prune()
    pid, slug, item = body.get("pid"), body.get("slug", "demo"), body.get("item")
    if pid not in persons:
        raise HTTPException(400, "Add your photo first.")
    gbytes, title = _garment(slug, item)
    ghash = hashlib.sha256(gbytes).hexdigest()
    key = idem_key(pid, ghash)
    # Same person + same garment -> same try-on (no second credit, instant answer).
    for tid, t in tryons.items():
        if t["key"] == key and t["status"] in ("queued", "pending", "success"):
            cache_hits += 1
            return {"tid": tid, "cached": True}
    if api:
        spend_guard(request.client.host if request.client else "?")
    tid = uuid.uuid4().hex
    tryons[tid] = {"key": key, "status": "queued", "t0": time.time(), "result": None, "msg": None,
                   "title": title, "pid": pid, "slug": slug, "item": item, "remote": None}
    if api:
        asyncio.create_task(_run_live(tid, gbytes))
    else:
        tryons[tid]["status"] = "pending"
        asyncio.get_running_loop().call_later(2.5, lambda: tryons[tid].update(status="success", result=f"/api/mock/{tid}.jpg"))
    return {"tid": tid, "cached": False}


# In testing, a burst of starts was refused with 429 well before the documented 12 per minute.
# The cause is not documented, so we keep few in flight and wait refusals out instead of failing.
INFLIGHT = asyncio.Semaphore(int(os.environ.get("FRL_MAX_INFLIGHT", "3")))


async def _run_live(tid: str, gbytes: bytes):
    global cache_hits
    t = tryons[tid]
    img_id = persons[t["pid"]]["img_id"]
    async with INFLIGHT:
        t["status"] = "pending"
        try:
            gid = await api.upload(gbytes)
            deadline = time.time() + 180
            while True:                                   # start, waiting out rate limits
                try:
                    out = await api.start(img_id, gid, t["title"], t["key"])
                    break
                except ClothsyError as e:
                    if e.code == "RATE_LIMITED" and time.time() < deadline:
                        t["status"] = "queued"
                        await asyncio.sleep(RETRY_WAIT)
                        t["status"] = "pending"
                        continue
                    raise
            t["remote"] = out["id"]
            # A replayed start answers "success" WITHOUT resultUrl, so read the try-on until the link is there.
            # It was made earlier, so it is a repeat: never count it as a try-on time.
            replayed = out.get("status") == "success"
            if replayed and not out.get("resultUrl"):
                out = await api.get(t["remote"])
            while not (out.get("status") == "failed" or out.get("resultUrl")) and time.time() < deadline:
                await asyncio.sleep(POLL_WAIT)
                out = await api.get(t["remote"])
            if out.get("resultUrl"):
                t.update(status="success", result=out["resultUrl"])
                if replayed:
                    t["replayed"] = True
                    cache_hits += 1
                else:
                    latencies.append(time.time() - t["t0"])
            elif out.get("status") == "failed":
                t.update(status="failed", msg=out.get("message") or "Try-on did not finish. No credit was used.")
            else:
                t.update(status="failed", msg="This is taking too long. Please try again.")
        except ClothsyError as e:
            msg = {"INSUFFICIENT_CREDITS": "The demo's try-on credits are used up for now.",
                   "PERSON_PHOTO_REJECTED": "Please use a clear photo of just one adult.",
                   "GARMENT_REJECTED": "This item can't be tried on virtually."}.get(e.code, e.message or e.code)
            t.update(status="failed", msg=msg)
        except Exception:  # noqa: BLE001
            log.exception("try-on failed unexpectedly")
            t.update(status="failed", msg="Something went wrong. Please try again.")


@app.get("/api/tryon/{tid}")
async def poll_tryon(tid: str):
    t = tryons.get(tid)
    if not t:
        raise HTTPException(404)
    return {"status": t["status"], "result": t["result"], "msg": t["msg"], "replayed": t.get("replayed", False),
            "elapsed": round(time.time() - t["t0"], 1)}


@app.get("/api/mock/{tid}.jpg")
def mock_image(tid: str):
    t = tryons.get(tid)
    if not t:
        raise HTTPException(404)
    base = Image.open(io.BytesIO(persons[t["pid"]]["jpeg"])).convert("RGB")
    g = Image.open(os.path.join(catalog_path(t["slug"]), next(
        x["file"] for x in read_catalog(t["slug"])["items"] if x["id"] == t["item"]))).convert("RGB")
    g.thumbnail((base.width // 2, base.height // 2))
    base.paste(g, (base.width - g.width - 10, 10))
    d = ImageDraw.Draw(base)
    d.rectangle([0, base.height - 46, base.width, base.height], fill=(0, 0, 0))
    d.text((12, base.height - 36), "MOCK MODE: no API key, nothing was sent", fill=(255, 255, 255))
    buf = io.BytesIO()
    base.save(buf, "JPEG", quality=85)
    return Response(buf.getvalue(), media_type="image/jpeg")


@app.get("/api/stats")
async def stats():
    lat = sorted(latencies)
    p90 = lat[min(len(lat) - 1, int(0.9 * len(lat)))] if lat else None
    return {"mode": MODE, "tryons": len(tryons), "completed": len(lat), "cache_hits": cache_hits,
            "median_s": round(statistics.median(lat), 1) if lat else None, "p90_s": round(p90, 1) if p90 else None,
            "credits": await api.credits() if api else None}


# ----------------------------------------------------------------------------- pages
@app.get("/")
@app.get("/c/{slug}")
def shop_page(slug: str = "demo"):
    return FileResponse(os.path.join(ROOT, "static", "index.html"))


@app.get("/sell")
def sell_page():
    return FileResponse(os.path.join(ROOT, "static", "sell.html"))
