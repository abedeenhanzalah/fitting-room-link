# Fitting Room Link

A shareable virtual fitting room for small fashion sellers on Instagram and WhatsApp, built on the
[Clothsy AI try-on API](https://clothsyai.fabricvton.com/docs/api) for HackTheFashion Global'26
(track: **Try-On Commerce**).

Sellers upload a few product photos and get one link. Shoppers open it, add one photo (with consent),
and tap any item to see it on themselves. No website, app or plugin is needed.

## How it keeps try-ons fast and accurate
- **The shopper photo is uploaded once** (`POST /images`), and the `img_` id is reused for every garment.
- **Garments are uploaded once per 24 h** and cached by content hash.
- **Repeat taps are free and instant:** the `Idempotency-Key` is derived from (photo, garment), so the
  same pair can never start or bill a second try-on.
- **A server-side queue** holds back bursts of taps and waits out rate-limit refusals, so extra taps
  finish later instead of failing (`tests/test_queue.py`, run against a simulated API).
- **Spending limits:** a daily cap and a per-visitor hourly cap protect the API credits.
- **Inputs are checked before spending a credit:** resolution, portrait/full-length framing, exposure,
  backlight and blur are checked on the shopper photo, with plain-language advice.
- **Inputs are cleaned:** EXIF rotation is fixed, metadata (including GPS) is stripped, the long side is
  resized to 1,600 px, product photos are cropped to the garment and re-padded, and every request
  carries a descriptive **garment title**.
- **Latency is measured** per try-on and shown on the page (median and p90).

## Run locally
```
python -m venv .venv && .venv/Scripts/pip install fastapi uvicorn python-multipart pillow numpy httpx
set CLOTHSY_API_KEY=clothsy_live_...      (or put it in a .env file; never commit it)
.venv/Scripts/python -m uvicorn app.main:app --port 8790
```
Without a key, the app runs in **mock mode**, which sends nothing and costs no credits.

## Responsible use
Shoppers must confirm they are an adult and agree before a photo is uploaded. Photos go to Clothsy AI to
make the try-on. This app forgets them within about an hour (they are held in memory, never written to
disk), and Clothsy deletes uploads within 35 days. Every result is captioned "AI-generated try-on".

## Credits
The demo product and model photos come from [Pexels](https://www.pexels.com/license/) and are free to
use. Source links are in `app/demo/catalog.json`.

## Licence
Code: MIT (see LICENSE). Photos: Pexels licence.
