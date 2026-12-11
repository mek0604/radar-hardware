import gzip
import html
import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, quote_plus

from filters import normalize_text, parse_brl_price

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip",
}

# In-memory TTL cache to keep searches instant and respectful
_CACHE: Dict[str, Tuple[float, Any]] = {}
CACHE_TTL_SECONDS = 180


def _http_get(
    url: str,
    timeout: int = 10,
    extra_headers: Optional[Dict[str, str]] = None,
    encoding: Optional[str] = None,
) -> str:
    hdrs = dict(DEFAULT_HEADERS)
    if extra_headers:
        hdrs.update(extra_headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        enc = (resp.headers.get("Content-Encoding") or "").lower()
        if enc == "gzip" or (len(raw) >= 2 and raw[:2] == b"\x1f\x8b"):
            raw = gzip.decompress(raw)
        if encoding:
            return raw.decode(encoding, errors="ignore")
        # Respect Content-Type charset when provided (e.g. iso-8859-1 on Tray/CiaPC)
        ct = (resp.headers.get("Content-Type") or "").lower()
        m_cs = re.search(r"charset=([a-z0-9\-_]+)", ct)
        charset = m_cs.group(1) if m_cs else "utf-8"
        try:
            return raw.decode(charset, errors="ignore")
        except LookupError:
            return raw.decode("utf-8", errors="ignore")


# ==================== 1. KABUM! (JSON API v2) ====================
def search_kabum(query: str, limit: int = 36) -> List[Dict[str, Any]]:
    url = (
        "https://servicespub.prod.api.aws.grupokabum.com.br/catalog/v2/products"
        f"?query={quote(query)}&page_number=1&page_size={limit}"
    )
    txt = _http_get(url, timeout=10, extra_headers={"Accept": "application/json"})
    payload = json.loads(txt)
    out: List[Dict[str, Any]] = []

    for entry in payload.get("data") or []:
        attrs = entry.get("attributes") or {}
        if not attrs.get("available", True):
            continue
        title = (attrs.get("title") or "").strip()
        if not title:
            continue

        pix_price = float(attrs.get("price_with_discount") or 0)
        card_price = float(attrs.get("price") or 0)
        old_price = float(attrs.get("old_price") or 0)

        offer = attrs.get("offer")
        if isinstance(offer, dict):
            off_pix = float(offer.get("price_with_discount") or 0)
            off_card = float(offer.get("price") or 0)
            if off_pix > 0:
                pix_price = off_pix
            if off_card > 0:
                card_price = off_card

        price = pix_price if pix_price > 0 else card_price
        if price <= 0:
            continue

        pid = entry.get("id")
        slug = attrs.get("product_link") or ""
        prod_url = f"https://www.kabum.com.br/produto/{pid}/{slug}" if pid else "https://www.kabum.com.br"

        photos = attrs.get("photos") or {}
        img = ""
        for size_key in ("m", "g", "p"):
            arr = photos.get(size_key)
            if isinstance(arr, list) and arr:
                img = arr[0]
                break
        if not img and attrs.get("images"):
            img = attrs["images"][0]

        is_mkt = bool(attrs.get("is_marketplace"))
        mkt_info = attrs.get("marketplace") or {}
        seller = mkt_info.get("seller_name") if is_mkt and isinstance(mkt_info, dict) else "KaBuM! Oficial"
        if not seller:
            seller = "KaBuM!"

        badges = []
        if pix_price > 0 and card_price > pix_price:
            badges.append("PIX")
        if attrs.get("has_free_shipping"):
            badges.append("Frete Grátis")
        if attrs.get("is_openbox"):
            badges.append("OpenBox")
        if not is_mkt:
            badges.append("Vendido por KaBuM!")

        out.append(
            {
                "id": f"kabum:{pid}",
                "title": title,
                "price": round(price, 2),
                "card_price": round(card_price, 2) if card_price > 0 else round(price, 2),
                "old_price": round(old_price, 2) if old_price > price else 0.0,
                "source": "KaBuM!",
                "source_id": "kabum",
                "merchant": seller,
                "category": attrs.get("menu") or "",
                "url": prod_url,
                "image": img,
                "badges": badges,
                "condition": "openbox" if attrs.get("is_openbox") else "novo",
            }
        )
    return out


# ==================== 2. GUERRA DIGITAL (Structured JSON in data-variants) ====================
def search_guerradigital(query: str) -> List[Dict[str, Any]]:
    url = f"https://www.guerradigital.com.br/produtos?q={quote_plus(query)}"
    html_text = _http_get(url, timeout=10)
    out: List[Dict[str, Any]] = []

    blocks = html_text.split('data-component="product-list-item"')
    for seg in blocks[1:32]:
        chunk = seg[:9000]
        m_var = re.search(r'data-variants="([^"]+)"', chunk)
        if not m_var:
            continue
        try:
            variants = json.loads(html.unescape(m_var.group(1)))
        except Exception:
            continue
        if not variants or not isinstance(variants, list):
            continue
        v = variants[0]
        if not v.get("available", True):
            continue

        card_price = float(v.get("price_number") or 0)
        pix_price = parse_brl_price(v.get("price_with_payment_discount_short") or "")
        promo_price = float(v.get("promotional_price_number") or 0)
        compare_price = float(v.get("compare_at_price_number") or 0)

        # Choose the lowest valid cash/PIX price
        candidates = [p for p in (pix_price, promo_price, card_price) if p > 0]
        if not candidates:
            continue
        price = min(candidates)

        # Title & direct URL
        m_link = re.search(
            r'<a[^>]+href="(https://www\.guerradigital\.com\.br/produtos/[^"]+)"[^>]+title="([^"]+)"',
            chunk,
        )
        if not m_link:
            continue
        prod_url = html.unescape(m_link.group(1)).split("?")[0]
        title = html.unescape(m_link.group(2)).strip()
        if not title:
            continue

        img = v.get("image_url") or ""
        if img.startswith("//"):
            img = "https:" + img

        badges = ["Em estoque"]
        if pix_price > 0 and card_price > pix_price:
            badges.insert(0, "PIX")

        out.append(
            {
                "id": f"guerradigital:{v.get('product_id')}",
                "title": title,
                "price": round(price, 2),
                "card_price": round(card_price, 2) if card_price > 0 else round(price, 2),
                "old_price": round(compare_price, 2) if compare_price > price else 0.0,
                "source": "Guerra Digital",
                "source_id": "guerradigital",
                "merchant": "Guerra Digital",
                "category": "Hardware",
                "url": prod_url,
                "image": img,
                "badges": badges,
                "condition": "novo",
            }
        )
    return out


# ==================== 3. CIAPC (Structured data-ga4-* attributes) ====================
def search_ciapc(query: str) -> List[Dict[str, Any]]:
    url = f"https://www.ciapc.com.br/loja/busca.php?palavra_busca={quote_plus(query)}"
    html_text = _http_get(url, timeout=10)
    out: List[Dict[str, Any]] = []

    blocks = html_text.split('data-ga4-id="')
    for seg in blocks[1:32]:
        chunk = seg[:3500]
        m_id = re.match(r'(\d+)"', chunk)
        m_name = re.search(r'data-ga4-name="([^"]+)"', chunk)
        m_price = re.search(r'data-ga4-price="([\d.]+)"', chunk)
        if not (m_name and m_price):
            continue

        pid = m_id.group(1) if m_id else str(abs(hash(m_name.group(1))) % 10**9)
        title = html.unescape(m_name.group(1)).strip()
        try:
            card_price = float(m_price.group(1))
        except ValueError:
            continue
        if card_price <= 0:
            continue

        # Skip unavailable products if explicitly flagged
        if "indispon" in chunk.lower() and "avise-me" in chunk.lower():
            continue

        # Try to read PIX cash price inside card if lower than card_price
        pix_price = 0.0
        m_pix = re.search(r'pix[^R]{0,40}R\$\s*([\d.,]+)|R\$\s*([\d.,]+)\s*(?:no\s*pix|à\s*vista)', chunk, re.I)
        if m_pix:
            pix_price = parse_brl_price(m_pix.group(1) or m_pix.group(2) or "")
        price = pix_price if (0 < pix_price < card_price) else card_price

        m_cat = re.search(r'data-ga4-category="([^"]*)"', chunk)
        cat = html.unescape(m_cat.group(1)) if m_cat else ""

        m_url = re.search(r'<a[^>]+href="(https://www\.ciapc\.com\.br/[^"]+)"', chunk)
        if not m_url:
            continue
        prod_url = html.unescape(m_url.group(1))

        m_img = re.search(r'data-src="(https://[^"]+)"', chunk)
        img = html.unescape(m_img.group(1)) if m_img else ""

        badges = ["PIX"] if (0 < pix_price < card_price) else []
        out.append(
            {
                "id": f"ciapc:{pid}",
                "title": title,
                "price": round(price, 2),
                "card_price": round(card_price, 2),
                "old_price": 0.0,
                "source": "CiaPC",
                "source_id": "ciapc",
                "merchant": "CiaPC Hardware",
                "category": cat,
                "url": prod_url,
                "image": img,
                "badges": badges,
                "condition": "novo",
            }
        )
    return out


# ==================== 4–7. VTEX JSON STORES (WAZ, Ibyte, Fujioka, Carrefour) ====================
def _search_vtex(
    base_url: str,
    source_name: str,
    source_id: str,
    merchant_default: str,
    query: str,
    limit: int = 24,
) -> List[Dict[str, Any]]:
    url = (
        f"{base_url}/api/catalog_system/pub/products/search/"
        f"{quote(query)}?_from=0&_to={max(1, limit - 1)}"
    )
    txt = _http_get(url, timeout=10, extra_headers={"Accept": "application/json"})
    if not txt.lstrip().startswith("["):
        return []
    data = json.loads(txt)
    out: List[Dict[str, Any]] = []

    for prod in data:
        title = (prod.get("productName") or "").strip()
        if not title:
            continue
        link = prod.get("link") or ""
        items = prod.get("items") or []
        if not items:
            continue

        # Pick best available seller
        best_offer = None
        best_seller_name = merchant_default
        best_img = ""
        for it in items:
            if not best_img and it.get("images"):
                best_img = it["images"][0].get("imageUrl", "")
            for s in it.get("sellers") or []:
                off = s.get("commertialOffer") or {}
                qty = int(off.get("AvailableQuantity") or 0)
                p = float(off.get("Price") or 0)
                if qty > 0 and p > 0:
                    if best_offer is None or p < float(best_offer.get("Price") or 1e9):
                        best_offer = off
                        sname = (s.get("sellerName") or "").strip()
                        best_seller_name = sname if sname and sname != "1" else merchant_default

        if not best_offer:
            continue
        price = float(best_offer.get("Price") or 0)
        list_price = float(best_offer.get("ListPrice") or 0)
        if price <= 0:
            continue

        cats = prod.get("categories") or []
        cat_str = cats[0] if cats else ""

        out.append(
            {
                "id": f"{source_id}:{prod.get('productId')}",
                "title": title,
                "price": round(price, 2),
                "card_price": round(price, 2),
                "old_price": round(list_price, 2) if list_price > price else 0.0,
                "source": source_name,
                "source_id": source_id,
                "merchant": best_seller_name,
                "category": cat_str,
                "url": link,
                "image": best_img,
                "badges": ["Em estoque"],
                "condition": "novo",
            }
        )
    return out


def search_waz(query: str) -> List[Dict[str, Any]]:
    return _search_vtex("https://www.waz.com.br", "WAZ", "waz", "WAZ Hardware", query, limit=24)


def search_ibyte(query: str) -> List[Dict[str, Any]]:
    return _search_vtex("https://www.ibyte.com.br", "Ibyte", "ibyte", "Ibyte", query, limit=24)


def search_fujioka(query: str) -> List[Dict[str, Any]]:
    return _search_vtex("https://www.fujioka.com.br", "Fujioka", "fujioka", "Fujioka", query, limit=20)


def search_carrefour(query: str) -> List[Dict[str, Any]]:
    return _search_vtex("https://www.carrefour.com.br", "Carrefour", "carrefour", "Carrefour", query, limit=24)


# ==================== 8–9. BUSCAPÉ & ZOOM (Multi-Store Aggregators) ====================
def _parse_mosaico_cards(html_text: str, base_url: str, source_name: str, source_id: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    parts = html_text.split('data-testid="product-card"')
    for chunk in parts[1:35]:
        seg = chunk[:4500]

        m_href = re.search(r'href="([^"]+)"', seg)
        if not m_href:
            continue
        href = html.unescape(m_href.group(1))
        if href.startswith("/"):
            full_url = base_url + href
        elif href.startswith("http"):
            full_url = href
        else:
            continue

        m_name = re.search(r'data-testid="product-card::name"[^>]*>(.*?)</h', seg, re.S)
        if not m_name:
            continue
        title = html.unescape(re.sub(r"<[^>]+>", "", m_name.group(1))).strip()
        if not title:
            continue

        m_price = re.search(r'data-testid="product-card::price"[^>]*>.*?<strong>(.*?)</strong>', seg, re.S)
        if not m_price:
            m_price = re.search(r'data-testid="product-card::price"[^>]*>(.*?)</div>', seg, re.S)
        if not m_price:
            continue
        price = parse_brl_price(re.sub(r"<[^>]+>", " ", m_price.group(1)))
        if price <= 0:
            continue

        merchant = source_name
        m_merch = re.search(r'BestOfferMerchant[^>]*>.*?<span>(.*?)</span>', seg, re.S)
        if not m_merch:
            m_merch = re.search(r'aria-label="Menor preço"[^>]*>.*?<span>(.*?)</span>', seg, re.S)
        if m_merch:
            merchant = html.unescape(re.sub(r"<[^>]+>", "", m_merch.group(1))).strip()
            merchant = re.sub(r"^Via\s+", "", merchant, flags=re.I).strip()

        badges = []
        m_cnt = re.search(r'data-area="store-count"[^>]*>.*?<span>(.*?)</span>', seg, re.S)
        if m_cnt:
            cnt_txt = html.unescape(re.sub(r"<[^>]+>", "", m_cnt.group(1))).strip()
            if cnt_txt:
                badges.append(cnt_txt)

        img = ""
        m_img = re.search(r'<img[^>]+src="(https://[^"]+)"', seg)
        if m_img:
            img = html.unescape(m_img.group(1))

        out.append(
            {
                "id": f"{source_id}:{abs(hash(full_url)) % 10**10}",
                "title": title,
                "price": round(price, 2),
                "card_price": round(price, 2),
                "old_price": 0.0,
                "source": source_name,
                "source_id": source_id,
                "merchant": merchant,
                "category": "",
                "url": full_url,
                "image": img,
                "badges": badges,
                "condition": "novo",
            }
        )
    return out


def search_buscape(query: str) -> List[Dict[str, Any]]:
    url = f"https://www.buscape.com.br/search?q={quote_plus(query)}"
    html_text = _http_get(url, timeout=10)
    return _parse_mosaico_cards(html_text, "https://www.buscape.com.br", "Buscapé", "buscape")


def search_zoom(query: str) -> List[Dict[str, Any]]:
    url = f"https://www.zoom.com.br/search?q={quote_plus(query)}"
    html_text = _http_get(url, timeout=10)
    return _parse_mosaico_cards(html_text, "https://www.zoom.com.br", "Zoom", "zoom")


# ==================== 10. GATRY PROMOS (Community Flash Deals) ====================
def fetch_gatry_feed(max_pages: int = 3) -> List[Dict[str, Any]]:
    cache_key = f"gatry_feed:{max_pages}"
    now = time.time()
    cached = _CACHE.get(cache_key)
    if cached and (now - cached[0]) < CACHE_TTL_SECONDS:
        return cached[1]

    out: List[Dict[str, Any]] = []
    seen_urls = set()
    for page in range(1, max_pages + 1):
        url = "https://gatry.com/promocoes" if page == 1 else f"https://gatry.com/promocoes?pagina={page}"
        try:
            html_text = _http_get(url, timeout=8)
        except Exception:
            break
        pattern = re.compile(
            r'<li>\s*<a[^>]+href="(/promocoes/[^"]+)"[^>]*>(.*?)</a>\s*[—\-–]\s*R\$\s*([\d.,]+)\s*[·•]\s*([^<]+)</li>',
            re.S,
        )
        for m in pattern.finditer(html_text):
            rel_url, raw_title, raw_price, raw_store = m.groups()
            full_url = "https://gatry.com" + html.unescape(rel_url)
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)
            title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
            price = parse_brl_price(raw_price)
            store = html.unescape(raw_store).strip()
            if not title or price <= 0:
                continue
            out.append(
                {
                    "id": f"gatry:{abs(hash(full_url)) % 10**10}",
                    "title": title,
                    "price": round(price, 2),
                    "card_price": round(price, 2),
                    "old_price": 0.0,
                    "source": "Gatry Promos",
                    "source_id": "gatry",
                    "merchant": store,
                    "category": "Promoção Comunidade",
                    "url": full_url,
                    "image": "",
                    "badges": ["Promoção", store],
                    "condition": "novo",
                }
            )
    _CACHE[cache_key] = (now, out)
    return out


def search_gatry(query: str) -> List[Dict[str, Any]]:
    feed = fetch_gatry_feed(max_pages=2)
    q_tokens = [t for t in normalize_text(query).split() if len(t) >= 2]
    if not q_tokens:
        return feed
    matched = []
    for item in feed:
        t_norm = normalize_text(item["title"])
        if any(tok in t_norm for tok in q_tokens):
            matched.append(item)
    return matched


HARDWARE_FEED_KEYWORDS = [
    "rtx", "gtx", "rx ", "radeon", "geforce", "placa de video", "placa-mae", "placa mae",
    "ryzen", "core i3", "core i5", "core i7", "core i9", "processador",
    "ssd", "nvme", "memoria ram", "ddr4", "ddr5", "fonte ", "gabinete",
    "water cooler", "air cooler", "monitor", "teclado mecanico", "mouse gamer",
    "b450", "b550", "b650", "a520", "h610", "b760", "z790", "x570", "x670",
    "kingston", "corsair", "asus", "msi", "gigabyte", "asrock", "galax", "xfx", "sapphire",
    "logitech", "hyperx", "cooler master", "deepcool", "pichau", "kabum", "terabyte",
]


def get_hardware_promos_feed(only_hardware: bool = True) -> List[Dict[str, Any]]:
    feed = fetch_gatry_feed(max_pages=4)
    if not only_hardware:
        return feed
    hw_items = []
    for it in feed:
        t_norm = normalize_text(it["title"])
        if any(kw in t_norm for kw in HARDWARE_FEED_KEYWORDS):
            hw_items.append(it)
    return hw_items


ALL_SOURCE_IDS = [
    "kabum",
    "guerradigital",
    "ciapc",
    "waz",
    "ibyte",
    "fujioka",
    "carrefour",
    "buscape",
    "zoom",
    "gatry",
]

COLLECTORS = {
    "kabum": ("KaBuM!", search_kabum),
    "guerradigital": ("Guerra Digital", search_guerradigital),
    "ciapc": ("CiaPC", search_ciapc),
    "waz": ("WAZ Hardware", search_waz),
    "ibyte": ("Ibyte", search_ibyte),
    "fujioka": ("Fujioka", search_fujioka),
    "carrefour": ("Carrefour", search_carrefour),
    "buscape": ("Buscapé (Multi-Lojas)", search_buscape),
    "zoom": ("Zoom (Multi-Lojas)", search_zoom),
    "gatry": ("Gatry Promos", search_gatry),
}


def search_all_sources(
    query: str,
    sources: Optional[List[str]] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    selected = [s for s in (sources or ALL_SOURCE_IDS) if s in COLLECTORS]
    if not selected:
        selected = list(ALL_SOURCE_IDS)

    cache_key = f"search:{normalize_text(query)}:{','.join(sorted(selected))}"
    now = time.time()
    if use_cache:
        cached = _CACHE.get(cache_key)
        if cached and (now - cached[0]) < CACHE_TTL_SECONDS:
            return cached[1]

    all_items: List[Dict[str, Any]] = []
    source_status: Dict[str, Dict[str, Any]] = {}

    def _run_one(src_id: str) -> Tuple[str, List[Dict[str, Any]], float, str]:
        t0 = time.time()
        _, fn = COLLECTORS[src_id]
        try:
            res = fn(query)
            return src_id, res, round(time.time() - t0, 2), "ok"
        except urllib.error.HTTPError as e:
            return src_id, [], round(time.time() - t0, 2), f"HTTP {e.code}"
        except Exception as e:
            return src_id, [], round(time.time() - t0, 2), str(e)[:80]

    with ThreadPoolExecutor(max_workers=min(8, len(selected))) as pool:
        futs = [pool.submit(_run_one, s) for s in selected]
        for fut in as_completed(futs):
            src_id, items, elapsed, status = fut.result()
            all_items.extend(items)
            source_status[src_id] = {
                "name": COLLECTORS[src_id][0],
                "count": len(items),
                "elapsed_s": elapsed,
                "status": status,
            }

    result = {
        "items": all_items,
        "source_status": source_status,
        "fetched_at": int(time.time()),
    }
    _CACHE[cache_key] = (now, result)
    return result
