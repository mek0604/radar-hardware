const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const state = {
  lastSearch: null,
  watchlists: [],
  wlCatFilter: "",
  buildItems: [],
  coupons: [],
  channels: [],
  lastMaxCouponId: 0,
  settings: {},
  monitorPaused: false,
};

function fmtBRL(v) {
  const n = Number(v || 0);
  return n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
}

function fmtDate(ts) {
  if (!ts) return "Nunca";
  const d = new Date(ts * 1000);
  return d.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function esc(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function guessSlot(title) {
  const t = (title || "").toLowerCase();
  if (/rtx|gtx|rx\s*\d|radeon|geforce|placa de v[ií]deo/.test(t)) return "Placa de Vídeo";
  if (/ryzen|core i\d|processador|xeon|athlon/.test(t)) return "Processador";
  if (/placa[- ]?m[aã]e|b450|b550|b650|a520|h610|b760|z790|x570/.test(t)) return "Placa-Mãe";
  if (/ddr[345]|mem[oó]ria ram/.test(t)) return "Memória RAM";
  if (/ssd|nvme|hd\s*\d/.test(t)) return "SSD / Armazenamento";
  if (/fonte|80 plus|\d{3}w\b/.test(t)) return "Fonte";
  if (/gabinete/.test(t)) return "Gabinete";
  if (/cooler|watercooler/.test(t)) return "Cooler";
  return "Peça / Extra";
}

let toastTimer = null;
function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  return res.json();
}

/* ==================== TABS ==================== */
function fmtAgo(ts) {
  if (!ts) return "—";
  const diff = Math.max(0, Math.floor(Date.now() / 1000) - Number(ts));
  if (diff < 60) return `há ${diff}s`;
  if (diff < 3600) return `há ${Math.floor(diff / 60)} min`;
  if (diff < 86400) return `há ${Math.floor(diff / 3600)}h`;
  return fmtDate(ts);
}

function playCouponBeep() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    [880, 1175].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      gain.gain.value = 0.08;
      osc.connect(gain);
      gain.connect(ctx.destination);
      const t = ctx.currentTime + i * 0.12;
      osc.start(t);
      osc.stop(t + 0.1);
    });
  } catch (_) {}
}

function switchTab(tabId) {
  $$(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabId));
  $$(".panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabId}`));
  if (tabId === "coupons") loadCoupons();
  if (tabId === "monitor") loadWatchlists();
  if (tabId === "alerts") { loadAlerts(); loadFeed(); loadSaved(); }
  if (tabId === "builder") { loadBuild(); loadTrackedHistory(); }
  if (tabId === "settings") loadSettings();
}

$$(".tab").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));

$$(".subtab").forEach((btn) => {
  btn.addEventListener("click", () => {
    $$(".subtab").forEach((b) => b.classList.toggle("active", b === btn));
    $$(".subpanel").forEach((p) => p.classList.toggle("active", p.id === btn.dataset.subtab));
  });
});

/* ==================== HEALTH & MONITOR STATUS ==================== */
async function refreshHealth() {
  try {
    const h = await api("/api/health");
    state.monitorPaused = !!h.monitor_paused;
    const pill = $("#monitor-pill");
    const txt = $("#monitor-status-text");
    const btn = $("#btn-toggle-monitor");
    if (state.monitorPaused) {
      pill.classList.add("paused");
      txt.textContent = "Monitor pausado";
      btn.textContent = "Retomar";
    } else {
      pill.classList.remove("paused");
      txt.textContent = h.currently_checking ? `Checando: ${h.currently_checking}` : "Monitor ativo";
      btn.textContent = "Pausar";
    }
  } catch (_) {}
}

$("#btn-toggle-monitor").addEventListener("click", async () => {
  const next = state.monitorPaused ? "0" : "1";
  await api("/api/settings", { method: "POST", body: JSON.stringify({ monitor_paused: next }) });
  toast(next === "1" ? "Monitor automático pausado." : "Monitor automático retomado!");
  refreshHealth();
});

/* ==================== USED LINKS DEFAULT ==================== */
function renderDefaultUsedLinks() {
  const uf = ($("#f-uf")?.value || state.settings.default_uf || "").trim().toLowerCase();
  const olxRegion = uf.length === 2 ? `estado-${uf}` : "brasil";
  const defaults = [
    { name: "Amazon Quase Novo (Vitrine Oficial)", color: "#14b8a6", url: "https://www.amazon.com.br/b?ie=UTF8&node=24669725011" },
    { name: "Amazon Quase Novo — Informática", color: "#0d9488", url: "https://www.amazon.com.br/s?i=warehouse-deals&bbn=16339926011&rh=n%3A16339926011&s=price-asc-rank" },
    { name: "ML Usados — Informática", color: "#eab308", url: "https://lista.mercadolivre.com.br/informatica/usado/_OrderId_PRICE_NoIndex_True" },
    { name: "OLX — Computadores & Peças", color: "#8b5cf6", url: `https://www.olx.com.br/${olxRegion}/computadores-e-acessorios?sf=1` },
    { name: "Facebook Marketplace — PCs", color: "#3b82f6", url: "https://www.facebook.com/marketplace/search/?query=placa%20de%20video&sortBy=creation_time_descend" },
    { name: "KaBuM! OpenBox", color: "#fb923c", url: "https://www.kabum.com.br/openbox" },
    { name: "ChipArt OpenBox", color: "#38bdf8", url: "https://www.chipart.com.br/pesquisa?t=hardware&f_departamento=openbox" },
  ];
  const el = $("#used-links-list");
  if (el) {
    el.innerHTML = defaults
      .map(
        (l) =>
          `<a class="qlink" href="${esc(l.url)}" target="_blank" rel="noopener">
            <span class="qdot" style="background:${esc(l.color)}"></span>
            ${esc(l.name)} ↗
          </a>`
      )
      .join("");
  }

  const favDefaults = [
    { name: "Shopee", color: "#f97316", url: "https://shopee.com.br/" },
    { name: "Amazon BR", color: "#0ea5e9", url: "https://www.amazon.com.br/b?node=16339926011" },
    { name: "Mercado Livre", color: "#eab308", url: "https://www.mercadolivre.com.br/c/informatica" },
    { name: "AliExpress", color: "#ef4444", url: "https://pt.aliexpress.com/" },
    { name: "KaBuM!", color: "#ff6500", url: "https://www.kabum.com.br/hardware" },
    { name: "Pichau", color: "#dc2626", url: "https://www.pichau.com.br/hardware" },
    { name: "Terabyte", color: "#f43f5e", url: "https://www.terabyteshop.com.br/hardware" },
    { name: "Magazine Luiza", color: "#2563eb", url: "https://www.magazineluiza.com.br/informatica/l/in/" },
    { name: "ChipArt", color: "#38bdf8", url: "https://www.chipart.com.br/" },
    { name: "Keepa BR (Histórico)", color: "#10b981", url: "https://keepa.com/#!deals" },
  ];
  const favEl = $("#quick-links-list");
  if (favEl) {
    favEl.innerHTML = favDefaults
      .map(
        (l) =>
          `<a class="qlink" href="${esc(l.url)}" target="_blank" rel="noopener">
            <span class="qdot" style="background:${esc(l.color)}"></span>
            ${esc(l.name)} ↗
          </a>`
      )
      .join("");
  }
}

$("#btn-open-all-stores").addEventListener("click", () => {
  const links = $$("#quick-links-list a.qlink").map((a) => a.href);
  if (!links.length) return;
  links.forEach((u) => window.open(u, "_blank", "noopener"));
  toast(`Abrindo ${links.length} lojas em abas (se o Firefox bloquear pop-ups, clique em Permitir na barra superior).`);
});

$("#btn-open-all-used").addEventListener("click", () => {
  const links = $$("#used-links-list a.qlink").map((a) => a.href);
  if (!links.length) return;
  links.forEach((u) => window.open(u, "_blank", "noopener"));
  toast(`Abrindo ${links.length} abas de usados (se o Firefox bloquear pop-ups, clique em Permitir na barra superior).`);
});

