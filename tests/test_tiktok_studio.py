import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tiktok_studio import listar, proximos_horarios

BRT = timezone(timedelta(hours=-3))


class TestTikTokStudio(unittest.TestCase):
    def test_slots_skip_past_and_taken(self) -> None:
        agora = datetime(2026, 12, 15, 11, 10, tzinfo=BRT)
        out = proximos_horarios({"2026-12-15T13:30:00-03:00"}, 3, agora)
        self.assertEqual(out, ["2026-12-15T16:30:00-03:00", "2026-12-15T18:30:00-03:00", "2026-12-15T20:00:00-03:00"])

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
            log.write_text(json.dumps([{"slug": "feito", "agendado_para": "2026-12-15T11:30:00-03:00"}]), encoding="utf-8")
            out = listar(6, agora, pasta, t / "_index.json", log)
            self.assertEqual([o["slug"] for o in out], ["novo"])
            self.assertEqual(out[0]["agendar_para"], "2026-12-15T13:30:00-03:00")

    def test_list_mirrors_youtube_schedule_when_future(self) -> None:
        import tiktok_studio

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            pasta = t / "tiktok_prontos"; pasta.mkdir()
            agora = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)  # 09:00 BRT
            slug = "ventilador-arno-40cm"
            (pasta / f"{slug}.mp4").write_bytes(b"x")
            (pasta / f"{slug}.txt").write_text("legenda", encoding="utf-8")
            idx = {f"tiktok_prontos/{slug}.mp4": (agora - timedelta(hours=1)).isoformat()}
            (t / "_index.json").write_text(json.dumps(idx), encoding="utf-8")
            original = tiktok_studio._horarios_youtube
            tiktok_studio._horarios_youtube = lambda: {slug: datetime(2026, 12, 17, 16, 30, tzinfo=BRT)}
            try:
                out = listar(6, agora, pasta, t / "_index.json", t / "log.json")
            finally:
                tiktok_studio._horarios_youtube = original
            self.assertEqual(out[0]["agendar_para"], "2026-12-17T16:30:00-03:00")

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
