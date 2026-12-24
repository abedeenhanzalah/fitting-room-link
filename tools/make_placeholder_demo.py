"""Placeholder demo catalogue (flat garment drawings) for offline/mock testing only.
Replace with real product photos before the demo video."""
import json, os
from PIL import Image, ImageDraw
out = os.path.join(os.path.dirname(__file__), "..", "app", "demo")
os.makedirs(out, exist_ok=True)
items = [("Red cotton t-shirt", (190, 45, 45), "tee"), ("Navy denim jacket", (40, 60, 110), "jacket"),
         ("Mustard kurti", (215, 160, 40), "kurti"), ("Green summer dress", (60, 130, 80), "dress")]
meta = {"name": "Demo Boutique", "items": []}
for i, (title, col, kind) in enumerate(items):
    im = Image.new("RGB", (900, 1200), (248, 246, 242)); d = ImageDraw.Draw(im)
    if kind in ("tee", "jacket"):
        d.polygon([(250, 250), (370, 200), (530, 200), (650, 250), (780, 420), (680, 480), (640, 400), (640, 1000), (260, 1000), (260, 400), (220, 480), (120, 420)], fill=col)
        d.ellipse([400, 170, 500, 250], fill=(248, 246, 242))
        if kind == "jacket": d.line([(450, 250), (450, 1000)], fill=(220, 220, 220), width=6)
    else:
        d.polygon([(330, 200), (570, 200), (620, 420), (760, 1080), (140, 1080), (280, 420)], fill=col)
        d.ellipse([400, 170, 500, 250], fill=(248, 246, 242))
    fn = f"item{i:02d}.jpg"; im.save(os.path.join(out, fn), quality=90)
    meta["items"].append({"id": f"item{i:02d}", "title": title, "file": fn})
json.dump(meta, open(os.path.join(out, "catalog.json"), "w"), indent=1)
print("placeholder demo written")
