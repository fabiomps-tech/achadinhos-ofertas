import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tiktok_studio import limpar_legenda_tiktok, listar, proximos_horarios

BRT = timezone(timedelta(hours=-3))


class TestTikTokStudio(unittest.TestCase):
    def test_quatro_horarios_por_dia_so_hoje(self) -> None:
        manha = datetime(2026, 12, 28, 9, 48, tzinfo=BRT)
        horas = lambda ocupados, agora, n=6: [h[11:16] for h in proximos_horarios(ocupados, n, agora)]
        self.assertEqual(horas(set(), manha), ["11:30", "15:30", "18:30", "21:00"])
        self.assertTrue(all(h.startswith("2026-12-28") for h in proximos_horarios(set(), 6, manha)))
        self.assertEqual(horas(set(), manha.replace(hour=15)), ["18:30", "21:00"])
        # 20:00 já marcado (regra antiga): respeita 90 min; agendamento de outro dia não atrapalha
        self.assertEqual(horas({"2026-12-28T20:00:00-03:00"}, manha), ["11:30", "15:30", "18:30"])
        self.assertEqual(len(horas({"2026-12-30T20:00:00-03:00"}, manha)), 4)
        cheio = {f"2026-12-28T{h}:00-03:00" for h in ("08:00", "10:00", "13:30", "17:00")}
        self.assertEqual(horas(cheio, manha), [])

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
            self.assertEqual([o["slug"] for o in out], ["novo"])
            self.assertEqual(out[0]["agendar_para"], "2026-12-15T11:30:00-03:00")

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
