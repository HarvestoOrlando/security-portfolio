# PoC — THORChain ETH Router v4.1: Two Live Findings (Ethereum)

Foundry mainnet-fork proofs for two **High** findings in the portfolio, both on THORChain's
live ETH Router (v4.1). Reported to security@thorchain.org / security@sodalabs.xyz on
2026-08-28, age-encrypted per their published key (bugbounty.md); no reply as of 2026-12-14
(single-message thread, no bounty program active since March 2026). Both re-verified live on
2026-12-14 — current `latest` chain state, no historical pinning needed.

Both are **destruction/griefing class, not theft-for-profit**: in each case the harm (real,
irreversible loss of funds) is real, but the destroyed/stranded value does not land anywhere
the researcher or an attacker controls, so neither passes PoC-Gate criterion 5 — expected for
this bug class, not a defect in either PoC.

## Finding 1 — Spoofable Caller Identity Enables Unconsented Fund Destruction

`test/POC_TxOriginBypass.t.sol`

- **Root cause:** ETH.RUNE's own `transferTo(recipient, amount)` executes
  `_transfer(tx.origin, recipient, amount)` — no allowance, no `msg.sender` check. The
  Router's `deposit()` calls this with zero guard against a nested/intermediary contract call.
- **What's real:** the deployed Router and RUNE contracts; the attack contract (`LureContract`)
  representing any disguised "migrate your ETH.RUNE" tool; and four **real, currently-held**
  ETH.RUNE balances — found via Dune net-transfer analysis, filtered to genuine EOAs via
  `eth_getCode`, and verified with a direct live `balanceOf` call immediately before running
  the PoC (not assumed from an indexer).
- **Result:** `[PASS]` — all four real holders' full balances drained to zero with zero
  consent, **293,785 RUNE** total, in a single test run. `vm.prank(victim, victim)` sets both
  `msg.sender` and `tx.origin` for the whole call stack, exactly matching the real phishing
  interaction shape.
- **Why no profit:** traced the real off-chain minting path (`manager_switch_current.go`'s
  `switchMap`) — ETH.RUNE is not in the native-side SWITCH whitelist, so no native RUNE mints
  to an attacker. The burn is unconditional and real; nobody receives the destroyed value.

## Finding 2 — Codeless Address Accepted as a Successful External Call

`test/POC_CodelessAggregatorStrand.t.sol`

- **Root cause:** `transferOutAndCall` does `aggregator.call{value}(...)`; against a codeless
  address this always returns `success = true` per EVM semantics, so the function's only
  fallback (send raw ETH to the intended recipient) never fires. The function has zero access
  control.
- **What's real:** `0xe93685f3bBA03016F02bD1828BaDD6195988D950` ("LayerZero Executor
  Ethereum") sits in THORChain's real aggregator whitelist but is genuinely codeless —
  confirmed live via `eth_getCode` on 2026-12-14. LayerZero's Executor is architected as an
  off-chain relayer, not an on-chain contract.
- **Result:** `[PASS]` — a self-funded 1 ETH call lands entirely at the codeless address; the
  intended recipient receives exactly 0. The aggregator address already held **30.7 real ETH**
  at the time of this test — independent on-chain evidence this exact bug has already fired
  on other users' real swaps in production, not just in this PoC.

## Files

| File | Role |
|---|---|
| `test/POC_TxOriginBypass.t.sol` | Finding 1 PoC. `[PASS]`. |
| `test/POC_CodelessAggregatorStrand.t.sol` | Finding 2 PoC. `[PASS]`. |
| `test/poc_trace_tx_origin_bypass.txt` | Captured `forge test -vvvv` trace. |
| `test/poc_trace_codeless_aggregator.txt` | Captured `forge test -vvvv` trace. |

## Running

```bash
forge test --match-contract POC_TxOriginBypass -vvvv
forge test --match-contract POC_CodelessAggregatorStrand -vvvv
```

Requires `ETH_RPC_URL` set to any Ethereum mainnet RPC — both PoCs only need `latest` state,
no archive depth required. Target: Router v4.1 `0xD37BbE5744D730a1d98d8DC97c42F0Ca46aD7146`,
ETH.RUNE `0x3155BA85D5F96b2d030a4966AF206230e46849cb`.
