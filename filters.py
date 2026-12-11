import re
import statistics
import unicodedata
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, quote_plus

WHOLE_SYSTEM_WORDS = [
    "pc gamer",
    "pc completo",
    "computador completo",
    "computador gamer",
    "computador ",
    "notebook",
    "laptop",
    "ultrabook",
    "macbook",
    "all in one",
    "all-in-one",
    "workstation completa",
    "mini pc",
    "steam deck",
    "rog ally",
    "legion go",
]

ACCESSORY_WORDS = [
    "suporte para",
    "suporte gpu",
    "suporte placa",
    "cabo adaptador",
    "adaptador ",
    "riser",
    "extensor",
    "adesivo",
    "pelicula",
    "capa para",
    "case para",
    "case externo",
    "gaveta ",
    "dissipador ",
    "thermal pad",
    "pasta termica",
    "manual ",
    "chaveiro",
    "backplate avulso",
    "ventoinha de reposicao",
    "fan de reposicao",
]

STOPWORDS = {
    "de", "da", "do", "das", "dos", "para", "com", "sem", "em", "no", "na",
    "placa", "memoria", "processador", "fonte", "gabinete", "cooler", "novo",
    "usado", "original", "gamer", "pc", "gb", "tb", "mhz", "ddr", "amd",
    "intel", "nvidia", "geforce", "radeon", "mae", "video",
}


def normalize_text(text: str) -> str:
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", text)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[^a-z0-9.\-+/\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def parse_brl_price(text: str) -> float:
    if not text:
        return 0.0
    m = re.search(r"(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}|\d{1,3}(?:\.\d{3})+)", str(text))
    if not m:
        return 0.0
    raw = m.group(1).replace(".", "").replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return 0.0


def extract_required_tokens(query: str) -> Tuple[List[str], List[str]]:
    """
    Splits normalized query tokens into:
      - strict_tokens: model numbers / alphanumeric codes like 4060, 5600, b550m, 1tb, 16gb, ddr4, rtx, rx, nvme
      - soft_tokens: other meaningful words
    """
    q_norm = normalize_text(query)
    raw_tokens = [t for t in re.split(r"[\s\-_/]+", q_norm) if len(t) >= 2]
    strict = []
    soft = []
    for tok in raw_tokens:
        has_digit = any(c.isdigit() for c in tok)
        if has_digit or tok in {"rtx", "gtx", "rx", "nvme", "ssd", "hdd", "am4", "am5", "lga", "atx", "sfx", "ryzen", "xeon", "ddr3", "ddr4", "ddr5"}:
            strict.append(tok)
        elif tok not in STOPWORDS:
            soft.append(tok)
    return strict, soft


