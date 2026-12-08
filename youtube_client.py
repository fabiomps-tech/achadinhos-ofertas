"""Upload automático de YouTube Shorts via YouTube Data API v3 (OAuth 2.0 oficial do Google)."""

from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from site_builder import classify_category

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

try:
    from zoneinfo import ZoneInfo

    BRT_TZ = ZoneInfo("America/Sao_Paulo")
except Exception:
    BRT_TZ = timezone(timedelta(hours=-3))

DEFAULT_YOUTUBE_PUBLISH_HOURS = ["11:30", "18:30", "21:00"]

_PT_STOPWORDS = {
    "para", "com", "sem", "por", "uma", "uns", "das", "dos", "nos", "nas",
    "que", "mais", "apenas", "hoje", "shorts", "off", "reais", "real", "como",
    "oferta", "ofertas", "desconto", "promocao",
}


def extract_dynamic_tags(title: str, store: str = "", category: str = "") -> list[str]:
    """Extrai tags dinâmicas relevantes a partir do título, loja e categoria + tags base."""
    base = ["ofertas", "achadinhos", "promocao", "shorts"]
    raw_text = f"{title} {store} {category}"
    norm = unicodedata.normalize("NFKD", raw_text).encode("ascii", "ignore").decode("ascii").lower()
    words = re.findall(r"[a-z0-9]{3,}", norm)

    cat_slug, cat_label = classify_category(title)
    extra: list[str] = []
    for candidate in [store.lower().strip(), cat_slug.replace("-", " "), cat_label.lower()]:
        c_norm = unicodedata.normalize("NFKD", candidate).encode("ascii", "ignore").decode("ascii").strip()
        if c_norm and len(c_norm) >= 3:
            extra.append(c_norm)

    for w in words:
        if w not in _PT_STOPWORDS and not w.isdigit():
            extra.append(w)

    merged: list[str] = []
    seen: set[str] = set()
    for tag in [*extra, *base]:
        clean = tag.strip()[:30]
        if clean and clean not in seen:
            seen.add(clean)
            merged.append(clean)
        if len(merged) >= 15:
            break
    return merged


def build_short_metadata(
    title: str,
    description: str,
    tags: list[str] | None = None,
    privacy_status: str = "public",
    publish_at_iso: str | None = None,
    store: str = "",
    category: str = "",
) -> dict[str, Any]:
    """Monta o payload oficial de metadados para upload de YouTube Shorts com tags dinâmicas."""
    clean_title = title.strip()[:98]
    if "#shorts" not in clean_title.lower() and len(clean_title) <= 90:
        clean_title = f"{clean_title} #shorts"

    status: dict[str, Any] = {
        "privacyStatus": "private" if publish_at_iso else privacy_status,
        "selfDeclaredMadeForKids": False,
    }
    if publish_at_iso:
        status["publishAt"] = publish_at_iso

    final_tags = tags if tags is not None else extract_dynamic_tags(title, store=store, category=category)

    return {
        "snippet": {
            "title": clean_title,
            "description": description.strip()[:4900],
            "tags": final_tags,
            "categoryId": "22",  # People & Blogs
            "defaultLanguage": "pt-BR",
        },
        "status": status,
    }


def _normalize_iso_utc(slot: str) -> str:
    raw = (slot or "").strip()
    if not raw:
        return ""
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return raw


def next_publish_slot_iso(
    existing_slots: Iterable[str] | None = None,
    hours_brt: list[str] | None = None,
    now_utc: datetime | None = None,
    min_lead_minutes: int = 10,
) -> str:
    """Calcula o próximo horário livre em ISO-8601 UTC (publishAt) usando fuso America/Sao_Paulo (-03:00)."""
    occupied = {_normalize_iso_utc(s) for s in (existing_slots or []) if s}

    parsed_hours: list[tuple[int, int]] = []
    for item in (hours_brt or DEFAULT_YOUTUBE_PUBLISH_HOURS):
        parts = item.strip().split(":")
        if len(parts) != 2:
            continue
        try:
            hh, mm = int(parts[0]), int(parts[1])
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                parsed_hours.append((hh, mm))
        except ValueError:
            continue

    if not parsed_hours:
        parsed_hours = [(11, 30), (18, 30), (21, 0)]
    parsed_hours = sorted(set(parsed_hours))

    base_utc = now_utc or datetime.now(timezone.utc)
    if base_utc.tzinfo is None:
        base_utc = base_utc.replace(tzinfo=timezone.utc)
    min_utc = base_utc + timedelta(minutes=max(0, min_lead_minutes))
    start_brt = min_utc.astimezone(BRT_TZ)

    for day_offset in range(0, 60):
        day = start_brt.date() + timedelta(days=day_offset)
        for hh, mm in parsed_hours:
            cand_brt = datetime(day.year, day.month, day.day, hh, mm, 0, tzinfo=BRT_TZ)
            cand_utc = cand_brt.astimezone(timezone.utc)
            if cand_utc < min_utc:
                continue
            cand_iso = cand_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            if cand_iso not in occupied:
                return cand_iso

    fallback = (min_utc + timedelta(hours=1)).replace(second=0, microsecond=0)
    return fallback.strftime("%Y-%m-%dT%H:%M:%SZ")


