"""Coleta e consolidação de cliques por produto na vitrine (Worker / CSV)."""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from config import BASE_DIR, DEFAULT_CLICK_TRACKER_URL, load_dotenv

try:
    from zoneinfo import ZoneInfo

    BRT_TZ = ZoneInfo("America/Sao_Paulo")
except Exception:
    BRT_TZ = timezone(timedelta(hours=-3))


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return default


def fetch_worker_clicks(
    tracker_url: str,
    tracker_token: str = "",
    timeout: int = 20,
) -> list[dict[str, Any]]:
    """Consulta GET /stats no Worker de cliques e retorna a lista de ofertas clicadas."""
    base = "".join((tracker_url or "").split()).rstrip("/")
    if not base:
        return []
    stats_url = base if base.endswith("/stats") else f"{base}/stats"
    headers = {"User-Agent": "AchadinhosClickSync/1.0"}
    token = "".join((tracker_token or "").split())
    if token:
        headers["Authorization"] = f"Bearer {token}"

    resp = requests.get(stats_url, headers=headers, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    offers = data.get("offers", []) if isinstance(data, dict) else []
    return [o for o in offers if isinstance(o, dict)]


def fetch_top_clicked(tracker_url: str = "", timeout: int = 10) -> list[int]:
    """Nº dos achadinhos mais clicados nos últimos 7 dias, em ordem. Lista vazia se o painel falhar."""
    base = "".join((tracker_url or DEFAULT_CLICK_TRACKER_URL).split()).rstrip("/")
    base = base.removesuffix("/stats").removesuffix("/track")
    try:
        resp = requests.get(f"{base}/mais-clicados", headers={"User-Agent": "AchadinhosClickSync/1.0"}, timeout=timeout)
        resp.raise_for_status()
        return [int(n) for n in resp.json()["nums"]]
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        print(f"[Vitrine] Mais clicados indisponível, seção omitida: {exc}", flush=True)
        return []


def load_csv_clicks(csv_path: Path) -> list[dict[str, Any]]:
    """Lê cliques exportados manualmente (ex.: GA4/planilha) de data/clicks_import.csv."""
    if not csv_path.exists():
        return []
    offers: dict[str, dict[str, Any]] = {}
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            slug = (row.get("slug") or row.get("deal_slug") or row.get("deal_id") or "").strip()
            if not slug:
                continue
            try:
                clicks = int(float(row.get("clicks") or row.get("cliques") or 0))
            except ValueError:
                clicks = 0
            if clicks <= 0:
                continue
            day = (row.get("date") or row.get("data") or "").strip()[:10]
            rec = offers.setdefault(
                slug,
                {
                    "slug": slug,
                    "deal_id": (row.get("deal_id") or slug).strip(),
                    "title": (row.get("title") or row.get("deal_title") or slug).strip(),
                    "store": (row.get("store") or row.get("loja") or "Outras").strip(),
                    "category": (row.get("category") or row.get("categoria") or "Ofertas em Destaque").strip(),
                    "price": float(row.get("price") or 0) if (row.get("price") or "").strip() else 0.0,
                    "clicks": 0,
                    "by_day": {},
                },
            )
            rec["clicks"] += clicks
            if day:
                rec["by_day"][day] = rec["by_day"].get(day, 0) + clicks
    return list(offers.values())


def aggregate_vitrine_clicks(
    offers: list[dict[str, Any]],
    source_mode: str = "awaiting_config",
    ga4_enabled: bool = False,
) -> dict[str, Any]:
    """Consolida cliques por produto, loja, categoria e dia."""
    now_brt = datetime.now(BRT_TZ)
    cutoff_7d = (now_brt.date() - timedelta(days=6)).isoformat()

    merged: dict[str, dict[str, Any]] = {}
    for item in offers:
        slug = str(item.get("slug") or item.get("deal_id") or "").strip()
        if not slug:
            continue
        clicks = int(item.get("clicks") or 0)
        by_day_in = item.get("by_day") if isinstance(item.get("by_day"), dict) else {}
        rec = merged.setdefault(
            slug,
            {
                "slug": slug,
                "deal_id": str(item.get("deal_id") or slug),
                "title": str(item.get("title") or slug),
                "store": str(item.get("store") or "Outras"),
                "category": str(item.get("category") or "Ofertas em Destaque"),
                "price": round(float(item.get("price") or 0), 2),
                "clicks": 0,
                "by_day": {},
                "last_click_at": str(item.get("last_click_at") or ""),
            },
        )
        rec["clicks"] += clicks
        for d, cnt in by_day_in.items():
            rec["by_day"][str(d)[:10]] = rec["by_day"].get(str(d)[:10], 0) + int(cnt or 0)

    all_items = sorted(merged.values(), key=lambda x: x["clicks"], reverse=True)
    total_clicks = sum(int(x["clicks"]) for x in all_items)

    by_day_totals: dict[str, int] = {}
    by_store: dict[str, int] = {}
    by_category: dict[str, int] = {}
    last_7d_clicks = 0

    for item in all_items:
        c = int(item["clicks"])
        by_store[item["store"]] = by_store.get(item["store"], 0) + c
        by_category[item["category"]] = by_category.get(item["category"], 0) + c
        for day, cnt in item["by_day"].items():
            by_day_totals[day] = by_day_totals.get(day, 0) + int(cnt)
            if day >= cutoff_7d:
                last_7d_clicks += int(cnt)

    return {
        "updated_at_brt": now_brt.strftime("%d/%m/%Y %H:%M BRT"),
        "updated_at_iso": now_brt.isoformat(),
        "source_mode": source_mode,
        "ga4_enabled": ga4_enabled,
        "total_clicks": total_clicks,
        "last_7d_clicks": last_7d_clicks,
        "unique_offers_clicked": len(all_items),
        "top_offers": all_items[:25],
        "by_store": [
            {"store": k, "clicks": v}
            for k, v in sorted(by_store.items(), key=lambda kv: kv[1], reverse=True)
        ],
        "by_category": [
            {"category": k, "clicks": v}
            for k, v in sorted(by_category.items(), key=lambda kv: kv[1], reverse=True)
        ],
        "by_day": [
            {"date": k, "clicks": v}
            for k, v in sorted(by_day_totals.items())
        ],
        "clicks_by_slug": {x["slug"]: x["clicks"] for x in all_items},
    }


def sync_vitrine_clicks(base_dir: Path | None = None) -> dict[str, Any]:
    """Sincroniza cliques da vitrine (Worker e/ou CSV) e salva em data/vitrine_clicks.json."""
    load_dotenv()
    root = (base_dir or BASE_DIR).resolve()
    out_path = root / "data" / "vitrine_clicks.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    tracker_url = "".join((os.getenv("CLICK_TRACKER_URL") or DEFAULT_CLICK_TRACKER_URL).split()).rstrip("/")
    tracker_token = "".join(os.getenv("CLICK_TRACKER_TOKEN", "").split())
    ga4_id = "".join(os.getenv("GA4_MEASUREMENT_ID", "").split())

    offers: list[dict[str, Any]] = []
    modes: list[str] = []

    if tracker_url:
        try:
            worker_offers = fetch_worker_clicks(tracker_url, tracker_token)
            offers.extend(worker_offers)
            modes.append("worker")
        except Exception as exc:
            print(f"[CLICK-ANALYTICS] Erro ao consultar Worker ({exc})", flush=True)
            prev = _load_json(out_path, {})
            if isinstance(prev, dict) and prev.get("top_offers"):
                return prev

    csv_offers = load_csv_clicks(root / "data" / "clicks_import.csv")
    if csv_offers:
        offers.extend(csv_offers)
        modes.append("csv")

    if not modes:
        source_mode = "ga4_only" if ga4_id else "awaiting_config"
    else:
        source_mode = "+".join(modes)

    report = aggregate_vitrine_clicks(
        offers=offers,
        source_mode=source_mode,
        ga4_enabled=bool(ga4_id),
    )
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def load_vitrine_clicks(base_dir: Path | None = None) -> dict[str, Any]:
    root = (base_dir or BASE_DIR).resolve()
    data = _load_json(root / "data" / "vitrine_clicks.json", {})
    return data if isinstance(data, dict) else {}


def main() -> None:
    report = sync_vitrine_clicks()
    print(
        f"[CLICK-ANALYTICS] Modo: {report['source_mode']} | "
        f"Total cliques: {report['total_clicks']} | "
        f"Últimos 7d: {report['last_7d_clicks']} | "
        f"Ofertas clicadas: {report['unique_offers_clicked']}",
        flush=True,
    )


if __name__ == "__main__":
    main()
