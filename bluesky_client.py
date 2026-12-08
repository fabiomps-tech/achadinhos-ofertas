"""Cliente leve para postagem automática no Bluesky (AT Protocol, sem dependências externas)."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

from copywriter import format_brl
from scraper import Deal
from site_builder import slugify

URL_RE = re.compile(r"https?://[^\s]+")
TAG_RE = re.compile(r"(?<!\w)#([A-Za-z0-9_]+)")


def build_facets(text: str) -> list[dict[str, Any]]:
    """Calcula facets UTF-8 do Bluesky para deixar links e hashtags clicáveis e indexáveis."""
    facets: list[dict[str, Any]] = []
    text_bytes = text.encode("utf-8")

    for match in URL_RE.finditer(text):
        url = match.group(0).rstrip(".,!?)")
        start = len(text[: match.start()].encode("utf-8"))
        end = start + len(url.encode("utf-8"))
        if end <= len(text_bytes):
            facets.append(
                {
                    "index": {"byteStart": start, "byteEnd": end},
                    "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url}],
                }
            )

    for match in TAG_RE.finditer(text):
        tag = match.group(1)
        start = len(text[: match.start()].encode("utf-8"))
        end = len(text[: match.end()].encode("utf-8"))
        if end <= len(text_bytes):
            facets.append(
                {
                    "index": {"byteStart": start, "byteEnd": end},
                    "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": tag}],
                }
            )

    return facets


class BlueskyClient:
    PDS_URL = "https://bsky.social"

    def __init__(self, handle: str, app_password: str) -> None:
        self.handle = handle.strip()
        self.app_password = app_password.strip()
        self._access_jwt: str = ""
        self._did: str = ""

    @property
    def enabled(self) -> bool:
        return bool(self.handle and self.app_password)

    def _post_json(
        self, endpoint: str, payload: dict[str, Any], auth: bool = False
    ) -> dict[str, Any]:
        url = f"{self.PDS_URL}/xrpc/{endpoint}"
        headers = {"Content-Type": "application/json"}
        if auth and self._access_jwt:
            headers["Authorization"] = f"Bearer {self._access_jwt}"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def login(self) -> None:
        if not self.enabled:
            raise ValueError("BLUESKY_HANDLE ou BLUESKY_APP_PASSWORD não configurados.")
        session = self._post_json(
            "com.atproto.server.createSession",
            {"identifier": self.handle, "password": self.app_password},
        )
        self._access_jwt = session["accessJwt"]
        self._did = session["did"]

    def upload_image_blob(self, image_url: str) -> dict[str, Any] | None:
        """Baixa a imagem do produto e envia como blob para o Bluesky (fallback silencioso se falhar)."""
        if not image_url or not image_url.startswith("http"):
            return None
        try:
            if not self._access_jwt:
                self.login()
            img_req = urllib.request.Request(
                image_url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AgenteOfertas/1.0"},
            )
            with urllib.request.urlopen(img_req, timeout=10) as resp:
                img_bytes = resp.read(950_000)
                content_type = resp.headers.get("Content-Type", "image/jpeg").split(";")[0].strip()
            if not img_bytes or len(img_bytes) >= 950_000:
                return None
            if not content_type.startswith("image/"):
                content_type = "image/jpeg"

            upload_req = urllib.request.Request(
                f"{self.PDS_URL}/xrpc/com.atproto.repo.uploadBlob",
                data=img_bytes,
                headers={
                    "Content-Type": content_type,
                    "Authorization": f"Bearer {self._access_jwt}",
                },
                method="POST",
            )
            with urllib.request.urlopen(upload_req, timeout=15) as up_resp:
                data = json.loads(up_resp.read().decode("utf-8"))
                return data.get("blob")
        except Exception:
            return None

    def post_text(
        self,
        text: str,
        embed_url: str | None = None,
        embed_title: str = "",
        embed_description: str = "",
        embed_image_url: str | None = None,
    ) -> dict[str, Any]:
        if not self._access_jwt or not self._did:
            self.login()

        trimmed = text[:300]
        record: dict[str, Any] = {
            "$type": "app.bsky.feed.post",
            "text": trimmed,
            "langs": ["pt"],
            "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        facets = build_facets(trimmed)
        if facets:
            record["facets"] = facets
        if embed_url:
            external: dict[str, Any] = {
                "uri": embed_url,
                "title": embed_title[:120] or "Ver Oferta",
                "description": embed_description[:200],
            }
            if embed_image_url:
                blob = self.upload_image_blob(embed_image_url)
                if blob:
                    external["thumb"] = blob
            record["embed"] = {
                "$type": "app.bsky.embed.external",
                "external": external,
            }

        try:
            return self._post_json(
                "com.atproto.repo.createRecord",
                {"repo": self._did, "collection": "app.bsky.feed.post", "record": record},
                auth=True,
            )
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                self.login()
                return self._post_json(
                    "com.atproto.repo.createRecord",
                    {"repo": self._did, "collection": "app.bsky.feed.post", "record": record},
                    auth=True,
                )
            raise

    @staticmethod
    def format_deal_text(
        deal: Deal,
        page_url: str,
        channel_invite_link: str,
        max_chars: int = 300,
    ) -> str:
        """Monta texto <= 300 chars truncando APENAS o título, nunca as URLs nem as hashtags."""
        price_str = format_brl(deal.price) if deal.price > 0 else "preço promocional"
        disc_part = f" (-{deal.discount_percent}% OFF)" if deal.discount_percent > 0 else ""
        prefix = "🔥 "
        suffix = (
            f"\n✅ {price_str}{disc_part} na {deal.source}\n\n"
            f"🛒 Oferta: {page_url}\n"
            f"📢 Canal: {channel_invite_link}\n"
            f"#ofertas #promocao #achadinhos"
        )
        available = max(12, max_chars - len(prefix) - len(suffix))
        title = deal.title.strip()
        if len(title) > available:
            short_title = title[: max(1, available - 3)].rstrip() + "..."
        else:
            short_title = title
        return f"{prefix}{short_title}{suffix}"

    def post_deal(
        self,
        deal: Deal,
        site_url: str,
        channel_invite_link: str,
        page_url: str | None = None,
    ) -> dict[str, Any]:
        price_str = format_brl(deal.price) if deal.price > 0 else "preço promocional"
        disc_part = f" (-{deal.discount_percent}% OFF)" if deal.discount_percent > 0 else ""
        resolved_page_url = page_url or f"{site_url.rstrip('/')}/ofertas/{slugify(deal.title)}/"
        text = self.format_deal_text(deal, resolved_page_url, channel_invite_link)
        return self.post_text(
            text,
            embed_url=resolved_page_url,
            embed_title=f"{deal.title} — {price_str}{disc_part}",
            embed_description=f"Desconto verificado na {deal.source}. Entre grátis no canal do Telegram!",
            embed_image_url=deal.image_url or None,
        )

