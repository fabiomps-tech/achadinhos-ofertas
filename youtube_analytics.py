"""Coleta automática de visualizações dos YouTube Shorts e ranking de curadoria."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import statistics
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests

from config import BASE_DIR, load_dotenv
from site_builder import classify_category

try:
    from zoneinfo import ZoneInfo

    BRT_TZ = ZoneInfo("America/Sao_Paulo")
except Exception:
    BRT_TZ = timezone(timedelta(hours=-3))

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_VIEW_COUNT_RE = re.compile(r'"viewCount"\s*:\s*"(\d+)"')
_TITLE_RE = re.compile(r'<meta\s+name="title"\s+content="([^"]+)"', re.IGNORECASE)
_REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}


def extract_youtube_video_id(url: str) -> str:
    """Extrai o video_id (11 caracteres) de URLs de Shorts, watch ou youtu.be."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if _YT_ID_RE.match(raw):
        return raw
    try:
        parsed = urlparse(raw)
    except ValueError:
        return ""
    host = (parsed.netloc or "").lower()
    path = parsed.path or ""

    if "youtu.be" in host:
        cand = path.strip("/").split("/")[0]
        return cand if _YT_ID_RE.match(cand) else ""

    if "youtube.com" in host:
        parts = [p for p in path.split("/") if p]
        if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live"}:
            cand = parts[1]
            return cand if _YT_ID_RE.match(cand) else ""
        qs = parse_qs(parsed.query)
        cand = (qs.get("v") or [""])[0]
        return cand if _YT_ID_RE.match(cand) else ""

    return ""


def _normalize_store(raw_store: str, url: str = "") -> str:
    low = f"{raw_store or ''} {url or ''}".lower()
    if "magalu" in low or "magazine" in low:
        return "Magazine Luiza"
    if "mercado" in low:
        return "Mercado Livre"
    if "amazon" in low or "amzn." in low:
        return "Amazon"
    if "shopee" in low:
        return "Shopee"
    clean = (raw_store or "").strip()
    return clean or "Outras"


def _price_band(price: float) -> str:
    if price <= 0:
        return "Sem preço"
    if price <= 50:
        return "Até R$ 50"
    if price <= 150:
        return "R$ 50 a R$ 150"
    if price <= 400:
        return "R$ 150 a R$ 400"
    return "Acima de R$ 400"


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return default


