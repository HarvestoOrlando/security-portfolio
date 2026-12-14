# PoC — Vetro Protocol: Fixed-Price Oracle Enables Cross-Collateral Reserve Drain (Ethereum)

Foundry mainnet-fork proof for the **High** finding in the portfolio:
*"Fixed-Price Oracle Enables Cross-Collateral Reserve Drain"* — reported to the Vetro team
(contact@vetro.org, 2026-08-28).

## What the finding is

Vetro's Treasury/Gateway mints its pegged token (vetBTC) against multiple BTC-denominated
collateral assets (WBTC, hemiBTC) at a **fixed 1:1 oracle price**, with no live market feed.
A devalued or depegged collateral asset is accepted for minting at full par value, and the
minted token can then be redeemed against a *different*, healthy collateral asset — also at
forced par — draining the healthy reserve.

## What this PoC proves

Run against a real Ethereum mainnet fork, pinned to block **26254895** (the block range in
which this finding was confirmed live against the protocol's actual on-chain reserves, ~Oct
2026 — current live reserves have since moved, which is normal TVL fluctuation and doesn't
change the validity of the bug or this evidence):

- Attacker deposits 0.2 hemiBTC (modeled as devalued/depegged collateral via `deal` — the
  fork cannot force a real market depeg, but the mint/redeem exploit path itself is fully real,
  against the real deployed Gateway and Treasury contracts).
- Gateway mints vetBTC at forced par, no price check against hemiBTC's actual market value.
- After the protocol's withdrawal delay, attacker redeems the minted vetBTC for **WBTC** — a
  different, healthy collateral asset — also at forced par.
- Result: **0.1997 WBTC extracted** from the Treasury's real WBTC reserve (0.5774 → 0.3777
  WBTC), for a deposit of collateral the oracle never priced below par.
- `[PASS]` — see `test/poc_trace.txt` for the full `forge test -vvvv` trace against live
  contract state.

## Files

| File | Role |
|---|---|
| `test/VetroFixedOracle.t.sol` | PoC test — deposits devalued collateral, redeems healthy reserve, asserts the drain. `[PASS]`. |
| `test/poc_trace.txt` | Captured `forge test -vvvv` trace of the passing run at the pinned block. |

## Running

```bash
forge test --match-contract VetroFixedOracle -vvvv
```

Requires `ETH_RPC_URL` set to an archive-capable Ethereum RPC (the pinned block is historical;
most free public RPCs reject archive queries — an archive node or a provider like Chainstack
is needed). Target (Ethereum): Gateway `0xCBA2Ffa0AC52d7871a4221a871793Eb788013faB`,
Treasury `0xd25a7b0b817fD816d0995eC67fb70e75EE65Bd7F`.