/* ==================== SEARCH ==================== */
async function runSearch(forceRefresh = false) {
  const q = $("#q-input").value.trim();
  if (!q) return;

  const sources = $$("#source-checks input:checked").map((i) => i.value);
  const params = new URLSearchParams({
    q,
    min_price: $("#f-min").value || "0",
    max_price: $("#f-max").value || "0",
    resale_price: $("#f-resale").value || "0",
    uf: $("#f-uf").value.trim(),
    exclude: $("#f-exclude").value.trim(),
    only_parts: $("#f-only-parts").checked ? "1" : "0",
    exact_model: $("#f-exact-model").checked ? "1" : "0",
    sources: sources.join(","),
    refresh: forceRefresh ? "1" : "0",
  });

  $("#search-loading").classList.remove("hidden");
  $("#results-list").innerHTML = "";
  $("#btn-search").disabled = true;

  try {
    const data = await api(`/api/search?${params.toString()}`);
    if (!data.ok) {
      toast(data.error || "Erro na busca");
      return;
    }
    state.lastSearch = data;
    $("#local-filter-text").value = "";
    renderSearchResults(data);
  } catch (err) {
    toast("Falha ao buscar: " + err.message);
  } finally {
    $("#search-loading").classList.add("hidden");
    $("#btn-search").disabled = false;
  }
}

$("#search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  runSearch(false);
});
$("#btn-search-refresh").addEventListener("click", () => runSearch(true));
$("#sort-select").addEventListener("change", () => {
  if (state.lastSearch) renderProducts(state.lastSearch.items);
});
$("#store-filter-select").addEventListener("change", () => {
  if (state.lastSearch) renderProducts(state.lastSearch.items);
});
$("#local-filter-text").addEventListener("input", () => {
  if (state.lastSearch) renderProducts(state.lastSearch.items);
});

$$(".chip[data-preset]").forEach((ch) => {
  ch.addEventListener("click", () => {
    $("#q-input").value = ch.dataset.preset;
    $("#f-min").value = ch.dataset.min || "";
    $("#f-resale").value = ch.dataset.resale || "";
    $("#f-max").value = "";
    runSearch(false);
  });
});

$("#btn-promote-watchlist").addEventListener("click", () => {
  const q = $("#q-input").value.trim();
  if (!q) {
    toast("Digite um termo de busca primeiro.");
    return;
  }
  switchTab("monitor");
  $("#wl-id").value = "";
  $("#wl-name").value = q.toUpperCase();
  $("#wl-query").value = q;
  $("#wl-min").value = $("#f-min").value || "0";
  const suggestedMax = $("#f-max").value || (state.lastSearch?.stats?.lowest_price ? Math.round(state.lastSearch.stats.lowest_price * 0.92) : "");
  const suggestedResale = $("#f-resale").value || (state.lastSearch?.stats?.median_price ? Math.round(state.lastSearch.stats.median_price) : "");
  $("#wl-max").value = suggestedMax;
  $("#wl-resale").value = suggestedResale;
  $("#wl-uf").value = $("#f-uf").value.trim();
  $("#wl-exclude").value = $("#f-exclude").value.trim();
  $("#wl-only-parts").checked = $("#f-only-parts").checked;
  $("#wl-enabled").checked = true;
  toast("Dados copiados para o Monitor! Ajuste seu teto e clique em Salvar.");
});

function renderSearchResults(data) {
  const allLinks = data.quick_links || [];
  const usedLinks = allLinks.filter((l) => l.group === "used" || l.tag === "usados");
  const newLinks = allLinks.filter((l) => l.group !== "used" && l.tag !== "usados");

  const renderLinkPill = (l) =>
    `<a class="qlink" href="${esc(l.url)}" target="_blank" rel="noopener">
      <span class="qdot" style="background:${esc(l.color)}"></span>
      ${esc(l.name)} ↗
    </a>`;

  if (usedLinks.length) {
    $("#used-links-list").innerHTML = usedLinks.map(renderLinkPill).join("");
    const sub = $("#used-links-subtitle");
    if (sub) sub.textContent = `Filtrado para "${data.query}" com sua faixa de preço e ordenado por menor preço / publicados hoje`;
    $("#used-links-box").classList.remove("hidden");
  }

  const qlBox = $("#quick-links-box");
  if (newLinks.length) {
    $("#quick-links-list").innerHTML = newLinks.map(renderLinkPill).join("");
    const qsub = $("#quick-links-subtitle");
    if (qsub) qsub.textContent = `Links prontos buscando "${data.query}" (ordenados por menor preço)`;
    qlBox.classList.remove("hidden");
  }

  // KPI Stats
  const st = data.stats || {};
  const bestProfit = data.items.length
    ? Math.max(...data.items.map((x) => Number(x.profit_estimate || 0)))
    : 0;
  const statsEl = $("#search-stats");
  statsEl.innerHTML = `
    <div class="stat-box">
      <div class="stat-label">Menor Preço Encontrado</div>
      <div class="stat-val text-green">${st.lowest_price ? fmtBRL(st.lowest_price) : "—"}</div>
      <div class="stat-sub">${data.items[0] ? esc(data.items[0].merchant || data.items[0].source) : "Sem resultados"}</div>
    </div>
    <div class="stat-box">
      <div class="stat-label">Mediana do Mercado</div>
      <div class="stat-val">${st.median_price ? fmtBRL(st.median_price) : "—"}</div>
      <div class="stat-sub">Ref. revenda: ${st.ref_resale ? fmtBRL(st.ref_resale) : "—"}</div>
    </div>
    <div class="stat-box">
      <div class="stat-label">Melhor Lucro Bruto Est.</div>
      <div class="stat-val ${bestProfit > 0 ? "text-green" : ""}">${bestProfit > 0 ? "+" + fmtBRL(bestProfit) : "—"}</div>
      <div class="stat-sub">Baseado na ref. de revenda</div>
    </div>
    <div class="stat-box">
      <div class="stat-label">Filtro Anti-Lixo</div>
      <div class="stat-val">${st.total_filtered || 0} <span class="muted">válidos</span></div>
      <div class="stat-sub">${st.rejected_count || 0} ruídos/PCs removidos de ${st.total_raw || 0}</div>
    </div>
  `;
  statsEl.classList.remove("hidden");

  // Source status pills
  const pills = Object.values(data.source_status || {})
    .map((s) => {
      const cls = s.status === "ok" ? "ok" : "err";
      return `<span class="src-pill ${cls}">${esc(s.name)}: ${s.count} (${s.elapsed_s}s)</span>`;
    })
    .join("");
  $("#source-pills").innerHTML = pills;

  // Populate per-store filter dropdown
  const storeSel = $("#store-filter-select");
  const distinctStores = [...new Set((data.items || []).map((x) => x.source))].sort();
  storeSel.innerHTML = `<option value="">Todas as lojas (${(data.items || []).length})</option>` +
    distinctStores.map((s) => {
      const cnt = data.items.filter((x) => x.source === s).length;
      return `<option value="${esc(s)}">${esc(s)} (${cnt})</option>`;
    }).join("");

  $("#results-toolbar").classList.remove("hidden");

  // Local Price History chart
  const histCard = $("#search-history-card");
  if (data.history && data.history.length >= 2) {
    const minEver = Math.min(...data.history.map((h) => h.lowest_price));
    $("#search-history-meta").textContent = `${data.history.length} registros · Menor histórico: ${fmtBRL(minEver)}`;
    $("#search-history-chart").innerHTML = renderSvgChart(data.history);
    histCard.classList.remove("hidden");
  } else {
    histCard.classList.add("hidden");
  }

  renderProducts(data.items || []);
}

