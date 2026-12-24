"""Build the bundled demo catalogue from Pexels photos (free to use under the Pexels licence)."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.imaging import load, to_jpeg, trim_garment

SRC = os.path.join(os.path.dirname(__file__), "..", "data", "stock")
OUT = os.path.join(os.path.dirname(__file__), "..", "app", "demo")
ITEMS = [
    ("12039633", "White cotton crew-neck t-shirt"),
    ("8148577", "Orange cotton t-shirt"),
    ("9558761", "Pink oversized t-shirt"),
    ("9594952", "Sage green button-down shirt"),
    ("6786666", "Dusty rose hoodie"),
    ("39457811", "Yellow sleeveless shirt dress"),
    ("39457809", "Olive green summer dress with rope belt"),
    ("8771006", "Yellow embroidered cotton kurta"),
]
for f in os.listdir(OUT):
    os.remove(os.path.join(OUT, f))
meta = {"name": "Demo Boutique", "items": []}
for i, (pid, title) in enumerate(ITEMS):
    img = trim_garment(load(open(os.path.join(SRC, f"p{pid}.jpg"), "rb").read()))
    fn = f"item{i:02d}.jpg"
    open(os.path.join(OUT, fn), "wb").write(to_jpeg(img, 88))
    meta["items"].append({"id": f"item{i:02d}", "title": title, "file": fn,
                          "credit": f"https://www.pexels.com/photo/{pid}/"})
json.dump(meta, open(os.path.join(OUT, "catalog.json"), "w"), indent=1)
print("demo catalogue:", len(meta["items"]), "items")