def collect_youtube_catalog(base_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    """Reúne todos os Shorts publicados nos bancos e logs, indexados por video_id."""
    root = (base_dir or BASE_DIR).resolve()
    deal_meta: dict[str, dict[str, Any]] = {}

    def _ensure_meta(deal_id: str) -> dict[str, Any]:
        rec = deal_meta.get(deal_id)
        if rec is None:
            rec = {
                "deal_id": deal_id,
                "title": "",
                "store": "Outras",
                "price": 0.0,
                "discount_percent": 0,
                "url": "",
                "uploaded_at": "",
            }
            deal_meta[deal_id] = rec
        return rec

    # 1) Fila local
    queue_items = _load_json(root / "ofertas_fila.json", [])
    if isinstance(queue_items, list):
        for idx, item in enumerate(queue_items):
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            title = str(item.get("title") or "").strip()
            if not url or not title:
                continue
            deal_id = str(
                item.get("deal_id")
                or f"queue_{hashlib.md5(url.encode('utf-8')).hexdigest()[:12]}_{idx}"
            )
            rec = _ensure_meta(deal_id)
            rec["title"] = title
            rec["url"] = url
            rec["store"] = _normalize_store(str(item.get("source") or ""), url)
            rec["price"] = float(item.get("price") or 0)
            rec["discount_percent"] = int(item.get("discount_percent") or 0)

    # 2) Bancos SQLite
    yt_links: dict[str, dict[str, Any]] = {}
    for db_path in [root / "data" / "deals.db", root / "deals.db"]:
        if not db_path.exists():
            continue
        conn = sqlite3.connect(db_path)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "posted_deals" in tables:
                rows = conn.execute(
                    "SELECT deal_id, source, title, price, discount_percent, affiliate_url FROM posted_deals"
                ).fetchall()
                for deal_id, source, title, price, disc, aff_url in rows:
                    rec = _ensure_meta(str(deal_id))
                    if title and not rec["title"]:
                        rec["title"] = str(title)
                    rec["store"] = _normalize_store(str(source or rec["store"]), str(aff_url or rec["url"]))
                    if price and not rec["price"]:
                        rec["price"] = float(price)
                    if disc and not rec["discount_percent"]:
                        rec["discount_percent"] = int(disc)
            if "published_videos" in tables:
                vrows = conn.execute(
                    "SELECT deal_id, remote_url, published_at FROM published_videos WHERE lower(platform) = 'youtube'"
                ).fetchall()
                for deal_id, remote_url, published_at in vrows:
                    vid = extract_youtube_video_id(str(remote_url or ""))
                    if vid:
                        yt_links[vid] = {
                            "video_id": vid,
                            "deal_id": str(deal_id),
                            "youtube_url": f"https://youtube.com/shorts/{vid}",
                            "uploaded_at": str(published_at or ""),
                        }
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    # 3) Logs sociais
    for log_path in [root / "data" / "social_log.json", root / "social_log.json"]:
        social = _load_json(log_path, {})
        if not isinstance(social, dict):
            continue
        for deal_id, entry in social.items():
            if not isinstance(entry, dict):
                continue
            yt = entry.get("youtube")
            if not isinstance(yt, dict):
                continue
            vid = extract_youtube_video_id(str(yt.get("url") or ""))
            if not vid:
                continue
            prev = yt_links.get(vid, {})
            yt_links[vid] = {
                "video_id": vid,
                "deal_id": str(deal_id),
                "youtube_url": str(yt.get("url") or f"https://youtube.com/shorts/{vid}"),
                "uploaded_at": str(yt.get("uploaded_at") or prev.get("uploaded_at") or ""),
            }

    # 4) Combina catálogo com metadados
    catalog: dict[str, dict[str, Any]] = {}
    for vid, link_info in yt_links.items():
        deal_id = link_info["deal_id"]
        meta = deal_meta.get(deal_id, {})
        title = str(meta.get("title") or "").strip()
        cat_slug, cat_label = classify_category(title) if title else ("ofertas-gerais", "Ofertas em Destaque")
        catalog[vid] = {
            "video_id": vid,
            "deal_id": deal_id,
            "youtube_url": link_info["youtube_url"],
            "uploaded_at": link_info["uploaded_at"],
            "title": title,
            "store": str(meta.get("store") or "Outras"),
            "category_slug": cat_slug,
            "category_label": cat_label,
            "price": round(float(meta.get("price") or 0), 2),
            "discount_percent": int(meta.get("discount_percent") or 0),
        }
    return catalog


def fetch_stats_via_api_key(
    video_ids: list[str],
    api_key: str,
    timeout: int = 20,
) -> dict[str, dict[str, Any]]:
    """Busca estatísticas oficiais na YouTube Data API v3 em lotes de 50 vídeos."""
    clean_key = "".join((api_key or "").split())
    if not clean_key or not video_ids:
        return {}

    results: dict[str, dict[str, Any]] = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={
                "part": "statistics,snippet",
                "id": ",".join(batch),
                "key": clean_key,
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        payload = resp.json()
        for item in payload.get("items", []):
            vid = str(item.get("id") or "")
            if not vid:
                continue
            stats = item.get("statistics") or {}
            snippet = item.get("snippet") or {}
            results[vid] = {
                "views": int(stats.get("viewCount") or 0),
                "likes": int(stats.get("likeCount") or 0),
                "comments": int(stats.get("commentCount") or 0),
                "yt_title": str(snippet.get("title") or "").strip(),
                "published_at": str(snippet.get("publishedAt") or "").strip(),
            }
    return results


def fetch_public_video_stats(video_id: str, timeout: int = 15) -> dict[str, Any] | None:
    """Fallback público que lê viewCount diretamente da página pública do vídeo."""
    try:
        resp = requests.get(
            f"https://www.youtube.com/watch?v={video_id}",
            headers=_REQUEST_HEADERS,
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        m_views = _VIEW_COUNT_RE.search(resp.text)
        if not m_views:
            return None
        views = int(m_views.group(1))
        m_title = _TITLE_RE.search(resp.text)
        yt_title = m_title.group(1).strip() if m_title else ""
        return {
            "views": views,
            "likes": None,
            "comments": None,
            "yt_title": yt_title,
        }
    except Exception:
        return None


def fetch_stats_public_batch(
    video_ids: list[str],
    max_workers: int = 6,
    timeout: int = 15,
) -> dict[str, dict[str, Any]]:
    """Coleta views públicos em paralelo para uma lista de video_ids."""
    if not video_ids:
        return {}
    results: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, 8))) as pool:
        futures = {pool.submit(fetch_public_video_stats, vid, timeout): vid for vid in video_ids}
        for fut in as_completed(futures):
            vid = futures[fut]
            try:
                data = fut.result()
                if data is not None:
                    results[vid] = data
            except Exception:
                continue
    return results


