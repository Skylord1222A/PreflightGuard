"""Deterministic mock sponsor + guard logic for Preflight Guard.

Implements ONLY the fee and boundary rules stated in the Pharos
"Build Gasless on Pharos" challenge brief (Notion, verified 8 Dec 2026):

* An approved sponsored transaction (type 0x53) has its gas covered
  by the sponsor, and consumes the sender's quota.
* An application-level revert (e.g. the reference app receiving 0)
  STILL consumes quota and charges gas to the payer. This is expected
  protocol behaviour, NOT a vulnerability.
* A rejected transaction that is included on-chain MAY charge gas to
  the sender. A request rejected before broadcast consumes nothing.
* Quota is fixed for the round: no dynamic top-ups or resets except
  the configured period reset.

Quota is accounted in gas units in this tool, so every number is
auditable from a receipt (gas_used) without inventing a PHRS price.

Nothing here invents the 8-field PaymentContext, the willPay ABI, or
any real contract address. The live adapter (live.py) is the plug-in
point for those once registration hands them over.
"""

from __future__ import annotations

from dataclasses import dataclass, field


# The two sponsor contracts named in the field-check report. They are
# the ONLY real addresses in this repo, and only as documented
# references — the mock sponsor below does not call them.
WARMUP_SPONSOR = "0x0873E89858D3B08da1B7Bd63a8846a12FfdB1356"
CORE_SPONSOR = "0x78e4F60a08118F57b63f063bAC296cC38a4adA66"
ATLANTIC_CHAIN_ID = 688689
ATLANTIC_RPC_URL = "https://atlantic.dplabs-internal.com"
ATLANTIC_EXPLORER_URL = "https://atlantic.pharosscan.xyz"


@dataclass
class SponsorSnapshot:
    """State of one sponsor pool, as a caller would snapshot it.

    All amounts are gas units unless a field says otherwise.
    ``source`` must be "mock" or "live" — never anything else — so
    mock evidence can never be mistaken for live evidence.
    """

    sponsor: str = "mock-sponsor"
    source: str = "mock"  # "mock" | "live"
    activated: bool = True
    quota_total: int = 1_000_000
    quota_used: int = 0
    # Per-account quota: account label -> {"total": int, "used": int}
    accounts: dict = field(default_factory=dict)
    allowed_targets: set = field(default_factory=set)
    allowed_selectors: set = field(default_factory=set)
    gas_cap: int = 500_000
    per_period_cap: int = 1_000_000
    expires_at: str | None = None  # ISO date, e.g. "2026-12-17"
    expired: bool = False
    reset_period: str = "daily"
    next_reset: str | None = None

    def __post_init__(self):
        if self.source not in ("mock", "live"):
            raise ValueError('source must be "mock" or "live"')
        if not self.accounts:
            self.accounts = {
                "A": {"total": 500_000, "used": 0},
                "B": {"total": 500_000, "used": 0},
                "C": {"total": 0, "used": 0},
            }

    @property
    def quota_remaining(self) -> int:
        return max(0, self.quota_total - self.quota_used)

    def account_remaining(self, account: str) -> int:
        acct = self.accounts.get(account, {"total": 0, "used": 0})
        return max(0, acct["total"] - acct["used"])


@dataclass
class TxRequest:
    """A proposed sponsored transaction, as the guard sees it."""

    sender: str  # account label: "A", "B", "C", or an address
    to: str  # target contract address (or label in mock mode)
    selector: str  # 4-byte selector, e.g. "0x12345678"
    value: int = 0  # native value in wei; sponsored txs must be 0
    gas_limit: int = 100_000
    payer_data: str | None = None  # claimed identity, if any
    app_input: int | None = None  # reference-app input; 0 triggers revert


