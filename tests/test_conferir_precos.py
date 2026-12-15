import json
import tempfile
import unittest
from pathlib import Path

from conferir_precos import cancelled_deal_ids, decidir


class TestConferirPrecos(unittest.TestCase):
    def test_decide_cancel_when_price_rises_over_5_percent(self) -> None:
        self.assertEqual(decidir(100.0, 106.0, False)[0], "cancelar")
        self.assertEqual(decidir(100.0, 105.0, False)[0], "ok")
        self.assertEqual(decidir(100.0, 89.9, False)[0], "ok")

    def test_decide_cancel_when_sold_out(self) -> None:
        self.assertEqual(decidir(100.0, None, True)[0], "cancelar")

    def test_cancelled_ids_only_pending_or_done(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.json"
            p.write_text(json.dumps([
                {"deal_id": "a", "decisao": "cancelar", "status": "pendente"},
                {"deal_id": "b", "decisao": "cancelar", "status": "cancelado"},
                {"deal_id": "c", "decisao": "cancelar", "status": "erro"},
                {"deal_id": "d", "decisao": "ok", "status": "ok"},
            ]), encoding="utf-8")
            self.assertEqual(cancelled_deal_ids(p), {"a", "b"})


if __name__ == "__main__":
    unittest.main()
