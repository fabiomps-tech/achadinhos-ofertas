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


def _ensure_label(name: str = "daily-report") -> None:
    requests.post(
        f"{API}/labels",
        headers=HEADERS,
        json={"name": name, "color": "0e8a16", "description": "Relatório diário automático"},
        timeout=TIMEOUT,
    )


def _today_issue_exists(date_brt: str) -> bool:
    r = requests.get(
        f"{API}/issues",
        headers=HEADERS,
        params={"state": "all", "labels": "daily-report", "per_page": 10},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    return any(date_brt in (issue.get("title") or "") for issue in r.json())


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
        attention.append("Nenhum Short enviado ao YouTube hoje")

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
            f"- Vitrine ({SITE_URL}): HTTP {site_status}",
            f"- Rede pausada: {'SIM ⚠️' if paused_info else 'Nenhuma'}",
            "",
            "### Pontos de atenção",
        ]
    )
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
    if _today_issue_exists(date_brt):
        print(f"[report] Issue de {date_brt} já existe; não duplicando.")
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
