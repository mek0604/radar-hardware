import datetime
import gzip
import html
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple

from filters import normalize_text

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

STORE_PATTERNS: List[Tuple[str, str]] = [
    ("Mercado Livre", r"mercadolivre|mercadolibre|\bmeli\b|\b(?:no|do|pro|pelo)\s+ml\b|mercadolivre\.com"),
    ("Shopee", r"shopee|shope\.ee"),
    ("Amazon", r"\bamazon\b|amzn\.to"),
    ("AliExpress", r"aliexpress|s\.click\.aliexpress|\bali\s+express\b"),
    ("KaBuM!", r"\bkabum\b|\bkbm\b"),
    ("Pichau", r"\bpichau\b"),
    ("Terabyte", r"\bterabyte(?:shop)?\b"),
    ("Magazine Luiza", r"\bmagalu\b|magazineluiza|magazine\s+luiza"),
    ("ChipArt", r"\bchipart\b"),
]

MY_PRIORITY_STORES = {
    "Mercado Livre", "Shopee", "Amazon", "AliExpress",
    "KaBuM!", "Pichau", "Terabyte", "Magazine Luiza", "ChipArt",
}

HARDWARE_KEYWORDS = [
    "rtx", "gtx", "rx ", "radeon", "geforce", "placa de video", "placa mae", "placa-mae",
    "ryzen", "core i3", "core i5", "core i7", "core i9", "processador", "xeon",
    "ssd", "nvme", "memoria ram", "ddr4", "ddr5", "fonte ", "gabinete",
    "water cooler", "watercooler", "air cooler", "monitor", "teclado", "mouse",
    "headset", "b450", "b550", "b650", "a520", "h610", "b760", "z790", "x570",
    "pc gamer", "notebook", "hardware", "kingston", "corsair", "asus", "msi",
    "gigabyte", "asrock", "galax", "xfx", "sapphire", "logitech", "hyperx",
    "cooler master", "deepcool", "pichau", "kabum", "terabyte", "chipart",
]

COUPON_TRIGGER_WORDS = [
    "cupom", "cupons", "codigo", "resgate", "resgatar", "desconto",
    "% off", "off no", "off na", "off em", "off acima", "sem minimo", "ativo",
]

EXPIRED_WORDS = [
    "esgotado", "esgotou", "encerrado", "encerrou", "acabou",
    "expirado", "expirou", "finalizado", "finalizou", "inativo",
]

# Common false-positive uppercase words to ignore as coupon codes
CODE_BLACKLIST = {
    "OFF", "PIX", "BRL", "USD", "APP", "VIP", "TOP", "NEW", "HOT", "PRO", "MAX",
    "USB", "LED", "RGB", "RGB", "SSD", "HDD", "RAM", "GPU", "CPU", "ATX", "PSU",
    "DDR4", "DDR5", "NVME", "SATA", "HDMI", "WIFI", "FULL", "LINK", "AQUI", "HOJE",
    "MELI", "SHOP", "FREE", "FRETE", "GRATIS", "NOVO", "USADO", "CUPOM", "CODIGO",
    "ESGOTADO", "ATIVO", "RESGATE", "AMAZON", "SHOPEE", "KABUM", "PICHAU", "BRASIL",
    "PRIME", "PROMO", "OFERTA", "TESTEM", "CORRE", "ALERTA", "TURBO", "GAMER",
    "PRETO", "BRANCO", "CINZA", "AZUL", "VERDE", "MINI", "PLUS", "LITE", "ULTRA",
    "INTEL", "RYZEN", "NVIDIA", "GEFORCE", "RADEON", "ASUS", "ASROCK", "GALAX",
}


def clean_channel_username(raw: str) -> str:
    s = (raw or "").strip()
    s = re.sub(r"^https?://(www\.)?(t\.me|telegram\.me)/(s/)?", "", s, flags=re.I)
    s = s.lstrip("@").split("/")[0].split("?")[0].strip()
    s = re.sub(r"[^a-zA-Z0-9_]", "", s)
    return s


def _fetch_channel_html(username: str, timeout: int = 8) -> str:
    url = f"https://t.me/s/{username}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9",
            "Accept-Encoding": "gzip",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if (resp.headers.get("Content-Encoding") or "").lower() == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", errors="ignore")


