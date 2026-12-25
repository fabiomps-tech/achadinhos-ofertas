"""Conversor automático de URLs de produtos em links de afiliado (parceiro)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from config import Settings

AMAZON_ASIN_RE = re.compile(r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})", re.IGNORECASE)


@dataclass
class AffiliateLinkResult:
    original_url: str
    affiliate_url: str
    store: str
    monetized: bool


# Etiquetas criadas em Mercado Livre > Afiliados > Administrar etiquetas. O link só é contado
# com uma etiqueta que existe lá: crie no site antes de acrescentar aqui.
ML_ETIQUETAS = {
    "site": "achadinhosvitrine",
    "whatsapp": "achadinhoswhatsapp",
    "telegram": "achadinhostelegram",
    "youtube": "achadinhosyoutube",
    "tiktok": "achadinhostiktok",
    "instagram": "achadinhosinstagram",
    # Sem etiqueta própria no Mercado Livre: usa a da vitrine (a geral não pode aparecer em link público).
    "facebook": "achadinhosvitrine",
}


class AffiliateConverter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @staticmethod
    def _sanitize_channel(channel: str) -> str:
        return re.sub(r"[^a-z0-9_]", "", channel.strip().lower())[:20]

    def convert(self, url: str, channel: str = "") -> AffiliateLinkResult:
        parsed = urlparse(url.strip())
        host = parsed.netloc.lower()
        safe_channel = self._sanitize_channel(channel)

        if "amazon." in host:
            return self._convert_amazon(url, parsed, safe_channel)
        if "mercadolivre.com" in host or "mercadolibre.com" in host:
            return self._convert_mercadolivre(url, parsed, safe_channel)
        if "shopee." in host or host == "shope.ee" or host.endswith(".shope.ee"):
            return self._convert_shopee(url, parsed, safe_channel)
        if "magazineluiza.com" in host or "magazinevoce.com" in host:
            return self._convert_magalu(url, parsed, safe_channel)
        if "netshoes.com" in host:
            return self._convert_netshoes(url, parsed, safe_channel)
        if "linksynergy.com" in host:
            params = dict(parse_qsl(parsed.query, keep_blank_values=False))
            murl = (params.get("murl") or "").strip()
            if "netshoes.com" in murl.lower() or params.get("mid") == "43984":
                return AffiliateLinkResult(url, url, "Netshoes", True)
            if murl:
                mhost = urlparse(murl).netloc.lower().removeprefix("www.")
                return AffiliateLinkResult(url, url, mhost or "loja", True)
            return AffiliateLinkResult(url, url, "Netshoes", True)

        return AffiliateLinkResult(
            original_url=url,
            affiliate_url=url,
            store=host or "loja",
            monetized=False,
        )

    def _convert_amazon(self, url: str, parsed, channel: str = "") -> AffiliateLinkResult:
        tag = self.settings.amazon_tracking_ids.get(channel) or self.settings.amazon_affiliate_tag
        if not tag:
            return AffiliateLinkResult(url, url, "Amazon", False)

        asin_match = AMAZON_ASIN_RE.search(parsed.path)
        if asin_match:
            asin = asin_match.group(1).upper()
            scheme = parsed.scheme or "https"
            clean_url = f"{scheme}://{parsed.netloc}/dp/{asin}?tag={tag}"
            return AffiliateLinkResult(url, clean_url, "Amazon", True)

        params = dict(parse_qsl(parsed.query, keep_blank_values=False))
        params["tag"] = tag
        new_query = urlencode(params)
        affiliate_url = urlunparse(parsed._replace(query=new_query))
        return AffiliateLinkResult(url, affiliate_url, "Amazon", True)

    def _convert_mercadolivre(self, url: str, parsed, channel: str = "") -> AffiliateLinkResult:
        tool = self.settings.ml_affiliate_matt_tool
        word = ML_ETIQUETAS.get(channel) or self.settings.ml_affiliate_matt_word
        if not tool:
            return AffiliateLinkResult(url, url, "Mercado Livre", False)

        params = dict(parse_qsl(parsed.query, keep_blank_values=False))
        params["matt_tool"] = tool
        if word:
            params["matt_word"] = word
        elif channel:
            params["matt_word"] = channel
        new_query = urlencode(params)
        affiliate_url = urlunparse(parsed._replace(query=new_query))
        return AffiliateLinkResult(url, affiliate_url, "Mercado Livre", True)

    def _convert_shopee(self, url: str, parsed, channel: str = "") -> AffiliateLinkResult:
        aff_id = (self.settings.shopee_affiliate_id or "").strip()
        if not aff_id:
            return AffiliateLinkResult(url, url, "Shopee", False)

        host = parsed.netloc.lower()
        # Links oficiais já encurtados pela Shopee (ex.: s.shopee.com.br/XYZ ou shope.ee/XYZ)
        if (host.startswith("s.shopee.") or host == "shope.ee" or host.endswith(".shope.ee")) and "/an_redir" not in parsed.path:
            return AffiliateLinkResult(url, url, "Shopee", True)

        # Se já veio encapsulado em an_redir, extrai o origin_link para evitar dupla conversão
        target_parsed = parsed
        if "/an_redir" in parsed.path:
            q = dict(parse_qsl(parsed.query, keep_blank_values=False))
            origin = (q.get("origin_link") or "").strip()
            if origin.startswith("http"):
                target_parsed = urlparse(origin)

        # Remove parâmetros antigos/legados de rastreio antes de montar o Link Universal oficial
        drop_keys = {
            "af_siteid",
            "pid",
            "sub_id",
            "mmp_pid",
            "uls_trackid",
            "sp_atk",
            "xptdk",
            "__mobile__",
            "utm_source",
            "utm_medium",
            "utm_campaign",
            "utm_content",
            "utm_term",
        }
        clean_params = [
            (k, v)
            for k, v in parse_qsl(target_parsed.query, keep_blank_values=False)
            if k.lower() not in drop_keys
        ]
        clean_origin = urlunparse(
            target_parsed._replace(query=urlencode(clean_params), fragment="")
        )

        redir_params: dict[str, str] = {
            "origin_link": clean_origin,
            "affiliate_id": aff_id,
        }
        if channel:
            redir_params["sub_id"] = channel
        affiliate_url = f"https://s.shopee.com.br/an_redir?{urlencode(redir_params)}"
        return AffiliateLinkResult(url, affiliate_url, "Shopee", True)

    def _convert_magalu(self, url: str, parsed, channel: str = "") -> AffiliateLinkResult:
        raw_slug = (self.settings.magalu_store_slug or "").strip()
        if "://" in raw_slug:
            raw_slug = urlparse(raw_slug).path
        slug = raw_slug.strip("/").split("/")[0] if raw_slug.strip("/") else ""
        if not slug:
            return AffiliateLinkResult(url, url, "Magazine Luiza", False)

        path = parsed.path.lstrip("/")
        if "magazinevoce.com" in parsed.netloc.lower() and path:
            parts = path.split("/", 1)
            path = parts[1] if len(parts) > 1 else ""

        clean_path = f"/{slug}/{path}" if path else f"/{slug}/"
        affiliate_url = f"https://www.magazinevoce.com.br{clean_path}"
        if channel:
            utm = urlencode(
                {
                    "utm_source": "achadinhos",
                    "utm_medium": channel,
                    "utm_campaign": "magalu",
                }
            )
            affiliate_url = f"{affiliate_url}?{utm}"
        return AffiliateLinkResult(url, affiliate_url, "Magazine Luiza", True)

    def _convert_netshoes(self, url: str, parsed, channel: str = "") -> AffiliateLinkResult:
        pub_id = (self.settings.rakuten_publisher_id or "").strip()
        if not pub_id:
            return AffiliateLinkResult(url, url, "Netshoes", False)

        # Limpa parâmetros de rastreio antigos antes de montar o Deep Link oficial da Rakuten (MID 43984)
        clean_target = urlunparse(parsed._replace(query="", fragment=""))
        params: dict[str, str] = {
            "id": pub_id,
            "mid": "43984",
            "murl": clean_target,
        }
        if channel:
            params["u1"] = channel
        affiliate_url = f"https://click.linksynergy.com/deeplink?{urlencode(params)}"
        return AffiliateLinkResult(url, affiliate_url, "Netshoes", True)

