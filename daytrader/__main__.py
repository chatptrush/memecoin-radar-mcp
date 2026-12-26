from __future__ import annotations

import argparse
import json
import sys

from daytrader.dashboard import serve_dashboard
from daytrader.engine import run_backtest, scan_watchlist
from daytrader.models import SessionConfig
from daytrader.report import format_session, format_setups
from daytrader.wallet import format_wallet, load_wallet_env, wallet_snapshot


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Paper day-trading bot for the 12-stock watchlist. Calculates net profit from every fill."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(target: argparse.ArgumentParser) -> None:
        target.add_argument("--cash", type=float, default=10_000.0, help="Starting paper cash")
        target.add_argument("--interval", default="1d", choices=["1d", "5m", "15m", "1h"])
        target.add_argument("--range", dest="range_", default=None, help="Yahoo range; defaults from the interval")
        target.add_argument("--sample", action="store_true", help="Use deterministic sample bars")
        target.add_argument("--seed", type=int, default=7)
        target.add_argument("--json", action="store_true", help="Print JSON instead of a table")

    scan = sub.add_parser("scan", help="Scan the watchlist and print ranked MA 20/50 setups")
    add_common(scan)

    backtest = sub.add_parser("backtest", help="Paper-trade historical bars and print net profit")
    add_common(backtest)

    dash = sub.add_parser("dashboard", help="Open the local paper-trading dashboard")
    dash.add_argument("--host", default="127.0.0.1")
    dash.add_argument("--port", type=int, default=8765)
    dash.add_argument("--sample", action="store_true")

    wallet = sub.add_parser("wallet", help="Show the read-only stock broker and Solana wallet")
    wallet.add_argument("--json", action="store_true", help="Print JSON instead of a table")
    wallet.add_argument("--offline", action="store_true", help="Skip broker and RPC balance checks")

    return parser


def _config(args: argparse.Namespace) -> SessionConfig:
    return SessionConfig(starting_cash=args.cash)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "dashboard":
        serve_dashboard(host=args.host, port=args.port, sample=args.sample)
        return 0

    if args.command == "wallet":
        load_wallet_env()
        snapshot = wallet_snapshot(fetch=not args.offline)
        if args.json:
            json.dump(snapshot, sys.stdout, indent=2, allow_nan=False)
            sys.stdout.write("\n")
        else:
            print(format_wallet(snapshot))
        return 0

    config = _config(args)
    if args.command == "scan":
        result = scan_watchlist(
            config=config,
            interval=args.interval,
            range_=args.range_,
            sample=args.sample,
            seed=args.seed,
        )
        if args.json:
            json.dump(result.to_dict(), sys.stdout, indent=2, allow_nan=False)
            sys.stdout.write("\n")
        else:
            print(format_setups(result))
        return 0

    result = run_backtest(
        config=config,
        interval=args.interval,
        range_=args.range_,
        sample=args.sample,
        seed=args.seed,
    )
    if args.json:
        json.dump(result.to_dict(), sys.stdout, indent=2, allow_nan=False)
        sys.stdout.write("\n")
    else:
        print(format_session(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
