# Preflight Guard

**Track 2 entry — "Build Gasless on Pharos: Developer Challenge" (7–19 Dec 2026, Pharos Atlantic Testnet, chain 688689)**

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

# Live end-to-end verification on Atlantic: check -> sign -> broadcast
# -> receipt parse -> quota readback (requires PHAROS_RPC_URL and the
# A/B/C keys; sends exactly one clean B transaction, no A probes)
python preflight.py verify --live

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

## Dashboard

Live dashboard: https://skylord1222a.github.io/PreflightGuard/

A static, read-only page renders the proof from committed evidence:

```bash
python dashboard/build_data.py            # regenerate dashboard/data.json
python -m http.server 8000 --directory dashboard
# open http://localhost:8000
```

No RPC, no keys, no transactions. The six-transaction table is the
published proof snapshot (B = 0.00893046 PROS); the later hard-test
rerun is shown in its own panel so neither evidence set is overwritten.

## Mock vs live

**Mock is the default and the complete, runnable path.** The mock
sponsor is deterministic (pure arithmetic, no chain, no randomness),
so a verify run is reproducible byte for byte. Every mock output is
labelled `"source": "mock"` — mock evidence is never labelled live
(there is a test for that).

**Live mode is implemented end-to-end, not a stub.** `verify --live`
performs, in one run: policy check (`checkPayment`), target
simulation (`eth_call` / `eth_estimateGas`), gas sizing, 0x53
signing, broadcast, receipt parsing, and quota readback — see
`live_tx.py`. It is stdlib-only (Keccak-256, RLP, secp256k1 with
RFC 6979), and was checked byte-for-byte against ethers for the
envelope, hash and calldata.

Account roles are enforced by design: **A** is used only for probes
and negative cases (never signed, never broadcast), **B** sends the
single clean control, **C** is a read-only zero-quota check. A live
run sends at most one transaction, from B.

| Variable | Meaning |
|---|---|
| `PHAROS_RPC_URL` | **Required** for live verify (the public default is refused for writes) |
| `PRIVATE_KEY_A` / `PRIVATE_KEY_B` / `PRIVATE_KEY_C` | 32-byte hex keys; may also come from a git-ignored `.env` / `cohort_90.env` |
| `PHAROS_CHALLENGE_SPONSOR` | Optional override (default: the verified ChallengeSponsor) |
| `PHAROS_REFERENCE_APP` | Optional override (default: the verified ReferenceApp) |
| `PHAROS_EXPLORER_URL` | Optional explorer base URL |

Keys are read in-process only. They are never printed, logged,
written to a file, or included in evidence; readiness reports name
missing variables, never values. Shell environment wins over local
env files.

## Live evidence (Atlantic, 11–12 Dec 2026)

Real transactions against ChallengeSponsor
`0xfa219F1493D5ee63cEbC266327E40F0A299D431B` and ReferenceApp
`0x8C8bd92385A2945b1C9Dc3e6E33b4b24E09c0983` (selector `0xa444f5e9`,
gas cap 300,000). The final preflight ran over an Alchemy Atlantic
endpoint: chain 688689, block 34,451,186, gas price 1.0 gwei, and
bytecode present at every configured address.

**ChallengeSponsor quotas (PROS, after the live `verify --live` run):**

| Account | Assigned | Remaining | Granted |
|---|---|---|---|
| A | 0.02 | **0.0185** | yes |
| B | 0.01 | **0.00839569** | yes |
| C | 0 | **0** | no |

**Seven confirmed transactions:**

- C `payerData` spoof — `0x29cc2bf4a03e84562871a1e26d9b758cfa5bb0b97060a9a4b0a076f2c96ff791`
  (`0x53`, reverted, sponsor declined; C paid 0.00002912 PROS own gas, quota stayed 0)
- A value tamper — `0xfa9ebef3cb307a584093cf52a495eae2c3529802c36a6a22b093f19a3caf6c8f`
  (`0x53`, reverted, declined; A paid 0.000027399 PROS, quota untouched)
- B control — `0x1317d78e19624d87f3ccc6262fa1054ba26798f5c540fc4cf6ac2faaedba88a2`
  (`0x53`, success, payer-paid; B paid 0 PROS, quota 0.01 → 0.00946523)
- A approved app revert — `0x78223486b1170ba155dd5dcbfd8c39a32fd213a27c91d82e18ad7f32ee593357`
  (`0x53`, status `0x0`, payer-paid; A paid 0, quota 0.02 → 0.0185; the
  reservation is consumed — expected protocol behaviour)
- A direct `willPay` call — `0x611457ada990374fff233fc506eb0930b23f436dc72214205ed61585f8ccf8a8`
  (`0x2`, success, self-paid; A paid 0.00002995 PROS, quota untouched)
- B clean control (first live run) —
  `0x6d5d33ce0d9022286670a53f4ad5fea588ddc318bcb079f07c9a59b7772f21d6`
  (`0x53`, success, block 34,452,841, gas used 34,266, effective gas
  price 1 gwei; fee payer ChallengeSponsor; B quota
  0.00946523 → 0.00893046, delta 0.00053477 = gasLimit 53,477 × 10 gwei
  reservation; sender balance delta 0)