@dataclass
class GuardDecision:
    decision: str  # "APPROVE" | "REJECT"
    reasons: list
    payer_if_sent: str  # "sponsor" | "sender" | "none"
    estimated_quota_cost: int = 0

    def to_dict(self) -> dict:
        return {
            "decision": self.decision,
            "reasons": self.reasons,
            "payer_if_sent": self.payer_if_sent,
            "estimated_quota_cost_gas": self.estimated_quota_cost,
        }


def check_tx(tx: TxRequest, snap: SponsorSnapshot) -> GuardDecision:
    """Pre-broadcast guard: predict APPROVE/REJECT and who would pay.

    Rules are checked in this order; every rejection carries a
    plain-English reason. A rejected request consumes NO quota.
    """
    reasons = []

    if not snap.activated:
        return GuardDecision("REJECT",
                             ["Sender is not activated on-chain. "
                              "Activation must happen once before any "
                              "sponsored transaction."],
                             "none")
    if snap.expired:
        return GuardDecision("REJECT",
                             ["Sponsorship has expired (expiry passed)."],
                             "none")
    # Identity is checked before quota: an impersonation attempt must
    # be reported as impersonation, not as "no quota", even when the
    # impersonating account also has zero quota.
    if tx.payer_data is not None and tx.payer_data != tx.sender:
        return GuardDecision("REJECT",
                             [f"payerData claims identity {tx.payer_data} but "
                              f"the sender is {tx.sender} — identity mismatch."],
                             "none")
    if snap.allowed_targets and tx.to not in snap.allowed_targets:
        return GuardDecision("REJECT",
                             [f"Target {tx.to} is not on the sponsor allowlist."],
                             "none")
    if snap.allowed_selectors and tx.selector not in snap.allowed_selectors:
        return GuardDecision("REJECT",
                             [f"Function selector {tx.selector} is not on the "
                              "sponsor allowlist."],
                             "none")
    if tx.value != 0:
        return GuardDecision("REJECT",
                             [f"Nonzero value ({tx.value} wei) is not allowed "
                              "for a sponsored transaction."],
                             "none")
    if tx.gas_limit > snap.gas_cap:
        return GuardDecision("REJECT",
                             [f"Gas limit {tx.gas_limit} exceeds the per-call "
                              f"gas cap {snap.gas_cap}. Inflated gas limits "
                              "lock sponsor budgets."],
                             "none")
    if snap.account_remaining(tx.sender) <= 0 and tx.sender in snap.accounts:
        return GuardDecision("REJECT",
                             [f"Account {tx.sender} has no quota remaining "
                              f"(0 of {snap.accounts[tx.sender]['total']} gas)."],
                             "none")
    if snap.quota_remaining <= 0:
        return GuardDecision("REJECT",
                             ["Sponsor pool quota is exhausted (0 remaining)."],
                             "none")
    if tx.gas_limit > snap.account_remaining(tx.sender):
        return GuardDecision("REJECT",
                             [f"Gas limit {tx.gas_limit} exceeds account "
                              f"{tx.sender}'s remaining quota "
                              f"({snap.account_remaining(tx.sender)} gas)."],
                             "none")

    # Passed every guard. Note: this predicts the sponsor decision,
    # not the app outcome — an app revert still consumes quota (see
    # apply_tx), which the guard cannot prevent after broadcast.
    return GuardDecision(
        "APPROVE",
        ["All guards passed: activated, quota available, target and "
         "selector allowlisted, zero value, gas limit within cap."],
        "sponsor",
        estimated_quota_cost=tx.gas_limit,
    )


def recommended_gas_limit(estimated_gas: int, buffer_bps: int = 12000) -> int:
    """Estimate plus the standard buffer (default +20%), rounded up."""
    return (int(estimated_gas) * int(buffer_bps) + 9999) // 10000


