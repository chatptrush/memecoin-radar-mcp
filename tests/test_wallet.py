import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from daytrader.wallet import (
    SOL_BUDGET_CAP,
    WalletError,
    format_wallet,
    load_wallet_env,
    solana_wallet_status,
    stock_broker_status,
    submit_live_order,
    wallet_snapshot,
)


ADDRESS = "Avze9LSYJ55KfuQ5Ht13vcrcJvE6JxuMgxvVfzfew9RY"


class WalletTests(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmpdir = tempfile.TemporaryDirectory()
        os.chdir(self._tmpdir.name)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmpdir.cleanup()

    def test_missing_credentials_stay_unconfigured(self):
        with patch.dict(os.environ, {}, clear=True):
            snapshot = wallet_snapshot(fetch=False)
        self.assertFalse(snapshot["orders_enabled"])
        self.assertFalse(snapshot["stocks"]["configured"])
        self.assertFalse(snapshot["solana"]["configured"])
        self.assertEqual(snapshot["solana"]["budget_cap_sol"], SOL_BUDGET_CAP)

    def test_secrets_are_not_printed(self):
        env = {
            "APCA_API_KEY_ID": "key-secret-value",
            "APCA_API_SECRET_KEY": "alpaca-secret-value",
            "SOLANA_WALLET_ADDRESS": ADDRESS,
            "SOLANA_PRIVATE_KEY": "private-secret-value",
        }
        with patch.dict(os.environ, env, clear=True):
            text = format_wallet(wallet_snapshot(fetch=False))
            payload = json.dumps(wallet_snapshot(fetch=False))
        for secret in env.values():
            if secret == ADDRESS:
                continue
            self.assertNotIn(secret, text)
            self.assertNotIn(secret, payload)
        self.assertIn(ADDRESS, text)

    def test_rejects_private_key_in_address_slot(self):
        with patch.dict(os.environ, {"SOLANA_WALLET_ADDRESS": "x" * 88}, clear=True):
            status = solana_wallet_status(fetch=False)
        self.assertFalse(status["configured"])
        self.assertIsNone(status["address"])
        self.assertIn("public Solana address", status["error"])

    def test_solana_balance_respects_budget_cap(self):
        def getter(url, headers, body):
            self.assertIn("getBalance", body.decode("utf-8"))
            return {"result": {"value": 12_500_000_000}}

        with patch.dict(os.environ, {"SOLANA_WALLET_ADDRESS": ADDRESS}, clear=True):
            status = solana_wallet_status(fetch=True, getter=getter)
        self.assertAlmostEqual(status["balance_sol"], 12.5)
        self.assertAlmostEqual(status["spendable_sol"], 8.0)

    def test_stock_account_reads_balances(self):
        def getter(url, headers, body):
            self.assertTrue(url.endswith("/v2/account"))
            self.assertEqual(headers["APCA-API-KEY-ID"], "paper-key")
            return {"cash": "1000.50", "equity": "1100.25", "buying_power": "2000", "status": "ACTIVE"}

        env = {"APCA_API_KEY_ID": "paper-key", "APCA_API_SECRET_KEY": "paper-secret"}
        with patch.dict(os.environ, env, clear=True):
            status = stock_broker_status(fetch=True, getter=getter)
        self.assertTrue(status["configured"])
        self.assertTrue(status["paper_endpoint"])
        self.assertFalse(status["orders_enabled"])
        self.assertAlmostEqual(status["cash"], 1000.50)
        self.assertAlmostEqual(status["equity"], 1100.25)

    def test_live_orders_are_disabled(self):
        with self.assertRaises(WalletError):
            submit_live_order("AAPL", 1)

    def test_bad_broker_payload_does_not_abort_wallet(self):
        def getter(url, headers, body):
            if url.endswith("/v2/account"):
                return ["not", "an", "account"]
            return {"result": {"value": 1_000_000_000}}

        env = {
            "APCA_API_KEY_ID": "paper-key",
            "APCA_API_SECRET_KEY": "paper-secret",
            "SOLANA_WALLET_ADDRESS": ADDRESS,
        }
        with patch.dict(os.environ, env, clear=True):
            snapshot = wallet_snapshot(fetch=True, getter=getter)
        self.assertEqual(snapshot["stocks"]["account_status"], "unreachable")
        self.assertEqual(snapshot["stocks"]["error"], "Broker account response was invalid")
        self.assertAlmostEqual(snapshot["solana"]["balance_sol"], 1.0)

    def test_non_numeric_broker_balance_is_reported(self):
        def getter(url, headers, body):
            return {"cash": "nope", "equity": "1100", "buying_power": "2000", "status": "ACTIVE"}

        env = {"APCA_API_KEY_ID": "paper-key", "APCA_API_SECRET_KEY": "paper-secret"}
        with patch.dict(os.environ, env, clear=True):
            status = stock_broker_status(fetch=True, getter=getter)
        self.assertEqual(status["account_status"], "unreachable")
        self.assertEqual(status["error"], "Broker account response was invalid")
        self.assertIsNone(status["cash"])

    def test_rpc_credentials_are_not_printed(self):
        secret_rpc = "https://rpc.example/v1?api-key=super-secret-rpc-key"

        def getter(url, headers, body):
            raise WalletError(f"Could not reach {secret_rpc}")

        env = {
            "SOLANA_WALLET_ADDRESS": ADDRESS,
            "SOLANA_RPC_URL": secret_rpc,
        }
        with patch.dict(os.environ, env, clear=True):
            status = solana_wallet_status(fetch=True, getter=getter)
            snapshot = wallet_snapshot(fetch=True, getter=getter)
            text = format_wallet(snapshot)
            payload = json.dumps(snapshot)
        self.assertEqual(status["rpc"], "https://rpc.example/v1")
        self.assertNotIn("super-secret-rpc-key", status["rpc"])
        self.assertNotIn("super-secret-rpc-key", status.get("error") or "")
        self.assertNotIn("super-secret-rpc-key", text)
        self.assertNotIn("super-secret-rpc-key", payload)

    def test_loads_public_address_from_dotenv(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text(f"SOLANA_WALLET_ADDRESS={ADDRESS}\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                load_wallet_env(env_path)
                status = solana_wallet_status(fetch=False)
        self.assertTrue(status["configured"])
        self.assertEqual(status["address"], ADDRESS)


if __name__ == "__main__":
    unittest.main()
