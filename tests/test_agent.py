"""Testes automatizados do Agente de Ofertas."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from affiliate import AffiliateConverter
from agent import AffiliateAgent
from bluesky_client import build_facets
from config import Settings
from copywriter import Copywriter
from database import DealDatabase
from scraper import Deal


class TestAffiliateAgent(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        base = Path(self.tmpdir.name)
        self.settings = Settings(
            amazon_affiliate_tag="meucanal-20",
            ml_affiliate_matt_tool="123456",
            ml_affiliate_matt_word="ofertas_bot",
            shopee_affiliate_id="998877",
            magalu_store_slug="magazinecacaofertasbrsp",
            dry_run=True,
            db_path=base / "test_deals.db",
            output_dir=base / "output",
        )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_amazon_asin_conversion(self) -> None:
        conv = AffiliateConverter(self.settings)
        res = conv.convert("https://www.amazon.com.br/Echo-Dot/dp/B09B8VGCR8/ref=sr_1_1?keywords=echo")
        self.assertTrue(res.monetized)
        self.assertEqual(res.store, "Amazon")
        self.assertEqual(res.affiliate_url, "https://www.amazon.com.br/dp/B09B8VGCR8?tag=meucanal-20")

    def test_mercadolivre_conversion(self) -> None:
        conv = AffiliateConverter(self.settings)
        res = conv.convert("https://www.mercadolivre.com.br/fone-jbl/p/MLB12345")
        self.assertTrue(res.monetized)
        self.assertEqual(res.store, "Mercado Livre")
        self.assertIn("matt_tool=123456", res.affiliate_url)
        self.assertIn("matt_word=ofertas_bot", res.affiliate_url)

    def test_shopee_conversion(self) -> None:
        conv = AffiliateConverter(self.settings)
        res = conv.convert("https://shopee.com.br/produto-i.123.456")
        self.assertTrue(res.monetized)
        self.assertEqual(res.store, "Shopee")
        self.assertTrue(res.affiliate_url.startswith("https://s.shopee.com.br/an_redir?"))
        self.assertIn("affiliate_id=998877", res.affiliate_url)
        self.assertIn("origin_link=https%3A%2F%2Fshopee.com.br%2Fproduto-i.123.456", res.affiliate_url)

    def test_magalu_conversion(self) -> None:
        conv = AffiliateConverter(self.settings)
        res1 = conv.convert(
            "https://www.magazineluiza.com.br/air-fryer-mondial/p/235678900/ep/efri/?partner_id=999"
        )
        self.assertTrue(res1.monetized)
        self.assertEqual(res1.store, "Magazine Luiza")
        self.assertEqual(
            res1.affiliate_url,
            "https://www.magazinevoce.com.br/magazinecacaofertasbrsp/air-fryer-mondial/p/235678900/ep/efri/",
        )
        res2 = conv.convert(
            "https://www.magazinevoce.com.br/outraloja/air-fryer-mondial/p/235678900/ep/efri/"
        )
        self.assertTrue(res2.monetized)
        self.assertEqual(
            res2.affiliate_url,
            "https://www.magazinevoce.com.br/magazinecacaofertasbrsp/air-fryer-mondial/p/235678900/ep/efri/",
        )

    def test_database_deduplication_and_queries(self) -> None:
        db = DealDatabase(self.settings.db_path)
        self.assertFalse(db.is_posted("deal_1"))
        db.mark_posted("deal_1", "Amazon", "Echo Dot", 249.0, 429.0, 42, "https://amazon.com.br/dp/X?tag=t")
        self.assertTrue(db.is_posted("deal_1"))
        self.assertEqual(db.count_posted(), 1)

        db.log_user_search("u1", "joao", "airfryer", 3)
        db.log_user_search("u2", "maria", "AirFryer", 3)
        db.log_user_search("u3", "ana", "ssd", 2)
        self.assertEqual(db.get_top_user_queries(limit=2), ["airfryer", "ssd"])

    def test_copywriter_outputs(self) -> None:
        cw = Copywriter(self.settings)
        deal = Deal(
            deal_id="d1",
            source="Amazon",
            title="Kindle 11ª Geração",
            price=399.0,
            original_price=499.0,
            discount_percent=20,
            url="https://www.amazon.com.br/dp/B09SWW583J",
            affiliate_url="https://www.amazon.com.br/dp/B09SWW583J?tag=meucanal-20",
            monetized=True,
        )
        post = cw.build_telegram_post(deal)
        self.assertIn("Kindle 11ª Geração", post)
        self.assertIn("R$ 399,00", post)
        self.assertIn("-20% OFF", post)
        self.assertIn("tag=meucanal-20", post)

        script = cw.build_attraction_script(deal)
        self.assertIn("Roteiro de Atração", script)
        self.assertIn("https://t.me/", script)

        top5 = cw.build_top5_telegram_post([deal])
        self.assertIn("TOP 5 MAIORES DESCONTOS", top5)
        self.assertIn("Kindle 11ª Geração", top5)

        wa = cw.build_whatsapp_post(deal)
        self.assertIn("*Por: R$ 399,00*", wa)
        self.assertIn("~R$ 499,00~", wa)

    def test_demo_cycle_end_to_end(self) -> None:
        agent = AffiliateAgent(self.settings)
        deals = agent.run_cycle(demo=True)
        self.assertEqual(len(deals), self.settings.max_posts_per_cycle)
        self.assertTrue((self.settings.output_dir / "preview_ofertas.md").exists())
        self.assertTrue((self.settings.output_dir / "posts_atracao.md").exists())
        site_index = self.settings.db_path.parent / "site" / "index.html"
        self.assertTrue(site_index.exists())
        html_content = site_index.read_text(encoding="utf-8")
        self.assertIn("application/ld+json", html_content)
        self.assertIn("tag=meucanal-20", html_content)
        sitemap = self.settings.db_path.parent / "site" / "sitemap.xml"
        self.assertTrue(sitemap.exists())
        sitemap_text = sitemap.read_text(encoding="utf-8")
        self.assertIn("/ofertas/", sitemap_text)
        self.assertIn("/categoria/", sitemap_text)

    def test_bluesky_facets_utf8(self) -> None:
        text = "🔥 Oferta! https://achadinhos-ofertas-7316.netlify.app #ofertas #promocao"
        facets = build_facets(text)
        self.assertEqual(len(facets), 3)
        raw = text.encode("utf-8")
        link_slice = raw[facets[0]["index"]["byteStart"] : facets[0]["index"]["byteEnd"]].decode("utf-8")
        self.assertEqual(link_slice, "https://achadinhos-ofertas-7316.netlify.app")

    def test_media_generator_card_and_video(self) -> None:
        from media_generator import MediaGenerator

        gen = MediaGenerator(self.settings)
        deal = Deal(
            deal_id="m1",
            source="Amazon",
            title="Garrafa Térmica Contigo Matterhorn 591ml",
            price=44.63,
            original_price=109.90,
            discount_percent=59,
            url="https://www.amazon.com.br/dp/B07TEST123",
        )
        card_path = gen.save_card(deal, fetch_remote_image=False)
        self.assertTrue(card_path.exists())
        video_path = gen.save_short_video(card_path, duration_seconds=1, fps=10)
        self.assertTrue(video_path.exists())
        self.assertGreater(video_path.stat().st_size, 1000)

    def test_viral_studio_and_beat_wav(self) -> None:
        from media_generator import generate_subtle_beat_wav
        from viral_studio import ViralStudio

        studio = ViralStudio(self.settings)
        ep, ep_dir = studio.create_episode_pack(use_ai=False)
        self.assertEqual(ep.episode_number, 2)
        self.assertEqual(len(ep.scenes), 3)
        self.assertTrue((ep_dir / "episode.json").exists())
        self.assertTrue((ep_dir / "prompt_claude_flow.txt").exists())
        self.assertTrue((ep_dir / "prompt_claude_publicar.txt").exists())

        wav_path = self.settings.output_dir / "test_beat.wav"
        generate_subtle_beat_wav(1.5, wav_path)
        self.assertTrue(wav_path.exists())
        self.assertGreater(wav_path.stat().st_size, 10000)

    def test_hybrid_product_short(self) -> None:
        from media_generator import MediaGenerator

        gen = MediaGenerator(self.settings)
        deal = Deal(
            deal_id="h1",
            source="Shopee",
            title="Escova Elétrica 9 em 1",
            price=67.99,
            original_price=129.90,
            discount_percent=48,
            url="https://shopee.com.br/product/1/2",
        )
        card = gen.save_card(deal, fetch_remote_image=False)
        demo_clip = gen.save_short_video(card, duration_seconds=1, fps=10, voiceover_text=None)
        hybrid = gen.build_hybrid_product_short(
            demo_clip,
            title="Escova Elétrica 9 em 1",
            price=67.99,
            original_price=129.90,
            store="Shopee",
            intro_clip_path=demo_clip,
            add_subtle_beat=False,
        )
        self.assertTrue(hybrid.exists())
        self.assertGreater(hybrid.stat().st_size, 1000)

    def test_youtube_short_metadata(self) -> None:
        from youtube_client import build_short_metadata

        meta = build_short_metadata(
            "Oferta Caixa de Som Bluetooth R$ 79",
            "Link no perfil!",
            publish_at_iso="2026-11-21T14:00:00Z",
            store="Shopee",
        )
        self.assertIn("#shorts", meta["snippet"]["title"])
        self.assertEqual(meta["status"]["privacyStatus"], "private")
        self.assertEqual(meta["status"]["publishAt"], "2026-11-21T14:00:00Z")
        self.assertFalse(meta["status"]["selfDeclaredMadeForKids"])
        self.assertIn("shopee", meta["snippet"]["tags"])
        self.assertIn("bluetooth", meta["snippet"]["tags"])

    def test_database_image_url_migration(self) -> None:
        import sqlite3

        legacy_db = self.settings.db_path.parent / "legacy_deals.db"
        conn = sqlite3.connect(legacy_db)
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE posted_deals (
                        deal_id TEXT PRIMARY KEY,
                        source TEXT NOT NULL,
                        title TEXT NOT NULL,
                        price REAL NOT NULL,
                        original_price REAL,
                        discount_percent INTEGER NOT NULL,
                        affiliate_url TEXT NOT NULL,
                        posted_at TEXT NOT NULL
                    )
                    """
                )
        finally:
            conn.close()

        db = DealDatabase(legacy_db)
        db.mark_posted(
            "d_img",
            "Amazon",
            "Air Fryer Oster",
            259.89,
            449.90,
            42,
            "https://www.amazon.com.br/dp/B0CW2K5L1B?tag=meucanal-20",
            image_url="https://m.media-amazon.com/images/I/test.jpg",
        )
        recent = db.get_recent_deals(limit=5)
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["image_url"], "https://m.media-amazon.com/images/I/test.jpg")

    def test_site_builder_seo_h1_categories_and_controls(self) -> None:
        from site_builder import SiteBuilder, classify_category

        self.assertEqual(classify_category("Air Fryer Britânia 8L")[0], "casa")
        self.assertEqual(classify_category("Kit 10 Potes de Vidro Marmita")[0], "casa")
        self.assertEqual(classify_category("Garrafa Térmica Contigo")[0], "casa")
        self.assertEqual(classify_category("Headset Gamer Redragon Zeus")[0], "games")
        self.assertEqual(classify_category("Pen Drive SanDisk 128GB")[0], "eletronicos")
        self.assertEqual(classify_category("Carregador Turbo 120W Cabo USB-C")[0], "eletronicos")

        self.settings.whatsapp_channel_link = "https://whatsapp.com/channel/test123"
        sb = SiteBuilder(self.settings)
        deals = [
            {
                "title": "Air Fryer Britânia 8L Visor Glass",
                "source": "Mercado Livre",
                "price": 245.96,
                "original_price": 489.0,
                "discount_percent": 50,
                "url": "https://www.mercadolivre.com.br/air-fryer/p/MLB123",
                "image_url": "https://example.com/airfryer.jpg",
            },
            {
                "title": "Kit 10 Potes de Vidro Marmita",
                "source": "Mercado Livre",
                "price": 66.0,
                "original_price": 140.0,
                "discount_percent": 53,
                "url": "https://www.mercadolivre.com.br/potes/p/MLB456",
                "image_url": "https://example.com/potes.jpg",
            },
        ]
        index_path = sb.build(deals)
        home_html = index_path.read_text(encoding="utf-8")
        self.assertIn("Amazon, Mercado Livre e Shopee", home_html)
        self.assertIn("twitter:card", home_html)
        self.assertIn("data-store-filter", home_html)
        self.assertIn("sortSelect", home_html)
        self.assertIn("matt_word=achadinhosvitrine", home_html)

        offer_html = (sb.site_dir / "ofertas" / "air-fryer-britania-8l-visor-glass" / "index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("<h1>Air Fryer Britânia 8L Visor Glass</h1>", offer_html)
        self.assertIn('<p class="brand-title">', offer_html)
        self.assertIn("sticky-cta", offer_html)
        self.assertIn('name="twitter:image" content="https://example.com/airfryer.jpg"', offer_html)

        cat_html = (sb.site_dir / "categoria" / "casa" / "index.html").read_text(encoding="utf-8")
        self.assertIn("whatsapp.com/channel/test123", cat_html)
        self.assertIn("Amazon, Mercado Livre e Shopee", cat_html)

    def test_viral_overlay_safe_zone(self) -> None:
        from media_generator import VIRAL_PILL_Y, VIRAL_SIDE_MARGIN, VIRAL_TG_BAR_BOTTOM, VIRAL_TG_BAR_TOP

        self.assertGreaterEqual(VIRAL_PILL_Y, 1180)
        self.assertLessEqual(VIRAL_TG_BAR_BOTTOM, 1480)
        self.assertGreater(VIRAL_TG_BAR_TOP, VIRAL_PILL_Y)
        self.assertGreaterEqual(VIRAL_SIDE_MARGIN, 100)

    def test_bluesky_safe_truncation(self) -> None:
        from bluesky_client import BlueskyClient

        long_deal = Deal(
            deal_id="bsky1",
            source="Mercado Livre",
            title="Produto Com Nome Extremamente Longo " * 12,
            price=199.90,
            original_price=399.90,
            discount_percent=50,
            url="https://www.mercadolivre.com.br/x/p/MLB999",
        )
        page_url = "https://achadinhos-ofertas-7316.netlify.app/ofertas/produto-muito-longo-teste/"
        channel_url = "https://t.me/achadinhos_ofertas_br_7316"
        text = BlueskyClient.format_deal_text(long_deal, page_url, channel_url)
        self.assertLessEqual(len(text), 300)
        self.assertIn(page_url, text)
        self.assertIn(channel_url, text)
        self.assertIn("#ofertas #promocao #achadinhos", text)

    def test_affiliate_channel_tracking(self) -> None:
        conv = AffiliateConverter(self.settings)
        amz = conv.convert("https://www.amazon.com.br/dp/B09B8VGCR8", channel="telegram")
        self.assertEqual(amz.affiliate_url, "https://www.amazon.com.br/dp/B09B8VGCR8?tag=meucanal-20")

        ml = conv.convert("https://www.mercadolivre.com.br/fone/p/MLB123", channel="telegram")
        self.assertIn("matt_word=achadinhostelegram", ml.affiliate_url)
        self.assertNotIn("ofertas_bot", ml.affiliate_url)

        shp = conv.convert("https://shopee.com.br/product/1/2", channel="whatsapp")
        self.assertTrue(shp.affiliate_url.startswith("https://s.shopee.com.br/an_redir?"))
        self.assertIn("affiliate_id=998877", shp.affiliate_url)
        self.assertIn("sub_id=whatsapp", shp.affiliate_url)

    def test_site_has_legal_pages(self) -> None:
        from site_builder import SiteBuilder

        builder = SiteBuilder(self.settings)
        builder.build([])
        for slug, title in (("termos", "Termos de Uso"), ("privacidade", "Política de Privacidade")):
            page = (builder.site_dir / slug / "index.html").read_text(encoding="utf-8")
            self.assertIn(title, page)
        self.assertIn("video.upload", (builder.site_dir / "privacidade" / "index.html").read_text(encoding="utf-8"))
        self.assertIn("/privacidade/", (builder.site_dir / "index.html").read_text(encoding="utf-8"))
        self.assertIn("/termos/</loc>", (builder.site_dir / "sitemap.xml").read_text(encoding="utf-8"))

    def test_amazon_tracking_id_per_channel(self) -> None:
        self.settings.amazon_tracking_ids = {"telegram": "meucanal-tg-20", "site": "meucanal-site-20"}
        conv = AffiliateConverter(self.settings)
        tg = conv.convert("https://www.amazon.com.br/dp/B09B8VGCR8", channel="telegram")
        self.assertEqual(tg.affiliate_url, "https://www.amazon.com.br/dp/B09B8VGCR8?tag=meucanal-tg-20")
        site = conv.convert("https://www.amazon.com.br/dp/B09B8VGCR8", channel="site")
        self.assertEqual(site.affiliate_url, "https://www.amazon.com.br/dp/B09B8VGCR8?tag=meucanal-site-20")
        # Canal sem ID próprio cai na tag principal
        wa = conv.convert("https://www.amazon.com.br/dp/B09B8VGCR8", channel="whatsapp")
        self.assertEqual(wa.affiliate_url, "https://www.amazon.com.br/dp/B09B8VGCR8?tag=meucanal-20")

    def test_amazon_tracking_ids_env_parsing(self) -> None:
        from config import _env_map
        import os

        os.environ["TEST_TRACKING_MAP"] = "Telegram:abc-tg-20, site : abc-site-20,invalido"
        try:
            self.assertEqual(
                _env_map("TEST_TRACKING_MAP"),
                {"telegram": "abc-tg-20", "site": "abc-site-20"},
            )
        finally:
            del os.environ["TEST_TRACKING_MAP"]

    def test_telegram_two_row_keyboard(self) -> None:
        from telegram_client import TelegramClient

        kb = TelegramClient._build_keyboard(
            "🛒 Comprar por R$ 99,90 (-50% OFF)",
            "https://example.com/deal",
            extra_buttons=[("📤 Enviar p/ Amigo", "https://t.me/share/url?url=x")],
            second_row_buttons=[("🔎 Buscar Outro Produto", "https://t.me/agente_ofertas_br_bot")],
        )
        self.assertEqual(len(kb["inline_keyboard"]), 2)
        self.assertEqual(len(kb["inline_keyboard"][0]), 2)
        self.assertEqual(kb["inline_keyboard"][1][0]["text"], "🔎 Buscar Outro Produto")

    def test_dynamic_3act_video_sfx_palettes_and_safe_zone(self) -> None:
        import cv2
        from media_generator import (
            HEIGHT,
            VIRAL_CAPTION_Y_MAX,
            VIRAL_CAPTION_Y_MIN,
            VIRAL_PILL_Y,
            VIRAL_SIDE_MARGIN,
            VIRAL_TG_BAR_BOTTOM,
            WIDTH,
            MediaGenerator,
            generate_sfx_wavs,
            get_store_palette,
        )

        # Paletas distintas por loja
        p_shp = get_store_palette("Shopee")
        p_ml = get_store_palette("Mercado Livre")
        p_amz = get_store_palette("Amazon")
        self.assertNotEqual(p_shp[0], p_ml[0])
        self.assertNotEqual(p_ml[0], p_amz[0])

        # Zona segura estrita
        self.assertGreaterEqual(VIRAL_CAPTION_Y_MIN, 1080)
        self.assertLessEqual(VIRAL_CAPTION_Y_MAX, 1180)
        self.assertGreaterEqual(VIRAL_PILL_Y, 1200)
        self.assertLessEqual(VIRAL_TG_BAR_BOTTOM, 1480)
        self.assertGreaterEqual(VIRAL_SIDE_MARGIN, 90)

        # SFX procedurais
        sfx = generate_sfx_wavs(self.settings.output_dir / "sfx_test")
        for key in ("whoosh", "pop_ding", "chime"):
            self.assertTrue(sfx[key].exists())
            self.assertGreater(sfx[key].stat().st_size, 2000)

        # Vídeo dinâmico 1080x1920 (modo offline sem download/rede para teste rápido)
        gen = MediaGenerator(self.settings)
        deal = Deal(
            deal_id="dyn1",
            source="Shopee",
            title="Fone Bluetooth TWS A520 Esportivo",
            price=45.98,
            original_price=124.74,
            discount_percent=63,
            url="https://shopee.com.br/product/1/2",
        )
        vid = gen.save_dynamic_short_video(
            deal, fps=10, fetch_remote_image=False, with_voiceover=False, add_subtle_beat=True
        )
        self.assertTrue(vid.exists())
        self.assertGreater(vid.stat().st_size, 5000)
        cap = cv2.VideoCapture(str(vid))
        try:
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            self.assertEqual((w, h), (WIDTH, HEIGHT))
        finally:
            cap.release()

    def test_published_videos_database_tracking(self) -> None:
        db = DealDatabase(self.settings.db_path)
        self.assertFalse(db.is_video_published("deal_vid_1", "youtube"))
        self.assertFalse(db.is_video_published("deal_vid_1", "telegram"))

        db.mark_video_published(
            deal_id="deal_vid_1",
            platform="youtube",
            video_path="output/shorts/vid1.mp4",
            remote_url="https://youtube.com/shorts/abc123",
            scheduled_for="2026-11-21T14:30:00Z",
        )
        self.assertTrue(db.is_video_published("deal_vid_1", "youtube"))
        self.assertFalse(db.is_video_published("deal_vid_1", "telegram"))
        self.assertEqual(db.get_scheduled_video_slots("youtube"), ["2026-11-21T14:30:00Z"])

        rows = db.get_published_videos(limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["remote_url"], "https://youtube.com/shorts/abc123")

    def test_next_publish_slot_iso_brasilia(self) -> None:
        from datetime import datetime, timezone
        from youtube_client import next_publish_slot_iso

        # 10:00 BRT == 13:00 UTC
        now_utc = datetime(2026, 11, 21, 13, 0, 0, tzinfo=timezone.utc)
        hours = ["11:30", "18:30", "21:00"]

        # 1º slot livre: 11:30 BRT -> 14:30 UTC
        slot1 = next_publish_slot_iso([], hours_brt=hours, now_utc=now_utc)
        self.assertEqual(slot1, "2026-11-21T14:30:00Z")

        # 2º slot livre (com 11:30 ocupado): 18:30 BRT -> 21:30 UTC
        slot2 = next_publish_slot_iso([slot1], hours_brt=hours, now_utc=now_utc)
        self.assertEqual(slot2, "2026-11-21T21:30:00Z")

        # 3º slot livre: 21:00 BRT -> 00:00 UTC do dia seguinte
        slot3 = next_publish_slot_iso([slot1, slot2], hours_brt=hours, now_utc=now_utc)
        self.assertEqual(slot3, "2026-11-22T00:00:00Z")

        # 4º slot livre: vira para 11:30 BRT do dia seguinte -> 14:30 UTC
        slot4 = next_publish_slot_iso([slot1, slot2, slot3], hours_brt=hours, now_utc=now_utc)
        self.assertEqual(slot4, "2026-11-22T14:30:00Z")

    def test_publish_shorts_pipeline_dry_run(self) -> None:
        import main as cli_main

        parser = cli_main.build_parser()
        parsed = parser.parse_args(["--publish-shorts", "2"])
        self.assertEqual(parsed.publish_shorts, 2)

        agent = AffiliateAgent(self.settings)
        # Insere 2 ofertas no banco para não depender de ofertas_fila.json externo
        agent.db.mark_posted(
            "ps_1",
            "Shopee",
            "Fone Bluetooth TWS Esportivo",
            45.98,
            124.74,
            63,
            "https://shopee.com.br/product/1/2",
        )
        agent.db.mark_posted(
            "ps_2",
            "Amazon",
            "Garrafa Térmica Contigo",
            59.90,
            129.90,
            54,
            "https://www.amazon.com.br/dp/B07TEST999",
        )
        # Marca ps_1 como já publicado no YouTube para validar deduplicação
        agent.db.mark_video_published("ps_1", "youtube", "old.mp4", "https://youtube.com/shorts/old")

        results = agent.publish_shorts_pipeline(
            limit=1,
            static_card=False,
            fps=10,
            fetch_remote_image=False,
            with_voiceover=False,
        )
        self.assertEqual(len(results), 1)
        item = results[0]
        self.assertNotEqual(item["deal_id"], "ps_1")
        self.assertEqual(item["youtube_status"], "dry_run")
        self.assertEqual(item["telegram_status"], "dry_run")
        self.assertEqual(item["tiktok_status"], "ready_folder")
        self.assertTrue(item["scheduled_for"].endswith("Z"))
        self.assertTrue(Path(item["video_path"]).exists())

        tiktok_mp4 = Path(item["tiktok_target"])
        tiktok_txt = tiktok_mp4.with_suffix(".txt")
        self.assertTrue(tiktok_mp4.exists())
        self.assertTrue(tiktok_txt.exists())
        self.assertIn("vitrine", tiktok_txt.read_text(encoding="utf-8"))

        self.assertEqual(item["instagram_status"], "ready_folder")
        ig_mp4 = Path(item["instagram_target"])
        self.assertTrue(ig_mp4.exists())
        self.assertTrue(ig_mp4.with_suffix(".txt").exists())

    def test_instagram_client_publish_reel_mocked(self) -> None:
        from unittest.mock import patch
        from instagram_client import InstagramClient

        client = InstagramClient(access_token="tok_test", account_id="178414000001")
        self.assertTrue(client.enabled)

        dummy_mp4 = self.settings.output_dir / "dummy.mp4"
        dummy_mp4.parent.mkdir(parents=True, exist_ok=True)
        dummy_mp4.write_bytes(b"fake-mp4-data")

        responses = [
            {"id": "creation_123"},
            {"status_code": "FINISHED"},
            {"id": "media_999"},
            {"permalink": "https://www.instagram.com/reel/ABC123/"},
        ]

        with patch.object(InstagramClient, "_request_json", side_effect=responses) as mock_req:
            url = client.publish_reel(
                dummy_mp4,
                caption="🔥 Oferta! Comenta QUERO!",
                public_video_url="https://example.com/dummy.mp4",
                poll_interval_sec=0.01,
            )
            self.assertEqual(url, "https://www.instagram.com/reel/ABC123/")
            self.assertEqual(mock_req.call_count, 4)

    def test_build_top5_youtube_video_offline(self) -> None:
        from top5_video import build_top5_youtube_video

        deals = [
            Deal(
                deal_id=f"t5_{i}",
                source="Mercado Livre" if i % 2 else "Amazon",
                title=f"Produto Destaque {i} de Teste",
                price=99.90 + i * 20,
                original_price=199.90 + i * 30,
                discount_percent=40 + i,
                url=f"https://www.amazon.com.br/dp/B09B8VGC0{i}" if i % 2 == 0 else f"https://www.mercadolivre.com.br/p/MLB1000{i}",
            )
            for i in range(1, 4)
        ]
        pack = build_top5_youtube_video(
            self.settings,
            deals=deals,
            with_voiceover=False,
            fetch_remote_image=False,
        )
        self.assertTrue(Path(pack["video_path"]).exists())
        self.assertTrue(Path(pack["thumbnail_path"]).exists())
        self.assertTrue(Path(pack["description_path"]).exists())
        self.assertIn("CAPÍTULOS DO VÍDEO", str(pack["description"]))

    def test_site_builder_video_spotlight_and_jsonld_canonical(self) -> None:
        from site_builder import SiteBuilder

        sb = SiteBuilder(self.settings)
        deals = [
            {
                "title": "Echo Dot 5a Geracao",
                "source": "Amazon",
                "price": 249.0,
                "original_price": 429.0,
                "discount_percent": 42,
                "url": "https://www.amazon.com.br/dp/B09B8VGCR8",
                "featured_video": True,
            },
            {
                "title": "Fone JBL Wave",
                "source": "Mercado Livre",
                "price": 179.0,
                "original_price": 299.0,
                "discount_percent": 40,
                "url": "https://www.mercadolivre.com.br/fone-jbl/p/MLB999",
                "featured_video": False,
            },
        ]
        index_path = sb.build(deals)
        home_html = index_path.read_text(encoding="utf-8")
        self.assertIn("video-spotlight", home_html)
        self.assertIn("Visto no Vídeo", home_html)
        self.assertIn("URLSearchParams", home_html)
        # JSON-LD deve apontar para a página da vitrine, não para o link de afiliado direto
        ld_start = home_html.index('application/ld+json">') + len('application/ld+json">')
        ld_end = home_html.index("</script>", ld_start)
        ld_json = home_html[ld_start:ld_end]
        self.assertNotIn("tag=meucanal-20", ld_json)
        self.assertIn("/ofertas/echo-dot-5a-geracao/", ld_json)

    def test_short_selection_includes_amazon_for_diversity(self) -> None:
        from datetime import datetime, timezone

        today = datetime.now(timezone.utc).isoformat()
        agent = AffiliateAgent(self.settings)
        mock_deals = [
            Deal("ml1", "Mercado Livre", "Item ML 1", 100.0, 200.0, 50, "https://mercadolivre.com.br/p/MLB1", added_at=today),
            Deal("ml2", "Mercado Livre", "Item ML 2", 120.0, 220.0, 45, "https://mercadolivre.com.br/p/MLB2", added_at=today),
            Deal("amz1", "Amazon", "Item Amazon Impulso", 79.90, 129.90, 38, "https://www.amazon.com.br/dp/B09TEST001", added_at=today),
        ]
        agent.hunter.load_queue_deals = lambda max_age_hours=24: mock_deals  # type: ignore[method-assign]
        agent._priority_store_key = lambda today_brt=None: "amazon"  # type: ignore[method-assign]
        picked = agent._load_unpublished_short_deals(limit=2, max_age_hours=24)
        self.assertEqual(len(picked), 2)
        self.assertTrue(any(d.source == "Amazon" for d in picked))

    def test_priority_store_is_magalu_during_test_then_amazon(self) -> None:
        from datetime import date

        self.assertEqual(AffiliateAgent._priority_store_key(date(2026, 12, 14)), "magazine luiza")
        self.assertEqual(AffiliateAgent._priority_store_key(date(2026, 12, 21)), "magazine luiza")
        self.assertEqual(AffiliateAgent._priority_store_key(date(2026, 12, 22)), "amazon")

    def test_short_selection_gives_magalu_half_during_test(self) -> None:
        from datetime import datetime, timezone

        today = datetime.now(timezone.utc).isoformat()
        agent = AffiliateAgent(self.settings)
        mock_deals = [
            Deal("ml1", "Mercado Livre", "Item ML 1", 100.0, 200.0, 60, "https://mercadolivre.com.br/p/MLB1", added_at=today),
            Deal("ml2", "Mercado Livre", "Item ML 2", 120.0, 220.0, 55, "https://mercadolivre.com.br/p/MLB2", added_at=today),
            Deal("ml3", "Mercado Livre", "Item ML 3", 90.0, 200.0, 50, "https://mercadolivre.com.br/p/MLB3", added_at=today),
            Deal("mg1", "Magazine Luiza", "Panela Tramontina", 250.0, 490.0, 40,
                 "https://www.magazineluiza.com.br/panela/p/abc123/", added_at=today),
        ]
        agent.hunter.load_queue_deals = lambda max_age_hours=24: mock_deals  # type: ignore[method-assign]
        agent._priority_store_key = lambda today_brt=None: "magazine luiza"  # type: ignore[method-assign]
        picked = agent._load_unpublished_short_deals(limit=2, max_age_hours=24)
        self.assertEqual(len(picked), 2)
        self.assertEqual(sum(1 for d in picked if d.source == "Magazine Luiza"), 1)

    def test_short_selection_falls_back_to_72h_when_no_24h_candidates(self) -> None:
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        older = Deal(
            "ml_old", "Mercado Livre", "Item 60 h", 90.0, 180.0, 50,
            "https://mercadolivre.com.br/p/MLB60",
            added_at=(now - timedelta(hours=60)).isoformat(),
        )
        newer = Deal(
            "ml_new", "Mercado Livre", "Item 30 h", 80.0, 160.0, 40,
            "https://mercadolivre.com.br/p/MLB30",
            added_at=(now - timedelta(hours=30)).isoformat(),
        )
        too_old = Deal(
            "ml_too_old", "Mercado Livre", "Item 100 h", 70.0, 200.0, 65,
            "https://mercadolivre.com.br/p/MLB100",
            added_at=(now - timedelta(hours=100)).isoformat(),
        )
        queue = [too_old, older, newer]  # ordem da fila: o último adicionado fica no fim

        def fake_load(max_age_hours=None):
            if not max_age_hours:
                return list(queue)
            cutoff = now - timedelta(hours=max_age_hours)
            return [d for d in queue if datetime.fromisoformat(d.added_at) >= cutoff]

        self.settings.dry_run = False
        agent = AffiliateAgent(self.settings)
        agent.hunter.load_queue_deals = fake_load  # type: ignore[method-assign]

        # Nada de até 24 h -> usa a reserva de 72 h, mais nova primeiro, sem a de 100 h
        picked = agent._load_unpublished_short_deals(limit=3, max_age_hours=24)
        self.assertEqual([d.deal_id for d in picked], ["ml_new", "ml_old"])

        # Oferta que já tem vídeo no YouTube não entra na reserva
        agent._load_published_json_ids = lambda: {"ml_new"}  # type: ignore[method-assign]
        picked = agent._load_unpublished_short_deals(limit=3, max_age_hours=24)
        self.assertEqual([d.deal_id for d in picked], ["ml_old"])

    def test_short_selection_prefers_24h_over_reserve(self) -> None:
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        fresh = Deal(
            "ml_fresh", "Mercado Livre", "Item 2 h", 50.0, 100.0, 50,
            "https://mercadolivre.com.br/p/MLB2H",
            added_at=(now - timedelta(hours=2)).isoformat(),
        )
        older = Deal(
            "ml_old", "Mercado Livre", "Item 48 h", 90.0, 180.0, 50,
            "https://mercadolivre.com.br/p/MLB48",
            added_at=(now - timedelta(hours=48)).isoformat(),
        )
        queue = [older, fresh]

        def fake_load(max_age_hours=None):
            if not max_age_hours:
                return list(queue)
            cutoff = now - timedelta(hours=max_age_hours)
            return [d for d in queue if datetime.fromisoformat(d.added_at) >= cutoff]

        self.settings.dry_run = False
        agent = AffiliateAgent(self.settings)
        agent.hunter.load_queue_deals = fake_load  # type: ignore[method-assign]
        picked = agent._load_unpublished_short_deals(limit=3, max_age_hours=24)
        self.assertEqual([d.deal_id for d in picked], ["ml_fresh"])

    def test_short_selection_skips_product_with_recent_video(self) -> None:
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        self.settings.dry_run = False
        agent = AffiliateAgent(self.settings)
        old = Deal("ml_old", "Mercado Livre", "Lavadora de Alta Pressão Kärcher Compacta 1500 PSI", 299.0, 549.0, 45,
                   "https://www.mercadolivre.com.br/lavadora/p/MLB123456", added_at=now)
        dup = Deal("ml_dup", "Mercado Livre", "Lavadora de Alta Pressao Karcher Compacta 1500 PSI 1400W", 289.0, 549.0, 47,
                   "https://www.mercadolivre.com.br/outra-url/p/MLB999999", added_at=now)
        dup_code = Deal("ml_dup2", "Mercado Livre", "Kit limpeza outro nome", 289.0, 549.0, 47,
                        "https://www.mercadolivre.com.br/x/p/MLB123456", added_at=now)
        other = Deal("ml_new", "Mercado Livre", "Ventilador de Coluna Arno Essential", 199.0, 399.0, 50,
                     "https://www.mercadolivre.com.br/vent/p/MLB777777", added_at=now)
        agent.hunter.load_queue_deals = lambda max_age_hours=24: [old, dup, dup_code, other]  # type: ignore[method-assign]
        agent.db.mark_video_published("ml_old", "youtube", "x.mp4", "https://youtube.com/shorts/x")
        picked = agent._load_unpublished_short_deals(limit=3, max_age_hours=24)
        self.assertEqual([d.deal_id for d in picked], ["ml_new"])

    def test_short_selection_does_not_pick_same_product_twice_in_run(self) -> None:
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        self.settings.dry_run = False
        agent = AffiliateAgent(self.settings)
        a = Deal("a", "Mercado Livre", "Celular Samsung Galaxy A17 5G 128GB", 1034.1, 1849.0, 44,
                 "https://www.mercadolivre.com.br/a/p/MLB111111", added_at=now)
        b = Deal("b", "Mercado Livre", "Celular Samsung Galaxy A17 5G 128GB Preto", 1034.1, 1849.0, 44,
                 "https://www.mercadolivre.com.br/b/p/MLB222222", added_at=now)
        agent.hunter.load_queue_deals = lambda max_age_hours=24: [a, b]  # type: ignore[method-assign]
        picked = agent._load_unpublished_short_deals(limit=2, max_age_hours=24)
        self.assertEqual(len(picked), 1)


if __name__ == "__main__":
    unittest.main()

