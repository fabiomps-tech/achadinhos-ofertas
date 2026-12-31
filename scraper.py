"""Garimpador de ofertas: busca promoções reais (Mercado Livre API, RSS) e modo demonstração."""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from affiliate import resolve_deal_coupon
from config import Settings


MAX_DESCONTO_CRIVEL = 85  # acima disso quase sempre é erro de leitura do preço antigo


def preco_antigo_confiavel(title: str, price: float, original: float | None) -> bool:
    """Falso quando o "preço antigo" parece ser preço por kg/litro ou dá um desconto absurdo."""
    if not original or not price or original <= price:
        return True
    if (1 - price / original) * 100 > MAX_DESCONTO_CRIVEL:
        return False
    for num, unidade in re.findall(r"(\d+(?:[.,]\d+)?)\s*(kg|g|ml|l|litros?)\b", title.lower()):
        qtd = float(num.replace(",", "."))
        if unidade in {"g", "ml"}:
            qtd /= 1000
        if qtd > 0 and abs(price / qtd - original) / original < 0.01:
            return False
    return True


@dataclass
class Deal:
    deal_id: str
    source: str
    title: str
    price: float
    original_price: float | None
    discount_percent: int
    url: str
    image_url: str = ""
    affiliate_url: str = ""
    monetized: bool = False
    added_at: str = ""
    coupon: str = ""
    coupon_note: str = ""
    price_badge: str = ""


def achadinho_num(deal_id: str) -> int | None:
    """Número fixo do achadinho (posição na fila, começando em 1). Usado no vídeo, na legenda e na vitrine."""
    m = re.match(r"^queue_[0-9a-f]+_(\d+)$", str(deal_id or ""))
    return int(m.group(1)) + 1 if m else None