def detect_store(text_norm: str, urls: List[str]) -> str:
    combined = text_norm + " " + " ".join(u.lower() for u in urls)
    for store_name, pattern in STORE_PATTERNS:
        if re.search(pattern, combined, re.I):
            return store_name
    return "Outras"


def extract_coupon_codes(msg_html: str, plain_text: str) -> List[str]:
    found: List[str] = []

    def _add(raw_code: str) -> None:
        c = re.sub(r"[^A-Za-z0-9_\-]", "", raw_code.strip()).upper()
        if len(c) < 3 or len(c) > 26:
            return
        if c in CODE_BLACKLIST:
            return
        if c.isdigit() and len(c) <= 4:
            return
        if c not in found:
            found.append(c)

    # 1. Explicit <code>...</code> tags (Telegram's tap-to-copy coupon format!)
    for m in re.finditer(r"<code[^>]*>(.*?)</code>", msg_html, re.S | re.I):
        inner = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
        if " " not in inner:
            _add(inner)

    # 2. Patterns like "Cupom: XXXX", "Código: XXXX", "🎟️ XXXX", "🏷️ XXXX"
    for m in re.finditer(
        r"(?:cupom|c[oó]digo|code|use\s+o\s+cupom|🏷️?|🎟️?)\s*[:\-–>]?\s*([A-Z0-9][A-Z0-9_\-]{2,24})\b",
        plain_text,
        re.I,
    ):
        cand = m.group(1)
        # Require uppercase or digits to avoid matching regular Portuguese words like "ativo" or "acima"
        if cand == cand.upper() and (any(ch.isdigit() for ch in cand) or len(cand) >= 5):
            _add(cand)

    return found[:4]


