from __future__ import annotations

from daytrader.models import Bar


def sma(values: list[float], window: int) -> float | None:
    if window <= 0:
        raise ValueError("window must be positive")
    if len(values) < window:
        return None
    sample = values[-window:]
    return sum(sample) / window


def sma_series(values: list[float], window: int) -> list[float | None]:
    out: list[float | None] = []
    running = 0.0
    for i, value in enumerate(values):
        running += value
        if i >= window:
            running -= values[i - window]
        if i + 1 < window:
            out.append(None)
        else:
            out.append(running / window)
    return out


def true_range(bar: Bar, prev_close: float | None) -> float:
    high_low = bar.high - bar.low
    if prev_close is None:
        return high_low
    return max(high_low, abs(bar.high - prev_close), abs(bar.low - prev_close))


def atr(bars: list[Bar], window: int = 14) -> float | None:
    if len(bars) < window + 1:
        return None
    ranges: list[float] = []
    for i in range(1, len(bars)):
        ranges.append(true_range(bars[i], bars[i - 1].close))
    return sma(ranges, window)


def crossover_up(fast_prev: float | None, slow_prev: float | None, fast: float | None, slow: float | None) -> bool:
    if None in (fast_prev, slow_prev, fast, slow):
        return False
    return fast_prev <= slow_prev and fast > slow


def crossover_down(fast_prev: float | None, slow_prev: float | None, fast: float | None, slow: float | None) -> bool:
    if None in (fast_prev, slow_prev, fast, slow):
        return False
    return fast_prev >= slow_prev and fast < slow
