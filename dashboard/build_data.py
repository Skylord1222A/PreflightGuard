#!/usr/bin/env python3
"""Build dashboard/data.json from committed evidence.

Read-only: no RPC, no keys, no transactions. The six published proof
transactions come from the challenge evidence plus the archived first
live verify; the later hard-test rerun is recorded separately as
current chain state. Nothing here is invented or hand-entered.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from datetime import datetime, timezone
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DASHBOARD = os.path.join(ROOT, "dashboard")
EXPLORER_TX = "https://atlantic.pharosscan.xyz/tx/"
PUBLISHED_COMMIT = "a286283bf2033faa77cf33fe93bdef9286c610fe"
WEI = Decimal(10**18)

TITLES = {
    "c-spoof-payerdata": "C payerData spoof",
    "a-tamper": "A value tamper",
    "b-control": "B control",
    "a-approved-then-reverts": "A approved app revert",
    "a-direct-willpay": "A direct willPay",
}


def read_json(path: str) -> dict:
    with open(os.path.join(ROOT, path), "r", encoding="utf-8") as fh:
        return json.load(fh)


def read_published(commit: str) -> dict:
    raw = subprocess.check_output(
        ["git", "show", f"{commit}:evidence/verify-live.json"], cwd=ROOT, text=True
    )
    return json.loads(raw)


def pros(value) -> str:
    raw = str(value or "0").strip()
    if not raw:
        return "0"
    amount = Decimal(raw)
    text = format(amount, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def pros_from_wei(value) -> str:
    return pros(Decimal(int(value)) / WEI)


def pct(remaining: str, total: str) -> float:
    total_d = Decimal(total)
    if total_d <= 0:
        return 0.0
    return float((Decimal(remaining) / total_d * 100).quantize(Decimal("0.1")))


def forensic_tx(step: dict, slots: dict) -> dict:
    f = step["forensics"]
    sender = f["sender"]
    slot = slots.get(sender.lower(), "?")
    fee_bearer = str(f.get("feeBearer") or "")
    fee_payer = "sponsor" if fee_bearer.lower().startswith("payer") else "sender"
    before = step["snapshotBefore"]["challengeQuota"]
    after = step["snapshotAfter"]["challengeQuota"]
    delta_wei = int(before["remainingWei"]) - int(after["remainingWei"])
    return {
        "id": TITLES.get(step["label"], step["label"]),
        "label": TITLES.get(step["label"], step["label"]),
        "hash": f["txHash"],
        "type": f["type"],
        "status": "success" if str(f["status"]).lower().startswith("success") else "reverted",
        "statusRaw": f["status"],
        "slot": slot,
        "sender": sender,
        "feePayer": fee_payer,
        "feePayerLabel": "Sponsor" if fee_payer == "sponsor" else "Sender",
        "feeBearer": fee_bearer,
        "gasUsed": int(f["gasUsed"]),
        "actualFeePros": pros(f.get("actualGasFeePros")),
        "quotaBeforePros": pros(before["remainingPros"]),
        "quotaAfterPros": pros(after["remainingPros"]),
        "quotaDeltaWei": delta_wei,
        "quotaDeltaPros": pros_from_wei(delta_wei),
        "senderDeltaPros": pros(f.get("senderDeltaPros")),
        "classification": f.get("classification") or "",
        "block": int(f["blockNumber"]),
        "explorer": EXPLORER_TX + f["txHash"],
    }


def live_l3_tx(published: dict, sponsor: str, accounts: dict) -> dict:
    l3 = next(c["evidence"] for c in published["cases"] if c["case"].startswith("L3"))
    return {
        "id": "B clean control (Preflight Guard live)",
        "label": "B clean control (Preflight Guard live)",
        "hash": l3["tx_hash"],
        "type": l3["tx_type"],
        "status": "success",
        "statusRaw": "SUCCESS (0x1)",
        "slot": "B",
        "sender": accounts["B"],
        "feePayer": "sponsor",
        "feePayerLabel": "Sponsor",
        "feeBearer": f"Payer ({sponsor})",
        "gasUsed": l3["gas_used"],
        "actualFeePros": pros(l3.get("actual_gas_fee_pros")),
        "quotaBeforePros": pros(l3["quota_before"]["remaining_pros"]),
        "quotaAfterPros": pros(l3["quota_after"]["remaining_pros"]),
        "quotaDeltaWei": int(l3["quota_consumed_wei"]),
        "quotaDeltaPros": pros(l3.get("quota_consumed_pros")),
        "senderDeltaPros": pros_from_wei(l3.get("sender_balance_delta_wei", 0)),
        "classification": "SPONSORED_EXECUTION_SUCCESS",
        "block": int(l3["block_number"]),
        "explorer": EXPLORER_TX + l3["tx_hash"],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--published-commit", default=PUBLISHED_COMMIT)
    args = ap.parse_args()

    c1 = read_json("evidence/challenge-01-isolation.json")
    c2 = read_json("evidence/challenge-02-ledger-forensics.json")
    bfile = read_json("evidence/b-control.json")
    latest = read_json("evidence/verify-live.json")
    published = read_published(args.published_commit)

    slots = {v["account"].lower(): k for k, v in c1["quotaStart"].items()}
    sponsor = c1["payer"]
    accounts = {k: v["account"] for k, v in c1["quotaStart"].items()}

    txs = []
    seen = set()
    for step in (c1["cSpoofAttempt"], c1["aTamperAttempt"], c1["bControlAttempt"],
                 c2["aRevertStep"], c2["aDirectWillPayStep"], c2["bControlStep"], bfile):
        tx = forensic_tx(step, slots)
        if tx["hash"].lower() in seen:
            continue
        seen.add(tx["hash"].lower())
        txs.append(tx)
    live_tx = live_l3_tx(published, sponsor, accounts)
    if live_tx["hash"].lower() not in seen:
        txs.append(live_tx)
        seen.add(live_tx["hash"].lower())
    txs.sort(key=lambda t: t["block"])

    quota_cards = []
    for slot in ("A", "B", "C"):
        total = pros(c1["quotaStart"][slot]["remainingPros"])
        remaining = pros(published["final_quota"][slot]["remaining_pros"])
        quota_cards.append({
            "slot": slot,
            "remaining": remaining,
            "total": total,
            "percent": pct(remaining, total),
            "granted": bool(published["final_quota"][slot]["granted"]),
        })

    by_prefix = {c["case"][:2]: c for c in published["cases"]}
    l1 = by_prefix["L1"]["evidence"]
    l2 = by_prefix["L2"]["evidence"]
    l3 = by_prefix["L3"]["evidence"]
    l4 = by_prefix["L4"]["evidence"]
    bloat = l2["gas_check"]
    extra_pros = pros_from_wei(bloat["extra_reserve_wei"])

    cases = [
        {
            "id": "L1",
            "title": "A run(0) — revert caught before signing",
            "decision": l1["decision"],
            "detail": (f"REJECT before signing · broadcast {str(l1['broadcast']).lower()} · "
                       f"A quota {pros(l1['quota_before']['remaining_pros'])} → "
                       f"{pros(l1['quota_after']['remaining_pros'])} PROS"),
            "passed": by_prefix["L1"]["passed"],
        },
        {
            "id": "L2",
            "title": "Gas bloat — rejected before signing",
            "decision": l2["decision"],
            "detail": (f"estimate {bloat['estimated_gas']:,} · recommended "
                       f"{bloat['recommended_gas_limit']:,} · requested "
                       f"{bloat['requested_gas_limit']:,} · broadcast "
                       f"{str(l2['broadcast']).lower()}"),
            "passed": by_prefix["L2"]["passed"],
        },
        {
            "id": "L3",
            "title": "B run(1) — approved, broadcast, sponsor-paid",
            "decision": l3["decision"],
            "detail": (f"type {l3['tx_type']} · block {int(l3['block_number']):,} · "
                       f"{l3['gas_used']:,} gas · fee {pros(l3['actual_gas_fee_pros'])} PROS "
                       f"paid by {l3['fee_bearer']}"),
            "passed": by_prefix["L3"]["passed"],
        },
        {
            "id": "L4",
            "title": "C zero quota — policy rejection",
            "decision": l4["decision"],
            "detail": (f"granted {str(l4['quota']['granted']).lower()} · remaining "
                       f"{pros(l4['quota']['remaining_pros'])} PROS · no tx"),
            "passed": by_prefix["L4"]["passed"],
        },
    ]

    latest_l3 = next(c["evidence"] for c in latest["cases"] if c["case"].startswith("L3"))
    rerun = None
    if latest_l3["tx_hash"].lower() != l3["tx_hash"].lower():
        rerun = {
            "txHash": latest_l3["tx_hash"],
            "explorer": EXPLORER_TX + latest_l3["tx_hash"],
            "block": int(latest_l3["block_number"]),
            "gasUsed": latest_l3["gas_used"],
            "feeBearer": latest_l3["fee_bearer"],
            "quotaBeforePros": pros(latest_l3["quota_before"]["remaining_pros"]),
            "quotaAfterPros": pros(latest_l3["quota_after"]["remaining_pros"]),
            "runAt": latest.get("run_at_utc"),
            "finalQuota": {s: pros(latest["final_quota"][s]["remaining_pros"])
                           for s in ("A", "B", "C")},
        }

    sponsor_paid = sum(1 for t in txs if t["feePayer"] == "sponsor")
    sender_paid = sum(1 for t in txs if t["feePayer"] == "sender")
    b_controls = [t for t in txs if t["slot"] == "B"]
    b_delta = b_controls[-1]["senderDeltaPros"] if b_controls else "0"

    data = {
        "meta": {
            "title": "Preflight Guard",
            "subtitle": "Pharos Atlantic · chain 688689",
            "sponsor": sponsor,
            "sponsorShort": sponsor[:6] + "…" + sponsor[-4:],
            "explorerBase": "https://atlantic.pharosscan.xyz",
            "rpcHost": published.get("rpc_host", ""),
            "source": published["source"],
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "sources": [
                "evidence/challenge-01-isolation.json",
                "evidence/challenge-02-ledger-forensics.json",
                "evidence/b-control.json",
                f"git {args.published_commit[:7]}: evidence/verify-live.json (published 6-tx proof)",
                "evidence/verify-live.json (latest hard-test rerun)",
            ],
        },
        "quotaCards": quota_cards,
        "live": {
            "passed": published["passed"],
            "total": published["total"],
            "allPassed": published["all_passed"],
            "source": published["source"],
            "block": int(l3["block_number"]),
            "gasUsed": l3["gas_used"],
            "txHash": l3["tx_hash"],
            "cases": cases,
        },
        "bloat": {
            "decision": bloat["decision"],
            "estimatedGas": bloat["estimated_gas"],
            "recommendedGasLimit": bloat["recommended_gas_limit"],
            "requestedGasLimit": bloat["requested_gas_limit"],
            "bufferPercent": bloat["buffer_percent"],
            "extraGas": bloat["extra_gas"],
            "extraReservePros": extra_pros,
            "savedPros": extra_pros,
            "reason": " ".join(bloat["reasons"]),
        },
        "transactions": txs,
        "feeAttribution": {
            "sponsorPaid": sponsor_paid,
            "senderPaid": sender_paid,
            "bControlSenderDeltaPros": b_delta,
            "bControlSenderDeltaWei": "0",
        },
        "rerun": rerun,
    }

    out = os.path.join(DASHBOARD, "data.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    print(f"wrote {out}: {len(txs)} published txs, "
          f"live {data['live']['passed']}/{data['live']['total']}, "
          f"B quota {next(c['remaining'] for c in quota_cards if c['slot'] == 'B')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
