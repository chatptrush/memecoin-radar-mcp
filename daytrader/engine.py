from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from daytrader.broker import PaperBroker
from daytrader.market import (
    MarketDataError,
    aligned_timestamps,
    bar_on,
    bars_until,
    default_range,
    fetch_watchlist_bars,
    normalize_range,
    synthetic_watchlist,
)
from daytrader.models import WATCHLIST, Bar, SessionConfig, SessionState, Setup
from daytrader.pnl import summarize_trades
from daytrader.strategy import bearish_cross, evaluate_symbol, plan_long, rank_setups


@dataclass
class SessionResult:
    state: SessionState
    summary: dict

    def to_dict(self) -> dict:
        last = self.state.snapshots[-1] if self.state.snapshots else None
        return {
            "mode": self.state.mode,
            "data_source": self.state.data_source,
            "halted": self.state.halted,
            "halt_reason": self.state.halt_reason,
            "notes": self.state.notes,
            "starting_cash": self.state.starting_cash,
            "cash": self.state.cash,
            "equity": last.equity if last else self.state.cash,
            "net_profit": last.net_profit if last else 0.0,
            "flatten_profit": last.flatten_profit if last else 0.0,
            "realized_pnl": self.state.realized_pnl,
            "unrealized_pnl": last.unrealized_pnl if last else 0.0,
            "fees_paid": self.state.fees_paid,
            "summary": self.summary,
            "setups": [_setup_dict(setup) for setup in self.state.setups],
            "positions": [
                {
                    "symbol": pos.symbol,
                    "qty": pos.qty,
                    "avg_price": pos.avg_price,
                    "stop": pos.stop,
                    "target": pos.target,
                    "opened_at": pos.opened_at.isoformat(),
                }
                for pos in self.state.positions.values()
            ],
            "trades": [
                {
                    "symbol": trade.symbol,
                    "qty": trade.qty,
                    "entry_price": trade.entry_price,
                    "exit_price": trade.exit_price,
                    "pnl": trade.pnl,
                    "reason": trade.reason,
                    "opened_at": trade.opened_at.isoformat(),
                    "closed_at": trade.closed_at.isoformat(),
                    "stop": trade.stop,
                    "target": trade.target,
                }
                for trade in self.state.closed_trades
            ],
            "fills": [
                {
                    "ts": fill.ts.isoformat(),
                    "symbol": fill.symbol,
                    "side": fill.side,
                    "qty": fill.qty,
                    "price": fill.price,
                    "fee": fill.fee,
                    "reason": fill.reason,
                }
                for fill in self.state.fills
            ],
            "equity_curve": [
                {
                    "ts": snap.ts.isoformat(),
                    "equity": snap.equity,
                    "net_profit": snap.net_profit,
                    "day_pnl": snap.day_pnl,
                }
                for snap in self.state.snapshots
            ],
        }


def _setup_dict(setup: Setup) -> dict:
    return {
        "symbol": setup.symbol,
        "action": setup.action,
        "reason": setup.reason,
        "last_price": setup.last_price,
        "sma20": setup.sma20,
        "sma50": setup.sma50,
        "trend_strength": setup.trend_strength,
        "catalyst_risk": setup.catalyst_risk,
        "rank_score": setup.rank_score,
        "entry": setup.entry,
        "stop": setup.stop,
        "target": setup.target,
        "qty": setup.qty,
        "risk_dollars": setup.risk_dollars,
        "as_of": setup.as_of.isoformat() if setup.as_of else None,
    }


def _new_state(config: SessionConfig, mode: str, data_source: str) -> SessionState:
    now = datetime.now(timezone.utc)
    return SessionState(
        config=config,
        cash=config.starting_cash,
        starting_cash=config.starting_cash,
        mode=mode,
        started_at=now,
        day_start_equity=config.starting_cash,
        data_source=data_source,
        notes=[
            "Paper trading only. No live orders are sent.",
            "Net profit includes winning trades, losing trades, fees, and slippage.",
            "This bot does not guarantee profits.",
        ],
    )


def load_bars(interval: str, range_: str | None, sample: bool, seed: int) -> tuple[dict[str, list[Bar]], str]:
    range_ = normalize_range(interval, range_ or default_range(interval))
    if sample:
        return synthetic_watchlist(seed=seed, interval=interval), "sample"
    try:
        return fetch_watchlist_bars(interval=interval, range_=range_), "yahoo"
    except MarketDataError:
        bars = synthetic_watchlist(seed=seed, interval=interval)
        return bars, "sample"


def scan_watchlist(
    config: SessionConfig | None = None,
    interval: str = "1d",
    range_: str | None = None,
    sample: bool = False,
    seed: int = 7,
) -> SessionResult:
    config = config or SessionConfig()
    series, source = load_bars(interval, range_, sample, seed)
    state = _new_state(config, mode="scan", data_source=source)
    if source == "sample":
        state.notes.append("Using sample bars because live market data was unavailable or sample mode was requested.")
    equity = config.starting_cash
    setups = [
        evaluate_symbol(symbol, bars, equity, state.cash, config)
        for symbol, bars in series.items()
    ]
    state.setups = rank_setups(setups)
    prices = {symbol: bars[-1].close for symbol, bars in series.items()}
    ts = max(bars[-1].ts for bars in series.values())
    PaperBroker(state).snapshot(ts, prices)
    state.finished_at = datetime.now(timezone.utc)
    return SessionResult(state=state, summary=summarize_trades(state.closed_trades))


