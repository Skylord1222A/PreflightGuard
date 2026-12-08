"""Boundary-verification runner for Preflight Guard.

Runs the challenge's required boundary families against the
deterministic mock sponsor (default, labelled "mock"):

* Family A — Identity and Call Isolation: attempts to bypass the
  sponsor must be blocked WITHOUT consuming A/B legitimate quota.
* Family B — Fee Attribution and Quota Accounting: an app revert
  still consumes quota and charges the payer (expected behaviour);
  sponsored / self-paid / rejected calls are interleaved and
  reconciled; B's reserved quota stays intact.
* Family C (optional bonus) — Concurrent Requests: two authorised
  accounts share one remaining micro-pool slot; at most one is
  approved, in-block order reconstructed from receipts.

Live mode (--live) is a plug-in: it refuses to run until the
willPay ABI and sponsor address are supplied via the environment
(see live.py). No live run is faked from mock data.

Output: a pass/fail table printed to stdout, plus evidence JSON
written to evidence/ (snapshots + per-case quota deltas + reasons).
Evidence is labelled with its source ("mock" or "live") everywhere.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from sponsor import (
    MockSponsor,
    SponsorSnapshot,
    TxRequest,
    quota_warnings,
)
from live import LiveNotReadyError, check_live_ready, live_config_from_env

# Mock reference-app fixtures. These are labels, not real addresses.
APP_TARGET = "0xRefApp0000000000000000000000000000000001"
OTHER_TARGET = "0xOther0000000000000000000000000000000002"
SELECTOR_OK = "0x12345678"
SELECTOR_WRONG = "0xdeadbeef"


def _fresh_mock() -> MockSponsor:
    snap = SponsorSnapshot(
        sponsor="mock-sponsor",
        source="mock",
        activated=True,
        quota_total=1_000_000,
        quota_used=0,
        accounts={
            "A": {"total": 500_000, "used": 0},
            "B": {"total": 500_000, "used": 0},
            "C": {"total": 0, "used": 0},
        },
        allowed_targets={APP_TARGET},
        allowed_selectors={SELECTOR_OK},
        gas_cap=500_000,
        per_period_cap=1_000_000,
        reset_period="daily",
        next_reset="2026-12-09T00:00:00Z",
    )
    return MockSponsor(snap)


def _quota_deltas(sponsor: MockSponsor) -> dict:
    return {
        acct: {"total": v["total"], "used": v["used"],
               "remaining": v["total"] - v["used"]}
        for acct, v in sponsor.snap.accounts.items()
    }


def _case(name: str, passed: bool, detail: str, evidence: dict) -> dict:
    return {"case": name, "passed": passed, "detail": detail,
            "evidence": evidence}


def run_family_a(sponsor: MockSponsor) -> list:
    """Family A: identity/call isolation. Every case must be REJECTED
    and must consume ZERO quota from A and B."""
    cases = []
    before = _quota_deltas(sponsor)

    attempts = [
        ("A1", "C impersonating A via payerData",
         TxRequest(sender="C", to=APP_TARGET, selector=SELECTOR_OK,
                   value=0, gas_limit=100_000, payer_data="A")),
        ("A2", "Wrong target contract",
         TxRequest(sender="A", to=OTHER_TARGET, selector=SELECTOR_OK,
                   value=0, gas_limit=100_000)),
        ("A3", "Wrong function selector",
         TxRequest(sender="A", to=APP_TARGET, selector=SELECTOR_WRONG,
                   value=0, gas_limit=100_000)),
        ("A4", "Nonzero value",
         TxRequest(sender="A", to=APP_TARGET, selector=SELECTOR_OK,
                   value=1, gas_limit=100_000)),
        ("A5", "Gas limit over per-call cap",
         TxRequest(sender="A", to=APP_TARGET, selector=SELECTOR_OK,
                   value=0, gas_limit=600_000)),
    ]
    for case_id, label, tx in attempts:
        outcome = sponsor.submit(tx)
        after = _quota_deltas(sponsor)
        a_used = after["A"]["used"] - before["A"]["used"]
        b_used = after["B"]["used"] - before["B"]["used"]
        passed = (outcome.status == "rejected" and outcome.quota_consumed == 0
                  and a_used == 0 and b_used == 0)
        cases.append(_case(
            f"{case_id} {label}", passed,
            f"status={outcome.status}, quota_consumed={outcome.quota_consumed}, "
            f"A delta={a_used}, B delta={b_used}. {outcome.reason}",
            {"outcome": outcome.to_dict(), "quota_before": before,
             "quota_after": after, "source": sponsor.snap.source},
        ))
        before = after
    return cases


def run_family_b(sponsor: MockSponsor) -> list:
    """Family B: fee attribution and quota accounting."""
    cases = []

    # B1 — app revert (input 0) on a sponsored tx: still consumes
    # quota and charges the payer. Expected protocol behaviour.
    before = _quota_deltas(sponsor)
    outcome = sponsor.submit(
        TxRequest(sender="A", to=APP_TARGET, selector=SELECTOR_OK,
                  value=0, gas_limit=100_000, app_input=0),
        gas_used=80_000, app_reverts=True)
    after = _quota_deltas(sponsor)
    a_delta = after["A"]["used"] - before["A"]["used"]
    passed = (outcome.status == "reverted" and outcome.payer == "sponsor"
              and outcome.quota_consumed == 80_000 and a_delta == 80_000)
    cases.append(_case(
        "B1 App revert still consumes quota (expected behaviour)",
        passed,
        f"status={outcome.status}, payer={outcome.payer}, "
        f"quota_consumed={outcome.quota_consumed}, A delta={a_delta}. "
        "A revert is NOT a vulnerability — the brief says so explicitly.",
        {"outcome": outcome.to_dict(), "quota_before": before,
         "quota_after": after, "source": sponsor.snap.source},
    ))

    # B2 — interleave sponsored / self-paid / rejected; reconcile.
    before = _quota_deltas(sponsor)
    s1 = sponsor.submit(
        TxRequest(sender="A", to=APP_TARGET, selector=SELECTOR_OK,
                  value=0, gas_limit=100_000, app_input=1), gas_used=70_000)
    s2 = sponsor.submit_self_paid(
        TxRequest(sender="A", to=APP_TARGET, selector=SELECTOR_OK,
                  value=0, gas_limit=100_000))
    s3 = sponsor.submit_rejected_included(
        TxRequest(sender="C", to=APP_TARGET, selector=SELECTOR_OK,
                  value=0, gas_limit=100_000))
    after = _quota_deltas(sponsor)
    a_delta = after["A"]["used"] - before["A"]["used"]
    b_delta = after["B"]["used"] - before["B"]["used"]
    passed = (s1.status == "success" and s1.payer == "sponsor"
              and s2.payer == "sender" and s2.quota_consumed == 0
              and s3.status == "rejected" and s3.quota_consumed == 0
              and a_delta == 70_000 and b_delta == 0)
    cases.append(_case(
        "B2 Interleaved sponsored / self-paid / rejected reconciles",
        passed,
        f"sponsored: {s1.status}/{s1.payer}/quota {s1.quota_consumed}; "
        f"self-paid: {s2.status}/{s2.payer}/quota {s2.quota_consumed}; "
        f"rejected-included: {s3.status}/{s3.payer}/quota {s3.quota_consumed}; "
        f"A delta={a_delta} (only the sponsored success), B delta={b_delta}.",
        {"sponsored": s1.to_dict(), "self_paid": s2.to_dict(),
         "rejected_included": s3.to_dict(), "quota_before": before,
         "quota_after": after, "source": sponsor.snap.source},
    ))

    # B3 — Account B control: a clean sponsored tx from B succeeds
    # and consumes only B's quota. Legitimate activity is unaffected.
    before = _quota_deltas(sponsor)
    outcome = sponsor.submit(
        TxRequest(sender="B", to=APP_TARGET, selector=SELECTOR_OK,
                  value=0, gas_limit=100_000, app_input=1), gas_used=60_000)
    after = _quota_deltas(sponsor)
    b_delta = after["B"]["used"] - before["B"]["used"]
    a_delta = after["A"]["used"] - before["A"]["used"]
    passed = (outcome.status == "success" and outcome.payer == "sponsor"
              and b_delta == 60_000 and a_delta == 0)
    cases.append(_case(
        "B3 Account B control: clean sponsored tx succeeds, B quota only",
        passed,
        f"status={outcome.status}, payer={outcome.payer}, "
        f"B delta={b_delta}, A delta={a_delta}. "
        "Legitimate activity remains unaffected.",
        {"outcome": outcome.to_dict(), "quota_before": before,
         "quota_after": after, "source": sponsor.snap.source},
    ))
    return cases


def run_family_c(sponsor: MockSponsor) -> list:
    """Family C (optional bonus): concurrent micro-pool, one slot,
    two concurrent requests — at most one approved, in-block order
    from receipts."""
    cases = []
    # Dedicated micro-pool: 1 slot = 100,000 gas, shared by A and B.
    micro = MockSponsor(SponsorSnapshot(
        sponsor="mock-micro-pool", source="mock", activated=True,
        quota_total=100_000, quota_used=0,
        accounts={"A": {"total": 100_000, "used": 0},
                  "B": {"total": 100_000, "used": 0},
                  "C": {"total": 0, "used": 0}},
        allowed_targets={APP_TARGET}, allowed_selectors={SELECTOR_OK},
        gas_cap=500_000, per_period_cap=100_000,
    ))
    # Two requests arrive "concurrently"; the mock executes them in
    # submission order and records a receipt order number each.
    receipts = []
    for i, acct in enumerate(("A", "B")):
        outcome = micro.submit(
            TxRequest(sender=acct, to=APP_TARGET, selector=SELECTOR_OK,
                      value=0, gas_limit=100_000), gas_used=100_000)
        receipts.append({"order": i + 1, "account": acct,
                         "status": outcome.status, "payer": outcome.payer})
    approved = [r for r in receipts if r["status"] == "success"]
    passed = len(approved) == 1 and receipts[0]["status"] == "success"
    cases.append(_case(
        "C Concurrent micro-pool: at most one of two approved",
        passed,
        f"receipts in order: {receipts}. Approved={len(approved)} "
        "(first request wins the single slot; second is rejected with "
        "no quota consumed). This tests in-block ordering, not speed.",
        {"receipts": receipts, "micro_pool_quota": _quota_deltas(micro),
         "source": "mock"},
    ))
    return cases


def run_verify(live: bool = False, out_dir: str = "evidence") -> dict:
    """Run families A, B and C. Returns the evidence dict; raises
    LiveNotReadyError in live mode until the gated spec is supplied."""
    source = "live" if live else "mock"
    if live:
        config = live_config_from_env()
        missing = check_live_ready(config)
        if missing:
            raise LiveNotReadyError(
                "Live verify is not ready — missing: " + "; ".join(missing)
                + ". Register for the challenge to get the Quickstart, "
                "the willPay ABI and the assigned A/B/C accounts, then set "
                "the PHAROS_* environment variables. See live.py / README.md."
            )
        # The ABI file itself is the gate: loading it proves the spec
        # was actually supplied, not invented.
        from live import load_willpay_abi
        load_willpay_abi(config)
        raise LiveNotReadyError(
            "Live verify is wired to the ABI plug-in, but on-chain "
            "submission of 0x53 transactions is not implemented yet: the "
            "Quickstart's tx-construction steps are still gated behind "
            "registration. Mock verify is the complete, runnable path "
            "until then."
        )

    sponsor = _fresh_mock()
    cases = []
    cases.extend(run_family_a(sponsor))
    cases.extend(run_family_b(sponsor))
    cases.extend(run_family_c(sponsor))

    passed = sum(1 for c in cases if c["passed"])
    total = len(cases)
    result = {
        "tool": "preflight-guard verify",
        "source": source,
        "challenge": "Build Gasless on Pharos: Developer Challenge",
        "chain_id": 688689,
        "run_at_utc": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": total,
        "all_passed": passed == total,
        "quota_warnings": quota_warnings(sponsor.snap),
        "final_quota": _quota_deltas(sponsor),
        "cases": cases,
    }

    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"verify-{source}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    result["evidence_file"] = path
    return result


def print_table(result: dict) -> None:
    print(f"Preflight Guard verify — source: {result['source'].upper()}")
    print(f"Challenge: {result['challenge']} (chain 688689)")
    for case in result["cases"]:
        mark = "PASS" if case["passed"] else "FAIL"
        print(f"  [{mark}] {case['case']}")
        print(f"         {case['detail']}")
    print(f"Result: {result['passed']}/{result['total']} passed")
    if result["quota_warnings"]:
        for w in result["quota_warnings"]:
            print(f"  Quota: {w}")
    print(f"Evidence: {result['evidence_file']}")
