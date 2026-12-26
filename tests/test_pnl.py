import unittest

from daytrader.models import Position
from daytrader.models import ClosedTrade
from daytrader.pnl import apply_slippage, profit_factor, realized_pnl, unrealized_pnl
from datetime import datetime, timezone


class PnlTests(unittest.TestCase):
    def test_realized_profit_after_fees(self):
        pnl = realized_pnl(entry_price=100, exit_price=110, qty=2, entry_fee=1, exit_fee=1)
        self.assertAlmostEqual(pnl, 18.0)

    def test_realized_loss_after_fees(self):
        pnl = realized_pnl(entry_price=100, exit_price=90, qty=2, entry_fee=1, exit_fee=1)
        self.assertAlmostEqual(pnl, -22.0)

    def test_slippage_worsens_both_sides(self):
        self.assertGreater(apply_slippage(100, "buy", 0.01), 100)
        self.assertLess(apply_slippage(100, "sell", 0.01), 100)

    def test_unrealized_marks_open_profit(self):
        position = Position(
            symbol="AAPL",
            qty=10,
            avg_price=100,
            entry_fee=0,
            opened_at=datetime.now(timezone.utc),
            stop=95,
            target=110,
            high_water=100,
        )
        self.assertAlmostEqual(unrealized_pnl(position, 105, 0.0, 0.0), 50.0)

    def test_profit_factor_is_json_safe_when_there_are_no_losses(self):
        trade = ClosedTrade(
            symbol="AAPL",
            qty=1,
            entry_price=100,
            exit_price=110,
            entry_fee=0,
            exit_fee=0,
            opened_at=datetime.now(timezone.utc),
            closed_at=datetime.now(timezone.utc),
            reason="2R target",
            pnl=10,
            stop=95,
            target=110,
        )
        self.assertIsNone(profit_factor([trade]))


if __name__ == "__main__":
    unittest.main()
