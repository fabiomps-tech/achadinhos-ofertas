from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from daily_report import _queue_freshness, _queue_stale_attention


class TestQueueStaleAlarm(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)

    def _item(self, hours_ago: float, offset: str = "-03:00") -> dict:
        dt = self.now - timedelta(hours=hours_ago)
        if offset == "-03:00":
            dt = dt.astimezone(timezone(timedelta(hours=-3)))
        return {"title": "x", "added_at": dt.isoformat(timespec="seconds")}

    def test_fresh_queue_has_no_alert(self) -> None:
        queue = [self._item(30), self._item(5)]
        self.assertIsNone(_queue_stale_attention(queue, self.now))

    def test_queue_older_than_12h_alerts(self) -> None:
        queue = [self._item(40), self._item(13)]
        alert = _queue_stale_attention(queue, self.now)
        self.assertIsNotNone(alert)
        self.assertIn("Fila parada", alert)
        self.assertIn("há 13 h", alert)

    def test_uses_most_recent_not_last_item(self) -> None:
        # O item mais novo não precisa ser o último da lista
        queue = [self._item(2), self._item(50)]
        latest, age = _queue_freshness(queue, self.now)
        self.assertAlmostEqual(age, 2, places=3)
        self.assertIsNone(_queue_stale_attention(queue, self.now))

    def test_mixed_timezones_and_invalid_values(self) -> None:
        queue = [
            {"added_at": "lixo"},
            {"added_at": ""},
            {"sem": "added_at"},
            "não é dict",
            {"added_at": (self.now - timedelta(hours=11)).strftime("%Y-%m-%dT%H:%M:%SZ")},
        ]
        self.assertIsNone(_queue_stale_attention(queue, self.now))

    def test_exactly_12h_does_not_alert(self) -> None:
        self.assertIsNone(_queue_stale_attention([self._item(12)], self.now))

    def test_empty_or_invalid_queue_alerts(self) -> None:
        self.assertIn("Fila parada", _queue_stale_attention([], self.now))
        self.assertIn("Fila parada", _queue_stale_attention({}, self.now))


if __name__ == "__main__":
    unittest.main()