def aggregate_youtube_analytics(
    catalog: dict[str, dict[str, Any]],
    fetched_stats: dict[str, dict[str, Any]],
    previous_videos: dict[str, dict[str, Any]] | None = None,
    source_mode: str = "public_watch",
) -> dict[str, Any]:
    """Combina catálogo + estatísticas coletadas e monta rankings de curadoria."""
    prev_map = previous_videos if isinstance(previous_videos, dict) else {}
    now_brt = datetime.now(BRT_TZ)
    videos_out: dict[str, dict[str, Any]] = {}

    for vid, meta in catalog.items():
        fresh = fetched_stats.get(vid)
        prev = prev_map.get(vid) if isinstance(prev_map.get(vid), dict) else {}

        views: int | None = None
        likes: int | None = prev.get("likes")
        comments: int | None = prev.get("comments")
        yt_title = str(prev.get("yt_title") or "")

        if fresh is not None:
            views = int(fresh.get("views") or 0)
            if fresh.get("likes") is not None:
                likes = int(fresh["likes"])
            if fresh.get("comments") is not None:
                comments = int(fresh["comments"])
            if fresh.get("yt_title"):
                yt_title = str(fresh["yt_title"])
        elif prev.get("views") is not None:
            views = int(prev["views"])

        title = meta["title"] or yt_title or meta["deal_id"]
        cat_slug, cat_label = (
            (meta["category_slug"], meta["category_label"])
            if meta["title"]
            else classify_category(title)
        )

        videos_out[vid] = {
            "video_id": vid,
            "deal_id": meta["deal_id"],
            "youtube_url": meta["youtube_url"],
            "uploaded_at": meta["uploaded_at"],
            "title": title,
            "store": meta["store"],
            "category_slug": cat_slug,
            "category_label": cat_label,
            "price": meta["price"],
            "discount_percent": meta["discount_percent"],
            "price_band": _price_band(float(meta["price"] or 0)),
            "views": views,
            "likes": likes,
            "comments": comments,
            "yt_title": yt_title,
        }

    measured = [v for v in videos_out.values() if isinstance(v.get("views"), int)]
    view_values = [int(v["views"]) for v in measured]
    total_views = sum(view_values)
    avg_views = round(total_views / len(view_values), 1) if view_values else 0.0
    median_views = round(float(statistics.median(view_values)), 1) if view_values else 0.0

    top_videos = sorted(
        measured,
        key=lambda x: (int(x["views"]), x.get("uploaded_at") or ""),
        reverse=True,
    )[:25]

    # Agregação por categoria
    cat_buckets: dict[str, dict[str, Any]] = {}
    for v in measured:
        slug = v["category_slug"]
        bucket = cat_buckets.setdefault(
            slug,
            {
                "slug": slug,
                "category": v["category_label"],
                "videos": 0,
                "total_views": 0,
                "best_views": -1,
                "best_title": "",
                "best_url": "",
            },
        )
        views_i = int(v["views"])
        bucket["videos"] += 1
        bucket["total_views"] += views_i
        if views_i > bucket["best_views"]:
            bucket["best_views"] = views_i
            bucket["best_title"] = v["title"]
            bucket["best_url"] = v["youtube_url"]

    by_category = []
    for b in cat_buckets.values():
        b["avg_views"] = round(b["total_views"] / b["videos"], 1) if b["videos"] else 0.0
        by_category.append(b)
    by_category.sort(key=lambda x: (x["avg_views"], x["total_views"]), reverse=True)

    # Agregação por loja
    store_buckets: dict[str, dict[str, Any]] = {}
    for v in measured:
        st = v["store"]
        bucket = store_buckets.setdefault(
            st, {"store": st, "videos": 0, "total_views": 0}
        )
        bucket["videos"] += 1
        bucket["total_views"] += int(v["views"])

    by_store = []
    for b in store_buckets.values():
        b["avg_views"] = round(b["total_views"] / b["videos"], 1) if b["videos"] else 0.0
        by_store.append(b)
    by_store.sort(key=lambda x: (x["avg_views"], x["total_views"]), reverse=True)

    # Agregação por faixa de preço
    band_order = ["Até R$ 50", "R$ 50 a R$ 150", "R$ 150 a R$ 400", "Acima de R$ 400", "Sem preço"]
    band_buckets: dict[str, dict[str, Any]] = {}
    for v in measured:
        band = v["price_band"]
        bucket = band_buckets.setdefault(band, {"band": band, "videos": 0, "total_views": 0})
        bucket["videos"] += 1
        bucket["total_views"] += int(v["views"])

    by_price_band = []
    for band in band_order:
        if band in band_buckets:
            b = band_buckets[band]
            b["avg_views"] = round(b["total_views"] / b["videos"], 1) if b["videos"] else 0.0
            by_price_band.append(b)

    return {
        "updated_at_brt": now_brt.strftime("%d/%m/%Y %H:%M BRT"),
        "updated_at_iso": now_brt.isoformat(),
        "source_mode": source_mode,
        "total_videos": len(videos_out),
        "videos_with_views": len(measured),
        "total_views": total_views,
        "avg_views": avg_views,
        "median_views": median_views,
        "top_videos": top_videos,
        "by_category": by_category,
        "by_store": by_store,
        "by_price_band": by_price_band,
        "videos": videos_out,
    }


