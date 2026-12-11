import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DB_PATH = Path(__file__).parent / "radar_hardware.db"
_LOCK = threading.Lock()


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db() -> None:
    with _LOCK:
        conn = get_conn()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS watchlists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    query TEXT NOT NULL,
                    min_price REAL DEFAULT 0,
                    max_price REAL NOT NULL,
                    resale_price REAL DEFAULT 0,
                    exclude_words TEXT DEFAULT '',
                    only_parts INTEGER DEFAULT 1,
                    sources TEXT DEFAULT 'kabum,buscape,zoom,waz,gatry',
                    interval_minutes INTEGER DEFAULT 15,
                    enabled INTEGER DEFAULT 1,
                    uf TEXT DEFAULT '',
                    last_checked_at INTEGER DEFAULT 0,
                    last_lowest_price REAL DEFAULT 0,
                    last_best_source TEXT DEFAULT '',
                    last_best_title TEXT DEFAULT '',
                    last_best_url TEXT DEFAULT '',
                    last_count INTEGER DEFAULT 0,
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS seen_items (
                    watchlist_id INTEGER NOT NULL,
                    item_key TEXT NOT NULL,
                    last_price REAL NOT NULL,
                    last_seen_at INTEGER NOT NULL,
                    PRIMARY KEY (watchlist_id, item_key)
                );

                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    watchlist_id INTEGER,
                    watchlist_name TEXT,
                    title TEXT NOT NULL,
                    price REAL NOT NULL,
                    old_price REAL DEFAULT 0,
                    resale_price REAL DEFAULT 0,
                    profit_estimate REAL DEFAULT 0,
                    margin_pct REAL DEFAULT 0,
                    source TEXT NOT NULL,
                    merchant TEXT DEFAULT '',
                    url TEXT NOT NULL,
                    image TEXT DEFAULT '',
                    alert_type TEXT DEFAULT 'opportunity',
                    telegram_sent INTEGER DEFAULT 0,
                    is_read INTEGER DEFAULT 0,
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS price_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query_norm TEXT NOT NULL,
                    lowest_price REAL NOT NULL,
                    median_price REAL DEFAULT 0,
                    best_source TEXT DEFAULT '',
                    best_title TEXT DEFAULT '',
                    best_url TEXT DEFAULT '',
                    recorded_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS saved_deals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    price REAL NOT NULL,
                    resale_price REAL DEFAULT 0,
                    source TEXT NOT NULL,
                    merchant TEXT DEFAULT '',
                    url TEXT NOT NULL UNIQUE,
                    image TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pc_build_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slot TEXT NOT NULL DEFAULT 'Peça',
                    title TEXT NOT NULL,
                    price REAL NOT NULL,
                    source TEXT DEFAULT '',
                    url TEXT DEFAULT '',
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS telegram_channels (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    title TEXT DEFAULT '',
                    enabled INTEGER DEFAULT 1,
                    last_checked_at INTEGER DEFAULT 0,
                    last_status TEXT DEFAULT '',
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS coupons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel TEXT NOT NULL,
                    channel_title TEXT DEFAULT '',
                    msg_id INTEGER NOT NULL,
                    post_url TEXT NOT NULL,
                    text TEXT NOT NULL,
                    codes TEXT DEFAULT '',
                    store TEXT DEFAULT 'Outras',
                    discount TEXT DEFAULT '',
                    is_coupon INTEGER DEFAULT 0,
                    is_hardware INTEGER DEFAULT 0,
                    is_expired INTEGER DEFAULT 0,
                    action_url TEXT DEFAULT '',
                    posted_at INTEGER NOT NULL,
                    telegram_sent INTEGER DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    UNIQUE(channel, msg_id)
                );

                CREATE INDEX IF NOT EXISTS idx_price_history_q ON price_history(query_norm, recorded_at);
                CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_coupons_posted ON coupons(posted_at DESC);
                """
            )
            # Safe migration for existing watchlists table (best store/title/url)
            wl_cols = {r[1] for r in conn.execute("PRAGMA table_info(watchlists)").fetchall()}
            for col_name in ("last_best_source", "last_best_title", "last_best_url"):
                if col_name not in wl_cols:
                    conn.execute(f"ALTER TABLE watchlists ADD COLUMN {col_name} TEXT DEFAULT ''")

            # Upgrade existing watchlists to national direct stores (without Buscapé/Zoom/Carrefour)
            conn.execute(
                "UPDATE watchlists SET sources = ? WHERE sources LIKE '%buscape%' OR sources LIKE '%zoom%' OR sources LIKE '%carrefour%'",
                ("kabum,chipart,guerradigital,ciapc,waz,ibyte,fujioka,gatry",),
            )
            # Default settings
            defaults = {
                "telegram_bot_token": "",
                "telegram_chat_id": "",
                "telegram_enabled": "0",
                "whatsapp_phone": "",
                "whatsapp_apikey": "",
                "whatsapp_enabled": "0",
                "default_uf": "",
                "monitor_paused": "0",
                "coupons_enabled": "1",
                "coupons_interval_seconds": "45",
                "coupons_forward_telegram": "0",
                "coupons_only_codes_tg": "0",
                "global_exclude_words": (
                    "caixa vazia, somente caixa, apenas caixa, com defeito, defeito, "
                    "para retirada, retirada de pecas, sucata, quebrado, quebrada, "
                    "nao liga, sem funcionar, estragado, queimado, queimada, "
                    "adesivo, pelicula, capa para, manual, suporte para, "
                    "cabo adaptador, riser, extensao"
                ),
            }
            for k, v in defaults.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (k, v)
                )

            # Seed sample hardware watchlists (disabled by default so user can activate/edit)
            cnt = conn.execute("SELECT COUNT(*) FROM watchlists").fetchone()[0]
            if cnt == 0:
                now = int(time.time())
                samples = [
                    ("RTX 4060 8GB", "rtx 4060", 1200, 1950, 2350, "notebook, pc gamer, computador", 1, 20, 0),
                    ("Ryzen 5 5600", "ryzen 5 5600", 400, 720, 920, "notebook, pc gamer, computador, kit", 1, 20, 0),
                    ("Placa-Mãe B550M", "placa mae b550m", 320, 580, 750, "pc gamer, kit, computador", 1, 30, 0),
                    ("SSD NVMe 1TB", "ssd nvme 1tb", 180, 340, 460, "case, adaptador, externo, notebook", 1, 30, 0),
                    ("Memória RAM 16GB DDR4", "memoria ram 16gb ddr4", 120, 230, 320, "notebook, sodimm, servidor, ecc", 1, 30, 0),
                ]
                for s in samples:
                    conn.execute(
                        """
                        INSERT INTO watchlists
                        (name, query, min_price, max_price, resale_price, exclude_words, only_parts, interval_minutes, enabled, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (*s, now),
                    )
            # Seed user's verified public Brazilian hardware & coupon Telegram channels
            ch_cnt = conn.execute("SELECT COUNT(*) FROM telegram_channels").fetchone()[0]
            if ch_cnt == 0:
                now = int(time.time())
                seed_channels = [
                    ("pcdofafapromo", "PC do Fafá Promoções"),
                    ("nerdofertas", "Nerd Ofertas — Super Ofertas e Cupons"),
                    ("SamuelF3lipePromo", "Samuel F3lipe — Promoções"),
                    ("promotop", "PromoTop — Cupons e Ofertas"),
                    ("promoimporta", "PromoImporta — AliExpress & Imports"),
                    ("CompraNoAli", "Compra no Ali — AliExpress"),
                    ("ofertaspcgamerbr", "Ofertas PC Gamer BR"),
                ]
                for uname, title in seed_channels:
                    conn.execute(
                        "INSERT OR IGNORE INTO telegram_channels(username, title, enabled, created_at) VALUES(?,?,1,?)",
                        (uname, title, now),
                    )
            conn.commit()
        finally:
            conn.close()