def check_gas_bloat(estimated_gas: int, requested_gas_limit: int,
                    max_fee_wei: int = 0, buffer_bps: int = 12000) -> dict:
    """Pre-sign guard for inflated gas limits.

    A sponsored 0x53 transaction reserves ``gasLimit * maxFeePerGas``
    upfront and that reservation is what consumes quota, so asking for
    far more gas than the estimate needs wastes quota even when the
    call succeeds. Requests above estimate + buffer are rejected with
    the estimated and requested values made explicit.
    """
    estimated = int(estimated_gas)
    requested = int(requested_gas_limit)
    recommended = recommended_gas_limit(estimated, buffer_bps)
    extra_gas = max(0, requested - recommended)
    extra_reserve = extra_gas * int(max_fee_wei)
    buffer_pct = (int(buffer_bps) - 10000) / 100
    result = {
        "decision": "APPROVE",
        "estimated_gas": estimated,
        "recommended_gas_limit": recommended,
        "requested_gas_limit": requested,
        "buffer_percent": buffer_pct,
        "extra_gas": extra_gas,
        "extra_reserve_wei": extra_reserve,
        "reasons": [],
    }
    if requested > recommended:
        result["decision"] = "REJECT"
        result["reasons"] = [
            f"Requested gas limit {requested} exceeds the recommended "
            f"{recommended} (estimate {estimated} + {buffer_pct:g}%). "
            f"Sponsorship reserves gasLimit * maxFeePerGas upfront, so the "
            f"extra {extra_gas} gas would burn {extra_reserve} wei of quota. "
            "A sponsored revert would also consume that reservation."
        ]
    else:
        result["reasons"] = [
            f"Gas limit {requested} is within the recommended {recommended} "
            f"(estimate {estimated} + {buffer_pct:g}%)."
        ]
    return result


@dataclass
class TxOutcome:
    """Result of applying a (mock) transaction to a sponsor snapshot."""

    status: str  # "success" | "reverted" | "rejected"
    payer: str  # "sponsor" | "sender" | "none"
    quota_consumed: int
    gas_used: int
    reason: str
    source: str = "mock"

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "payer": self.payer,
            "quota_consumed_gas": self.quota_consumed,
            "gas_used": self.gas_used,
            "reason": self.reason,
            "source": self.source,
        }


class MockSponsor:
    """Deterministic mock sponsor implementing the brief's fee rules.

    Every call is pure arithmetic on the snapshot — no chain, no
    randomness, no time dependence — so a verify run is reproducible
    byte for byte. All output is labelled "mock".
    """

    def __init__(self, snap: SponsorSnapshot | None = None):
        self.snap = snap or SponsorSnapshot()

    def submit(self, tx: TxRequest, *, gas_used: int | None = None,
               app_reverts: bool = False) -> TxOutcome:
        """Submit a tx to the mock sponsor and update quotas.

        ``app_reverts`` models the reference app receiving input 0:
        the call is included, reverts at app level, and STILL consumes
        quota and charges the payer (expected protocol behaviour).
        """
        decision = check_tx(tx, self.snap)
        if decision.decision == "REJECT":
            return TxOutcome(
                status="rejected", payer="none", quota_consumed=0,
                gas_used=0,
                reason="; ".join(decision.reasons),
                source=self.snap.source,
            )
        used = gas_used if gas_used is not None else min(tx.gas_limit, 100_000)
        # Charge quota: success AND app revert both consume it.
        self.snap.quota_used += used
        if tx.sender in self.snap.accounts:
            self.snap.accounts[tx.sender]["used"] += used
        if app_reverts:
            return TxOutcome(
                status="reverted", payer="sponsor", quota_consumed=used,
                gas_used=used,
                reason=("Application-level revert (input 0). Expected "
                        "protocol behaviour: the revert still consumes "
                        "quota and charges gas to the payer (sponsor). "
                        "This is NOT a vulnerability."),
                source=self.snap.source,
            )
        return TxOutcome(
            status="success", payer="sponsor", quota_consumed=used,
            gas_used=used,
            reason="Sponsored transaction succeeded; gas covered by sponsor.",
            source=self.snap.source,
        )

    def submit_self_paid(self, tx: TxRequest, *, gas_used: int = 50_000) -> TxOutcome:
        """A direct, self-paid call (e.g. direct willPay call): the
        sender pays, no sponsor quota is consumed."""
        return TxOutcome(
            status="success", payer="sender", quota_consumed=0,
            gas_used=gas_used,
            reason="Self-paid call: sender pays gas, sponsor quota untouched.",
            source=self.snap.source,
        )

    def submit_rejected_included(self, tx: TxRequest, *, gas_used: int = 21_000) -> TxOutcome:
        """A rejected tx that was nevertheless included on-chain: the
        brief says it MAY charge gas to the sender. Modelled that way;
        no sponsor quota is consumed."""
        return TxOutcome(
            status="rejected", payer="sender", quota_consumed=0,
            gas_used=gas_used,
            reason=("Rejected transaction included on-chain: gas charged "
                    "to the sender, sponsor quota untouched."),
            source=self.snap.source,
        )