function renderProducts(items) {
  const sortMode = $("#sort-select").value;
  const storeFilter = $("#store-filter-select").value;
  const textFilter = ($("#local-filter-text").value || "").trim().toLowerCase();

  let list = [...items];
  if (storeFilter) list = list.filter((it) => it.source === storeFilter);
  if (textFilter) {
    list = list.filter(
      (it) =>
        (it.title || "").toLowerCase().includes(textFilter) ||
        (it.merchant || "").toLowerCase().includes(textFilter)
    );
  }

  if (sortMode === "price_asc") list.sort((a, b) => a.price - b.price);
  else if (sortMode === "price_desc") list.sort((a, b) => b.price - a.price);
  else if (sortMode === "profit_desc") list.sort((a, b) => b.profit_estimate - a.profit_estimate);
  else if (sortMode === "margin_desc") list.sort((a, b) => b.margin_pct - a.margin_pct);

  const container = $("#results-list");
  if (!list.length) {
    const reasons = state.lastSearch?.stats?.rejected_reasons || {};
    const pcHidden = reasons.pc_ou_notebook || 0;
    const extraHint = pcHidden > 0
      ? `<p><b>Motivo:</b> nenhuma peça avulsa nova em estoque nas lojas diretas agora — encontramos <b>${pcHidden} PCs/Notebooks completos</b> ocultados pelo filtro "Só peça avulsa".</p>
         <p>Para peças que saíram de linha (como a série RTX 4070), use os botões de <b>♻️ Garimpo de Usados (OLX, Facebook, ML Usados, Amazon Quase Novo)</b> acima!</p>
         <button id="btn-show-pcs" type="button" class="btn btn-ghost btn-sm" style="margin-top:8px;">👁️ Mostrar também PCs e Notebooks</button>`
      : `<p>Nenhuma peça avulsa nova encontrada nas lojas diretas com esse termo/filtro. Tente um termo com a marca/linha (ex.: <code>rtx 5070</code>, <code>rtx 4060</code>) ou clique nos botões de <b>♻️ Usados</b> e <b>🛒 Suas Lojas Favoritas</b> acima!</p>`;

    container.innerHTML = `
      <div class="empty-state">
        <h3>Nenhuma peça nova em estoque passou nos filtros</h3>
        ${extraHint}
      </div>`;
    const btnPcs = $("#btn-show-pcs");
    if (btnPcs) {
      btnPcs.addEventListener("click", () => {
        $("#f-only-parts").checked = false;
        runSearch(false);
      });
    }
    return;
  }

  container.innerHTML = list
    .map((it, idx) => {
      const tierCls = it.deal_tier === "hot" ? "tier-hot" : "";
      const tierBadge =
        it.deal_tier === "hot"
          ? `<span class="badge badge-tier-hot">🔥 ${esc(it.deal_label)}</span>`
          : it.deal_tier === "good"
          ? `<span class="badge badge-tier-good">✅ ${esc(it.deal_label)}</span>`
          : it.deal_tier === "high"
          ? `<span class="badge badge-tier-high">${esc(it.deal_label)}</span>`
          : `<span class="badge">${esc(it.deal_label)}</span>`;

      const merchLabel =
        it.merchant && it.merchant.toLowerCase() !== it.source.toLowerCase()
          ? `${it.source} · ${it.merchant}`
          : it.source;

      const extraBadges = (it.badges || []).slice(0, 2).map((b) => `<span class="badge">${esc(b)}</span>`).join("");

      const profitHtml =
        it.profit_estimate > 0
          ? `<div class="profit-box">
               <div class="profit-val text-green">+${fmtBRL(it.profit_estimate)}</div>
               <div class="price-sub">Margem ~${it.margin_pct}%</div>
             </div>`
          : it.profit_estimate < 0
          ? `<div class="profit-box">
               <div class="profit-val text-red">${fmtBRL(it.profit_estimate)}</div>
               <div class="price-sub">Acima da ref.</div>
             </div>`
          : "";

      const cardSub =
        it.card_price && it.card_price > it.price
          ? `À vista PIX · Parcelado ${fmtBRL(it.card_price)}`
          : it.old_price && it.old_price > it.price
          ? `De ${fmtBRL(it.old_price)}`
          : "Menor preço listado";

      const thumb = it.image
        ? `<img class="prod-thumb" src="${esc(it.image)}" alt="" loading="lazy" onerror="this.style.display='none'" />`
        : `<div class="prod-thumb-empty">🖥️</div>`;

      return `
        <article class="prod-card ${tierCls}">
          <div class="prod-top">
            ${thumb}
            <div style="flex:1;min-width:0;">
              <div class="prod-title" title="${esc(it.title)}">${esc(it.title)}</div>
              <div class="prod-badges">
                ${tierBadge}
                <span class="badge">🏪 ${esc(merchLabel)}</span>
                ${extraBadges}
              </div>
            </div>
          </div>
          <div class="prod-pricing">
            <div>
              <div class="price-main">${fmtBRL(it.price)}</div>
              <div class="price-sub">${esc(cardSub)}</div>
            </div>
            ${profitHtml}
          </div>
          <div class="prod-actions">
            <a class="btn btn-primary btn-sm" href="${esc(it.url)}" target="_blank" rel="noopener">Abrir ↗</a>
            <button class="btn btn-accent btn-sm" data-build-idx="${idx}" title="Adicionar ao Montador de PC / Calculadora">➕ Add PC</button>
            <a class="btn btn-ghost btn-sm" href="${esc(it.keepa_url)}" target="_blank" rel="noopener" title="Ver histórico no Keepa BR">📊</a>
            <button class="btn btn-ghost btn-sm" data-save-idx="${idx}" title="Salvar nos meus achados">💾</button>
          </div>
        </article>`;
    })
    .join("");

  container.querySelectorAll("[data-save-idx]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const it = list[Number(btn.dataset.saveIdx)];
      await api("/api/saved", {
        method: "POST",
        body: JSON.stringify({
          title: it.title,
          price: it.price,
          resale_price: it.ref_resale || 0,
          source: it.source,
          merchant: it.merchant || "",
          url: it.url,
          image: it.image || "",
        }),
      });
      toast("Achado salvo!");
    });
  });

  container.querySelectorAll("[data-build-idx]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const it = list[Number(btn.dataset.buildIdx)];
      const res = await api("/api/build", {
        method: "POST",
        body: JSON.stringify({
          slot: guessSlot(it.title),
          title: it.title,
          price: it.price,
          source: it.merchant || it.source,
          url: it.url,
        }),
      });
      if (res.ok) {
        state.buildItems = res.items || [];
        $("#badge-build").textContent = state.buildItems.length;
        toast(`Adicionado ao Montador (${guessSlot(it.title)})!`);
      }
    });
  });
}

/* ==================== SVG PRICE CHART ==================== */
function renderSvgChart(points) {
  if (!points || points.length < 2) return `<p class="muted">Aguardando mais coletas para desenhar o gráfico.</p>`;
  const w = 680, h = 150, padL = 62, padR = 16, padT = 16, padB = 26;
  const prices = points.map((p) => Number(p.lowest_price));
  const minP = Math.min(...prices);
  const maxP = Math.max(...prices);
  const span = Math.max(10, maxP - minP);

  const coords = points.map((p, i) => {
    const x = padL + (i / (points.length - 1)) * (w - padL - padR);
    const y = padT + (1 - (Number(p.lowest_price) - minP) / span) * (h - padT - padB);
    return { x, y, p };
  });

  const line = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
  const dots = coords
    .map(
      (c) =>
        `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="4" fill="#34d399">
          <title>${fmtDate(c.p.recorded_at)} — ${fmtBRL(c.p.lowest_price)} (${esc(c.p.best_source)})</title>
        </circle>`
    )
    .join("");

  return `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="150" style="max-width:${w}px;display:block;">
      <line x1="${padL}" y1="${padT}" x2="${w - padR}" y2="${padT}" stroke="#1f2937" stroke-dasharray="3" />
      <line x1="${padL}" y1="${h - padB}" x2="${w - padR}" y2="${h - padB}" stroke="#1f2937" />
      <text x="4" y="${padT + 4}" fill="#8fa0bc" font-size="11">${fmtBRL(maxP)}</text>
      <text x="4" y="${h - padB}" fill="#34d399" font-size="11">${fmtBRL(minP)}</text>
      <text x="${padL}" y="${h - 6}" fill="#64748b" font-size="10">${fmtDate(points[0].recorded_at)}</text>
      <text x="${w - padR - 80}" y="${h - 6}" fill="#64748b" font-size="10">${fmtDate(points[points.length - 1].recorded_at)}</text>
      <polyline fill="none" stroke="#3b82f6" stroke-width="2.5" points="${line}" />
      ${dots}
    </svg>`;
}

