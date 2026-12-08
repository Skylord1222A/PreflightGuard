# Preflight Guard

**Track 2 entry — "Build Gasless on Pharos: Developer Challenge" (7–17 Dec 2026, Pharos Atlantic Testnet, chain 688689)**

A pre-broadcast guard, receipt parser and pool monitor for Pharos
sponsored transactions (type `0x53`). Python stdlib only — no
dependencies, no build step.

## The problem it solves

A sponsored transaction on Pharos is a blind bet today. You sign a
gasless `0x53` transaction and send it, and only afterwards do you
find out:

- it was **rejected** — and you don't know why (wrong selector? over
  the gas cap? not activated? quota gone?)
- it **reverted in the app** — and the sponsor still paid, and your
  quota was still consumed, even though nothing happened
- a bad actor **drained the sponsor's quota** with junk requests, and
  the sponsor got no warning before the pool ran dry
- and looking at the receipt, you can't tell **who actually paid** —
  the sponsor, or you

There is no tool in Pharos's public docs or examples repo that
answers any of that before you broadcast. Preflight Guard does.

## Commands

```bash
# Predict APPROVE / REJECT before broadcast, and who would pay
python preflight.py check --from A \
  --to 0xRefApp0000000000000000000000000000000001 \
  --selector 0x12345678 --value 0 --gas-limit 100000 \
  --snapshot examples/sponsor-example.json

# Same, with no snapshot file (flags configure the guard)
python preflight.py check --from A --to <target> --selector 0x12345678

# Parse a receipt and state who paid, in plain English
python preflight.py receipts --file examples/receipt-revert.json

# Snapshot a sponsor pool; warns below 20% remaining and at 0
python preflight.py quota --snapshot examples/sponsor-example.json

# Boundary verification, families A + B + C (mock mode, default)
python preflight.py verify

# Also runnable as a module:
python -m preflight verify
```

`check` exits 0 on APPROVE and 1 on REJECT. `quota` exits 1 when
the pool is exhausted. `verify` exits 0 only when every case passes.

### What `check` flags

Not activated · expired · quota exhausted (account or pool) · wrong
target · wrong selector · `payerData` identity mismatch · nonzero
value · gas limit over the per-call cap · gas limit over remaining
quota. Every rejection carries a plain-English reason, and a
rejected request consumes **no** quota.

### Fee rules (from the challenge brief — see VERIFY.md)

- Approved sponsored tx: gas covered by the **sponsor**, quota consumed.
- Application-level revert (e.g. reference app receiving input 0):
  **still consumes quota and charges the payer**. This is expected
  protocol behaviour, **not** a vulnerability.
- Rejected tx included on-chain: gas **may** be charged to the sender.
- Rejected before broadcast: nothing is charged.
- Self-paid call: sender pays, sponsor quota untouched.

## Mock vs live

**Mock is the default and the complete, runnable path.** The mock
sponsor is deterministic (pure arithmetic, no chain, no randomness),
so a verify run is reproducible byte for byte. Every mock output is
labelled `"source": "mock"` — mock evidence is never labelled live
(there is a test for that).

**Live mode is a plug-in, not a fake.** `verify --live` (and any
future live `check`) reads configuration from environment variables
only — see `live.py`:

| Variable | Meaning |
|---|---|
| `PHAROS_RPC_URL` | Atlantic RPC (default: public Atlantic RPC) |
| `SPONSOR_ADDRESS` | Assigned TargetedSponsor address |
| `PHAROS_EXPLORER_URL` | Explorer base URL |
| `PHAROS_WILLPAY_ABI_PATH` | Path to the willPay ABI JSON from the Quickstart |
| `PHAROS_QUOTA_FUNCTION` | Sponsor quota view function name, if one exists |
| `ACCOUNT_A_ADDRESS` / `ACCOUNT_B_ADDRESS` / `ACCOUNT_C_ADDRESS` | Assigned A/B/C addresses |

Live mode **refuses to run** until the willPay ABI is supplied.
No private keys are ever read, printed or stored.

## Honest limits

- Preflight Guard **cannot change the protocol rule** that an
  included app revert still consumes quota and charges the payer.
  It can only warn you before you send a tx likely to revert, and
  prove afterwards that it happened.
- The **8-field `PaymentContext` definition and the `willPay` ABI
  are NOT in the public docs** (verified 8 Dec 2026) and are not
  invented here. They are gated behind registration (Quickstart).
  Until registration hands them over, live mode refuses to run —
  by design.
- Quota is accounted in **gas units**, so every number is auditable
  from a receipt (`gas_used`) without inventing a PHRS price.
- The only real contract addresses in this repo are the two sponsor
  contracts named in the field-check report: warmup
  `0x0873E89858D3B08da1B7Bd63a8846a12FfdB1356` and core
  `0x78e4F60a08118F57b63f063bAC296cC38a4adA66`. Everything else is a
  labelled mock fixture. No fake tx hashes, no fake explorer links.

## Files

| File | What it is |
|---|---|
| `preflight.py` | CLI entry point (`check`, `receipts`, `quota`, `verify`) |
| `sponsor.py` | Guard logic, deterministic mock sponsor, receipt parser |
| `live.py` | Live Atlantic adapter — plug-in point, refuses until ready |
| `verify.py` | Boundary-verification runner (families A, B, C) |
| `tests/` | Unit tests (33) — guard rules, fees, quota, verify, mock labelling |
| `examples/` | Sponsor snapshot + two receipt examples (all mock) |
| `evidence/` | Output of `verify` runs (`verify-mock.json`) |
| `VERIFY.md` | Boundary evidence format and case list |
| `SUBMISSION.md` | Challenge submission checklist |

## Tests

```bash
python -m unittest discover -s tests
# 33 tests, all passing (verified 8 Dec 2026)
```

## Challenge

- Details (Notion):
  https://daffy-helicona-72b.notion.site/Build-Gasless-on-Pharos-Developer-Challenge-42be6346f1e880538bc4d1da4389ca72
- Atlantic Testnet: chain 688689, RPC
  https://atlantic.dplabs-internal.com, explorer
  https://atlantic.pharosscan.xyz
- Prize: 1,500 PROS total, top 5 (500/400/300/200/100). At the
  CoinGecko price checked 8 Dec 2026 ($0.5869), 1st ≈ $293.
- Judging (three unweighted lines): practical engineering value,
  boundary verification, reproducibility.

## Licence

MIT — see `LICENSE`.
