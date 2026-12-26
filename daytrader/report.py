from __future__ import annotations

from tabulate import tabulate

from daytrader.engine import SessionResult


def _money(value: float | None) -> str:
    if value is None:
        return "-"
    if value > 0:
        return f"+${value:,.2f}"
    if value < 0:
        return f"-${abs(value):,.2f}"
    return f"${value:,.2f}"


def _pct(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value * 100:.2f}%"


def format_setups(result: SessionResult) -> str:
    rows = []
    for setup in result.state.setups:
        rows.append(
            [
                setup.symbol,
                setup.action,
                f"{setup.last_price:.2f}",
                f"{setup.sma20:.2f}" if setup.sma20 is not None else "-",
                f"{setup.sma50:.2f}" if setup.sma50 is not None else "-",
                f"{setup.trend_strength * 100:.2f}%",
                f"{setup.catalyst_risk * 100:.2f}%",
                f"{setup.entry:.2f}" if setup.entry is not None else "-",
                f"{setup.stop:.2f}" if setup.stop is not None else "-",
                f"{setup.target:.2f}" if setup.target is not None else "-",
                f"{setup.qty:.4f}" if setup.qty is not None else "-",
                setup.reason,
            ]
        )
    headers = [
        "Symbol",
        "Action",
        "Last",
        "SMA20",
        "SMA50",
        "Trend",
        "Catalyst",
        "Entry",
        "Stop",
        "2R Target",
        "Qty",
        "Reason",
    ]
    title = "# Watchlist scan: MA crossover 20/50\n\n"
    title += "BUY rows are ranked by trend strength minus catalyst risk. WAIT and NO TRADE are skipped.\n\n"
    return title + tabulate(rows, headers=headers, tablefmt="github")


def format_pnl(result: SessionResult) -> str:
    state = result.state
    last = state.snapshots[-1] if state.snapshots else None
    net = last.net_profit if last else 0.0
    flatten = last.flatten_profit if last else 0.0
    equity = last.equity if last else state.cash
    ret = net / state.starting_cash if state.starting_cash else 0.0
    summary = result.summary
    lines = [
        "# Paper trading profit and loss",
        "",
        f"Mode: {state.mode}",
        f"Data: {state.data_source}",
        f"Starting cash: ${state.starting_cash:,.2f}",
        f"Ending equity: ${equity:,.2f}",
        f"NET PROFIT: {_money(net)}  ({_pct(ret)})",
        f"If flattened now: {_money(flatten)}",
        f"Realized P&L: {_money(state.realized_pnl)}",
        f"Unrealized P&L: {_money(last.unrealized_pnl if last else 0.0)}",
        f"Fees and commissions: ${state.fees_paid:,.2f}",
        f"Closed trades: {summary['closed_trades']}",
        f"Winning trades: {summary['winning_trades']}   Gross profit: {_money(summary['gross_profit'])}",
        f"Losing trades: {summary['losing_trades']}   Gross loss: {_money(summary['gross_loss'])}",
        f"Win rate: {_pct(summary['win_rate'])}",
        f"Average win: {_money(summary['average_win'])}",
        f"Average loss: {_money(summary['average_loss'])}",
    ]
    if state.halted:
        lines.append(f"Halted: {state.halt_reason}")
    lines.append("")
    lines.append("Paper results only. Past or simulated profit is not a forecast.")
    if state.closed_trades:
        rows = [
            [
                trade.symbol,
                f"{trade.qty:.4f}",
                f"{trade.entry_price:.2f}",
                f"{trade.exit_price:.2f}",
                _money(trade.pnl),
                trade.reason,
            ]
            for trade in state.closed_trades
        ]
        lines.append("")
        lines.append("## Closed trades")
        lines.append("")
        lines.append(
            tabulate(
                rows,
                headers=["Symbol", "Qty", "Entry", "Exit", "P&L", "Reason"],
                tablefmt="github",
            )
        )
    return "\n".join(lines)


def format_session(result: SessionResult) -> str:
    parts = [format_pnl(result)]
    if result.state.setups:
        parts.extend(["", format_setups(result)])
    if result.state.notes:
        parts.extend(["", "## Notes", ""])
        parts.extend(f"- {note}" for note in result.state.notes)
    return "\n".join(parts)
