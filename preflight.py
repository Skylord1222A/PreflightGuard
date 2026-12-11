#!/usr/bin/env python3
"""Preflight Guard — Track 2 CLI for the Build Gasless on Pharos
Developer Challenge (7-17 Dec 2026, Atlantic Testnet, chain 688689).

A pre-broadcast guard, receipt parser and pool monitor for Pharos
sponsored transactions (type 0x53). It answers, BEFORE you broadcast:

* will this sponsored tx be approved or rejected, and why?
* who would pay if it were sent — sponsor or sender?
* is the sponsor pool about to run dry?

Usage (Python stdlib only, no dependencies, no build step):

    python preflight.py check --from A --to <target> --selector 0x12345678 \
        --value 0 --gas-limit 100000 --snapshot sponsor.json
    python preflight.py receipts --file receipt.json
    python preflight.py quota --snapshot sponsor.json
    python preflight.py verify            # mock mode (default)
    python preflight.py verify --live     # live Atlantic check/sign/broadcast

Snapshots are JSON files describing a sponsor pool; see
examples/sponsor-example.json. In mock mode every output is labelled
"mock". Live mode (live_tx.py) is a full end-to-end run: policy
check, target simulation, gas sizing, 0x53 signing, broadcast,
receipt parse and quota readback. It reads configuration — including
the A/B/C keys — from the process environment only, sends at most one
transaction (the B control), and never prints or stores a key. The
8-field PaymentContext is implemented from the challenge starter kit,
not invented here.
"""

from __future__ import annotations

import argparse
import json
import sys

from sponsor import (
    GuardDecision,
    SponsorSnapshot,
    TxRequest,
    check_tx,
    parse_receipt,
    quota_warnings,
)
from verify import print_table, run_verify
from live import LiveNotReadyError


def load_snapshot(path: str) -> SponsorSnapshot:
    with open(path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    return SponsorSnapshot(
        sponsor=raw.get("sponsor", "mock-sponsor"),
        source=raw.get("source", "mock"),
        activated=raw.get("activated", True),
        quota_total=int(raw.get("quota_total", 1_000_000)),
        quota_used=int(raw.get("quota_used", 0)),
        accounts=raw.get("accounts", {}),
        allowed_targets=set(raw.get("allowed_targets", [])),
        allowed_selectors=set(raw.get("allowed_selectors", [])),
        gas_cap=int(raw.get("gas_cap", 500_000)),
        per_period_cap=int(raw.get("per_period_cap", 1_000_000)),
        expires_at=raw.get("expires_at"),
        expired=bool(raw.get("expired", False)),
        reset_period=raw.get("reset_period", "daily"),
        next_reset=raw.get("next_reset"),
    )


def cmd_check(args) -> int:
    snap = load_snapshot(args.snapshot) if args.snapshot else SponsorSnapshot(
        source="mock",
        allowed_targets={args.to} if args.allow_target else set(),
        allowed_selectors={args.selector} if args.allow_selector else set(),
    )
    # When no snapshot file is given, the guard is configured from the
    # flags so a single tx can be checked with no setup at all.
    if not args.snapshot:
        snap.allowed_targets = {args.to}
        snap.allowed_selectors = {args.selector}
    tx = TxRequest(
        sender=args.sender, to=args.to, selector=args.selector,
        value=args.value, gas_limit=args.gas_limit,
        payer_data=args.payer_data, app_input=args.app_input,
    )
    decision: GuardDecision = check_tx(tx, snap)
    out = {
        "source": snap.source,
        "decision": decision.decision,
        "payer_if_sent": decision.payer_if_sent,
        "estimated_quota_cost_gas": decision.estimated_quota_cost,
        "reasons": decision.reasons,
        "quota_remaining_gas": snap.quota_remaining,
    }
    print(json.dumps(out, indent=2))
    print(f"{decision.decision} — payer if sent: {decision.payer_if_sent}. "
          + " ".join(decision.reasons))
    return 0 if decision.decision == "APPROVE" else 1


def cmd_receipts(args) -> int:
    if args.file:
        with open(args.file, "r", encoding="utf-8") as fh:
            receipt = json.load(fh)
    else:
        receipt = json.loads(args.json)
    parsed = parse_receipt(receipt)
    print(json.dumps(parsed, indent=2))
    print(parsed["summary"])
    return 0


def cmd_quota(args) -> int:
    snap = load_snapshot(args.snapshot) if args.snapshot else SponsorSnapshot(source="mock")
    remaining = snap.quota_remaining
    pct = (100.0 * remaining / snap.quota_total) if snap.quota_total else 0.0
    out = {
        "source": snap.source,
        "sponsor": snap.sponsor,
        "quota_total_gas": snap.quota_total,
        "quota_used_gas": snap.quota_used,
        "quota_remaining_gas": remaining,
        "remaining_pct": round(pct, 1),
        "reset_period": snap.reset_period,
        "next_reset": snap.next_reset,
        "accounts": {
            acct: {"total": v["total"], "used": v["used"],
                   "remaining": v["total"] - v["used"]}
            for acct, v in snap.accounts.items()
        },
        "warnings": quota_warnings(snap),
    }
    print(json.dumps(out, indent=2))
    if out["warnings"]:
        for w in out["warnings"]:
            print(w)
    else:
        print(f"Quota OK: {remaining} of {snap.quota_total} gas remaining ({pct:.1f}%).")
    return 0 if remaining > 0 else 1


def cmd_verify(args) -> int:
    try:
        result = run_verify(live=args.live)
    except LiveNotReadyError as exc:
        print(f"Live mode not ready: {exc}", file=sys.stderr)
        return 2
    print_table(result)
    return 0 if result["all_passed"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="preflight",
        description="Preflight Guard: pre-broadcast guard for Pharos "
                    "sponsored (0x53) transactions.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check", help="Predict APPROVE/REJECT for a tx before broadcast.")
    p.add_argument("--from", dest="sender", default="A", help="Sender account label (A, B or C).")
    p.add_argument("--to", required=True, help="Target contract address.")
    p.add_argument("--selector", required=True, help="Function selector, e.g. 0x12345678.")
    p.add_argument("--value", type=int, default=0, help="Native value in wei (must be 0).")
    p.add_argument("--gas-limit", type=int, default=100_000)
    p.add_argument("--payer-data", default=None, help="Identity claimed in payerData, if any.")
    p.add_argument("--app-input", type=int, default=None, help="Reference-app input (0 reverts).")
    p.add_argument("--snapshot", default=None, help="Sponsor snapshot JSON file.")
    p.add_argument("--allow-target", action="store_true", help="(no-snapshot mode) allowlist --to.")
    p.add_argument("--allow-selector", action="store_true", help="(no-snapshot mode) allowlist --selector.")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("receipts", help="Parse a receipt and state who paid.")
    p.add_argument("--file", default=None, help="Receipt JSON file.")
    p.add_argument("--json", default=None, help="Receipt JSON string.")
    p.set_defaults(func=cmd_receipts)

    p = sub.add_parser("quota", help="Snapshot a sponsor pool and warn when low.")
    p.add_argument("--snapshot", default=None, help="Sponsor snapshot JSON file.")
    p.set_defaults(func=cmd_quota)

    p = sub.add_parser("verify", help="Run boundary verification families A, B and C.")
    p.add_argument("--live", action="store_true", help="Live Atlantic run (sends one B control).")
    p.set_defaults(func=cmd_verify)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "receipts" and not args.file and not args.json:
        parser.error("receipts needs --file or --json")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
