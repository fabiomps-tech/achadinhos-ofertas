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
            for rede in ("tk", "tg", "yt", "ig"):
                self.assertEqual((Path(tmp) / rede / "index.html").read_text(encoding="utf-8"), home)
                self.assertNotIn(f"/{rede}/", sitemap)


if __name__ == "__main__":
    unittest.main()
