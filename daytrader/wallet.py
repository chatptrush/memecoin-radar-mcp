from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv

SOL_BUDGET_CAP = 8.0
ALPACA_PAPER_URL = "https://paper-api.alpaca.markets"
DEFAULT_SOLANA_RPC = "https://api.mainnet-beta.solana.com"
USER_AGENT = "Mozilla/5.0 (compatible; paper-daytrader/0.1)"
SOLANA_ADDRESS_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")

FetchJson = Callable[[str, dict[str, str] | None, bytes | None], Any]


class WalletError(RuntimeError):
    """Raised when a wallet or broker request cannot be completed."""


def load_wallet_env(path: str | Path | None = None) -> None:
    env_path = Path(path) if path is not None else Path.cwd() / ".env"
    if env_path.is_file():
        load_dotenv(env_path, override=False)


def _env(*names: str) -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def _fetch_json(url: str, headers: dict[str, str] | None = None, body: bytes | None = None) -> Any:
    request = urllib.request.Request(
        url,
        data=body,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})},
        method="POST" if body is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise WalletError(f"HTTP {exc.code} from {url}") from exc
    except urllib.error.URLError as exc:
        raise WalletError(f"Could not reach {url}: {exc.reason}") from exc


def _public_solana_address(raw: str) -> str | None:
    if not raw:
        return None
    if SOLANA_ADDRESS_RE.fullmatch(raw):
        return raw
    return None


def stock_broker_status(fetch: bool = True, getter: FetchJson | None = None) -> dict[str, Any]:
    load_wallet_env()
    key = _env("APCA_API_KEY_ID", "ALPACA_API_KEY")
    secret = _env("APCA_API_SECRET_KEY", "ALPACA_API_SECRET")
    endpoint = _env("APCA_API_BASE_URL") or ALPACA_PAPER_URL
    configured = bool(key and secret)
    status: dict[str, Any] = {
        "broker": "alpaca",
        "configured": configured,
        "endpoint": endpoint.rstrip("/"),
        "paper_endpoint": "paper-api.alpaca.markets" in endpoint,
        "orders_enabled": False,
        "cash": None,
        "equity": None,
        "buying_power": None,
        "account_status": "missing credentials" if not configured else "configured",
        "error": None,
    }
    if not configured or not fetch:
        return status

    getter = getter or _fetch_json
    try:
        account = getter(
            f"{status['endpoint']}/v2/account",
            {
                "APCA-API-KEY-ID": key,
                "APCA-API-SECRET-KEY": secret,
            },
            None,
        )
    except WalletError as exc:
        status["account_status"] = "unreachable"
        status["error"] = str(exc)
        return status

    status["cash"] = _as_float(account.get("cash"))
    status["equity"] = _as_float(account.get("equity"))
    status["buying_power"] = _as_float(account.get("buying_power"))
    status["account_status"] = str(account.get("status") or "connected")
    return status


def solana_wallet_status(fetch: bool = True, getter: FetchJson | None = None) -> dict[str, Any]:
    load_wallet_env()
    raw_address = _env("SOLANA_WALLET_ADDRESS")
    address = _public_solana_address(raw_address)
    rpc = _env("SOLANA_RPC_URL") or DEFAULT_SOLANA_RPC
    status: dict[str, Any] = {
        "configured": address is not None,
        "address": address,
        "rpc": rpc,
        "signer_loaded": bool(_env("SOLANA_PRIVATE_KEY")),
        "orders_enabled": False,
        "balance_sol": None,
        "budget_cap_sol": SOL_BUDGET_CAP,
        "spendable_sol": None,
        "error": None,
    }
    if raw_address and address is None:
        status["error"] = "SOLANA_WALLET_ADDRESS is not a public Solana address"
        return status
    if address is None or not fetch:
        return status

    getter = getter or _fetch_json
    payload = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "getBalance", "params": [address]}
    ).encode("utf-8")
    try:
        response = getter(rpc, {"Content-Type": "application/json"}, payload)
        lamports = int(response["result"]["value"])
    except (WalletError, KeyError, TypeError, ValueError) as exc:
        status["error"] = str(exc) if isinstance(exc, WalletError) else "Solana balance response was invalid"
        return status

    balance = lamports / 1_000_000_000
    status["balance_sol"] = balance
    status["spendable_sol"] = min(balance, SOL_BUDGET_CAP)
    return status


def wallet_snapshot(fetch: bool = True, getter: FetchJson | None = None) -> dict[str, Any]:
    load_wallet_env()
    stocks = stock_broker_status(fetch=fetch, getter=getter)
    solana = solana_wallet_status(fetch=fetch, getter=getter)
    return {
        "orders_enabled": False,
        "stocks": stocks,
        "solana": solana,
        "notes": [
            "Broker and wallet checks are read-only.",
            "Live orders stay disabled until credentials are loaded and a separate go-ahead is given.",
            f"Solana spending is capped at {SOL_BUDGET_CAP:.0f} SOL.",
            "Private keys and API secrets are never printed.",
        ],
    }


def submit_live_order(*_args: Any, **_kwargs: Any) -> None:
    raise WalletError("Live orders are disabled. The broker wallet is read-only.")


def format_wallet(snapshot: dict[str, Any]) -> str:
    stocks = snapshot["stocks"]
    solana = snapshot["solana"]
    lines = [
        "# Broker wallet",
        "",
        "Live orders: disabled",
        "",
        "## Stocks",
        f"Broker: {stocks['broker']}",
        f"Configured: {'yes' if stocks['configured'] else 'no'}",
        f"Endpoint: {stocks['endpoint']}",
        f"Account: {stocks['account_status']}",
        f"Cash: {_money(stocks['cash'])}",
        f"Equity: {_money(stocks['equity'])}",
        f"Buying power: {_money(stocks['buying_power'])}",
    ]
    if stocks.get("error"):
        lines.append(f"Error: {stocks['error']}")
    lines.extend(
        [
            "",
            "## Solana",
            f"Configured: {'yes' if solana['configured'] else 'no'}",
            f"Address: {solana['address'] or '-'}",
            f"Signer loaded: {'yes' if solana['signer_loaded'] else 'no'}",
            f"Balance: {_sol(solana['balance_sol'])}",
            f"Budget cap: {solana['budget_cap_sol']:.0f} SOL",
            f"Spendable: {_sol(solana['spendable_sol'])}",
        ]
    )
    if solana.get("error"):
        lines.append(f"Error: {solana['error']}")
    lines.extend(["", "## Notes"])
    lines.extend(f"- {note}" for note in snapshot["notes"])
    return "\n".join(lines)


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def _money(value: float | None) -> str:
    if value is None:
        return "-"
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f}"


def _sol(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.6f} SOL"
