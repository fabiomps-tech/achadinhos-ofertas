"""Publicação automática de Reels no Instagram via Meta Graph API oficial (gratuita)."""

from __future__ import annotations

import json
import mimetypes
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

GRAPH_API_VERSION = "v21.0"
GRAPH_FB_BASE_URL = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
GRAPH_IG_BASE_URL = f"https://graph.instagram.com/{GRAPH_API_VERSION}"


def upload_temp_public_mp4(video_path: Path, timeout: int = 90) -> str:
    """Envia o MP4 para hospedagem temporária HTTPS gratuita (1h) para a Meta Graph API baixar o Reel."""
    if not video_path.exists():
        raise FileNotFoundError(f"Vídeo não encontrado: {video_path}")

    boundary = f"----AntigravityIG{uuid.uuid4().hex}"
    mime_type = mimetypes.guess_type(video_path.name)[0] or "video/mp4"
    file_bytes = video_path.read_bytes()

    parts: list[bytes] = []
    for key, val in (("reqtype", "fileupload"), ("time", "1h")):
        parts.append(f"--{boundary}\r\n".encode("utf-8"))
        parts.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode("utf-8"))
        parts.append(f"{val}\r\n".encode("utf-8"))

    parts.append(f"--{boundary}\r\n".encode("utf-8"))
    parts.append(
        f'Content-Disposition: form-data; name="fileToUpload"; filename="{video_path.name}"\r\n'.encode("utf-8")
    )
    parts.append(f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"))
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)

    req = urllib.request.Request(
        "https://litterbox.catbox.moe/resources/internals/api.php",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "AchadinhosAgent/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        url = resp.read().decode("utf-8", errors="replace").strip()

    if not url.startswith("https://"):
        raise RuntimeError(f"Upload temporário de vídeo falhou: {url[:200]}")
    return url


class InstagramClient:
    """Cliente oficial da Instagram Graph API para publicação automática de Reels."""

    def __init__(
        self,
        access_token: str,
        account_id: str,
        video_base_url: str = "",
    ) -> None:
        self.access_token = (access_token or "").strip()
        self.account_id = (account_id or "").strip()
        self.video_base_url = (video_base_url or "").strip().rstrip("/")

    @property
    def enabled(self) -> bool:
        return bool(self.access_token and self.account_id)

    @property
    def base_url(self) -> str:
        if self.access_token.startswith("IG"):
            return GRAPH_IG_BASE_URL
        return GRAPH_FB_BASE_URL

    def _request_json(
        self,
        path: str,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        timeout: int = 45,
    ) -> dict[str, Any]:
        payload = dict(params or {})
        payload["access_token"] = self.access_token

        if method.upper() == "GET":
            qs = urllib.parse.urlencode(payload)
            url = f"{self.base_url}/{path.lstrip('/')}?{qs}"
            req = urllib.request.Request(url, method="GET")
        else:
            url = f"{self.base_url}/{path.lstrip('/')}"
            data = urllib.parse.urlencode(payload).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )

        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Erro Meta Graph API ({exc.code}): {detail}") from exc

    def discover_account_id(self) -> str:
        """Descobre automaticamente o Instagram Business/Creator Account ID ligado à Página do Facebook."""
        data = self._request_json(
            "me/accounts",
            method="GET",
            params={"fields": "name,instagram_business_account{id,username}"},
        )
        for page in data.get("data") or []:
            ig = page.get("instagram_business_account") or {}
            if ig.get("id"):
                return str(ig["id"])
        raise RuntimeError(
            "Nenhuma conta Instagram Profissional/Criador vinculada a uma Página do Facebook foi encontrada."
        )

    def _wait_container_ready(
        self,
        creation_id: str,
        poll_interval_sec: float = 4.0,
        max_wait_sec: float = 180.0,
    ) -> None:
        deadline = time.monotonic() + max_wait_sec
        while time.monotonic() < deadline:
            status_data = self._request_json(
                creation_id,
                method="GET",
                params={"fields": "status_code,status"},
            )
            code = str(status_data.get("status_code") or "").upper()
            if code in {"FINISHED", "PUBLISHED"}:
                return
            if code in {"ERROR", "EXPIRED"}:
                raise RuntimeError(f"Processamento do Reel falhou no Instagram: {status_data}")
            time.sleep(poll_interval_sec)
        raise TimeoutError(f"Tempo esgotado aguardando processamento do Reel ({creation_id}).")

    def _upload_resumable_bytes(self, upload_uri: str, video_path: Path, timeout: int = 180) -> dict[str, Any]:
        """Envia os bytes do MP4 diretamente para o servidor oficial rupload.facebook.com da Meta."""
        file_bytes = video_path.read_bytes()
        req = urllib.request.Request(
            upload_uri,
            data=file_bytes,
            headers={
                "Authorization": f"OAuth {self.access_token}",
                "offset": "0",
                "file_size": str(len(file_bytes)),
                "Content-Type": "application/octet-stream",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace").strip()
                return json.loads(raw) if raw else {"success": True}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Erro no upload direto Meta rupload ({exc.code}): {detail}") from exc

    def publish_reel(
        self,
        video_path: Path,
        caption: str,
        public_video_url: str = "",
        share_to_feed: bool = True,
        poll_interval_sec: float = 4.0,
        max_wait_sec: float = 180.0,
    ) -> str:
        """Publica um vídeo vertical (MP4) como Reel no Instagram usando upload direto oficial (resumable) ou video_url."""
        if not self.enabled:
            raise RuntimeError("Configure INSTAGRAM_ACCESS_TOKEN e INSTAGRAM_ACCOUNT_ID no .env.")

        video_url = (public_video_url or "").strip()
        if not video_url and self.video_base_url:
            video_url = f"{self.video_base_url}/{urllib.parse.quote(video_path.name)}"

        # 1. Cria container de Reel (com upload direto oficial da Meta quando não há URL pública)
        if video_url:
            container = self._request_json(
                f"{self.account_id}/media",
                method="POST",
                params={
                    "media_type": "REELS",
                    "video_url": video_url,
                    "caption": caption.strip()[:2150],
                    "share_to_feed": "true" if share_to_feed else "false",
                },
            )
            creation_id = str(container.get("id") or "")
            if not creation_id:
                raise RuntimeError(f"Instagram não retornou creation_id: {container}")
        else:
            if not video_path.exists():
                raise FileNotFoundError(f"Vídeo não encontrado: {video_path}")
            container = self._request_json(
                f"{self.account_id}/media",
                method="POST",
                params={
                    "media_type": "REELS",
                    "upload_type": "resumable",
                    "caption": caption.strip()[:2150],
                    "share_to_feed": "true" if share_to_feed else "false",
                },
            )
            creation_id = str(container.get("id") or "")
            upload_uri = str(container.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{GRAPH_API_VERSION}/{creation_id}")
            if not creation_id:
                raise RuntimeError(f"Instagram não retornou creation_id resumable: {container}")
            self._upload_resumable_bytes(upload_uri, video_path)

        # 2. Aguarda o Instagram processar o vídeo
        self._wait_container_ready(
            creation_id,
            poll_interval_sec=poll_interval_sec,
            max_wait_sec=max_wait_sec,
        )

        # 3. Publica o Reel
        published = self._request_json(
            f"{self.account_id}/media_publish",
            method="POST",
            params={"creation_id": creation_id},
        )
        media_id = str(published.get("id") or "")
        if not media_id:
            raise RuntimeError(f"Instagram não retornou media_id na publicação: {published}")

        # 4. Busca o link permanente (permalink)
        try:
            meta = self._request_json(media_id, method="GET", params={"fields": "permalink"})
            permalink = str(meta.get("permalink") or "").strip()
            if permalink:
                return permalink
        except Exception:
            pass
        return f"https://www.instagram.com/reel/{media_id}/"

