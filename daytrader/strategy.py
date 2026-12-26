from __future__ import annotations

from daytrader.indicators import atr, crossover_down, crossover_up, sma_series
from daytrader.market import gap_pct, range_pct, safe_div
from daytrader.models import Bar, SessionConfig, Setup


def _swing_low(bars: list[Bar], lookback: int) -> float:
    window = bars[-lookback:] if len(bars) >= lookback else bars
    return min(bar.low for bar in window)


def plan_long(bars: list[Bar], equity: float, cash: float, config: SessionConfig) -> tuple[float, float, float, float, float]:
    entry = bars[-1].close
    swing = _swing_low(bars, config.swing_lookback)
    atr_value = atr(bars) or (entry * 0.02)
    stop = min(swing, entry - atr_value)
    if stop >= entry:
        stop = entry * 0.98
    risk_per_share = entry - stop
    risk_dollars = equity * config.risk_fraction
    qty = risk_dollars / risk_per_share
    max_qty = (equity * config.max_position_fraction) / entry
    cash_qty = cash / (entry * (1.0 + config.slippage_rate) * (1.0 + config.fee_rate))
    qty = min(qty, max_qty, cash_qty)
    if not config.allow_fractional:
        qty = float(int(qty))
    qty = max(qty, 0.0)
    target = entry + config.reward_multiple * risk_per_share
    return entry, stop, target, qty, min(risk_dollars, qty * risk_per_share)


def evaluate_symbol(
    symbol: str,
    bars: list[Bar],
    equity: float,
    cash: float,
    config: SessionConfig,
    already_held: bool = False,
) -> Setup:
    closes = [bar.close for bar in bars]
    fast = sma_series(closes, config.sma_fast)
    slow = sma_series(closes, config.sma_slow)
    last = bars[-1]
    sma20 = fast[-1]
    sma50 = slow[-1]
    trend_strength = 0.0
    if sma20 is not None and sma50 not in (None, 0):
        trend_strength = (sma20 - sma50) / sma50
    catalyst_risk = gap_pct(bars) + range_pct(last)
    rank_score = trend_strength - catalyst_risk

    if sma20 is None or sma50 is None or len(bars) < config.sma_slow + 1:
        return Setup(
            symbol=symbol,
            action="NO TRADE",
            reason="Need 50 bars before the 20/50 averages are valid.",
            last_price=last.close,
            sma20=sma20,
            sma50=sma50,
            trend_strength=trend_strength,
            catalyst_risk=catalyst_risk,
            rank_score=rank_score,
            as_of=last.ts,
        )

    crossed_up = crossover_up(fast[-2], slow[-2], fast[-1], slow[-1])
    crossed_down = crossover_down(fast[-2], slow[-2], fast[-1], slow[-1])

    if already_held:
        action = "WAIT"
        reason = "Already in a paper position."
        if crossed_down:
            reason = "Bearish 20/50 crossover while long; exit on the next check."
        return Setup(
            symbol=symbol,
            action=action,
            reason=reason,
            last_price=last.close,
            sma20=sma20,
            sma50=sma50,
            trend_strength=trend_strength,
            catalyst_risk=catalyst_risk,
            rank_score=rank_score,
            as_of=last.ts,
        )

    if crossed_down or sma20 < sma50:
        return Setup(
            symbol=symbol,
            action="NO TRADE",
            reason="20-day average is below the 50-day average, or a bearish cross just printed.",
            last_price=last.close,
            sma20=sma20,
            sma50=sma50,
            trend_strength=trend_strength,
            catalyst_risk=catalyst_risk,
            rank_score=rank_score,
            as_of=last.ts,
        )

    if not crossed_up:
        return Setup(
            symbol=symbol,
            action="WAIT",
            reason="No fresh bullish 20/50 crossover on this bar.",
            last_price=last.close,
            sma20=sma20,
            sma50=sma50,
            trend_strength=trend_strength,
            catalyst_risk=catalyst_risk,
            rank_score=rank_score,
            as_of=last.ts,
        )

    entry, stop, target, qty, risk_dollars = plan_long(bars, equity, cash, config)
    if qty <= 0:
        return Setup(
            symbol=symbol,
            action="NO TRADE",
            reason="Risk or cash limits leave no size for this setup.",
            last_price=last.close,
            sma20=sma20,
            sma50=sma50,
            trend_strength=trend_strength,
            catalyst_risk=catalyst_risk,
            rank_score=rank_score,
            as_of=last.ts,
        )

    return Setup(
        symbol=symbol,
        action="BUY",
        reason="Fresh bullish 20/50 moving-average crossover.",
        last_price=last.close,
        sma20=sma20,
        sma50=sma50,
        trend_strength=trend_strength,
        catalyst_risk=catalyst_risk,
        rank_score=rank_score,
        entry=entry,
        stop=stop,
        target=target,
        qty=qty,
        risk_dollars=risk_dollars,
        as_of=last.ts,
    )


def rank_setups(setups: list[Setup]) -> list[Setup]:
    buys = [setup for setup in setups if setup.action == "BUY"]
    rest = [setup for setup in setups if setup.action != "BUY"]
    buys.sort(key=lambda setup: setup.rank_score, reverse=True)
    rest.sort(key=lambda setup: (setup.action != "WAIT", -setup.rank_score))
    return buys + rest


def bearish_cross(bars: list[Bar], config: SessionConfig) -> bool:
    closes = [bar.close for bar in bars]
    fast = sma_series(closes, config.sma_fast)
    slow = sma_series(closes, config.sma_slow)
    if len(fast) < 2:
        return False
    return crossover_down(fast[-2], slow[-2], fast[-1], slow[-1])


def reward_risk(entry: float, stop: float, target: float) -> float:
    risk = entry - stop
    return safe_div(target - entry, risk)
