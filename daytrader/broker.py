from __future__ import annotations

from datetime import datetime

from daytrader.models import ClosedTrade, Fill, Position, SessionState
from daytrader.pnl import apply_slippage, fee_on, flatten_equity, mark_equity, realized_pnl, unrealized_pnl
from daytrader.models import AccountSnapshot


class PaperBroker:
    def __init__(self, state: SessionState):
        self.state = state

    def buy(
        self,
        symbol: str,
        qty: float,
        price: float,
        ts: datetime,
        stop: float,
        target: float,
        reason: str,
    ) -> Fill | None:
        if qty <= 0 or price <= 0:
            return None
        if symbol in self.state.positions:
            return None
        fill_price = apply_slippage(price, "buy", self.state.config.slippage_rate)
        notional = qty * fill_price
        fee = fee_on(notional, self.state.config.fee_rate)
        cost = notional + fee
        if cost > self.state.cash + 1e-9:
            return None
        self.state.cash -= cost
        self.state.fees_paid += fee
        fill = Fill(
            ts=ts,
            symbol=symbol,
            side="buy",
            qty=qty,
            price=fill_price,
            fee=fee,
            notional=notional,
            reason=reason,
        )
        self.state.fills.append(fill)
        self.state.positions[symbol] = Position(
            symbol=symbol,
            qty=qty,
            avg_price=fill_price,
            entry_fee=fee,
            opened_at=ts,
            stop=stop,
            target=target,
            high_water=fill_price,
        )
        return fill

    def sell(self, symbol: str, price: float, ts: datetime, reason: str) -> ClosedTrade | None:
        position = self.state.positions.get(symbol)
        if position is None or price <= 0:
            return None
        fill_price = apply_slippage(price, "sell", self.state.config.slippage_rate)
        notional = position.qty * fill_price
        fee = fee_on(notional, self.state.config.fee_rate)
        self.state.cash += notional - fee
        self.state.fees_paid += fee
        pnl = realized_pnl(
            position.avg_price,
            fill_price,
            position.qty,
            position.entry_fee,
            fee,
        )
        self.state.realized_pnl += pnl
        fill = Fill(
            ts=ts,
            symbol=symbol,
            side="sell",
            qty=position.qty,
            price=fill_price,
            fee=fee,
            notional=notional,
            reason=reason,
        )
        self.state.fills.append(fill)
        trade = ClosedTrade(
            symbol=symbol,
            qty=position.qty,
            entry_price=position.avg_price,
            exit_price=fill_price,
            entry_fee=position.entry_fee,
            exit_fee=fee,
            opened_at=position.opened_at,
            closed_at=ts,
            reason=reason,
            pnl=pnl,
            stop=position.stop,
            target=position.target,
        )
        self.state.closed_trades.append(trade)
        del self.state.positions[symbol]
        return trade

    def marks_from_prices(self, prices: dict[str, float]) -> dict[str, float]:
        marks = dict(prices)
        for symbol, position in self.state.positions.items():
            marks.setdefault(symbol, position.avg_price)
        return marks

    def snapshot(self, ts: datetime, prices: dict[str, float]) -> AccountSnapshot:
        marks = self.marks_from_prices(prices)
        equity = mark_equity(self.state.cash, self.state.positions, marks)
        flatten = flatten_equity(
            self.state.cash,
            self.state.positions,
            marks,
            self.state.config.fee_rate,
            self.state.config.slippage_rate,
        )
        unrealized = 0.0
        for symbol, position in self.state.positions.items():
            unrealized += unrealized_pnl(
                position,
                marks[symbol],
                self.state.config.fee_rate,
                self.state.config.slippage_rate,
                flatten=False,
            )
        snap = AccountSnapshot(
            ts=ts,
            cash=self.state.cash,
            equity=equity,
            flatten_equity=flatten,
            realized_pnl=self.state.realized_pnl,
            unrealized_pnl=unrealized,
            fees_paid=self.state.fees_paid,
            net_profit=equity - self.state.starting_cash,
            flatten_profit=flatten - self.state.starting_cash,
            open_positions=len(self.state.positions),
            day_pnl=equity - (self.state.day_start_equity or self.state.starting_cash),
        )
        self.state.snapshots.append(snap)
        return snap

    def flatten_all(self, ts: datetime, prices: dict[str, float], reason: str) -> None:
        for symbol in list(self.state.positions):
            price = prices.get(symbol, self.state.positions[symbol].avg_price)
            self.sell(symbol, price, ts, reason)
