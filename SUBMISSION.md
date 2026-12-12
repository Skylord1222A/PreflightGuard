# Submission Checklist — Build Gasless on Pharos

Challenge: **Build Gasless on Pharos: Developer Challenge**
(7–17 Dec 2026, Atlantic Testnet, chain 688689).
Details: https://daffy-helicona-72b.notion.site/Build-Gasless-on-Pharos-Developer-Challenge-42be6346f1e880538bc4d1da4389ca72

Track: **Track 2 — Preflight Guard, Diagnostics, Pool Monitor**
(Preflight Guard CLI, Python, stdlib only.)

## Live verification status (11–12 Dec 2026)

Registration is complete and the assigned A/B/C accounts were used only
within the challenge environment. Final ChallengeSponsor
(`0xfa219F1493D5ee63cEbC266327E40F0A299D431B`) quotas: A **0.0185**,
B **0.00839569**, C **0** PROS. The final preflight ran on chain 688689 at
block 34,451,186 (gas price 1.0 gwei) over an Alchemy Atlantic endpoint;
every configured contract had bytecode.

**Seven confirmed Atlantic transactions** (fee attribution in
`SUBMISSION_PROOF.md` unless noted):

1. C `payerData` spoof — `0x29cc2bf4a03e84562871a1e26d9b758cfa5bb0b97060a9a4b0a076f2c96ff791`
   (0x53, reverted, sponsor declined; C paid 0.00002912 PROS own gas)
2. A value tamper — `0xfa9ebef3cb307a584093cf52a495eae2c3529802c36a6a22b093f19a3caf6c8f`
   (0x53, reverted, declined; A paid 0.000027399 PROS own gas)
3. B control — `0x1317d78e19624d87f3ccc6262fa1054ba26798f5c540fc4cf6ac2faaedba88a2`
   (0x53, success, payer-paid; B paid 0 PROS)
4. A approved app revert — `0x78223486b1170ba155dd5dcbfd8c39a32fd213a27c91d82e18ad7f32ee593357`
   (0x53, status 0x0, payer-paid; A paid 0, quota still consumed — expected
   protocol behaviour, not a vulnerability)
5. A direct `willPay` call — `0x611457ada990374fff233fc506eb0930b23f436dc72214205ed61585f8ccf8a8`
   (0x2, success, self-paid; A paid 0.00002995 PROS, quota untouched)
6. **B clean control sent by Preflight Guard (first live run)** —
   `0x6d5d33ce0d9022286670a53f4ad5fea588ddc318bcb079f07c9a59b7772f21d6`
   (0x53, success, block 34,452,841, gas used 34,266, effective gas
   price 1 gwei; fee payer ChallengeSponsor; B quota 0.00946523 →
   0.00893046, delta 0.00053477 = gasLimit 53,477 × 10 gwei; B sender
   balance delta 0)
7. **B clean control, hard-test rerun sent by Preflight Guard** —
   `0xaad7e656496d04321eb72bf2ae1fef1d896b109f79540cac6fd0e55168f3b6d9`
   (0x53, success, block 34,455,214, gas used 34,266, effective gas
   price 1 gwei; fee payer ChallengeSponsor; B quota 0.00893046 →
   0.00839569, delta 0.00053477 = gasLimit 53,477 × 10 gwei; B sender
   balance delta 0)

**`python preflight.py verify --live` is implemented end-to-end** —
policy check, simulation, gas sizing, 0x53 signing, broadcast, receipt
parse and quota readback, all in `live_tx.py` (stdlib only; envelope,
hash and calldata validated byte-for-byte against ethers). The live run
passed 4/4 and sent exactly one transaction (row 7 above):

- **L1** A `run(0)`: `eth_call` and `eth_estimateGas` both revert, so
  the guard REJECTs/warns **before signing** — no tx, 0 quota burned,
  A nonce 4/4.
- **L2** A gas bloat: estimate 44,564, recommended 53,477 (+20%),
  requested 300,000 → REJECT before signing with 0.00246523 PROS of
  extra reservation identified; no tx.
