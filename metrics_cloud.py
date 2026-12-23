"""Coleta de métricas na nuvem, só por APIs oficiais ou páginas públicas (sem login, sem navegador).

Usado pelo daily_report.py no GitHub Actions. Cada coletor devolve um dicionário e nunca levanta
exceção: se uma fonte falhar, o relatório segue com "indisponível" e o motivo.

Fontes:
- YouTube: Data API v3 com chave de API (YT_API_KEY) e o ID do canal (YT_CHANNEL_ID).
- Telegram: página pública https://t.me/s/<canal> (views por post do próprio canal).
- Bluesky: API pública do AppView (getProfile/getAuthorFeed), sem senha.
- Vendas e comissões (Mercado Livre, Amazon, Shopee): não há API oficial de relatório de
  afiliado; ficam fora da coleta automática e o relatório diz isso.

O histórico fica em data/metrics_history.json (um registro por dia, últimos 60 dias), para
calcular a variação em relação ao dia anterior.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

TIMEOUT = 20
YT_API = "https://www.googleapis.com/youtube/v3"
BSKY_API = "https://public.api.bsky.app/xrpc"
HISTORY_DAYS = 60


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


# ---------------------------------------------------------------- YouTube
def collect_youtube(api_key: str | None = None, channel_id: str | None = None, max_videos: int = 50) -> dict:
    api_key = (api_key if api_key is not None else _env("YT_API_KEY")).strip()
    channel_id = (channel_id if channel_id is not None else _env("YT_CHANNEL_ID")).strip()
    if not api_key or not channel_id:
        return {"ok": False, "error": "YT_API_KEY ou YT_CHANNEL_ID ausente nos Secrets"}
    try:
        r = requests.get(
            f"{YT_API}/channels",
            params={"part": "statistics,contentDetails", "id": channel_id, "key": api_key},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        items = r.json().get("items") or []
        if not items:
            return {"ok": False, "error": "canal não encontrado (confira YT_CHANNEL_ID)"}
        ch = items[0]
        stats = ch.get("statistics", {})
        uploads = ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "")

        video_ids: list[str] = []
        page_token = None
        while uploads and len(video_ids) < max_videos:
            params = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50, "key": api_key}
            if page_token:
                params["pageToken"] = page_token
            pr = requests.get(f"{YT_API}/playlistItems", params=params, timeout=TIMEOUT)
            pr.raise_for_status()
            data = pr.json()
            video_ids += [i["contentDetails"]["videoId"] for i in data.get("items", [])]
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        video_ids = video_ids[:max_videos]

        videos: list[dict] = []
        for start in range(0, len(video_ids), 50):
            vr = requests.get(
                f"{YT_API}/videos",
                params={"part": "snippet,statistics", "id": ",".join(video_ids[start:start + 50]), "key": api_key},
                timeout=TIMEOUT,
            )
            vr.raise_for_status()
            for v in vr.json().get("items", []):
                s = v.get("statistics", {})
                videos.append(
                    {
                        "id": v["id"],
                        "title": v.get("snippet", {}).get("title", ""),
                        "published_at": v.get("snippet", {}).get("publishedAt", ""),
                        "views": int(s.get("viewCount", 0) or 0),
                        "likes": int(s.get("likeCount", 0) or 0),
                    }
                )
        return {
            "ok": True,
            "subscribers": int(stats.get("subscriberCount", 0) or 0),
            "total_views": int(stats.get("viewCount", 0) or 0),
            "video_count": int(stats.get("videoCount", 0) or 0),
            "videos": videos,
        }
    except (requests.RequestException, ValueError, KeyError) as exc:
        return {"ok": False, "error": f"falha na YouTube Data API: {type(exc).__name__}"}


# ---------------------------------------------------------------- Telegram
_TG_VIEWS = re.compile(r'tgme_widget_message_views">([\d.,]+[KM]?)<')


def _parse_count(text: str) -> int:
    t = text.strip().upper().replace(",", ".")
    mult = 1
    if t.endswith("K"):
        mult, t = 1000, t[:-1]
    elif t.endswith("M"):
        mult, t = 1_000_000, t[:-1]
    try:
        return int(float(t) * mult)
    except ValueError:
        return 0


def telegram_username(invite_link: str) -> str:
    m = re.search(r"t\.me/(?:s/)?([A-Za-z0-9_]{4,})", invite_link or "")
    if not m or m.group(1).lower() in {"joinchat"}:
        return ""
    return m.group(1)


def collect_telegram(invite_link: str | None = None) -> dict:
    user = telegram_username(invite_link if invite_link is not None else _env("CHANNEL_INVITE_LINK"))
    if not user:
        return {"ok": False, "error": "CHANNEL_INVITE_LINK não tem @ público do canal"}
    try:
        r = requests.get(f"https://t.me/s/{user}", timeout=TIMEOUT, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        views = [_parse_count(v) for v in _TG_VIEWS.findall(r.text)]
        subs_m = re.search(r'counter_value">([\d.,]+[KM]?)</span>\s*<span class="counter_type">(?:subscribers|inscritos)', r.text)
        return {
            "ok": True,
            "channel": user,
            "subscribers": _parse_count(subs_m.group(1)) if subs_m else None,
            "posts_read": len(views),
            "views_recent_posts": sum(views),
        }
    except requests.RequestException as exc:
        return {"ok": False, "error": f"falha ao ler t.me: {type(exc).__name__}"}


# ---------------------------------------------------------------- Bluesky
def collect_bluesky(handle: str | None = None) -> dict:
    handle = (handle if handle is not None else _env("BLUESKY_HANDLE")).lstrip("@").strip()
    if not handle:
        return {"ok": False, "error": "BLUESKY_HANDLE ausente"}
    try:
        p = requests.get(f"{BSKY_API}/app.bsky.actor.getProfile", params={"actor": handle}, timeout=TIMEOUT)
        p.raise_for_status()
        prof = p.json()
        f = requests.get(f"{BSKY_API}/app.bsky.feed.getAuthorFeed", params={"actor": handle, "limit": 100}, timeout=TIMEOUT)
        f.raise_for_status()
        feed = f.json().get("feed", [])
        likes = sum(int(i.get("post", {}).get("likeCount", 0) or 0) for i in feed)
        reposts = sum(int(i.get("post", {}).get("repostCount", 0) or 0) for i in feed)
        return {
            "ok": True,
            "followers": int(prof.get("followersCount", 0) or 0),
            "posts": int(prof.get("postsCount", 0) or 0),
            "likes_last_100": likes,
            "reposts_last_100": reposts,
        }
    except (requests.RequestException, ValueError) as exc:
        return {"ok": False, "error": f"falha na API pública do Bluesky: {type(exc).__name__}"}


# ---------------------------------------------------------------- histórico e análise
def load_history(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_history(path: Path, history: list[dict], snapshot: dict) -> list[dict]:
    day = snapshot["date"]
    history = [h for h in history if h.get("date") != day] + [snapshot]
    cutoff = (datetime.fromisoformat(day) - timedelta(days=HISTORY_DAYS)).date().isoformat()
    history = [h for h in history if h.get("date", "") >= cutoff]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    return history


def previous_snapshot(history: list[dict], day: str) -> dict | None:
    older = [h for h in history if h.get("date", "") < day]
    return older[-1] if older else None


def youtube_deltas(current: dict, previous: dict | None) -> list[dict]:
    """Views ganhas por vídeo desde o snapshot anterior (vídeo novo: todas as views contam)."""
    prev_views = {}
    if previous and previous.get("youtube", {}).get("ok"):
        prev_views = {v["id"]: v["views"] for v in previous["youtube"].get("videos", [])}
    out = []
    for v in current.get("videos", []):
        gained = v["views"] - prev_views.get(v["id"], 0)
        out.append({**v, "gained": max(gained, 0), "is_new": v["id"] not in prev_views})
    return sorted(out, key=lambda x: x["gained"], reverse=True)


def _norm(text: str) -> str:
    t = re.split(r"\s+por\s+R\$|\s+\|\s+|\s+-\d+%", text or "", maxsplit=1)[0]
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def match_title(title: str, by_title: dict[str, str]) -> str | None:
    """Valor associado ao título do Short (o título do YouTube traz o produto + " por R$ ...")."""
    key = _norm(title)
    if not key:
        return None
    for t, v in by_title.items():
        n = _norm(t)
        if n and (key.startswith(n[:35]) or n.startswith(key[:35])):
            return v
    return None


VOICE_AB_START = "2026-12-13"


def voice_ab_summary(videos: list[dict], deal_by_title: dict[str, str]) -> dict[str, list[int]]:
    """Views por voz (A = Antonio, B = Francisca) dos Shorts publicados desde o início do teste."""
    from voice_script import voice_variant

    out: dict[str, list[int]] = {"A": [], "B": []}
    for v in videos:
        if str(v.get("published_at") or "")[:10] < VOICE_AB_START:
            continue
        deal_id = match_title(v.get("title", ""), deal_by_title)
        if not deal_id:
            continue
        out[voice_variant(deal_id, v.get("title", ""))].append(int(v.get("views", 0)))
    return out


def store_of(title: str, store_by_title: dict[str, str]) -> str:
    """Loja do Short pelo título (o título do YouTube traz o produto + " por R$ ...")."""
    key = _norm(title)
    if not key:
        return "?"
    for t, s in store_by_title.items():
        n = _norm(t)
        if n and (key.startswith(n[:35]) or n.startswith(key[:35])):
            return s
    if "amazon" in key:
        return "Amazon"
    return "?"


def build_snapshot(now_utc: datetime) -> dict:
    return {
        "date": now_utc.astimezone(timezone.utc).date().isoformat(),
        "collected_at": now_utc.isoformat(),
        "youtube": collect_youtube(),
        "telegram": collect_telegram(),
        "bluesky": collect_bluesky(),
        "vitrine": collect_vitrine(now_utc),
    }


# ---------------------------------------------------------------- vídeos prontos para o TikTok
def tiktok_ready(repo: str, now_utc: datetime, hours: int = 24) -> list[dict]:
    """Vídeos de output/tiktok_prontos na branch media gerados nas últimas `hours` horas."""
    try:
        r = requests.get(f"https://raw.githubusercontent.com/{repo}/media/output/_index.json", timeout=TIMEOUT)
        if r.status_code != 200:
            return []
        idx = r.json()
    except (requests.RequestException, ValueError):
        return []
    cut = (now_utc - timedelta(hours=hours)).isoformat()
    out = []
    for rel, ts in sorted(idx.items(), key=lambda kv: kv[1], reverse=True):
        if rel.startswith("tiktok_prontos/") and rel.endswith(".mp4") and ts >= cut:
            base = f"https://github.com/{repo}/raw/media/output/"
            out.append({"name": rel.split("/", 1)[1], "video": base + rel, "caption": base + rel[:-4] + ".txt"})
    return out


# ---------------------------------------------------------------- vitrine (Cloudflare Web Analytics)
CF_GRAPHQL = "https://api.cloudflare.com/client/v4/graphql"
_CF_QUERY = """
query ($account: String!, $tag: String!, $since: Time!, $until: Time!) {
  viewer { accounts(filter: {accountTag: $account}) {
    total: rumPageloadEventsAdaptiveGroups(limit: 100, filter: {siteTag: $tag, bot: 0, datetime_geq: $since, datetime_lt: $until}) {
      count sum { visits } dimensions { datetimeHour }
    }
    pages: rumPageloadEventsAdaptiveGroups(limit: 10, orderBy: [count_DESC], filter: {siteTag: $tag, datetime_geq: $since, datetime_lt: $until}) {
      count dimensions { requestPath }
    }
    refs: rumPageloadEventsAdaptiveGroups(limit: 6, orderBy: [count_DESC], filter: {siteTag: $tag, datetime_geq: $since, datetime_lt: $until}) {
      count dimensions { refererHost }
    }
  } }
}"""


_CF_QUERY_BY_HOST = """
query ($account: String!, $host: String!, $since: Time!, $until: Time!) {
  viewer { accounts(filter: {accountTag: $account}) {
    total: rumPageloadEventsAdaptiveGroups(limit: 100, filter: {requestHost: $host, bot: 0, datetime_geq: $since, datetime_lt: $until}) {
      count sum { visits } dimensions { datetimeHour }
    }
    pages: rumPageloadEventsAdaptiveGroups(limit: 10, orderBy: [count_DESC], filter: {requestHost: $host, datetime_geq: $since, datetime_lt: $until}) {
      count dimensions { requestPath }
    }
    refs: rumPageloadEventsAdaptiveGroups(limit: 6, orderBy: [count_DESC], filter: {requestHost: $host, datetime_geq: $since, datetime_lt: $until}) {
      count dimensions { refererHost }
    }
  } }
}"""


def _parse_cf_acc(acc: dict) -> dict:
    hours = acc.get("total") or []
    return {
        "ok": True,
        "pageviews": sum(int(h.get("count", 0) or 0) for h in hours),
        "visits": sum(int((h.get("sum") or {}).get("visits", 0) or 0) for h in hours),
        "top_pages": [(p["dimensions"]["requestPath"], p["count"]) for p in acc.get("pages", [])],
        "referrers": [(p["dimensions"]["refererHost"] or "(direto/app)", p["count"]) for p in acc.get("refs", [])],
    }


def collect_vitrine(
    now_utc: datetime,
    token: str | None = None,
    account: str | None = None,
    site_tag: str | None = None,
    site_host: str | None = None,
) -> dict:
    """Visitas e páginas mais vistas da vitrine nas últimas 24 h (Cloudflare Web Analytics, API oficial)."""
    token = (token if token is not None else (_env("CF_ANALYTICS_TOKEN") or _env("CLOUDFLARE_API_TOKEN"))).strip()
    account = (account if account is not None else _env("CLOUDFLARE_ACCOUNT_ID")).strip()
    site_tag = (site_tag if site_tag is not None else _env("CF_WA_SITE_TAG")).strip()
    if not (token and account and site_tag):
        return {"ok": False, "error": "falta ligar o Web Analytics e salvar CF_WA_SITE_TAG nos Secrets"}
    since = (now_utc - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    until = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    variables = {"account": account, "tag": site_tag, "since": since, "until": until}
    try:
        r = requests.post(CF_GRAPHQL, json={"query": _CF_QUERY, "variables": variables},
                          headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        if data.get("errors"):
            return {"ok": False, "error": "Cloudflare recusou a consulta (o token precisa de 'Account Analytics: Read')"}
        result = _parse_cf_acc(data["data"]["viewer"]["accounts"][0])
        if result["pageviews"] == 0 and result["visits"] == 0 and not result["top_pages"]:
            host = (site_host if site_host is not None else _env("SITE_URL")).strip()
            host = re.sub(r"^https?://", "", host).split("/", 1)[0] or "vitrineachadinhos.pages.dev"
            r2 = requests.post(
                CF_GRAPHQL,
                json={"query": _CF_QUERY_BY_HOST, "variables": {"account": account, "host": host, "since": since, "until": until}},
                headers={"Authorization": f"Bearer {token}"},
                timeout=TIMEOUT,
            )
            if r2.status_code == 200:
                d2 = r2.json()
                if not d2.get("errors"):
                    fb = _parse_cf_acc(d2["data"]["viewer"]["accounts"][0])
                    if fb["pageviews"] > 0 or fb["visits"] > 0 or fb["top_pages"]:
                        return fb
        return result
    except (requests.RequestException, ValueError, KeyError, IndexError) as exc:
        return {"ok": False, "error": f"falha no Cloudflare Analytics: {type(exc).__name__}"}