def matches_query(title: str, query: str, exact_model: bool = False) -> bool:
    t_norm = normalize_text(title)
    t_compact = t_norm.replace(" ", "")
    q_norm = normalize_text(query)
    strict, soft = extract_required_tokens(query)

    # Every strict model token (e.g., 4060, 5600, b550m, ddr4, 16gb) must appear
    for tok in strict:
        if tok in t_norm or tok in t_compact:
            continue
        if tok == "1tb" and ("1000gb" in t_compact or "960gb" in t_compact or "1024gb" in t_compact):
            continue
        if tok == "500gb" and ("480gb" in t_compact or "512gb" in t_compact):
            continue
        if tok == "2tb" and ("2000gb" in t_compact or "1920gb" in t_compact):
            continue
        return False

    # Avoid numeric confusion like searching "5600" and matching "56000" or "4060" matching "14060"
    for tok in strict:
        if tok.isdigit() and len(tok) >= 3:
            if not re.search(rf"(?<![0-9]){re.escape(tok)}(?![0-9])", t_norm):
                return False
            # Optional exact variant guard: e.g. "4060" shouldn't match "4060 ti" or "5600" match "5600g/5600x/5600gt"
            if exact_model:
                if re.search(rf"(?<![0-9]){re.escape(tok)}(?:ti|super|xt|x|g|gt|gti|f|k|kf|ks)\b", t_norm):
                    return False
                if re.search(rf"(?<![0-9]){re.escape(tok)}\s+(?:ti|super|xt)\b", t_norm) and not re.search(rf"{re.escape(tok)}\s*(?:ti|super|xt)", q_norm):
                    return False

    if not strict and soft:
        hits = sum(1 for tok in soft if tok in t_norm)
        if hits < max(1, (len(soft) + 1) // 2):
            return False

    return True


def is_rejected_item(
    item: Dict[str, Any],
    query: str,
    min_price: float = 0.0,
    max_price: float = 0.0,
    exclude_words: Optional[List[str]] = None,
    only_parts: bool = True,
    exact_model: bool = False,
) -> Tuple[bool, str]:
    title = item.get("title", "")
    category = item.get("category", "")
    price = float(item.get("price") or 0)

    if price <= 0:
        return True, "sem_preco"
    if min_price > 0 and price < min_price:
        return True, "abaixo_minimo"
    if max_price > 0 and price > max_price:
        return True, "acima_maximo"

    q_norm = normalize_text(query)
    t_norm = normalize_text(title)
    c_norm = normalize_text(category)
    combined = f"{t_norm} {c_norm}"

    # Relevance check
    if not matches_query(title, query, exact_model=exact_model):
        return True, "irrelevante"

    # Whole system filter (PC Gamer / Notebook) when searching for a standalone part
    if only_parts:
        user_wants_system = any(w.strip() in q_norm for w in ["notebook", "laptop", "pc gamer", "pc completo", "computador", "all in one", "mini pc"])
        if not user_wants_system:
            for w in WHOLE_SYSTEM_WORDS:
                if w in combined:
                    return True, "pc_ou_notebook"
            if "kit upgrade" in combined and "kit" not in q_norm:
                return True, "kit_upgrade"

        # Accessory filter unless user specifically searched for it
        for w in ACCESSORY_WORDS:
            w_clean = w.strip()
            if w_clean in t_norm and w_clean not in q_norm:
                # Special guard: don't filter SSD NVMe if title says "com dissipador"
                if w_clean == "dissipador" and ("ssd" in t_norm or "nvme" in t_norm or "memoria" in t_norm or "ram" in t_norm):
                    continue
                return True, f"acessorio:{w_clean}"

    # Exclude words (global + per-search)
    if exclude_words:
        for raw_w in exclude_words:
            w = normalize_text(raw_w)
            if not w or len(w) < 2:
                continue
            if w in q_norm:
                continue
            if w in t_norm:
                return True, f"excluido:{w}"

    return False, ""


def enrich_and_score_results(
    items: List[Dict[str, Any]],
    query: str,
    min_price: float = 0.0,
    max_price: float = 0.0,
    resale_price: float = 0.0,
    exclude_words: Optional[List[str]] = None,
    only_parts: bool = True,
    exact_model: bool = False,
) -> Dict[str, Any]:
    filtered = []
    rejected_count = 0
    rejected_reasons: Dict[str, int] = {}

    for item in items:
        rej, reason = is_rejected_item(
            item,
            query=query,
            min_price=min_price,
            max_price=max_price,
            exclude_words=exclude_words,
            only_parts=only_parts,
            exact_model=exact_model,
        )
        if rej:
            rejected_count += 1
            key = reason.split(":")[0]
            rejected_reasons[key] = rejected_reasons.get(key, 0) + 1
            continue
        filtered.append(dict(item))

    # Deduplicate: merge Buscapé/Zoom duplicates while preserving distinct direct stores (KaBuM, Guerra Digital, CiaPC, etc.)
    deduped = []
    seen_map: Dict[Tuple[str, str, int], int] = {}
    generic_merchants = {"buscape", "zoom", ""}
    for it in sorted(filtered, key=lambda x: x["price"]):
        sig_title = normalize_text(it["title"])[:46]
        sig_price = int(round(it["price"]))
        src_group = "mosaico" if it.get("source_id") in ("buscape", "zoom") else (it.get("source_id") or "")
        sig = (src_group, sig_title, sig_price)
        if sig in seen_map:
            existing_idx = seen_map[sig]
            existing = deduped[existing_idx]
            ex_m = normalize_text(existing.get("merchant") or "")
            new_m = normalize_text(it.get("merchant") or "")
            if ex_m in generic_merchants and new_m not in generic_merchants:
                deduped[existing_idx] = it
            continue
        seen_map[sig] = len(deduped)
        deduped.append(it)

    prices = [x["price"] for x in deduped if x["price"] > 0]
    lowest = min(prices) if prices else 0.0
    median = round(statistics.median(prices), 2) if prices else 0.0
    avg = round(sum(prices) / len(prices), 2) if prices else 0.0

    # Reference resale price: user-supplied OR market median
    ref_resale = resale_price if resale_price > 0 else median

    for it in deduped:
        p = it["price"]
        if ref_resale > 0 and p > 0:
            profit = round(ref_resale - p, 2)
            margin_pct = round((profit / p) * 100.0, 1)
        else:
            profit = 0.0
            margin_pct = 0.0

        it["ref_resale"] = round(ref_resale, 2)
        it["profit_estimate"] = profit
        it["margin_pct"] = margin_pct

        # Classification badge
        if (max_price > 0 and p <= max_price) or margin_pct >= 20.0:
            it["deal_tier"] = "hot"
            it["deal_label"] = "Oportunidade"
        elif margin_pct >= 8.0 or (median > 0 and p <= median * 0.94):
            it["deal_tier"] = "good"
            it["deal_label"] = "Bom Preço"
        elif median > 0 and p > median * 1.15:
            it["deal_tier"] = "high"
            it["deal_label"] = "Acima da Média"
        else:
            it["deal_tier"] = "normal"
            it["deal_label"] = "Na Média"

        # Add Keepa link for Amazon offers or general Keepa BR search
        it["keepa_url"] = f"https://keepa.com/#!search/12-{quote(query.strip())}"

    return {
        "items": deduped,
        "stats": {
            "total_raw": len(items),
            "total_filtered": len(deduped),
            "rejected_count": rejected_count,
            "rejected_reasons": rejected_reasons,
            "lowest_price": round(lowest, 2),
            "median_price": median,
            "avg_price": avg,
            "ref_resale": round(ref_resale, 2),
        },
    }


def build_quick_links(
    query: str,
    min_price: float = 0.0,
    max_price: float = 0.0,
    uf: str = "",
) -> List[Dict[str, str]]:
    """
    Generates smart 1-click search links pre-filtered by price and sorted by lowest/newest
    for platforms with login/anti-bot walls (OLX, Facebook Marketplace, ML, Shopee, etc.).
    """
    q = query.strip()
    q_plus = quote_plus(q)
    q_pct = quote(q)
    q_slug = re.sub(r"[^a-z0-9]+", "-", normalize_text(q)).strip("-")

    # OLX Brazil (sorted by newest sf=1, optional UF, optional price range)
    uf_clean = re.sub(r"[^a-z]", "", (uf or "").lower())
    olx_region = f"estado-{uf_clean}" if len(uf_clean) == 2 else "brasil"
    olx_params = [f"q={q_pct}", "sf=1"]
    if min_price > 0:
        olx_params.append(f"ps={int(min_price)}")
    if max_price > 0:
        olx_params.append(f"pe={int(max_price)}")
    olx_url = f"https://www.olx.com.br/{olx_region}?{'&'.join(olx_params)}"

    # Facebook Marketplace (sorted by creation_time_descend + min/max price)
    fb_params = [f"query={q_pct}", "sortBy=creation_time_descend", "exact=false"]
    if min_price > 0:
        fb_params.append(f"minPrice={int(min_price)}")
    if max_price > 0:
        fb_params.append(f"maxPrice={int(max_price)}")
    fb_url = f"https://www.facebook.com/marketplace/search/?{'&'.join(fb_params)}"

    # Mercado Livre (sorted by lowest price; plus used filter link)
    ml_price_seg = ""
    if min_price > 0 or max_price > 0:
        pmin = int(min_price) if min_price > 0 else 0
        pmax = int(max_price) if max_price > 0 else 0
        ml_price_seg = f"_PriceRange_{pmin}BRL-{pmax}BRL"
    ml_url = f"https://lista.mercadolivre.com.br/{q_slug}_OrderId_PRICE{ml_price_seg}"
    ml_used_url = f"https://lista.mercadolivre.com.br/{q_slug}_OrderId_PRICE_ITEM*CONDITION_2230581{ml_price_seg}"

    # Shopee BR (sorted by lowest price)
    sh_params = [f"keyword={q_pct}", "sortBy=price", "order=asc"]
    if min_price > 0:
        sh_params.append(f"minPrice={int(min_price)}")
    if max_price > 0:
        sh_params.append(f"maxPrice={int(max_price)}")
    shopee_url = f"https://shopee.com.br/search?{'&'.join(sh_params)}"

    # Amazon BR (new + Amazon Quase Novo / Warehouse Deals)
    amz_price_params = []
    if min_price > 0:
        amz_price_params.append(f"low-price={int(min_price)}")
    if max_price > 0:
        amz_price_params.append(f"high-price={int(max_price)}")
    amz_price_qs = ("&" + "&".join(amz_price_params)) if amz_price_params else ""

    amz_url = f"https://www.amazon.com.br/s?k={q_plus}&s=price-asc-rank{amz_price_qs}"
    amz_used_price_url = (
        f"https://www.amazon.com.br/s?k={q_plus}&i=warehouse-deals&s=price-asc-rank{amz_price_qs}"
    )
    amz_used_rel_url = (
        f"https://www.amazon.com.br/s?k={q_plus}&i=warehouse-deals{amz_price_qs}"
    )

    # Mercado Livre Usados (published today = hot deals!)
    ml_used_today_url = (
        f"https://lista.mercadolivre.com.br/{q_slug}"
        f"_OrderId_PRICE_ITEM*CONDITION_2230581_PublishedToday_YES{ml_price_seg}"
    )

    # KaBuM! & ChipArt (direct + OpenBox)
    kabum_url = f"https://www.kabum.com.br/busca/{q_slug}"
    kabum_openbox_url = "https://www.kabum.com.br/openbox"
    chipart_url = f"https://www.chipart.com.br/pesquisa?t={q_plus}"
    chipart_openbox_url = f"https://www.chipart.com.br/pesquisa?t={q_plus}&f_departamento=openbox"

    # AliExpress BR (sorted by lowest price + optional price range)
    ali_params = [f"SearchText={q_plus}", "SortType=price_asc"]
    if min_price > 0:
        ali_params.append(f"minPrice={int(min_price)}")
    if max_price > 0:
        ali_params.append(f"maxPrice={int(max_price)}")
    aliexpress_url = f"https://pt.aliexpress.com/wholesale?{'&'.join(ali_params)}"

    # Magazine Luiza (sorted by lowest price)
    magalu_url = f"https://www.magazineluiza.com.br/busca/{q_plus}/?sortOrientation=asc&sortType=price"

    # Keepa BR (price history on Amazon BR - domain 12)
    keepa_url = f"https://keepa.com/#!search/12-{q_pct}"

    # Pichau & Terabyte (PC hardware giants)
    pichau_url = f"https://www.pichau.com.br/search?q={q_pct}&sort=price-asc"
    terabyte_url = f"https://www.terabyteshop.com.br/busca?str={q_plus}"

    return [
        # Grupo: Usados & Seminovos (Garimpo)
        {"name": "Amazon Quase Novo (Menor preço)", "group": "used", "tag": "usados", "url": amz_used_price_url, "color": "#14b8a6"},
        {"name": "Amazon Quase Novo (Relevância)", "group": "used", "tag": "usados", "url": amz_used_rel_url, "color": "#0d9488"},
        {"name": "ML Usados (Menor preço)", "group": "used", "tag": "usados", "url": ml_used_url, "color": "#eab308"},
        {"name": "ML Usados (Publicados Hoje)", "group": "used", "tag": "usados", "url": ml_used_today_url, "color": "#f59e0b"},
        {"name": "OLX (Mais recentes)", "group": "used", "tag": "usados", "url": olx_url, "color": "#8b5cf6"},
        {"name": "Facebook Marketplace", "group": "used", "tag": "usados", "url": fb_url, "color": "#3b82f6"},
        {"name": "KaBuM! OpenBox", "group": "used", "tag": "usados", "url": kabum_openbox_url, "color": "#fb923c"},
        {"name": "ChipArt OpenBox", "group": "used", "tag": "usados", "url": chipart_openbox_url, "color": "#38bdf8"},
        # Grupo: Suas Lojas Favoritas (1 Clique)
        {"name": "Shopee", "group": "new", "tag": "loja", "url": shopee_url, "color": "#f97316"},
        {"name": "Amazon BR", "group": "new", "tag": "loja", "url": amz_url, "color": "#0ea5e9"},
        {"name": "Mercado Livre", "group": "new", "tag": "loja", "url": ml_url, "color": "#eab308"},
        {"name": "AliExpress", "group": "new", "tag": "loja", "url": aliexpress_url, "color": "#ef4444"},
        {"name": "KaBuM!", "group": "new", "tag": "loja", "url": kabum_url, "color": "#ff6500"},
        {"name": "Pichau", "group": "new", "tag": "loja", "url": pichau_url, "color": "#dc2626"},
        {"name": "Terabyte", "group": "new", "tag": "loja", "url": terabyte_url, "color": "#f43f5e"},
        {"name": "Magazine Luiza", "group": "new", "tag": "loja", "url": magalu_url, "color": "#2563eb"},
        {"name": "ChipArt", "group": "new", "tag": "loja", "url": chipart_url, "color": "#38bdf8"},
        {"name": "Keepa BR (Histórico)", "group": "new", "tag": "historico", "url": keepa_url, "color": "#10b981"},
    ]
