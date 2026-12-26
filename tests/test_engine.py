import unittest
from datetime import datetime, timedelta, timezone

from daytrader.broker import PaperBroker
from daytrader.engine import run_backtest
from daytrader.market import synthetic_watchlist
from daytrader.models import SessionConfig, SessionState
from daytrader.engine import scan_from_series


class EngineTests(unittest.TestCase):
    def test_round_trip_profit_and_loss_are_both_counted(self):
        config = SessionConfig(starting_cash=10_000, fee_rate=0.0, slippage_rate=0.0)
        state = SessionState(config=config, cash=10_000, starting_cash=10_000)
        broker = PaperBroker(state)
        ts = datetime(2026, 1, 2, tzinfo=timezone.utc)
        broker.buy("AAPL", 10, 100, ts, 95, 110, "test")
        broker.sell("AAPL", 110, ts + timedelta(days=1), "2R target")
        broker.buy("NVDA", 10, 100, ts + timedelta(days=2), 95, 110, "test")
        broker.sell("NVDA", 90, ts + timedelta(days=3), "stop")
        snap = broker.snapshot(ts + timedelta(days=3), {})
        self.assertAlmostEqual(state.realized_pnl, 0.0)
        self.assertAlmostEqual(snap.net_profit, 0.0)
        self.assertEqual(len(state.closed_trades), 2)
        self.assertGreater(state.closed_trades[0].pnl, 0)
        self.assertLess(state.closed_trades[1].pnl, 0)

    def test_backtest_reports_net_profit_from_equity(self):
        series = synthetic_watchlist(seed=7, bars=180)
        result = run_backtest(series=series, config=SessionConfig(starting_cash=10_000))
        last = result.state.snapshots[-1]
        self.assertAlmostEqual(last.net_profit, last.equity - 10_000, places=6)
        self.assertEqual(result.state.positions, {})
        self.assertGreaterEqual(result.summary["closed_trades"], 0)
        payload = result.to_dict()
        self.assertIn("net_profit", payload)
        self.assertEqual(payload["summary"]["winning_trades"] + payload["summary"]["losing_trades"] + payload["summary"]["flat_trades"], payload["summary"]["closed_trades"])

    def test_scan_only_watchlist_symbols(self):
        series = synthetic_watchlist(seed=3, bars=80)
        setups = scan_from_series(series)
        self.assertEqual(len(setups), 12)
        self.assertTrue(all(setup.action in {"BUY", "WAIT", "NO TRADE"} for setup in setups))

    def test_daily_loss_cap_halts_and_flattens(self):
        config = SessionConfig(starting_cash=10_000, fee_rate=0.0, slippage_rate=0.0, daily_loss_cap=0.03)
        state = SessionState(
            config=config,
            cash=10_000,
            starting_cash=10_000,
            day_start_equity=10_000,
        )
        broker = PaperBroker(state)
        ts = datetime(2026, 1, 2, tzinfo=timezone.utc)
        broker.buy("AAPL", 10, 100, ts, 50, 200, "test")
        # Cash is 9,000 and the mark crashes, so equity falls through the 3% cap.
        prices = {"AAPL": 60.0}
        snap = broker.snapshot(ts, prices)
        self.assertLess(snap.equity, 9_700)
        from daytrader.engine import _check_daily_loss

        _check_daily_loss(state, broker, ts, prices, snap.equity)
        self.assertTrue(state.halted)
        self.assertEqual(state.positions, {})


if __name__ == "__main__":
    unittest.main()
