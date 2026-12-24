"""Record the demo video by driving the real app in headless Edge (Chrome DevTools Protocol).

usage: python tools/make_video.py BASE_URL OUT_DIR [SCENE ...]
Costs 2 try-on credits the first time (later runs within 24 h reuse them, so timings would not be real).
Waiting time is sped up on screen, with a visible label; the app's own timer shows the real seconds.
"""
import asyncio, base64, itertools, json, os, shutil, subprocess, sys, time, urllib.request, wave
import imageio_ffmpeg, websockets
from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE, OUT = sys.argv[1].rstrip("/"), os.path.abspath(sys.argv[2])
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WORK = os.path.join(OUT, "work"); ONLY = sys.argv[3:]           # e.g. "sell": re-record just these scenes and reuse the other clips
if not ONLY: shutil.rmtree(WORK, ignore_errors=True)
os.makedirs(WORK, exist_ok=True)
FF = imageio_ffmpeg.get_ffmpeg_exe()
EDGE = next(p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(p))
W, H, SPEED = 1280, 720, 5
D = lambda *p: os.path.join(ROOT, *p)
F = lambda n, b=False: ImageFont.truetype("C:/Windows/Fonts/" + ("segoeuib.ttf" if b else "segoeui.ttf"), n)

SAY = {
 "title": "Buying clothes from a small online seller means guessing how they will look on you. Fitting Room Link fixes that with one shareable link, built on the Clothsy A I try-on A P I.",
 "sell": "A seller picks a few product photos, names each item, and gets a link to share with customers. No website and no app are needed. Photos are cropped and cleaned automatically.",
 "check": "The shopper gives consent and adds one photo. We check it before spending a credit. This one is blurry, so the app says so. A sharp, full length photo passes.",
 "try": "Now tap anything. The photo is uploaded to Clothsy once and reused for every item, and each garment is sent with a descriptive title to help placement. Extra taps wait in a queue instead of failing. The timer shows the real time; we have sped up the wait.",
 "again": "If the shopper comes back with the same photo, a finished try-on appears straight away, and no second credit is used.",
 "more": "Here are two more live results. The rope belt, the ruffled sleeves and the embroidery all carry over.",
 "end": "Most of our test try-ons took fifteen to thirty seconds. The code is open source. Fitting Room Link: see it on you, before you buy.",
}

def tts(name):
    path = os.path.join(WORK, name + ".wav")
    ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          "try { $s.SelectVoice('Microsoft Zira Desktop') } catch {}; "
          f"$s.SetOutputToWaveFile('{path}'); $s.Speak([Console]::In.ReadToEnd()); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], input=SAY[name], text=True, check=True, timeout=120)
    with wave.open(path) as w: return path, w.getnframes() / w.getframerate()

def card(name, title, lines, small=""):
    im = Image.new("RGB", (W, H), "#faf6f1"); d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 14], fill="#b4462f"); d.text((80, 170), title, font=F(72, True), fill="#1f1a17")
    for i, l in enumerate(lines): d.text((80, 300 + i * 56), l, font=F(36), fill="#1f1a17")
    d.text((80, 620), small, font=F(24), fill="#6f655d")
    p = os.path.join(WORK, name + ".png"); im.save(p); return p

def more_card():
    im = Image.new("RGB", (W, H), "#faf6f1"); d = ImageDraw.Draw(im)
    for i, (item, label) in enumerate((("item06", "Olive summer dress"), ("item07", "Embroidered kurta"))):
        x = 50 + i * 610
        for j, (p, cap) in enumerate(((D("app", "demo", item + ".jpg"), "Product photo"), (D("data", "results", f"woman_{item}.jpg"), "AI-generated try-on"))):
            t = Image.open(p).convert("RGB"); t.thumbnail((275, 520))
            im.paste(t, (x + j * 290, 80)); d.text((x + j * 290, 612), cap, font=F(22), fill="#6f655d")
        d.text((x, 30), label, font=F(28, True), fill="#1f1a17")
    p = os.path.join(WORK, "more.png"); im.save(p); return p

