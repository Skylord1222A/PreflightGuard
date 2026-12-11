# Submission Boundary & Fee Attribution Proof

- **Environment**: Pharos Atlantic Testnet (Chain ID `688689`)
- **Secret Scan**: Passed configured-key and assignment checks
- **Attribution Method**: Per-transaction `0x53` envelope, `receipt.gasUsed * effectiveGasPrice`, sender balance delta, and decoded Payer policy logs (independent of shared Vault balance noise).

## Confirmed On-Chain Transactions

| Step / Boundary | Type | Receipt Status | Sender | Actual Gas Fee | Fee Bearer | Explorer Link |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `01-identity-and-call-isolation/cSpoofAttempt` | `0x53` | REVERTED (0x0) | `0x54545BE5...` | `0.00002912 PROS` | Sender (0x54545BE54ac1F603f5232c135bbeF4228DFFC8CB) | [0x29cc2bf4a0...](https://atlantic.pharosscan.xyz/tx/0x29cc2bf4a03e84562871a1e26d9b758cfa5bb0b97060a9a4b0a076f2c96ff791) |
| `01-identity-and-call-isolation/aTamperAttempt` | `0x53` | REVERTED (0x0) | `0x69De4916...` | `0.000027399 PROS` | Sender (0x69De4916F05Bc6b550079D2fC656a71C45483d43) | [0xfa9ebef3cb...](https://atlantic.pharosscan.xyz/tx/0xfa9ebef3cb307a584093cf52a495eae2c3529802c36a6a22b093f19a3caf6c8f) |
| `01-identity-and-call-isolation/bControlAttempt` | `0x53` | SUCCESS (0x1) | `0xf69Be2Ad...` | `0.000034266 PROS` | Payer (0xfa219F1493D5ee63cEbC266327E40F0A299D431B) via SponsorRegistry | [0x1317d78e19...](https://atlantic.pharosscan.xyz/tx/0x1317d78e19624d87f3ccc6262fa1054ba26798f5c540fc4cf6ac2faaedba88a2) |
| `02-revert-and-ledger-forensics/aRevertStep` | `0x53` | REVERTED (0x0) | `0x69De4916...` | `0.000034233 PROS` | Payer (0xfa219F1493D5ee63cEbC266327E40F0A299D431B) via SponsorRegistry | [0x78223486b1...](https://atlantic.pharosscan.xyz/tx/0x78223486b1170ba155dd5dcbfd8c39a32fd213a27c91d82e18ad7f32ee593357) |
| `02-revert-and-ledger-forensics/aDirectWillPayStep` | `0x2` | SUCCESS (0x1) | `0x69De4916...` | `0.00002995 PROS` | Sender (0x69De4916F05Bc6b550079D2fC656a71C45483d43) | [0x611457ada9...](https://atlantic.pharosscan.xyz/tx/0x611457ada990374fff233fc506eb0930b23f436dc72214205ed61585f8ccf8a8) |

## Reproduction Commands

```bash
cp .env.example .env   # Reviewer populates held-back A / B / C test keys
npm ci
./lab preflight
npm run challenge:01 -- --broadcast
npm run challenge:02 -- --broadcast
```
