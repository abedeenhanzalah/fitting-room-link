const slug = location.pathname.startsWith("/c/") ? location.pathname.split("/")[2] : "demo";
let pid = null, blocked = true;
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function loadCatalog() {
  const r = await fetch(`/api/catalog/${slug}`);
  if (!r.ok) { $("#grid").innerHTML = `<p>This fitting room link doesn't exist.</p>`; return; }
  const cat = await r.json();
  $("#shop-name").textContent = cat.name;
  document.title = `${cat.name}: Fitting Room`;
  $("#grid").innerHTML = cat.items.map((it) => `
    <article class="card item" data-id="${esc(it.id)}">
      <div class="frame">
        <img class="product" src="${esc(it.img)}" alt="${esc(it.title)}" loading="lazy">
        <img class="result" alt="" hidden>
        <div class="busy" hidden><div class="spin"></div><span class="timer">0.0 s</span></div>
      </div>
      <div class="body">
        <h3>${esc(it.title)}</h3>
        <div class="row">
          <button class="primary try">Try on</button>
          <button class="flip" hidden>Show product</button>
        </div>
        <p class="note muted"></p>
      </div>
    </article>`).join("");
}

$("#photo").addEventListener("change", async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  if (!$("#consent").checked) { alert("Please tick the consent box first."); e.target.value = ""; return; }
  $("#me-img").src = URL.createObjectURL(f);
  $("#me-preview").hidden = false;
  $("#checks").innerHTML = `<li class="info">Checking your photo…</li>`;
  const fd = new FormData();
  fd.append("file", f);
  fd.append("consent", "true");
  const r = await fetch("/api/person", { method: "POST", body: fd });
  const out = await r.json();
  if (!r.ok) { $("#checks").innerHTML = `<li class="block">${esc(out.detail)}</li>`; return; }
  pid = out.pid; blocked = out.blocked;
  $("#checks").innerHTML = out.checks.length
    ? out.checks.map((c) => `<li class="${c.level}">${esc(c.msg)}</li>`).join("")
    : `<li class="ok">Looks great: sharp, well lit and full-length.</li>`;
  if (!blocked) $("#checks").insertAdjacentHTML("beforeend", `<li class="ok">Ready. Tap any item.</li>`);
});

$("#grid").addEventListener("click", async (e) => {
  const card = e.target.closest(".item");
  if (!card) return;
  if (e.target.classList.contains("flip")) {
    const res = card.querySelector(".result"), prod = card.querySelector(".product");
    const showingResult = !res.hidden;
    res.hidden = showingResult; prod.hidden = !showingResult;
    e.target.textContent = showingResult ? "Show me in it" : "Show product";
    return;
  }
  if (!e.target.classList.contains("try")) return;
  if (!pid) { $("#me").scrollIntoView({ behavior: "smooth" }); alert("Add your photo first."); return; }
  if (blocked) { alert("Please use a clearer photo first (see the notes under your photo)."); return; }
  runTryOn(card);
});

async function runTryOn(card) {
  const btn = card.querySelector(".try"), busy = card.querySelector(".busy"), timer = card.querySelector(".timer");
  const note = card.querySelector(".note");
  btn.disabled = true; busy.hidden = false; note.textContent = "";
  const t0 = performance.now();
  timer.dataset.label = "";
  const tick = setInterval(() => (timer.textContent = (timer.dataset.label || "") + ((performance.now() - t0) / 1000).toFixed(1) + " s"), 100);
  try {
    const r = await fetch("/api/tryon", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pid, slug, item: card.dataset.id }) });
    const start = await r.json();
    if (!r.ok) throw new Error(start.detail || "Could not start");
    let st;
    for (let i = 0; i < 150; i++) {
      st = await (await fetch(`/api/tryon/${start.tid}`)).json();
      if (st.status !== "pending" && st.status !== "queued") break;
      timer.dataset.label = st.status === "queued" ? "Queued: " : "";
      await new Promise((res) => setTimeout(res, 1500));
    }
    if (st.status !== "success") throw new Error(st.msg || "Try-on didn't finish. Please try again.");
    const res = card.querySelector(".result");
    await new Promise((ok, bad) => { res.onload = ok; res.onerror = bad; res.src = st.result; });
    res.alt = `AI-generated preview of you wearing the ${card.querySelector("h3").textContent}`;
    res.hidden = false; card.querySelector(".product").hidden = true;
    card.querySelector(".flip").hidden = false; card.querySelector(".flip").textContent = "Show product";
    const secs = ((performance.now() - t0) / 1000).toFixed(1);
    note.textContent = `AI-generated try-on${start.cached || st.replayed ? " (instant: already made for this photo)" : ` in ${secs} s`}. The real fit may differ.`;
    btn.textContent = "Done";
    refreshStats();
  } catch (err) {
    note.textContent = err.message; btn.disabled = false;
  } finally {
    clearInterval(tick); busy.hidden = true;
  }
}

async function refreshStats() {
  const s = await (await fetch("/api/stats")).json();
  $("#stats").textContent = s.mode === "mock" ? "Mock mode (no API key)" :
    (s.median_s ? `Median try-on time ${s.median_s} s · ${s.completed} done · ${s.cache_hits} instant repeats` : "");
}

loadCatalog();
refreshStats();