class Browser:
    def __init__(self): self.ids, self.wait, self.frames, self.marks, self.fast = itertools.count(1), {}, [], {}, []
    async def open(self):
        self.proc = subprocess.Popen([EDGE, "--headless=new", "--remote-debugging-port=9337", f"--window-size={W},{H}",
            "--hide-scrollbars", "--no-first-run", f"--user-data-dir={os.path.join(WORK, 'profile')}", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9337/json")); break
            except Exception: await asyncio.sleep(0.5)
        url = next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]
        self.ws = await websockets.connect(url, max_size=None); self.reader = asyncio.create_task(self._read())
        await self("Page.enable"); await self("DOM.enable")
        await self("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)
        await self("Page.startScreencast", format="jpeg", quality=88, everyNthFrame=2)
    async def _read(self):
        async for raw in self.ws:
            m = json.loads(raw)
            if "id" in m: self.wait.pop(m["id"]).set_result(m)
            elif m.get("method") == "Page.screencastFrame":
                p = m["params"]; n = os.path.join(WORK, f"f{len(self.frames):05d}.jpg")
                open(n, "wb").write(base64.b64decode(p["data"])); self.frames.append((time.time(), n))
                asyncio.create_task(self("Page.screencastFrameAck", sessionId=p["sessionId"]))
    async def __call__(self, method, **params):
        i = next(self.ids); fut = self.wait[i] = asyncio.get_running_loop().create_future()
        await self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        r = await asyncio.wait_for(fut, 60)
        if "error" in r: raise RuntimeError(f"{method}: {r['error']}")
        return r["result"]
    async def js(self, code):
        r = await self("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r: raise RuntimeError(str(r["exceptionDetails"])[:300])
        return r["result"].get("value")
    async def until(self, code, secs=30):
        for _ in range(int(secs * 5)):
            if await self.js(code): return
            await asyncio.sleep(0.2)
        raise TimeoutError(code)
    async def go(self, path, ready): await self("Page.navigate", url=BASE + path); await asyncio.sleep(0.8); await self.until(ready)
    async def files(self, sel, paths):
        doc = await self("DOM.getDocument"); n = await self("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector=sel)
        await self("DOM.setFileInputFiles", nodeId=n["nodeId"], files=paths)
    async def click(self, expr):
        await self.js(f"(()=>{{const e={expr}; e.style.outline='4px solid #f3a712';}})()"); await asyncio.sleep(0.7)
        await self.js(f"(()=>{{const e={expr}; e.style.outline=''; e.click();}})()"); await asyncio.sleep(0.5)

BADGE = "(()=>{const b=document.createElement('div');b.id='vb';b.textContent='Waiting time sped up %dx. The timer shows real seconds.';b.style.cssText='position:fixed;top:14px;left:50%%;transform:translateX(-50%%);background:#1f1a17;color:#fff;padding:8px 18px;border-radius:99px;font:600 17px system-ui;z-index:99';document.body.append(b)})()" % SPEED

async def record():
    man, blur = D("data", "people", "model_man.jpg"), os.path.join(WORK, "blurry.jpg")
    Image.open(man).filter(ImageFilter.GaussianBlur(9)).save(blur)
    b = Browser(); await b.open(); info = {}
    try:
        async def scene(name, coro):   # b.t0 may be moved later by the scene to skip loading
            b.t0 = time.time(); await coro; await asyncio.sleep(1.2); b.marks[name] = (b.t0, time.time())
        async def sell():
            await b.go("/sell", "!!document.querySelector('#files')"); b.t0 = time.time() + 0.3; await asyncio.sleep(1)  # skip browser start-up
            await b.js("document.querySelector('[name=name]').value=\"Meera's Closet\""); await asyncio.sleep(0.8)
            await b.files("#files", [D("app", "demo", f"item{i}.jpg") for i in ("01", "04", "05")]); await asyncio.sleep(1)
            for i, t in enumerate(("Orange cotton t-shirt", "Dusty rose hoodie", "Yellow shirt dress")):
                await b.js(f"document.querySelectorAll('#rows input')[{i}].value='{t}'"); await asyncio.sleep(0.6)
            await b.click("document.querySelector('#f button')"); await b.until("!document.querySelector('#share').hidden")
            await b.js("document.querySelector('#share').scrollIntoView({behavior:'smooth',block:'center'})"); await asyncio.sleep(2)
        async def photo(path, want):
            await b.files("#photo", [path]); await b.until(f"/{want}/.test(document.querySelector('#checks').innerText)")
        async def check():
            await b.go("/", "document.querySelectorAll('.item').length>0"); await asyncio.sleep(1.5)
            await b.click("document.querySelector('#consent')"); await photo(blur, "Ready"); await asyncio.sleep(3)
            info["blurry"] = await b.js("document.querySelector('#checks').innerText")
            await b.js("document.querySelector('#checks').innerHTML=''"); await photo(man, "Ready"); await asyncio.sleep(2)
            info["sharp"] = await b.js("document.querySelector('#checks').innerText")
        card_js = lambda i: f"document.querySelectorAll('.item')[{i}]"
        async def tap():
            await b.js("window.scrollTo({top:document.querySelector('#grid').offsetTop-12,behavior:'smooth'})"); await asyncio.sleep(1)
            for i in (2, 3): await b.click(card_js(i) + ".querySelector('.try')")
            await asyncio.sleep(1.5); await b.js(BADGE); t = time.time()
            await b.until(f"[2,3].every(i=>document.querySelectorAll('.item')[i].querySelector('.note').textContent)", 200)
            b.fast.append((t, time.time())); await b.js("document.querySelector('#vb').remove()"); await asyncio.sleep(3)
            info["first"] = await b.js("[2,3].map(i=>document.querySelectorAll('.item')[i].querySelector('.note').textContent)")
            await b.click(card_js(2) + ".querySelector('.flip')"); await asyncio.sleep(1.2); await b.click(card_js(2) + ".querySelector('.flip')")
        async def again():
            await b.go("/", "document.querySelectorAll('.item').length>0"); await b.js("document.querySelector('#consent').click()")
            await photo(man, "Ready"); await b.js("window.scrollTo({top:document.querySelector('#grid').offsetTop-12,behavior:'smooth'})"); await asyncio.sleep(1)
            await b.click(card_js(2) + ".querySelector('.try')"); await b.until(card_js(2) + ".querySelector('.note').textContent"); await asyncio.sleep(2)
            info["again"] = await b.js(card_js(2) + ".querySelector('.note').textContent")
        for n, c in (("sell", sell), ("check", check), ("try", tap), ("again", again)):
            if not ONLY or n in ONLY: await scene(n, c())
    finally:
        b.proc.terminate()
    return b, info

def clip(b, name):
    """Turn a scene's screencast frames into a constant-rate silent clip, speeding up marked waits."""
    a, z = b.marks[name]; fr = [f for f in b.frames if a <= f[0] <= z]
    prev = [f for f in b.frames if f[0] < a]
    if name != "sell" and prev: fr.insert(0, (a, prev[-1][1]))
    def played(t): return t - a - sum((min(t, e) - s) * (1 - 1 / SPEED) for s, e in b.fast if a <= s < t)
    lst = os.path.join(WORK, name + ".txt")
    with open(lst, "w") as fh:
        for (t, p), nxt in zip(fr, [f[0] for f in fr[1:]] + [z]): fh.write(f"file '{p}'\nduration {max(played(nxt) - played(t), 0.001):.4f}\n")
        fh.write(f"file '{fr[-1][1]}'\n")
    return ["-f", "concat", "-safe", "0", "-i", lst], played(z)

def main():
    b, info = asyncio.run(record())
    stills = {"title": card("title", "Fitting Room Link", ["One link. One photo.", "See it on you before you buy."], "HackTheFashion Global'26  ·  Try-On Commerce  ·  built on the Clothsy AI try-on API"),
              "more": more_card(),
              "end": card("end", "See it on you, before you buy", ["Photo uploaded once, reused for every item", "Garment title sent with every request", "Bursts queue; repeats are free"], "github.com/abedeenhanzalah/fitting-room-link   ·   Photos: Pexels")}
    segs, total = [], 0
    for name in ("title", "sell", "check", "try", "again", "more", "end"):
        if ONLY and name not in ONLY:
            segs.append(os.path.join(WORK, name + ".mp4")); continue
        wav, secs = tts(name)
        src, vis = (["-loop", "1", "-i", stills[name]], 0) if name in stills else clip(b, name)
        dur = max(secs + 0.6, vis); total += dur; out = os.path.join(WORK, name + ".mp4")
        vf = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30" + ("" if name in stills else ",tpad=stop_mode=clone:stop_duration=60")
        subprocess.run([FF, "-y", "-loglevel", "error", *src, "-i", wav, "-vf", vf, "-af", "apad", "-t", f"{dur:.2f}",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", out], check=True)
        segs.append(out); print(f"{name}: {dur:.1f}s")
    lst = os.path.join(WORK, "all.txt"); open(lst, "w").write("".join(f"file '{s}'\n" for s in segs))
    final = os.path.join(OUT, "fitting_room_demo.mp4")
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", final], check=True)
    print(json.dumps(info, indent=1)); print(final, f"{total:.0f}s", "(re-recorded scenes only)" if ONLY else "OK" if 60 <= total <= 180 else "OUTSIDE 1-3 min")

main()