def get_all_settings() -> Dict[str, str]:
    with _LOCK:
        conn = get_conn()
        try:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            return {r["key"]: r["value"] for r in rows}
        finally:
            conn.close()


def save_settings(data: Dict[str, Any]) -> None:
    with _LOCK:
        conn = get_conn()
        try:
            for k, v in data.items():
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(k), str(v)),
                )
            conn.commit()
        finally:
            conn.close()


def list_watchlists() -> List[Dict[str, Any]]:
    with _LOCK:
        conn = get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM watchlists ORDER BY enabled DESC, id DESC"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def get_watchlist(wid: int) -> Optional[Dict[str, Any]]:
    with _LOCK:
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM watchlists WHERE id=?", (wid,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def create_watchlist(payload: Dict[str, Any]) -> int:
    now = int(time.time())
    with _LOCK:
        conn = get_conn()
        try:
            cur = conn.execute(
                """
                INSERT INTO watchlists
                (name, query, min_price, max_price, resale_price, exclude_words,
                 only_parts, sources, interval_minutes, enabled, uf, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.get("name", payload.get("query", "Sem nome")).strip(),
                    payload["query"].strip(),
                    float(payload.get("min_price") or 0),
                    float(payload.get("max_price") or 0),
                    float(payload.get("resale_price") or 0),
                    str(payload.get("exclude_words") or "").strip(),
                    1 if payload.get("only_parts", True) else 0,
                    str(payload.get("sources") or "kabum,chipart,guerradigital,ciapc,waz,ibyte,fujioka,gatry"),
                    max(5, int(payload.get("interval_minutes") or 15)),
                    1 if payload.get("enabled", True) else 0,
                    str(payload.get("uf") or "").strip().lower(),
                    now,
                ),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()


def update_watchlist(wid: int, payload: Dict[str, Any]) -> None:
    allowed = {
        "name", "query", "min_price", "max_price", "resale_price",
        "exclude_words", "only_parts", "sources", "interval_minutes",
        "enabled", "uf", "last_checked_at", "last_lowest_price",
        "last_best_source", "last_best_title", "last_best_url", "last_count",
    }
    fields = []
    values = []
    for k, v in payload.items():
        if k in allowed:
            if k in ("only_parts", "enabled"):
                v = 1 if v else 0
            elif k in ("min_price", "max_price", "resale_price", "last_lowest_price"):
                v = float(v or 0)
            elif k in ("interval_minutes", "last_checked_at", "last_count"):
                v = int(v or 0)
                if k == "interval_minutes":
                    v = max(5, v)
            fields.append(f"{k}=?")
            values.append(v)
    if not fields:
        return
    values.append(wid)
    with _LOCK:
        conn = get_conn()
        try:
            if "query" in payload:
                old_row = conn.execute("SELECT query FROM watchlists WHERE id=?", (wid,)).fetchone()
                if old_row and (old_row["query"] or "").strip().lower() != str(payload["query"]).strip().lower():
                    conn.execute("DELETE FROM seen_items WHERE watchlist_id=?", (wid,))
                    conn.execute(
                        "UPDATE watchlists SET last_lowest_price=0, last_best_source='', last_best_title='', last_best_url='', last_checked_at=0 WHERE id=?",
                        (wid,),
                    )
            conn.execute(f"UPDATE watchlists SET {', '.join(fields)} WHERE id=?", values)
            conn.commit()
        finally:
            conn.close()


def delete_watchlist(wid: int) -> None:
    with _LOCK:
        conn = get_conn()
        try:
            conn.execute("DELETE FROM seen_items WHERE watchlist_id=?", (wid,))
            conn.execute("DELETE FROM watchlists WHERE id=?", (wid,))
            conn.commit()
        finally:
            conn.close()


def check_and_mark_seen(watchlist_id: int, item_key: str, price: float) -> Optional[str]:
    """
    Returns:
      - 'new' if item never seen before
      - 'price_drop' if seen before and price dropped by at least 3% or R$ 15
      - None if already seen at same/higher price
    """
    now = int(time.time())
    with _LOCK:
        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT last_price FROM seen_items WHERE watchlist_id=? AND item_key=?",
                (watchlist_id, item_key),
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO seen_items(watchlist_id, item_key, last_price, last_seen_at) VALUES(?,?,?,?)",
                    (watchlist_id, item_key, price, now),
                )
                conn.commit()
                return "new"
            prev_price = float(row["last_price"])
            if price < prev_price - 15.0 or (prev_price > 0 and price <= prev_price * 0.97):
                conn.execute(
                    "UPDATE seen_items SET last_price=?, last_seen_at=? WHERE watchlist_id=? AND item_key=?",
                    (price, now, watchlist_id, item_key),
                )
                conn.commit()
                return "price_drop"
            conn.execute(
                "UPDATE seen_items SET last_seen_at=? WHERE watchlist_id=? AND item_key=?",
                (now, watchlist_id, item_key),
            )
            conn.commit()
            return None
        finally:
            conn.close()


def add_alert(alert: Dict[str, Any]) -> int:
    now = int(time.time())
    with _LOCK:
        conn = get_conn()
        try:
            cur = conn.execute(
                """
                INSERT INTO alerts
                (watchlist_id, watchlist_name, title, price, old_price, resale_price,
                 profit_estimate, margin_pct, source, merchant, url, image,
                 alert_type, telegram_sent, is_read, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    alert.get("watchlist_id"),
                    alert.get("watchlist_name", ""),
                    alert["title"],
                    float(alert["price"]),
                    float(alert.get("old_price") or 0),
                    float(alert.get("resale_price") or 0),
                    float(alert.get("profit_estimate") or 0),
                    float(alert.get("margin_pct") or 0),
                    alert["source"],
                    alert.get("merchant", ""),
                    alert["url"],
                    alert.get("image", ""),
                    alert.get("alert_type", "opportunity"),
                    1 if alert.get("telegram_sent") else 0,
                    now,
                ),
            )
            conn.execute(
                "DELETE FROM alerts WHERE id NOT IN (SELECT id FROM alerts ORDER BY created_at DESC LIMIT 250)"
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()


def list_alerts(limit: int = 80) -> List[Dict[str, Any]]:
    with _LOCK:
        conn = get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM alerts ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def mark_alerts_read() -> None:
    with _LOCK:
        conn = get_conn()
        try:
            conn.execute("UPDATE alerts SET is_read=1 WHERE is_read=0")
            conn.commit()
        finally:
            conn.close()


def clear_alerts() -> None:
    with _LOCK:
        conn = get_conn()
        try:
            conn.execute("DELETE FROM alerts")
            conn.commit()
        finally:
            conn.close()


def record_price_history(
    query_norm: str,
    lowest_price: float,
    median_price: float,
    best_source: str,
    best_title: str,
    best_url: str,
) -> None:
    if lowest_price <= 0:
        return
    now = int(time.time())
    with _LOCK:
        conn = get_conn()
        try:
            # Avoid spamming history if recorded within last 30 min at same price
            last = conn.execute(
                "SELECT lowest_price, recorded_at FROM price_history WHERE query_norm=? ORDER BY recorded_at DESC LIMIT 1",
                (query_norm,),
            ).fetchone()
            if last and (now - int(last["recorded_at"])) < 1800 and abs(float(last["lowest_price"]) - lowest_price) < 1.0:
                return
            conn.execute(
                """
                INSERT INTO price_history
                (query_norm, lowest_price, median_price, best_source, best_title, best_url, recorded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (query_norm, lowest_price, median_price, best_source, best_title, best_url, now),
            )
            conn.execute(
                "DELETE FROM price_history WHERE id NOT IN (SELECT id FROM price_history ORDER BY recorded_at DESC LIMIT 1500)"
            )
            conn.commit()
        finally:
            conn.close()


def get_price_history(query_norm: str, limit: int = 40) -> List[Dict[str, Any]]:
    with _LOCK:
        conn = get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM price_history WHERE query_norm=? ORDER BY recorded_at ASC LIMIT ?",
                (query_norm, limit),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def list_tracked_queries() -> List[Dict[str, Any]]:
    with _LOCK:
        conn = get_conn()
        try:
            rows = conn.execute(
                """
                SELECT query_norm,
                       MIN(lowest_price) as min_ever,
                       MAX(lowest_price) as max_ever,
                       COUNT(*) as samples,
                       MAX(recorded_at) as last_seen
                FROM price_history
                GROUP BY query_norm
                ORDER BY last_seen DESC
                LIMIT 30
                """
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def save_deal(payload: Dict[str, Any]) -> int:
    now = int(time.time())
    with _LOCK:
        conn = get_conn()
        try:
            cur = conn.execute(
                """
                INSERT INTO saved_deals
                (title, price, resale_price, source, merchant, url, image, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    price=excluded.price,
                    resale_price=excluded.resale_price,
                    notes=excluded.notes
                """,
                (
                    payload["title"],
                    float(payload["price"]),
                    float(payload.get("resale_price") or 0),
                    payload.get("source", "Manual"),
                    payload.get("merchant", ""),
                    payload["url"],
                    payload.get("image", ""),
                    payload.get("notes", ""),
                    now,
                ),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()


def list_saved_deals() -> List[Dict[str, Any]]:
    with _LOCK:
        conn = get_conn()
        try:
            rows = conn.execute("SELECT * FROM saved_deals ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def delete_saved_deal(deal_id: int) -> None:
    with _LOCK:
        conn = get_conn()
        try:
            conn.execute("DELETE FROM saved_deals WHERE id=?", (deal_id,))
            conn.commit()
        finally:
            conn.close()


def list_build_items() -> List[Dict[str, Any]]:
    with _LOCK:
        conn = get_conn()
        try:
            rows = conn.execute("SELECT * FROM pc_build_items ORDER BY id ASC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def add_build_item(payload: Dict[str, Any]) -> int:
    now = int(time.time())
    with _LOCK:
        conn = get_conn()
        try:
            cur = conn.execute(
                "INSERT INTO pc_build_items(slot, title, price, source, url, created_at) VALUES(?,?,?,?,?,?)",
                (
                    str(payload.get("slot") or "Peça").strip(),
                    str(payload.get("title") or "").strip(),
                    float(payload.get("price") or 0),
                    str(payload.get("source") or "").strip(),
                    str(payload.get("url") or "").strip(),
                    now,
                ),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()


def delete_build_item(item_id: int) -> None:
    with _LOCK:
        conn = get_conn()
        try:
            conn.execute("DELETE FROM pc_build_items WHERE id=?", (item_id,))
            conn.commit()
        finally:
            conn.close()


def clear_build_items() -> None:
    with _LOCK:
        conn = get_conn()
        try:
            conn.execute("DELETE FROM pc_build_items")
            conn.commit()
        finally:
            conn.close()


# ==================== TELEGRAM COUPON CHANNELS & COUPONS ====================
def list_telegram_channels() -> List[Dict[str, Any]]:
    with _LOCK:
        conn = get_conn()
        try:
            rows = conn.execute("SELECT * FROM telegram_channels ORDER BY enabled DESC, id ASC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def add_telegram_channel(username: str, title: str = "") -> int:
    now = int(time.time())
    with _LOCK:
        conn = get_conn()
        try:
            cur = conn.execute(
                """
                INSERT INTO telegram_channels(username, title, enabled, created_at)
                VALUES(?, ?, 1, ?)
                ON CONFLICT(username) DO UPDATE SET title=excluded.title, enabled=1
                """,
                (username, title or f"@{username}", now),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()


def update_telegram_channel(cid: int, payload: Dict[str, Any]) -> None:
    allowed = {"title", "enabled", "last_checked_at", "last_status"}
    fields, vals = [], []
    for k, v in payload.items():
        if k in allowed:
            if k == "enabled":
                v = 1 if v else 0
            fields.append(f"{k}=?")
            vals.append(v)
    if not fields:
        return
    vals.append(cid)
    with _LOCK:
        conn = get_conn()
        try:
            conn.execute(f"UPDATE telegram_channels SET {', '.join(fields)} WHERE id=?", vals)
            conn.commit()
        finally:
            conn.close()


def delete_telegram_channel(cid: int) -> None:
    with _LOCK:
        conn = get_conn()
        try:
            row = conn.execute("SELECT username FROM telegram_channels WHERE id=?", (cid,)).fetchone()
            if row:
                conn.execute("DELETE FROM coupons WHERE channel=?", (row["username"],))
            conn.execute("DELETE FROM telegram_channels WHERE id=?", (cid,))
            conn.commit()
        finally:
            conn.close()


def upsert_coupon_post(post: Dict[str, Any]) -> Tuple[bool, int]:
    now = int(time.time())
    codes_str = ",".join(post.get("codes") or [])
    with _LOCK:
        conn = get_conn()
        try:
            existing = conn.execute(
                "SELECT id FROM coupons WHERE channel=? AND msg_id=?",
                (post["channel"], int(post["msg_id"])),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE coupons SET text=?, codes=?, discount=?, is_expired=? WHERE id=?",
                    (
                        post["text"],
                        codes_str,
                        post.get("discount", ""),
                        1 if post.get("is_expired") else 0,
                        existing["id"],
                    ),
                )
                conn.commit()
                return False, int(existing["id"])
            cur = conn.execute(
                """
                INSERT INTO coupons
                (channel, channel_title, msg_id, post_url, text, codes, store, discount,
                 is_coupon, is_hardware, is_expired, action_url, posted_at, telegram_sent, created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,?)
                """,
                (
                    post["channel"],
                    post.get("channel_title", ""),
                    int(post["msg_id"]),
                    post["post_url"],
                    post["text"],
                    codes_str,
                    post.get("store", "Outras"),
                    post.get("discount", ""),
                    1 if post.get("is_coupon") else 0,
                    1 if post.get("is_hardware") else 0,
                    1 if post.get("is_expired") else 0,
                    post.get("action_url", ""),
                    int(post.get("posted_at") or now),
                    now,
                ),
            )
            conn.execute(
                "DELETE FROM coupons WHERE id NOT IN (SELECT id FROM coupons ORDER BY posted_at DESC LIMIT 400)"
            )
            conn.commit()
            return True, int(cur.lastrowid)
        finally:
            conn.close()


def mark_coupon_telegram_sent(coupon_id: int) -> None:
    with _LOCK:
        conn = get_conn()
        try:
            conn.execute("UPDATE coupons SET telegram_sent=1 WHERE id=?", (coupon_id,))
            conn.commit()
        finally:
            conn.close()


def list_coupons(limit: int = 120) -> List[Dict[str, Any]]:
    with _LOCK:
        conn = get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM coupons ORDER BY posted_at DESC, id DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["codes_list"] = [c for c in (d.get("codes") or "").split(",") if c]
                out.append(d)
            return out
        finally:
            conn.close()