def extract_post_price(plain_text: str) -> float:
    """
    Extracts the real product/promo price in BRL from a Telegram promo post,
    ignoring installment prices (e.g. '10x de R$ 65') and coupon minimum spend ('acima de R$ 500').
    """
    if not plain_text:
        return 0.0
    # Strip installment phrases & coupon min-spend phrases so they don't fool price extraction
    cleaned = re.sub(r"\d+\s*x\s*(?:de\s*)?R\$\s*[\d.,]+", " ", plain_text, flags=re.I)
    cleaned = re.sub(
        r"(?:acima|a partir|m[ií]nimo|compras?|pedidos?)\s*(?:de\s*)?R\$\s*[\d.,]+",
        " ",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(r"R\$\s*[\d.,]+\s*(?:off|de desconto)", " ", cleaned, flags=re.I)

    # Prefer explicit price lines with emoji/label (💵, 💰, 🔥, "Por R$", "Apenas R$")
    candidates: List[float] = []
    for m in re.finditer(r"R\$\s*([\d.]+(?:,\d{2})?)", cleaned):
        raw = m.group(1).replace(".", "").replace(",", ".")
        try:
            val = float(raw)
            if val >= 20.0:
                candidates.append(val)
        except ValueError:
            pass
    if not candidates:
        return 0.0
    # Usually the promo price is the lowest valid non-installment price (when "De R$ X Por R$ Y")
    return round(min(candidates), 2)


def extract_discount_badge(plain_text: str) -> str:
    # Prefer percentage OFF (e.g. "25% OFF", "20% de desconto")
    m_pct = re.search(r"(\d{1,2}\s*%\s*(?:OFF|de desconto)?)", plain_text, re.I)
    if m_pct:
        val = re.sub(r"\s+", " ", m_pct.group(1)).upper().strip()
        if "OFF" not in val and "DESCONTO" not in val:
            val += " OFF"
        return val.replace("DE DESCONTO", "OFF")

    # Or fixed BRL discount (e.g. "R$ 50 OFF", "R$ 100 de desconto")
    m_brl = re.search(r"(R\$\s*[\d.,]+\s*(?:OFF|de desconto))", plain_text, re.I)
    if m_brl:
        return re.sub(r"\s+", " ", m_brl.group(1)).strip()

    # Or plain price if hardware offer
    m_p = re.search(r"(R\$\s*[\d.,]+)", plain_text)
    if m_p:
        return re.sub(r"\s+", " ", m_p.group(1)).strip()

    return ""


def parse_iso_timestamp(iso_str: str) -> int:
    if not iso_str:
        return int(time.time())
    try:
        dt = datetime.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return int(dt.timestamp())
    except Exception:
        return int(time.time())


def fetch_channel_posts(username: str, limit: int = 20) -> Dict[str, Any]:
    uname = clean_channel_username(username)
    if not uname:
        return {"ok": False, "error": "Username inválido", "title": "", "posts": []}

    html_text = _fetch_channel_html(uname, timeout=9)

    # Channel display title
    m_title = re.search(r'tgme_channel_info_header_title"[^>]*>.*?<span[^>]*>(.*?)</span>', html_text, re.S)
    if not m_title:
        m_title = re.search(r'<meta\s+property="og:title"\s+content="([^"]+)"', html_text)
    ch_title = html.unescape(re.sub(r"<[^>]+>", "", m_title.group(1))).strip() if m_title else f"@{uname}"

    # Split per message bubble
    blocks = html_text.split('data-post="')
    if len(blocks) <= 1:
        return {
            "ok": False,
            "error": "Canal sem prévia pública (pode ser privado ou @username incorreto).",
            "title": ch_title,
            "posts": [],
        }

    posts: List[Dict[str, Any]] = []
    for seg in blocks[1:]:
        m_post = re.match(r'([^/"]+)/(\d+)"', seg)
        if not m_post:
            continue
        post_ch, msg_id_str = m_post.groups()
        msg_id = int(msg_id_str)

        # Extract message text block
        m_txt = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', seg, re.S)
        if not m_txt:
            continue
        msg_html = m_txt.group(1)

        # Extract links inside message (excluding t.me self-links)
        raw_links = re.findall(r'href="(https?://[^"]+)"', msg_html)
        action_links = [
            html.unescape(u)
            for u in raw_links
            if not re.search(r"https?://(t\.me|telegram\.me)/", u, re.I)
        ]

        # Clean plain text preserving line breaks
        txt_br = re.sub(r"<br\s*/?>", "\n", msg_html, flags=re.I)
        plain = html.unescape(re.sub(r"<[^>]+>", "", txt_br))
        plain = re.sub(r"\n{3,}", "\n\n", plain).strip()
        if len(plain) < 6:
            continue

        # Timestamp
        m_time = re.search(r'<time[^>]+datetime="([^"]+)"', seg)
        posted_at = parse_iso_timestamp(m_time.group(1)) if m_time else int(time.time())

        t_norm = normalize_text(plain)
        codes = extract_coupon_codes(msg_html, plain)
        store = detect_store(t_norm, action_links)
        discount = extract_discount_badge(plain)
        price = extract_post_price(plain)
        is_expired = any(w in t_norm for w in EXPIRED_WORDS)
        is_hardware = any(w in t_norm for w in HARDWARE_KEYWORDS)
        is_coupon = bool(codes) or any(w in t_norm for w in COUPON_TRIGGER_WORDS)

        posts.append(
            {
                "channel": uname,
                "channel_title": ch_title,
                "msg_id": msg_id,
                "post_url": f"https://t.me/{post_ch}/{msg_id}",
                "text": plain[:700],
                "codes": codes,
                "store": store,
                "discount": discount,
                "price": price,
                "is_coupon": is_coupon,
                "is_hardware": is_hardware,
                "is_expired": is_expired,
                "action_url": action_links[0] if action_links else f"https://t.me/{post_ch}/{msg_id}",
                "posted_at": posted_at,
            }
        )

    posts.sort(key=lambda x: x["posted_at"], reverse=True)
    return {
        "ok": True,
        "username": uname,
        "title": ch_title,
        "posts": posts[:limit],
    }


def fetch_multiple_channels(usernames: List[str]) -> Dict[str, Any]:
    results: Dict[str, Any] = {}
    all_posts: List[Dict[str, Any]] = []
    if not usernames:
        return {"posts": [], "channel_status": {}}

    with ThreadPoolExecutor(max_workers=min(6, len(usernames))) as pool:
        futs = {pool.submit(fetch_channel_posts, u): u for u in usernames}
        for fut in as_completed(futs):
            u = futs[fut]
            try:
                res = fut.result()
                results[u] = {
                    "ok": res["ok"],
                    "title": res.get("title", f"@{u}"),
                    "count": len(res.get("posts") or []),
                    "error": res.get("error", ""),
                }
                if res["ok"]:
                    all_posts.extend(res["posts"])
            except Exception as e:
                results[u] = {"ok": False, "title": f"@{u}", "count": 0, "error": str(e)[:80]}

    all_posts.sort(key=lambda x: x["posted_at"], reverse=True)
    return {"posts": all_posts, "channel_status": results}
