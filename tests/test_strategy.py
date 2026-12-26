import unittest
from datetime import datetime, timedelta, timezone

from daytrader.indicators import crossover_up, sma
from daytrader.models import Bar, SessionConfig
from daytrader.strategy import evaluate_symbol, plan_long, rank_setups


def make_bars(closes: list[float]) -> list[Bar]:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    bars = []
    for i, close in enumerate(closes):
        bars.append(
            Bar(
                ts=start + timedelta(days=i),
                open=close,
                high=close * 1.01,
                low=close * 0.99,
                close=close,
                volume=1_000_000,
            )
        )
    return bars


class StrategyTests(unittest.TestCase):
    def test_sma_window(self):
        self.assertIsNone(sma([1, 2, 3], 5))
        self.assertAlmostEqual(sma([1, 2, 3, 4], 2), 3.5)

    def test_crossover_up(self):
        self.assertTrue(crossover_up(9, 10, 11, 10))
        self.assertFalse(crossover_up(11, 10, 12, 10))

    def test_wait_without_fresh_cross(self):
        closes = [100 + i * 0.2 for i in range(60)]
        setup = evaluate_symbol("AAPL", make_bars(closes), 10_000, 10_000, SessionConfig())
        self.assertIn(setup.action, {"WAIT", "NO TRADE"})
        self.assertNotEqual(setup.action, "BUY")

    def test_position_size_respects_risk_and_cap(self):
        closes = [100.0] * 60
        bars = make_bars(closes)
        entry, stop, target, qty, risk = plan_long(bars, 10_000, 10_000, SessionConfig())
        self.assertLess(stop, entry)
        self.assertAlmostEqual(target, entry + 2 * (entry - stop))
        self.assertLessEqual(qty * entry, 1_000 + 1e-6)
        self.assertLessEqual(risk, 100 + 1e-6)
        self.assertGreater(qty, 0)

    def test_rank_puts_buys_first(self):
        from daytrader.models import Setup

        setups = [
            Setup("AAPL", "WAIT", "wait", 1, 1, 1, 0.1, 0.01, 0.09),
            Setup("NVDA", "BUY", "buy", 1, 1, 1, 0.2, 0.01, 0.19, 1, 0.9, 1.2, 1, 10),
            Setup("TSLA", "NO TRADE", "no", 1, 1, 1, -0.1, 0.02, -0.12),
        ]
        ranked = rank_setups(setups)
        self.assertEqual(ranked[0].symbol, "NVDA")


if __name__ == "__main__":
    unittest.main()
