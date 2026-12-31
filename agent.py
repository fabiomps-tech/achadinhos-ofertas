"""Orquestrador principal do Agente Autônomo de Ofertas e Bot de Busca."""

from __future__ import annotations

import re
import html
import json
import os
import shutil
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from affiliate import AffiliateConverter
from bluesky_client import BlueskyClient
from click_analytics import fetch_top_clicked
from config import Settings
from copywriter import Copywriter, format_brl
from database import DealDatabase
from instagram_client import InstagramClient
from link_curto import link_do_post
from scraper import Deal, DealHunter, achadinho_num
from voice_script import build_youtube_title, store_phrase
from site_builder import SiteBuilder, slugify
from telegram_client import TelegramClient


BOT_SEARCH_BUTTON = ("🔎 Buscar Outro Produto", "https://t.me/agente_ofertas_br_bot")



BRT_TZ_FIXED = timezone(timedelta(hours=-3))
# Teste Magalu (decisão do Fabio): até esta data, inclusive, o Magalu tem cota de 50% nos
# Shorts; depois a cota volta para a Amazon BR.
MAGALU_TEST_UNTIL = date(2026, 12, 21)

class AffiliateAgent:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db = DealDatabase(settings.db_path)
        self.converter = AffiliateConverter(settings)
        self.hunter = DealHunter(settings)
        self.copywriter = Copywriter(settings)
        self.telegram = TelegramClient(settings.telegram_bot_token)
        self.bluesky = BlueskyClient(settings.bluesky_handle, settings.bluesky_app_password)
        self.instagram = InstagramClient(
            settings.instagram_access_token,
            settings.instagram_account_id,
            video_base_url=settings.instagram_video_base_url,
        )
        self.site_builder = SiteBuilder(settings)
        self.settings.output_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _deal_cta_label(deal: Deal) -> str:
        if deal.price > 0 and deal.discount_percent > 0:
            return f"🛒 Comprar por {format_brl(deal.price)} (-{deal.discount_percent}% OFF)"
        if deal.price > 0:
            return f"🛒 Comprar por {format_brl(deal.price)}"
        return "🛒 Ver Oferta"

    def _share_button(self, deal: Deal) -> tuple[str, str]:
        share_text = f"🔥 Olha essa oferta: {deal.title}! Mais descontos no canal:"
        share_url = (
            "https://t.me/share/url?"
            + urllib.parse.urlencode(
                {"url": self.settings.channel_invite_link, "text": share_text}
            )
        )
        return ("📤 Enviar p/ Amigo", share_url)

    def monetize_deal(self, deal: Deal, channel: str = "telegram") -> Deal:
        result = self.converter.convert(deal.url, channel=channel)
        deal.affiliate_url = result.affiliate_url
        deal.monetized = result.monetized
        if result.store:
            deal.source = result.store
        return deal

    def tiktok_uploader(self):
        """Cliente da API oficial do TikTok, se houver chaves no .env e token autorizado."""
        from tiktok_client import TikTokUploader

        key, secret = self.settings.tiktok_client_key, self.settings.tiktok_client_secret
        app_file = self.settings.db_path.parent / "tiktok_app.json"
        if not (key and secret) and app_file.exists():  # nuvem: chaves vêm do cofre criptografado
            import json as _json

            app = _json.loads(app_file.read_text(encoding="utf-8"))
            key, secret = app.get("client_key", ""), app.get("client_secret", "")
        up = TikTokUploader(
            self.settings.db_path.parent,
            key,
            secret,
            redirect_port=self.settings.tiktok_redirect_port,
        )
        return up if up.is_configured() and up.has_token() else None

    def record_observed_prices(self, deals: list[Deal]) -> int:
        """Alimenta o histórico de preços (usado pelo formato "Black Friday real ou falsa?")."""
        from price_check import product_key

        count = 0
        for deal in deals:
            if deal.price > 0 and deal.url:
                self.db.record_price(product_key(deal.url), deal.price, deal.original_price, deal.source)
                count += 1
        return count

    def _prioritize_deals(self, deals: list[Deal]) -> list[Deal]:
        """Filtra lojas pausadas e ordena respeitando STORE_PRIORITY (Magalu e ML sempre na frente)."""
        paused = {s.strip().lower() for s in self.settings.paused_stores if s.strip()}
        priority = [s.strip().lower() for s in self.settings.store_priority if s.strip()]

        def _store_norm(deal: Deal) -> str:
            low = f"{deal.source or ''} {deal.url or ''}".lower()
            if "magalu" in low or "magazine" in low:
                return "magazine luiza"
            if "mercado" in low:
                return "mercado livre"
            if "amazon" in low or "amzn." in low:
                return "amazon"
            if "shopee" in low:
                return "shopee"
            return (deal.source or "").strip().lower()

        filtered = [d for d in deals if _store_norm(d) not in paused]

        def _rank(deal: Deal) -> int:
            st = _store_norm(deal)
            return priority.index(st) if st in priority else len(priority)

        return sorted(filtered, key=_rank)

    def run_cycle(self, demo: bool = False) -> list[Deal]:
        """Executa um ciclo autônomo: garimpa, gera links de parceiro, publica e cria posts de atração."""
        top_queries = self.db.get_top_user_queries(limit=3)
        raw_deals = self.hunter.demo_deals() if demo else self.hunter.hunt_all(extra_keywords=top_queries)
        if not demo:
            raw_deals = self._prioritize_deals(raw_deals)
            self.record_observed_prices(raw_deals)

        published: list[Deal] = []
        preview_blocks: list[str] = []
        attraction_blocks: list[str] = []
        bluesky_queue: list[Deal] = []

        for deal in raw_deals:
            if len(published) >= self.settings.max_posts_per_cycle:
                break
            if not demo and self.db.is_posted(deal.deal_id):
                continue

            self.monetize_deal(deal, channel="telegram")
            post_html = self.copywriter.build_telegram_post(deal)
            attraction_md = self.copywriter.build_attraction_script(deal)

            if self.settings.dry_run or demo:
                preview_blocks.append(
                    f"## {deal.title}\n"
                    f"- **Loja:** {deal.source}\n"
                    f"- **Link de Afiliado:** {deal.affiliate_url}\n"
                    f"- **Monetizado:** {'Sim' if deal.monetized else 'Não (configure sua tag no .env)'}\n\n"
                    f"```html\n{post_html}\n```\n"
                )
            else:
                if not self.settings.telegram_channel_id:
                    raise ValueError("TELEGRAM_CHANNEL_ID não configurado no arquivo .env.")
                cta_label = self._deal_cta_label(deal)
                if deal.image_url:
                    self.telegram.send_photo(
                        self.settings.telegram_channel_id,
                        deal.image_url,
                        post_html,
                        button_text=cta_label,
                        button_url=link_do_post(deal, "telegram", self.settings.site_url),
                        extra_buttons=[self._share_button(deal)],
                        second_row_buttons=[BOT_SEARCH_BUTTON],
                    )
                else:
                    self.telegram.send_message(
                        self.settings.telegram_channel_id,
                        post_html,
                        button_text=cta_label,
                        button_url=link_do_post(deal, "telegram", self.settings.site_url),
                        extra_buttons=[self._share_button(deal)],
                        second_row_buttons=[BOT_SEARCH_BUTTON],
                    )
                if self.bluesky.enabled:
                    bluesky_queue.append(deal)

            if not demo:
                self.db.mark_posted(
                    deal_id=deal.deal_id,
                    source=deal.source,
                    title=deal.title,
                    price=deal.price,
                    original_price=deal.original_price,
                    discount_percent=deal.discount_percent,
                    affiliate_url=deal.affiliate_url,
                    image_url=deal.image_url,
                )

            attraction_blocks.append(attraction_md)
            published.append(deal)

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if preview_blocks:
            preview_file = self.settings.output_dir / "preview_ofertas.md"
            preview_file.write_text(
                f"# Preview de Ofertas ({timestamp})\n\n" + "\n---\n\n".join(preview_blocks),
                encoding="utf-8",
            )

        if attraction_blocks:
            attraction_file = self.settings.output_dir / "posts_atracao.md"
            attraction_file.write_text(
                f"# Roteiros de Atração de Público ({timestamp})\n\n"
                + "\n---\n\n".join(attraction_blocks),
                encoding="utf-8",
            )

        # Gera a vitrine SEO ANTES de postar no Bluesky para garantir slugs válidos (sem 404)
        site_deals = (
            [
                {
                    "title": d.title,
                    "source": d.source,
                    "price": d.price,
                    "original_price": d.original_price,
                    "discount_percent": d.discount_percent,
                    "url": d.url,
                    "affiliate_url": self.converter.convert(d.url, channel="site").affiliate_url,
                    "image_url": d.image_url,
                }
                for d in published
            ]
            if demo
            else self.db.get_recent_deals(limit=50)
        )
        slug_map: dict[str, str] = {}
        if site_deals or not (self.site_builder.site_dir / "index.html").exists():
            enriched = self.site_builder._enrich_deals(site_deals)
            slug_map = {item["title"]: item["page_path"] for item in enriched}
            self.site_builder.build(site_deals)

        for deal in bluesky_queue:
            try:
                exact_path = slug_map.get(deal.title, f"/ofertas/{slugify(deal.title)}/")
                page_url = f"{self.settings.site_url.rstrip('/')}{exact_path}"
                self.bluesky.post_deal(
                    deal,
                    site_url=self.settings.site_url,
                    channel_invite_link=self.settings.channel_invite_link,
                    page_url=page_url,
                )
            except Exception:
                pass

        return published

    def search_for_user(self, query: str, limit: int = 3) -> list[Deal]:
        """Busca sob demanda para um usuário e já converte todos os links em afiliado."""
        deals = self.hunter.search_mercadolivre(query, limit=limit * 3)
        deals.sort(key=lambda d: (d.discount_percent, -d.price), reverse=True)
        selected = [self.monetize_deal(d) for d in deals[:limit]]
        if not selected:
            # Fallback monetizado imediato: gera links de busca com tag de afiliado na Amazon e ML
            selected = [self.monetize_deal(d) for d in self.hunter.build_search_deals(query)[:limit]]
        return selected

    def publish_single_deal(self, deal: Deal) -> str:
        """Monetiza e publica uma única oferta diretamente no canal do Telegram."""
        self.monetize_deal(deal, channel="telegram")
        post_html = self.copywriter.build_telegram_post(deal)
        if not self.settings.telegram_channel_id:
            raise ValueError("TELEGRAM_CHANNEL_ID não configurado no arquivo .env.")
        cta_label = self._deal_cta_label(deal)
        if deal.image_url:
            self.telegram.send_photo(
                self.settings.telegram_channel_id,
                deal.image_url,
                post_html,
                button_text=cta_label,
                button_url=link_do_post(deal, "telegram", self.settings.site_url),
                extra_buttons=[self._share_button(deal)],
                second_row_buttons=[BOT_SEARCH_BUTTON],
            )
        else:
            self.telegram.send_message(
                self.settings.telegram_channel_id,
                post_html,
                button_text=cta_label,
                button_url=link_do_post(deal, "telegram", self.settings.site_url),
                extra_buttons=[self._share_button(deal)],
                second_row_buttons=[BOT_SEARCH_BUTTON],
            )
        self.db.mark_posted(
            deal_id=deal.deal_id,
            source=deal.source,
            title=deal.title,
            price=deal.price,
            original_price=deal.original_price,
            discount_percent=deal.discount_percent,
            affiliate_url=deal.affiliate_url,
            image_url=deal.image_url,
        )
        self.site_builder.build(self.db.get_recent_deals(limit=50))
        return post_html

    def publish_top5_digest(self, limit: int = 5) -> list[Deal]:
        """Publica o resumo 'Top 5 Maiores Descontos de Hoje' no Telegram e no Bluesky."""
        candidates = self.hunter.load_queue_deals()
        if not candidates:
            candidates = self.hunter.demo_deals()
        candidates.sort(key=lambda d: d.discount_percent, reverse=True)

        top_deals: list[Deal] = []
        seen_urls: set[str] = set()
        for d in candidates:
            self.monetize_deal(d)
            if d.affiliate_url in seen_urls:
                continue
            seen_urls.add(d.affiliate_url)
            top_deals.append(d)
            if len(top_deals) >= limit:
                break

        if not top_deals:
            return []

        post_html = self.copywriter.build_top5_telegram_post(top_deals)
        share_url = "https://t.me/share/url?" + urllib.parse.urlencode(
            {
                "url": self.settings.channel_invite_link,
                "text": "🏆 Olha o Top 5 maiores descontos de hoje na Amazon e Mercado Livre:",
            }
        )

        if not self.settings.dry_run:
            if not self.settings.telegram_channel_id:
                raise ValueError("TELEGRAM_CHANNEL_ID não configurado no arquivo .env.")
            self.telegram.send_message(
                self.settings.telegram_channel_id,
                post_html,
                button_text="🌐 Ver Vitrine Completa",
                button_url=f"{self.settings.site_url.rstrip('/')}/tg",  # /tg: visita vinda do Telegram
                extra_buttons=[("📤 Enviar Top 5 p/ Amigo", share_url)],
            )
            if self.bluesky.enabled:
                best = top_deals[0]
                bsky_text = (
                    f"🏆 TOP 5 MAIORES DESCONTOS DE HOJE!\n"
                    f"Destaque: {best.title[:55]} (-{best.discount_percent}% OFF) e mais 4 ofertas reais!\n\n"
                    f"🌐 Ver todas: {self.settings.site_url}\n"
                    f"📢 Canal: {self.settings.channel_invite_link}\n"
                    f"#ofertas #promocao #achadinhos"
                )
                try:
                    self.bluesky.post_text(
                        bsky_text,
                        embed_url=self.settings.site_url,
                        embed_title="Top 5 Maiores Descontos de Hoje — Amazon e Mercado Livre",
                        embed_description="Confira os maiores descontos verificados hoje na nossa vitrine!",
                    )
                except Exception:
                    pass

        return top_deals

    def poll_bot_once(self) -> int:
        """Processa mensagens pendentes enviadas ao bot no Telegram (modo atendimento sob demanda)."""
        if not self.settings.telegram_bot_token:
            return 0

        last_offset_raw = self.db.get_state("telegram_update_offset", "")
        offset = int(last_offset_raw) if last_offset_raw.isdigit() else None
        updates = self.telegram.get_updates(offset=offset, timeout=10)
        handled = 0

        for update in updates:
            update_id = update.get("update_id")
            if isinstance(update_id, int):
                self.db.set_state("telegram_update_offset", str(update_id + 1))

            message = update.get("message") or {}
            text = (message.get("text") or "").strip()
            chat = message.get("chat") or {}
            chat_id = chat.get("id")
            user = message.get("from") or {}

            if not text or not chat_id:
                continue

            if text.startswith("/start") or text.startswith("/ajuda"):
                welcome = (
                    "👋 <b>Olá! Eu sou o Agente de Ofertas!</b>\n\n"
                    "Digite o nome de qualquer produto que você esteja procurando "
                    "(ex: <i>airfryer</i>, <i>fone bluetooth</i>, <i>notebook</i>) "
                    "e eu encontro as melhores promoções na hora!\n\n"
                    "🔗 Você também pode colar um link da Amazon ou Mercado Livre "
                    "usando <code>/postar LINK | Título | Preço</code> para publicar direto no canal.\n\n"
                    f"📢 Entre no nosso canal de ofertas relâmpago: {self.settings.channel_invite_link}"
                )
                self.telegram.send_message(chat_id, welcome)
                handled += 1
                continue

            if text.startswith("/postar "):
                raw_payload = text.removeprefix("/postar ").strip()
                parts = [p.strip() for p in raw_payload.split("|")]
                url = parts[0] if parts else ""
                title = parts[1] if len(parts) > 1 and parts[1] else "Oferta Selecionada"
                price = 0.0
                if len(parts) > 2:
                    try:
                        price = float(parts[2].replace("R$", "").replace(".", "").replace(",", ".").strip())
                    except ValueError:
                        price = 0.0
                if url.startswith("http"):
                    deal = Deal(
                        deal_id=f"manual_{int(time.time())}",
                        source="Oferta",
                        title=title,
                        price=price,
                        original_price=None,
                        discount_percent=0,
                        url=url,
                    )
                    self.publish_single_deal(deal)
                    self.telegram.send_message(
                        chat_id,
                        f"✅ Oferta publicada no canal {self.settings.telegram_channel_id}!\n"
                        f"🔗 Link monetizado: {deal.affiliate_url}",
                    )
                    handled += 1
                    continue

            query = text.removeprefix("/buscar").strip()
            if len(query) < 2:
                continue

            deals = self.search_for_user(query, limit=3)
            self.db.log_user_search(
                user_id=str(user.get("id", chat_id)),
                username=user.get("username"),
                query=query,
                results_count=len(deals),
            )

            if not deals:
                self.telegram.send_message(
                    chat_id,
                    f"😕 Não encontrei ofertas para <b>{query}</b> agora. "
                    "Tente outro termo ou acompanhe nosso canal!",
                )
            else:
                for deal in deals:
                    post_html = self.copywriter.build_telegram_post(deal)
                    self.telegram.send_message(
                        chat_id,
                        post_html,
                        button_text=self._deal_cta_label(deal),
                        button_url=link_do_post(deal, "telegram", self.settings.site_url),
                    )
            handled += 1

        return handled

    def _data_dir(self) -> Path:
        return self.settings.db_path.parent

    def _load_social_log(self) -> dict:
        path = self._data_dir() / "social_log.json"
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            return {}

    def _save_social_log(self, log: dict) -> None:
        path = self._data_dir() / "social_log.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_published_json_ids(self) -> set[str]:
        path = self._data_dir() / "published.json"
        if not path.exists():
            return set()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return {str(x) for x in raw} if isinstance(raw, list) else set()
        except (json.JSONDecodeError, OSError):
            return set()

    def _mark_published_json(self, deal_id: str) -> None:
        path = self._data_dir() / "published.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        items = self._load_published_json_ids()
        if deal_id not in items:
            items.add(deal_id)
            path.write_text(json.dumps(sorted(items), ensure_ascii=False, indent=2), encoding="utf-8")

    def _cancelled_short_ids(self) -> set[str]:
        """Shorts cancelados na conferência de preço (data/cancelar_shorts.json)."""
        try:
            from conferir_precos import cancelled_deal_ids

            return cancelled_deal_ids(self._data_dir() / "cancelar_shorts.json")
        except Exception:
            return set()

    def _count_today_uploads(self, platform: str) -> int:
        today = datetime.now(timezone.utc).date().isoformat()
        log = self._load_social_log()
        cancelled = self._cancelled_short_ids() if platform == "youtube" else set()
        count = 0
        for deal_id, entry in log.items():
            if deal_id in cancelled:
                continue  # Short cancelado por mudança de preço não conta no limite diário
            if not isinstance(entry, dict):
                continue
            plat = entry.get(platform)
            if isinstance(plat, dict) and str(plat.get("uploaded_at") or "").startswith(today):
                count += 1
        return count

    def _record_social_upload(
        self,
        deal_id: str,
        platform: str,
        remote_url: str,
        scheduled_for: str = "",
    ) -> None:
        log = self._load_social_log()
        entry = log.get(deal_id)
        if not isinstance(entry, dict):
            entry = {}
        entry[platform] = {
            "url": remote_url,
            "scheduled_for": scheduled_for,
            "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        log[deal_id] = entry
        self._save_social_log(log)
        self._mark_published_json(deal_id)

    @staticmethod
    def _priority_store_key(today_brt: date | None = None) -> str:
        """Loja com cota de 50% nos Shorts: Magalu durante o teste, Amazon depois."""
        today_brt = today_brt or datetime.now(BRT_TZ_FIXED).date()
        return "magazine luiza" if today_brt <= MAGALU_TEST_UNTIL else "amazon"

    @staticmethod
    def _added_at_sort_key(added_at: str) -> float:
        """Converte added_at (ISO, com ou sem fuso) em timestamp para ordenar; inválido vai para o fim."""
        if not added_at:
            return 0.0
        try:
            dt = datetime.fromisoformat(str(added_at).replace("Z", "+00:00"))
        except ValueError:
            return 0.0
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()

    @staticmethod
    def _product_keys(title: str, url: str = "") -> set[str]:
        """Chaves que identificam o mesmo produto: código da loja e começo do título normalizado."""
        import unicodedata

        keys: set[str] = set()
        url = url or ""
        for pat in (
            r"MLB-?(\d{6,})",
            r"/p/([A-Za-z0-9]{5,})/",
            r"/dp/([A-Z0-9]{10})",
            r"/product/(\d+/\d+)",
            r"-i\.(\d+\.\d+)",
        ):
            m = re.search(pat, url)
            if m:
                keys.add("code:" + m.group(1).replace("/", ".").lower())
        norm = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode().lower()
        words = re.findall(r"[a-z0-9]+", norm)
        if len(words) >= 3:
            keys.add("title:" + " ".join(words[:5]))
        return keys

    def _recent_video_product_keys(self, days: int = 7) -> set[str]:
        """Chaves de produto dos Shorts enviados ao YouTube nos últimos `days` dias."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        try:
            with self.db._connect() as conn:
                ids = {
                    r[0] for r in conn.execute(
                        "SELECT deal_id FROM published_videos WHERE platform = 'youtube' AND published_at >= ?",
                        (cutoff,),
                    )
                }
        except Exception:
            return set()
        if not ids:
            return set()
        keys: set[str] = set()
        try:
            for d in self.hunter.load_queue_deals(max_age_hours=(days + 3) * 24):
                if d.deal_id in ids:
                    keys |= self._product_keys(d.title, d.url)
        except Exception:
            pass
        try:
            for row in self.db.get_recent_deals(limit=300):
                if str(row.get("deal_id", "")) in ids:
                    keys |= self._product_keys(str(row.get("title") or ""), str(row.get("affiliate_url") or ""))
        except Exception:
            pass
        return keys

    def _load_unpublished_short_deals(
        self,
        limit: int = 3,
        max_age_hours: int = 24,
        fallback_max_age_hours: int = 72,
    ) -> list[Deal]:
        """Carrega as ofertas mais recentes (até max_age_hours) ainda sem vídeo publicado no YouTube.

        Reserva: se não houver nenhuma candidata nessa janela, usa as de até
        fallback_max_age_hours que ainda não têm vídeo no YouTube, mais novas primeiro.
        """
        picked = self._select_unpublished_short_deals(limit, max_age_hours, newest_first=False)
        if picked:
            return picked
        if fallback_max_age_hours and fallback_max_age_hours > max_age_hours:
            picked = self._select_unpublished_short_deals(limit, fallback_max_age_hours, newest_first=True)
            if picked:
                print(
                    f"[shorts] Nenhuma oferta de até {max_age_hours} h sem vídeo; "
                    f"usando reserva de até {fallback_max_age_hours} h ({len(picked)} oferta(s))."
                )
                return picked
        if self.settings.dry_run:
            demo = self.hunter.demo_deals()
            published_ids = self._load_published_json_ids()
            return [
                d for d in demo
                if d.deal_id not in published_ids and not self.db.is_video_published(d.deal_id, "youtube")
            ][: max(1, limit)]
        return []

    def _select_unpublished_short_deals(
        self, limit: int, max_age_hours: int, newest_first: bool = False
    ) -> list[Deal]:
        """Seleciona ofertas de até max_age_hours ainda sem vídeo publicado no YouTube."""
        candidates: list[Deal] = []
        seen_ids: set[str] = set()

        # Fila em ordem reversa: itens adicionados por último (mais novos) vêm primeiro
        recent_queue = list(reversed(self.hunter.load_queue_deals(max_age_hours=max_age_hours)))
        for deal in recent_queue:
            if deal.deal_id not in seen_ids:
                seen_ids.add(deal.deal_id)
                candidates.append(deal)

        for row in self.db.get_recent_deals(limit=50):
            did = str(row.get("deal_id", "")).strip()
            if not did or did in seen_ids:
                continue
            posted_at = str(row.get("posted_at") or "")
            if self.hunter._is_expired(posted_at, max_age_hours):
                continue
            seen_ids.add(did)
            candidates.append(
                Deal(
                    deal_id=did,
                    source=str(row.get("source") or "Oferta"),
                    title=str(row.get("title") or ""),
                    price=float(row.get("price") or 0.0),
                    original_price=row.get("original_price"),
                    discount_percent=int(row.get("discount_percent") or 0),
                    url=str(row.get("affiliate_url") or ""),
                    affiliate_url=str(row.get("affiliate_url") or ""),
                    image_url=str(row.get("image_url") or ""),
                    added_at=posted_at,
                )
            )

        if newest_first:
            # Reserva: mais novas primeiro (data e hora completas), desempatando por maior desconto
            candidates.sort(
                key=lambda d: (self._added_at_sort_key(d.added_at), d.discount_percent, -d.price),
                reverse=True,
            )
        else:
            # Prioriza sempre a data mais recente (YYYY-MM-DD), desempatando por maior desconto
            candidates.sort(
                key=lambda d: ((d.added_at[:10] if d.added_at else ""), d.discount_percent, -d.price),
                reverse=True,
            )
        published_ids = self._load_published_json_ids()
        filtered = [
            d for d in candidates
            if d.deal_id not in published_ids and not self.db.is_video_published(d.deal_id, "youtube")
        ]
        # Trava de repetição (15/12/2026): o mesmo produto não vira dois Shorts em 7 dias,
        # mesmo que tenha entrado duas vezes na fila (outro nº / outro deal_id).
        recent_keys = self._recent_video_product_keys(days=7)
        deduped: list[Deal] = []
        for d in filtered:
            keys = self._product_keys(d.title, d.url or d.affiliate_url)
            if keys & recent_keys:
                print(f"[shorts] Pulando produto que já teve Short nos últimos 7 dias: {d.title[:50]}")
                continue
            recent_keys |= keys
            deduped.append(d)
        filtered = deduped
        target = max(1, limit)
        # Garante cota de até 50% para a loja prioritária: Magazine Luiza durante o teste
        # Magalu (até MAGALU_TEST_UNTIL, inclusive); depois, Amazon BR (priorizando Mais
        # Vendidos e maior desconto; o preço não conta).
        if target >= 2:
            amz_target = target // 2
            prio_key = self._priority_store_key()
            amz_all = [d for d in filtered if prio_key in (d.source or "").lower()]
            other_all = [d for d in filtered if prio_key not in (d.source or "").lower()]
            if prio_key == "amazon":
                amz_all.sort(
                    key=lambda d: (
                        1 if "mais vendido" in (d.title or "").lower() else 0,
                        d.discount_percent,
                    ),
                    reverse=True,
                )
            picked_amz = amz_all[:amz_target]
            picked_other = other_all[: target - len(picked_amz)]
            # Completa caso uma das lojas tenha menos itens disponíveis
            selected = []
            for i in range(max(len(picked_other), len(picked_amz))):
                if i < len(picked_other):
                    selected.append(picked_other[i])
                if i < len(picked_amz):
                    selected.append(picked_amz[i])
            if len(selected) < target:
                used = {d.deal_id for d in selected}
                for d in filtered:
                    if d.deal_id not in used:
                        selected.append(d)
                        used.add(d.deal_id)
                        if len(selected) >= target:
                            break
            return selected[:target]
        return filtered[:target]

    def _post_tiktok_webhook(self, payload: dict) -> str:
        """Envia POST JSON para webhook externo de integração com TikTok."""
        req = urllib.request.Request(
            self.settings.tiktok_webhook_url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "AchadinhosAgent/1.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return f"HTTP {resp.status}"

    def publish_shorts_pipeline(
        self,
        limit: int = 3,
        static_card: bool = False,
        fps: int = 30,
        fetch_remote_image: bool = True,
        with_voiceover: bool = True,
        max_instagram_per_run: int | None = None,
        publish_now: bool = False,
        require_chart: bool = False,
        bf_check: bool = True,
    ) -> list[dict]:
        """Pipeline completo: seleciona ofertas inéditas, gera Shorts 9:16, publica/agenda YouTube, envia Telegram e prepara TikTok."""
        from bf_video import BlackFridayCheckVideo, build_post_texts
        from media_generator import MediaGenerator
        from price_check import evaluate_discount, fetch_zoom_buscape_history, product_key
        from youtube_client import YouTubeUploader, extract_dynamic_tags, next_publish_slot_iso

        fetch_limit = max(limit * 4, 12) if require_chart else limit
        deals = self._load_unpublished_short_deals(limit=fetch_limit)
        if not deals:
            return []

        if hasattr(self, "record_observed_prices"):
            self.record_observed_prices(deals)

        gen = MediaGenerator(self.settings)
        bf_renderer = BlackFridayCheckVideo(gen)
        uploader = YouTubeUploader(self.settings.db_path.parent)
        # Horários de Shorts cancelados na conferência de preço voltam a ficar livres,
        # MAS só se nenhum outro Short ativo (não cancelado) já tiver reocupado o mesmo horário.
        cancelled = self._cancelled_short_ids()
        if cancelled:
            try:
                with self.db._connect() as conn:
                    existing_slots = [
                        r[0] for r in conn.execute(
                            "SELECT scheduled_for FROM published_videos "
                            "WHERE platform = 'youtube' AND scheduled_for IS NOT NULL AND scheduled_for != '' "
                            "AND deal_id NOT IN (%s)" % ",".join("?" * len(cancelled)),
                            tuple(cancelled),
                        )
                    ]
            except Exception:
                existing_slots = list(self.db.get_scheduled_video_slots("youtube"))
        else:
            existing_slots = list(self.db.get_scheduled_video_slots("youtube"))
        tiktok_dir = self.settings.output_dir / "tiktok_prontos"
        tiktok_dir.mkdir(parents=True, exist_ok=True)
        instagram_dir = self.settings.output_dir / "instagram_prontos"
        instagram_dir.mkdir(parents=True, exist_ok=True)

        results: list[dict] = []
        yt_pause_file = self._data_dir() / "youtube_paused.json"
        yt_today = self._count_today_uploads("youtube")
        ig_today = self._count_today_uploads("instagram")
        ig_published_in_run = 0
        non_real_in_run = 0  # equilibrio: no maximo (limit-1) videos que nao sejam "DESCONTO REAL" por rodada
        for idx, deal in enumerate(deals):
            self.monetize_deal(deal, channel="telegram")
            _num = achadinho_num(deal.deal_id)
            num_hint = f" Procure o nº {_num}." if _num else ""
            slug = slugify(deal.title)
            existing_mp4 = gen.shorts_dir / f"{slug}.mp4"

            # Tenta primeiro o formato campeão "Black Friday REAL ou FALSA?" (10s) se houver histórico real
            used_bf_check = False
            bf_verdict = None
            bf_texts: dict[str, str] | None = None
            bf_history_source = "histórico de preços observado pelo canal"
            if bf_check and not static_card and hasattr(self.db, "get_price_history"):
                try:
                    pkey = product_key(deal.url)
                    if hasattr(self.db, "get_price_history_with_source"):
                        hist, hist_source = self.db.get_price_history_with_source(pkey)
                    else:
                        hist = self.db.get_price_history(pkey)
                        hist_source = bf_history_source
                    verdict = evaluate_discount(deal.price, deal.original_price, hist)
                    all_flat_local = (
                        not hist_source.lower().startswith(("zoom", "buscap"))
                        and len({round(p.price, 2) for p in hist}) <= 1
                    )
                    if (verdict.kind == "inconclusivo" or all_flat_local) and fetch_remote_image:
                        print(
                            f"[Shorts] Consultando histórico real no Zoom/Buscapé: {deal.title[:45]}...",
                            flush=True,
                        )
                        ext = fetch_zoom_buscape_history(deal.title, deal.price)
                        if ext is not None:
                            for pt in ext.points:
                                self.db.record_price(
                                    pkey,
                                    pt.price,
                                    None,
                                    source=ext.source,
                                    observed_at=pt.observed_at,
                                )
                            ext_verdict = evaluate_discount(deal.price, deal.original_price, ext.points)
                            if ext_verdict.kind != "inconclusivo":
                                hist = ext.points
                                hist_source = ext.source
                                verdict = ext_verdict
                    if (verdict.kind not in ("inconclusivo", "real") and require_chart
                            and non_real_in_run >= max(1, limit - 1)):
                        print(
                            f"[Shorts] Pulando {verdict.label} para reservar vaga a um DESCONTO REAL: {deal.title[:45]}",
                            flush=True,
                        )
                        continue
                    if verdict.kind != "inconclusivo":
                        print(
                            f"[Shorts] ({idx + 1}/{len(deals)}) Renderizando 'REAL ou FALSA?' ({verdict.label}): {deal.title}",
                            flush=True,
                        )
                        video_path = bf_renderer.render(
                            deal,
                            verdict,
                            hist,
                            hist_source,
                            fps=fps,
                            with_audio=with_voiceover,
                            fetch_remote_image=fetch_remote_image,
                        )
                        used_bf_check = True
                        bf_verdict = verdict
                        bf_history_source = hist_source
                        bf_texts = build_post_texts(
                            deal,
                            verdict,
                            self.settings.site_url,
                            hist_source,
                        )
                except Exception as exc:
                    print(f"[Shorts] Aviso bf_check ({deal.title[:35]}): {exc}", flush=True)

            if used_bf_check:
                pass
            elif require_chart:
                print(
                    f"[Shorts] Pulando (sem gráfico real de histórico): {deal.title}",
                    flush=True,
                )
                continue
            elif existing_mp4.exists() and existing_mp4.stat().st_size > 100_000 and not static_card:
                video_path = existing_mp4
                print(
                    f"[Shorts] ({idx + 1}/{len(deals)}) Reaproveitando vídeo pronto: {video_path.name}",
                    flush=True,
                )
            elif static_card:
                print(f"[Shorts] ({idx + 1}/{len(deals)}) Gerando vídeo (card estático): {deal.title}", flush=True)
                card_path = gen.save_card(deal, fetch_remote_image=fetch_remote_image)
                video_path = gen.save_short_video(
                    card_path,
                    fps=fps,
                    voiceover_text=gen.build_voiceover_script(deal) if with_voiceover else None,
                )
            else:
                print(f"[Shorts] ({idx + 1}/{len(deals)}) Renderizando vídeo 3 atos: {deal.title}", flush=True)
                try:
                    video_path = gen.save_dynamic_short_video(
                        deal,
                        fps=fps,
                        clip_index=idx,
                        fetch_remote_image=fetch_remote_image,
                        with_voiceover=with_voiceover,
                    )
                except RuntimeError as exc:
                    print(f"[Shorts] Pulando ({deal.title[:45]}): {exc}", flush=True)
                    continue

            if publish_now:
                publish_at_iso = None
            else:
                publish_at_iso = next_publish_slot_iso(
                    existing_slots=existing_slots,
                    hours_brt=self.settings.youtube_publish_hours,
                )
                existing_slots.append(publish_at_iso)

            # 1. YouTube Shorts (imediato ou agendado em horários de pico)
            if used_bf_check and bf_texts:
                yt_title = bf_texts["titulo"]
                yt_desc = (
                    f"{bf_texts['descricao']}\n\n"
                    f"🌐 Vitrine: {self.settings.site_url}\n"
                    f"📲 Reserva: ofertas no Telegram {self.settings.channel_invite_link}\n"
                    "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n"
                    "\n"
                    "#shorts #publi #linkdeafiliado"
                )
            else:
                disc_store_tag = (
                    f" (-{deal.discount_percent}% OFF {store_phrase(deal.source)})"
                    if deal.discount_percent > 0
                    else f" {store_phrase(deal.source)}"
                )
                yt_title = build_youtube_title(deal)
                yt_desc = (
                    f"🔥 {deal.title}\n"
                    f"💰 Por {format_brl(deal.price)}{disc_store_tag}\n\n"
                    f"🔗 O link com desconto está na VITRINE: toque no link do perfil do canal{num_hint}\n"
                    f"🌐 Vitrine: {self.settings.site_url}\n"
                    f"📲 Reserva: ofertas no Telegram {self.settings.channel_invite_link}\n"
                    "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n"
                    "\n"
                    "#shorts #ofertas #achadinhos #promocao #publi"
                )
            yt_tags = extract_dynamic_tags(deal.title, store=deal.source)

            yt_url = ""
            yt_status = "dry_run"
            if not self.settings.dry_run:
                if yt_pause_file.exists():
                    yt_status = "paused_wrong_channel"
                    print(f"[Shorts] YouTube pausado ({yt_pause_file.name})", flush=True)
                elif yt_today >= max(0, self.settings.max_youtube_per_day):
                    yt_status = "daily_limit_reached"
                    print(f"[Shorts] Limite diário do YouTube atingido ({yt_today}/{self.settings.max_youtube_per_day})", flush=True)
                elif uploader.has_token():
                    if publish_now:
                        print(
                            "[Shorts] Subindo para o YouTube Shorts (PUBLICAÇÃO IMEDIATA)...",
                            flush=True,
                        )
                    else:
                        print(
                            f"[Shorts] Subindo para o YouTube Shorts (agendado p/ {publish_at_iso})...",
                            flush=True,
                        )
                    try:
                        yt_url = uploader.upload_short(
                            video_path=video_path,
                            title=yt_title,
                            description=yt_desc,
                            tags=yt_tags,
                            publish_at_iso=publish_at_iso,
                            store=deal.source,
                            expected_channel_id=self.settings.yt_channel_id,
                            pause_file=yt_pause_file,
                        )
                        yt_status = "published" if publish_now else "scheduled"
                        yt_today += 1
                        self.db.mark_video_published(
                            deal_id=deal.deal_id,
                            platform="youtube",
                            video_path=str(video_path),
                            remote_url=yt_url,
                            scheduled_for=publish_at_iso or "",
                        )
                        self._record_social_upload(
                            deal.deal_id,
                            "youtube",
                            yt_url,
                            scheduled_for=publish_at_iso or "",
                        )
                    except Exception as exc:
                        yt_status = f"error:{type(exc).__name__}"
                        print(f"[Shorts] Aviso YouTube ({deal.title[:35]}): {exc}", flush=True)
                else:
                    yt_status = "no_token"

            # 2. Telegram (vídeo com preço, desconto e botão afiliado)
            tg_status = "dry_run"
            if not self.settings.dry_run:
                if self.db.is_video_published(deal.deal_id, "telegram"):
                    tg_status = "already_published"
                elif self.settings.telegram_channel_id:
                    price_line = f"✅ <b>Por: {format_brl(deal.price)}</b>"
                    if deal.discount_percent > 0:
                        price_line += f" (<b>-{deal.discount_percent}% OFF</b>)"
                    tg_caption = (
                        f"🔥 <b>{deal.title}</b>\n\n"
                        f"{price_line}\n"
                        f"🏬 Loja: {deal.source}\n"
                        f'🛒 <a href="{html.escape(link_do_post(deal, "telegram", self.settings.site_url))}"><b>PEGAR OFERTA AGORA</b></a>\n\n'
                        "⚡ <i>Preço sujeito a alteração a qualquer momento. #publi · link de afiliado</i>"
                    )
                    self.telegram.send_video(
                        self.settings.telegram_channel_id,
                        video_path,
                        tg_caption,
                        button_text=self._deal_cta_label(deal),
                        button_url=link_do_post(deal, "telegram", self.settings.site_url),
                        extra_buttons=[self._share_button(deal)],
                        second_row_buttons=[BOT_SEARCH_BUTTON],
                    )
                    self.db.mark_video_published(
                        deal_id=deal.deal_id,
                        platform="telegram",
                        video_path=str(video_path),
                        remote_url=self.settings.channel_invite_link,
                    )
                    tg_status = "published"
                else:
                    tg_status = "no_channel"

            # 3. TikTok (versão limpa SEM clipe de IA do gato — reaproveita bf_check direto se usado!)
            slug = slugify(deal.title)[:55]
            if used_bf_check and bf_verdict:
                tiktok_caption = (
                    f"🧐 REAL ou FALSA? {deal.title} por {format_brl(deal.price)} → {bf_verdict.label}!\n"
                    f"🔗 O link com desconto está na vitrine: link na bio!{num_hint}\n"
                    "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n"
                    f"#blackfriday #blackfraude #achadinhos #ofertas #{slugify(deal.source).replace('-', '')} #publi"
                )
            else:
                tt_disc = f" (-{deal.discount_percent}% OFF)" if deal.discount_percent > 0 else f" {store_phrase(deal.source)}"
                tiktok_caption = (
                    f"🔥 {deal.title} por {format_brl(deal.price)}{tt_disc}!\n"
                    f"🔗 O link com desconto está na vitrine: link na bio!{num_hint}\n"
                    "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n"
                    f"#achadinhos #ofertas #promocao #{slugify(deal.source).replace('-', '')} #tiktokmademebuyit #publi"
                )
            tiktok_status = "ready_folder"
            tiktok_target = ""
            tt_mp4 = tiktok_dir / f"{slug}.mp4"
            if static_card or used_bf_check:
                shutil.copy2(video_path, tt_mp4)
            else:
                gen.save_dynamic_short_video(
                    deal,
                    fps=fps,
                    clip_index=idx,
                    fetch_remote_image=fetch_remote_image,
                    with_voiceover=with_voiceover,
                    use_ai_hook_clip=False,
                    output_path=tt_mp4,
                )

            tt_publish_id = ""
            # Desde 15/12/2026 o TikTok é agendado pelo TikTok Studio (tiktok_studio.py, Chrome do Fabio);
            # os rascunhos pela API só voltam com TIKTOK_API_DRAFTS=on.
            tt_uploader = self.tiktok_uploader() if os.getenv("TIKTOK_API_DRAFTS", "on").lower() != "off" else None
            if (
                tt_uploader
                and not self.settings.dry_run
                and not self.db.is_video_published(deal.deal_id, "tiktok")
            ):
                (tiktok_dir / f"{slug}.txt").write_text(tiktok_caption + "\n", encoding="utf-8")
                try:
                    tt_publish_id = tt_uploader.upload_draft(tt_mp4)
                    tiktok_status = "inbox_draft"
                    tiktok_target = "Notificação no app do TikTok (cole a legenda do .txt)"
                    self.db.mark_video_published(
                        deal_id=deal.deal_id,
                        platform="tiktok",
                        video_path=str(tt_mp4),
                        remote_url=f"tiktok_inbox:{tt_publish_id}",
                    )
                except Exception as exc:  # cai para a pasta de prontos
                    print(f"[Shorts] Aviso TikTok API ({deal.title[:35]}): {exc}", flush=True)

            if tt_publish_id:
                pass  # já enviado como rascunho pela API oficial
            elif self.settings.tiktok_webhook_url and not self.settings.dry_run:
                payload = {
                    "video_path": str(tt_mp4),
                    "caption": tiktok_caption,
                    "deal_id": deal.deal_id,
                    "title": deal.title,
                    "price": deal.price,
                    "discount_percent": deal.discount_percent,
                    "store": deal.source,
                }
                self._post_tiktok_webhook(payload)
                tiktok_status = "webhook_sent"
                tiktok_target = self.settings.tiktok_webhook_url
                self.db.mark_video_published(
                    deal_id=deal.deal_id,
                    platform="tiktok",
                    video_path=str(tt_mp4),
                    remote_url=self.settings.tiktok_webhook_url,
                )
            else:
                tt_txt = tiktok_dir / f"{slug}.txt"
                tt_txt.write_text(tiktok_caption + "\n", encoding="utf-8")
                tiktok_target = str(tt_mp4)
                if not self.settings.dry_run and not self.db.is_video_published(deal.deal_id, "tiktok"):
                    self.db.mark_video_published(
                        deal_id=deal.deal_id,
                        platform="tiktok",
                        video_path=str(tt_mp4),
                        remote_url="",
                    )

            # 4. Instagram Reels (Meta Graph API oficial ou pasta instagram_prontos/, sem URL externa na legenda)
            if used_bf_check and bf_verdict:
                ig_caption = (
                    f"🧐 REAL ou FALSA? {deal.title} por {format_brl(deal.price)} → {bf_verdict.label}!\n\n"
                    f"📊 Histórico verificado no {bf_history_source}\n"
                    f"🔗 O link com desconto está na vitrine: link na bio!{num_hint}\n"
                    f"📲 Reserva: ofertas no Telegram {self.settings.channel_invite_link}\n"
                    "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n"
                    "\n"
                    f"#blackfriday #blackfraude #achadinhos #ofertas #{slugify(deal.source).replace('-', '')} #reelsbrasil #publi"
                )
            else:
                ig_disc = (
                    f" (-{deal.discount_percent}% OFF {store_phrase(deal.source)})"
                    if deal.discount_percent > 0
                    else f" {store_phrase(deal.source)}"
                )
                ig_caption = (
                    f"🔥 {deal.title} por {format_brl(deal.price)}{ig_disc}!\n\n"
                    f"🔗 O link com desconto está na vitrine: link na bio!{num_hint}\n"
                    f"📲 Reserva: ofertas no Telegram {self.settings.channel_invite_link}\n"
                    "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n"
                    "\n"
                    f"#achadinhos #ofertas #promocao #{slugify(deal.source).replace('-', '')} #reelsbrasil #desconto #publi"
                )
            ig_status = "ready_folder"
            ig_url = ""
            ig_mp4 = instagram_dir / f"{slug}.mp4"
            ig_txt = instagram_dir / f"{slug}.txt"
            ig_within_quota = (
                (max_instagram_per_run is None or ig_published_in_run < max(0, max_instagram_per_run))
                and (ig_today + ig_published_in_run) < max(0, self.settings.max_instagram_per_day)
            )
            if not self.settings.dry_run and self.instagram.enabled and ig_within_quota:
                if self.db.is_video_published(deal.deal_id, "instagram"):
                    ig_status = "already_published"
                else:
                    print(f"[Shorts] Publicando Reel no Instagram ({deal.title[:40]})...", flush=True)
                    try:
                        ig_url = self.instagram.publish_reel(video_path, caption=ig_caption)
                        ig_status = "published"
                        ig_published_in_run += 1
                        self.db.mark_video_published(
                            deal_id=deal.deal_id,
                            platform="instagram",
                            video_path=str(video_path),
                            remote_url=ig_url,
                        )
                        self._record_social_upload(deal.deal_id, "instagram", ig_url)
                    except Exception as exc:
                        ig_status = f"error:{type(exc).__name__}"
                        print(f"[Shorts] Aviso Instagram ({deal.title[:35]}): {exc}", flush=True)
            else:
                shutil.copy2(video_path, ig_mp4)
                ig_txt.write_text(ig_caption + "\n", encoding="utf-8")
                ig_url = str(ig_mp4)
                if not self.settings.dry_run and self.instagram.enabled and not ig_within_quota:
                    ig_status = "queued_for_later"

            results.append(
                {
                    "deal_id": deal.deal_id,
                    "title": deal.title,
                    "video_path": str(video_path),
                    "youtube_status": yt_status,
                    "youtube_url": yt_url,
                    "scheduled_for": publish_at_iso or "immediate",
                    "telegram_status": tg_status,
                    "tiktok_status": tiktok_status,
                    "tiktok_target": tiktok_target,
                    "instagram_status": ig_status,
                    "instagram_target": ig_url,
                }
            )
            if used_bf_check and bf_verdict and bf_verdict.kind != "real":
                non_real_in_run += 1
            if len(results) >= limit:
                break

        return results

    def publish_pending_instagram_reels(self, limit: int = 2) -> list[dict]:
        """Publica no Instagram Reels os vídeos recentes já gerados (ex.: 09h) ainda pendentes no Instagram."""
        if not self.instagram.enabled:
            return []

        instagram_dir = self.settings.output_dir / "instagram_prontos"
        recent = self.db.get_published_videos(limit=60)
        seen_deals: set[str] = set()
        results: list[dict] = []

        for row in recent:
            if len(results) >= max(1, limit):
                break
            deal_id = str(row.get("deal_id") or "").strip()
            if not deal_id or deal_id in seen_deals:
                continue
            if self.db.is_video_published(deal_id, "instagram"):
                seen_deals.add(deal_id)
                continue

            v_path = Path(str(row.get("video_path") or ""))
            if not v_path.exists():
                continue
            v_low = str(v_path).lower()
            if "youtube_long" in v_low or "tiktok_prontos" in v_low:
                continue
            seen_deals.add(deal_id)

            # Tenta legenda salva em output/instagram_prontos/<slug>.txt
            txt_candidate = instagram_dir / f"{v_path.stem[:55]}.txt"
            if not txt_candidate.exists():
                txt_candidate = instagram_dir / f"{v_path.stem}.txt"
            if txt_candidate.exists():
                caption = txt_candidate.read_text(encoding="utf-8").strip()
            else:
                caption = (
                    "🔥 Oferta relâmpago verificada hoje!\n\n"
                    "🔗 O link com desconto está na vitrine: link na bio!\n"
                    f"📲 Reserva: ofertas no Telegram {self.settings.channel_invite_link}\n"
                    "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n\n"
                    "#achadinhos #ofertas #promocao #reelsbrasil #desconto"
                )

            if self.settings.dry_run:
                results.append(
                    {"deal_id": deal_id, "video_path": str(v_path), "status": "dry_run", "url": ""}
                )
                continue

            print(f"[Instagram] Publicando Reel espaçado: {v_path.name}...", flush=True)
            try:
                reel_url = self.instagram.publish_reel(v_path, caption=caption)
                self.db.mark_video_published(
                    deal_id=deal_id,
                    platform="instagram",
                    video_path=str(v_path),
                    remote_url=reel_url,
                )
                results.append(
                    {"deal_id": deal_id, "video_path": str(v_path), "status": "published", "url": reel_url}
                )
            except Exception as exc:
                print(f"[Instagram] Aviso ({v_path.name}): {exc}", flush=True)
                results.append(
                    {"deal_id": deal_id, "video_path": str(v_path), "status": f"error:{type(exc).__name__}", "url": ""}
                )

        return results

    def _recent_video_deal_ids(self, limit: int = 6) -> list[str]:
        """Retorna os deal_ids dos últimos vídeos publicados (mais recentes primeiro)."""
        log = self._load_social_log()
        timed: list[tuple[str, str]] = []
        for did, entry in log.items():
            if not isinstance(entry, dict):
                continue
            latest = ""
            for plat in ("youtube", "instagram"):
                info = entry.get(plat)
                if isinstance(info, dict):
                    ts = str(info.get("uploaded_at") or "")
                    if ts > latest:
                        latest = ts
            if latest:
                timed.append((latest, str(did)))
        timed.sort(reverse=True)
        return [did for _, did in timed[:limit]]

    def export_whatsapp_pack(self, limit: int = 3, send_to_admin: bool = False) -> tuple[Path, list[str], bool]:
        """Seleciona ofertas recentes (equilibrando Amazon BR e ML), salva posts_whatsapp.txt e opcionalmente envia ao admin no Telegram."""
        queue = list(reversed(self.hunter.load_queue_deals())) or self.hunter.demo_deals()
        target = max(1, limit)
        amz = [d for d in queue if "amazon" in (d.source or "").lower() and 20 <= float(d.price or 0) <= 250]
        ml = [d for d in queue if "mercado livre" in (d.source or "").lower() and 20 <= float(d.price or 0) <= 250]

        picked: list[Deal] = []
        seen: set[str] = set()
        ai = mi = 0
        # Alterna Amazon BR e Mercado Livre para gerar cliques nas duas lojas
        while len(picked) < target and (ai < len(amz) or mi < len(ml)):
            if ai < len(amz):
                d = amz[ai]
                ai += 1
                if d.deal_id not in seen:
                    seen.add(d.deal_id)
                    picked.append(d)
            if len(picked) >= target:
                break
            if mi < len(ml):
                d = ml[mi]
                mi += 1
                if d.deal_id not in seen:
                    seen.add(d.deal_id)
                    picked.append(d)

        for d in queue:
            if len(picked) >= target:
                break
            if d.deal_id not in seen:
                seen.add(d.deal_id)
                picked.append(d)

        blocks: list[str] = []
        for d in picked[:target]:
            self.monetize_deal(d, channel="whatsapp")
            blocks.append(self.copywriter.build_whatsapp_post(d))

        out_txt = self.settings.output_dir / "posts_whatsapp.txt"
        out_txt.parent.mkdir(parents=True, exist_ok=True)
        out_txt.write_text("\n\n==============================\n\n".join(blocks) + "\n", encoding="utf-8")

        sent = False
        admin_id = (self.settings.telegram_admin_id or "").strip()
        if send_to_admin and admin_id and self.settings.telegram_bot_token and not self.settings.dry_run:
            self.telegram.send_message(
                admin_id,
                f"📲 <b>{len(blocks)} ofertas prontas para o Canal do WhatsApp</b> (copie e cole cada mensagem abaixo):",
                parse_mode="HTML",
            )
            for msg in blocks:
                self.telegram.send_message(admin_id, msg, parse_mode="")
            sent = True
        return out_txt, blocks, sent

    def export_new_whatsapp_posts(self, max_items: int = 8) -> tuple[Path, list[str]]:
        """Exporta apenas as ofertas novas da vitrine/fila ainda não enviadas ao WhatsApp (sem repetir)."""
        state_path = self._data_dir() / "whatsapp_exported.json"
        first_run = not state_path.exists()
        seen_ids: set[str] = set()
        if state_path.exists():
            try:
                raw = json.loads(state_path.read_text(encoding="utf-8-sig"))
                if isinstance(raw, list):
                    seen_ids = {str(x) for x in raw}
            except (json.JSONDecodeError, OSError):
                seen_ids = set()

        queue_newest = list(reversed(self.hunter.load_queue_deals()))
        new_deals = [d for d in queue_newest if d.deal_id not in seen_ids]
        selected = new_deals[: max(1, max_items)]

        blocks: list[str] = []
        for d in selected:
            self.monetize_deal(d, channel="whatsapp")
            blocks.append(self.copywriter.build_whatsapp_post(d))

        if first_run:
            # Na primeira execução, marca a fila antiga como vista para só enviar novidades reais nas próximas rodadas
            seen_ids.update(d.deal_id for d in queue_newest)
        else:
            seen_ids.update(d.deal_id for d in selected)

        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(sorted(seen_ids), ensure_ascii=False, indent=2), encoding="utf-8")

        out_txt = self.settings.output_dir / "posts_whatsapp.txt"
        out_txt.parent.mkdir(parents=True, exist_ok=True)
        if blocks:
            out_txt.write_text("\n\n==============================\n\n".join(blocks) + "\n", encoding="utf-8")
        return out_txt, blocks

    def rebuild_site_newest_first(self) -> tuple[Path, int]:
        """Reconstrói a vitrine site/ colocando as ofertas mais recentes (final da fila) no topo."""
        queue_deals = list(reversed(self.hunter.load_queue_deals()))
        recent_video_ids = set(self._recent_video_deal_ids(limit=6))
        deals_payload = [
            {
                "deal_id": d.deal_id,
                "title": d.title,
                "source": d.source,
                "price": d.price,
                "original_price": d.original_price,
                "discount_percent": d.discount_percent,
                "url": d.url,
                "affiliate_url": self.converter.convert(d.url, channel="site").affiliate_url,
                "image_url": d.image_url,
                "featured_video": d.deal_id in recent_video_ids,
                "added_at": str(getattr(d, "added_at", "") or ""),
                "coupon": str(getattr(d, "coupon", "") or ""),
                "coupon_note": str(getattr(d, "coupon_note", "") or ""),
            }
            for d in queue_deals
        ]
        if not deals_payload:
            deals_payload = self.db.get_recent_deals(limit=50)
        index_path = self.site_builder.build(deals_payload, mais_clicados=fetch_top_clicked(self.settings.click_tracker_url))
        return index_path, len(deals_payload)

    def run_daemon(self) -> None:
        """Loop contínuo: publica ofertas no canal no intervalo configurado, roda Shorts diários (se ativo) e atende bot."""
        from youtube_client import BRT_TZ

        interval_sec = max(60, self.settings.interval_minutes * 60)
        next_cycle_at = 0.0
        print(
            f"[Agente] Iniciado em modo contínuo (DRY_RUN={self.settings.dry_run}, "
            f"ciclo a cada {self.settings.interval_minutes} min, "
            f"AUTO_UPLOAD_YOUTUBE={self.settings.auto_upload_youtube}). Pressione Ctrl+C para parar.",
            flush=True,
        )

        try:
            while True:
                now = time.time()
                if now >= next_cycle_at:
                    deals = self.run_cycle(demo=False)
                    print(
                        f"[Agente] Ciclo concluído: {len(deals)} oferta(s) processada(s).",
                        flush=True,
                    )
                    if self.settings.auto_upload_youtube and not self.settings.dry_run:
                        today_brt = datetime.now(BRT_TZ).strftime("%Y-%m-%d")
                        if self.db.get_state("last_shorts_publish_date", "") != today_brt:
                            try:
                                shorts_res = self.publish_shorts_pipeline(
                                    limit=max(1, len(self.settings.youtube_publish_hours))
                                )
                                self.db.set_state("last_shorts_publish_date", today_brt)
                                print(
                                    f"[Shorts] Pipeline diário concluído: {len(shorts_res)} vídeo(s) processado(s).",
                                    flush=True,
                                )
                            except Exception as exc:
                                print(f"[Shorts] Erro no pipeline diário: {exc}", flush=True)
                    next_cycle_at = now + interval_sec

                if self.settings.telegram_bot_token and not self.settings.dry_run:
                    handled = self.poll_bot_once()
                    if handled:
                        print(f"[Bot] {handled} atendimento(s) realizado(s).", flush=True)
                else:
                    time.sleep(5)
        except KeyboardInterrupt:
            print("\n[Agente] Encerrado com segurança.", flush=True)

