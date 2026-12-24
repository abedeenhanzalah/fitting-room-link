"""Queue and spending limits against a simulated Clothsy (no network, no credits)."""
import asyncio, os, sys, tempfile, time
os.environ["FRL_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import httpx
from app import main
from app.clothsy import ClothsyError


class Fake:
    """Refuses a start with 429 whenever more than `cap` are running."""
    def __init__(self, cap): self.cap, self.jobs, self.peak, self.refused, self.started = cap, {}, 0, 0, 0
    def running(self): return sum(time.time() < e for e in self.jobs.values())
    async def upload(self, b): return "img_x"
    async def start(self, p, g, title, key):
        if self.running() >= self.cap:
            self.refused += 1
            raise ClothsyError(429, "RATE_LIMITED", "Too many try-ons started.")
        self.started += 1; self.jobs[key] = time.time() + 0.3
        self.peak = max(self.peak, self.running())
        return {"id": key, "status": "pending"}
    async def get(self, k): return {"status": "success", "resultUrl": "u"} if time.time() >= self.jobs[k] else {"status": "pending"}
    async def credits(self): return 0


async def run(cap, n=6, repeat=False):
    fake = main.api = Fake(cap)
    main.RETRY_WAIT = main.POLL_WAIT = 0.05
    main.INFLIGHT = asyncio.Semaphore(3)
    main.tryons.clear(); main.starts.clear()
    main.persons["p"] = {"jpeg": b"", "img_id": "img_p", "ts": time.time()}
    codes, seen, tids = [], set(), []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://t") as c:
        for i in range(n):
            r = await c.post("/api/tryon", json={"pid": "p", "item": f"item{0 if repeat else i:02d}"})
            codes.append(r.status_code)
            if r.status_code == 200: tids.append(r.json()["tid"])
        for _ in range(200):
            st = [(await c.get(f"/api/tryon/{t}")).json()["status"] for t in tids]
            seen |= set(st)
            if all(s in ("success", "failed") for s in st): break
            await asyncio.sleep(0.02)
    return fake, codes, seen, st


def test_burst_queues_and_all_succeed():
    fake, _, seen, st = asyncio.run(run(cap=3))
    assert st == ["success"] * 6 and "queued" in seen and fake.peak <= 3

def test_refusals_are_waited_out():
    fake, _, _, st = asyncio.run(run(cap=1))
    assert st == ["success"] * 6 and fake.refused > 0

def test_repeat_tap_starts_once():
    fake, _, _, _ = asyncio.run(run(cap=3, repeat=True))
    assert fake.started == 1

def test_visitor_and_daily_caps():
    main.PER_VISITOR = 4
    assert asyncio.run(run(cap=3))[1] == [200] * 4 + [429] * 2
    main.PER_VISITOR, main.DAILY_CAP = 99, 2
    assert asyncio.run(run(cap=3))[1] == [200] * 2 + [429] * 4

def test_replayed_tryon_without_link_still_shows_result():
    """After a restart, Clothsy recognises the pair and replies "success" with no resultUrl."""
    async def go():
        fake = main.api = Fake(3)
        async def replay(p, g, title, key):
            fake.jobs[key] = 0
            return {"id": key, "status": "success", "pollUrl": "/x"}
        fake.start = replay
        main.PER_VISITOR, main.DAILY_CAP = 99, 99
        main.INFLIGHT = asyncio.Semaphore(3); main.tryons.clear(); main.starts.clear()
        main.persons["p"] = {"jpeg": b"", "img_id": "i", "ts": time.time()}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://t") as c:
            tid = (await c.post("/api/tryon", json={"pid": "p", "item": "item00"})).json()["tid"]
            await asyncio.sleep(0.2)
            return (await c.get(f"/api/tryon/{tid}")).json()
    main.latencies.clear()
    r = asyncio.run(go())
    assert (r["status"], r["result"], r["replayed"]) == ("success", "u", True)
    assert main.latencies == []          # a repeat must not flatter the published try-on time
