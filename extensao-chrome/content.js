(() => {
  const RADAR_URL = "http://127.0.0.1:8765";
  const DEFAULT_BAD_WORDS = [
    "defeito", "quebrado", "quebrada", "sucata", "para retirada",
    "retirada de pecas", "nao liga", "sem funcionar", "caixa vazia",
    "somente caixa", "apenas caixa", "queimado", "queimada", "capa para",
    "adesivo", "pelicula"
  ];

  let refData = { exclude_words: DEFAULT_BAD_WORDS, watchlist: null, median_ref: 0 };

  function norm(s) {
    return (s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }

  function parseBRL(text) {
    const m = (text || "").match(/R\$\s*([\d.]+(?:,\d{2})?)/);
    if (!m) return 0;
    return parseFloat(m[1].replace(/\./g, "").replace(",", ".")) || 0;
  }

  function getSiteName() {
    const h = location.hostname;
    if (h.includes("olx")) return "OLX";
    if (h.includes("facebook")) return "Facebook Marketplace";
    if (h.includes("mercadolivre")) return "Mercado Livre";
    if (h.includes("shopee")) return "Shopee";
    return h;
  }

  function getCurrentQuery() {
    const sp = new URLSearchParams(location.search);
    return sp.get("q") || sp.get("query") || sp.get("keyword") || "";
  }

  async function loadReference() {
    const q = getCurrentQuery();
    if (!q) return;
    try {
      const r = await fetch(`${RADAR_URL}/api/extension/reference?q=${encodeURIComponent(q)}`);
      if (r.ok) {
        const j = await r.json();
        if (j.ok) refData = j;
      }
    } catch (_) {
      // Local Radar server not running — still works with local bad-word filtering
    }
  }

  function injectBar() {
    if (document.getElementById("radar-hw-bar")) return;
    const bar = document.createElement("div");
    bar.id = "radar-hw-bar";
    bar.style.cssText =
      "position:fixed;bottom:14px;right:14px;z-index:999999;background:#0f172a;color:#e2e8f0;" +
      "border:1px solid #334155;border-radius:10px;padding:8px 12px;font:600 12px/1.3 system-ui,sans-serif;" +
      "box-shadow:0 8px 24px rgba(0,0,0,.45);display:flex;align-items:center;gap:10px;";
    bar.innerHTML =
      `<span>⚡ Radar Hardware (${getSiteName()})</span>` +
      `<a href="${RADAR_URL}" target="_blank" style="color:#60a5fa;text-decoration:none;">Painel ↗</a>`;
    document.body.appendChild(bar);
  }

  function decorateLinks() {
    const site = getSiteName();
    const badWords = (refData.exclude_words && refData.exclude_words.length)
      ? refData.exclude_words.map(norm)
      : DEFAULT_BAD_WORDS;
    const maxTarget = refData.watchlist ? Number(refData.watchlist.max_price || 0) : 0;
    const refResale = refData.watchlist && refData.watchlist.resale_price
      ? Number(refData.watchlist.resale_price)
      : Number(refData.median_ref || 0);

    // Generic card selector covering OLX, Facebook Marketplace, ML, Shopee listing anchors
    const anchors = document.querySelectorAll(
      'a[href*="/item/"], a[href*="/marketplace/item/"], a[href*="mercadolivre.com.br/MLB"], a[href*="produto.mercadolivre"], a[data-ds-component="DS-NewAdCard-Link"], a[href*="-i."]'
    );

    anchors.forEach((a) => {
      if (a.dataset.radarProcessed) return;
      const card = a.closest("section, article, li, div") || a;
      const txt = card.innerText || a.innerText || "";
      const price = parseBRL(txt);
      if (!price || txt.length < 12) return;
      a.dataset.radarProcessed = "1";

      const titleLine = txt.split("\n").map((l) => l.trim()).find((l) => l.length > 8 && !l.startsWith("R$")) || txt.slice(0, 80);
      const tNorm = norm(txt);

      // Dim junk / defective listings
      const badHit = badWords.find((w) => w.length >= 3 && tNorm.includes(w));
      if (badHit) {
        card.style.opacity = "0.38";
        card.style.outline = "2px dashed #ef4444";
      } else if ((maxTarget > 0 && price <= maxTarget) || (refResale > 0 && price <= refResale * 0.8)) {
        card.style.outline = "2px solid #22c55e";
        card.style.borderRadius = "8px";
      }

      // Add compact 1-click button to save & send to Telegram
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = badHit ? `⚠️ ${badHit}` : "⚡ Salvar no Radar";
      btn.style.cssText =
        "margin-top:4px;padding:3px 8px;border-radius:6px;border:1px solid #334155;" +
        "background:#1e293b;color:#f8fafc;font:600 11px system-ui,sans-serif;cursor:pointer;z-index:5;position:relative;";
      btn.addEventListener("click", async (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        btn.textContent = "Enviando...";
        try {
          const resp = await fetch(`${RADAR_URL}/api/saved`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              title: titleLine.slice(0, 140),
              price,
              resale_price: refResale,
              source: site,
              merchant: site,
              url: a.href,
              send_telegram: true,
              notes: "Enviado pela Extensão Chrome",
            }),
          });
          if (resp.ok) {
            btn.textContent = "✅ Salvo + Telegram!";
            btn.style.background = "#059669";
          } else {
            btn.textContent = "Erro ao salvar";
          }
        } catch (_) {
          btn.textContent = "Radar local desligado";
        }
      });
      a.parentElement && a.parentElement.appendChild(btn);
    });
  }

  injectBar();
  loadReference().then(decorateLinks);
  setInterval(decorateLinks, 2500);
})();
