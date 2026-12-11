import html
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

import db
from coupons import MY_PRIORITY_STORES, extract_post_price, fetch_multiple_channels
from filters import build_quick_links, enrich_and_score_results, is_rejected_item, normalize_text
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


def send_whatsapp_callmebot(
    phone: str,
    apikey: str,
    text_plain: str,
) -> Tuple[bool, str]:
    """
    Free personal WhatsApp alerts via CallMeBot (zero cost, lightweight HTTP GET).
    Phone format: country code + DDD + number (e.g. 5581999999999).
    """
    clean_phone = "".join(ch for ch in (phone or "") if ch.isdigit())
    clean_key = (apikey or "").strip()
    if not clean_phone or not clean_key:
        return False, "Telefone (com 55+DDD) ou API Key do CallMeBot não configurado."

    qs = urllib.parse.urlencode(
        {
            "phone": clean_phone,
            "text": text_plain[:900],
            "apikey": clean_key,
        }
    )
    url = f"https://api.callmebot.com/whatsapp.php?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": "RadarHardwareBR/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            if resp.status == 200 and ("queued" in body.lower() or "message" in body.lower() or "sent" in body.lower()):
                return True, "Mensagem enviada para o WhatsApp!"
            if "apikey is invalid" in body.lower():
                return False, "API Key do CallMeBot inválida. Verifique a chave recebida no WhatsApp."
            return True, f"Enviado ({body.strip()[:80]})"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code} do CallMeBot"
    except Exception as e:
        return False, str(e)


