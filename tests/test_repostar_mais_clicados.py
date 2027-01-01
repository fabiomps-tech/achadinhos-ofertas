"""Testes unitários do repost diário dos mais clicados da semana."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import repostar_mais_clicados as rmc
from config import Settings

BRT = timezone(timedelta(hours=-3))


class TestRepostarMaisClicados(unittest.TestCase):
    def test_select_repost_candidates_respeita_ordem_e_descanso(self):
        now = datetime(2026, 12, 31, 19, 0, tzinfo=BRT)
        queue = [
            {"title": "Item 1", "url": "https://www.amazon.com.br/dp/B000000001", "price": 100.0},
            {"title": "Item 2", "url": "https://www.amazon.com.br/dp/B000000002", "price": 200.0},
            {"title": "Item 3", "url": "https://www.amazon.com.br/dp/B000000003", "price": 300.0},
            {"title": "Item 4", "url": "https://www.amazon.com.br/dp/B000000004", "price": 400.0},
        ]
        log = {
            "2": (now - timedelta(hours=24)).isoformat(),  # dentro do descanso de 72h -> pula
            "3": (now - timedelta(hours=90)).isoformat(),  # fora do descanso -> entra
        }
        chosen = rmc.select_repost_candidates([3, 2, 1, 99, 4], queue, log, cooldown_hours=72, now=now)
        self.assertEqual([n for n, _ in chosen], [3, 1, 4])

    def test_evaluate_live_price(self):
        ok, price, _ = rmc.evaluate_live_price(100.0, {"preco": 95.0, "esgotado": False, "erro": ""})
        self.assertTrue(ok)
        self.assertEqual(price, 95.0)

        ok, price, _ = rmc.evaluate_live_price(100.0, {"preco": 104.9, "esgotado": False, "erro": ""})
        self.assertTrue(ok)

        ok, _, motivo = rmc.evaluate_live_price(100.0, {"preco": 115.0, "esgotado": False, "erro": ""})
        self.assertFalse(ok)
        self.assertIn("subiu", motivo)

        ok, _, motivo = rmc.evaluate_live_price(100.0, {"preco": None, "esgotado": True, "erro": ""})
        self.assertFalse(ok)
        self.assertEqual(motivo, "esgotado")

        ok, _, motivo = rmc.evaluate_live_price(100.0, {"preco": None, "esgotado": False, "erro": "CAPTCHA"})
        self.assertFalse(ok)
        self.assertIn("CAPTCHA", motivo)

    def test_build_repost_whatsapp_text(self):
        settings = Settings()
        item = {
            "title": "Ventilador Mondial 40cm Super Power",
            "source": "Magazine Luiza",
            "price": 149.90,
            "original_price": 249.90,
            "discount_percent": 40,
            "url": "https://www.magazineluiza.com.br/ventilador/p/123456789/",
        }
        txt = rmc.build_repost_whatsapp_text(settings, 443, item)
        self.assertIn("MAIS CLICADOS DA SEMANA", txt)
        self.assertIn("nº 443", txt)
        self.assertIn("Ventilador Mondial 40cm", txt)

    def test_is_madrugada_brt(self):
        import whatsapp_channel as wa

        for h, m in ((23, 0), (0, 15), (4, 20), (6, 29)):
            dt = datetime(2027, 1, 1, h, m, tzinfo=BRT)
            self.assertTrue(wa.is_madrugada_brt(dt), f"Deveria bloquear às {h:02d}:{m:02d}")
        for h, m in ((6, 30), (12, 0), (20, 45), (22, 59)):
            dt = datetime(2027, 1, 1, h, m, tzinfo=BRT)
            self.assertFalse(wa.is_madrugada_brt(dt), f"Deveria permitir às {h:02d}:{m:02d}")


if __name__ == "__main__":
    unittest.main()