def sync_youtube_views(
    base_dir: Path | None = None,
    limit: int = 0,
    max_workers: int = 6,
) -> dict[str, Any]:
    """Atualiza data/youtube_views.json com visualizações reais dos Shorts."""
    load_dotenv()
    root = (base_dir or BASE_DIR).resolve()
    out_path = root / "data" / "youtube_views.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    catalog = collect_youtube_catalog(root)
    video_ids = list(catalog.keys())
    if limit > 0:
        video_ids = video_ids[:limit]

    prev_data = _load_json(out_path, {})
    prev_videos = prev_data.get("videos", {}) if isinstance(prev_data, dict) else {}

    api_key = "".join(os.getenv("YOUTUBE_API_KEY", "").split())
    fetched: dict[str, dict[str, Any]] = {}
    source_mode = "public_watch"

    if api_key and video_ids:
        try:
            fetched = fetch_stats_via_api_key(video_ids, api_key)
            source_mode = "api_key"
        except Exception as exc:
            print(f"[YT-ANALYTICS] API key falhou ({exc}); usando fallback público.", flush=True)

    missing_ids = [vid for vid in video_ids if vid not in fetched]
    if missing_ids:
        pub_stats = fetch_stats_public_batch(missing_ids, max_workers=max_workers)
        fetched.update(pub_stats)
        if source_mode == "api_key" and pub_stats:
            source_mode = "api_key+public_watch"

    report = aggregate_youtube_analytics(
        catalog=catalog,
        fetched_stats=fetched,
        previous_videos=prev_videos,
        source_mode=source_mode,
    )
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def load_youtube_views(base_dir: Path | None = None) -> dict[str, Any]:
    root = (base_dir or BASE_DIR).resolve()
    data = _load_json(root / "data" / "youtube_views.json", {})
    return data if isinstance(data, dict) else {}


def main() -> None:
    parser = argparse.ArgumentParser(description="Coleta visualizações dos YouTube Shorts publicados.")
    parser.add_argument("--limit", type=int, default=0, help="Limita quantidade de vídeos buscados (0 = todos).")
    parser.add_argument("--workers", type=int, default=6, help="Threads simultâneas no fallback público.")
    args = parser.parse_args()

    report = sync_youtube_views(limit=args.limit, max_workers=args.workers)
    print(
        f"[YT-ANALYTICS] {report['videos_with_views']}/{report['total_videos']} vídeos com views | "
        f"Total: {report['total_views']} views | Média: {report['avg_views']} | "
        f"Mediana: {report['median_views']} ({report['source_mode']})",
        flush=True,
    )
    if report["top_videos"]:
        top = report["top_videos"][0]
        print(f"[YT-ANALYTICS] Top 1: {top['views']} views — {top['title'][:70]}", flush=True)


if __name__ == "__main__":
    main()
