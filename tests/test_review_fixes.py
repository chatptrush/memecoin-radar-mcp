import json
import unittest
from datetime import datetime, timedelta, timezone

from daytrader.broker import PaperBroker
from daytrader.engine import _manage_exits, run_backtest
from daytrader.market import normalize_range, synthetic_bars, synthetic_watchlist
from daytrader.models import Bar, SessionConfig, SessionState
from daytrader.strategy import plan_long


def bar(ts: datetime, open_: float, high: float, low: float, close: float) -> Bar:
    return Bar(ts=ts, open=open_, high=high, low=low, close=close, volume=1_000_000)


class ReviewFixTests(unittest.TestCase):
    def test_gap_through_stop_fills_at_the_open(self):
        config = SessionConfig(starting_cash=10_000, fee_rate=0.0, slippage_rate=0.0)
        state = SessionState(config=config, cash=9_000, starting_cash=10_000)
        broker = PaperBroker(state)
        opened = datetime(2026, 1, 2, tzinfo=timezone.utc)
        broker.buy("AAPL", 10, 100, opened, 95, 120, "test")
        gap = opened + timedelta(days=1)
        series = {
            "AAPL": [
                bar(opened, 100, 101, 99, 100),
                bar(gap, 90, 92, 88, 91),
            ]
        }
        _manage_exits(state, broker, gap, series, {"AAPL": 91})
        self.assertEqual(state.positions, {})
        self.assertAlmostEqual(state.closed_trades[0].exit_price, 90)
        self.assertEqual(state.closed_trades[0].reason, "stop gap")
        self.assertLess(state.closed_trades[0].pnl, 0)

    def test_missing_bar_does_not_reuse_a_stale_stop(self):
        config = SessionConfig(starting_cash=10_000, fee_rate=0.0, slippage_rate=0.0)
        state = SessionState(config=config, cash=9_000, starting_cash=10_000)
        broker = PaperBroker(state)
        opened = datetime(2026, 1, 2, tzinfo=timezone.utc)
        broker.buy("AAPL", 10, 100, opened, 95, 120, "test")
        stop_bar = opened + timedelta(days=1)
        later = opened + timedelta(days=2)
        series = {
            "AAPL": [
                bar(opened, 100, 101, 99, 100),
                bar(stop_bar, 100, 101, 90, 96),
            ]
        }
        _manage_exits(state, broker, later, series, {"AAPL": 96})
        self.assertIn("AAPL", state.positions)
        self.assertEqual(state.closed_trades, [])

    def test_daily_loss_cap_uses_prior_close_equity(self):
        crash_ts = datetime(2026, 3, 1, tzinfo=timezone.utc)
        config = SessionConfig(starting_cash=10_000, fee_rate=0.0, slippage_rate=0.0, daily_loss_cap=0.03)
        state = SessionState(
            config=config,
            cash=5_000,
            starting_cash=10_000,
            day_start_equity=10_000,
            current_day=(crash_ts - timedelta(days=1)).date().isoformat(),
        )
        broker = PaperBroker(state)
        broker.buy("AAPL", 50, 100, crash_ts - timedelta(days=1), 80, 140, "test")
        from daytrader.engine import _check_daily_loss, _maybe_roll_day

        _maybe_roll_day(state, crash_ts, 10_000)
        self.assertEqual(state.day_start_equity, 10_000)
        snap_equity = 5_000 + 50 * 90
        self.assertLess(snap_equity, 10_000 * 0.97)
        _check_daily_loss(state, broker, crash_ts, {"AAPL": 90}, snap_equity)
        self.assertTrue(state.halted)
        self.assertEqual(state.positions, {})

    def test_intraday_range_is_normalized(self):
        self.assertEqual(normalize_range("5m", "6mo"), "5d")
        self.assertEqual(normalize_range("1d", "6mo"), "6mo")
        self.assertEqual(normalize_range("1d", "ytd"), "ytd")
        self.assertEqual(normalize_range("1d", "10y"), "10y")
        self.assertEqual(normalize_range("1h", "2y"), "2y")
        self.assertEqual(normalize_range("5m", "60d"), "60d")
        self.assertEqual(normalize_range("5m", "max"), "60d")
        self.assertEqual(normalize_range("1h", "max"), "2y")
        self.assertEqual(normalize_range("1d", "max"), "10y")
        self.assertEqual(normalize_range("1d", "5d"), "5d")

    def test_sample_bars_follow_the_requested_interval(self):
        bars = synthetic_bars("AAPL", bars=3, interval="5m")
        self.assertEqual(bars[1].ts - bars[0].ts, timedelta(minutes=5))

    def test_later_same_bar_buy_is_resized_to_remaining_cash(self):
        bars = [
            bar(datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=i), 100, 101, 99, 100)
            for i in range(60)
        ]
        config = SessionConfig(starting_cash=10_000, fee_rate=0.0, slippage_rate=0.0)
        _entry, _stop, _target, full_qty, _risk = plan_long(bars, 10_000, 10_000, config)
        _entry, _stop, _target, leftover_qty, _risk = plan_long(bars, 10_000, 200, config)
        self.assertGreater(full_qty, leftover_qty)
        self.assertLessEqual(leftover_qty * 100, 200 + 1e-6)

    def test_backtest_json_has_no_infinity(self):
        result = run_backtest(series=synthetic_watchlist(seed=7, bars=80), config=SessionConfig())
        encoded = json.dumps(result.to_dict(), allow_nan=False)
        self.assertNotIn("Infinity", encoded)


if __name__ == "__main__":
    unittest.main()
