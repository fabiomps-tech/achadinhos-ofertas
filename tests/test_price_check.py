"""Testes do formato "Black Friday real ou falsa?" (histórico de preços + veredito)."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from database import DealDatabase
from price_check import (
    PricePoint,
    evaluate_discount,
    load_manual_check,
    product_key,
)

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)


def _hist(prices_by_days_ago: dict[int, float]) -> list[PricePoint]:
    return [PricePoint(NOW - timedelta(days=d), p) for d, p in prices_by_days_ago.items()]


class TestProductKey(unittest.TestCase):
    def test_amazon_asin(self) -> None:
        self.assertEqual(
            product_key("https://www.amazon.com.br/Echo/dp/B09B8VGCR8/ref=x?tag=a-20"), "amazon:B09B8VGCR8"
        )
        self.assertEqual(product_key("https://amazon.com.br/gp/product/b09b8vgcr8"), "amazon:B09B8VGCR8")

    def test_mercadolivre_id(self) -> None:
        self.assertEqual(
            product_key("https://www.mercadolivre.com.br/fone/p/MLB23456789?matt_tool=1"), "ml:MLB23456789"
        )
        self.assertEqual(
            product_key("https://produto.mercadolivre.com.br/MLB-1234567-fone-_JM"), "ml:MLB1234567"
        )

    def test_shopee_ids(self) -> None:
        self.assertEqual(product_key("https://shopee.com.br/SSD-Kingston-i.12345.67890"), "shopee:12345.67890")
        self.assertEqual(product_key("https://shopee.com.br/product/12345/67890"), "shopee:12345.67890")

    def test_fallback_ignores_tracking_params(self) -> None:
        a = product_key("https://loja.com/produto-x?utm_source=a")
        b = product_key("https://loja.com/produto-x?utm_source=b")
        self.assertEqual(a, b)
        self.assertTrue(a.startswith("url:"))


class TestEvaluateDiscount(unittest.TestCase):
    def test_real_when_lowest_price_in_history(self) -> None:
        hist = _hist({30: 199.0, 20: 189.0, 10: 199.0, 3: 195.0})
        v = evaluate_discount(129.0, 249.0, hist, now=NOW)
        self.assertEqual(v.kind, "real")
        self.assertAlmostEqual(v.lowest_before, 189.0)

    def test_falsa_when_price_did_not_drop(self) -> None:
        hist = _hist({30: 129.0, 20: 125.0, 10: 129.0, 3: 127.0})
        v = evaluate_discount(129.0, 259.0, hist, now=NOW)
        self.assertEqual(v.kind, "falsa")

    def test_falsa_when_anchor_price_inflated(self) -> None:
        # "De R$ 399" nunca existiu: o maior preço visto foi 220, e hoje está acima do mínimo
        hist = _hist({30: 220.0, 20: 180.0, 10: 210.0, 3: 200.0})
        v = evaluate_discount(185.0, 399.0, hist, now=NOW)
        self.assertEqual(v.kind, "falsa")
        self.assertTrue(any("De" in r for r in v.reasons))

    def test_meia_verdade_when_small_drop(self) -> None:
        # Caiu em relação ao normal (~198), mas já esteve mais barato (170)
        hist = _hist({30: 200.0, 20: 170.0, 10: 200.0, 3: 196.0})
        v = evaluate_discount(180.0, 200.0, hist, now=NOW)
        self.assertEqual(v.kind, "meia")

    def test_inconclusivo_without_enough_history(self) -> None:
        self.assertEqual(evaluate_discount(100.0, 200.0, [], now=NOW).kind, "inconclusivo")
        # 3 pontos, mas todos nos últimos 2 dias: período curto demais
        short = _hist({2: 150.0, 1: 150.0, 0: 100.0})
        self.assertEqual(evaluate_discount(100.0, 200.0, short, now=NOW).kind, "inconclusivo")

    def test_ignores_points_from_today(self) -> None:
        # O preço de hoje não pode servir de comparação para ele mesmo
        hist = _hist({30: 199.0, 20: 189.0, 10: 199.0, 0: 129.0})
        v = evaluate_discount(129.0, 249.0, hist, now=NOW)
        self.assertEqual(v.kind, "real")
        self.assertEqual(v.points_used, 3)


class TestPriceHistoryDatabase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DealDatabase(Path(self.tmp.name) / "t.db")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_record_and_read_history(self) -> None:
        t0 = datetime(2026, 11, 1, 10, tzinfo=timezone.utc)
        self.db.record_price("amazon:X", 100.0, 150.0, "Amazon", observed_at=t0)
        self.db.record_price("amazon:X", 90.0, 150.0, "Amazon", observed_at=t0 + timedelta(days=5))
        self.db.record_price("amazon:Y", 10.0, None, "Amazon", observed_at=t0)
        hist = self.db.get_price_history("amazon:X")
        self.assertEqual([p.price for p in hist], [100.0, 90.0])
        self.assertEqual(hist[0].observed_at, t0)

    def test_same_price_same_day_is_not_duplicated(self) -> None:
        t0 = datetime(2026, 11, 1, 10, tzinfo=timezone.utc)
        self.db.record_price("amazon:X", 100.0, None, "Amazon", observed_at=t0)
        self.db.record_price("amazon:X", 100.0, None, "Amazon", observed_at=t0 + timedelta(hours=3))
        self.assertEqual(len(self.db.get_price_history("amazon:X")), 1)

    def test_prefers_external_source_over_flat_local(self) -> None:
        t0 = datetime(2026, 10, 20, 12, tzinfo=timezone.utc)
        self.db.record_price("amazon:Z", 100.0, None, "Amazon", observed_at=t0 + timedelta(days=30))
        self.db.record_price("amazon:Z", 190.0, None, "Zoom", observed_at=t0)
        self.db.record_price("amazon:Z", 185.0, None, "Zoom", observed_at=t0 + timedelta(days=10))
        pts, src = self.db.get_price_history_with_source("amazon:Z")
        self.assertEqual(src, "Zoom")
        self.assertEqual([p.price for p in pts], [190.0, 185.0])

        local_pts, local_src = self.db.get_price_history_with_source("amazon:LOCAL")
        self.assertEqual(local_pts, [])
        self.assertIn("canal", local_src)


class TestZoomBuscapeParser(unittest.TestCase):
    def test_extract_next_data_and_parse_history(self) -> None:
        from price_check import _extract_next_data, parse_mosaico_price_history

        payload = {
            "props": {
                "initialReduxState": {
                    "priceHistory": {
                        "priceHistory": {
                            "12345": {
                                "days": [
                                    {"date": "2026-11-10", "price": 199.0},
                                    {"date": "2026-10-18", "price": 249.5},
                                    {"date": "2026-10-18", "price": 260.0},
                                    {"date": "2026-11-01", "price": 0},
                                ]
                            }
                        }
                    }
                }
            }
        }
        html = f'<html><head><script id="__NEXT_DATA__" type="application/json">{json.dumps(payload)}</script></head></html>'
        parsed = _extract_next_data(html)
        self.assertIsNotNone(parsed)
        pts = parse_mosaico_price_history(parsed)
        self.assertEqual([p.price for p in pts], [249.5, 199.0])
        self.assertEqual(pts[0].observed_at.strftime("%Y-%m-%d"), "2026-10-18")

    def test_select_best_catalog_hit_matches_exact_and_rejects_wrong_variants(self) -> None:
        from price_check import select_best_catalog_hit

        hits = [
            {
                "type": "offer",
                "name": "Echo Dot 5a Geração",
                "url": "/lead?oid=999",
                "price": 289.0,
            },
            {
                "type": "product",
                "name": "Smart Speaker Amazon Echo Dot Max Alexa",
                "url": "/smart-speaker/smart-speaker-amazon-echo-dot-max-alexa",
                "price": 599.0,
            },
            {
                "type": "product",
                "name": "Echo Dot 5ª Geração Smart Speaker com Alexa",
                "url": "/smart-speaker/echo-dot-5-geracao-smart-speaker-com-alexa",
                "price": 349.0,
            },
        ]
        hit = select_best_catalog_hit(
            "Echo Dot 5ª Geração Smart Speaker com Alexa Cor Preta", 289.0, hits
        )
        self.assertIsNotNone(hit)
        self.assertEqual(hit["url"], "/smart-speaker/echo-dot-5-geracao-smart-speaker-com-alexa")

        # Rejeita Uomini Black quando a oferta é Uomini Spirit
        perfume_hits = [
            {
                "type": "product",
                "name": "Uomini Black Desodorante Colônia 100ml",
                "url": "/perfume/uomini-black-100ml",
                "price": 129.0,
            }
        ]
        self.assertIsNone(
            select_best_catalog_hit("Uomini Spirit Desodorante Colônia 100ml", 94.9, perfume_hits)
        )

        # Rejeita Kit/Combo quando oferta é item avulso
        cam_hits = [
            {
                "type": "product",
                "name": "Kit Câmera Inteligente Intelbras iM3 C - 4 unidades",
                "url": "/camera/kit-4-im3-c",
                "price": 620.0,
            }
        ]
        self.assertIsNone(
            select_best_catalog_hit("Câmera Inteligente iM3 C Black Intelbras", 144.0, cam_hits)
        )

        # Rejeita modelo com código diferente (FR 220 vs FR 101)
        lock_hits = [
            {
                "type": "product",
                "name": "Fechadura Digital Intelbras FR 220",
                "url": "/fechadura/intelbras-fr-220",
                "price": 399.0,
            },
            {
                "type": "product",
                "name": "Fechadura Digital de Sobrepor Intelbras FR101",
                "url": "/fechadura/intelbras-fr-101",
                "price": 249.0,
            },
        ]
        lock_hit = select_best_catalog_hit("Fechadura Digital de Sobrepor Intelbras FR 101", 179.91, lock_hits)
        self.assertIsNotNone(lock_hit)
        self.assertEqual(lock_hit["url"], "/fechadura/intelbras-fr-101")

        # Rejeita outra marca com palavras genéricas ("Capilar Antiqueda 100ml")
        serum_hits = [
            {
                "type": "product",
                "name": "Tônico Capilar Antiqueda Jaborandi Bio Extratus 100ml",
                "url": "/tonico/bio-extratus-100ml",
                "price": 45.0,
            }
        ]
        self.assertIsNone(
            select_best_catalog_hit(
                "Sérum Capilar Antiqueda Aminexil 1,5% Dercos R.E.G.E.N Vichy 100ml",
                189.92,
                serum_hits,
            )
        )

        # Rejeita cápsulas quando a oferta é em pó 500g
        creatine_hits = [
            {
                "type": "product",
                "name": "Creatine Pure Monohidrata 120 Capsulas",
                "url": "/suplemento/creatine-caps",
                "price": 39.9,
            }
        ]
        self.assertIsNone(
            select_best_catalog_hit("Creatina Dark Lab Premium Pure em pó Sem sabor 500g", 39.5, creatine_hits)
        )


class TestManualCheck(unittest.TestCase):
    def test_load_manual_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "check.json"
            path.write_text(
                json.dumps(
                    {
                        "titulo": "Air Fryer Oster 4L",
                        "loja": "Amazon",
                        "url": "https://www.amazon.com.br/dp/B000000001",
                        "preco_atual": 259.89,
                        "preco_de": 449.90,
                        "fonte_historico": "Zoom (zoom.com.br)",
                        "historico": [
                            {"data": "2026-10-01", "preco": 279.90},
                            {"data": "2026-10-20", "preco": 299.90},
                            {"data": "2026-11-10", "preco": 289.00},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            check = load_manual_check(path)
        self.assertEqual(check.deal.title, "Air Fryer Oster 4L")
        self.assertEqual(check.deal.price, 259.89)
        self.assertEqual(check.deal.original_price, 449.90)
        self.assertEqual(check.history_source, "Zoom (zoom.com.br)")
        self.assertEqual([p.price for p in check.history], [279.90, 299.90, 289.00])


class TestBlackFridayVideo(unittest.TestCase):
    def setUp(self) -> None:
        from config import Settings
        from scraper import Deal

        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.settings = Settings(db_path=base / "t.db", output_dir=base / "output",
                                 channel_invite_link="https://t.me/canal_teste")
        self.deal = Deal("d1", "Amazon", "Air Fryer Oster 4L Preta", 129.0, 249.0, 48,
                         "https://www.amazon.com.br/dp/B000000001")
        self.hist = _hist({30: 199.0, 20: 189.0, 10: 199.0, 3: 195.0})

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_narration_and_texts_follow_verdict(self) -> None:
        from bf_video import build_narration, build_post_texts

        real = evaluate_discount(129.0, 249.0, self.hist, now=NOW)
        self.assertIn("Desconto real", build_narration(self.deal, real))
        texts = build_post_texts(self.deal, real, "https://t.me/canal_teste", "histórico do canal")
        self.assertIn("REAL ou FALSA", texts["titulo"])
        self.assertIn("Fonte do histórico: histórico do canal", texts["descricao"])

        fake = evaluate_discount(185.0, 399.0, _hist({30: 220.0, 20: 180.0, 10: 210.0, 3: 200.0}), now=NOW)
        self.assertIn("nunca existiu", build_narration(self.deal, fake))

    def test_render_video_without_audio(self) -> None:
        import cv2
        from bf_video import BlackFridayCheckVideo
        from media_generator import HEIGHT, WIDTH, MediaGenerator

        verdict = evaluate_discount(129.0, 249.0, self.hist, now=NOW)
        out = BlackFridayCheckVideo(MediaGenerator(self.settings)).render(
            self.deal, verdict, self.hist, "histórico do canal", fps=3, with_audio=False,
            fetch_remote_image=False,
        )
        self.assertTrue(out.exists())
        cap = cv2.VideoCapture(str(out))
        self.assertEqual(int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), WIDTH)
        self.assertEqual(int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)), HEIGHT)
        self.assertEqual(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), 30)
        cap.release()

    def test_render_refuses_inconclusive(self) -> None:
        from bf_video import BlackFridayCheckVideo
        from media_generator import MediaGenerator

        verdict = evaluate_discount(129.0, 249.0, [], now=NOW)
        with self.assertRaises(ValueError):
            BlackFridayCheckVideo(MediaGenerator(self.settings)).render(
                self.deal, verdict, self.hist, "x", fps=3, with_audio=False, fetch_remote_image=False
            )


if __name__ == "__main__":
    unittest.main()