/* ==================== WATCHLISTS (MONITOR) ==================== */
async function loadWatchlists() {
  const data = await api("/api/watchlists");
  state.watchlists = data.watchlists || [];
  const activeCount = state.watchlists.filter((w) => w.enabled).length;
  $("#badge-watchlists").textContent = activeCount;
  renderWatchlists();
}

function resetWlForm() {
  $("#wl-id").value = "";
  $("#wl-form").reset();
  $("#wl-interval").value = 15;
  $("#wl-only-parts").checked = true;
  $("#wl-enabled").checked = true;
  $("#wl-form-title").textContent = "➕ Novo Item no Monitor Automático";
  $("#btn-wl-cancel-edit").classList.add("hidden");
}

$("#btn-wl-cancel-edit").addEventListener("click", resetWlForm);

$("#btn-check-all-wl").addEventListener("click", async () => {
  const btn = $("#btn-check-all-wl");
  btn.disabled = true;
  btn.textContent = "Checando todos...";
  try {
    const res = await api("/api/watchlists/check-all", { method: "POST" });
    toast(`Checados ${res.checked || 0} monitores ativos · ${res.new_alerts || 0} novos alertas!`);
    loadWatchlists();
    loadAlerts();
  } finally {
    btn.disabled = false;
    btn.textContent = "⚡ Checar Todos Ativos";
  }
});

$("#wl-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const wid = $("#wl-id").value;
  const payload = {
    name: $("#wl-name").value.trim(),
    query: $("#wl-query").value.trim(),
    min_price: Number($("#wl-min").value || 0),
    max_price: Number($("#wl-max").value || 0),
    resale_price: Number($("#wl-resale").value || 0),
    interval_minutes: Number($("#wl-interval").value || 15),
    uf: $("#wl-uf").value.trim(),
    exclude_words: $("#wl-exclude").value.trim(),
    only_parts: $("#wl-only-parts").checked,
    enabled: $("#wl-enabled").checked,
  };
  if (wid) {
    await api(`/api/watchlists/${wid}`, { method: "PUT", body: JSON.stringify(payload) });
    toast("Monitor atualizado!");
  } else {
    await api("/api/watchlists", { method: "POST", body: JSON.stringify(payload) });
    toast("Peça adicionada ao Monitor!");
  }
  resetWlForm();
  loadWatchlists();
});

function renderWatchlists() {
  const el = $("#watchlists-list");
  const txtF = ($("#wl-filter-text")?.value || "").trim().toLowerCase();
  const catF = state.wlCatFilter || "";

  const filtered = state.watchlists.filter((w) => {
    const n = (w.name || "").toLowerCase();
    const q = (w.query || "").toLowerCase();
    if (txtF && !n.includes(txtF) && !q.includes(txtF)) return false;
    if (catF) {
      if (catF === "MOBO") return n.startsWith("mobo") || /a520|b550|b450|placa/.test(n + " " + q);
      if (catF === "CPU") return n.startsWith("cpu") || /ryzen|core i/.test(n + " " + q);
      if (catF === "RAM") return n.startsWith("ram") || /ddr4|ddr5|memoria/.test(n + " " + q);
      if (catF === "GPU") return n.startsWith("gpu") || /rtx|rx |gtx/.test(n + " " + q);
      if (catF === "WC") return n.startsWith("wc") || /water cooler/.test(n + " " + q);
      if (catF === "SSD") return n.startsWith("ssd") || /ssd|nvme/.test(n + " " + q);
      if (catF === "FONTE") return n.startsWith("fonte") || /fonte/.test(n + " " + q);
    }
    return true;
  });

  if (!filtered.length) {
    el.innerHTML = `<div class="empty-state"><h3>Nenhum monitor encontrado nesse filtro</h3><p>Limpe a busca ou selecione "Todas" acima.</p></div>`;
    return;
  }
  el.innerHTML = filtered
    .map((w) => {
      const targetProfit = w.resale_price > w.max_price ? w.resale_price - w.max_price : 0;
      const qEnc = encodeURIComponent(w.query);
      const qPlus = w.query.trim().replace(/\s+/g, "+");
      const qSlug = w.query.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      const ufPart = w.uf ? `estado-${w.uf.toLowerCase()}` : "brasil";
      const olxUrl = `https://www.olx.com.br/${ufPart}?q=${qEnc}&sf=1${w.min_price ? `&ps=${Math.round(w.min_price)}` : ""}${w.max_price ? `&pe=${Math.round(w.max_price)}` : ""}`;
      const fbUrl = `https://www.facebook.com/marketplace/search/?query=${qEnc}&sortBy=creation_time_descend${w.min_price ? `&minPrice=${Math.round(w.min_price)}` : ""}${w.max_price ? `&maxPrice=${Math.round(w.max_price)}` : ""}`;
      const amzUsedUrl = `https://www.amazon.com.br/s?k=${qPlus}&i=warehouse-deals&s=price-asc-rank${w.min_price ? `&low-price=${Math.round(w.min_price)}` : ""}${w.max_price ? `&high-price=${Math.round(w.max_price)}` : ""}`;
      const mlUsedUrl = `https://lista.mercadolivre.com.br/informatica/usado/${qSlug}_OrderId_PRICE_NoIndex_True`;
      const keepaUrl = `https://keepa.com/#!search/12-${qEnc}`;

      const bestOfferHtml = w.last_lowest_price > 0
        ? `<div class="wl-best-box">
             <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
               <span style="font-size:0.82rem;font-weight:700;color:#34d399;">🏪 Menor preço em: ${esc(w.last_best_source || "Clique em Checar Agora para atualizar loja")}</span>
               ${w.last_best_url ? `<a class="btn btn-accent btn-sm" href="${esc(w.last_best_url)}" target="_blank" rel="noopener" style="padding:3px 9px;font-size:0.78rem;">Abrir Oferta ↗</a>` : ""}
             </div>
             ${w.last_best_title ? `<div class="wl-best-title" title="${esc(w.last_best_title)}">${esc(w.last_best_title)}</div>` : ""}
           </div>`
        : "";

      return `
        <div class="wl-card ${w.enabled ? "" : "disabled"}">
          <div class="wl-head">
            <div>
              <div class="wl-title">${esc(w.name)}</div>
              <div class="muted">Busca: <code>${esc(w.query)}</code> · a cada ${w.interval_minutes} min</div>
            </div>
            <span class="badge ${w.enabled ? "badge-tier-hot" : ""}">${w.enabled ? "● Ativo" : "Pausado"}</span>
          </div>
          <div class="wl-meta">
            <div><span>Teto Compra</span><strong>${fmtBRL(w.max_price)}</strong></div>
            <div><span>Revenda Est.</span><strong>${w.resale_price ? fmtBRL(w.resale_price) : "—"}</strong></div>
            <div><span>Últ. Menor</span><strong class="${w.last_lowest_price && w.last_lowest_price <= w.max_price ? "text-green" : ""}">${w.last_lowest_price ? fmtBRL(w.last_lowest_price) : "—"}</strong></div>
          </div>
          ${bestOfferHtml}
          <div class="muted">
            Última checagem: ${fmtDate(w.last_checked_at)}
            ${targetProfit > 0 ? ` · Lucro alvo: <b class="text-green">+${fmtBRL(targetProfit)}</b>` : ""}
          </div>
          <div class="btn-group">
            <button class="btn btn-primary btn-sm" data-wl-check="${w.id}">⚡ Checar Agora</button>
            <button class="btn btn-ghost btn-sm" data-wl-search="${w.id}">🔍 Ver Todas Lojas</button>
            <button class="btn btn-ghost btn-sm" data-wl-toggle="${w.id}">${w.enabled ? "Pausar" : "Ativar"}</button>
            <button class="btn btn-ghost btn-sm" data-wl-edit="${w.id}">Editar</button>
            <button class="btn btn-danger btn-sm" data-wl-del="${w.id}">Excluir</button>
          </div>
          <div class="btn-group">
            <a class="qlink" href="${amzUsedUrl}" target="_blank" rel="noopener">♻️ Amazon Quase Novo ↗</a>
            <a class="qlink" href="${mlUsedUrl}" target="_blank" rel="noopener">♻️ ML Usados ↗</a>
            <a class="qlink" href="${olxUrl}" target="_blank" rel="noopener">OLX ↗</a>
            <a class="qlink" href="${fbUrl}" target="_blank" rel="noopener">Facebook ↗</a>
            <a class="qlink" href="${keepaUrl}" target="_blank" rel="noopener">Keepa ↗</a>
          </div>
        </div>`;
    })
    .join("");

  el.querySelectorAll("[data-wl-check]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.wlCheck;
      btn.disabled = true;
      btn.textContent = "Checando...";
      try {
        const res = await api(`/api/watchlists/${id}/check`, { method: "POST" });
        if (res.ok) {
          const where = res.best_source ? ` em ${res.best_source}` : "";
          toast(`Checado! Menor: ${res.lowest_price ? fmtBRL(res.lowest_price) + where : "—"} · ${res.deals_in_target} no teto`);
          loadWatchlists();
          loadAlerts();
        } else {
          toast(res.error || "Erro ao checar");
        }
      } finally {
        btn.disabled = false;
        btn.textContent = "⚡ Checar Agora";
      }
    });
  });

  el.querySelectorAll("[data-wl-search]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const wl = state.watchlists.find((x) => String(x.id) === btn.dataset.wlSearch);
      if (!wl) return;
      $("#q-input").value = wl.query;
      $("#f-min").value = wl.min_price || "";
      $("#f-max").value = wl.max_price || "";
      $("#f-resale").value = wl.resale_price || "";
      $("#f-uf").value = wl.uf || "";
      $("#f-exclude").value = wl.exclude_words || "";
      $("#f-only-parts").checked = !!wl.only_parts;
      switchTab("search");
      runSearch(false);
    });
  });

  el.querySelectorAll("[data-wl-toggle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const wl = state.watchlists.find((x) => String(x.id) === btn.dataset.wlToggle);
      if (!wl) return;
      await api(`/api/watchlists/${wl.id}`, {
        method: "PUT",
        body: JSON.stringify({ enabled: !wl.enabled }),
      });
      loadWatchlists();
    });
  });

  el.querySelectorAll("[data-wl-edit]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const wl = state.watchlists.find((x) => String(x.id) === btn.dataset.wlEdit);
      if (!wl) return;
      $("#wl-id").value = wl.id;
      $("#wl-name").value = wl.name;
      $("#wl-query").value = wl.query;
      $("#wl-min").value = wl.min_price;
      $("#wl-max").value = wl.max_price;
      $("#wl-resale").value = wl.resale_price;
      $("#wl-interval").value = wl.interval_minutes;
      $("#wl-uf").value = wl.uf || "";
      $("#wl-exclude").value = wl.exclude_words || "";
      $("#wl-only-parts").checked = !!wl.only_parts;
      $("#wl-enabled").checked = !!wl.enabled;
      $("#wl-form-title").textContent = `✏️ Editando: ${wl.name}`;
      $("#btn-wl-cancel-edit").classList.remove("hidden");
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });

  el.querySelectorAll("[data-wl-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Excluir este monitor?")) return;
      await api(`/api/watchlists/${btn.dataset.wlDel}`, { method: "DELETE" });
      toast("Monitor removido.");
      loadWatchlists();
    });
  });
}

