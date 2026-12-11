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
B **0.00946523**, C **0** PROS. The final preflight ran on chain 688689 at
block 34,451,186 (gas price 1.0 gwei) over an Alchemy Atlantic endpoint;
every configured contract had bytecode.

Five confirmed Atlantic transactions (fee attribution in
`SUBMISSION_PROOF.md`):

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

**Honest caveat:** `python preflight.py verify --live` is still a stub —
it refuses at the on-chain submission stage, and this repo contains no
signer or broadcaster. The live transactions were sent with the official
starter kit v0.20.0 challenge scripts; Preflight Guard's rule engine
(`check`, `quota`, `receipts`) was run on the resulting live receipts and
quota snapshots. The mock `verify` path remains the reproducible,
end-to-end run.

## Before submitting

- [x] Register for the challenge (Google Form):
  https://forms.gle/7hU3vY5B9r3NMEKi7
  — this unlocks the Quickstart, the sponsor contracts and the
  assigned A/B/C accounts.
- [x] Get the **willPay ABI / 8-field PaymentContext** from the
  Quickstart. Do NOT guess it. Save it as a JSON file and set
  `PHAROS_WILLPAY_ABI_PATH` to its path.
- [x] Set the live environment variables (see README.md):
  `SPONSOR_ADDRESS`, `ACCOUNT_A_ADDRESS`, `ACCOUNT_B_ADDRESS`,
  `ACCOUNT_C_ADDRESS`, `PHAROS_RPC_URL` (optional).
- [x] Attempt the live verify: `python preflight.py verify --live`.
  It still refuses at the submission stage (stub) — that refusal is
  the safety check working; see the caveat above.
- [x] Add the live run alongside the labelled mock evidence in
  `evidence/`: confirmed Atlantic explorer tx hashes, **including the
  Account B control**, per-account quota snapshots, and the
  fee-attribution write-up. Mock evidence is never labelled live.
- [x] Re-run the full test suite: `python -m unittest discover -s tests`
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