- **L3** B `run(1)`: APPROVE → sign → broadcast → sponsor-paid
  receipt, B quota delta exactly the reserved gasLimit × maxFee.
- **L4** C has zero quota: `checkPayment` returns `InsufficientBudget`,
  `granted` false; read-only, no tx, C nonce 2/2.

Evidence: `evidence/verify-live.json` (source `live`, 4/4 cases,
tx hash, gas, fee bearer, quota before/after, RPC hostname only).

## Before submitting

- [x] Register for the challenge (Google Form):
  https://forms.gle/7hU3vY5B9r3NMEKi7
  — this unlocks the Quickstart, the sponsor contracts and the
  assigned A/B/C accounts.
- [x] Get the **willPay ABI / 8-field PaymentContext** from the
  Quickstart. Do NOT guess it. It is implemented directly in
  `live_tx.py`; no ABI is invented.
- [x] Set the live environment variables (see README.md):
  `PHAROS_RPC_URL` (required for live verify) and
  `PRIVATE_KEY_A` / `PRIVATE_KEY_B` / `PRIVATE_KEY_C` (or a git-ignored
  local env file). Shell environment wins; keys are read in-process only.
- [x] Run the live verify: `python preflight.py verify --live`.
  It passed 4/4 end-to-end: A probes blocked before signing with no
  broadcast, B clean control sent by the tool, C read-only rejection.
- [x] Add the live run alongside the labelled mock evidence in
  `evidence/`: `verify-live.json` plus confirmed Atlantic explorer tx
  hashes, **including the Account B control**, per-account quota
  snapshots, and the fee-attribution write-up. Mock evidence is never
  labelled live.
- [x] Re-run the full test suite: `python -m unittest discover -s tests`
  — 34/34 passing (12 Dec 2026).
- [x] Create the public GitHub repo first (the GitHub App cannot
  create repos), then push this folder to it.
- [x] Check the repo opens logged-out, contains no `.env`, no private
  keys, no seed phrases, no credentials anywhere in files or history.
- [ ] Submit **by 15–16 Dec** to be safe. The published dates are
  7–17 Dec with "Days 8–9 submission cut-off"; no time of day is
  published, so do not leave it to the 17th.

## What to submit (brief §7, via the submission Google Form)

Submission form: https://forms.gle/MZh3wVj4VYKg8qb36

1. **Reusable source code** — this repo (Preflight Guard CLI).
2. **README** — what it is, intended use, how to run (`README.md`).
3. **Verification scripts + exact commands** — `python preflight.py
   verify` (and `--live`); see `VERIFY.md` for the case list.
4. **Initial account and quota snapshots** — `evidence/` JSON
   (per-account before/after for every case).
5. **Confirmed tx hashes on the Atlantic explorer, including B's
   successful control** — live run only; mock run has none, and
   none are faked here.
6. **Brief fee-attribution write-up** — balances, receipts and
   settlement evidence per case; label the app-revert case as
   expected protocol behaviour, not a vulnerability.

## Judging (three unweighted lines — no weights published)

- **Practical engineering value** — a reusable CLI other Pharos
  builders can use to stop bad sponsored txs before broadcast.
- **Boundary verification** — families A + B + optional C, with
  on-chain receipts and per-account quota deltas.
- **Reproducibility** — one command, stdlib only, no keys; reviewers
  reproduce with fresh accounts.

## Prizes

1,500 PROS total, top 5: 500 / 400 / 300 / 200 / 100 PROS.
At the CoinGecko price checked 8 Dec 2026 ($0.5869), 1st ≈ $293,
pool ≈ $880. PROS is Pharos PROS (CoinGecko `pharos-network`) —
not Prosper PROS (~$0.024, a different token sharing the ticker).

## Disqualifiers (brief)

- Transaction farming, extra wallets, or submitting an unchanged
  starter example earn **no credit**.
- Claiming the documented app-revert quota charge as a
  vulnerability earns no credit — it is expected behaviour.
- Test only in the designated Atlantic challenge environment, only
  with accounts/credentials assigned to you or under your control.