$("#wl-filter-text").addEventListener("input", renderWatchlists);
$$("#wl-cat-bar .chip[data-wl-cat]").forEach((ch) => {
  ch.addEventListener("click", () => {
    $$("#wl-cat-bar .chip").forEach((c) => c.classList.remove("chip-active"));
    ch.classList.add("chip-active");
    state.wlCatFilter = ch.dataset.wlCat || "";
    renderWatchlists();
  });
});

/* ==================== ALERTS, FEED & SAVED ==================== */
async function loadAlerts() {
  const data = await api("/api/alerts");
  const alerts = data.alerts || [];
  const unread = data.unread || 0;
  const badge = $("#badge-alerts");
  badge.textContent = unread;
  badge.classList.toggle("hidden", unread === 0);

  const el = $("#alerts-list");
  if (!alerts.length) {
    el.innerHTML = `<div class="empty-state"><h3>Nenhum alerta ainda</h3><p>Ative um item no <b>Monitor Automático</b> (ou clique em "Checar Agora") para detectar oportunidades abaixo do seu teto.</p></div>`;
    return;
  }
  el.innerHTML = alerts
    .map(
      (a) => `
      <div class="alert-row ${a.is_read ? "" : "unread"}">
        <div class="alert-info">
          <div class="prod-badges" style="margin-bottom:4px;">
            <span class="badge badge-tier-hot">${a.alert_type === "price_drop" ? "📉 Queda de Preço" : a.alert_type === "telegram_match" ? "📡 Promo Canal Telegram" : "🔥 Oportunidade"}</span>
            <span class="badge">${esc(a.watchlist_name)}</span>
            <span class="badge">🏪 ${esc(a.merchant || a.source)}</span>
            ${a.telegram_sent ? `<span class="badge">✈️ Enviado Telegram</span>` : ""}
          </div>
          <div class="alert-title">${esc(a.title)}</div>
          <div class="muted">${fmtDate(a.created_at)}</div>
        </div>
        <div class="alert-right">
          <div style="text-align:right;">
            <div class="price-main">${fmtBRL(a.price)}</div>
            ${a.profit_estimate > 0 ? `<div class="text-green" style="font-size:0.82rem;font-weight:700;">Lucro +${fmtBRL(a.profit_estimate)} (${a.margin_pct}%)</div>` : ""}
          </div>
          <a class="btn btn-primary btn-sm" href="${esc(a.url)}" target="_blank" rel="noopener">Abrir ↗</a>
        </div>
      </div>`
    )
    .join("");
}

$("#btn-mark-read").addEventListener("click", async () => {
  await api("/api/alerts/read", { method: "POST" });
  loadAlerts();
});

$("#btn-clear-alerts").addEventListener("click", async () => {
  if (!confirm("Limpar histórico de alertas?")) return;
  await api("/api/alerts/clear", { method: "POST" });
  loadAlerts();
});

async function loadFeed() {
  const onlyHw = $("#feed-only-hw").checked ? "1" : "0";
  const el = $("#feed-list");
  el.innerHTML = `<p class="muted">Carregando promoções recentes do Gatry...</p>`;
  try {
    const data = await api(`/api/feed?only_hw=${onlyHw}`);
    const items = data.items || [];
    if (!items.length) {
      el.innerHTML = `<div class="empty-state"><p>Nenhuma promo de hardware nas últimas postagens do Gatry. Desmarque "Só Hardware" para ver todas as promos recentes.</p></div>`;
      return;
    }
    el.innerHTML = items
      .map(
        (it) => `
        <div class="alert-row">
          <div class="alert-info">
            <div class="alert-title">${esc(it.title)}</div>
            <div class="muted">🏪 ${esc(it.merchant)} · Gatry Comunidade</div>
          </div>
          <div class="alert-right">
            <div class="price-main text-green">${fmtBRL(it.price)}</div>
            <a class="btn btn-primary btn-sm" href="${esc(it.url)}" target="_blank" rel="noopener">Ver Promo ↗</a>
          </div>
        </div>`
      )
      .join("");
  } catch (_) {
    el.innerHTML = `<p class="muted">Não foi possível carregar o feed agora.</p>`;
  }
}
$("#btn-reload-feed").addEventListener("click", loadFeed);
$("#feed-only-hw").addEventListener("change", loadFeed);

