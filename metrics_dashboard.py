"""Gerador do dashboard de métricas de ofertas por dia e por local, com foco especial na Magazine Luiza (Magalu)."""

from __future__ import annotations

import hashlib
import html
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from affiliate import AffiliateConverter
from config import BASE_DIR, Settings
from site_builder import slugify

BRT_TZ = ZoneInfo("America/Sao_Paulo")

STORE_ORDER = ["Magazine Luiza", "Mercado Livre", "Amazon", "Shopee", "Outras"]
LOCATION_ORDER = ["Vitrine", "Fila", "Telegram", "YouTube", "Instagram", "TikTok"]


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return default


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
    return clean if clean in STORE_ORDER else "Outras"


def _parse_dt_brt(ts: str) -> datetime | None:
    raw = (ts or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(BRT_TZ)
    except ValueError:
        return None


def _is_monetized(store: str, affiliate_url: str) -> bool:
    low = (affiliate_url or "").lower()
    if not low.startswith("http"):
        return False
    if store == "Magazine Luiza":
        return "magazinevoce.com" in low
    if store == "Amazon":
        return "tag=" in low
    if store == "Mercado Livre":
        return "matt_tool=" in low
    if store == "Shopee":
        return "af_siteid=" in low
    return False


def _merge_date(existing_dt: datetime | None, candidate_dt: datetime | None) -> datetime | None:
    if existing_dt is None:
        return candidate_dt
    if candidate_dt is None:
        return existing_dt
    return max(existing_dt, candidate_dt)


def collect_metrics_data(
    base_dir: Path | None = None,
    site_dir: Path | None = None,
    settings: Settings | None = None,
) -> dict:
    """Consolida ofertas da fila, bancos SQLite, logs sociais e vitrine em métricas por dia e por local."""
    root = (base_dir or BASE_DIR).resolve()
    cfg = settings or Settings.from_env()
    out_site_dir = (site_dir or (root / "site")).resolve()
    site_url = cfg.site_url.rstrip("/")
    converter = AffiliateConverter(cfg)

    now_brt = datetime.now(BRT_TZ)
    today_str = now_brt.date().isoformat()
    cutoff_7d = (now_brt.date() - timedelta(days=6)).isoformat()

    records: dict[str, dict] = {}
    url_to_id: dict[str, str] = {}

    def _ensure_record(deal_id: str) -> dict:
        rec = records.get(deal_id)
        if rec is None:
            rec = {
                "deal_id": deal_id,
                "title": "",
                "store": "Outras",
                "price": 0.0,
                "original_price": None,
                "discount_percent": 0,
                "url": "",
                "affiliate_url": "",
                "dt_brt": None,
                "locations": set(),
                "links": {},
            }
            records[deal_id] = rec
        return rec

    # 1) Fila local (ofertas_fila.json)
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
            rec = _ensure_record(deal_id)
            rec["title"] = title
            rec["url"] = url
            rec["store"] = _normalize_store(str(item.get("source") or ""), url)
            rec["price"] = float(item.get("price") or 0)
            orig = item.get("original_price")
            rec["original_price"] = float(orig) if orig else None
            disc = int(item.get("discount_percent") or 0)
            if not disc and rec["original_price"] and rec["price"] > 0 and rec["original_price"] > rec["price"]:
                disc = round(((rec["original_price"] - rec["price"]) / rec["original_price"]) * 100)
            rec["discount_percent"] = disc
            conv = converter.convert(url, channel="site")
            rec["affiliate_url"] = conv.affiliate_url
            rec["dt_brt"] = _merge_date(rec["dt_brt"], _parse_dt_brt(str(item.get("added_at") or "")))
            rec["locations"].add("Fila")
            url_to_id[url] = deal_id

    # 2) Bancos SQLite (data/deals.db e deals.db)
    db_candidates = [root / "data" / "deals.db", root / "deals.db"]
    if cfg.db_path.resolve() not in {p.resolve() for p in db_candidates}:
        db_candidates.append(cfg.db_path)

    for db_path in db_candidates:
        if not db_path.exists():
            continue
        conn = sqlite3.connect(db_path)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "posted_deals" in tables:
                rows = conn.execute(
                    "SELECT deal_id, source, title, price, original_price, discount_percent, affiliate_url, posted_at "
                    "FROM posted_deals"
                ).fetchall()
                for deal_id, source, title, price, orig, disc, aff_url, posted_at in rows:
                    rec = _ensure_record(str(deal_id))
                    if title and not rec["title"]:
                        rec["title"] = str(title)
                    if not rec["affiliate_url"] and aff_url:
                        rec["affiliate_url"] = str(aff_url)
                    rec["store"] = _normalize_store(str(source or rec["store"]), str(aff_url or rec["url"]))
                    if price and not rec["price"]:
                        rec["price"] = float(price)
                    if orig and not rec["original_price"]:
                        rec["original_price"] = float(orig)
                    if disc and not rec["discount_percent"]:
                        rec["discount_percent"] = int(disc)
                    rec["dt_brt"] = _merge_date(rec["dt_brt"], _parse_dt_brt(str(posted_at or "")))
                    rec["locations"].add("Telegram")

            if "published_videos" in tables:
                vrows = conn.execute(
                    "SELECT deal_id, platform, remote_url, published_at FROM published_videos"
                ).fetchall()
                plat_map = {
                    "youtube": ("YouTube", "youtube"),
                    "instagram": ("Instagram", "instagram"),
                    "tiktok": ("TikTok", "tiktok"),
                    "telegram": ("Telegram", "telegram"),
                }
                for deal_id, platform, remote_url, published_at in vrows:
                    key = str(platform or "").strip().lower()
                    if key not in plat_map:
                        continue
                    loc_label, link_key = plat_map[key]
                    rec = _ensure_record(str(deal_id))
                    rec["locations"].add(loc_label)
                    if remote_url and str(remote_url).startswith("http"):
                        rec["links"][link_key] = str(remote_url)
                    if rec["dt_brt"] is None:
                        rec["dt_brt"] = _parse_dt_brt(str(published_at or ""))
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    # 3) Logs sociais (data/social_log.json e social_log.json)
    for log_path in [root / "data" / "social_log.json", root / "social_log.json"]:
        social = _load_json(log_path, {})
        if not isinstance(social, dict):
            continue
        for deal_id, entry in social.items():
            if not isinstance(entry, dict):
                continue
            rec = _ensure_record(str(deal_id))
            yt = entry.get("youtube")
            if isinstance(yt, dict):
                rec["locations"].add("YouTube")
                if str(yt.get("url") or "").startswith("http"):
                    rec["links"]["youtube"] = str(yt["url"])
                if rec["dt_brt"] is None:
                    rec["dt_brt"] = _parse_dt_brt(str(yt.get("uploaded_at") or ""))
            ig = entry.get("instagram")
            if isinstance(ig, dict):
                rec["locations"].add("Instagram")
                if str(ig.get("url") or "").startswith("http"):
                    rec["links"]["instagram"] = str(ig["url"])
                if rec["dt_brt"] is None:
                    rec["dt_brt"] = _parse_dt_brt(str(ig.get("uploaded_at") or ""))
            tt = entry.get("tiktok")
            if isinstance(tt, dict):
                rec["locations"].add("TikTok")
                if str(tt.get("url") or "").startswith("http"):
                    rec["links"]["tiktok"] = str(tt["url"])

    # 4) Páginas existentes na vitrine (site/ofertas/<slug>/index.html)
    ofertas_dir = out_site_dir / "ofertas"
    vitrine_slugs: set[str] = set()
    if ofertas_dir.exists():
        for p in ofertas_dir.iterdir():
            if p.is_dir() and (p / "index.html").exists():
                vitrine_slugs.add(p.name)

    # Normaliza lista final e agrega métricas
    items: list[dict] = []
    by_store = {s: 0 for s in STORE_ORDER}
    by_location = {loc: 0 for loc in LOCATION_ORDER}
    magalu_by_location = {loc: 0 for loc in LOCATION_ORDER}
    by_day_map: dict[str, dict] = {}

    magalu_total = 0
    magalu_today = 0
    magalu_7d = 0
    magalu_monetized = 0
    magalu_videos = 0
    total_today = 0
    total_7d = 0

    for rec in records.values():
        if not rec["title"]:
            continue
        slug = slugify(rec["title"])
        if slug in vitrine_slugs:
            rec["locations"].add("Vitrine")
            rec["links"]["vitrine"] = f"{site_url}/ofertas/{slug}/"

        store = rec["store"] if rec["store"] in STORE_ORDER else "Outras"
        dt_brt: datetime | None = rec["dt_brt"]
        day_str = dt_brt.date().isoformat() if dt_brt else "sem-data"
        dt_label = dt_brt.strftime("%d/%m/%Y %H:%M") if dt_brt else "—"
        monetized = _is_monetized(store, rec["affiliate_url"])
        locs_sorted = [loc for loc in LOCATION_ORDER if loc in rec["locations"]]

        by_store[store] = by_store.get(store, 0) + 1
        for loc in locs_sorted:
            by_location[loc] = by_location.get(loc, 0) + 1
            if store == "Magazine Luiza":
                magalu_by_location[loc] = magalu_by_location.get(loc, 0) + 1

        if day_str == today_str:
            total_today += 1
        if day_str != "sem-data" and day_str >= cutoff_7d:
            total_7d += 1

        if store == "Magazine Luiza":
            magalu_total += 1
            if day_str == today_str:
                magalu_today += 1
            if day_str != "sem-data" and day_str >= cutoff_7d:
                magalu_7d += 1
            if monetized:
                magalu_monetized += 1
            if any(loc in rec["locations"] for loc in ("YouTube", "Instagram", "TikTok")):
                magalu_videos += 1

        if day_str != "sem-data":
            day_bucket = by_day_map.get(day_str)
            if day_bucket is None:
                day_bucket = {
                    "date": day_str,
                    "label": datetime.fromisoformat(day_str).strftime("%d/%m"),
                    "total": 0,
                    "stores": {s: 0 for s in STORE_ORDER},
                    "locations": {loc: 0 for loc in LOCATION_ORDER},
                }
                by_day_map[day_str] = day_bucket
            day_bucket["total"] += 1
            day_bucket["stores"][store] = day_bucket["stores"].get(store, 0) + 1
            for loc in locs_sorted:
                day_bucket["locations"][loc] = day_bucket["locations"].get(loc, 0) + 1

        links = dict(rec["links"])
        if rec["affiliate_url"]:
            links["affiliate"] = rec["affiliate_url"]

        items.append(
            {
                "deal_id": rec["deal_id"],
                "date": day_str,
                "datetime_brt": dt_label,
                "sort_ts": dt_brt.isoformat() if dt_brt else "",
                "title": rec["title"],
                "store": store,
                "price": round(float(rec["price"]), 2),
                "original_price": round(float(rec["original_price"]), 2) if rec["original_price"] else None,
                "discount_percent": int(rec["discount_percent"]),
                "monetized": monetized,
                "locations": locs_sorted,
                "links": links,
            }
        )

    # Garante que o dia de hoje sempre apareça no gráfico mesmo se ainda estiver com 0 ofertas
    if today_str not in by_day_map:
        by_day_map[today_str] = {
            "date": today_str,
            "label": now_brt.strftime("%d/%m"),
            "total": 0,
            "stores": {s: 0 for s in STORE_ORDER},
            "locations": {loc: 0 for loc in LOCATION_ORDER},
        }

    by_day = [by_day_map[k] for k in sorted(by_day_map.keys())]
    items.sort(key=lambda x: (x["store"] != "Magazine Luiza", "" if not x["sort_ts"] else "0"), reverse=False)
    items.sort(key=lambda x: x["sort_ts"], reverse=True)

    magalu_slug = (cfg.magalu_store_slug or "").strip()
    magalu_monetized_pct = round((magalu_monetized / magalu_total) * 100) if magalu_total else 0

    yt_views_raw = _load_json(root / "data" / "youtube_views.json", {})
    yt_views = yt_views_raw if isinstance(yt_views_raw, dict) else {}
    vitrine_clicks_raw = _load_json(root / "data" / "vitrine_clicks.json", {})
    vitrine_clicks = vitrine_clicks_raw if isinstance(vitrine_clicks_raw, dict) else {}

    curation = {
        "youtube": {
            "updated_at_brt": str(yt_views.get("updated_at_brt") or ""),
            "source_mode": str(yt_views.get("source_mode") or ""),
            "total_videos": int(yt_views.get("total_videos") or 0),
            "videos_with_views": int(yt_views.get("videos_with_views") or 0),
            "total_views": int(yt_views.get("total_views") or 0),
            "avg_views": float(yt_views.get("avg_views") or 0.0),
            "median_views": float(yt_views.get("median_views") or 0.0),
            "top_videos": (yt_views.get("top_videos") or [])[:10],
            "by_category": yt_views.get("by_category") or [],
            "by_store": yt_views.get("by_store") or [],
            "by_price_band": yt_views.get("by_price_band") or [],
        },
        "clicks": {
            "updated_at_brt": str(vitrine_clicks.get("updated_at_brt") or ""),
            "source_mode": str(vitrine_clicks.get("source_mode") or "awaiting_config"),
            "ga4_enabled": bool(vitrine_clicks.get("ga4_enabled") or cfg.ga4_measurement_id),
            "worker_configured": bool(cfg.click_tracker_url),
            "total_clicks": int(vitrine_clicks.get("total_clicks") or 0),
            "last_7d_clicks": int(vitrine_clicks.get("last_7d_clicks") or 0),
            "unique_offers_clicked": int(vitrine_clicks.get("unique_offers_clicked") or 0),
            "top_offers": (vitrine_clicks.get("top_offers") or [])[:10],
            "by_store": vitrine_clicks.get("by_store") or [],
            "by_category": vitrine_clicks.get("by_category") or [],
        },
    }

    return {
        "generated_at_brt": now_brt.strftime("%d/%m/%Y %H:%M BRT"),
        "today_brt": today_str,
        "site_url": site_url,
        "summary": {
            "total_deals": len(items),
            "today_deals": total_today,
            "last_7d_deals": total_7d,
            "days_tracked": len(by_day),
            "by_store": by_store,
            "by_location": by_location,
        },
        "magalu": {
            "slug_configured": bool(magalu_slug),
            "priority_rank": (
                cfg.store_priority.index("Magazine Luiza") + 1
                if "Magazine Luiza" in cfg.store_priority
                else None
            ),
            "total": magalu_total,
            "today": magalu_today,
            "last_7d": magalu_7d,
            "monetized": magalu_monetized,
            "monetized_pct": magalu_monetized_pct,
            "videos": magalu_videos,
            "by_location": magalu_by_location,
        },
        "curation": curation,
        "by_day": by_day,
        "items": items,
    }


def _render_dashboard_html(data: dict) -> str:
    payload_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    generated_at = html.escape(data["generated_at_brt"])
    site_url = html.escape(data["site_url"])
    mg = data["magalu"]
    sm = data["summary"]

    alert_html = ""
    if mg["today"] == 0:
        if mg["total"] == 0:
            msg = (
                "Nenhuma oferta da <strong>Magazine Luiza</strong> foi encontrada ainda na fila ou no banco. "
                "A Magalu já está configurada como <strong>prioridade #1</strong> no pipeline — "
                "adicione produtos da Magalu em <code>ofertas_fila.json</code> (ou via feed RSS) para começar a medir hoje."
            )
        else:
            msg = (
                f"<strong>0 ofertas da Magazine Luiza hoje</strong> (total histórico: {mg['total']}). "
                "Adicione ofertas da Magalu hoje para manter o volume diário."
            )
        alert_html = f'<div class="alert-banner">⚠️ {msg}</div>'

    slug_badge = (
        '<span class="pill pill-ok">Magazine Você ativo ✓</span>'
        if mg["slug_configured"]
        else '<span class="pill pill-warn">MAGALU_STORE_SLUG ausente</span>'
    )
    prio_text = f"Prioridade #{mg['priority_rank']}" if mg["priority_rank"] else "Sem prioridade"

    cur = data.get("curation") or {}
    yt_c = cur.get("youtube") or {}
    ck_c = cur.get("clicks") or {}
    best_cat = (yt_c.get("by_category") or [{}])[0]
    best_cat_name = html.escape(str(best_cat.get("category") or "—"))
    best_cat_avg = best_cat.get("avg_views", 0)

    yt_top_rows = ""
    for idx, v in enumerate(yt_c.get("top_videos") or [], start=1):
        v_title = html.escape(str(v.get("title") or v.get("video_id") or "")[:68])
        v_url = html.escape(str(v.get("youtube_url") or "#"))
        v_store = html.escape(str(v.get("store") or "Outras"))
        v_cat = html.escape(str(v.get("category_label") or "—"))
        v_views = int(v.get("views") or 0)
        v_price = float(v.get("price") or 0)
        price_txt = f"R$ {v_price:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if v_price > 0 else "—"
        yt_top_rows += (
            f'<tr><td>{idx}</td><td><a href="{v_url}" target="_blank" rel="noopener"><strong>{v_title}</strong></a>'
            f'<div class="sub">{v_store} · {v_cat} · {price_txt}</div></td>'
            f'<td style="text-align:right;font-weight:700;color:#4ade80">{v_views:,}</td></tr>'
        ).replace(",", ".")
    if not yt_top_rows:
        yt_top_rows = '<tr><td colspan="3" class="empty">Rode <code>python youtube_analytics.py</code> para coletar as views dos Shorts.</td></tr>'

    cat_rows = ""
    for c in yt_c.get("by_category") or []:
        c_name = html.escape(str(c.get("category") or "—"))
        cat_rows += (
            f"<tr><td><strong>{c_name}</strong></td>"
            f"<td style='text-align:right'>{int(c.get('videos') or 0)}</td>"
            f"<td style='text-align:right'>{int(c.get('total_views') or 0)}</td>"
            f"<td style='text-align:right;font-weight:700;color:#60a5fa'>{c.get('avg_views', 0)}</td></tr>"
        )
    if not cat_rows:
        cat_rows = '<tr><td colspan="4" class="empty">Sem dados de categoria ainda.</td></tr>'

    band_rows = ""
    for b in yt_c.get("by_price_band") or []:
        b_name = html.escape(str(b.get("band") or "—"))
        band_rows += (
            f"<tr><td>{b_name}</td>"
            f"<td style='text-align:right'>{int(b.get('videos') or 0)}</td>"
            f"<td style='text-align:right;font-weight:700;color:#facc15'>{b.get('avg_views', 0)}</td></tr>"
        )
    if not band_rows:
        band_rows = '<tr><td colspan="3" class="empty">Sem dados por faixa de preço.</td></tr>'

    click_rows = ""
    for idx, o in enumerate(ck_c.get("top_offers") or [], start=1):
        o_title = html.escape(str(o.get("title") or o.get("slug") or "")[:68])
        o_store = html.escape(str(o.get("store") or "Outras"))
        o_cat = html.escape(str(o.get("category") or "—"))
        o_clicks = int(o.get("clicks") or 0)
        click_rows += (
            f"<tr><td>{idx}</td><td><strong>{o_title}</strong>"
            f"<div class='sub'>{o_store} · {o_cat}</div></td>"
            f"<td style='text-align:right;font-weight:700;color:#38bdf8'>{o_clicks}</td></tr>"
        )
    if not click_rows:
        if ck_c.get("worker_configured"):
            click_msg = "Rastreador ativo na vitrine — aguardando primeiros cliques reais."
        elif ck_c.get("ga4_enabled"):
            click_msg = "GA4 ativo na vitrine (evento <code>deal_click</code>). Para ver cliques aqui no painel, ative o Worker em <code>workers/click-tracker/</code> ou importe CSV em <code>data/clicks_import.csv</code>."
        else:
            click_msg = "Rastreamento pronto na vitrine. Configure <code>CLICK_TRACKER_URL</code> (Worker gratuito em <code>workers/click-tracker/</code>) ou <code>GA4_MEASUREMENT_ID</code> para começar a medir cliques por produto."
        click_rows = f'<tr><td colspan="3" class="empty">{click_msg}</td></tr>'

    curation_section_html = f"""
    <section class="panel" style="margin-bottom:16px">
      <div class="magalu-hero-head">
        <div>
          <strong style="font-size:1.05rem">🎯 Curadoria: O que dá View (YouTube) &amp; O que dá Clique (Vitrine)</strong>
          <div class="sub">Views atualizadas em: {html.escape(str(yt_c.get('updated_at_brt') or 'não coletado'))} · Cliques: {html.escape(str(ck_c.get('source_mode') or 'awaiting_config'))}</div>
        </div>
      </div>
      <div class="kpi-grid" style="margin-bottom:14px">
        <div class="kpi">
          <div class="kpi-label">Views Totais (YouTube)</div>
          <div class="kpi-val" style="color:#4ade80">{int(yt_c.get('total_views') or 0)}</div>
          <div class="kpi-sub">{int(yt_c.get('videos_with_views') or 0)}/{int(yt_c.get('total_videos') or 0)} Shorts medidos</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Média / Mediana por Short</div>
          <div class="kpi-val">{yt_c.get('avg_views', 0)}</div>
          <div class="kpi-sub">Mediana: {yt_c.get('median_views', 0)} views</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Melhor Categoria (Views)</div>
          <div class="kpi-val" style="font-size:1.05rem;color:#60a5fa">{best_cat_name}</div>
          <div class="kpi-sub">Média: {best_cat_avg} views/vídeo</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Cliques na Vitrine</div>
          <div class="kpi-val" style="color:#38bdf8">{int(ck_c.get('total_clicks') or 0)}</div>
          <div class="kpi-sub">Últimos 7d: {int(ck_c.get('last_7d_clicks') or 0)} · {int(ck_c.get('unique_offers_clicked') or 0)} ofertas</div>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px">
        <div>
          <div class="count-note"><strong>🏆 Top 10 Shorts com mais Views</strong></div>
          <div style="overflow-x:auto">
            <table>
              <thead><tr><th>#</th><th>Produto / Short</th><th style="text-align:right">Views</th></tr></thead>
              <tbody>{yt_top_rows}</tbody>
            </table>
          </div>
        </div>
        <div style="display:flex;flex-direction:column;gap:14px">
          <div>
            <div class="count-note"><strong>📂 Desempenho por Categoria (YouTube)</strong></div>
            <div style="overflow-x:auto">
              <table>
                <thead><tr><th>Categoria</th><th style="text-align:right">Vídeos</th><th style="text-align:right">Total</th><th style="text-align:right">Média</th></tr></thead>
                <tbody>{cat_rows}</tbody>
              </table>
            </div>
          </div>
          <div>
            <div class="count-note"><strong>💰 Desempenho por Faixa de Preço (YouTube)</strong></div>
            <div style="overflow-x:auto">
              <table>
                <thead><tr><th>Faixa</th><th style="text-align:right">Vídeos</th><th style="text-align:right">Média Views</th></tr></thead>
                <tbody>{band_rows}</tbody>
              </table>
            </div>
          </div>
          <div>
            <div class="count-note"><strong>🖱️ Top 10 Produtos mais Clicados na Vitrine</strong></div>
            <div style="overflow-x:auto">
              <table>
                <thead><tr><th>#</th><th>Produto</th><th style="text-align:right">Cliques</th></tr></thead>
                <tbody>{click_rows}</tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </section>
    """

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="robots" content="noindex,nofollow">
  <title>Dashboard de Métricas — Foco Magalu | Achadinhos</title>
  <style>
    :root {{
      --bg: #0b1220;
      --panel: #111a2e;
      --panel-2: #17233d;
      --border: #243352;
      --text: #e6edf7;
      --muted: #93a4bf;
      --magalu: #0086ff;
      --magalu-glow: rgba(0, 134, 255, 0.22);
      --ml: #facc15;
      --amazon: #f97316;
      --shopee: #ef4444;
      --other: #64748b;
      --ok: #22c55e;
      --warn: #f59e0b;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }}
    a {{ color: #60a5fa; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .wrap {{ max-width: 1280px; margin: 0 auto; padding: 20px 16px 48px; }}
    header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 18px;
      padding-bottom: 14px;
      border-bottom: 1px solid var(--border);
    }}
    h1 {{ margin: 0; font-size: 1.45rem; display: flex; align-items: center; gap: 10px; }}
    .sub {{ color: var(--muted); font-size: 0.88rem; margin-top: 4px; }}
    .top-actions {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }}
    .btn {{
      background: var(--panel-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 12px;
      font-size: 0.85rem;
      cursor: pointer;
      font-weight: 600;
    }}
    .btn:hover {{ border-color: var(--magalu); }}
    .btn-magalu {{
      background: var(--magalu);
      color: #fff;
      border-color: var(--magalu);
    }}
    .btn-magalu.active, .btn.active {{
      box-shadow: 0 0 0 2px var(--magalu-glow);
      border-color: #60a5fa;
    }}
    .pill {{
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 0.76rem;
      font-weight: 600;
    }}
    .pill-ok {{ background: rgba(34,197,94,0.16); color: #4ade80; border: 1px solid rgba(34,197,94,0.35); }}
    .pill-warn {{ background: rgba(245,158,11,0.16); color: #fbbf24; border: 1px solid rgba(245,158,11,0.35); }}
    .pill-magalu {{ background: rgba(0,134,255,0.2); color: #60b3ff; border: 1px solid rgba(0,134,255,0.45); }}
    .alert-banner {{
      background: rgba(245, 158, 11, 0.12);
      border: 1px solid rgba(245, 158, 11, 0.4);
      color: #fde68a;
      padding: 12px 14px;
      border-radius: 10px;
      margin-bottom: 18px;
      font-size: 0.9rem;
    }}
    .alert-banner code {{
      background: rgba(0,0,0,0.35);
      padding: 2px 6px;
      border-radius: 4px;
      color: #fff;
    }}
    .section-title {{
      font-size: 1rem;
      font-weight: 700;
      margin: 22px 0 10px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
    }}
    .magalu-hero {{
      background: linear-gradient(135deg, rgba(0,134,255,0.18), rgba(17,26,46,0.95) 60%);
      border: 1px solid rgba(0,134,255,0.45);
      border-radius: 14px;
      padding: 16px;
      margin-bottom: 18px;
    }}
    .magalu-hero-head {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 12px;
    }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(155px, 1fr));
      gap: 10px;
    }}
    .kpi {{
      background: rgba(11, 18, 32, 0.65);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px;
    }}
    .kpi-label {{ color: var(--muted); font-size: 0.78rem; }}
    .kpi-val {{ font-size: 1.5rem; font-weight: 800; margin-top: 2px; }}
    .kpi-sub {{ color: var(--muted); font-size: 0.75rem; margin-top: 2px; }}
    .panel {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 16px;
      margin-bottom: 18px;
    }}
    .chart-controls {{ display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }}
    .legend {{ display: flex; gap: 12px; flex-wrap: wrap; font-size: 0.8rem; color: var(--muted); margin: 10px 0 6px; }}
    .legend span {{ display: inline-flex; align-items: center; gap: 5px; }}
    .dot {{ width: 10px; height: 10px; border-radius: 3px; display: inline-block; }}
    .chart-wrap {{
      overflow-x: auto;
      padding: 10px 4px 4px;
    }}
    .bars {{
      display: flex;
      align-items: flex-end;
      gap: 8px;
      min-height: 210px;
      padding-top: 24px;
      border-bottom: 1px solid var(--border);
    }}
    .bar-col {{
      flex: 1 0 38px;
      max-width: 64px;
      display: flex;
      flex-direction: column;
      align-items: center;
      cursor: pointer;
      position: relative;
    }}
    .bar-col:hover .bar-stack {{ filter: brightness(1.15); }}
    .bar-col.selected .bar-date {{ color: #60b3ff; font-weight: 800; }}
    .bar-total {{
      font-size: 0.74rem;
      color: var(--muted);
      margin-bottom: 4px;
      font-weight: 700;
    }}
    .bar-stack {{
      width: 100%;
      max-width: 38px;
      display: flex;
      flex-direction: column-reverse;
      border-radius: 6px 6px 0 0;
      overflow: hidden;
      min-height: 3px;
      background: #1e293b;
    }}
    .bar-seg {{ width: 100%; transition: height 0.2s ease; }}
    .bar-date {{
      font-size: 0.72rem;
      color: var(--muted);
      margin-top: 6px;
      white-space: nowrap;
    }}
    .loc-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(165px, 1fr));
      gap: 10px;
    }}
    .loc-card {{
      background: var(--panel-2);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px;
      cursor: pointer;
      transition: border-color 0.15s, transform 0.15s;
    }}
    .loc-card:hover {{ border-color: var(--magalu); transform: translateY(-1px); }}
    .loc-card.active {{ border-color: var(--magalu); box-shadow: 0 0 0 2px var(--magalu-glow); }}
    .loc-name {{ font-weight: 700; font-size: 0.92rem; display: flex; justify-content: space-between; }}
    .loc-num {{ font-size: 1.4rem; font-weight: 800; margin: 4px 0 2px; }}
    .loc-mg {{ font-size: 0.78rem; color: #60b3ff; font-weight: 600; }}
    .filters {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 12px;
      align-items: center;
    }}
    .filters select, .filters input {{
      background: var(--panel-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 10px;
      font-size: 0.85rem;
    }}
    .filters input {{ flex: 1 1 220px; }}
    .table-wrap {{ overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.85rem; }}
    th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); vertical-align: top; }}
    th {{ color: var(--muted); font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.03em; }}
    tr:hover td {{ background: rgba(255,255,255,0.02); }}
    .store-tag {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 6px;
      font-size: 0.75rem;
      font-weight: 700;
      white-space: nowrap;
    }}
    .st-magalu {{ background: rgba(0,134,255,0.22); color: #60b3ff; border: 1px solid rgba(0,134,255,0.5); }}
    .st-ml {{ background: rgba(250,204,21,0.16); color: #fde047; }}
    .st-amazon {{ background: rgba(249,115,22,0.18); color: #fdba74; }}
    .st-shopee {{ background: rgba(239,68,68,0.18); color: #fca5a5; }}
    .st-other {{ background: rgba(100,116,139,0.22); color: #cbd5e1; }}
    .loc-badges {{ display: flex; flex-wrap: wrap; gap: 4px; }}
    .loc-badge {{
      display: inline-block;
      padding: 2px 7px;
      border-radius: 5px;
      font-size: 0.72rem;
      font-weight: 600;
      background: #1e293b;
      color: #cbd5e1;
      border: 1px solid #334155;
    }}
    a.loc-badge:hover {{ border-color: #60a5fa; color: #fff; text-decoration: none; }}
    .loc-Vitrine {{ background: rgba(0,134,255,0.18); color: #7dd3fc; border-color: rgba(0,134,255,0.4); }}
    .loc-Telegram {{ background: rgba(56,189,248,0.16); color: #38bdf8; }}
    .loc-YouTube {{ background: rgba(239,68,68,0.18); color: #fca5a5; }}
    .loc-Instagram {{ background: rgba(236,72,153,0.18); color: #f9a8d4; }}
    .loc-TikTok {{ background: rgba(45,212,191,0.16); color: #5eead4; }}
    .loc-Fila {{ background: rgba(148,163,184,0.16); color: #cbd5e1; }}
    .empty {{ text-align: center; padding: 28px; color: var(--muted); }}
    .count-note {{ color: var(--muted); font-size: 0.82rem; margin-bottom: 8px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>📊 Métricas de Ofertas — Foco Magalu</h1>
        <div class="sub">Atualizado em {generated_at} · {sm['total_deals']} ofertas rastreadas em {sm['days_tracked']} dia(s)</div>
      </div>
      <div class="top-actions">
        <button id="btnOnlyMagalu" class="btn btn-magalu" type="button">🔵 Focar só Magalu</button>
        <a class="btn" href="{site_url}" target="_blank" rel="noopener">🛍️ Abrir Vitrine</a>
      </div>
    </header>

    {alert_html}

    <section class="magalu-hero">
      <div class="magalu-hero-head">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
          <strong style="font-size:1.05rem">🔵 Destaque Magazine Luiza (Magalu)</strong>
          <span class="pill pill-magalu">{prio_text}</span>
          {slug_badge}
        </div>
        <span class="sub">UTMs ativas nos links da vitrine/canais (<code>utm_campaign=magalu</code>)</span>
      </div>
      <div class="kpi-grid">
        <div class="kpi">
          <div class="kpi-label">Magalu Hoje</div>
          <div class="kpi-val" style="color:#60b3ff">{mg['today']}</div>
          <div class="kpi-sub">Total geral hoje: {sm['today_deals']}</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Magalu (7 dias)</div>
          <div class="kpi-val">{mg['last_7d']}</div>
          <div class="kpi-sub">Total geral 7d: {sm['last_7d_deals']}</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Magalu Total</div>
          <div class="kpi-val">{mg['total']}</div>
          <div class="kpi-sub">de {sm['total_deals']} ofertas</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Links Monetizados</div>
          <div class="kpi-val">{mg['monetized_pct']}%</div>
          <div class="kpi-sub">{mg['monetized']} com Magazine Você</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Vídeos Magalu</div>
          <div class="kpi-val">{mg['videos']}</div>
          <div class="kpi-sub">YT / IG / TikTok</div>
        </div>
      </div>
    </section>
    {curation_section_html}

    <section class="panel">
      <div class="section-title" style="margin-top:0">
        <span>📅 Ofertas por Dia (clique numa barra para filtrar o dia)</span>
        <div class="chart-controls">
          <button class="btn range-btn" data-days="7" type="button">7 dias</button>
          <button class="btn range-btn active" data-days="14" type="button">14 dias</button>
          <button class="btn range-btn" data-days="30" type="button">30 dias</button>
          <button class="btn range-btn" data-days="0" type="button">Tudo</button>
        </div>
      </div>
      <div class="legend">
        <span><i class="dot" style="background:var(--magalu)"></i>Magazine Luiza</span>
        <span><i class="dot" style="background:var(--ml)"></i>Mercado Livre</span>
        <span><i class="dot" style="background:var(--amazon)"></i>Amazon</span>
        <span><i class="dot" style="background:var(--shopee)"></i>Shopee</span>
        <span><i class="dot" style="background:var(--other)"></i>Outras</span>
      </div>
      <div class="chart-wrap">
        <div id="dailyChart" class="bars"></div>
      </div>
    </section>

    <section class="panel">
      <div class="section-title" style="margin-top:0">
        <span>📍 Onde estão as ofertas (clique para filtrar por local)</span>
        <button id="btnClearLoc" class="btn" type="button">Mostrar todos os locais</button>
      </div>
      <div id="locGrid" class="loc-grid"></div>
    </section>

    <section class="panel">
      <div class="section-title" style="margin-top:0">
        <span>📋 Ofertas por Dia e Local</span>
        <button id="btnResetFilters" class="btn" type="button">Limpar filtros</button>
      </div>
      <div class="filters">
        <select id="fStore">
          <option value="all">Todas as lojas</option>
          <option value="Magazine Luiza">🔵 Magazine Luiza</option>
          <option value="Mercado Livre">Mercado Livre</option>
          <option value="Amazon">Amazon</option>
          <option value="Shopee">Shopee</option>
          <option value="Outras">Outras</option>
        </select>
        <select id="fLoc">
          <option value="all">Todos os locais</option>
          <option value="Vitrine">Vitrine</option>
          <option value="Fila">Fila</option>
          <option value="Telegram">Telegram</option>
          <option value="YouTube">YouTube</option>
          <option value="Instagram">Instagram</option>
          <option value="TikTok">TikTok</option>
        </select>
        <select id="fDay">
          <option value="all">Todos os dias</option>
        </select>
        <input id="fQuery" type="search" placeholder="Buscar produto...">
      </div>
      <div id="countNote" class="count-note"></div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Data (BRT)</th>
              <th>Produto</th>
              <th>Loja</th>
              <th>Preço</th>
              <th>Locais onde está</th>
              <th>Afiliado</th>
            </tr>
          </thead>
          <tbody id="dealsTbody"></tbody>
        </table>
      </div>
    </section>
  </div>

  <script>
    const DATA = {payload_json};
    const STORE_COLORS = {{
      "Magazine Luiza": "var(--magalu)",
      "Mercado Livre": "var(--ml)",
      "Amazon": "var(--amazon)",
      "Shopee": "var(--shopee)",
      "Outras": "var(--other)"
    }};
    const STORE_ORDER = ["Magazine Luiza", "Mercado Livre", "Amazon", "Shopee", "Outras"];
    const LOC_ICONS = {{
      "Vitrine": "🛍️",
      "Fila": "🗂️",
      "Telegram": "📲",
      "YouTube": "▶️",
      "Instagram": "📸",
      "TikTok": "🎵"
    }};

    let state = {{
      daysWindow: 14,
      store: "all",
      loc: "all",
      day: "all",
      query: ""
    }};

    const fStore = document.getElementById("fStore");
    const fLoc = document.getElementById("fLoc");
    const fDay = document.getElementById("fDay");
    const fQuery = document.getElementById("fQuery");
    const btnOnlyMagalu = document.getElementById("btnOnlyMagalu");

    function populateDays() {{
      const days = [...DATA.by_day].reverse();
      days.forEach(d => {{
        const opt = document.createElement("option");
        opt.value = d.date;
        opt.textContent = `${{d.label}} (${{d.date}}) — ${{d.total}} oferta(s)`;
        fDay.appendChild(opt);
      }});
    }}

    function renderLocations() {{
      const grid = document.getElementById("locGrid");
      grid.innerHTML = "";
      Object.keys(LOC_ICONS).forEach(loc => {{
        const total = DATA.summary.by_location[loc] || 0;
        const mg = DATA.magalu.by_location[loc] || 0;
        const card = document.createElement("div");
        card.className = "loc-card" + (state.loc === loc ? " active" : "");
        card.innerHTML = `
          <div class="loc-name"><span>${{LOC_ICONS[loc]}} ${{loc}}</span></div>
          <div class="loc-num">${{total}}</div>
          <div class="loc-mg">Magalu: ${{mg}}</div>
        `;
        card.onclick = () => {{
          state.loc = (state.loc === loc) ? "all" : loc;
          fLoc.value = state.loc;
          renderAll();
        }};
        grid.appendChild(card);
      }});
    }}

    function renderChart() {{
      const chart = document.getElementById("dailyChart");
      chart.innerHTML = "";
      let days = DATA.by_day;
      if (state.daysWindow > 0 && days.length > state.daysWindow) {{
        days = days.slice(-state.daysWindow);
      }}
      const onlyMg = state.store === "Magazine Luiza";
      const totals = days.map(d => onlyMg ? (d.stores["Magazine Luiza"] || 0) : d.total);
      const maxVal = Math.max(1, ...totals);

      days.forEach((d, idx) => {{
        const val = totals[idx];
        const col = document.createElement("div");
        col.className = "bar-col" + (state.day === d.date ? " selected" : "");
        const breakdown = STORE_ORDER
          .filter(s => (d.stores[s] || 0) > 0)
          .map(s => `${{s}}: ${{d.stores[s]}}`)
          .join(" | ");
        col.title = `${{d.date}} — Total: ${{d.total}}${{breakdown ? " (" + breakdown + ")" : ""}}`;

        const heightPx = Math.round((val / maxVal) * 160);
        let segs = "";
        if (onlyMg) {{
          segs = `<div class="bar-seg" style="height:${{heightPx}}px;background:var(--magalu)"></div>`;
        }} else {{
          STORE_ORDER.forEach(s => {{
            const c = d.stores[s] || 0;
            if (c > 0) {{
              const segH = Math.max(3, Math.round((c / maxVal) * 160));
              segs += `<div class="bar-seg" style="height:${{segH}}px;background:${{STORE_COLORS[s]}}"></div>`;
            }}
          }});
        }}

        col.innerHTML = `
          <div class="bar-total">${{val}}</div>
          <div class="bar-stack" style="height:${{Math.max(3, heightPx)}}px">${{segs}}</div>
          <div class="bar-date">${{d.label}}</div>
        `;
        col.onclick = () => {{
          state.day = (state.day === d.date) ? "all" : d.date;
          fDay.value = state.day;
          renderAll();
        }};
        chart.appendChild(col);
      }});
    }}

    function storeClass(store) {{
      if (store === "Magazine Luiza") return "st-magalu";
      if (store === "Mercado Livre") return "st-ml";
      if (store === "Amazon") return "st-amazon";
      if (store === "Shopee") return "st-shopee";
      return "st-other";
    }}

    function fmtPrice(v) {{
      if (!v) return "—";
      return "R$ " + Number(v).toFixed(2).replace(".", ",");
    }}

    function esc(s) {{
      return String(s || "").replace(/[&<>"']/g, m => ({{
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      }}[m]));
    }}

    function renderTable() {{
      const tbody = document.getElementById("dealsTbody");
      const q = state.query.trim().toLowerCase();
      const filtered = DATA.items.filter(it => {{
        if (state.store !== "all" && it.store !== state.store) return false;
        if (state.loc !== "all" && !it.locations.includes(state.loc)) return false;
        if (state.day !== "all" && it.date !== state.day) return false;
        if (q && !it.title.toLowerCase().includes(q)) return false;
        return true;
      }});

      document.getElementById("countNote").textContent =
        `Mostrando ${{Math.min(filtered.length, 200)}} de ${{filtered.length}} oferta(s) filtrada(s)`;

      if (!filtered.length) {{
        tbody.innerHTML = `<tr><td colspan="6" class="empty">Nenhuma oferta encontrada para os filtros atuais.</td></tr>`;
        return;
      }}

      tbody.innerHTML = filtered.slice(0, 200).map(it => {{
        const locHtml = it.locations.map(loc => {{
          const key = loc.toLowerCase();
          const href = it.links[key];
          if (href) {{
            return `<a class="loc-badge loc-${{loc}}" href="${{esc(href)}}" target="_blank" rel="noopener">${{LOC_ICONS[loc] || ""}} ${{loc}}</a>`;
          }}
          return `<span class="loc-badge loc-${{loc}}">${{LOC_ICONS[loc] || ""}} ${{loc}}</span>`;
        }}).join("");

        const affHtml = it.links.affiliate
          ? `<a href="${{esc(it.links.affiliate)}}" target="_blank" rel="nofollow sponsored noopener">${{it.monetized ? "✅ Monetizado" : "⚠️ Sem tag"}}</a>`
          : "—";

        const disc = it.discount_percent ? ` <span class="pill pill-ok">-${{it.discount_percent}}%</span>` : "";

        return `
          <tr>
            <td style="white-space:nowrap">${{esc(it.datetime_brt)}}</td>
            <td><strong>${{esc(it.title)}}</strong></td>
            <td><span class="store-tag ${{storeClass(it.store)}}">${{esc(it.store)}}</span></td>
            <td style="white-space:nowrap">${{fmtPrice(it.price)}}${{disc}}</td>
            <td><div class="loc-badges">${{locHtml || "—"}}</div></td>
            <td style="white-space:nowrap">${{affHtml}}</td>
          </tr>
        `;
      }}).join("");
    }}

    function renderAll() {{
      btnOnlyMagalu.classList.toggle("active", state.store === "Magazine Luiza");
      btnOnlyMagalu.textContent = state.store === "Magazine Luiza" ? "🔵 Mostrando só Magalu (voltar)" : "🔵 Focar só Magalu";
      renderLocations();
      renderChart();
      renderTable();
    }}

    fStore.onchange = () => {{ state.store = fStore.value; renderAll(); }};
    fLoc.onchange = () => {{ state.loc = fLoc.value; renderAll(); }};
    fDay.onchange = () => {{ state.day = fDay.value; renderAll(); }};
    fQuery.oninput = () => {{ state.query = fQuery.value; renderTable(); }};

    btnOnlyMagalu.onclick = () => {{
      state.store = state.store === "Magazine Luiza" ? "all" : "Magazine Luiza";
      fStore.value = state.store;
      renderAll();
    }};

    document.getElementById("btnClearLoc").onclick = () => {{
      state.loc = "all";
      fLoc.value = "all";
      renderAll();
    }};

    document.getElementById("btnResetFilters").onclick = () => {{
      state = {{ daysWindow: state.daysWindow, store: "all", loc: "all", day: "all", query: "" }};
      fStore.value = "all";
      fLoc.value = "all";
      fDay.value = "all";
      fQuery.value = "";
      renderAll();
    }};

    document.querySelectorAll(".range-btn").forEach(btn => {{
      btn.onclick = () => {{
        document.querySelectorAll(".range-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        state.daysWindow = Number(btn.dataset.days);
        renderChart();
      }};
    }});

    populateDays();
    renderAll();
  </script>
</body>
</html>
"""


def build_metrics_dashboard(
    base_dir: Path | None = None,
    site_dir: Path | None = None,
    settings: Settings | None = None,
    output_path: Path | None = None,
) -> tuple[Path, dict]:
    """Gera o dashboard privado local em output/dashboard_metricas.html e data/metrics_summary.json."""
    root = (base_dir or BASE_DIR).resolve()
    cfg = settings or Settings.from_env()
    out_site_dir = (site_dir or (root / "site")).resolve()

    data = collect_metrics_data(base_dir=root, site_dir=out_site_dir, settings=cfg)

    html_path = (output_path or (root / "output" / "dashboard_metricas.html")).resolve()
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(_render_dashboard_html(data), encoding="utf-8")

    summary_path = root / "data" / "metrics_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_payload = {
        "generated_at_brt": data["generated_at_brt"],
        "today_brt": data["today_brt"],
        "summary": data["summary"],
        "magalu": data["magalu"],
        "curation": data["curation"],
        "last_7_days": data["by_day"][-7:],
    }
    summary_path.write_text(json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return html_path, data


if __name__ == "__main__":
    path, payload = build_metrics_dashboard()
    mg = payload["magalu"]
    sm = payload["summary"]
    print(
        f"[Dashboard] Gerado em: {path} | Total: {sm['total_deals']} oferta(s) | "
        f"Magalu: {mg['total']} (hoje: {mg['today']})"
    )
