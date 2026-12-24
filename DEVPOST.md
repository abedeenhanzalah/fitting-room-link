# Devpost entry (draft)

**Name:** Fitting Room Link
**Tagline:** One shareable link that lets shoppers see a small seller's clothes on themselves before they buy.
**Track:** Try-On Commerce
**Try it:** https://fitting-room-link.onrender.com
**Code:** https://github.com/abedeenhanzalah/fitting-room-link (MIT)
**Built with:** clothsy-ai, python, fastapi, httpx, pillow, numpy, javascript, html, css, render

## Inspiration
Plenty of small fashion sellers have no website. They post photos and take orders over chat. Store plugins
can't help them, and their customers have to guess how a kurta or a hoodie will look on them.

## What it does
- **Sellers** add a few product photos, name each item, and get one link to share.
- **Shoppers** open the link, confirm consent, add one photo, and tap any item to see it on themselves.
- Every result is captioned as AI-generated, with a button to flip back to the product photo.

## How we use the Clothsy AI try-on API
- `POST /images` uploads the shopper's photo **once**; its id is reused for every item they tap.
- `POST /tryons` starts each try-on with the garment image and a **descriptive title**, which the docs say
  improves placement. `GET /tryons/{id}` is polled by our server, so the API key never reaches the browser.
- The `Idempotency-Key` is derived from the photo and the garment, so the same pair is never charged twice.

## Built for accuracy and latency
- **Accuracy starts with the inputs.** Before a credit is spent we check the photo's size, framing, light
  and sharpness, and tell the shopper what to fix. Product photos are cropped and re-padded.
- **Latency is measured, not claimed.** The page shows a live timer and the median time. In our 9 completed
  test try-ons, 8 took 15 to 28 seconds. One took 39 seconds, when five were started together.
- **Repeats are nearly instant** and cost nothing. They are never counted in the published times.

## Challenges
- When we started five try-ons together, two were refused, below the documented limit. We added a
  server-side queue that waits refusals out, tested against a simulated API.
- A repeated try-on comes back as "success" without the image link, which broke our first deployment. We now
  fetch the link separately and have a test for it.

## Limitations
- Fit is a visual preview, not size advice. In one result, a kurta's hem came out slightly uneven.
- We have not measured how much each accuracy step improves results.
- On the free host, seller shops are cleared whenever the server restarts, and the first visit after a quiet
  spell can be slow. A real launch needs permanent storage.
- Daily and hourly caps protect the demo's credits.

## What's next
Permanent seller shops, whole outfits, and a per-seller count of which items are tried on most.

## Credits
Model and product photos: Pexels. The demo narration is a computer voice. Built with the help of an AI coding assistant.