async function loadSaved() {
  const data = await api("/api/saved");
  const deals = data.deals || [];
  const el = $("#saved-list");
  if (!deals.length) {
    el.innerHTML = `<div class="empty-state"><p>Nenhum achado salvo ainda. Clique em <b>💾</b> em qualquer resultado do buscador para guardar aqui.</p></div>`;
    return;
  }
  el.innerHTML = deals
    .map(
      (d) => `
      <div class="alert-row">
        <div class="alert-info">
          <div class="alert-title">${esc(d.title)}</div>
          <div class="muted">🏪 ${esc(d.merchant || d.source)} · ${fmtDate(d.created_at)}</div>
        </div>
        <div class="alert-right">
          <div class="price-main">${fmtBRL(d.price)}</div>
          <a class="btn btn-primary btn-sm" href="${esc(d.url)}" target="_blank" rel="noopener">Abrir ↗</a>
          <button class="btn btn-danger btn-sm" data-del-saved="${d.id}">Excluir</button>
        </div>
      </div>`
    )
    .join("");
  el.querySelectorAll("[data-del-saved]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/saved/${btn.dataset.delSaved}`, { method: "DELETE" });
      loadSaved();
    });
  });
}
$("#btn-reload-saved").addEventListener("click", loadSaved);

/* ==================== PC BUILDER & RESALE CALCULATOR ==================== */
async function loadBuild() {
  const data = await api("/api/build");
  state.buildItems = data.items || [];
  $("#badge-build").textContent = state.buildItems.length;
  renderBuild();
}

function renderBuild() {
  const listEl = $("#build-items-list");
  const items = state.buildItems;
  if (!items.length) {
    listEl.innerHTML = `<p class="muted">Nenhuma peça na montagem ainda. Adicione acima ou clique em <b>➕ Add PC</b> em qualquer resultado do buscador.</p>`;
  } else {
    listEl.innerHTML = items
      .map(
        (it) => `
        <div class="build-item">
          <div class="build-item-left">
            <span class="build-slot">${esc(it.slot)}</span>
            ${it.url ? `<a href="${esc(it.url)}" target="_blank" rel="noopener">${esc(it.title)}</a>` : `<span>${esc(it.title)}</span>`}
            ${it.source ? `<div class="muted" style="font-size:0.78rem;">🏪 ${esc(it.source)}</div>` : ""}
          </div>
          <div class="btn-group">
            <strong>${fmtBRL(it.price)}</strong>
            <button class="btn btn-danger btn-sm" data-del-build="${it.id}">✕</button>
          </div>
        </div>`
      )
      .join("");
    listEl.querySelectorAll("[data-del-build]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const res = await api(`/api/build/${btn.dataset.delBuild}`, { method: "DELETE" });
        state.buildItems = res.items || [];
        $("#badge-build").textContent = state.buildItems.length;
        renderBuild();
      });
    });
  }
  recalcBuildProfit();
}

function recalcBuildProfit() {
  const partsSum = state.buildItems.reduce((acc, x) => acc + Number(x.price || 0), 0);
  const extra = Number($("#calc-extra").value || 0);
  const totalCost = partsSum + extra;
  const sell = Number($("#calc-sell").value || 0);
  const feePct = Number($("#calc-fee").value || 0);
  const feeVal = sell * (feePct / 100);
  const netProfit = sell > 0 ? sell - feeVal - totalCost : 0;
  const roi = totalCost > 0 && sell > 0 ? (netProfit / totalCost) * 100 : 0;

  try {
    localStorage.setItem("radar_calc", JSON.stringify({
      extra: $("#calc-extra").value,
      sell: $("#calc-sell").value,
      fee: $("#calc-fee").value,
    }));
  } catch (_) {}

  $("#calc-summary").innerHTML = `
    <div class="calc-kpi"><span>Custo Total</span><strong>${fmtBRL(totalCost)}</strong></div>
    <div class="calc-kpi"><span>Taxa (${feePct}%)</span><strong class="text-amber">${fmtBRL(feeVal)}</strong></div>
    <div class="calc-kpi"><span>Lucro Líquido</span><strong class="${netProfit >= 0 ? "text-green" : "text-red"}">${sell > 0 ? (netProfit >= 0 ? "+" : "") + fmtBRL(netProfit) : "—"}</strong></div>
    <div class="calc-kpi"><span>ROI / Margem</span><strong class="${roi >= 20 ? "text-green" : roi > 0 ? "text-amber" : "text-red"}">${sell > 0 ? roi.toFixed(1) + "%" : "—"}</strong></div>
  `;
}

$("#build-add-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await api("/api/build", {
    method: "POST",
    body: JSON.stringify({
      slot: $("#b-slot").value,
      title: $("#b-title").value.trim(),
      price: Number($("#b-price").value || 0),
      source: $("#b-source").value.trim(),
    }),
  });
  if (res.ok) {
    state.buildItems = res.items || [];
    $("#badge-build").textContent = state.buildItems.length;
    $("#b-title").value = "";
    $("#b-price").value = "";
    $("#b-source").value = "";
    renderBuild();
    toast("Peça adicionada à montagem!");
  }
});

$("#btn-clear-build").addEventListener("click", async () => {
  if (!state.buildItems.length) return;
  if (!confirm("Limpar todas as peças da montagem atual?")) return;
  await api("/api/build/clear", { method: "POST" });
  state.buildItems = [];
  $("#badge-build").textContent = "0";
  renderBuild();
});

$("#btn-copy-ad").addEventListener("click", async () => {
  if (!state.buildItems.length) {
    toast("Adicione peças à montagem primeiro.");
    return;
  }
  const sell = Number($("#calc-sell").value || 0);
  const lines = [
    "🖥️ PC GAMER / INFORMÁTICA — CONFIGURAÇÃO COMPLETA:",
    "",
    ...state.buildItems.map((it) => `• ${it.slot}: ${it.title}`),
    "",
    sell > 0 ? `💰 Valor: ${fmtBRL(sell)}` : "",
    "✅ Testado, revisado e pronto para uso!",
  ].filter(Boolean);
  try {
    await navigator.clipboard.writeText(lines.join("\n"));
    toast("Anúncio copiado para a área de transferência!");
  } catch (_) {
    toast("Não foi possível copiar automaticamente.");
  }
});

["#calc-extra", "#calc-sell", "#calc-fee"].forEach((id) => {
  $(id).addEventListener("input", recalcBuildProfit);
});
$$(".chip[data-fee]").forEach((ch) => {
  ch.addEventListener("click", () => {
    $("#calc-fee").value = ch.dataset.fee;
    recalcBuildProfit();
  });
});

$$(".chip[data-target-roi]").forEach((ch) => {
  ch.addEventListener("click", () => {
    const partsSum = state.buildItems.reduce((acc, x) => acc + Number(x.price || 0), 0);
    const totalCost = partsSum + Number($("#calc-extra").value || 0);
    if (totalCost <= 0) {
      toast("Adicione peças primeiro para calcular o preço sugerido.");
      return;
    }
    const targetRoi = Number(ch.dataset.targetRoi) / 100;
    const fee = Math.min(0.45, Number($("#calc-fee").value || 0) / 100);
    // Exact selling price needed to net targetRoi after platform fee
    const suggested = Math.ceil((totalCost * (1 + targetRoi)) / (1 - fee) / 10) * 10;
    $("#calc-sell").value = suggested;
    recalcBuildProfit();
    toast(`Preço sugerido p/ +${ch.dataset.targetRoi}% líquido: ${fmtBRL(suggested)}`);
  });
});

