"""Banco de dados SQLite para evitar ofertas duplicadas e registrar buscas de usuários."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


class DealDatabase:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_tables()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_tables(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS posted_deals (
                    deal_id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    price REAL NOT NULL,
                    original_price REAL,
                    discount_percent INTEGER NOT NULL,
                    affiliate_url TEXT NOT NULL,
                    posted_at TEXT NOT NULL,
                    image_url TEXT DEFAULT ''
                )
                """
            )
            cols = {row[1] for row in conn.execute("PRAGMA table_info(posted_deals)").fetchall()}
            if "image_url" not in cols:
                conn.execute("ALTER TABLE posted_deals ADD COLUMN image_url TEXT DEFAULT ''")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_searches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    username TEXT,
                    query TEXT NOT NULL,
                    results_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bot_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS published_videos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    deal_id TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    video_path TEXT NOT NULL,
                    remote_url TEXT DEFAULT '',
                    scheduled_for TEXT DEFAULT '',
                    published_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_published_videos_deal_platform
                ON published_videos (deal_id, platform)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS price_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_key TEXT NOT NULL,
                    price REAL NOT NULL,
                    original_price REAL,
                    source TEXT DEFAULT '',
                    observed_at TEXT NOT NULL,
                    observed_day TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_price_history_key_day_price
                ON price_history (product_key, observed_day, price)
                """
            )

    def is_posted(self, deal_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM posted_deals WHERE deal_id = ?", (deal_id,)
            ).fetchone()
            return row is not None

    def mark_posted(
        self,
        deal_id: str,
        source: str,
        title: str,
        price: float,
        original_price: float | None,
        discount_percent: int,
        affiliate_url: str,
        image_url: str = "",
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO posted_deals
                (deal_id, source, title, price, original_price, discount_percent, affiliate_url, posted_at, image_url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    deal_id,
                    source,
                    title,
                    price,
                    original_price,
                    discount_percent,
                    affiliate_url,
                    now,
                    image_url or "",
                ),
            )

    def log_user_search(
        self, user_id: str, username: str | None, query: str, results_count: int
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_searches (user_id, username, query, results_count, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, username or "", query, results_count, now),
            )

    def get_top_user_queries(self, limit: int = 5) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT LOWER(TRIM(query)) as q, COUNT(*) as cnt
                FROM user_searches
                GROUP BY q
                ORDER BY cnt DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [row[0] for row in rows if row[0]]

    def get_state(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM bot_state WHERE key = ?", (key,)
            ).fetchone()
            return row[0] if row else default

    def set_state(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO bot_state (key, value) VALUES (?, ?)",
                (key, value),
            )

    def count_posted(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM posted_deals").fetchone()
            return int(row[0]) if row else 0

    def get_recent_deals(self, limit: int = 50) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT deal_id, source, title, price, original_price,
                       discount_percent, affiliate_url, posted_at, COALESCE(image_url, '')
                FROM posted_deals
                ORDER BY posted_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [
                {
                    "deal_id": r[0],
                    "source": r[1],
                    "title": r[2],
                    "price": r[3],
                    "original_price": r[4],
                    "discount_percent": r[5],
                    "affiliate_url": r[6],
                    "posted_at": r[7],
                    "image_url": r[8],
                }
                for r in rows
            ]

    def is_video_published(self, deal_id: str, platform: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM published_videos WHERE deal_id = ? AND platform = ? LIMIT 1",
                (deal_id, platform.lower().strip()),
            ).fetchone()
            return row is not None

    def mark_video_published(
        self,
        deal_id: str,
        platform: str,
        video_path: str,
        remote_url: str = "",
        scheduled_for: str = "",
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO published_videos
                (deal_id, platform, video_path, remote_url, scheduled_for, published_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    deal_id,
                    platform.lower().strip(),
                    str(video_path),
                    remote_url or "",
                    scheduled_for or "",
                    now,
                ),
            )

    def get_scheduled_video_slots(self, platform: str = "youtube") -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT scheduled_for
                FROM published_videos
                WHERE platform = ? AND scheduled_for IS NOT NULL AND scheduled_for != ''
                ORDER BY scheduled_for ASC
                """,
                (platform.lower().strip(),),
            ).fetchall()
            return [row[0] for row in rows if row[0]]

    def record_price(
        self,
        product_key: str,
        price: float,
        original_price: float | None,
        source: str = "",
        observed_at: datetime | None = None,
    ) -> None:
        """Guarda um preço observado. O mesmo preço no mesmo dia é gravado uma vez só."""
        if price <= 0:
            return
        ts = observed_at or datetime.now(timezone.utc)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ts = ts.astimezone(timezone.utc)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO price_history
                (product_key, price, original_price, source, observed_at, observed_day)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (product_key, float(price), original_price, source or "", ts.isoformat(), ts.date().isoformat()),
            )

    def get_price_history(self, product_key: str) -> list:
        from price_check import PricePoint

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT observed_at, price FROM price_history WHERE product_key = ? ORDER BY observed_at ASC",
                (product_key,),
            ).fetchall()
        return [PricePoint(datetime.fromisoformat(r[0]), float(r[1])) for r in rows]

    def get_price_history_with_source(self, product_key: str) -> tuple[list, str]:
        """Retorna (pontos, fonte), dando preferência ao histórico externo (Zoom/Buscapé)."""
        from price_check import PricePoint

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT observed_at, price, COALESCE(source, '') FROM price_history "
                "WHERE product_key = ? ORDER BY observed_at ASC",
                (product_key,),
            ).fetchall()

        external = [
            (PricePoint(datetime.fromisoformat(r[0]), float(r[1])), str(r[2]).strip())
            for r in rows
            if str(r[2]).strip().lower().startswith(("zoom", "buscap"))
        ]
        if external:
            points = [p for p, _ in external]
            src_label = external[-1][1]
            return points, src_label

        points = [PricePoint(datetime.fromisoformat(r[0]), float(r[1])) for r in rows]
        return points, "histórico de preços observado pelo canal"

    def get_published_videos(self, limit: int = 50) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, deal_id, platform, video_path, remote_url, scheduled_for, published_at
                FROM published_videos
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [
                {
                    "id": r[0],
                    "deal_id": r[1],
                    "platform": r[2],
                    "video_path": r[3],
                    "remote_url": r[4],
                    "scheduled_for": r[5],
                    "published_at": r[6],
                }
                for r in rows
            ]
