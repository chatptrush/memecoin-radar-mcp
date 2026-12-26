from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


Side = Literal["buy", "sell"]
SetupAction = Literal["BUY", "WAIT", "NO TRADE"]

WATCHLIST = (
    "AAPL",
    "NVDA",
    "TSLA",
    "MSFT",
    "SPY",
    "QQQ",
    "AVGO",
    "META",
    "PANW",
    "AMZN",
    "AMD",
    "CRWD",
)


@dataclass(frozen=True)
class Bar:
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True)
class Quote:
    symbol: str
    price: float
    ts: datetime | None = None
    name: str = ""


@dataclass
class Setup:
    symbol: str
    action: SetupAction
    reason: str
    last_price: float
    sma20: float | None
    sma50: float | None
    trend_strength: float
    catalyst_risk: float
    rank_score: float
    entry: float | None = None
    stop: float | None = None
    target: float | None = None
    qty: float | None = None
    risk_dollars: float | None = None
    as_of: datetime | None = None


@dataclass
class Fill:
    ts: datetime
    symbol: str
    side: Side
    qty: float
    price: float
    fee: float
    notional: float
    reason: str = ""


@dataclass
class Position:
    symbol: str
    qty: float
    avg_price: float
    entry_fee: float
    opened_at: datetime
    stop: float
    target: float
    high_water: float


@dataclass
class ClosedTrade:
    symbol: str
    qty: float
    entry_price: float
    exit_price: float
    entry_fee: float
    exit_fee: float
    opened_at: datetime
    closed_at: datetime
    reason: str
    pnl: float
    stop: float
    target: float


@dataclass
class AccountSnapshot:
    ts: datetime
    cash: float
    equity: float
    flatten_equity: float
    realized_pnl: float
    unrealized_pnl: float
    fees_paid: float
    net_profit: float
    flatten_profit: float
    open_positions: int
    day_pnl: float


@dataclass
class SessionConfig:
    starting_cash: float = 10_000.0
    fee_rate: float = 0.0
    slippage_rate: float = 0.0005
    risk_fraction: float = 0.01
    max_position_fraction: float = 0.10
    reward_multiple: float = 2.0
    daily_loss_cap: float = 0.03
    sma_fast: int = 20
    sma_slow: int = 50
    swing_lookback: int = 10
    allow_fractional: bool = True


@dataclass
class SessionState:
    config: SessionConfig
    cash: float
    starting_cash: float
    positions: dict[str, Position] = field(default_factory=dict)
    fills: list[Fill] = field(default_factory=list)
    closed_trades: list[ClosedTrade] = field(default_factory=list)
    snapshots: list[AccountSnapshot] = field(default_factory=list)
    setups: list[Setup] = field(default_factory=list)
    realized_pnl: float = 0.0
    fees_paid: float = 0.0
    halted: bool = False
    halt_reason: str = ""
    mode: str = "backtest"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    day_start_equity: float = 0.0
    current_day: str = ""
    notes: list[str] = field(default_factory=list)
    data_source: str = "yahoo"