/* ==================== HISTORY ==================== */
async function loadTrackedHistory() {
  const data = await api("/api/history");
  const list = data.tracked || [];
  const el = $("#tracked-queries-list");
  if (!list.length) {
    el.innerHTML = `<p class="muted">Faça algumas buscas no Buscador Manual para começar a gravar seu histórico local de preços.</p>`;
    return;
  }
  el.innerHTML = list
    .map(
      (t) => `
      <div class="tracked-item" data-hq="${esc(t.query_norm)}">
        <div>
          <strong>${esc(t.query_norm)}</strong>
          <div class="muted">${t.samples} coleta(s) · Última: ${fmtDate(t.last_seen)}</div>
        </div>
        <div style="text-align:right;">
          <div class="text-green"><b>Mín: ${fmtBRL(t.min_ever)}</b></div>
          <div class="muted">Máx: ${fmtBRL(t.max_ever)}</div>
        </div>
      </div>`
    )
    .join("");

  el.querySelectorAll("[data-hq]").forEach((item) => {
    item.addEventListener("click", async () => {
      const q = item.dataset.hq;
      const res = await api(`/api/history?q=${encodeURIComponent(q)}`);
      $("#history-detail-title").textContent = `Evolução: ${q}`;
      $("#history-detail-chart").innerHTML = renderSvgChart(res.history || []);
      $("#history-detail-box").classList.remove("hidden");
    });
  });
}

/* ==================== SETTINGS & TELEGRAM ==================== */
async function loadSettings() {
  const data = await api("/api/settings");
  const s = data.settings || {};
  state.settings = s;
  $("#set-tg-enabled").checked = s.telegram_enabled === "1";
  $("#set-tg-token").value = s.telegram_bot_token || "";
  $("#set-tg-chat").value = s.telegram_chat_id || "";
  $("#set-wa-enabled").checked = s.whatsapp_enabled === "1";
  $("#set-wa-phone").value = s.whatsapp_phone || "";
  $("#set-wa-key").value = s.whatsapp_apikey || "";
  $("#set-default-uf").value = s.default_uf || "";
  $("#set-global-exclude").value = s.global_exclude_words || "";
  if (s.default_uf && !$("#f-uf").value) $("#f-uf").value = s.default_uf;
}

function showTgFeedback(ok, msg) {
  const fb = $("#tg-feedback");
  fb.textContent = msg;
  fb.className = `feedback ${ok ? "ok" : "err"}`;
  fb.classList.remove("hidden");
}

function showWaFeedback(ok, msg) {
  const fb = $("#wa-feedback");
  fb.textContent = msg;
  fb.className = `feedback ${ok ? "ok" : "err"}`;
  fb.classList.remove("hidden");
}

$("#whatsapp-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await api("/api/settings", {
    method: "POST",
    body: JSON.stringify({
      whatsapp_enabled: $("#set-wa-enabled").checked ? "1" : "0",
      whatsapp_phone: $("#set-wa-phone").value.trim(),
      whatsapp_apikey: $("#set-wa-key").value.trim(),
    }),
  });
  showWaFeedback(true, "Configurações do WhatsApp salvas!");
  toast("WhatsApp salvo!");
});

$("#btn-test-wa").addEventListener("click", async () => {
  const res = await api("/api/whatsapp/test", {
    method: "POST",
    body: JSON.stringify({
      phone: $("#set-wa-phone").value.trim(),
      apikey: $("#set-wa-key").value.trim(),
    }),
  });
  showWaFeedback(res.ok, res.message || (res.ok ? "Enviado!" : "Falha no envio."));
});

$("#settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await api("/api/settings", {
    method: "POST",
    body: JSON.stringify({
      telegram_enabled: $("#set-tg-enabled").checked ? "1" : "0",
      telegram_bot_token: $("#set-tg-token").value.trim(),
      telegram_chat_id: $("#set-tg-chat").value.trim(),
    }),
  });
  showTgFeedback(true, "Configurações do Telegram salvas!");
  toast("Telegram salvo!");
});

$("#btn-detect-chat").addEventListener("click", async () => {
  const token = $("#set-tg-token").value.trim();
  const res = await api("/api/telegram/detect", {
    method: "POST",
    body: JSON.stringify({ bot_token: token }),
  });
  if (res.ok && res.chat_id) {
    $("#set-tg-chat").value = res.chat_id;
    showTgFeedback(true, res.message);
  } else {
    showTgFeedback(false, res.message || "Não foi possível detectar o Chat ID.");
  }
});

$("#btn-test-tg").addEventListener("click", async () => {
  const res = await api("/api/telegram/test", {
    method: "POST",
    body: JSON.stringify({
      bot_token: $("#set-tg-token").value.trim(),
      chat_id: $("#set-tg-chat").value.trim(),
    }),
  });
  showTgFeedback(res.ok, res.message || (res.ok ? "Enviado!" : "Falha no envio."));
});

$("#btn-save-filters").addEventListener("click", async () => {
  await api("/api/settings", {
    method: "POST",
    body: JSON.stringify({
      default_uf: $("#set-default-uf").value.trim().toUpperCase(),
      global_exclude_words: $("#set-global-exclude").value.trim(),
    }),
  });
  toast("Filtros globais salvos!");
});

$("#btn-export-backup").addEventListener("click", async () => {
  const data = await api("/api/backup");
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `radar-hardware-backup-${new Date().toISOString().slice(0, 10)}.json`;
  a.click();
  toast("Backup JSON exportado (sem seu token do Telegram)!");
});

/* ==================== COUPONS RADAR (TELEGRAM CHANNELS) ==================== */
async function loadCoupons(fromPoll = false) {
  try {
    const data = await api("/api/coupons?limit=150");
    if (!data.ok) return;
    const list = data.coupons || [];
    const maxId = list.length ? Math.max(...list.map((c) => Number(c.id || 0))) : 0;

    // Alert user with beep + toast if brand-new active coupon arrived during background poll
    if (fromPoll && state.lastMaxCouponId > 0 && maxId > state.lastMaxCouponId) {
      const freshOnes = list.filter((c) => Number(c.id) > state.lastMaxCouponId && c.is_coupon && !c.is_expired);
      if (freshOnes.length) {
        const top = freshOnes[0];
        if ($("#cp-sound")?.checked) playCouponBeep();
        toast(`🎟️ Novo cupom (${top.store}): ${top.codes_list?.length ? top.codes_list[0] : (top.discount || "Confira agora!")}`);
      }
    }
    if (maxId > state.lastMaxCouponId) state.lastMaxCouponId = maxId;

    state.coupons = list;
    state.channels = data.channels || [];
    $("#badge-coupons").textContent = data.active_coupons || 0;
    $("#cp-fwd-tg").checked = !!data.coupons_forward_telegram;
    $("#coupons-last-sync").textContent = data.last_coupons_at
      ? `Última leitura: ${fmtAgo(data.last_coupons_at)} · checa a cada ${data.coupons_interval_seconds || 45}s`
      : "Aguardando primeira leitura dos canais...";

    // Populate channel filter dropdown
    const chSel = $("#cp-channel");
    const curCh = chSel.value;
    chSel.innerHTML =
      `<option value="">Todos os canais (${state.channels.length})</option>` +
      state.channels.map((c) => `<option value="${esc(c.username)}">@${esc(c.username)}</option>`).join("");
    chSel.value = curCh;

    renderCoupons();
    renderChannels();
  } catch (_) {}
}

