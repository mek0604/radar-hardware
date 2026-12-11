import json
import mimetypes
import os
import sys
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

import db
from coupons import clean_channel_username, fetch_channel_posts
from filters import build_quick_links, enrich_and_score_results, normalize_text
from monitor import (
    build_telegram_alert_text,
    detect_telegram_chat_id,
    monitor_service,
    notify_user_channels,
    run_coupons_check,
    run_watchlist_check,
    send_telegram_message,
)
from scrapers import COLLECTORS, get_hardware_promos_feed, search_all_sources

BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"
HOST = "127.0.0.1"
PORT = int(os.environ.get("RADAR_PORT", "8765"))


def _split_words(raw: str):
    if not raw:
        return []
    return [w.strip() for w in raw.replace(";", ",").split(",") if w.strip()]


class RadarHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Keep console output clean & lightweight
        if args and str(args[1]).startswith(("4", "5")):
            sys.stderr.write(f"[HTTP] {self.address_string()} - {format % args}\n")

    def _send_cors_headers(self) -> None:
        # Allows the optional local Chrome Extension to talk to 127.0.0.1:8765
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (STATIC_DIR / clean).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return
        ctype, _ = mimetypes.guess_type(str(target))
        content = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/api/health":
            settings = db.get_all_settings()
            self._send_json(
                {
                    "ok": True,
                    "version": "2.0",
                    "monitor_paused": settings.get("monitor_paused") == "1",
                    "currently_checking": monitor_service.currently_checking,
                    "last_tick_at": monitor_service.last_tick_at,
                    "sources": [{"id": k, "name": v[0]} for k, v in COLLECTORS.items()],
                }
            )
            return

        if path == "/api/search":
            q = (qs.get("q", [""])[0] or "").strip()
            if not q:
                self._send_json({"ok": False, "error": "Digite um produto para buscar."}, 400)
                return

            def _f(name: str, default: float = 0.0) -> float:
                try:
                    return float((qs.get(name, [str(default)])[0] or default))
                except ValueError:
                    return default

            min_price = _f("min_price", 0.0)
            max_price = _f("max_price", 0.0)
            resale_price = _f("resale_price", 0.0)
            only_parts = (qs.get("only_parts", ["1"])[0] != "0")
            exact_model = (qs.get("exact_model", ["0"])[0] == "1")
            use_cache = (qs.get("refresh", ["0"])[0] != "1")
            extra_excl = _split_words(qs.get("exclude", [""])[0])
            uf = (qs.get("uf", [""])[0] or "").strip()
            src_param = qs.get("sources", [""])[0]
            sources = [s.strip() for s in src_param.split(",") if s.strip()] if src_param else None

            settings = db.get_all_settings()
            if not uf:
                uf = settings.get("default_uf", "")
            global_excl = _split_words(settings.get("global_exclude_words", ""))

            raw = search_all_sources(q, sources=sources, use_cache=use_cache, only_parts=only_parts)
            scored = enrich_and_score_results(
                raw["items"],
                query=q,
                min_price=min_price,
                max_price=max_price,
                resale_price=resale_price,
                exclude_words=global_excl + extra_excl,
                only_parts=only_parts,
                exact_model=exact_model,
            )

            # Save price snapshot to local history
            if scored["items"]:
                best = scored["items"][0]
                db.record_price_history(
                    query_norm=normalize_text(q),
                    lowest_price=scored["stats"]["lowest_price"],
                    median_price=scored["stats"]["median_price"],
                    best_source=best.get("merchant") or best.get("source") or "",
                    best_title=best["title"],
                    best_url=best["url"],
                )

            history = db.get_price_history(normalize_text(q), limit=30)
            quick_links = build_quick_links(q, min_price=min_price, max_price=max_price, uf=uf)

            self._send_json(
                {
                    "ok": True,
                    "query": q,
                    "items": scored["items"],
                    "stats": scored["stats"],
                    "source_status": raw["source_status"],
                    "quick_links": quick_links,
                    "history": history,
                    "fetched_at": raw["fetched_at"],
                }
            )
            return

        if path == "/api/feed":
            only_hw = qs.get("only_hw", ["1"])[0] != "0"
            items = get_hardware_promos_feed(only_hardware=only_hw)
            self._send_json({"ok": True, "items": items, "count": len(items)})
            return

        if path == "/api/watchlists":
            self._send_json({"ok": True, "watchlists": db.list_watchlists()})
            return

        if path == "/api/alerts":
            limit = int(qs.get("limit", ["80"])[0] or 80)
            alerts = db.list_alerts(limit=limit)
            unread = sum(1 for a in alerts if not a.get("is_read"))
            self._send_json({"ok": True, "alerts": alerts, "unread": unread})
            return

        if path == "/api/history":
            q = (qs.get("q", [""])[0] or "").strip()
            if q:
                self._send_json({"ok": True, "history": db.get_price_history(normalize_text(q), limit=50)})
            else:
                self._send_json({"ok": True, "tracked": db.list_tracked_queries()})
            return

        if path == "/api/saved":
            self._send_json({"ok": True, "deals": db.list_saved_deals()})
            return

        if path == "/api/settings":
            self._send_json({"ok": True, "settings": db.get_all_settings()})
            return

        if path == "/api/backup":
            self._send_json(
                {
                    "ok": True,
                    "exported_at": int(time.time()),
                    "watchlists": db.list_watchlists(),
                    "saved_deals": db.list_saved_deals(),
                    "pc_build_items": db.list_build_items(),
                    "telegram_channels": db.list_telegram_channels(),
                }
            )
            return

        if path == "/api/build":
            self._send_json({"ok": True, "items": db.list_build_items()})
            return

        if path == "/api/coupons":
            limit = int(qs.get("limit", ["120"])[0] or 120)
            coupons_list = db.list_coupons(limit=limit)
            channels = db.list_telegram_channels()
            settings = db.get_all_settings()
            active_coupons = sum(1 for c in coupons_list if c.get("is_coupon") and not c.get("is_expired"))
            self._send_json(
                {
                    "ok": True,
                    "coupons": coupons_list,
                    "active_coupons": active_coupons,
                    "channels": channels,
                    "last_coupons_at": monitor_service.last_coupons_at,
                    "coupons_enabled": settings.get("coupons_enabled", "1") == "1",
                    "coupons_forward_telegram": settings.get("coupons_forward_telegram") == "1",
                    "coupons_only_codes_tg": settings.get("coupons_only_codes_tg") == "1",
                    "coupons_interval_seconds": int(settings.get("coupons_interval_seconds") or 45),
                }
            )
            return

        # Serve frontend static files
        if path == "/" or path == "/index.html":
            self._serve_static("index.html")
            return
        self._serve_static(path)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = self._read_json_body()

        if path == "/api/watchlists":
            if not (body.get("query") or "").strip():
                self._send_json({"ok": False, "error": "Informe o termo de busca."}, 400)
                return
            wid = db.create_watchlist(body)
            self._send_json({"ok": True, "id": wid, "watchlist": db.get_watchlist(wid)}, 201)
            return

        if path == "/api/watchlists/check-all":
            wls = [w for w in db.list_watchlists() if w.get("enabled")]
            checked = 0
            total_new = 0
            for w in wls:
                res = run_watchlist_check(w["id"])
                if res.get("ok"):
                    checked += 1
                    total_new += int(res.get("new_alerts") or 0)
            self._send_json({"ok": True, "checked": checked, "new_alerts": total_new})
            return

        if path.startswith("/api/watchlists/") and path.endswith("/check"):
            try:
                wid = int(path.split("/")[3])
            except Exception:
                self._send_json({"ok": False, "error": "ID inválido"}, 400)
                return
            res = run_watchlist_check(wid)
            self._send_json(res)
            return

        if path == "/api/alerts/read":
            db.mark_alerts_read()
            self._send_json({"ok": True})
            return

        if path == "/api/alerts/clear":
            db.clear_alerts()
            self._send_json({"ok": True})
            return

        if path == "/api/build":
            if not (body.get("title") or "").strip():
                self._send_json({"ok": False, "error": "Informe o nome da peça."}, 400)
                return
            bid = db.add_build_item(body)
            self._send_json({"ok": True, "id": bid, "items": db.list_build_items()}, 201)
            return

        if path == "/api/build/clear":
            db.clear_build_items()
            self._send_json({"ok": True, "items": []})
            return

        if path == "/api/coupons/refresh":
            res = run_coupons_check(notify_telegram=True)
            self._send_json(res)
            return

        if path == "/api/coupons/channels":
            raw_u = body.get("username") or ""
            uname = clean_channel_username(raw_u)
            if not uname:
                self._send_json({"ok": False, "error": "Informe o @username ou link t.me/canal."}, 400)
                return
            probe = fetch_channel_posts(uname, limit=12)
            if not probe.get("ok"):
                self._send_json({"ok": False, "error": probe.get("error", "Canal público não encontrado.")}, 400)
                return
            cid = db.add_telegram_channel(uname, probe.get("title") or f"@{uname}")
            for p in probe.get("posts") or []:
                db.upsert_coupon_post(p)
            db.update_telegram_channel(cid, {"last_checked_at": int(time.time()), "last_status": "ok"})
            self._send_json({"ok": True, "id": cid, "username": uname, "title": probe.get("title"), "imported": len(probe.get("posts") or [])}, 201)
            return

        if path == "/api/saved":
            if not body.get("title") or not body.get("url"):
                self._send_json({"ok": False, "error": "Título e URL são obrigatórios."}, 400)
                return
            did = db.save_deal(body)
            # Optional: forward deal from Chrome Extension directly to Telegram!
            tg_sent = False
            if body.get("send_telegram"):
                settings = db.get_all_settings()
                if settings.get("telegram_bot_token") and settings.get("telegram_chat_id"):
                    msg = build_telegram_alert_text(
                        watchlist_name=f"Garimpo ({body.get('source', 'Extensão')})",
                        item={
                            "title": body["title"],
                            "price": float(body.get("price") or 0),
                            "source": body.get("source", "Extensão"),
                            "merchant": body.get("merchant", ""),
                            "url": body["url"],
                            "ref_resale": float(body.get("resale_price") or 0),
                        },
                        alert_type="opportunity",
                        max_price=0,
                        resale_price=float(body.get("resale_price") or 0),
                    )
                    tg_sent, _ = send_telegram_message(
                        settings["telegram_bot_token"],
                        settings["telegram_chat_id"],
                        msg,
                    )
            self._send_json({"ok": True, "id": did, "telegram_sent": tg_sent})
            return

        if path == "/api/settings":
            db.save_settings(body)
            self._send_json({"ok": True, "settings": db.get_all_settings()})
            return

        if path == "/api/telegram/detect":
            token = body.get("bot_token") or db.get_all_settings().get("telegram_bot_token", "")
            ok, chat_id, msg = detect_telegram_chat_id(token)
            if ok and chat_id:
                db.save_settings({"telegram_bot_token": token, "telegram_chat_id": chat_id})
            self._send_json({"ok": ok, "chat_id": chat_id, "message": msg})
            return

        if path == "/api/telegram/test":
            settings = db.get_all_settings()
            token = body.get("bot_token") or settings.get("telegram_bot_token", "")
            chat_id = body.get("chat_id") or settings.get("telegram_chat_id", "")
            ok, msg = send_telegram_message(
                token,
                chat_id,
                "🚀 <b>Radar Hardware BR conectado!</b>\nSeus alertas de peças de PC e oportunidades de revenda vão chegar aqui automaticamente.",
            )
            self._send_json({"ok": ok, "message": msg})
            return

        if path == "/api/webhook/keepa":
            import html as _html
            settings = db.get_all_settings()
            qs_w = urllib.parse.parse_qs(parsed.query)
            # Supports both PageProbe native JSON ({value1: url, value2: name, value3: text}) and generic webhooks
            name = str(
                body.get("name")
                or body.get("value2")
                or (qs_w.get("name", [""])[0])
                or "Keepa Warehouse Deals"
            ).strip()
            uri = str(
                body.get("uri")
                or body.get("value1")
                or (qs_w.get("uri", [""])[0])
                or "https://keepa.com/#!deals"
            ).strip()
            raw_text = str(
                body.get("text")
                or body.get("value3")
                or body.get("sieve_data")
                or body.get("message")
                or body.get("value")
                or (qs_w.get("text", [""])[0])
                or ""
            ).strip()
            lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
            summary = "\n".join(f"• {ln[:110]}" for ln in lines[:6]) if lines else "Nova alteração detectada na página do Keepa!"
            first_title = lines[0][:140] if lines else f"Novo saldo em {name}"

            html_msg = (
                f"⚡ <b>NOVO SALDO NO KEEPA (AMAZON QUASE NOVO)!</b>\n"
                f"📡 <b>Monitor:</b> {_html.escape(name)}\n\n"
                f"{_html.escape(summary)}\n\n"
                f"🔗 <a href=\"{_html.escape(uri)}\">Abrir Keepa Agora</a>"
            )
            sent_tg, _ = notify_user_channels(settings, html_msg)
            if not body.get("dry_run"):
                db.add_alert(
                    {
                        "watchlist_id": None,
                        "watchlist_name": name,
                        "title": first_title,
                        "price": 0,
                        "source": "Keepa (Distill)",
                        "merchant": "Amazon Quase Novo",
                        "url": uri,
                        "alert_type": "keepa_warehouse",
                        "telegram_sent": sent_tg,
                    }
                )
            self._send_json({"ok": True, "telegram_sent": sent_tg, "title": first_title})
            return

        self._send_json({"ok": False, "error": "Rota não encontrada"}, 404)

    def do_PUT(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = self._read_json_body()
        if path.startswith("/api/watchlists/"):
            try:
                wid = int(path.split("/")[3])
            except Exception:
                self._send_json({"ok": False, "error": "ID inválido"}, 400)
                return
            db.update_watchlist(wid, body)
            self._send_json({"ok": True, "watchlist": db.get_watchlist(wid)})
            return
        if path.startswith("/api/coupons/channels/"):
            try:
                cid = int(path.split("/")[4])
                db.update_telegram_channel(cid, body)
                self._send_json({"ok": True})
            except Exception:
                self._send_json({"ok": False, "error": "ID inválido"}, 400)
            return
        self._send_json({"ok": False, "error": "Rota não encontrada"}, 404)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/watchlists/"):
            try:
                wid = int(path.split("/")[3])
                db.delete_watchlist(wid)
                self._send_json({"ok": True})
            except Exception:
                self._send_json({"ok": False, "error": "ID inválido"}, 400)
            return
        if path.startswith("/api/saved/"):
            try:
                did = int(path.split("/")[3])
                db.delete_saved_deal(did)
                self._send_json({"ok": True})
            except Exception:
                self._send_json({"ok": False, "error": "ID inválido"}, 400)
            return
        if path.startswith("/api/build/"):
            try:
                bid = int(path.split("/")[3])
                db.delete_build_item(bid)
                self._send_json({"ok": True, "items": db.list_build_items()})
            except Exception:
                self._send_json({"ok": False, "error": "ID inválido"}, 400)
            return
        if path.startswith("/api/coupons/channels/"):
            try:
                cid = int(path.split("/")[4])
                db.delete_telegram_channel(cid)
                self._send_json({"ok": True})
            except Exception:
                self._send_json({"ok": False, "error": "ID inválido"}, 400)
            return
        self._send_json({"ok": False, "error": "Rota não encontrada"}, 404)


def run_server(open_browser: bool = False) -> None:
    db.init_db()
    monitor_service.start()
    server = ThreadingHTTPServer((HOST, PORT), RadarHandler)
    url = f"http://{HOST}:{PORT}"
    print("=" * 56)
    print(f"  RADAR HARDWARE BR - Rodando em {url}")
    print("  Consumo ultraleve | SQLite local | Zero custo")
    print("  Pressione CTRL+C para encerrar.")
    print("=" * 56)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando Radar Hardware BR...")
    finally:
        monitor_service.stop()
        server.server_close()


if __name__ == "__main__":
    should_open = "--open" in sys.argv
    run_server(open_browser=should_open)