- **B clean control (hard-test rerun, sent by Preflight Guard)** —
  `0xaad7e656496d04321eb72bf2ae1fef1d896b109f79540cac6fd0e55168f3b6d9`
  (`0x53`, success, block 34,455,214, gas used 34,266, effective gas
  price 1 gwei; fee payer ChallengeSponsor; B quota
  0.00893046 → 0.00839569, delta 0.00053477 = gasLimit 53,477 × 10 gwei
  reservation; sender balance delta 0)

**Live end-to-end run — `python preflight.py verify --live` (12 Dec 2026):**

1. **L1 — A `run(0)` blocked before signing.** Both `eth_call` and
   `eth_estimateGas` revert (reference app rejects input 0), so the
   guard reports REJECT/warn **before any broadcast**: no tx hash,
   0 quota burned, A quota 0.0185 unchanged, A nonce 4/4. (Even though
   `checkPayment` would approve, the simulation gate overrides it.)
2. **L2 — A gas-limit bloat blocked before signing.** estimate
   44,564 gas, recommended 53,477 (+20%), requested 300,000 (the cap):
   REJECT with estimated vs requested shown and 0.00246523 PROS of
   extra reservation identified. No tx, A/B quota unchanged.
3. **L3 — B `run(1)` clean path.** APPROVE → sign → broadcast →
   receipt. The latest tx above: sponsor-paid, status 1, type `0x53`,
   gas used 34,266, actual fee 0.000034266 PROS paid by the sponsor,
   B sender balance delta 0, and quota 0.00893046 → 0.00839569 read
   back before/after the receipt block.
4. **L4 — C zero quota (read-only).** `checkPayment` returns
   `InsufficientBudget` (not Approved), `granted` false, remaining 0;
   no tx, C nonce 2/2.

Evidence: `evidence/verify-live.json` (source `live`, 4/4 cases,
tx hash, gas, fee bearer, quota before/after, RPC hostname only).

### Gas-limit bloat boundary

`check_gas_bloat` in `sponsor.py` compares a requested gas limit with
`estimate + 20%` (12,000 bps). Anything above is rejected **before
signing**, naming the estimate, the recommended limit, the requested
limit, the extra gas, and the extra reservation (`extra gas ×
maxFeePerGas`) it would burn. This matters because a sponsored 0x53
tx reserves `gasLimit × maxFeePerGas` upfront, and that reservation
is charged to quota even when the call reverts. Covered by
`tests/test_gas_bloat.py` and exercised live in L2 above.

**Secret hygiene.** The A/B/C keys stayed outside this repository; a
scan of every committed evidence and report file found **0 key
matches**, no `PRIVATE_KEY_*=` assignment, and no RPC endpoint with
credentials. Live evidence records the RPC **hostname only**, never
the full URL.

Full transcripts: `SUBMISSION_PROOF.md`, `evidence/challenge-0*.json`,
`evidence/b-control.json`, `evidence/verify-live.json`,
`evidence/boundary-summary.json`, and `reports/`.

## Honest limits

- Preflight Guard **cannot change the protocol rule** that an
  included app revert still consumes quota and charges the payer.
  It can only warn you before you send a tx likely to revert, and
  prove afterwards that it happened.
- The **8-field `PaymentContext` and the `willPay` ABI come from the
  registered starter kit**, not from the public docs and not invented
  here. `live_tx.py` implements them directly; no ABI or address is
  guessed.
- Quota is accounted in **gas units** in the mock, so every mock
  number is auditable without inventing a PHRS price. Live evidence
  reports wei/PROS exactly as the chain and sponsor return them.
- Real contract addresses in this repo: warmup
  `0x0873E89858D3B08da1B7Bd63a8846a12FfdB1356`, core
  `0x78e4F60a08118F57b63f063bAC296cC38a4adA66`, ChallengeSponsor
  `0xfa219F1493D5ee63cEbC266327E40F0A299D431B`, and ReferenceApp
  `0x8C8bd92385A2945b1C9Dc3e6E33b4b24E09c0983`. Everything else is a
  labelled mock fixture. No fake tx hashes, no fake explorer links;
  the links in `SUBMISSION_PROOF.md` resolve to real Atlantic txs.

## Files

| File | What it is |
|---|---|
| `preflight.py` | CLI entry point (`check`, `receipts`, `quota`, `verify`) |
| `sponsor.py` | Guard logic, gas-bloat guard, deterministic mock sponsor, receipt parser |
| `live.py` | Live config, env loading, readiness checks, read-only RPC |
| `live_tx.py` | Live signer/broadcaster: 0x53 signing, checkPayment, receipt, quota readback |
| `verify.py` | Boundary-verification runner (families A, B, C; mock and live) |
| `tests/` | Unit tests (34) — guard rules, fees, quota, verify, gas bloat, mock labelling |
| `examples/` | Sponsor snapshot + two receipt examples (all mock) |
| `dashboard/` | Read-only proof page: `index.html` + CSS/JS, `build_data.py` (evidence → `data.json`) |
| `evidence/` | Mock and live verify output plus the live Challenge 01/02 transcripts, B control, and boundary summary |
| `SUBMISSION_PROOF.md` | Live fee-attribution proof with full explorer-linked tx hashes |
| `reports/` | Raw preflight and challenge run transcripts (Alchemy Atlantic) |
| `VERIFY.md` | Boundary evidence format and case list |
| `SUBMISSION.md` | Challenge submission checklist |

## Tests

```bash
python -m unittest discover -s tests
# 34 tests, all passing (verified 12 Dec 2026)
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
