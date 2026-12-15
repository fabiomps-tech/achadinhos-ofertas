import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

import media_generator
import site_builder
from config import Settings
from site_builder import SiteBuilder
from telegram_client import TelegramClient


def _make_sample_jpg(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (64, 64), color=(255, 120, 0))
    img.save(path, format="JPEG")
    return path


class TestLocalProductImages(unittest.TestCase):
    def test_media_generator_loads_local_image(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            img_path = _make_sample_jpg(Path(td) / "bule_magalu.jpg")
            loaded = media_generator._download_image(str(img_path))
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.size, (64, 64))
            self.assertEqual(loaded.mode, "RGBA")

    def test_telegram_send_photo_uploads_local_file_multipart(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            img_path = _make_sample_jpg(Path(td) / "cafeteira_magalu.jpg")
            client = TelegramClient(bot_token="123:TEST")

            fake_resp = MagicMock()
            fake_resp.__enter__.return_value = fake_resp
            fake_resp.read.return_value = b'{"ok": true, "result": {"message_id": 42}}'

            with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
                res = client.send_photo(
                    chat_id="@canal_teste",
                    photo_url=str(img_path),
                    caption="<b>Oferta Magalu</b>",
                    button_text="Ver na Magalu",
                    button_url="https://www.magazinevoce.com.br/magazinecacaofertasbrsp/p/123",
                )

            self.assertTrue(res["ok"])
            req = mock_open.call_args[0][0]
            self.assertTrue(req.full_url.endswith("/sendPhoto"))
            self.assertIn("multipart/form-data; boundary=", req.get_header("Content-type"))
            self.assertIn(b'name="photo"; filename="cafeteira_magalu.jpg"', req.data)

    def test_site_builder_copies_and_renders_local_product_image(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            fake_repo = tmp_path / "repo"
            img_path = _make_sample_jpg(fake_repo / "assets" / "produtos" / "bule-tramontina.jpg")
            out_site = tmp_path / "site"

            settings = Settings(site_url="https://achadinhos-ofertas-7316.pages.dev")
            builder = SiteBuilder(settings=settings, site_dir=out_site)

            deal = {
                "deal_id": "queue_test_1",
                "title": "Bule Térmico Tramontina Exata 1L",
                "source": "Magazine Luiza",
                "price": 80.35,
                "original_price": 137.99,
                "discount_percent": 41,
                "url": "https://www.magazineluiza.com.br/bule/p/238549900/",
                "image_url": "assets/produtos/bule-tramontina.jpg",
            }

            with patch.object(site_builder, "__file__", str(fake_repo / "site_builder.py")):
                index_path = builder.build([deal])

            copied = out_site / "img" / "produtos" / img_path.name
            self.assertTrue(copied.is_file())
            index_html = index_path.read_text(encoding="utf-8")
            self.assertIn('src="/img/produtos/bule-tramontina.jpg"', index_html)
            self.assertIn('referrerpolicy="no-referrer"', index_html)

            detail_pages = list((out_site / "ofertas").glob("*/index.html"))
            self.assertEqual(len(detail_pages), 1)
            detail_html = detail_pages[0].read_text(encoding="utf-8")
            self.assertIn('src="/img/produtos/bule-tramontina.jpg"', detail_html)
            self.assertIn(
                'content="https://achadinhos-ofertas-7316.pages.dev/img/produtos/bule-tramontina.jpg"',
                detail_html,
            )


if __name__ == "__main__":
    unittest.main()
