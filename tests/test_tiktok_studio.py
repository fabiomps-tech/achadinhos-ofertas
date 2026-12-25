import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tiktok_studio import limpar_legenda_tiktok, listar, proximos_horarios

BRT = timezone(timedelta(hours=-3))


class TestTikTokStudio(unittest.TestCase):
    def test_slots_respect_24h_interval_and_prime_hours(self) -> None:
        agora = datetime(2026, 12, 15, 11, 10, tzinfo=BRT)
        out = proximos_horarios({"2026-12-15T20:00:00-03:00"}, 2, agora)
        self.assertEqual(out, ["2026-12-16T20:00:00-03:00", "2026-12-17T20:00:00-03:00"])

    def test_list_skips_done_and_old(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            pasta = t / "tiktok_prontos"; pasta.mkdir()
            agora = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
            idx = {}
            for slug, horas in (("novo", 1), ("feito", 2), ("velho", 60)):
                (pasta / f"{slug}.mp4").write_bytes(b"x")
                (pasta / f"{slug}.txt").write_text("legenda " + slug, encoding="utf-8")
                idx[f"tiktok_prontos/{slug}.mp4"] = (agora - timedelta(hours=horas)).isoformat()
            (t / "_index.json").write_text(json.dumps(idx), encoding="utf-8")
            log = t / "log.json"
            log.write_text(json.dumps([{"slug": "feito", "agendado_para": "2026-12-15T20:00:00-03:00"}]), encoding="utf-8")
            out = listar(6, agora, pasta, t / "_index.json", log)
            # o dia 15 já tem vídeo: espera em vez de agendar para o dia 16
            self.assertEqual(out, [])
            log.write_text(json.dumps([{"slug": "feito", "agendado_para": "2026-12-14T20:00:00-03:00"}]), encoding="utf-8")
            out = listar(6, agora, pasta, t / "_index.json", log)
            self.assertEqual([o["slug"] for o in out], ["novo"])
            self.assertEqual(out[0]["agendar_para"], "2026-12-15T20:00:00-03:00")

    def test_list_strips_external_urls_from_caption(self) -> None:
        raw = (
            "🔥 Produto por R$ 99,90 (-50% OFF)!\n"
            "🔗 O link com desconto está na vitrine: link na bio!\n"
            "📲 Reserva: ofertas no Telegram https://t.me/achadinhos_ofertas_br_7316\n"
            "#achadinhos #publi"
        )
        cleaned = limpar_legenda_tiktok(raw)
        self.assertNotIn("t.me/", cleaned)
        self.assertIn("link na bio", cleaned)
        self.assertIn("#publi", cleaned)

    def test_list_skips_product_cancelled_on_youtube(self) -> None:
        import tiktok_studio

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            pasta = t / "tiktok_prontos"; pasta.mkdir()
            agora = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
            idx = {}
            for slug in ("panela-de-pressao-tramontina-6l-vancouver-effect-antiad", "cafeteira-arno"):
                (pasta / f"{slug}.mp4").write_bytes(b"x")
                (pasta / f"{slug}.txt").write_text("legenda", encoding="utf-8")
                idx[f"tiktok_prontos/{slug}.mp4"] = (agora - timedelta(hours=1)).isoformat()
            (t / "_index.json").write_text(json.dumps(idx), encoding="utf-8")
            original = tiktok_studio._slugs_cancelados
            tiktok_studio._slugs_cancelados = lambda: {"panela-de-pressao-tramontina-6l-vancouver-effect-antiaderente"}
            try:
                out = listar(4, agora, pasta, t / "_index.json", t / "log.json")
            finally:
                tiktok_studio._slugs_cancelados = original
            self.assertEqual([o["slug"] for o in out], ["cafeteira-arno"])


if __name__ == "__main__":
    unittest.main()
