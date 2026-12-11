"""Live Atlantic Testnet adapter (configuration + read-only RPC).

Live verify is implemented end-to-end in ``live_tx.py`` (stdlib-only
0x53 signing/broadcasting). This module:

* loads local, git-ignored env files in-process (``.env`` then
  ``cohort_90.env``; the shell environment always wins),
* collects configuration naming secrets by variable name only,
* performs stdlib-only JSON-RPC reads (urllib, no dependencies),
* refuses live verify until an explicit RPC URL and the A/B/C keys
  are present, with a LiveNotReadyError naming exactly what is
  missing — never a value.

Known public values (Atlantic):
* chain ID 688689
* public RPC https://atlantic.dplabs-internal.com
* explorer https://atlantic.pharosscan.xyz
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request

DEFAULT_RPC_URL = "https://atlantic.dplabs-internal.com"
DEFAULT_EXPLORER_URL = "https://atlantic.pharosscan.xyz"
ATLANTIC_CHAIN_ID = 688689

# Verified public challenge contracts (not secrets).
DEFAULT_CHALLENGE_SPONSOR = "0xfa219F1493D5ee63cEbC266327E40F0A299D431B"
DEFAULT_REFERENCE_APP = "0x8C8bd92385A2945b1C9Dc3e6E33b4b24E09c0983"

ENV_FILES = (".env", "cohort_90.env")


def load_local_env(repo_root: str | None = None) -> None:
    """Load local env files in-process; shell values take precedence.

    Only key names are ever touched by this module. Values loaded here
    are not returned, printed or written; ``live_tx`` reads the
    private keys it needs straight from the process environment.
    """
    root = repo_root or os.path.dirname(os.path.abspath(__file__))
    for name in ENV_FILES:
        path = os.path.join(root, name)
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if (value.startswith('"') and value.endswith('"')) or (
                    value.startswith("'") and value.endswith("'")
                ):
                    value = value[1:-1]
                os.environ.setdefault(key, value)


def _key_present(slot: str) -> bool:
    raw = (os.environ.get(f"PRIVATE_KEY_{slot}") or "").strip()
    return bool(re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", raw))

class LiveNotReadyError(RuntimeError):
    """Raised when live mode is requested but required config is missing."""


def live_config_from_env() -> dict:
    """Collect live configuration. No secret value is returned."""
    load_local_env()
    rpc_url = (os.environ.get("PHAROS_RPC_URL") or "").strip()
    host = ""
    if rpc_url:
        host = urllib.parse.urlsplit(rpc_url).hostname or ""
    return {
        "rpc_url": rpc_url or DEFAULT_RPC_URL,
        "rpc_explicit": bool(rpc_url),
        "rpc_host": host,
        "challenge_sponsor": (
            os.environ.get("PHAROS_CHALLENGE_SPONSOR") or DEFAULT_CHALLENGE_SPONSOR
        ).strip(),
        "reference_app": (
            os.environ.get("PHAROS_REFERENCE_APP") or DEFAULT_REFERENCE_APP
        ).strip(),
        "explorer_url": os.environ.get("PHAROS_EXPLORER_URL", DEFAULT_EXPLORER_URL),
        "account_addresses": {
            "A": os.environ.get("ACCOUNT_A_ADDRESS", ""),
            "B": os.environ.get("ACCOUNT_B_ADDRESS", ""),
            "C": os.environ.get("ACCOUNT_C_ADDRESS", ""),
        },
        "keys_present": {slot: _key_present(slot) for slot in ("A", "B", "C")},
    }


def check_live_ready(config: dict) -> list:
    """Return the list of missing live prerequisites (empty = ready).

    Live verify writes transactions, so it refuses the public default
    RPC: PHAROS_RPC_URL must be set explicitly (shell or local .env).
    """
    missing = []
    if not config.get("rpc_explicit"):
        missing.append(
            "PHAROS_RPC_URL is not set (live verify does not use the public default)"
        )
    for slot in ("A", "B", "C"):
        if not config.get("keys_present", {}).get(slot):
            missing.append(f"PRIVATE_KEY_{slot} is missing or not 32-byte hex")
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
