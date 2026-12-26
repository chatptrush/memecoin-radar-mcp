from __future__ import annotations

import json
import math
import random
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Iterable

from daytrader.models import WATCHLIST, Bar, Quote

YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
USER_AGENT = "Mozilla/5.0 (compatible; paper-daytrader/0.1)"


class MarketDataError(RuntimeError):
    pass


def _get_json(url: str, timeout: float = 20.0) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise MarketDataError(f"market data HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise MarketDataError(f"market data request failed: {exc.reason}") from exc


def fetch_bars(symbol: str, interval: str = "1d", range_: str = "6mo") -> list[Bar]:
    if symbol not in WATCHLIST:
        raise ValueError(f"{symbol} is not on the paper-trading watchlist")
    if interval not in {"1d", "5m", "15m", "1h"}:
        raise ValueError("interval must be one of: 1d, 5m, 15m, 1h")
    url = f"{YAHOO_CHART.format(symbol=symbol)}?interval={interval}&range={range_}"
    payload = _get_json(url)
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        raise MarketDataError(f"no chart data for {symbol}")
    block = result[0]
    timestamps = block.get("timestamp") or []
    quote = ((block.get("indicators") or {}).get("quote") or [{}])[0]
    bars: list[Bar] = []
    for i, ts in enumerate(timestamps):
        close = _num(quote.get("close"), i)
        open_ = _num(quote.get("open"), i)
        high = _num(quote.get("high"), i)
        low = _num(quote.get("low"), i)
        volume = _num(quote.get("volume"), i) or 0.0
        if None in (close, open_, high, low):
            continue
        bars.append(
            Bar(
                ts=datetime.fromtimestamp(ts, tz=timezone.utc),
                open=open_,
                high=high,
                low=low,
                close=close,
                volume=volume,
            )
        )
    if len(bars) < 51:
        raise MarketDataError(f"not enough bars for {symbol}: {len(bars)}")
    return bars


def fetch_watchlist_bars(
    interval: str = "1d",
    range_: str = "6mo",
    symbols: Iterable[str] = WATCHLIST,
) -> dict[str, list[Bar]]:
    out: dict[str, list[Bar]] = {}
    errors: list[str] = []
    for symbol in symbols:
        try:
            out[symbol] = fetch_bars(symbol, interval=interval, range_=range_)
        except (MarketDataError, ValueError) as exc:
            errors.append(f"{symbol}: {exc}")
    if not out:
        raise MarketDataError("failed to fetch any watchlist bars: " + "; ".join(errors))
    return out


def fetch_quote(symbol: str) -> Quote:
    bars = fetch_bars(symbol, interval="1d", range_="5d")
    last = bars[-1]
    return Quote(symbol=symbol, price=last.close, ts=last.ts, name=symbol)


def _num(values: list | None, index: int) -> float | None:
    if not values or index >= len(values):
        return None
    value = values[index]
    if value is None:
        return None
    return float(value)


def synthetic_bars(
    symbol: str,
    bars: int = 180,
    seed: int = 7,
    start_price: float = 100.0,
    start: datetime | None = None,
) -> list[Bar]:
    """Deterministic sample path used when live data is unavailable."""
    rng = random.Random(f"{seed}:{symbol}")
    start = start or datetime(2026, 6, 1, tzinfo=timezone.utc)
    price = start_price
    out: list[Bar] = []
    drift = 0.0008 if symbol in {"NVDA", "META", "AVGO", "QQQ"} else 0.0001
    for i in range(bars):
        shock = rng.gauss(drift, 0.015)
        # Occasional trend regime so 20/50 crossovers actually appear.
        if 60 <= i < 110:
            shock += 0.004
        if 130 <= i < 155:
            shock -= 0.005
        open_ = price
        close = max(1.0, price * (1.0 + shock))
        high = max(open_, close) * (1.0 + abs(rng.gauss(0, 0.004)))
        low = min(open_, close) * (1.0 - abs(rng.gauss(0, 0.004)))
        volume = 1_000_000 * (1.0 + abs(rng.gauss(0, 0.3)))
        out.append(
            Bar(
                ts=start + timedelta(days=i),
                open=open_,
                high=high,
                low=low,
                close=close,
                volume=volume,
            )
        )
        price = close
    return out


def synthetic_watchlist(seed: int = 7, bars: int = 180) -> dict[str, list[Bar]]:
    starts = {
        "AAPL": 220.0,
        "NVDA": 140.0,
        "TSLA": 250.0,
        "MSFT": 420.0,
        "SPY": 560.0,
        "QQQ": 490.0,
        "AVGO": 180.0,
        "META": 520.0,
        "PANW": 190.0,
        "AMZN": 200.0,
        "AMD": 160.0,
        "CRWD": 340.0,
    }
    return {
        symbol: synthetic_bars(symbol, bars=bars, seed=seed, start_price=starts[symbol])
        for symbol in WATCHLIST
    }


def last_price(bars: list[Bar]) -> float:
    if not bars:
        raise ValueError("bars must not be empty")
    return bars[-1].close


def aligned_timestamps(series: dict[str, list[Bar]]) -> list[datetime]:
    stamps: set[datetime] = set()
    for bars in series.values():
        stamps.update(bar.ts for bar in bars)
    return sorted(stamps)


def bar_on(bars: list[Bar], ts: datetime) -> Bar | None:
    for bar in bars:
        if bar.ts == ts:
            return bar
    return None


def bars_until(bars: list[Bar], ts: datetime) -> list[Bar]:
    return [bar for bar in bars if bar.ts <= ts]


def gap_pct(bars: list[Bar]) -> float:
    if len(bars) < 2:
        return 0.0
    prev = bars[-2].close
    if prev <= 0:
        return 0.0
    return abs(bars[-1].open - prev) / prev


def range_pct(bar: Bar) -> float:
    if bar.close <= 0:
        return 0.0
    return (bar.high - bar.low) / bar.close


def safe_div(numer: float, denom: float) -> float:
    if denom == 0 or math.isclose(denom, 0.0):
        return 0.0
    return numer / denom