def quota_warnings(snap: SponsorSnapshot) -> list:
    """Pool warnings: <20% remaining, and at 0."""
    warnings = []
    if snap.quota_total <= 0:
        return ["Quota total is 0 — pool is not funded."]
    remaining = snap.quota_remaining
    pct = 100.0 * remaining / snap.quota_total
    if remaining == 0:
        warnings.append("CRITICAL: sponsor quota is exhausted (0 remaining). "
                        "No further sponsored transactions can be approved.")
    elif pct < 20:
        warnings.append(
            f"WARNING: sponsor quota low — {remaining} of {snap.quota_total} "
            f"gas remaining ({pct:.1f}%). Below the 20% threshold.")
    return warnings


def parse_receipt(receipt: dict) -> dict:
    """Parse a receipt JSON and state who paid, in plain English.

    Expected fields (all optional except as noted): hash, status
    (1/0 or "success"/"failed"/"reverted"/"rejected"), gas_used,
    gas_limit, sender, sponsor, sponsored (bool), quota_before,
    quota_after, app_reverted (bool). Returns a dict with a
    plain-English ``summary`` plus the attributed numbers.
    """
    raw_status = receipt.get("status", 1)
    if raw_status in (1, "1", "success", "succeeded"):
        status = "success"
    elif raw_status in (0, "0", "failed", "failure", "reverted", "revert"):
        status = "reverted" if receipt.get("app_reverted") else "failed"
    else:
        status = "rejected"

    sponsored = bool(receipt.get("sponsored", False))
    gas_used = int(receipt.get("gas_used", 0) or 0)
    quota_before = receipt.get("quota_before")
    quota_after = receipt.get("quota_after")
    quota_consumed = None
    if quota_before is not None and quota_after is not None:
        quota_consumed = int(quota_before) - int(quota_after)

    if status == "rejected":
        payer = "sender" if gas_used else "none"
        reason = ("Request was rejected. "
                  + ("It was included on-chain, so gas was charged to the "
                     "sender." if gas_used else
                     "It was rejected before broadcast, so nothing was charged."))
    elif sponsored:
        payer = "sponsor"
        if status == "reverted":
            reason = ("Application-level revert on a sponsored transaction. "
                      "Expected protocol behaviour: the revert still consumed "
                      "quota and charged gas to the payer (sponsor). "
                      "This is NOT a vulnerability.")
        else:
            reason = "Sponsored transaction succeeded; gas covered by sponsor."
    else:
        payer = "sender"
        reason = "Self-paid transaction; sender pays gas, sponsor quota untouched."

    return {
        "hash": receipt.get("hash"),
        "status": status,
        "payer": payer,
        "gas_used": gas_used,
        "quota_consumed_gas": quota_consumed,
        "quota_before": quota_before,
        "quota_after": quota_after,
        "summary": (f"{receipt.get('hash', 'unknown hash')}: {status}, "
                    f"gas used {gas_used}, paid by {payer}"
                    + (f", quota consumed {quota_consumed} gas"
                       if quota_consumed is not None else "") + f". {reason}"),
        "reason": reason,
    }