def _env_clean(name: str) -> str:
    raw = os.getenv(name, "")
    return "".join(raw.split()) if raw else ""


class YouTubeUploader:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.secrets_path = base_dir / "youtube_client_secrets.json"
        self.token_path = base_dir / "youtube_token.json"

    @staticmethod
    def _env_oauth_tuple() -> tuple[str, str, str]:
        return (
            _env_clean("YT_CLIENT_ID"),
            _env_clean("YT_CLIENT_SECRET"),
            _env_clean("YT_REFRESH_TOKEN"),
        )

    def has_env_token(self) -> bool:
        return all(self._env_oauth_tuple())

    def is_configured(self) -> bool:
        return self.secrets_path.exists() or self.has_env_token()

    def has_token(self) -> bool:
        return self.token_path.exists() or self.has_env_token()

    def _get_service(self, force_new_login: bool = False):
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise RuntimeError(
                "Instale as bibliotecas oficiais do Google primeiro: "
                "pip install google-api-python-client google-auth-oauthlib"
            ) from exc

        if self.has_env_token() and not self.token_path.exists() and not force_new_login:
            cid, sec, rt = self._env_oauth_tuple()
            creds = Credentials(
                token=None,
                refresh_token=rt,
                token_uri="https://oauth2.googleapis.com/token",
                client_id=cid,
                client_secret=sec,
                scopes=SCOPES,
            )
            try:
                creds.refresh(Request())
            except Exception as exc:
                raise RuntimeError(
                    "Token do YouTube via variáveis de ambiente expirou ou foi revogado."
                ) from exc
            return build("youtube", "v3", credentials=creds)

        if not self.secrets_path.exists():
            raise FileNotFoundError(
                f"Arquivo OAuth não encontrado: {self.secrets_path}. "
                "Baixe o OAuth Client ID (Desktop app) no Google Cloud Console e salve com esse nome."
            )

        creds = None
        if self.token_path.exists() and not force_new_login:
            creds = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception as exc:
                    raise RuntimeError(
                        "Login do YouTube expirou ou foi revogado. Rode: python main.py --auth-youtube"
                    ) from exc
            else:
                flow = InstalledAppFlow.from_client_secrets_file(str(self.secrets_path), SCOPES)
                creds = flow.run_local_server(port=0)
            self.token_path.write_text(creds.to_json(), encoding="utf-8")

        return build("youtube", "v3", credentials=creds)

    def authenticate(self) -> Path:
        # Sempre abre o login no navegador: serve também para trocar um token revogado.
        self._get_service(force_new_login=True)
        return self.token_path

    def upload_short(
        self,
        video_path: Path,
        title: str,
        description: str,
        tags: list[str] | None = None,
        privacy_status: str = "public",
        publish_at_iso: str | None = None,
        store: str = "",
        category: str = "",
        expected_channel_id: str = "",
        pause_file: Path | None = None,
    ) -> str:
        from googleapiclient.http import MediaFileUpload

        if not video_path.exists():
            raise FileNotFoundError(f"Vídeo não encontrado: {video_path}")

        youtube = self._get_service()
        body = build_short_metadata(
            title=title,
            description=description,
            tags=tags,
            privacy_status=privacy_status,
            publish_at_iso=publish_at_iso,
            store=store,
            category=category,
        )
        media = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True)
        request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

        response = None
        while response is None:
            _, response = request.next_chunk()

        video_id = response["id"]
        expected = (expected_channel_id or os.getenv("YT_CHANNEL_ID", "")).strip()
        actual = str((response.get("snippet") or {}).get("channelId") or "").strip()
        if expected and actual and actual != expected:
            reason = (
                f"Token enviou para o canal {actual}, esperado {expected}. "
                f"Vídeo {video_id} deve ser revisado/removido e YT_REFRESH_TOKEN reemitido."
            )
            target_pause = pause_file or (self.base_dir / "data" / "youtube_paused.json")
            target_pause.parent.mkdir(parents=True, exist_ok=True)
            target_pause.write_text(
                json.dumps(
                    {
                        "reason": reason,
                        "expected": expected,
                        "actual": actual,
                        "wrong_videos": [video_id],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            raise RuntimeError(reason)

        return f"https://youtube.com/shorts/{video_id}"

