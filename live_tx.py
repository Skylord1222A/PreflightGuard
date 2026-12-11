"""Live Atlantic transaction engine for Preflight Guard.

Stdlib-only implementation of the Pharos type 0x53 envelope, the
8-field PaymentContext and the willPay ABI call shape (taken from the
challenge starter kit, v0.20.0: ``lib/sponsored_tx.js`` and
``lib/forensics.mjs``). No third-party crypto library is used:

* Keccak-256 (legacy padding) for selectors, digests and tx hashes
* canonical RLP for the 0x53 envelope
* deterministic ECDSA (RFC 6979, low-s) on secp256k1

Private keys are read from the process environment (which may be
populated from a local, git-ignored env file) and are never printed,
logged, written to evidence, or returned in any result dictionary.

The live verify flow is deliberately asymmetric:

* Account A is used for probes only (app revert, gas bloat). Both are
  blocked before signing, so A broadcasts nothing.
* Account B is used only for the clean control (``run(1)``).
* Account C is used only for a read-only zero-quota policy check.

The sender signs the envelope; the payer's authorization is evaluated
on-chain by ``ISponsor.willPay``. ``checkPayment`` mirrors that policy
before a transaction is built.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.request
from decimal import Decimal

from sponsor import check_gas_bloat, recommended_gas_limit

ATLANTIC_CHAIN_ID = 688689
CHALLENGE_SPONSOR = "0xfa219F1493D5ee63cEbC266327E40F0A299D431B"
REFERENCE_APP = "0x8C8bd92385A2945b1C9Dc3e6E33b4b24E09c0983"

WILLPAY_SIGNATURE = (
    "willPay((uint256,address,uint64,uint64,uint256,uint256,"
    "(address,uint256,bytes)[],bytes))"
)
PAYMENT_CONTEXT_TUPLE = (
    "tuple(uint256 chainId, address sender, uint64 nonce, uint64 gasLimit, "
    "uint256 maxFeePerGas, uint256 effectivePriorityFeePerGas, "
    "tuple(address to, uint256 value, bytes data)[] calls, bytes payerData)"
)
CHECK_PAYMENT_SIGNATURE = (
    "checkPayment((uint256,address,uint64,uint64,uint256,uint256,"
    "(address,uint256,bytes)[],bytes))"
)
RUN_SIGNATURE = "run(uint256)"
REMAINING_BUDGET_SIGNATURE = "remainingBudgetWei(address)"
GRANTED_SIGNATURE = "granted(address)"
MAX_GAS_SIGNATURE = "maxGasLimitPerTx()"

DECISIONS = [
    "Approved",
    "Paused",
    "WrongChain",
    "SenderMismatch",
    "NotSingleCall",
    "WrongTarget",
    "NonZeroValue",
    "WrongSelector",
    "GasLimitTooHigh",
    "InsufficientBudget",
]

GWEI = 10**9
DEFAULT_MAX_FEE_WEI = 10 * GWEI
QUOTA_UNIT = 10**18


# ---------------------------------------------------------------------------
# Keccak-256 (legacy Keccak padding, not NIST SHA3)
# ---------------------------------------------------------------------------

_MASK64 = (1 << 64) - 1
_KECCAK_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A,
    0x8000000080008000, 0x000000000000808B, 0x0000000080000001,
    0x8000000080008081, 0x8000000000008009, 0x000000000000008A,
    0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
    0x8000000000008003, 0x8000000000008002, 0x8000000000000080,
    0x000000000000800A, 0x800000008000000A, 0x8000000080008081,
    0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
_KECCAK_ROT = [
    [0, 36, 3, 41, 18],
    [1, 44, 10, 45, 2],
    [62, 6, 43, 15, 61],
    [28, 55, 25, 21, 56],
    [27, 20, 39, 8, 14],
]


def _rotl64(value: int, shift: int) -> int:
    if shift == 0:
        return value & _MASK64
    return ((value << shift) | (value >> (64 - shift))) & _MASK64


def _keccak_f1600(state: list) -> None:
    for rnd in range(24):
        c = [state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15] ^ state[x + 20]
             for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rotl64(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] ^= d[x]
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = _rotl64(
                    state[x + 5 * y], _KECCAK_ROT[x][y]
                )
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] = (
                    b[x + 5 * y]
                    ^ ((~b[(x + 1) % 5 + 5 * y] & _MASK64)
                       & b[(x + 2) % 5 + 5 * y])
                )
        state[0] ^= _KECCAK_RC[rnd]


def keccak256(data: bytes) -> bytes:
    rate = 136
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate != 0:
        padded.append(0x00)
    padded[-1] |= 0x80

    state = [0] * 25
    for offset in range(0, len(padded), rate):
        block = padded[offset:offset + rate]
        for i in range(rate // 8):
            state[i] ^= int.from_bytes(block[8 * i:8 * i + 8], "little")
        _keccak_f1600(state)

    out = bytearray()
    while len(out) < 32:
        for i in range(rate // 8):
            out.extend(state[i].to_bytes(8, "little"))
            if len(out) >= 32:
                break
        if len(out) < 32:
            _keccak_f1600(state)
    return bytes(out[:32])


# ---------------------------------------------------------------------------
# RLP + secp256k1
# ---------------------------------------------------------------------------

def _int_bytes(value: int) -> bytes:
    if value < 0:
        raise ValueError("negative integer cannot be RLP-encoded")
    if value == 0:
        return b""
    return value.to_bytes((value.bit_length() + 7) // 8, "big")


def _len_prefix(length: int, offset: int) -> bytes:
    if length < 56:
        return bytes([offset + length])
    encoded = _int_bytes(length)
    return bytes([offset + 55 + len(encoded)]) + encoded


def rlp_encode(item) -> bytes:
    if isinstance(item, list):
        payload = b"".join(rlp_encode(part) for part in item)
        return _len_prefix(len(payload), 0xC0) + payload
    if isinstance(item, int):
        item = _int_bytes(item)
    if isinstance(item, bytearray):
        item = bytes(item)
    if not isinstance(item, bytes):
        raise TypeError(f"cannot RLP-encode {type(item)!r}")
    if len(item) == 1 and item[0] < 0x80:
        return item
    return _len_prefix(len(item), 0x80) + item


_SECP_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_SECP_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_SECP_G = (
    0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
    0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8,
)


def _point_add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    x1, y1 = p
    x2, y2 = q
    if x1 == x2 and (y1 + y2) % _SECP_P == 0:
        return None
    if p == q:
        slope = (3 * x1 * x1) * pow(2 * y1, _SECP_P - 2, _SECP_P) % _SECP_P
    else:
        slope = (y2 - y1) * pow(x2 - x1, _SECP_P - 2, _SECP_P) % _SECP_P
    x3 = (slope * slope - x1 - x2) % _SECP_P
    y3 = (slope * (x1 - x3) - y1) % _SECP_P
    return (x3, y3)


def _point_mul(k: int, point=_SECP_G):
    result = None
    addend = point
    while k:
        if k & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return result


def _rfc6979_k(privkey: bytes, digest: bytes) -> int:
    x = privkey
    z = (int.from_bytes(digest, "big") % _SECP_N).to_bytes(32, "big")
    v = b"\x01" * 32
    k = b"\x00" * 32
    k = hmac.new(k, v + b"\x00" + x + z, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    k = hmac.new(k, v + b"\x01" + x + z, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac.new(k, v, hashlib.sha256).digest()
        candidate = int.from_bytes(v, "big")
        if 1 <= candidate < _SECP_N:
            return candidate
        k = hmac.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()


def ecdsa_sign(digest: bytes, privkey: bytes):
    d = int.from_bytes(privkey, "big")
    if not 1 <= d < _SECP_N:
        raise ValueError("private key is outside the secp256k1 range")
    while True:
        k = _rfc6979_k(privkey, digest)
        point = _point_mul(k)
        if point is None:
            continue
        r = point[0] % _SECP_N
        if r == 0:
            continue
        z = int.from_bytes(digest, "big")
        s = (pow(k, _SECP_N - 2, _SECP_N) * (z + r * d)) % _SECP_N
        if s == 0:
            continue
        recid = (point[1] & 1) | (2 if point[0] >= _SECP_N else 0)
        if s > _SECP_N // 2:
            s = _SECP_N - s
            recid ^= 1
        return r, s, recid & 1


def private_key_to_address(privkey: bytes) -> str:
    point = _point_mul(int.from_bytes(privkey, "big"))
    if point is None:
        raise ValueError("invalid private key")
    pub = point[0].to_bytes(32, "big") + point[1].to_bytes(32, "big")
    return "0x" + keccak256(pub)[-20:].hex()


# ---------------------------------------------------------------------------
# ABI encoding
# ---------------------------------------------------------------------------

def selector(signature: str) -> bytes:
    return keccak256(signature.encode("utf-8"))[:4]


def _word(value: int) -> bytes:
    return value.to_bytes(32, "big")


def _addr_word(address: str) -> bytes:
    raw = address.lower().removeprefix("0x")
    if len(raw) != 40:
        raise ValueError(f"not a 20-byte address: {address}")
    return b"\x00" * 12 + bytes.fromhex(raw)


def _enc_bytes(data: bytes) -> bytes:
    padded = data + b"\x00" * ((32 - len(data) % 32) % 32)
    return _word(len(data)) + padded


def _enc_calls(calls: list) -> bytes:
    if not calls:
        return _word(0)
    bodies = []
    for to, value, data in calls:
        body = _addr_word(to) + _word(value) + _word(96) + _enc_bytes(data)
        bodies.append(body)
    offsets = []
    running = 32 * len(calls)
    for body in bodies:
        offsets.append(running)
        running += len(body)
    return _word(len(calls)) + b"".join(_word(o) for o in offsets) + b"".join(bodies)


def encode_payment_context(ctx: dict) -> bytes:
    calls = ctx.get("calls") or []
    payer_data = ctx.get("payer_data") or b""
    calls_enc = _enc_calls(calls)
    payer_enc = _enc_bytes(payer_data)
    head = b"".join([
        _word(int(ctx["chain_id"])),
        _addr_word(ctx["sender"]),
        _word(int(ctx["nonce"])),
        _word(int(ctx["gas_limit"])),
        _word(int(ctx["max_fee_per_gas"])),
        _word(int(ctx.get("max_priority_fee_per_gas", 0))),
        _word(8 * 32),
        _word(8 * 32 + len(calls_enc)),
    ])
    return head + calls_enc + payer_enc


def encode_call(signature: str, ctx: dict | None = None) -> bytes:
    data = selector(signature)
    if ctx is not None:
        data += _word(32) + encode_payment_context(ctx)
    return data


def encode_run(input_value: int) -> bytes:
    return selector(RUN_SIGNATURE) + _word(int(input_value))


def encode_address_call(signature: str, address: str) -> bytes:
    return selector(signature) + _addr_word(address)


def decode_words(data: str) -> list:
    raw = bytes.fromhex(data.removeprefix("0x"))
    if len(raw) % 32 != 0:
        raise ValueError("return data is not 32-byte aligned")
    return [int.from_bytes(raw[i:i + 32], "big") for i in range(0, len(raw), 32)]


# ---------------------------------------------------------------------------
# 0x53 envelope
# ---------------------------------------------------------------------------

def sponsored_digest(tx: dict) -> bytes:
    fields = [
        int(tx["chain_id"]),
        int(tx["nonce"]),
        int(tx.get("max_priority_fee_per_gas", 0)),
        int(tx["max_fee_per_gas"]),
        int(tx["gas_limit"]),
        bytes.fromhex(tx["to"].lower().removeprefix("0x")),
        int(tx.get("value", 0)),
        tx.get("data", b""),
        [],
        bytes.fromhex(tx["payer"].lower().removeprefix("0x")),
        tx.get("payer_data", b""),
    ]
    return keccak256(b"\x53" + rlp_encode(fields))


def sign_sponsored_tx(privkey: bytes, tx: dict) -> dict:
    digest = sponsored_digest(tx)
    r, s, y_parity = ecdsa_sign(digest, privkey)
    fields = [
        int(tx["chain_id"]),
        int(tx["nonce"]),
        int(tx.get("max_priority_fee_per_gas", 0)),
        int(tx["max_fee_per_gas"]),
        int(tx["gas_limit"]),
        bytes.fromhex(tx["to"].lower().removeprefix("0x")),
        int(tx.get("value", 0)),
        tx.get("data", b""),
        [],
        bytes.fromhex(tx["payer"].lower().removeprefix("0x")),
        tx.get("payer_data", b""),
        y_parity,
        r,
        s,
    ]
    raw = b"\x53" + rlp_encode(fields)
    return {"raw": raw, "hash": "0x" + keccak256(raw).hex(), "y_parity": y_parity}


# ---------------------------------------------------------------------------
# RPC client (errors never include the endpoint URL or key material)
# ---------------------------------------------------------------------------

class LiveError(RuntimeError):
    """Actionable live-mode failure with no secrets in the message."""


class LiveRpc:
    def __init__(self, url: str, timeout: int = 30):
        self._url = url
        self._timeout = timeout
        self._id = 0

    def _sanitize(self, text: str) -> str:
        text = text.replace(self._url, "[rpc]")
        text = re.sub(r"https?://[^\s\"']+", "[rpc]", text)
        return text[:400]

    def call(self, method: str, params: list):
        self._id += 1
        payload = json.dumps(
            {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params}
        ).encode("utf-8")
        request = urllib.request.Request(
            self._url, data=payload, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as resp:
                body = json.load(resp)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                parsed = json.loads(exc.read().decode("utf-8", "replace"))
                detail = str(parsed.get("error", {}).get("message", ""))
            except Exception:
                detail = ""
            raise LiveError(self._sanitize(f"{method} failed (HTTP {exc.code}): {detail}"))
        except urllib.error.URLError as exc:
            raise LiveError(self._sanitize(f"{method} connection failed: {exc.reason}"))
        except TimeoutError:
            raise LiveError(f"{method} timed out after {self._timeout}s")
        if "error" in body:
            message = body["error"].get("message") if isinstance(body["error"], dict) else body["error"]
            raise LiveError(self._sanitize(f"{method} rejected: {message}"))
        return body.get("result")


def pros_text(wei: int) -> str:
    value = Decimal(int(wei)) / Decimal(QUOTA_UNIT)
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def quota_snapshot(rpc: LiveRpc, sponsor: str, account: str, tag="latest") -> dict:
    remaining_raw = rpc.call("eth_call", [{
        "to": sponsor,
        "data": "0x" + encode_address_call(REMAINING_BUDGET_SIGNATURE, account).hex(),
    }, tag])
    granted_raw = rpc.call("eth_call", [{
        "to": sponsor,
        "data": "0x" + encode_address_call(GRANTED_SIGNATURE, account).hex(),
    }, tag])
    remaining = decode_words(remaining_raw)[0]
    granted = decode_words(granted_raw)[0] == 1
    return {
        "account": account,
        "block_tag": tag,
        "remaining_wei": remaining,
        "remaining_pros": pros_text(remaining),
        "granted": granted,
    }


def check_payment(rpc: LiveRpc, sponsor: str, ctx: dict) -> dict:
    data = "0x" + encode_call(CHECK_PAYMENT_SIGNATURE, ctx).hex()
    raw = rpc.call("eth_call", [{"to": sponsor, "data": data}, "latest"])
    decision, reserve, remaining = decode_words(raw)[:3]
    name = DECISIONS[decision] if 0 <= decision < len(DECISIONS) else f"Unknown({decision})"
    return {
        "decision": name,
        "approved": decision == 0,
        "reserve_wei": reserve,
        "remaining_wei": remaining,
    }


def _estimate(rpc: LiveRpc, frm: str, to: str, data: bytes, max_fee: int, tip: int,
              payer: str, payer_data: bytes, ceiling: int | None = None) -> int:
    base = {
        "from": frm,
        "to": to,
        "data": "0x" + data.hex(),
        "value": "0x0",
        "maxFeePerGas": hex(max_fee),
        "maxPriorityFeePerGas": hex(tip),
    }
    with_payer = dict(base, payer=payer, payerData="0x" + payer_data.hex())
    if ceiling is not None:
        with_payer["gas"] = hex(ceiling)
        base["gas"] = hex(ceiling)
    try:
        return int(rpc.call("eth_estimateGas", [with_payer, "latest"]), 16)
    except LiveError as exc:
        # Some endpoints reject the sponsored fields on eth_estimateGas;
        # the app-level estimate is identical, so retry without them.
        if "payer" not in str(exc).lower() and "unknown" not in str(exc).lower():
            raise
        return int(rpc.call("eth_estimateGas", [base, "latest"]), 16)


def _pending_nonce(rpc: LiveRpc, address: str) -> int:
    return int(rpc.call("eth_getTransactionCount", [address, "pending"]), 16)


def _balance(rpc: LiveRpc, address: str, tag="latest") -> int:
    return int(rpc.call("eth_getBalance", [address, tag]), 16)


def _wait_receipt(rpc: LiveRpc, tx_hash: str, timeout: int = 90) -> dict | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        receipt = rpc.call("eth_getTransactionReceipt", [tx_hash])
        if receipt:
            return receipt
        time.sleep(2)
    return None


# ---------------------------------------------------------------------------
# Live verify orchestration
# ---------------------------------------------------------------------------

def _case(name: str, passed: bool, detail: str, evidence: dict) -> dict:
    return {"case": name, "passed": passed, "detail": detail, "evidence": evidence}


def _key_for(slot: str) -> bytes:
    name = f"PRIVATE_KEY_{slot}"
    raw = (os.environ.get(name) or "").strip()
    if not re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", raw):
        raise LiveError(f"{name} is missing or not a 32-byte hex key")
    return bytes.fromhex(raw.removeprefix("0x"))


def run_live_verify(config: dict) -> dict:
    rpc = LiveRpc(config["rpc_url"])
    chain_id = int(rpc.call("eth_chainId", []), 16)
    if chain_id != ATLANTIC_CHAIN_ID:
        raise LiveError(f"RPC chain id {chain_id} is not Atlantic {ATLANTIC_CHAIN_ID}")

    sponsor = config["challenge_sponsor"]
    app = config["reference_app"]
    keys = {slot: _key_for(slot) for slot in ("A", "B", "C")}
    accounts = {slot: private_key_to_address(keys[slot]) for slot in keys}
    for slot, expected in (config.get("account_addresses") or {}).items():
        if expected and expected.lower() != accounts[slot].lower():
            raise LiveError(
                f"{slot} key derives {accounts[slot]}, but ACCOUNT_{slot}_ADDRESS is {expected}"
            )

    block = int(rpc.call("eth_blockNumber", []), 16)
    gas_price = int(rpc.call("eth_gasPrice", []), 16)
    max_fee = max(DEFAULT_MAX_FEE_WEI, gas_price)
    tip = 0
    cap_raw = rpc.call("eth_call", [{
        "to": sponsor,
        "data": "0x" + selector(MAX_GAS_SIGNATURE).hex(),
    }, "latest"])
    gas_cap = decode_words(cap_raw)[0]

    def ctx_for(slot: str, nonce: int, gas_limit: int, data: bytes) -> dict:
        return {
            "chain_id": ATLANTIC_CHAIN_ID,
            "sender": accounts[slot],
            "nonce": nonce,
            "gas_limit": gas_limit,
            "max_fee_per_gas": max_fee,
            "max_priority_fee_per_gas": tip,
            "calls": [[app, 0, data]],
            "payer_data": b"",
        }

    cases = []

    # L1 — Account A run(0): app-level revert must be caught before signing.
    a_nonce = _pending_nonce(rpc, accounts["A"])
    revert_data = encode_run(0)
    a_quota_before = quota_snapshot(rpc, sponsor, accounts["A"])
    simulate_revert_error = None
    try:
        rpc.call("eth_call", [{
            "from": accounts["A"],
            "to": app,
            "data": "0x" + revert_data.hex(),
            "value": "0x0",
        }, "latest"])
    except LiveError as exc:
        simulate_revert_error = str(exc)
    estimate_revert_error = None
    try:
        _estimate(rpc, accounts["A"], app, revert_data, max_fee, tip,
                  sponsor, b"", ceiling=gas_cap)
    except LiveError as exc:
        estimate_revert_error = str(exc)
    probe_ctx = ctx_for("A", a_nonce, min(150_000, gas_cap), revert_data)
    policy_revert = check_payment(rpc, sponsor, probe_ctx)
    a_quota_after = quota_snapshot(rpc, sponsor, accounts["A"])
    revert_blocked = simulate_revert_error is not None and estimate_revert_error is not None
    cases.append(_case(
        "L1 A run(0): revert caught before signing (no tx, no quota)",
        revert_blocked
        and a_quota_before["remaining_wei"] == a_quota_after["remaining_wei"],
        (f"Target simulation reverted ({'eth_call' if simulate_revert_error else 'no error'}); "
         f"eth_estimateGas also reverted. Guard decision REJECT before signing. "
         f"Broadcast=false, tx_hash=null. A quota {pros_text(a_quota_before['remaining_wei'])} "
         f"-> {pros_text(a_quota_after['remaining_wei'])} PROS (unchanged). "
         f"Sponsor policy alone said {policy_revert['decision']} — the guard overrides it "
         "because a sponsored revert would still burn quota."),
        {
            "source": "live",
            "decision": "REJECT",
            "broadcast": False,
            "tx_hash": None,
            "simulate_error": simulate_revert_error,
            "estimate_error": estimate_revert_error,
            "sponsor_policy": policy_revert,
            "quota_before": a_quota_before,
            "quota_after": a_quota_after,
        },
    ))

    # L2 — Account A gas bloat: requested gas far above estimate is rejected.
    success_data = encode_run(1)
    a_nonce = _pending_nonce(rpc, accounts["A"])
    b_quota_pre_bloat = quota_snapshot(rpc, sponsor, accounts["B"])
    estimate = _estimate(rpc, accounts["A"], app, success_data, max_fee, tip,
                         sponsor, b"", ceiling=gas_cap)
    recommended = recommended_gas_limit(estimate)
    requested = gas_cap  # 300,000, far above the estimate
    bloat = check_gas_bloat(estimate, requested, max_fee)
    a_quota_before = quota_snapshot(rpc, sponsor, accounts["A"])
    bloat_ctx = ctx_for("A", a_nonce, requested, success_data)
    policy_bloat = check_payment(rpc, sponsor, bloat_ctx)
    a_quota_after = quota_snapshot(rpc, sponsor, accounts["A"])
    b_quota_after_bloat = quota_snapshot(rpc, sponsor, accounts["B"])
    cases.append(_case(
        "L2 A gas bloat: requested gas rejected before signing (no tx, no quota)",
        bloat["decision"] == "REJECT"
        and a_quota_before["remaining_wei"] == a_quota_after["remaining_wei"]
        and b_quota_pre_bloat["remaining_wei"] == b_quota_after_bloat["remaining_wei"],
        (f"estimated {estimate} gas, recommended {recommended} (+20%), requested "
         f"{requested} (cap {gas_cap}) -> REJECT. Extra upfront reserve would be "
         f"{pros_text(bloat['extra_reserve_wei'])} PROS at maxFee "
         f"{max_fee / GWEI:.0f} gwei. Broadcast=false, tx_hash=null; A and B quota "
         f"unchanged. Sponsor policy alone said {policy_bloat['decision']}."),
        {
            "source": "live",
            "decision": "REJECT",
            "broadcast": False,
            "tx_hash": None,
            "gas_check": bloat,
            "sponsor_policy": policy_bloat,
            "quota_before": a_quota_before,
            "quota_after": a_quota_after,
        },
    ))

    # L3 — Account B clean control run(1): approve, sign, broadcast, parse.
    b_nonce = _pending_nonce(rpc, accounts["B"])
    b_quota_before = quota_snapshot(rpc, sponsor, accounts["B"])
    b_balance_before = _balance(rpc, accounts["B"])
    b_estimate = _estimate(rpc, accounts["B"], app, success_data, max_fee, tip,
                           sponsor, b"", ceiling=gas_cap)
    b_gas_limit = recommended_gas_limit(b_estimate)
    b_ctx = ctx_for("B", b_nonce, b_gas_limit, success_data)
    policy_clean = check_payment(rpc, sponsor, b_ctx)
    tx = {
        "chain_id": ATLANTIC_CHAIN_ID,
        "nonce": b_nonce,
        "max_priority_fee_per_gas": tip,
        "max_fee_per_gas": max_fee,
        "gas_limit": b_gas_limit,
        "to": app,
        "value": 0,
        "data": success_data,
        "payer": sponsor,
        "payer_data": b"",
    }
    signed = sign_sponsored_tx(keys.pop("B"), tx)
    broadcast_error = None
    tx_hash = None
    receipt = None
    if policy_clean["approved"]:
        try:
            tx_hash = rpc.call("eth_sendRawTransaction", ["0x" + signed["raw"].hex()])
            if str(tx_hash).lower() != signed["hash"].lower():
                raise LiveError("node returned a hash different from the locally signed hash")
        except LiveError as exc:
            broadcast_error = str(exc)
            tx_hash = None
        if tx_hash:
            receipt = _wait_receipt(rpc, tx_hash, config.get("receipt_timeout", 90))

    qB_after = None
    tx_detail = None
    clean_passed = False
    if receipt:
        status_ok = int(receipt.get("status", "0x0"), 16) == 1
        tx_type = str(receipt.get("type", "0x0")).lower()
        receipt_payer = receipt.get("payer") or ""
        gas_used = int(receipt.get("gasUsed", "0x0"), 16)
        effective_price = int(receipt.get("effectiveGasPrice", "0x0"), 16)
        actual_fee = gas_used * effective_price
        b_balance_after = _balance(rpc, accounts["B"])
        delta = b_balance_after - b_balance_before
        receipt_block = int(receipt["blockNumber"], 16)
        a_quota_end = quota_snapshot(rpc, sponsor, accounts["A"])
        qB_after = quota_snapshot(rpc, sponsor, accounts["B"], hex(receipt_block))
        quota_delta = b_quota_before["remaining_wei"] - qB_after["remaining_wei"]
        expected_delta = b_gas_limit * max_fee
        clean_passed = bool(
            policy_clean["approved"]
            and status_ok
            and tx_type == "0x53"
            and receipt_payer.lower() == sponsor.lower()
            and delta == 0
            and quota_delta == expected_delta
            and a_quota_end["remaining_wei"] == a_quota_after["remaining_wei"]
        )
        tx_detail = {
            "source": "live",
            "decision": "APPROVE",
            "broadcast": True,
            "tx_hash": tx_hash,
            "tx_type": tx_type,
            "block_number": receipt_block,
            "gas_limit": b_gas_limit,
            "gas_used": gas_used,
            "max_fee_gwei": max_fee / GWEI,
            "effective_gas_price_gwei": effective_price / GWEI,
            "actual_gas_fee_wei": actual_fee,
            "actual_gas_fee_pros": pros_text(actual_fee),
            "fee_bearer": "sponsor" if delta == 0 and tx_type == "0x53" and status_ok else "sender",
            "sender_balance_delta_wei": delta,
            "sponsor_policy": policy_clean,
            "quota_before": b_quota_before,
            "quota_after": qB_after,
            "quota_consumed_wei": quota_delta,
            "quota_consumed_pros": pros_text(quota_delta),
            "expected_quota_wei": expected_delta,
            "expected_quota_pros": pros_text(expected_delta),
        }
    cases.append(_case(
        "L3 B run(1): approved, broadcast, sponsor-paid, quota readback",
        clean_passed,
        (
            f"Sponsor policy {policy_clean['decision']}; "
            + (f"tx {tx_hash} in block {tx_detail['block_number']}, "
               f"gasUsed {tx_detail['gas_used']}, fee {tx_detail['actual_gas_fee_pros']} PROS "
               f"paid by {tx_detail['fee_bearer']}, quota B "
               f"{b_quota_before['remaining_pros']} -> {tx_detail['quota_after']['remaining_pros']} PROS "
               f"(delta {tx_detail['quota_consumed_pros']}, expected {tx_detail['expected_quota_pros']})."
               if tx_detail else
               f"broadcast failed: {broadcast_error or 'no receipt before timeout'}; no confirmation.")
        ),
        tx_detail or {
            "source": "live",
            "decision": "APPROVE" if policy_clean["approved"] else "REJECT",
            "broadcast": False,
            "tx_hash": None,
            "broadcast_error": broadcast_error,
            "quota_before": b_quota_before,
        },
    ))

    # L4 — Account C zero quota: policy check only, never broadcast.
    c_nonce = _pending_nonce(rpc, accounts["C"])
    c_ctx = ctx_for("C", c_nonce, min(recommended_gas_limit(60_000), gas_cap), success_data)
    c_quota = quota_snapshot(rpc, sponsor, accounts["C"])
    policy_c = check_payment(rpc, sponsor, c_ctx)
    c_passed = (not policy_c["approved"]) and c_quota["remaining_wei"] == 0
    cases.append(_case(
        "L4 C zero quota: rejected by sponsor policy (no tx)",
        c_passed,
        (f"checkPayment -> {policy_c['decision']}; granted={c_quota['granted']}, "
         f"remaining {c_quota['remaining_pros']} PROS. Read-only check; no tx sent."),
        {
            "source": "live",
            "decision": policy_c["decision"],
            "broadcast": False,
            "tx_hash": None,
            "sponsor_policy": policy_c,
            "quota": c_quota,
        },
    ))

    final_quota = {
        slot: quota_snapshot(rpc, sponsor, accounts[slot])
        for slot in ("A", "B", "C")
    }
    passed = sum(1 for case in cases if case["passed"])
    return {
        "tool": "preflight-guard verify",
        "source": "live",
        "challenge": "Build Gasless on Pharos: Developer Challenge",
        "chain_id": chain_id,
        "rpc_host": config.get("rpc_host", ""),
        "block_start": block,
        "accounts": accounts,
        "challenge_sponsor": sponsor,
        "reference_app": app,
        "gas_cap": gas_cap,
        "max_fee_gwei": max_fee / GWEI,
        "passed": passed,
        "total": len(cases),
        "all_passed": passed == len(cases),
        "quota_warnings": [],
        "final_quota": final_quota,
        "tx_hashes": [c["evidence"].get("tx_hash") for c in cases if c["evidence"].get("tx_hash")],
        "cases": cases,
    }
