# PoC — Xpert Finance: Stale Oracle + First Depositor Inflation (Base)

Foundry mainnet-fork proofs for two **High** findings in the portfolio, both on Xpert
Finance's Compound V2 fork (Base). Never disclosed to the team — no bounty program or
security contact exists for this fork. Live-checked 2026-12-14: both markets now at $0 TVL
(DefiLlama ATH $38,886 May 2026 → $1 by August 2026, flat since — an ordinary depositor
exodus, not this bug firing; see the full write-up:
[x.com/Harvesto12/status/2119453506922795171](https://x.com/Harvesto12/status/2119453506922795171)).
Both PoCs are pinned to real historical blocks where the preconditions genuinely held, per
standard PoC practice for a target whose on-chain state has since moved.

## HIGH-1 — Stale Oracle Price Accepted Without Validation

`test/POC_StaleOracle.t.sol`, pinned to block **47454127** (2026-06-17 12:00:01 UTC — the
day this was found live, Base TVL ~$24.5K).

- **Root cause:** the Comptroller's price oracle exposes the standard Compound V2
  `getUnderlyingPrice(address)` interface with no staleness check upstream of it.
- **What's real:** the deployed Comptroller, Unitroller, TETH and TUSDC contracts; the
  attacker's 1 ETH collateral mint; TUSDC's real cash reserve ($5,013.58 USDC at this
  block) that the borrow actually draws from and is capped to.
- **What's modeled:** the oracle's *reported* price, via `vm.mockCall` on the oracle's own
  `getUnderlyingPrice` call — simulating a stale Chainlink round reporting 2x the real price,
  which is the exact vulnerability class (no `updatedAt` check), not a mock of the vulnerable
  contract itself.
- **Result:** `[PASS]` — borrowed **$2,222.40 USDC** against 1 ETH worth **$1,763.81** at the
  real price: a **$458.59 shortfall** realized as attacker profit / protocol bad debt.

## HIGH-2 — First Depositor Share Inflation

`test/POC_FirstDepositorInflation.t.sol`, pinned to block **45975796** — the real historical
block where the TAERO (AERO) market was deployed and listed (`markets(TAERO).isListed ==
true`) but had never received a mint (`totalSupply() == 0`, confirmed on-chain, not assumed).

- **Root cause:** `mintFresh()` has no minimum-liquidity / dead-shares protection, so the
  first depositor can set an arbitrary exchange rate.
- **What's real:** the deployed TAERO contract at the exact moment of its real "first
  depositor" window; attacker and victim AERO balances are funded with `deal` (standard
  practice for supplying test accounts with a token they'd hold in the wild) — the vulnerable
  contract itself is untouched and unmocked.
- **Result:** `[PASS]` — victim's 0.001 AERO deposit truncates to **0 shares**; attacker
  redeems and recovers exactly the victim's deposit on top of their own, a **100% theft** of
  the victim's principal.

## Files

| File | Role |
|---|---|
| `test/POC_StaleOracle.t.sol` | HIGH-1 PoC. `[PASS]`. |
| `test/POC_FirstDepositorInflation.t.sol` | HIGH-2 PoC. `[PASS]`. |
| `test/poc_trace_stale_oracle.txt` | Captured `forge test -vvvv` trace. |
| `test/poc_trace_first_depositor.txt` | Captured `forge test -vvvv` trace. |

## Running

```bash
forge test --match-contract POC_StaleOracle -vvvv
forge test --match-contract POC_FirstDepositorInflation -vvvv
```

Requires `BASE_RPC_URL` set to an archive-capable Base RPC (both blocks are historical).
Target (Base): Unitroller `0xaE9dFbb5E3848AB056acA352D783d7e569EF83b3`,
TETH `0xC44f35CD72803ebF07A54464b452d190CE8E5ED3`,
TUSDC `0xF2e56547294fE97F3e755C4bB3362E6216d1097A`,
TAERO `0x5e935D83268adB44992e25Bcf39E8d3f03cf906f`.
