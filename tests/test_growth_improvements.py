"""Testes das melhorias de crescimento (Fases 1 e 2): ganchos, títulos, categorias, /grupo, WhatsApp e Top 3."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config import Settings
from copywriter import Copywriter
from scraper import Deal
from site_builder import SiteBuilder, classify_category
from top3_short import build_top3_package
from voice_script import build_script, build_youtube_title, cta_variant, hook_for


def _deal(
    title: str,
    *,
    deal_id: str = "queue_abc123_42",
    source: str = "Mercado Livre",
    price: float = 118.32,
    original_price: float = 174.0,
    discount_percent: int = 32,
) -> Deal:
    return Deal(
        deal_id=deal_id,
        source=source,
        title=title,
        price=price,
        original_price=original_price,
        discount_percent=discount_percent,
        url="https://www.mercadolivre.com.br/produto/p/MLB123456",
        affiliate_url="https://www.mercadolivre.com.br/produto/p/MLB123456?matt_tool=1",
        monetized=True,
    )


class TestGrowthImprovements(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        base = Path(self.tmpdir.name)
        self.site_dir = base / "site"
        self.settings = Settings(
            site_url="https://vitrineachadinhos.pages.dev",
            channel_invite_link="https://t.me/+exemplo",
            whatsapp_group_link="https://chat.whatsapp.com/ExemploGrupo",
            ml_affiliate_matt_tool="123456",
            ml_affiliate_matt_word="ofertas_bot",
            dry_run=True,
            db_path=base / "deals.db",
            output_dir=base / "output",
        )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_pain_hooks_and_youtube_title(self) -> None:
        d = _deal("Ventilador Mondial Super Power VSP-30-B 30cm 6 Pas 3 Velocidades 60W")
        self.assertEqual(hook_for(d.title), "Chega de passar calor!")
        yt_title = build_youtube_title(d)
        self.assertTrue(yt_title.startswith("Chega de passar calor!"))
        self.assertIn("R$ 118,32", yt_title)
        self.assertIn("#shorts", yt_title)
        self.assertLessEqual(len(yt_title), 95)

    def test_voice_script_cta_ab_and_rules(self) -> None:
        d = _deal("Parafusadeira Furadeira De Impacto 2 Baterias Com Maleta", deal_id="queue_abcdef123456_101")
        with patch.dict(os.environ, {"CTA_AB": "off"}):
            self.assertEqual(cta_variant(d.deal_id, d.title), "A")
            s = build_script(d)
            self.assertIn("link na bio", s.lower())
            self.assertNotIn("t.me", s.lower())
            self.assertIn("102", s)  # index 101 -> achadinho nº 102

        with patch.dict(os.environ, {"CTA_AB": "on"}):
            variants = {cta_variant(f"queue_id_{i}", f"Produto {i}") for i in range(40)}
            self.assertEqual(variants, {"A", "B"})

    def test_category_classification_fixes_panela_and_new_niches(self) -> None:
        self.assertEqual(
            classify_category("Jogo de Panelas Indução Antiaderente Cerâmica 10 Peças Baunilha")[0],
            "casa",
        )
        self.assertEqual(
            classify_category("Loção Hidratante Corporal 3 Ceramidas CeraVe 473ml")[0],
            "beleza",
        )
        self.assertEqual(
            classify_category("Guarda Sol Praia Grande Gigante 2,40m Proteção UV")[0],
            "verao-lazer",
        )
        self.assertEqual(
            classify_category("Camisa Nike Dri-FIT Academy Masculina - Preto")[0],
            "moda-esporte",
        )
        self.assertEqual(
            classify_category("Parafusadeira Furadeira De Impacto 2 Baterias")[0],
            "ferramentas",
        )
        self.assertEqual(
            classify_category("Controle DualSense PS5 Sem Fio Branco")[0],
            "games",
        )

    def test_site_builder_generates_grupo_page(self) -> None:
        sb = SiteBuilder(self.settings, site_dir=self.site_dir)
        sb.build(
            [
                {
                    "deal_id": "queue_a_0",
                    "source": "Mercado Livre",
                    "title": "Ventilador Mondial Super Power 30cm",
                    "price": 118.32,
                    "original_price": 174.0,
                    "discount_percent": 32,
                    "url": "https://www.mercadolivre.com.br/ventilador/p/MLB1",
                    "affiliate_url": "https://www.mercadolivre.com.br/ventilador/p/MLB1?matt_tool=123456",
                    "posted_at": "2026-12-30T03:00:00+00:00",
                }
            ]
        )
        grupo_path = self.site_dir / "grupo.html"
        self.assertTrue(grupo_path.exists())
        html_txt = grupo_path.read_text(encoding="utf-8")
        self.assertIn('data-cta-loc="pagina-grupo"', html_txt)
        self.assertIn("chat.whatsapp.com/ExemploGrupo", html_txt)
        self.assertIn("Veja o que acabou de sair hoje no grupo", html_txt)
        self.assertIn("Ventilador Mondial Super Power 30cm", html_txt)
        self.assertIn("-32% OFF", html_txt)
        self.assertIn("qs.get('origem') || qs.get('utm_source')", html_txt)
        self.assertNotIn("fbevents.js", html_txt)
        sitemap_txt = (self.site_dir / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("/grupo</loc>", sitemap_txt)

    def test_meta_pixel_optional_on_grupo_page(self) -> None:
        settings_px = Settings(
            site_url="https://vitrineachadinhos.pages.dev",
            channel_invite_link="https://t.me/+exemplo",
            whatsapp_group_link="https://chat.whatsapp.com/ExemploGrupo",
            meta_pixel_id="1234567890",
            dry_run=True,
            db_path=self.settings.db_path,
            output_dir=self.settings.output_dir,
        )
        sb = SiteBuilder(settings_px, site_dir=self.site_dir)
        sb.build([])
        html_txt = (self.site_dir / "grupo.html").read_text(encoding="utf-8")
        self.assertIn("fbevents.js", html_txt)
        self.assertIn('fbq(\'init\', "1234567890")', html_txt)
        self.assertIn("fbq('track', 'Lead'", html_txt)

    def test_whatsapp_copy_includes_benefit_and_weekly_digest(self) -> None:
        cw = Copywriter(self.settings)
        d = _deal("Ventilador Mondial Super Power 30cm")
        post = cw.build_whatsapp_post(d)
        self.assertIn("💡 _Alivia o calor dentro de casa._", post)
        self.assertIn("#publi", post)

        digest = cw.build_whatsapp_weekly_digest([d])
        self.assertIn("RESUMÃO DA SEMANA", digest)
        self.assertIn("/grupo", digest)
        self.assertIn("#publi", digest)

    def test_top3_package_respects_rules(self) -> None:
        deals = [
            _deal("Ventilador Mondial Super Power 30cm", deal_id="queue_a_10", price=118.32, discount_percent=32),
            _deal("Loção Hidratante CeraVe 473ml", deal_id="queue_b_11", price=85.02, discount_percent=40),
            _deal("Carregador Super Rápido 25W Samsung", deal_id="queue_c_12", price=29.49, discount_percent=55),
        ]
        pkg = build_top3_package(deals, self.settings)
        self.assertLessEqual(len(pkg["youtube_title"]), 95)
        self.assertIn("#shorts", pkg["youtube_title"])
        self.assertIn("link na bio", pkg["voice_script"].lower())
        self.assertNotIn("t.me", pkg["voice_script"].lower())
        self.assertIn("vitrine", pkg["youtube_description"].lower())
        self.assertIn("https://t.me/+exemplo", pkg["youtube_description"])
        # Regra 22/12: TikTok sem URL externa na legenda
        self.assertNotIn("http://", pkg["tiktok_caption"])
        self.assertNotIn("https://", pkg["tiktok_caption"])
        self.assertNotIn("t.me", pkg["tiktok_caption"])
        self.assertIn("#publi", pkg["tiktok_caption"])


if __name__ == "__main__":
    unittest.main()
