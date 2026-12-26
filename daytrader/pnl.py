"""Fee-aware profit and loss math.

Every figure is computed from fills and marks. Winning and losing trades
are both included in net profit.
"""

from __future__ import annotations

from daytrader.models import ClosedTrade, Position


def apply_slippage(price: float, side: str, slippage_rate: float) -> float:
    if price <= 0:
        raise ValueError("price must be positive")
    if side == "buy":
        return price * (1.0 + slippage_rate)
    if side == "sell":
        return price * (1.0 - slippage_rate)
    raise ValueError(f"unknown side: {side}")


def fee_on(notional: float, fee_rate: float) -> float:
    if notional < 0:
        raise ValueError("notional must be non-negative")
    return notional * fee_rate


def realized_pnl(
    entry_price: float,
    exit_price: float,
    qty: float,
    entry_fee: float,
    exit_fee: float,
) -> float:
    """Profit or loss after both entry and exit fees."""
    if qty <= 0:
        raise ValueError("qty must be positive")
    return (exit_price - entry_price) * qty - entry_fee - exit_fee


def unrealized_pnl(
    position: Position,
    mark_price: float,
    fee_rate: float,
    slippage_rate: float,
    flatten: bool = False,
) -> float:
    """Open-position P&L marked to the current price.

    When flatten is True, estimated exit slippage and fees are deducted so
    the figure is closer to cash if the position were closed now.
    """
    if mark_price <= 0:
        raise ValueError("mark_price must be positive")
    if flatten:
        exit_price = apply_slippage(mark_price, "sell", slippage_rate)
        notional = position.qty * exit_price
        exit_fee = fee_on(notional, fee_rate)
        return realized_pnl(
            position.avg_price,
            exit_price,
            position.qty,
            position.entry_fee,
            exit_fee,
        )
    market_value = position.qty * mark_price
    cost_basis = position.qty * position.avg_price + position.entry_fee
    return market_value - cost_basis


def mark_equity(cash: float, positions: dict[str, Position], marks: dict[str, float]) -> float:
    equity = cash
    for symbol, position in positions.items():
        price = marks.get(symbol)
        if price is None:
            price = position.avg_price
        equity += position.qty * price
    return equity


def flatten_equity(
    cash: float,
    positions: dict[str, Position],
    marks: dict[str, float],
    fee_rate: float,
    slippage_rate: float,
) -> float:
    equity = cash
    for symbol, position in positions.items():
        mark = marks.get(symbol, position.avg_price)
        exit_price = apply_slippage(mark, "sell", slippage_rate)
        notional = position.qty * exit_price
        equity += notional - fee_on(notional, fee_rate)
    return equity


def win_rate(trades: list[ClosedTrade]) -> float:
    if not trades:
        return 0.0
    wins = sum(1 for trade in trades if trade.pnl > 0)
    return wins / len(trades)


def profit_factor(trades: list[ClosedTrade]) -> float | None:
    gains = sum(trade.pnl for trade in trades if trade.pnl > 0)
    losses = abs(sum(trade.pnl for trade in trades if trade.pnl < 0))
    if losses == 0:
        # JSON cannot encode infinity; callers treat None as undefined.
        return None
    return gains / losses


def summarize_trades(trades: list[ClosedTrade]) -> dict[str, float | int | None]:
    wins = [trade.pnl for trade in trades if trade.pnl > 0]
    losses = [trade.pnl for trade in trades if trade.pnl < 0]
    flats = [trade.pnl for trade in trades if trade.pnl == 0]
    return {
        "closed_trades": len(trades),
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "flat_trades": len(flats),
        "gross_profit": sum(wins),
        "gross_loss": sum(losses),
        "win_rate": win_rate(trades),
        "profit_factor": profit_factor(trades),
        "average_win": (sum(wins) / len(wins)) if wins else 0.0,
        "average_loss": (sum(losses) / len(losses)) if losses else 0.0,
    }
