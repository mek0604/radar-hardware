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
    if (h.includes("amazon")) {
      const isWarehouse = location.search.includes("warehouse-deals") || location.href.includes("24669725011");
      return isWarehouse ? "Amazon Quase Novo" : "Amazon BR";
    }
    if (h.includes("olx")) return "OLX";
    if (h.includes("facebook")) return "Facebook Marketplace";
    if (h.includes("mercadolivre")) {
      return location.href.includes("CONDITION_2230581") ? "Mercado Livre Usados" : "Mercado Livre";
    }
    if (h.includes("shopee")) return "Shopee";
    return h;
  }

  function getCurrentQuery() {
    const sp = new URLSearchParams(location.search);
    return sp.get("k") || sp.get("q") || sp.get("query") || sp.get("keyword") || "";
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

  function attachButton(container, info, badWords, maxTarget, refResale) {
    if (!container || container.dataset.radarProcessed) return;
    const { title, price, url, site, fullText, isUsedBadge } = info;
    if (!price || !title || !url) return;
    container.dataset.radarProcessed = "1";

    const tNorm = norm(fullText || title);
    const badHit = badWords.find((w) => w.length >= 3 && tNorm.includes(w));

    if (badHit) {
      container.style.opacity = "0.38";
      container.style.outline = "2px dashed #ef4444";
    } else if ((maxTarget > 0 && price <= maxTarget) || (refResale > 0 && price <= refResale * 0.8)) {
      container.style.outline = "2px solid #22c55e";
      container.style.borderRadius = "8px";
    } else if (isUsedBadge) {
      container.style.outline = "2px solid #14b8a6";
      container.style.borderRadius = "8px";
    }

    const wrap = document.createElement("div");
    wrap.style.cssText = "margin-top:6px;display:flex;gap:6px;align-items:center;flex-wrap:wrap;z-index:5;position:relative;";

    if (isUsedBadge && !badHit) {
      const tag = document.createElement("span");
      tag.textContent = `♻️ ${isUsedBadge}`;
      tag.style.cssText =
        "padding:2px 7px;border-radius:5px;background:#0f766e;color:#ccfbf1;font:700 11px system-ui,sans-serif;";
      wrap.appendChild(tag);
    }

    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = badHit ? `⚠️ ${badHit}` : "⚡ Salvar no Radar";
    btn.style.cssText =
      "padding:4px 9px;border-radius:6px;border:1px solid #334155;" +
      "background:#1e293b;color:#f8fafc;font:600 11px system-ui,sans-serif;cursor:pointer;";
    btn.addEventListener("click", async (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      btn.textContent = "Enviando...";
      try {
        const resp = await fetch(`${RADAR_URL}/api/saved`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: title.slice(0, 150),
            price,
            resale_price: refResale,
            source: site,
            merchant: isUsedBadge ? `${site} (${isUsedBadge})` : site,
            url,
            send_telegram: true,
            notes: "Enviado pela Extensão Radar",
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
    wrap.appendChild(btn);
    container.appendChild(wrap);
  }

  function decoratePage() {
    const site = getSiteName();
    const badWords = (refData.exclude_words && refData.exclude_words.length)
      ? refData.exclude_words.map(norm)
      : DEFAULT_BAD_WORDS;
    const maxTarget = refData.watchlist ? Number(refData.watchlist.max_price || 0) : 0;
    const refResale = refData.watchlist && refData.watchlist.resale_price
      ? Number(refData.watchlist.resale_price)
      : Number(refData.median_ref || 0);

    const h = location.hostname;

    // 1. Amazon BR (including Amazon Quase Novo / Warehouse Deals)
    if (h.includes("amazon")) {
      document.querySelectorAll('div[data-component-type="s-search-result"]').forEach((card) => {
        if (card.dataset.radarProcessed) return;
        const linkEl = card.querySelector('h2 a, a.a-link-normal[href*="/dp/"]');
        const titleEl = card.querySelector("h2");
        const txt = card.innerText || "";
        const price = parseBRL(txt);
        if (!linkEl || !titleEl || !price) return;

        let usedBadge = "";
        const tLow = norm(txt);
        if (tLow.includes("usado - como novo") || tLow.includes("como novo")) usedBadge = "Usado - Como Novo";
        else if (tLow.includes("usado - muito bom") || tLow.includes("muito bom")) usedBadge = "Usado - Muito Bom";
        else if (tLow.includes("usado - bom") || tLow.includes("quase novo") || location.search.includes("warehouse-deals")) usedBadge = "Amazon Quase Novo";

        attachButton(
          card,
          {
            title: titleEl.innerText.trim(),
            price,
            url: linkEl.href,
            site,
            fullText: txt,
            isUsedBadge: usedBadge,
          },
          badWords,
          maxTarget,
          refResale
        );
      });
      return;
    }

    // 2. Mercado Livre (Novos & Usados)
    if (h.includes("mercadolivre")) {
      document.querySelectorAll("li.ui-search-layout__item, div.poly-card").forEach((card) => {
        if (card.dataset.radarProcessed) return;
        const linkEl = card.querySelector("a.poly-component__title, a.ui-search-link, h2 a, h3 a");
        const txt = card.innerText || "";
        const price = parseBRL(txt);
        if (!linkEl || !price) return;
        const isUsed = norm(txt).includes("usado") || location.href.includes("CONDITION_2230581");
        attachButton(
          card,
          {
            title: linkEl.innerText.trim(),
            price,
            url: linkEl.href,
            site,
            fullText: txt,
            isUsedBadge: isUsed ? "ML Usado" : "",
          },
          badWords,
          maxTarget,
          refResale
        );
      });
      return;
    }

    // 3. OLX, Facebook Marketplace & Shopee
    const anchors = document.querySelectorAll(
      'a[href*="/item/"], a[href*="/marketplace/item/"], a[data-ds-component="DS-NewAdCard-Link"], a[href*="-i."]'
    );
    anchors.forEach((a) => {
      const card = a.closest("section, article, li, div") || a;
      if (card.dataset.radarProcessed) return;
      const txt = card.innerText || a.innerText || "";
      const price = parseBRL(txt);
      if (!price || txt.length < 12) return;
      const titleLine =
        txt.split("\n").map((l) => l.trim()).find((l) => l.length > 8 && !l.startsWith("R$")) ||
        txt.slice(0, 80);
      attachButton(
        card,
        {
          title: titleLine,
          price,
          url: a.href,
          site,
          fullText: txt,
          isUsedBadge: site === "OLX" || site === "Facebook Marketplace" ? "Usado" : "",
        },
        badWords,
        maxTarget,
        refResale
      );
    });
  }

  injectBar();
  loadReference().then(decoratePage);
  setInterval(decoratePage, 2500);
})();