class DealHunter:
    USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AgenteOfertas/1.0"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _http_get(
        self, url: str, timeout: int = 12, extra_headers: dict[str, str] | None = None
    ) -> bytes:
        headers = {"User-Agent": self.USER_AGENT}
        if extra_headers:
            headers.update(extra_headers)
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()

    def search_mercadolivre(self, query: str, limit: int = 10) -> list[Deal]:
        """Busca produtos em oferta na API do Mercado Livre Brasil (requer ML_ACCESS_TOKEN)."""
        if not self.settings.ml_access_token:
            return []
        encoded = urllib.parse.urlencode({"q": query, "limit": limit})
        api_url = f"https://api.mercadolibre.com/sites/MLB/search?{encoded}"
        extra = {"Authorization": f"Bearer {self.settings.ml_access_token}"}
        try:
            raw = self._http_get(api_url, extra_headers=extra)
            payload = json.loads(raw.decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            return []

        deals: list[Deal] = []
        for item in payload.get("results", []):
            price = item.get("price")
            if not isinstance(price, (int, float)) or price <= 0:
                continue

            original_price = item.get("original_price")
            if isinstance(original_price, (int, float)) and original_price > price:
                discount = round(((original_price - price) / original_price) * 100)
            else:
                original_price = None
                discount = 0

            permalink = item.get("permalink", "")
            if not permalink:
                continue

            item_id = str(item.get("id") or hashlib.md5(permalink.encode()).hexdigest()[:12])
            thumbnail = str(item.get("thumbnail", "")).replace("-I.jpg", "-O.jpg")

            deals.append(
                Deal(
                    deal_id=f"ml_{item_id}",
                    source="Mercado Livre",
                    title=str(item.get("title", "Oferta")).strip(),
                    price=float(price),
                    original_price=float(original_price) if original_price else None,
                    discount_percent=int(discount),
                    url=permalink,
                    image_url=thumbnail,
                )
            )
        return deals

    def fetch_rss_feed(self, feed_url: str, limit: int = 10) -> list[Deal]:
        """Lê um feed RSS de promoções e extrai título, link e preço (quando presente)."""
        try:
            raw = self._http_get(feed_url)
            root = ET.fromstring(raw)
        except (urllib.error.URLError, TimeoutError, ET.ParseError, OSError):
            return []

        deals: list[Deal] = []
        for item in root.findall(".//item")[:limit]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not title or not link:
                continue

            price = self._extract_price(title)
            deal_id = "rss_" + hashlib.md5(link.encode("utf-8")).hexdigest()[:12]
            deals.append(
                Deal(
                    deal_id=deal_id,
                    source="Feed RSS",
                    title=title,
                    price=price,
                    original_price=None,
                    discount_percent=self.settings.min_discount_percent,
                    url=link,
                )
            )
        return deals

    @staticmethod
    def _extract_price(text: str) -> float:
        match = re.search(r"R\$\s*([\d.]+(?:,\d{2})?)", text)
        if not match:
            return 0.0
        raw_num = match.group(1).replace(".", "").replace(",", ".")
        try:
            return float(raw_num)
        except ValueError:
            return 0.0

    @staticmethod
    def _is_expired(added_at: str, max_age_hours: int | None) -> bool:
        if not max_age_hours or not added_at:
            return False
        try:
            dt = datetime.fromisoformat(added_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)) > timedelta(hours=max_age_hours)
        except ValueError:
            return False

    def load_queue_deals(
        self, queue_path: Path | None = None, max_age_hours: int | None = None
    ) -> list[Deal]:
        """Carrega ofertas da fila local JSON (ofertas_fila.json), opcionalmente filtrando por validade."""
        path = queue_path or (self.settings.db_path.parent / "ofertas_fila.json")
        if not path.exists():
            return []
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []

        deals: list[Deal] = []
        for idx, item in enumerate(items if isinstance(items, list) else []):
            url = str(item.get("url", "")).strip()
            title = str(item.get("title", "")).strip()
            if not url or not title:
                continue
            added_at = str(item.get("added_at", "")).strip()
            if self._is_expired(added_at, max_age_hours):
                continue
            price = float(item.get("price", 0) or 0)
            orig = item.get("original_price")
            original_price = float(orig) if orig else None
            discount = int(item.get("discount_percent", 0) or 0)
            if not preco_antigo_confiavel(title, price, original_price):
                original_price, discount = None, 0
            if not discount and original_price and price > 0 and original_price > price:
                discount = round(((original_price - price) / original_price) * 100)
            deal_id = str(
                item.get("deal_id")
                or f"queue_{hashlib.md5(url.encode('utf-8')).hexdigest()[:12]}_{idx}"
            )
            source = str(item.get("source", "Oferta"))
            coupon, coupon_note = resolve_deal_coupon(
                source=source,
                url=url,
                price=price,
                settings=self.settings,
                explicit_coupon=str(item.get("coupon") or item.get("cupom") or ""),
                explicit_note=str(item.get("coupon_note") or item.get("cupom_obs") or ""),
            )
            deals.append(
                Deal(
                    deal_id=deal_id,
                    source=source,
                    title=title,
                    price=price,
                    original_price=original_price,
                    discount_percent=discount,
                    url=url,
                    image_url=str(item.get("image_url", "")).strip(),
                    added_at=added_at,
                    coupon=coupon,
                    coupon_note=coupon_note,
                )
            )
        return deals

    def build_search_deals(self, query: str) -> list[Deal]:
        """Gera links diretos de busca em oferta na Amazon, Mercado Livre e Shopee para qualquer termo."""
        q_clean = query.strip()
        q_enc = urllib.parse.quote_plus(q_clean)
        slug = urllib.parse.quote(q_clean.lower().replace(" ", "-"))
        deals = [
            Deal(
                deal_id=f"search_amz_{hashlib.md5(q_clean.lower().encode()).hexdigest()[:10]}",
                source="Amazon",
                title=f"Melhores Ofertas de {q_clean.title()} na Amazon",
                price=0.0,
                original_price=None,
                discount_percent=20,
                url=f"https://www.amazon.com.br/s?k={q_enc}&s=price-asc-rank",
            ),
            Deal(
                deal_id=f"search_ml_{hashlib.md5(q_clean.lower().encode()).hexdigest()[:10]}",
                source="Mercado Livre",
                title=f"Ofertas de {q_clean.title()} no Mercado Livre",
                price=0.0,
                original_price=None,
                discount_percent=20,
                url=f"https://lista.mercadolivre.com.br/{slug}_Discount_15-100",
            ),
        ]
        if self.settings.shopee_affiliate_id:
            deals.append(
                Deal(
                    deal_id=f"search_shp_{hashlib.md5(q_clean.lower().encode()).hexdigest()[:10]}",
                    source="Shopee",
                    title=f"Achadinhos de {q_clean.title()} na Shopee",
                    price=0.0,
                    original_price=None,
                    discount_percent=20,
                    url=f"https://shopee.com.br/search?keyword={q_enc}",
                )
            )
        return deals

    def hunt_all(self, extra_keywords: list[str] | None = None) -> list[Deal]:
        """Executa o garimpo completo: fila local, palavras-chave na API ML e feeds RSS."""
        found: list[Deal] = []
        found.extend(self.load_queue_deals())

        keywords = list(dict.fromkeys([*self.settings.watch_keywords, *(extra_keywords or [])]))
        for kw in keywords:
            for deal in self.search_mercadolivre(kw, limit=8):
                if deal.discount_percent >= self.settings.min_discount_percent:
                    found.append(deal)

        for feed in self.settings.rss_feeds:
            found.extend(self.fetch_rss_feed(feed, limit=8))

        # Ordena pelos maiores descontos primeiro
        found.sort(key=lambda d: d.discount_percent, reverse=True)
        return found

    @staticmethod
    def demo_deals() -> list[Deal]:
        """Ofertas fictícias realistas para testar todo o fluxo sem depender de internet ou chaves."""
        return [
            Deal(
                deal_id="demo_amz_b09b8vgcr8",
                source="Amazon",
                title="Echo Dot 5ª Geração com Alexa - Cor Preta",
                price=249.00,
                original_price=429.00,
                discount_percent=42,
                url="https://www.amazon.com.br/dp/B09B8VGCR8?ref=demo_promo",
                image_url="https://m.media-amazon.com/images/I/71xoR4A6q-L._AC_SL1000_.jpg",
            ),
            Deal(
                deal_id="demo_amz_b0c5x12345",
                source="Amazon",
                title="Fritadeira Elétrica Air Fryer Mondial Family 4L 1500W",
                price=279.90,
                original_price=449.90,
                discount_percent=38,
                url="https://www.amazon.com.br/Fritadeira-Mondial/dp/B08L5V9T2R/ref=sr_1_1",
                image_url="",
            ),
            Deal(
                deal_id="demo_ml_987654321",
                source="Mercado Livre",
                title="Fone de Ouvido Bluetooth JBL Tune 520BT Bateria 57h",
                price=189.00,
                original_price=299.00,
                discount_percent=37,
                url="https://www.mercadolivre.com.br/fone-jbl-tune-520bt/p/MLB23456789",
                image_url="",
            ),
            Deal(
                deal_id="demo_shp_11223344",
                source="Shopee",
                title="SSD Kingston NV2 1TB NVMe M.2 2280 Leitura 3500MB/s",
                price=319.90,
                original_price=459.90,
                discount_percent=30,
                url="https://shopee.com.br/SSD-Kingston-NV2-1TB-i.12345.67890",
                image_url="",
            ),
        ]

