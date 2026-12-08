"""Live Atlantic Testnet adapter — PLUG-IN POINT, not yet live.

The challenge's Quickstart, the 8-field PaymentContext definition,
the willPay ABI and the assigned A/B/C accounts are gated behind
registration, which has NOT been done yet. This module therefore
does NOT invent any of them. It:

* reads configuration from environment variables only
  (PHAROS_RPC_URL, SPONSOR_ADDRESS, PHAROS_EXPLORER_URL,
  PHAROS_WILLPAY_ABI_PATH, ACCOUNT_A/B/C_ADDRESS),
* performs stdlib-only JSON-RPC reads (urllib, no dependencies),
* refuses to run live until the willPay ABI file is present, and
* raises a clear LiveNotReadyError naming exactly what is missing.

Once registration hands over the Quickstart, the only change needed
is: drop the real willPay ABI JSON into the path named by
PHAROS_WILLPAY_ABI_PATH (and, if the sponsor exposes a quota view
function, name it in PHAROS_QUOTA_FUNCTION). No guard, mock or
verify logic changes.

Known public values (from the field-check report, 8 Dec 2026):
* Atlantic Testnet chain ID 688689
* Public RPC https://atlantic.dplabs-internal.com
* Explorer https://atlantic.pharosscan.xyz
* Rate limit 500 requests / 5 min, max 64 pending txs per address
"""

from __future__ import annotations

import json
import os
import urllib.request

DEFAULT_RPC_URL = "https://atlantic.dplabs-internal.com"
DEFAULT_EXPLORER_URL = "https://atlantic.pharosscan.xyz"
ATLANTIC_CHAIN_ID = 688689

# Environment variables (placeholders only — never real values in repo).
ENV_VARS = {
    "PHAROS_RPC_URL": "Atlantic RPC endpoint (default: public Atlantic RPC)",
    "SPONSOR_ADDRESS": "Sponsor contract address to probe (e.g. the assigned TargetedSponsor)",
    "PHAROS_EXPLORER_URL": "Block explorer base URL",
    "PHAROS_WILLPAY_ABI_PATH": "Path to the willPay/PaymentContext ABI JSON from the Quickstart",
    "PHAROS_QUOTA_FUNCTION": "Name of the sponsor quota view function, if one exists",
    "ACCOUNT_A_ADDRESS": "Assigned account A address (from registration)",
    "ACCOUNT_B_ADDRESS": "Assigned account B address (from registration)",
    "ACCOUNT_C_ADDRESS": "Assigned account C address (from registration)",
}


class LiveNotReadyError(RuntimeError):
    """Raised when live mode is requested but the gated spec is missing."""


def live_config_from_env() -> dict:
    """Collect live configuration from the environment. No secrets are
    printed or stored; private keys are never read."""
    return {
        "rpc_url": os.environ.get("PHAROS_RPC_URL", DEFAULT_RPC_URL),
        "sponsor_address": os.environ.get("SPONSOR_ADDRESS", ""),
        "explorer_url": os.environ.get("PHAROS_EXPLORER_URL", DEFAULT_EXPLORER_URL),
        "willpay_abi_path": os.environ.get("PHAROS_WILLPAY_ABI_PATH", ""),
        "quota_function": os.environ.get("PHAROS_QUOTA_FUNCTION", ""),
        "accounts": {
            "A": os.environ.get("ACCOUNT_A_ADDRESS", ""),
            "B": os.environ.get("ACCOUNT_B_ADDRESS", ""),
            "C": os.environ.get("ACCOUNT_C_ADDRESS", ""),
        },
    }


def load_willpay_abi(config: dict) -> list:
    """Load the willPay ABI from the path in the environment.

    Raises LiveNotReadyError until the Quickstart ABI is supplied.
    The ABI is NEVER invented here.
    """
    path = config.get("willpay_abi_path", "")
    if not path:
        raise LiveNotReadyError(
            "Live mode is not ready: PHAROS_WILLPAY_ABI_PATH is not set. "
            "The 8-field PaymentContext / willPay ABI is gated behind "
            "registration (Quickstart). Register for the challenge, save "
            "the ABI JSON the Quickstart provides, and set "
            "PHAROS_WILLPAY_ABI_PATH to its path. No ABI is invented here."
        )
    try:
        with open(path, "r", encoding="utf-8") as fh:
            abi = json.load(fh)
    except FileNotFoundError:
        raise LiveNotReadyError(
            f"Live mode is not ready: willPay ABI file not found at {path!r}. "
            "Check PHAROS_WILLPAY_ABI_PATH."
        )
    except json.JSONDecodeError as exc:
        raise LiveNotReadyError(
            f"Live mode is not ready: willPay ABI file at {path!r} is not "
            f"valid JSON: {exc}"
        )
    if not isinstance(abi, list) or not abi:
        raise LiveNotReadyError(
            f"Live mode is not ready: willPay ABI file at {path!r} is empty "
            "or not a JSON array of ABI entries."
        )
    return abi


def check_live_ready(config: dict) -> list:
    """Return the list of missing live prerequisites (empty = ready)."""
    missing = []
    if not config.get("sponsor_address"):
        missing.append("SPONSOR_ADDRESS is not set (assigned TargetedSponsor address)")
    if not config.get("willpay_abi_path"):
        missing.append("PHAROS_WILLPAY_ABI_PATH is not set (willPay ABI from the Quickstart)")
    if not any(config["accounts"].values()):
        missing.append("No assigned account addresses set (ACCOUNT_A/B/C_ADDRESS)")
    return missing


def rpc_call(rpc_url: str, method: str, params: list, timeout: int = 30) -> dict:
    """One stdlib-only JSON-RPC call. Used for read-only checks
    (e.g. eth_chainId, eth_getBalance) once live mode is ready."""
    payload = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    ).encode("utf-8")
    req = urllib.request.Request(
        rpc_url, data=payload, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def check_chain(rpc_url: str) -> int:
    """Verify the RPC endpoint is Atlantic (chain 688689)."""
    result = rpc_call(rpc_url, "eth_chainId", [])
    raw = result.get("result", "0x0")
    return int(raw, 16)
