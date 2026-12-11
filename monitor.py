import html
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

import db
from filters import build_quick_links, enrich_and_score_results, normalize_text
from scrapers import search_all_sources


def format_brl(value: float) -> str:
    s = f"{value:,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def send_telegram_message(
    bot_token: str,
    chat_id: str,
    text_html: str,
) -> Tuple[bool, str]:
    bot_token = (bot_token or "").strip()
    chat_id = (chat_id or "").strip()
    if not bot_token or not chat_id:
        return False, "Token do Bot ou Chat ID não configurado."

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = urllib.parse.urlencode(
        {
            "chat_id": chat_id,
            "text": text_html,
            "parse_mode": "HTML",
            "disable_web_page_preview": "false",
        }
    ).encode("utf-8")

    req = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if body.get("ok"):
                return True, "Mensagem enviada com sucesso!"
            return False, str(body.get("description", "Erro desconhecido do Telegram"))
    except urllib.error.HTTPError as e:
        try:
            err_body = e.read().decode("utf-8", errors="ignore")
            err_json = json.loads(err_body)
            return False, f"HTTP {e.code}: {err_json.get('description', err_body[:120])}"
        except Exception:
            return False, f"HTTP {e.code}"
    except Exception as e:
        return False, str(e)


def detect_telegram_chat_id(bot_token: str) -> Tuple[bool, str, str]:
    """
    Helper to auto-discover chat_id from recent /start message sent to the user's bot.
    """
    bot_token = (bot_token or "").strip()
    if not bot_token:
        return False, "", "Informe o Token do Bot primeiro."
    url = f"https://api.telegram.org/bot{bot_token}/getUpdates?limit=10"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        if not data.get("ok"):
            return False, "", str(data.get("description", "Falha ao consultar bot."))
        results = data.get("result") or []
        for upd in reversed(results):
            msg = upd.get("message") or upd.get("channel_post") or {}
            chat = msg.get("chat") or {}
            cid = chat.get("id")
            if cid is not None:
                who = chat.get("first_name") or chat.get("title") or chat.get("username") or ""
                return True, str(cid), f"Chat encontrado: {who} ({cid})"
        return (
            False,
            "",
            "Nenhuma mensagem encontrada ainda. Abra seu bot no Telegram, clique em Iniciar (/start) e tente de novo.",
        )
    except Exception as e:
        return False, "", f"Erro ao consultar Telegram: {e}"


def build_telegram_alert_text(
    watchlist_name: str,
    item: Dict[str, Any],
    alert_type: str,
    max_price: float,
    resale_price: float,
    uf: str = "",
) -> str:
    tag = "📉 QUEDA DE PREÇO" if alert_type == "price_drop" else "🔥 OPORTUNIDADE DE REVENDA"
    title_safe = html.escape(item["title"][:120])
    store_label = item.get("merchant") or item.get("source") or "Loja"
    if item.get("source") and item["source"].lower() not in store_label.lower():
        store_label = f"{store_label} ({item['source']})"

    lines = [
        f"<b>{tag}</b>",
        f"🎯 <b>Radar:</b> {html.escape(watchlist_name)}",
        f"🖥️ <b>Peça:</b> {title_safe}",
        f"💰 <b>Preço:</b> <b>{format_brl(item['price'])}</b>"
        + (f" (teto: {format_brl(max_price)})" if max_price > 0 else ""),
        f"🏪 <b>Loja:</b> {html.escape(store_label)}",
    ]

    ref_resale = resale_price if resale_price > 0 else float(item.get("ref_resale") or 0)
    if ref_resale > item["price"]:
        profit = ref_resale - item["price"]
        margin = (profit / item["price"]) * 100.0
        lines.append(
            f"📈 <b>Revenda est.:</b> {format_brl(ref_resale)} → "
            f"<b>Lucro +{format_brl(profit)} ({margin:.0f}%)</b>"
        )

    lines.append(f"\n🔗 <a href=\"{html.escape(item['url'])}\">Abrir Oferta Agora</a>")
    if item.get("keepa_url"):
        lines.append(f"📊 <a href=\"{html.escape(item['keepa_url'])}\">Ver Histórico no Keepa BR</a>")

    return "\n".join(lines)


def _split_words(raw: str) -> List[str]:
    if not raw:
        return []
    return [w.strip() for w in raw.replace(";", ",").split(",") if w.strip()]