function renderCoupons() {
  const container = $("#coupons-list");
  const q = ($("#cp-search").value || "").trim().toLowerCase();
  const storeF = $("#cp-store").value;
  const chF = $("#cp-channel").value;
  const onlyCoupons = $("#cp-only-coupons").checked;
  const onlyCodes = $("#cp-only-codes").checked;
  const onlyHw = $("#cp-only-hw").checked;
  const hideExpired = $("#cp-hide-expired").checked;

  let list = [...state.coupons];
  if (onlyCoupons) list = list.filter((c) => c.is_coupon);
  if (onlyCodes) list = list.filter((c) => c.codes_list && c.codes_list.length > 0);
  if (onlyHw) list = list.filter((c) => c.is_hardware);
  if (hideExpired) list = list.filter((c) => !c.is_expired);
  if (storeF) list = list.filter((c) => c.store === storeF);
  if (chF) list = list.filter((c) => c.channel === chF);
  if (q) {
    list = list.filter(
      (c) =>
        (c.text || "").toLowerCase().includes(q) ||
        (c.codes || "").toLowerCase().includes(q) ||
        (c.store || "").toLowerCase().includes(q) ||
        (c.channel || "").toLowerCase().includes(q)
    );
  }

  if (!list.length) {
    container.innerHTML = `
      <div class="empty-state">
        <h3>Nenhum cupom com esses filtros agora</h3>
        <p>Clique em <b>↻ Checar Canais Agora</b> acima ou desmarque algum filtro (como "Só com código" ou "Só Hardware") para ver todas as ofertas recentes dos seus canais.</p>
      </div>`;
    return;
  }

  const nowSec = Math.floor(Date.now() / 1000);
  container.innerHTML = list
    .slice(0, 60)
    .map((c) => {
      const isFresh = !c.is_expired && (nowSec - Number(c.posted_at || 0)) < 1800;
      const cls = c.is_expired ? "expired" : isFresh ? "fresh" : "";
      const codesHtml = (c.codes_list || [])
        .map(
          (code) =>
            `<button type="button" class="btn-copy-code" data-copy-code="${esc(code)}">📋 COPIAR: ${esc(code)}</button>`
        )
        .join("");

      return `
        <article class="coupon-card ${cls}">
          <div>
            <div class="prod-badges" style="margin-bottom:8px;">
              <span class="badge">🏪 ${esc(c.store)}</span>
              ${c.discount ? `<span class="badge badge-discount">🔥 ${esc(c.discount)}</span>` : ""}
              ${c.is_hardware ? `<span class="badge badge-tier-good">🖥️ Hardware</span>` : ""}
              ${c.is_expired ? `<span class="badge badge-tier-high">❌ Esgotado</span>` : isFresh ? `<span class="badge badge-tier-hot">⚡ Recente</span>` : ""}
              <span class="badge">@${esc(c.channel)} · ${fmtAgo(c.posted_at)}</span>
            </div>
            ${codesHtml ? `<div class="coupon-codes-row" style="margin-bottom:8px;">${codesHtml}</div>` : ""}
            <div class="coupon-text">${esc(c.text)}</div>
          </div>
          <div class="prod-actions">
            <a class="btn btn-primary btn-sm" href="${esc(c.action_url || c.post_url)}" target="_blank" rel="noopener">🔗 Resgatar / Abrir ↗</a>
            <a class="btn btn-ghost btn-sm" href="${esc(c.post_url)}" target="_blank" rel="noopener">✈️ Post Telegram</a>
          </div>
        </article>`;
    })
    .join("");

  container.querySelectorAll("[data-copy-code]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const code = btn.dataset.copyCode;
      try {
        await navigator.clipboard.writeText(code);
        const orig = btn.textContent;
        btn.textContent = `✅ COPIADO: ${code}`;
        toast(`Cupom ${code} copiado!`);
        setTimeout(() => { btn.textContent = orig; }, 2200);
      } catch (_) {
        toast(`Cupom: ${code}`);
      }
    });
  });
}

function renderChannels() {
  const el = $("#channels-list");
  if (!state.channels.length) {
    el.innerHTML = `<p class="muted">Nenhum canal cadastrado.</p>`;
    return;
  }
  el.innerHTML = state.channels
    .map(
      (ch) => `
      <div class="channel-pill ${ch.enabled ? "" : "off"}">
        <div style="min-width:0;">
          <div><strong>@${esc(ch.username)}</strong></div>
          <div class="muted" style="font-size:0.75rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(ch.title || "")} · ${esc(ch.last_status || "aguardando")}</div>
        </div>
        <div class="btn-group">
          <button class="btn btn-ghost btn-sm" data-ch-toggle="${ch.id}">${ch.enabled ? "Pausar" : "Ativar"}</button>
          <button class="btn btn-danger btn-sm" data-ch-del="${ch.id}">✕</button>
        </div>
      </div>`
    )
    .join("");

  el.querySelectorAll("[data-ch-toggle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const ch = state.channels.find((x) => String(x.id) === btn.dataset.chToggle);
      if (!ch) return;
      await api(`/api/coupons/channels/${ch.id}`, {
        method: "PUT",
        body: JSON.stringify({ enabled: !ch.enabled }),
      });
      loadCoupons();
    });
  });

  el.querySelectorAll("[data-ch-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Remover este canal do radar de cupons?")) return;
      await api(`/api/coupons/channels/${btn.dataset.chDel}`, { method: "DELETE" });
      loadCoupons();
    });
  });
}

$("#btn-refresh-coupons").addEventListener("click", async () => {
  const btn = $("#btn-refresh-coupons");
  btn.disabled = true;
  btn.textContent = "Checando...";
  try {
    const res = await api("/api/coupons/refresh", { method: "POST" });
    const mTxt = res.watchlist_matches ? ` · 🎯 ${res.watchlist_matches} match(es) nos monitores!` : "";
    toast(`Canais atualizados (${res.checked || 0}) · ${res.new_coupons || 0} cupons novos${mTxt}`);
    await loadCoupons(false);
    if (res.watchlist_matches) { loadAlerts(); loadWatchlists(); }
  } finally {
    btn.disabled = false;
    btn.textContent = "↻ Checar Canais Agora";
  }
});

$("#add-channel-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const inp = $("#new-channel-input");
  const btn = $("#btn-add-channel");
  btn.disabled = true;
  btn.textContent = "Validando...";
  try {
    const res = await api("/api/coupons/channels", {
      method: "POST",
      body: JSON.stringify({ username: inp.value.trim() }),
    });
    if (res.ok) {
      inp.value = "";
      toast(`Canal @${res.username} adicionado (${res.imported || 0} posts importados)!`);
      loadCoupons(false);
    } else {
      toast(res.error || "Não foi possível adicionar este canal.");
    }
  } finally {
    btn.disabled = false;
    btn.textContent = "➕ Adicionar Canal";
  }
});

$("#cp-fwd-tg").addEventListener("change", async () => {
  const val = $("#cp-fwd-tg").checked ? "1" : "0";
  await api("/api/settings", { method: "POST", body: JSON.stringify({ coupons_forward_telegram: val }) });
  toast(val === "1" ? "Cupons novos serão encaminhados pro seu Bot do Telegram!" : "Encaminhamento de cupons pro Telegram desativado.");
});

["#cp-search", "#cp-store", "#cp-channel", "#cp-only-coupons", "#cp-only-codes", "#cp-only-hw", "#cp-hide-expired"].forEach((id) => {
  $(id).addEventListener("input", renderCoupons);
  $(id).addEventListener("change", renderCoupons);
});

/* ==================== INIT ==================== */
(async function init() {
  try {
    const savedCalc = JSON.parse(localStorage.getItem("radar_calc") || "null");
    if (savedCalc) {
      if (savedCalc.extra !== undefined) $("#calc-extra").value = savedCalc.extra;
      if (savedCalc.sell !== undefined) $("#calc-sell").value = savedCalc.sell;
      if (savedCalc.fee !== undefined) $("#calc-fee").value = savedCalc.fee;
    }
  } catch (_) {}
  renderDefaultUsedLinks();
  await Promise.all([refreshHealth(), loadCoupons(false), loadWatchlists(), loadAlerts(), loadBuild(), loadSettings()]);
  renderDefaultUsedLinks();
  setInterval(() => {
    refreshHealth();
    loadAlerts();
    loadCoupons(true);
  }, 25000);
})();
