import unittest
from monitor import (
    is_alert_window,
    detect_volume_oi_signal,
    detect_funding_signal,
)
from datetime import datetime, timezone


def candle(close: float, volume: float, open_: float = None) -> list:
    open_ = close if open_ is None else open_
    return [0, open_, close * 1.01, close * 0.99, close, volume]


class MonitorTests(unittest.TestCase):
    def test_alert_window_day_and_evening(self):
        self.assertTrue(is_alert_window(datetime(2026, 1, 1, 2, 0, tzinfo=timezone.utc)))
        self.assertTrue(is_alert_window(datetime(2026, 1, 1, 10, 30, tzinfo=timezone.utc)))

    def test_volume_oi_breakout(self):
        candles = [candle(100.0, 100.0) for _ in range(12)]
        candles.append(candle(104.0, 400.0))
        oi_history = [{"openInterest": 1000}, {"openInterest": 1060}]
        signal = detect_volume_oi_signal("binance", "TEST/USDT:USDT", candles, oi_history)
        self.assertIsNotNone(signal)
        self.assertEqual(signal.kind, "VOLUME_OI")

    def test_extreme_funding_wick(self):
        candles = [candle(100.0, 100.0) for _ in range(3)]
        candles[-1] = [0, 100.0, 106.0, 99.0, 101.0, 100.0]
        signal = detect_funding_signal("bybit", "TEST/USDT:USDT", candles, 0.002)
        self.assertIsNotNone(signal)
        self.assertEqual(signal.kind, "FUNDING")


if __name__ == "__main__":
    unittest.main()

