from __future__ import annotations

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from sports_sources import _sports_slate_date


class SportsSlateDateTests(unittest.TestCase):
    def test_after_midnight_uses_calendar_day(self) -> None:
        current = datetime(2026, 6, 13, 4, 38, tzinfo=ZoneInfo("Asia/Shanghai"))
        self.assertEqual(_sports_slate_date(current).isoformat(), "2026-06-13")


if __name__ == "__main__":
    unittest.main()
