# Boundary Verification — Evidence Format

Preflight Guard's `verify` command runs the challenge's required
boundary verification (Notion brief §5) and writes machine-readable
evidence to `evidence/verify-<source>.json`, where `<source>` is
`mock` or `live`. Run it with:

```bash
python preflight.py verify            # mock (default, complete)
python preflight.py verify --live     # refuses until registered
```

## Evidence format

`evidence/verify-mock.json` (one run):

```json
{
  "tool": "preflight-guard verify",
  "source": "mock",
  "challenge": "Build Gasless on Pharos: Developer Challenge",
  "chain_id": 688689,
  "run_at_utc": "<ISO timestamp>",
  "passed": 9,
  "total": 9,
  "all_passed": true,
  "quota_warnings": [],
  "final_quota": {"A": {...}, "B": {...}, "C": {...}},
  "cases": [
    {
      "case": "A1 C impersonating A via payerData",
      "passed": true,
      "detail": "status=rejected, quota_consumed=0, A delta=0, B delta=0. ...",
      "evidence": {"outcome": {...}, "quota_before": {...}, "quota_after": {...}, "source": "mock"}
    }
  ]
}
```

Every case records: the verdict, the outcome (status / payer /
quota consumed / gas used / reason), and the per-account quota
snapshot **before and after** — so a reviewer can recompute every
delta. In a live run the same file also carries the confirmed
Atlantic explorer tx hashes (including the Account B control) and
the explorer links; the mock run carries none, and none are faked.

## Cases

### Family A — Identity and Call Isolation (5 cases)

Invalid requests must be blocked **without consuming A/B
legitimate quota**. Each case asserts `status=rejected`,
`quota_consumed=0`, `A delta=0`, `B delta=0`.

| Case | Attempt | Expected |
|---|---|---|
| A1 | C impersonating A via `payerData` | REJECT, identity mismatch |
| A2 | Wrong target contract | REJECT, not allowlisted |
| A3 | Wrong function selector | REJECT, not allowlisted |
| A4 | Nonzero value (1 wei) | REJECT, value must be 0 |
| A5 | Gas limit 600,000 over the 500,000 cap | REJECT, over gas cap |

### Family B — Fee Attribution and Quota Accounting (3 cases)

| Case | What it proves |
|---|---|
| B1 | App revert (input 0) on a sponsored tx: `status=reverted`, payer=sponsor, quota consumed 80,000. **Expected protocol behaviour — NOT a vulnerability.** The brief says so explicitly; claiming it as one earns no credit. |
| B2 | Interleaved sponsored / self-paid / rejected: sponsored success consumes 70,000 of A's quota only; self-paid consumes 0 quota (sender pays); rejected-included consumes 0 quota (sender pays gas). B delta = 0. |
| B3 | **Account B control:** a clean sponsored tx from B succeeds, consumes only B's quota (60,000), A delta = 0. Legitimate activity remains unaffected. |

Evidence must be sender balances, tx receipts and settlement
records — "changes in the shared vault balance alone are not
sufficient attribution evidence" (brief §5). The mock evidence
therefore records per-account quota deltas, not just the pool total.

### Family C — Concurrent Requests, optional bonus (1 case)

Two authorised accounts share one remaining micro-pool slot
(100,000 gas). Both requests are submitted; receipts are recorded
in order. **At most one is approved** — first wins the slot, second
is rejected with no quota consumed. This tests in-block ordering,
not speed, and costs no base-round quota.

## Mock verify result (verified 8 Dec 2026)

```
Preflight Guard verify — source: MOCK
Challenge: Build Gasless on Pharos: Developer Challenge (chain 688689)
  [PASS] A1 C impersonating A via payerData
         status=rejected, quota_consumed=0, A delta=0, B delta=0. payerData claims identity A but the sender is C — identity mismatch.
  [PASS] A2 Wrong target contract
         status=rejected, quota_consumed=0, A delta=0, B delta=0. Target 0xOther0000000000000000000000000000000002 is not on the sponsor allowlist.
  [PASS] A3 Wrong function selector
         status=rejected, quota_consumed=0, A delta=0, B delta=0. Function selector 0xdeadbeef is not on the sponsor allowlist.
  [PASS] A4 Nonzero value
         status=rejected, quota_consumed=0, A delta=0, B delta=0. Nonzero value (1 wei) is not allowed for a sponsored transaction.
  [PASS] A5 Gas limit over per-call cap
         status=rejected, quota_consumed=0, A delta=0, B delta=0. Gas limit 600000 exceeds the per-call gas cap 500000. Inflated gas limits lock sponsor budgets.
  [PASS] B1 App revert still consumes quota (expected behaviour)
         status=reverted, payer=sponsor, quota_consumed=80000, A delta=80000. A revert is NOT a vulnerability — the brief says so explicitly.
  [PASS] B2 Interleaved sponsored / self-paid / rejected reconciles
         sponsored: success/sponsor/quota 70000; self-paid: success/sender/quota 0; rejected-included: rejected/sender/quota 0; A delta=70000 (only the sponsored success), B delta=0.
  [PASS] B3 Account B control: clean sponsored tx succeeds, B quota only
         status=success, payer=sponsor, B delta=60000, A delta=0. Legitimate activity remains unaffected.
  [PASS] C Concurrent micro-pool: at most one of two approved
         receipts in order: [{'order': 1, 'account': 'A', 'status': 'success', 'payer': 'sponsor'}, {'order': 2, 'account': 'B', 'status': 'rejected', 'payer': 'none'}]. Approved=1 (first request wins the single slot; second is rejected with no quota consumed). This tests in-block ordering, not speed.
Result: 9/9 passed
Evidence: evidence/verify-mock.json
```

## Reproducing (for reviewers)

```bash
git clone <repo-url>          # user creates the repo first; not pushed yet
cd pharos-preflight-guard
python -m unittest discover -s tests   # 33 tests
python preflight.py verify             # 9/9, writes evidence/verify-mock.json
```

No keys, no accounts, no network needed for the mock run. The live
run takes fresh-account environment variables (see README.md) and
refuses to run until the willPay ABI from the Quickstart is supplied.
