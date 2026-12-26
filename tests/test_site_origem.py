"""Links por rede (/tk e /tg): cópia da home, com canonical na home e fora do sitemap. /wa é entrada leve."""
import dataclasses
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import Settings
from site_builder import SiteBuilder


class TestLinksPorRede(unittest.TestCase):
    def test_copias_da_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = dataclasses.replace(Settings.from_env(), site_url="https://exemplo.pages.dev")
            index = SiteBuilder(settings, site_dir=Path(tmp)).build([])
            home = index.read_text(encoding="utf-8")
            sitemap = (Path(tmp) / "sitemap.xml").read_text(encoding="utf-8")
            self.assertIn('<link rel="canonical" href="https://exemplo.pages.dev/">', home)
            for rede in ("tk", "tg", "yt", "ig", "fb"):
                self.assertEqual((Path(tmp) / rede / "index.html").read_text(encoding="utf-8"), home)
                self.assertNotIn(f"/{rede}/", sitemap)

    def test_painel_json(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "ofertas_fila.json").write_text(json.dumps([
                {"title": "A", "price": 10, "added_at": "2026-12-20T06:00:00-03:00", "image_url": "assets/produtos/a.jpg"},
                {"title": "B", "price": 20, "added_at": "2026-12-21T06:00:00-03:00", "image_url": "https://x/b.webp"},
            ]), encoding="utf-8")
            (Path(tmp) / "social_log.json").write_text(json.dumps({"queue_ab_1": {"youtube": {"url": "https://youtube.com/shorts/z", "scheduled_for": "2026-12-22T14:30:00Z"}}}), encoding="utf-8")
            b = SiteBuilder(dataclasses.replace(Settings.from_env(), site_url="https://exemplo.pages.dev"), site_dir=Path(tmp))
            m = json.loads(b._painel_json([{"deal_id": "queue_ab_0", "image_url": "/produtos/a.jpg"}], data_dir=Path(tmp)))
            self.assertEqual(m["1"]["foto"], "https://exemplo.pages.dev/produtos/a.jpg")
            self.assertEqual(m["2"]["data"], "2026-12-21T06:00:00-03:00")
            self.assertEqual(m["2"]["video"]["url"], "https://youtube.com/shorts/z")
            self.assertNotIn("video", m["1"])


if __name__ == "__main__":
    unittest.main()
