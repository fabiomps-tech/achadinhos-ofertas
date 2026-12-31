"""Faixa "Mais clicados da semana" da vitrine."""
import dataclasses
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import click_analytics
from config import Settings
from site_builder import SiteBuilder


class TestMaisClicados(unittest.TestCase):
    def home(self, nums):
        deals = [{"deal_id": f"queue_ab_{i}", "title": f"Produto {i + 1}", "price": 10, "source": "Magalu", "url": "https://x.com/p"} for i in range(9)]
        with tempfile.TemporaryDirectory() as tmp:
            b = SiteBuilder(dataclasses.replace(Settings.from_env(), site_url="https://exemplo.pages.dev"), site_dir=Path(tmp))
            return b.build(deals, mais_clicados=nums).read_text(encoding="utf-8")

    def test_ordem_do_painel_limite_e_inexistentes(self):
        faixa = self.home([5, 999, 2, 9, 1, 3, 4, 6]).split('class="spotlight clicados-spotlight"')[1].split("</section>")[0]
        self.assertEqual(re.findall(r"nº (\d+)</span>", faixa), ["5", "2", "9", "1", "3", "4"])

    def test_sem_dados_suficientes_nao_mostra(self):
        for nums in (None, [], [1, 2]):
            self.assertNotIn("Mais clicados da semana", self.home(nums))

    def test_painel_fora_do_ar(self):
        with mock.patch.object(click_analytics.requests, "get", side_effect=requests.ConnectionError("x")):
            self.assertEqual(click_analytics.fetch_top_clicked("https://p"), [])


if __name__ == "__main__":
    unittest.main()
