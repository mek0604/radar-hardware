(() => {
  const RADAR_URL = "http://127.0.0.1:8765";
  const DEFAULT_BAD_WORDS = [
    "defeito", "quebrado", "quebrada", "sucata", "para retirada",
    "retirada de pecas", "nao liga", "sem funcionar", "caixa vazia",
    "somente caixa", "apenas caixa", "queimado", "queimada", "capa para",
    "adesivo", "pelicula"
  ];

  let refData = { exclude_words: DEFAULT_BAD_WORDS, watchlist: null, median_ref: 0 };
  let detectedCount = 0;

  function norm(s) {
    return (s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }

  function parseBRL(text) {
    if (!text) return 0;
    // Collapse whitespace/newlines (fixes Amazon's "R$\n1.899\n,00" layout)
    const flat = String(text).replace(/\s+/g, " ");
    const m = flat.match(/R\$\s*([\d.]+)(?:\s*,\s*(\d{2}))?/);
    if (!m) return 0;
    const whole = m[1].replace(/\./g, "");
    const cents = m[2] || "00";
    const val = parseFloat(`${whole}.${cents}`);
    return Number.isFinite(val) ? val : 0;
  }

  function getSiteName() {
    const h = location.hostname;
    if (h.includes("amazon")) {
      const isWarehouse =
        location.search.includes("warehouse-deals") ||
        location.href.includes("24669725011");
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

  function updateBar() {
    let bar = document.getElementById("radar-hw-bar");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "radar-hw-bar";
      bar.style.cssText =
        "position:fixed;bottom:14px;right:14px;z-index:999999;background:#0f172a;color:#e2e8f0;" +
        "border:1px solid #334155;border-radius:10px;padding:8px 12px;font:600 12px/1.3 system-ui,sans-serif;" +
        "box-shadow:0 8px 24px rgba(0,0,0,.45);display:flex;align-items:center;gap:10px;";
      document.body.appendChild(bar);
    }
    const countTxt = detectedCount > 0 ? ` · ${detectedCount} itens` : "";
    bar.innerHTML =
      `<span>⚡ Radar (${getSiteName()}${countTxt})</span>` +
      `<a href="${RADAR_URL}" target="_blank" style="color:#60a5fa;text-decoration:none;">Painel ↗</a>`;
  }

  function attachButton(cardRoot, mountTarget, info, badWords, maxTarget, refResale) {
    if (!cardRoot || !mountTarget) return;
    // Prevent duplicate buttons inside the same card or ancestor/descendant
    if (
      cardRoot.dataset.radarProcessed === "1" ||
      cardRoot.querySelector(".radar-hw-wrap") ||
      (cardRoot.parentElement && cardRoot.parentElement.closest('[data-radar-processed="1"]'))
    ) {
      return;
    }

    const { title, price, url, site, fullText, isUsedBadge } = info;
    if (!price || !title || !url) return;

    cardRoot.dataset.radarProcessed = "1";
    detectedCount += 1;

    const tNorm = norm(fullText || title);
    const badHit = badWords.find((w) => w.length >= 3 && tNorm.includes(w));

    if (badHit) {
      cardRoot.style.opacity = "0.42";
      cardRoot.style.outline = "2px dashed #ef4444";
      cardRoot.style.outlineOffset = "-2px";
    } else if ((maxTarget > 0 && price <= maxTarget) || (refResale > 0 && price <= refResale * 0.8)) {
      cardRoot.style.outline = "2px solid #22c55e";
      cardRoot.style.outlineOffset = "-2px";
      cardRoot.style.borderRadius = "8px";
    } else if (isUsedBadge) {
      cardRoot.style.outline = "2px solid #14b8a6";
      cardRoot.style.outlineOffset = "-2px";
      cardRoot.style.borderRadius = "8px";
    }

    const wrap = document.createElement("div");
    wrap.className = "radar-hw-wrap";
    wrap.style.cssText =
      "margin:6px 0 2px;padding:0;display:flex;gap:6px;align-items:center;flex-wrap:wrap;" +
      "position:relative;z-index:2;width:100%;box-sizing:border-box;";

    if (isUsedBadge && !badHit) {
      const tag = document.createElement("span");
      tag.textContent = `♻️ ${isUsedBadge}`;
      tag.style.cssText =
        "padding:2px 7px;border-radius:5px;background:#0f766e;color:#ccfbf1;" +
        "font:700 11px/1.3 system-ui,sans-serif;display:inline-block;";
      wrap.appendChild(tag);
    }

    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = badHit ? `⚠️ ${badHit}` : "⚡ Salvar no Radar";
    btn.style.cssText =
      "padding:4px 9px;border-radius:6px;border:1px solid #334155;" +
      "background:#1e293b;color:#f8fafc;font:600 11px/1.3 system-ui,sans-serif;" +
      "cursor:pointer;display:inline-flex;align-items:center;gap:4px;";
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
    mountTarget.appendChild(wrap);
  }

  function extractAmazonPrice(card) {
    // 1. Best: hidden accessible exact price (skip strike-through old price)
    const offscreens = card.querySelectorAll('.a-price:not([data-a-strike="true"]) .a-offscreen');
    for (const el of offscreens) {
      const p = parseBRL(el.textContent);
      if (p > 0) return p;
    }
    // 2. Fallback: whole + fraction spans
    const wholeEl = card.querySelector('.a-price:not([data-a-strike="true"]) .a-price-whole');
    if (wholeEl) {
      const fracEl = card.querySelector('.a-price:not([data-a-strike="true"]) .a-price-fraction');
      const w = (wholeEl.textContent || "").replace(/[^\d]/g, "");
      const f = (fracEl?.textContent || "00").replace(/[^\d]/g, "").padEnd(2, "0").slice(0, 2);
      if (w) {
        const val = parseFloat(`${w}.${f}`);
        if (val > 0) return val;
      }
    }
    // 3. Fallback: used/secondary offer price text (e.g. "R$ 1.499,00 (3 ofertas de usados)")
    return parseBRL(card.textContent);
  }

  function extractMLPrice(card) {
    // Read current price first, skipping crossed-out old prices
    const cur = card.querySelector(
      ".poly-price__current .andes-money-amount, .ui-search-price__second-line .andes-money-amount"
    );
    if (cur) {
      const whole = (cur.querySelector(".andes-money-amount__fraction")?.textContent || "").replace(/[^\d]/g, "");
      const cents = (cur.querySelector(".andes-money-amount__cents")?.textContent || "00").replace(/[^\d]/g, "");
      if (whole) return parseFloat(`${whole}.${cents.padEnd(2, "0").slice(0, 2)}`) || 0;
    }
    return parseBRL(card.textContent);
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

    // 1. Amazon BR (Search /s, Amazon Quase Novo /b vitrine, Carousels, and /dp/ product page)
    if (h.includes("amazon")) {
      const isWarehousePage =
        location.search.includes("warehouse-deals") || location.href.includes("24669725011");

      // 1a. Search results + vitrine cards
      const cards = document.querySelectorAll(
        'div[data-component-type="s-search-result"][data-asin], li.octopus-pc-item, div.s-card-container, div[data-testid="product-card"]'
      );
      cards.forEach((rawCard) => {
        // Normalize to outer search result if nested inside s-search-result
        const card = rawCard.closest('div[data-component-type="s-search-result"]') || rawCard;
        if (card.dataset.radarProcessed === "1" || card.querySelector(".radar-hw-wrap")) return;

        const linkEl =
          card.querySelector('h2 a[href], a.a-link-normal[href*="/dp/"], a[href*="/gp/product/"], a.octopus-pc-item-link');
        if (!linkEl) return;

        const titleEl = card.querySelector("h2, .octopus-pc-asin-title, span.a-text-normal");
        const title = (titleEl?.textContent || linkEl.getAttribute("title") || linkEl.textContent || "").trim();
        const price = extractAmazonPrice(card);
        if (!title || title.length < 4 || !price) return;

        const fullTxt = card.textContent || "";
        const tLow = norm(fullTxt);
        let usedBadge = "";
        if (tLow.includes("usado - como novo") || tLow.includes("como novo")) usedBadge = "Usado - Como Novo";
        else if (tLow.includes("usado - muito bom") || tLow.includes("muito bom")) usedBadge = "Usado - Muito Bom";
        else if (tLow.includes("usado - bom") || tLow.includes("usado - aceitavel")) usedBadge = "Amazon Usado";
        else if (tLow.includes("quase novo") || isWarehousePage || tLow.includes("usados")) usedBadge = "Amazon Quase Novo";

        const mountTarget =
          card.querySelector(".puis-padding-left-small, .s-card-container, .octopus-pc-item-block") || card;

        attachButton(
          card,
          mountTarget,
          {
            title,
            price,
            url: linkEl.href,
            site,
            fullText: fullTxt,
            isUsedBadge: usedBadge,
          },
          badWords,
          maxTarget,
          refResale
        );
      });

      // 1b. Single Amazon product page (/dp/ or /gp/product/)
      const dpTitleEl = document.getElementById("productTitle");
      const dpPriceBox = document.getElementById("corePrice_feature_div") || document.getElementById("apex_desktop");
      if (dpTitleEl && dpPriceBox && !dpPriceBox.dataset.radarProcessed) {
        const dpPrice = extractAmazonPrice(dpPriceBox) || extractAmazonPrice(document.body);
        const dpTxt = document.getElementById("ppd")?.textContent || "";
        const tLow = norm(dpTxt);
        const usedBadge = tLow.includes("quase novo") || tLow.includes("usado -") ? "Amazon Quase Novo" : "";
        if (dpPrice > 0) {
          attachButton(
            dpPriceBox,
            dpPriceBox,
            {
              title: dpTitleEl.textContent.trim(),
              price: dpPrice,
              url: location.href,
              site,
              fullText: dpTxt,
              isUsedBadge: usedBadge,
            },
            badWords,
            maxTarget,
            refResale
          );
        }
      }

      updateBar();
      return;
    }

    // 2. Mercado Livre (Novos & Usados — mount cleanly INSIDE .poly-card__content, never duplicated!)
    if (h.includes("mercadolivre")) {
      let cards = Array.from(document.querySelectorAll("div.poly-card"));
      if (!cards.length) {
        cards = Array.from(document.querySelectorAll("li.ui-search-layout__item"));
      }
      cards.forEach((card) => {
        if (card.dataset.radarProcessed === "1" || card.querySelector(".radar-hw-wrap")) return;
        const linkEl = card.querySelector("a.poly-component__title, a.ui-search-link, h2 a, h3 a");
        if (!linkEl) return;
        const price = extractMLPrice(card);
        if (!price) return;

        const txt = card.innerText || card.textContent || "";
        const isUsed = norm(txt).includes("usado") || location.href.includes("CONDITION_2230581");
        const mountTarget = card.querySelector(".poly-card__content, .ui-search-result__content-wrapper") || card;

        attachButton(
          card,
          mountTarget,
          {
            title: (linkEl.textContent || "").trim(),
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
      updateBar();
      return;
    }

    // 3. OLX, Facebook Marketplace & Shopee
    const anchors = document.querySelectorAll(
      'a[href*="/item/"], a[href*="/marketplace/item/"], a[data-ds-component="DS-NewAdCard-Link"], a[href*="-i."]'
    );
    anchors.forEach((a) => {
      const card = a.closest("section, article, li") || a.parentElement || a;
      if (card.dataset.radarProcessed === "1" || card.querySelector(".radar-hw-wrap")) return;
      const txt = card.innerText || card.textContent || "";
      const price = parseBRL(txt);
      if (!price || txt.length < 12) return;
      const titleLine =
        txt.split("\n").map((l) => l.trim()).find((l) => l.length > 8 && !l.startsWith("R$")) ||
        txt.slice(0, 80);
      attachButton(
        card,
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

    updateBar();
  }

  updateBar();
  loadReference().then(decoratePage);
  setInterval(decoratePage, 2000);
})();