def _day_key(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).date().isoformat()


def _maybe_roll_day(state: SessionState, ts: datetime, equity: float) -> None:
    key = _day_key(ts)
    if state.current_day != key:
        state.current_day = key
        state.day_start_equity = equity
        if state.halted and "daily loss" in state.halt_reason:
            state.halted = False
            state.halt_reason = ""


def _check_daily_loss(state: SessionState, broker: PaperBroker, ts: datetime, prices: dict[str, float], equity: float) -> None:
    cap = state.day_start_equity * (1.0 - state.config.daily_loss_cap)
    if equity <= cap:
        state.halted = True
        state.halt_reason = (
            f"Hard daily loss cap hit: equity ${equity:.2f} is at or below "
            f"${cap:.2f} ({state.config.daily_loss_cap:.0%} of the day's starting equity)."
        )
        broker.flatten_all(ts, prices, "daily loss cap")


def _manage_exits(
    state: SessionState,
    broker: PaperBroker,
    ts: datetime,
    series: dict[str, list[Bar]],
    prices: dict[str, float],
) -> None:
    for symbol, position in list(state.positions.items()):
        bars = bars_until(series[symbol], ts)
        if not bars:
            continue
        bar = bar_on(series[symbol], ts)
        if bar is None:
            continue
        if position.opened_at >= ts:
            continue
        position.high_water = max(position.high_water, bar.high)
        if bar.open <= position.stop:
            broker.sell(symbol, bar.open, ts, "stop gap")
            continue
        if bar.low <= position.stop:
            broker.sell(symbol, position.stop, ts, "stop")
            continue
        if bar.open >= position.target:
            broker.sell(symbol, bar.open, ts, "2R target gap")
            continue
        if bar.high >= position.target:
            broker.sell(symbol, position.target, ts, "2R target")
            continue
        if bearish_cross(bars, state.config):
            broker.sell(symbol, bar.close, ts, "bearish 20/50 crossover")


def run_backtest(
    config: SessionConfig | None = None,
    interval: str = "1d",
    range_: str | None = None,
    sample: bool = False,
    seed: int = 7,
    series: dict[str, list[Bar]] | None = None,
) -> SessionResult:
    config = config or SessionConfig()
    if series is None:
        series, source = load_bars(interval, range_, sample, seed)
    else:
        source = "provided"
    state = _new_state(config, mode="backtest", data_source=source)
    if source == "sample":
        state.notes.append("Using sample bars because live market data was unavailable or sample mode was requested.")
    broker = PaperBroker(state)
    stamps = aligned_timestamps(series)
    warmup = config.sma_slow + 1
    prior_equity = config.starting_cash

    for ts in stamps:
        prices = {}
        history: dict[str, list[Bar]] = {}
        fresh: set[str] = set()
        for symbol, bars in series.items():
            available = bars_until(bars, ts)
            if available:
                history[symbol] = available
                prices[symbol] = available[-1].close
            if bar_on(bars, ts) is not None:
                fresh.add(symbol)
        if not prices:
            continue

        _maybe_roll_day(state, ts, prior_equity)

        if any(len(bars) >= warmup for bars in history.values()):
            _manage_exits(state, broker, ts, series, prices)
            snap = broker.snapshot(ts, prices)
            state.snapshots.pop()
            _check_daily_loss(state, broker, ts, prices, snap.equity)

            if not state.halted:
                setups = []
                for symbol, bars in history.items():
                    if symbol not in fresh:
                        continue
                    setups.append(
                        evaluate_symbol(
                            symbol,
                            bars,
                            snap.equity,
                            state.cash,
                            config,
                            already_held=symbol in state.positions,
                        )
                    )
                ranked = rank_setups(setups)
                state.setups = ranked
                for setup in ranked:
                    if setup.action != "BUY" or setup.symbol not in history:
                        continue
                    if setup.symbol in state.positions:
                        continue
                    equity_now = broker.snapshot(ts, prices).equity
                    state.snapshots.pop()
                    entry, stop, target, qty, _risk = plan_long(
                        history[setup.symbol],
                        equity_now,
                        state.cash,
                        config,
                    )
                    if qty <= 0:
                        continue
                    broker.buy(
                        setup.symbol,
                        qty,
                        entry,
                        ts,
                        stop,
                        target,
                        setup.reason,
                    )

        snap = broker.snapshot(ts, prices)
        prior_equity = snap.equity

    if state.positions:
        last_ts = stamps[-1]
        last_prices = {
            symbol: bars_until(bars, last_ts)[-1].close
            for symbol, bars in series.items()
            if bars_until(bars, last_ts)
        }
        broker.flatten_all(last_ts, last_prices, "end of backtest")
        broker.snapshot(last_ts, last_prices)

    state.setups = rank_setups(
        [
            evaluate_symbol(
                symbol,
                bars,
                state.snapshots[-1].equity if state.snapshots else state.cash,
                state.cash,
                config,
                already_held=symbol in state.positions,
            )
            for symbol, bars in series.items()
        ]
    )
    state.finished_at = datetime.now(timezone.utc)
    return SessionResult(state=state, summary=summarize_trades(state.closed_trades))


def scan_from_series(series: dict[str, list[Bar]], config: SessionConfig | None = None) -> list[Setup]:
    config = config or SessionConfig()
    setups = [
        evaluate_symbol(symbol, bars, config.starting_cash, config.starting_cash, config)
        for symbol, bars in series.items()
        if symbol in WATCHLIST
    ]
    return rank_setups(setups)
