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

# Simple in-memory TTL cache to keep searches instant and respectful
_CACHE: Dict[str, Tuple[float, Any]] = {}
CACHE_TTL_SECONDS = 180


def _http_get(url: str, timeout: int = 10, extra_headers: Optional[Dict[str, str]] = None) -> str:
    hdrs = dict(DEFAULT_HEADERS)
    if extra_headers:
        hdrs.update(extra_headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        enc = (resp.headers.get("Content-Encoding") or "").lower()
        if enc == "gzip" or (len(raw) >= 2 and raw[:2] == b"\x1f\x8b"):
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", errors="ignore")


def search_kabum(query: str, limit: int = 36) -> List[Dict[str, Any]]:
    """
    Uses KaBuM!'s public catalog v2 JSON API (relevance-ranked to avoid cheap adapters drowning real parts).
    Returns PIX price (price_with_discount) as primary price and regular price as card_price.
    """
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

        # Check active offer override if present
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


def _parse_mosaico_cards(html_text: str, base_url: str, source_name: str, source_id: str) -> List[Dict[str, Any]]:
    """
    Shared clean parser for Buscapé and Zoom product cards (multi-store BR price aggregators).
    """
    out: List[Dict[str, Any]] = []
    # Split cleanly on product-card markers
    parts = html_text.split('data-testid="product-card"')
    for chunk in parts[1:35]:
        seg = chunk[:4500]

        # URL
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

        # Title
        m_name = re.search(r'data-testid="product-card::name"[^>]*>(.*?)</h', seg, re.S)
        if not m_name:
            continue
        title = html.unescape(re.sub(r"<[^>]+>", "", m_name.group(1))).strip()
        if not title:
            continue

        # Price
        m_price = re.search(r'data-testid="product-card::price"[^>]*>.*?<strong>(.*?)</strong>', seg, re.S)
        if not m_price:
            m_price = re.search(r'data-testid="product-card::price"[^>]*>(.*?)</div>', seg, re.S)
        if not m_price:
            continue
        price = parse_brl_price(re.sub(r"<[^>]+>", " ", m_price.group(1)))
        if price <= 0:
            continue

        # Merchant ("Via Amazon", "Via Mercado Livre", etc.)
        merchant = source_name
        m_merch = re.search(r'BestOfferMerchant[^>]*>.*?<span>(.*?)</span>', seg, re.S)
        if not m_merch:
            m_merch = re.search(r'aria-label="Menor preço"[^>]*>.*?<span>(.*?)</span>', seg, re.S)
        if m_merch:
            merchant = html.unescape(re.sub(r"<[^>]+>", "", m_merch.group(1))).strip()
            merchant = re.sub(r"^Via\s+", "", merchant, flags=re.I).strip()

        # Store count ("3 lojas")
        badges = []
        m_cnt = re.search(r'data-area="store-count"[^>]*>.*?<span>(.*?)</span>', seg, re.S)
        if m_cnt:
            cnt_txt = html.unescape(re.sub(r"<[^>]+>", "", m_cnt.group(1))).strip()
            if cnt_txt:
                badges.append(cnt_txt)

        # Image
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


def search_waz(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    """
    Uses WAZ's official VTEX public catalog search JSON API.
    """
    url = (
        f"https://www.waz.com.br/api/catalog_system/pub/products/search/"
        f"{quote(query)}?_from=0&_to={max(1, limit - 1)}&O=OrderByPriceASC"
    )
    txt = _http_get(url, timeout=10, extra_headers={"Accept": "application/json"})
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
        item0 = items[0]
        sellers = item0.get("sellers") or []
        if not sellers:
            continue
        offer = (sellers[0].get("commertialOffer") or {})
        qty = int(offer.get("AvailableQuantity") or 0)
        price = float(offer.get("Price") or 0)
        list_price = float(offer.get("ListPrice") or 0)
        if qty <= 0 or price <= 0:
            continue

        # WAZ typically gives 15% PIX discount on cash payment; show exact listed price cleanly
        imgs = item0.get("images") or []
        img = imgs[0].get("imageUrl", "") if imgs else ""
        cats = prod.get("categories") or []
        cat_str = cats[0] if cats else ""

        out.append(
            {
                "id": f"waz:{prod.get('productId')}",
                "title": title,
                "price": round(price, 2),
                "card_price": round(price, 2),
                "old_price": round(list_price, 2) if list_price > price else 0.0,
                "source": "WAZ",
                "source_id": "waz",
                "merchant": "WAZ Hardware",
                "category": cat_str,
                "url": link,
                "image": img,
                "badges": ["Em estoque"],
                "condition": "novo",
            }
        )
    return out


def fetch_gatry_feed(max_pages: int = 2) -> List[Dict[str, Any]]:
    """
    Fetches live community-curated deals from Gatry (Mercado Livre, Amazon, KaBuM, Pichau, Terabyte, Shopee).
    Cached for 3 minutes.
    """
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
        # Pattern: <li><a href="/promocoes/...">Title</a> — R$ 460,01 · Amazon</li>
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
                    "badges": ["Promoção Comunidade", store],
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
    """
    Returns live community deals from Gatry, optionally filtered for PC hardware / informática.
    """
    feed = fetch_gatry_feed(max_pages=4)
    if not only_hardware:
        return feed
    hw_items = []
    for it in feed:
        t_norm = normalize_text(it["title"])
        if any(kw in t_norm for kw in HARDWARE_FEED_KEYWORDS):
            hw_items.append(it)
    return hw_items


COLLECTORS = {
    "kabum": ("KaBuM!", search_kabum),
    "buscape": ("Buscapé (Multi-Lojas)", search_buscape),
    "zoom": ("Zoom (Multi-Lojas)", search_zoom),
    "waz": ("WAZ Hardware", search_waz),
    "gatry": ("Gatry Promos", search_gatry),
}


def search_all_sources(
    query: str,
    sources: Optional[List[str]] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """
    Runs all selected collectors concurrently using lightweight threads.
    Returns raw items + per-source status & timing.
    """
    selected = [s for s in (sources or list(COLLECTORS.keys())) if s in COLLECTORS]
    if not selected:
        selected = list(COLLECTORS.keys())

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

    with ThreadPoolExecutor(max_workers=min(5, len(selected))) as pool:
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
