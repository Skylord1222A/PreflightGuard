# Submission Checklist — Build Gasless on Pharos

Challenge: **Build Gasless on Pharos: Developer Challenge**
(7–17 Dec 2026, Atlantic Testnet, chain 688689).
Details: https://daffy-helicona-72b.notion.site/Build-Gasless-on-Pharos-Developer-Challenge-42be6346f1e880538bc4d1da4389ca72

Track: **Track 2 — Preflight Guard, Diagnostics, Pool Monitor**
(Preflight Guard CLI, Python, stdlib only.)

## Before submitting

- [ ] Register for the challenge (Google Form):
  https://forms.gle/7hU3vY5B9r3NMEKi7
  — this unlocks the Quickstart, the sponsor contracts and the
  assigned A/B/C accounts.
- [ ] Get the **willPay ABI / 8-field PaymentContext** from the
  Quickstart. Do NOT guess it. Save it as a JSON file and set
  `PHAROS_WILLPAY_ABI_PATH` to its path.
- [ ] Set the live environment variables (see README.md):
  `SPONSOR_ADDRESS`, `ACCOUNT_A_ADDRESS`, `ACCOUNT_B_ADDRESS`,
  `ACCOUNT_C_ADDRESS`, `PHAROS_RPC_URL` (optional).
- [ ] Run the live verify: `python preflight.py verify --live`.
  It will refuse until the ABI is present — that refusal is the
  safety check working.
- [ ] Replace the mock evidence in `evidence/` with the live run:
  confirmed Atlantic explorer tx hashes, **including the Account B
  control**, per-account quota snapshots, and the fee-attribution
  write-up. Do NOT submit mock evidence as live evidence.
- [ ] Re-run the full test suite: `python -m unittest discover -s tests`
- [ ] Create the public GitHub repo first (the GitHub App cannot
  create repos), then push this folder to it.
- [ ] Check the repo opens logged-out, contains no `.env`, no private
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