def notify_user_channels(settings: Dict[str, str], html_msg: str, plain_msg: str) -> Tuple[bool, bool]:
    """
    Dispatches alert to Telegram Bot and/or WhatsApp (CallMeBot) when enabled.
    Returns (telegram_sent, whatsapp_sent).
    """
    tg_ok = False
    wa_ok = False
    if (
        settings.get("telegram_enabled") == "1"
        and settings.get("telegram_bot_token")
        and settings.get("telegram_chat_id")
    ):
        tg_ok, _ = send_telegram_message(
            settings["telegram_bot_token"], settings["telegram_chat_id"], html_msg
        )
    if (
        settings.get("whatsapp_enabled") == "1"
        and settings.get("whatsapp_phone")
        and settings.get("whatsapp_apikey")
    ):
        wa_ok, _ = send_whatsapp_callmebot(
            settings["whatsapp_phone"], settings["whatsapp_apikey"], plain_msg
        )
    return tg_ok, wa_ok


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
    only_parts = bool(wl.get("only_parts", 1))
    raw = search_all_sources(wl["query"], sources=sources, use_cache=False, only_parts=only_parts)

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
            if force_notify_telegram and telegram_sent_count < 3:
                msg = build_telegram_alert_text(
                    watchlist_name=wl["name"],
                    item=it,
                    alert_type=status,
                    max_price=max_price,
                    resale_price=resale_price,
                    uf=wl.get("uf") or settings.get("default_uf", ""),
                )
                plain_msg = (
                    f"🔥 OPORTUNIDADE ({wl['name']})\n"
                    f"{it['title'][:100]}\n"
                    f"Preço: {format_brl(it['price'])} (Teto: {format_brl(max_price)})\n"
                    f"Loja: {it.get('merchant') or it.get('source')}\n"
                    f"{it['url']}"
                )
                ok_tg, ok_wa = notify_user_channels(settings, msg, plain_msg)
                if ok_tg or ok_wa:
                    sent_tg = ok_tg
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

    best_source = ""
    best_title = ""
    best_url = ""
    if items:
        best = items[0]
        src = best.get("source") or ""
        merch = best.get("merchant") or ""
        best_source = f"{src} ({merch})" if (merch and merch.lower() != src.lower()) else (src or merch)
        best_title = best.get("title") or ""
        best_url = best.get("url") or ""

    db.update_watchlist(
        wl["id"],
        {
            "last_checked_at": int(time.time()),
            "last_lowest_price": stats["lowest_price"],
            "last_best_source": best_source,
            "last_best_title": best_title,
            "last_best_url": best_url,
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
        "best_source": best_source,
        "best_title": best_title,
        "best_url": best_url,
        "top_deals": matching_deals[:5],
    }


def _cross_match_post_with_watchlists(
    post: Dict[str, Any],
    watchlists: List[Dict[str, Any]],
    global_excl: List[str],
    settings: Dict[str, str],
    allow_notify: bool,
) -> int:
    """
    Cross-matches a Telegram promo post (Mercado Livre, Shopee, Amazon, Pichau, Terabyte, etc.)
    against all active Watchlists! Returns number of watchlist alerts created.
    """
    if post.get("is_expired"):
        return 0
    price = float(post.get("price") or extract_post_price(post.get("text") or "") or 0)
    if price <= 0:
        return 0

    first_line = (post.get("text") or "").split("\n")[0].strip()
    title_candidate = first_line[:140] if len(first_line) >= 12 else (post.get("text") or "")[:140]
    store = post.get("store") or "Telegram"
    channel = post.get("channel") or ""
    post_url = post.get("action_url") or post.get("post_url") or ""

    alerts_created = 0
    for wl in watchlists:
        if not wl.get("enabled"):
            continue
        max_price = float(wl.get("max_price") or 0)
        min_price = float(wl.get("min_price") or 0)
        resale_price = float(wl.get("resale_price") or 0)
        if max_price > 0 and price > max_price:
            continue
        if min_price > 0 and price < min_price:
            continue

        wl_excl = _split_words(wl.get("exclude_words", ""))
        rej, _ = is_rejected_item(
            {"title": post.get("text") or title_candidate, "price": price, "category": ""},
            query=wl["query"],
            min_price=min_price,
            max_price=max_price,
            exclude_words=global_excl + wl_excl,
            only_parts=bool(wl.get("only_parts", 1)),
        )
        if rej:
            continue

        # Matched! Check deduplication in seen_items
        item_key = f"tg:{channel}:{post['msg_id']}"
        seen_status = db.check_and_mark_seen(wl["id"], item_key, price)
        if seen_status not in ("new", "price_drop"):
            continue

        profit = round(resale_price - price, 2) if resale_price > 0 else 0.0
        margin = round((profit / price) * 100.0, 1) if (resale_price > 0 and price > 0) else 0.0

        # If this Telegram promo beats the watchlist's current lowest price, update the Monitor card too!
        cur_low = float(wl.get("last_lowest_price") or 0)
        if cur_low <= 0 or price < cur_low:
            db.update_watchlist(
                wl["id"],
                {
                    "last_lowest_price": round(price, 2),
                    "last_best_source": f"{store} (via @{channel})",
                    "last_best_title": title_candidate,
                    "last_best_url": post_url,
                },
            )

        sent_tg = False
        if allow_notify:
            codes_str = ", ".join(post.get("codes") or [])
            codes_html = f"\n🎟️ <b>Cupom:</b> <code>{html.escape(codes_str)}</code>" if codes_str else ""
            profit_html = (
                f"\n📈 <b>Revenda est.:</b> {format_brl(resale_price)} → <b>Lucro +{format_brl(profit)} ({margin:.0f}%)</b>"
                if profit > 0
                else ""
            )
            html_msg = (
                f"🔥 <b>PEÇA DO SEU MONITOR EM PROMOÇÃO!</b>\n"
                f"🎯 <b>Monitor:</b> {html.escape(wl['name'])}\n"
                f"🖥️ <b>Oferta:</b> {html.escape(title_candidate)}\n"
                f"💰 <b>Preço:</b> <b>{format_brl(price)}</b> (teto: {format_brl(max_price)})\n"
                f"🏪 <b>Loja:</b> {html.escape(store)} (via @{html.escape(channel)})"
                f"{codes_html}{profit_html}\n\n"
                f"🔗 <a href=\"{html.escape(post_url)}\">Abrir Oferta Agora</a> · "
                f"<a href=\"{html.escape(post.get('post_url') or post_url)}\">Post Original</a>"
            )
            plain_msg = (
                f"🔥 PEÇA DO MONITOR EM PROMO: {wl['name']}\n"
                f"{title_candidate}\n"
                f"Preço: {format_brl(price)} (Teto: {format_brl(max_price)})\n"
                f"Loja: {store} (via @{channel})\n"
                + (f"Cupom: {codes_str}\n" if codes_str else "")
                + f"{post_url}"
            )
            sent_tg, _ = notify_user_channels(settings, html_msg, plain_msg)

        db.add_alert(
            {
                "watchlist_id": wl["id"],
                "watchlist_name": wl["name"],
                "title": title_candidate,
                "price": price,
                "resale_price": resale_price,
                "profit_estimate": profit,
                "margin_pct": margin,
                "source": f"Telegram @{channel}",
                "merchant": store,
                "url": post_url,
                "alert_type": "telegram_match",
                "telegram_sent": sent_tg,
            }
        )
        alerts_created += 1
    return alerts_created


def run_coupons_check(notify_telegram: bool = True) -> Dict[str, Any]:
    """
    Fetches all enabled public Telegram promo channels in parallel, saves new coupons,
    updates expired status on existing ones, cross-matches hardware posts with active
    Watchlists (bringing Mercado Livre, Shopee, Amazon, Pichau & Terabyte deals into
    your Monitor!), and optionally forwards fresh coupons to Telegram/WhatsApp.
    """
    channels = [c for c in db.list_telegram_channels() if c.get("enabled")]
    if not channels:
        return {"ok": True, "checked": 0, "new_posts": 0, "new_coupons": 0, "watchlist_matches": 0, "telegram_sent": 0}

    settings = db.get_all_settings()
    watchlists = [w for w in db.list_watchlists() if w.get("enabled")]
    global_excl = _split_words(settings.get("global_exclude_words", ""))
    existing_before = len(db.list_coupons(limit=1))
    is_initial_seed = existing_before == 0

    usernames = [c["username"] for c in channels]
    res = fetch_multiple_channels(usernames)
    now = int(time.time())

    ch_map = {c["username"]: c for c in channels}
    for u, st in (res.get("channel_status") or {}).items():
        ch = ch_map.get(u)
        if not ch:
            continue
        upd = {
            "last_checked_at": now,
            "last_status": "ok" if st.get("ok") else (st.get("error") or "erro"),
        }
        if st.get("title") and st["title"] != f"@{u}":
            upd["title"] = st["title"]
        db.update_telegram_channel(ch["id"], upd)

    fwd_coupons = (
        notify_telegram
        and not is_initial_seed
        and settings.get("coupons_forward_telegram") == "1"
    )
    only_codes = settings.get("coupons_only_codes_tg") == "1"

    new_posts = 0
    new_coupons = 0
    watchlist_matches = 0
    tg_sent = 0

    for post in res.get("posts") or []:
        is_new, cid = db.upsert_coupon_post(post)
        age_sec = now - int(post.get("posted_at") or now)

        # Cross-match every recent non-expired Telegram post against active Watchlists!
        if watchlists and not post.get("is_expired") and age_sec < 43200:
            allow_push = notify_telegram and not is_initial_seed and age_sec < 2700
            watchlist_matches += _cross_match_post_with_watchlists(
                post, watchlists, global_excl, settings, allow_notify=allow_push
            )

        if not is_new:
            continue
        new_posts += 1
        if post.get("is_coupon") and not post.get("is_expired"):
            new_coupons += 1

        # Forward general coupons to user's Telegram/WhatsApp ONLY if enabled
        should_send = (
            fwd_coupons
            and tg_sent < 4
            and age_sec < 1800
            and not post.get("is_expired")
            and post.get("is_coupon")
            and (post.get("store") in MY_PRIORITY_STORES or post.get("is_hardware"))
            and (not only_codes or bool(post.get("codes")))
        )
        if should_send:
            codes_html = (
                "\n🎟️ <b>Cupom (toque para copiar):</b> "
                + " · ".join(f"<code>{html.escape(c)}</code>" for c in post["codes"])
                if post.get("codes")
                else ""
            )
            disc_html = f" ({html.escape(post['discount'])})" if post.get("discount") else ""
            snippet = html.escape(post["text"][:280])
            msg = (
                f"⚡ <b>CUPOM RELÂMPAGO — {html.escape(post['store'])}{disc_html}</b>"
                f"{codes_html}\n\n"
                f"{snippet}\n\n"
                f"🔗 <a href=\"{html.escape(post['action_url'])}\">Abrir / Resgatar Agora</a> · "
                f"<a href=\"{html.escape(post['post_url'])}\">Post @{html.escape(post['channel'])}</a>"
            )
            plain = (
                f"⚡ CUPOM RELÂMPAGO — {post['store']} {post.get('discount') or ''}\n"
                + (f"Cupom: {', '.join(post['codes'])}\n" if post.get("codes") else "")
                + f"{post['text'][:240]}\n{post['action_url']}"
            )
            ok_tg, ok_wa = notify_user_channels(settings, msg, plain)
            if ok_tg or ok_wa:
                db.mark_coupon_telegram_sent(cid)
                tg_sent += 1

    return {
        "ok": True,
        "checked": len(channels),
        "new_posts": new_posts,
        "new_coupons": new_coupons,
        "watchlist_matches": watchlist_matches,
        "telegram_sent": tg_sent,
        "channel_status": res.get("channel_status") or {},
    }


class BackgroundMonitor:
    """
    Ultra-lightweight daemon thread that checks due watchlists + fast Telegram coupon channels.
    Uses almost 0% CPU while sleeping.
    """

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last_tick_at: int = 0
        self.last_coupons_at: int = 0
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
        self._stop.wait(3)
        while not self._stop.is_set():
            now = int(time.time())
            self.last_tick_at = now
            try:
                settings = db.get_all_settings()

                # 1. Fast Telegram Coupons Radar (default every 45 seconds!)
                if settings.get("coupons_enabled", "1") == "1":
                    c_interval = max(25, int(settings.get("coupons_interval_seconds") or 45))
                    if (now - self.last_coupons_at) >= c_interval:
                        self.last_coupons_at = now
                        try:
                            run_coupons_check(notify_telegram=True)
                        except Exception as e:
                            print(f"[Cupons] Erro ao checar canais: {e}")

                # 2. Hardware Price Watchlists
                if settings.get("monitor_paused") != "1":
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
                            self._stop.wait(2)
            except Exception as e:
                print(f"[Monitor] Erro no loop: {e}")
            self._stop.wait(15)


monitor_service = BackgroundMonitor()
