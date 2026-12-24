"""Async Clothsy AI try-on client: uploads, try-ons, polling, rate limiting, retries.

Design choices for latency and cost:
  * the shopper photo is uploaded ONCE and its img_ id reused for every garment (upload is free);
  * garment images are uploaded once per 24 h and cached by content hash;
  * the Idempotency-Key is derived from (person hash, garment hash), so a repeated tap never
    starts or bills a second try-on: Clothsy returns the earlier one;
  * a token bucket keeps us under 12 try-on starts / minute instead of hitting 429s.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import time
from dataclasses import dataclass

import httpx

BASE = "https://api.clothsyai.fabricvton.com/api/v1"


def load_key() -> str | None:
    key = os.environ.get("CLOTHSY_API_KEY")
    if key:
        return key.strip()
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8-sig"):
            if line.strip().startswith("CLOTHSY_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


class ClothsyError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message = status, code, message


class TokenBucket:
    """At most `rate` starts per `per` seconds, waiting instead of failing."""

    def __init__(self, rate: int = 11, per: float = 60.0):
        self.rate, self.per = rate, per
        self.stamps: list[float] = []
        self.lock = asyncio.Lock()

    async def take(self):
        async with self.lock:
            while True:
                now = time.monotonic()
                self.stamps = [t for t in self.stamps if now - t < self.per]
                if len(self.stamps) < self.rate:
                    self.stamps.append(now)
                    return
                await asyncio.sleep(self.per - (now - self.stamps[0]) + 0.05)


@dataclass
class Upload:
    id: str
    expires: float


class Clothsy:
    def __init__(self, key: str):
        self.http = httpx.AsyncClient(base_url=BASE, headers={"Authorization": f"Bearer {key}"}, timeout=60)
        self.bucket = TokenBucket()
        self.uploads: dict[str, Upload] = {}   # content sha256 -> img id

    async def _req(self, method: str, path: str, *, retries: int = 4, **kw) -> dict:
        delay = 1.5
        for attempt in range(retries):
            r = await self.http.request(method, path, **kw)
            if r.status_code < 400:
                return r.json()
            try:
                err = r.json()
            except Exception:  # noqa: BLE001
                err = {"error": r.text[:200], "code": "HTTP_ERROR"}
            if r.status_code in (429, 500, 502, 503) and attempt < retries - 1:
                await asyncio.sleep(float(r.headers.get("Retry-After") or delay))
                delay *= 2
                continue
            raise ClothsyError(r.status_code, err.get("code", "ERROR"), err.get("error", ""))
        raise ClothsyError(599, "GAVE_UP", "retries exhausted")

    async def upload(self, jpeg: bytes) -> str:
        h = hashlib.sha256(jpeg).hexdigest()
        u = self.uploads.get(h)
        if u and u.expires - time.time() > 600:          # keep a 10-minute safety margin
            return u.id
        out = await self._req("POST", "/images", files={"file": ("photo.jpg", jpeg, "image/jpeg")})
        self.uploads[h] = Upload(out["id"], time.time() + 23.5 * 3600)
        return out["id"]

    async def start(self, person_id: str, garment_id: str, title: str, idem: str) -> dict:
        await self.bucket.take()
        body = {"personImageId": person_id, "garmentImageId": garment_id, "consent": True}
        if title:
            body["title"] = title[:120]
        return await self._req("POST", "/tryons", json=body, headers={"Idempotency-Key": idem})

    async def get(self, tryon_id: str) -> dict:
        return await self._req("GET", f"/tryons/{tryon_id}")

    async def credits(self) -> int | None:
        try:
            return (await self._req("GET", "/account")).get("credits")
        except ClothsyError:
            return None


def idem_key(person_hash: str, garment_hash: str) -> str:
    return "frl_" + hashlib.sha256(f"{person_hash}:{garment_hash}".encode()).hexdigest()[:48]