def run_watchlist_check(watchlist_id: int, force_notify_telegram: bool = True) -> Dict[str, Any]:
    wl = db.get_watchlist(watchlist_id)
    if not wl:
        return {"ok": False, "error": "Monitor não encontrado."}

    settings = db.get_all_settings()
    global_excl = _split_words(settings.get("global_exclude_words", ""))
    wl_excl = _split_words(wl.get("exclude_words", ""))
    all_excl = global_excl + wl_excl

    sources = [s.strip() for s in (wl.get("sources") or "").split(",") if s.strip()]
    raw = search_all_sources(wl["query"], sources=sources, use_cache=False)

    # First score WITHOUT max_price cap so we can record accurate market median & lowest price
    market_scored = enrich_and_score_results(
        raw["items"],
        query=wl["query"],
        min_price=float(wl.get("min_price") or 0),
        max_price=0.0,
        resale_price=float(wl.get("resale_price") or 0),
        exclude_words=all_excl,
        only_parts=bool(wl.get("only_parts", 1)),
    )

    items = market_scored["items"]
    stats = market_scored["stats"]
    max_price = float(wl.get("max_price") or 0)
    resale_price = float(wl.get("resale_price") or 0)

    # Record price history
    if items:
        best = items[0]
        db.record_price_history(
            query_norm=normalize_text(wl["query"]),
            lowest_price=stats["lowest_price"],
            median_price=stats["median_price"],
            best_source=best.get("merchant") or best.get("source") or "",
            best_title=best["title"],
            best_url=best["url"],
        )

    # Find items at or below target max_price
    matching_deals = [it for it in items if max_price <= 0 or it["price"] <= max_price]
    new_alerts_created = 0
    telegram_sent_count = 0

    tg_enabled = settings.get("telegram_enabled") == "1" and force_notify_telegram
    tg_token = settings.get("telegram_bot_token", "")
    tg_chat = settings.get("telegram_chat_id", "")

    # Send at most top 3 cheapest new deals per check to avoid spam
    for it in matching_deals[:5]:
        item_key = f"{it.get('source_id')}:{normalize_text(it['title'])[:50]}"
        status = db.check_and_mark_seen(wl["id"], item_key, it["price"])
        if status in ("new", "price_drop"):
            sent_tg = False
            if tg_enabled and tg_token and tg_chat and telegram_sent_count < 3:
                msg = build_telegram_alert_text(
                    watchlist_name=wl["name"],
                    item=it,
                    alert_type=status,
                    max_price=max_price,
                    resale_price=resale_price,
                    uf=wl.get("uf") or settings.get("default_uf", ""),
                )
                ok_tg, _ = send_telegram_message(tg_token, tg_chat, msg)
                if ok_tg:
                    sent_tg = True
                    telegram_sent_count += 1

            db.add_alert(
                {
                    "watchlist_id": wl["id"],
                    "watchlist_name": wl["name"],
                    "title": it["title"],
                    "price": it["price"],
                    "old_price": it.get("old_price", 0),
                    "resale_price": resale_price if resale_price > 0 else it.get("ref_resale", 0),
                    "profit_estimate": it.get("profit_estimate", 0),
                    "margin_pct": it.get("margin_pct", 0),
                    "source": it.get("source", ""),
                    "merchant": it.get("merchant", ""),
                    "url": it["url"],
                    "image": it.get("image", ""),
                    "alert_type": status,
                    "telegram_sent": sent_tg,
                }
            )
            new_alerts_created += 1

    db.update_watchlist(
        wl["id"],
        {
            "last_checked_at": int(time.time()),
            "last_lowest_price": stats["lowest_price"],
            "last_count": len(matching_deals),
        },
    )

    return {
        "ok": True,
        "watchlist_id": wl["id"],
        "total_found": len(items),
        "deals_in_target": len(matching_deals),
        "new_alerts": new_alerts_created,
        "telegram_sent": telegram_sent_count,
        "lowest_price": stats["lowest_price"],
        "median_price": stats["median_price"],
        "top_deals": matching_deals[:5],
    }


class BackgroundMonitor:
    """
    Ultra-lightweight daemon thread that checks due watchlists politely in the background.
    Uses almost 0% CPU while sleeping.
    """

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last_tick_at: int = 0
        self.currently_checking: Optional[str] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="RadarMonitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        # Initial brief pause so server startup is instant
        self._stop.wait(4)
        while not self._stop.is_set():
            self.last_tick_at = int(time.time())
            try:
                settings = db.get_all_settings()
                if settings.get("monitor_paused") != "1":
                    now = int(time.time())
                    watchlists = db.list_watchlists()
                    for wl in watchlists:
                        if self._stop.is_set():
                            break
                        if not wl.get("enabled"):
                            continue
                        interval_sec = max(5, int(wl.get("interval_minutes") or 15)) * 60
                        last_chk = int(wl.get("last_checked_at") or 0)
                        if (now - last_chk) >= interval_sec:
                            self.currently_checking = wl["name"]
                            try:
                                run_watchlist_check(wl["id"])
                            except Exception as e:
                                print(f"[Monitor] Erro ao checar {wl['name']}: {e}")
                            finally:
                                self.currently_checking = None
                            # Small polite pause between different watchlists
                            self._stop.wait(3)
            except Exception as e:
                print(f"[Monitor] Erro no loop: {e}")
            self._stop.wait(20)


monitor_service = BackgroundMonitor()
