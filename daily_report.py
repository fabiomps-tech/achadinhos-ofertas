"""Relatório diário automático (sem IA) das últimas 24 h para Achadinhos Brasil."""

from __future__ import annotations

import json
import os
import sqlite3
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

import metrics_cloud as mc

BRT_TZ = ZoneInfo("America/Sao_Paulo")
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
REPO = os.getenv("GITHUB_REPOSITORY", "fabiomps-tech/achadinhos-ofertas").strip()
TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
SITE_URL = (os.getenv("SITE_URL") or "https://achadinhos-ofertas-7316.pages.dev").strip().rstrip("/")
API = f"https://api.github.com/repos/{REPO}"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "achadinhos-daily-report/1.0",
    **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
}
TIMEOUT = 25


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return default


QUEUE_STALE_HOURS = 12


def _parse_added_at(value) -> datetime | None:
    """Lê um added_at ISO (com ou sem fuso; sem fuso = UTC). Inválido -> None."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _queue_freshness(queue, now_utc: datetime) -> tuple[datetime | None, float | None]:
    """Devolve (added_at mais recente da fila em UTC, idade em horas)."""
    latest: datetime | None = None
    for item in queue if isinstance(queue, list) else []:
        if not isinstance(item, dict):
            continue
        dt = _parse_added_at(item.get("added_at"))
        if dt and (latest is None or dt > latest):
            latest = dt
    if latest is None:
        return None, None
    return latest, (now_utc - latest).total_seconds() / 3600


def _queue_stale_attention(
    queue, now_utc: datetime, max_hours: float = QUEUE_STALE_HOURS
) -> str | None:
    """Ponto de atenção quando a fila (data/ofertas_fila.json) parou de receber ofertas."""
    latest, age_h = _queue_freshness(queue, now_utc)
    if latest is None:
        return (
            "Fila parada: `data/ofertas_fila.json` não tem nenhuma oferta com `added_at` válido "
            "(as tarefas de abastecimento não estão gravando)"
        )
    if age_h is not None and age_h > max_hours:
        when = latest.astimezone(BRT_TZ).strftime("%d/%m %H:%M")
        return (
            f"Fila parada: a oferta mais recente de `data/ofertas_fila.json` foi adicionada em {when} BRT "
            f"(há {age_h:.0f} h, limite {max_hours:.0f} h) — confira as tarefas de abastecimento"
        )
    return None


def _workflow_stats(workflow_file: str, cutoff_utc: datetime) -> tuple[int, int, list[str]]:
    r = requests.get(f"{API}/actions/workflows/{workflow_file}/runs", headers=HEADERS, timeout=TIMEOUT, params={"per_page": 30})
    r.raise_for_status()
    ok = 0
    fail = 0
    fail_urls: list[str] = []
    for run in r.json().get("workflow_runs", []):
        created = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
        if created < cutoff_utc or run.get("status") != "completed":
            continue
        if run.get("conclusion") == "success":
            ok += 1
        elif run.get("conclusion") in {"failure", "timed_out"}:
            fail += 1
            fail_urls.append(run["html_url"])
    return ok, fail, fail_urls


def _check_oembed(youtube_url: str) -> bool:
    try:
        r = requests.get(
            "https://www.youtube.com/oembed",
            params={"url": youtube_url, "format": "json"},
            timeout=15,
        )
        return r.status_code == 200
    except requests.RequestException:
        return False


def _check_site_http(url: str) -> int:
    try:
        r = requests.get(url, timeout=20, allow_redirects=True)
        return r.status_code
    except requests.RequestException:
        return 0


def _db_deal_counts(cutoff_utc: datetime) -> tuple[int, int]:
    db_path = DATA_DIR / "deals.db"
    if not db_path.exists():
        return 0, 0
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        total = cur.execute("SELECT COUNT(*) FROM posted_deals").fetchone()[0]
        cutoff_iso = cutoff_utc.isoformat()
        recent = cur.execute(
            "SELECT COUNT(*) FROM posted_deals WHERE posted_at >= ?", (cutoff_iso,)
        ).fetchone()[0]
        return int(total), int(recent)
    except sqlite3.Error:
        return 0, 0
    finally:
        conn.close()


def _store_by_title() -> dict[str, str]:
    db_path = DATA_DIR / "deals.db"
    if not db_path.exists():
        return {}
    conn = sqlite3.connect(db_path)
    try:
        return {t or "": s or "" for t, s in conn.execute("SELECT title, source FROM posted_deals")}
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def _deal_by_title() -> dict[str, str]:
    db_path = DATA_DIR / "deals.db"
    if not db_path.exists():
        return {}
    conn = sqlite3.connect(db_path)
    try:
        return {t or "": d or "" for t, d in conn.execute("SELECT title, deal_id FROM posted_deals")}
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def _metrics_section(now_utc: datetime) -> tuple[list[str], list[str]]:
    """Views e alcance por API oficial/página pública. Devolve (linhas, pontos de atenção)."""
    hist_path = DATA_DIR / "metrics_history.json"
    history = mc.load_history(hist_path)
    snap = mc.build_snapshot(now_utc)
    prev = mc.previous_snapshot(history, snap["date"])
    mc.save_history(hist_path, history, snap)

    lines = ["", "### Views e alcance (APIs oficiais, sem navegador)"]
    attention: list[str] = []
    vt = snap.get("vitrine", {})
    if vt.get("ok"):
        lines.append(f"- Vitrine: {vt['visits']} visitas e {vt['pageviews']} páginas vistas nas últimas 24 h")
        if vt["top_pages"]:
            lines.append("  - Páginas mais vistas: " + "; ".join(f"{p} ({n})" for p, n in vt["top_pages"][:6]))
        if vt["referrers"]:
            lines.append("  - De onde vieram: " + "; ".join(f"{h} ({n})" for h, n in vt["referrers"]))
    else:
        lines.append(f"- Vitrine: contador indisponível — {vt.get('error')}")
    yt = snap["youtube"]
    if yt.get("ok"):
        p_yt = (prev or {}).get("youtube", {}) if prev else {}
        d_views = yt["total_views"] - p_yt.get("total_views", yt["total_views"]) if p_yt.get("ok") else None
        d_subs = yt["subscribers"] - p_yt.get("subscribers", yt["subscribers"]) if p_yt.get("ok") else None
        fmt = lambda d: "" if d is None else f" ({d:+d} desde {prev['date']})"
        lines.append(f"- YouTube: {yt['total_views']} views no canal{fmt(d_views)} · {yt['subscribers']} inscritos{fmt(d_subs)} · {yt['video_count']} vídeos")
        deltas = mc.youtube_deltas(yt, prev)
        stores = _store_by_title()
        top = [v for v in deltas if v["gained"] > 0][:8]
        if top:
            lines.append("- Shorts que mais ganharam views:")
            for v in top:
                tag = "novo" if v["is_new"] else f"+{v['gained']}"
                lines.append(f"  - {v['title'][:70]} · {v['views']} views ({tag}) · loja: {mc.store_of(v['title'], stores)}")
        by_store: dict[str, list[int]] = {}
        for v in deltas:
            by_store.setdefault(mc.store_of(v["title"], stores), []).append(v["views"])
        resumo = ", ".join(f"{s}: {len(vs)} vídeos, média {sum(vs) // max(len(vs), 1)} views" for s, vs in sorted(by_store.items()))
        if resumo:
            lines.append(f"- Média por loja (últimos {len(deltas)} vídeos): {resumo}")
        ab = mc.voice_ab_summary(yt["videos"], _deal_by_title())
        if ab["A"] or ab["B"]:
            fmt_ab = lambda xs: f"{len(xs)} vídeos, média {sum(xs) // max(len(xs), 1)} views"
            lines.append(f"- Teste de voz (desde {mc.VOICE_AB_START}): Antonio {fmt_ab(ab['A'])} · Francisca {fmt_ab(ab['B'])}")
    else:
        lines.append(f"- YouTube: indisponível — {yt.get('error')}")
        attention.append(f"Métricas do YouTube indisponíveis: {yt.get('error')}")
    tg = snap["telegram"]
    lines.append(
        f"- Telegram (@{tg['channel']}): {tg['subscribers'] if tg['subscribers'] is not None else '?'} inscritos · "
        f"{tg['views_recent_posts']} views nos {tg['posts_read']} posts mais recentes"
        if tg.get("ok") else f"- Telegram: indisponível — {tg.get('error')}"
    )
    bs = snap["bluesky"]
    lines.append(
        f"- Bluesky: {bs['followers']} seguidores · {bs['posts']} posts · {bs['likes_last_100']} curtidas e {bs['reposts_last_100']} reposts nos últimos 100"
        if bs.get("ok") else f"- Bluesky: indisponível — {bs.get('error')}"
    )
    ready = mc.tiktok_ready(REPO, now_utc)
    if ready:
        lines.append(f"- Prontos para postar no TikTok (últimas 24 h, baixe no celular e use a legenda do .txt): {len(ready)}")
        for v in ready[:8]:
            lines.append(f"  - [{v['name']}]({v['video']}) · [legenda]({v['caption']})")
    lines += [
        "- TikTok e Instagram: sem leitura automática (o token do TikTok só tem permissão de upload; Instagram precisa de permissão de insights).",
        "- Vendas e comissões (Mercado Livre, Amazon, Shopee): os programas não têm API oficial de relatório; conferir nos painéis.",
    ]
    return lines, attention


def _ensure_label(name: str = "daily-report") -> None:
    requests.post(
        f"{API}/labels",
        headers=HEADERS,
        json={"name": name, "color": "0e8a16", "description": "Relatório diário automático"},
        timeout=TIMEOUT,
    )


def _today_issue(date_brt: str) -> dict | None:
    r = requests.get(
        f"{API}/issues",
        headers=HEADERS,
        params={"state": "all", "labels": "daily-report", "per_page": 10},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    return next((i for i in r.json() if date_brt in (i.get("title") or "")), None)


def _close_old_issues() -> None:
    r = requests.get(
        f"{API}/issues",
        headers=HEADERS,
        params={"state": "open", "labels": "daily-report", "per_page": 20},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    for issue in r.json():
        requests.patch(
            f"{API}/issues/{issue['number']}",
            headers=HEADERS,
            json={"state": "closed"},
            timeout=TIMEOUT,
        )


def main() -> int:
    now_utc = datetime.now(timezone.utc)
    now_brt = now_utc.astimezone(BRT_TZ)
    cutoff_utc = now_utc - timedelta(hours=24)
    date_brt = now_brt.strftime("%d/%m/%Y")
    today_utc_str = now_utc.date().isoformat()

    up_ok, up_fail, up_fail_urls = _workflow_stats("update_deals.yml", cutoff_utc)
    rm_ok, rm_fail, rm_fail_urls = _workflow_stats("render_media.yml", cutoff_utc)

    social_log = _load_json(DATA_DIR / "social_log.json", {})
    yt_today: list[tuple[str, bool]] = []
    ig_today: list[str] = []
    for entry in social_log.values() if isinstance(social_log, dict) else []:
        if not isinstance(entry, dict):
            continue
        yt = entry.get("youtube")
        if isinstance(yt, dict) and str(yt.get("uploaded_at") or "").startswith(today_utc_str):
            url = str(yt.get("url") or "")
            yt_today.append((url, _check_oembed(url) if url else False))
        ig = entry.get("instagram")
        if isinstance(ig, dict) and str(ig.get("uploaded_at") or "").startswith(today_utc_str):
            ig_today.append(str(ig.get("url") or ""))

    paused_info = _load_json(DATA_DIR / "youtube_paused.json", None)
    yt_views = _load_json(DATA_DIR / "youtube_views.json", {})
    vitrine_clicks = _load_json(DATA_DIR / "vitrine_clicks.json", {})
    total_deals, new_deals_24h = _db_deal_counts(cutoff_utc)
    site_status = _check_site_http(SITE_URL)

    attention: list[str] = []
    if up_fail:
        attention.append(f"Coleta/vitrine (`update_deals.yml`): {up_fail} falha(s) — " + ", ".join(up_fail_urls))
    if rm_fail:
        attention.append(f"Mídia (`render_media.yml`): {rm_fail} falha(s) — " + ", ".join(rm_fail_urls))
    if paused_info:
        attention.append(f"YouTube PAUSADO por trava de canal: `{paused_info.get('reason', 'ver data/youtube_paused.json')}`")
    if site_status != 200:
        attention.append(f"Vitrine ({SITE_URL}) retornou HTTP {site_status} (esperado 200)")
    if not yt_today:
        attention.append("Nenhum Short enviado ao YouTube hoje pela nuvem")
    if new_deals_24h == 0:
        attention.append("Nenhuma oferta nova entrou no banco da nuvem em 24 h (a vitrine e os Shorts ficam parados)")
    queue = _load_json(DATA_DIR / "ofertas_fila.json", [])
    queue_latest, queue_age_h = _queue_freshness(queue, now_utc)
    queue_alert = _queue_stale_attention(queue, now_utc)
    if queue_alert:
        attention.append(queue_alert)

    metric_lines, metric_attention = _metrics_section(now_utc)
    attention.extend(metric_attention)

    if attention:
        title = f"⚠️ Relatório diário {date_brt} — {len(attention)} ponto(s) de atenção"
    else:
        title = f"✅ Relatório diário {date_brt} — tudo certo"

    lines = [
        f"Relatório automático das últimas 24 h (gerado {now_brt:%d/%m %H:%M} BRT).",
        "",
        "### Resumo",
        f"- Atualização de ofertas/vitrine (`update_deals.yml`): {up_ok} sucesso(s), {up_fail} falha(s)",
        f"- Geração/envio de mídia (`render_media.yml`): {rm_ok} sucesso(s), {rm_fail} falha(s)",
        f"- Shorts no YouTube hoje (UTC): {len(yt_today)} / meta 6",
    ]
    for url, is_pub in yt_today:
        lines.append(f"  - {url} · {'público ✅ (oEmbed 200)' if is_pub else 'pendente/privado ⏳'}")
    lines.extend(
        [
            f"- Reels no Instagram hoje (UTC): {len(ig_today)} / meta 3",
            f"- Ofertas no banco (`data/deals.db`): {total_deals} total · {new_deals_24h} novas nas últimas 24 h",
            (
                f"- Fila (`data/ofertas_fila.json`): última oferta adicionada em "
                f"{queue_latest.astimezone(BRT_TZ):%d/%m %H:%M} BRT (há {queue_age_h:.0f} h)"
                if queue_latest is not None
                else "- Fila (`data/ofertas_fila.json`): sem `added_at` válido"
            ),
            f"- Vitrine ({SITE_URL}): HTTP {site_status}",
            f"- Rede pausada: {'SIM ⚠️' if paused_info else 'Nenhuma'}",
            "",
        ]
    )
    lines.extend(metric_lines)
    lines.extend(["", "### 🎯 Curadoria (Views & Cliques)"])
    if isinstance(yt_views, dict) and yt_views.get("videos_with_views"):
        lines.append(
            f"- YouTube Shorts: **{yt_views.get('total_views', 0)} views** em "
            f"{yt_views.get('videos_with_views', 0)} vídeos (média: {yt_views.get('avg_views', 0)} · mediana: {yt_views.get('median_views', 0)})"
        )
        cats = yt_views.get("by_category") or []
        if cats:
            top_cat = cats[0]
            lines.append(
                f"- Melhor categoria (views): **{top_cat.get('category')}** "
                f"(média {top_cat.get('avg_views', 0)} views em {top_cat.get('videos', 0)} vídeos)"
            )
        for v in (yt_views.get("top_videos") or [])[:3]:
            lines.append(f"  - 🏆 {v.get('views', 0)} views — {str(v.get('title') or '')[:70]} ({v.get('youtube_url', '')})")
    else:
        lines.append("- YouTube Shorts: sem coleta de views ainda (`data/youtube_views.json`).")

    if isinstance(vitrine_clicks, dict) and vitrine_clicks.get("total_clicks"):
        lines.append(
            f"- Vitrine: **{vitrine_clicks.get('total_clicks', 0)} cliques** "
            f"(últimos 7d: {vitrine_clicks.get('last_7d_clicks', 0)} · {vitrine_clicks.get('unique_offers_clicked', 0)} ofertas)"
        )
        for o in (vitrine_clicks.get("top_offers") or [])[:3]:
            lines.append(f"  - 🖱️ {o.get('clicks', 0)} cliques — {str(o.get('title') or o.get('slug') or '')[:70]}")
    else:
        mode = vitrine_clicks.get("source_mode", "awaiting_config") if isinstance(vitrine_clicks, dict) else "awaiting_config"
        lines.append(f"- Vitrine (cliques): 0 cliques sincronizados (modo: `{mode}`).")

    lines.extend(["", "### Pontos de atenção"])
    if attention:
        lines.extend(f"- {item}" for item in attention)
    else:
        lines.append("- Nenhum 🎉")

    lines.extend(
        [
            "",
            f"Painel Actions: https://github.com/{REPO}/actions · Vitrine: {SITE_URL}",
        ]
    )
    body = "\n".join(lines)
    print(body)

    if not TOKEN:
        print("[report] GITHUB_TOKEN ausente; pulando criação de Issue.")
        return 0

    _ensure_label("daily-report")
    existing = _today_issue(date_brt)
    if existing:
        # Rodada extra no mesmo dia: atualiza a issue de hoje em vez de duplicar
        r = requests.patch(
            f"{API}/issues/{existing['number']}",
            headers=HEADERS,
            json={"title": title, "body": body, "state": "open"},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        print(f"[report] Issue de {date_brt} atualizada: {existing['html_url']}")
        return 0

    _close_old_issues()
    r = requests.post(
        f"{API}/issues",
        headers=HEADERS,
        json={"title": title, "body": body, "labels": ["daily-report"]},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    print(f"[report] Issue criada: {r.json()['html_url']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
