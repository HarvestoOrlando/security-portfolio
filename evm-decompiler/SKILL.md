---
name: evm-decompiler
description: Reverse-engineer an unverified EVM contract into its SECURITY PATHWAYS — for each external function, who can call it (permissionless vs which gate) and whether it moves funds out — with measured, high-confidence accuracy, not best-effort decompilation. Combines static ensemble decompilers (Heimdall, optional Dedaub/Panoramix), an opcode-pattern pass, and DYNAMIC on-chain probing (simulate from different senders, trace token transfers). Use when auditing a contract with NO verified source (bytecode only) — e.g. an unverified minter/PCV/stabilizer/vault/strategy that controls funds. Trigger on "decompile", "unverified contract", "bytecode audit", "pathways", "who can call", "reverse engineer this contract".
---

# Contract Pathways (unverified-contract analyzer)

A real project, not a one-off. **It does not try to decompile everything** — full perfect-Solidity recovery is impossible (lossy compilation). It answers the only two questions a fund-safety audit needs, and makes them near-certain:

1. **Access** — per external/public function: permissionless, or gated by what (owner / governor / minter / role / pending-address)?
2. **Fund-flow** — does the function move value OUT (token transfer / native send / burn-then-pay), IN, or none? To/from whom (msg.sender / stored addr / param)?

A permissionless function that moves funds out, reachable without an auth gate, is the whole game.

## Accuracy model (how hit-rate is ensured — all three, every run)
1. **Dynamic observation (primary).** Make the EVM answer. `eth_call` from a random unprivileged sender and read the revert reason: auth-like string ("not the owner", "!minter", "Governable", "AccessControl:") ⇒ GATED (gate named, high confidence); value/param revert or success ⇒ auth prologue passed ⇒ permissionless candidate. Confirm fund-flow with `debug_traceCall` / state-diff simulation watching real `Transfer`s. Watching execution > interpreting bytecode.
2. **Static ensemble (cross-check).** Heimdall (`abi.json` + `--include-sol`) + our opcode-pattern pass (CALLER→SLOAD→compare→revert; staticcall to an auth contract with isGovernor/isMinter/hasRole; token-transfer selectors in built calldata) + optional Dedaub/Gigahorse API + Panoramix. Engine agreement ⇒ high confidence; disagreement ⇒ escalate to the dynamic probe / manual.
3. **Measured corpus (proof + regression).** `scripts/validate_corpus.py` runs the analyzer on VERIFIED contracts with source hidden and scores access + fund-flow verdicts against the real source. Report accuracy %; tune to ≥99% on those two claims; re-run on every change. A claim class below target is downgraded to "unknown" rather than emitted wrong.

Confidence per claim = (dynamic result) reinforced/contradicted by (static ensemble). Only `high`-confidence claims are asserted; `medium` is flagged; `low`/conflicting ⇒ `unknown` + manual.

## Engines (auto-detected; add more over time)
- Heimdall-rs (`heimdall --version`; `cargo install heimdall` or bifrost). ABI + CFG + `--include-sol`.
- Opcode-pattern pass (Python; no dep) — always runs.
- Dedaub/Gigahorse API, Panoramix (`pip`) — optional extra static opinions.
- evmdasm (`pip install evmdasm`) — raw disassembly fallback when Heimdall absent.
- On-chain: `eth_call` (sender-diff probe), `eth_getStorageAt` (slot roles), `debug_traceCall`/`trace_call` (fund-flow truth, archive/trace RPC).

## Workflow
1. **Interface** — `python scripts/decompile.py <addr> --rpc <rpc> --out <dir> [--chain <label>] [--verified-check <etherscan-style-api>]`: snapshots the live bytecode to `bytecode.hex` (so analysis stays tied to what was actually read, even if an upgradeable implementation changes later), runs Heimdall for `abi.json`+`decompiled.sol`, then a 4byte.directory supplement pass over whatever Heimdall left as `Unresolved_<selector>` — writes `selectors_4byte.json` for any it fills in, and reports the rest as genuinely not-in-any-public-signature-DB (a positive signal: those are custom, not stock-library, functions). (Verified already via `--verified-check`? read source, skip — Heimdall never runs.)
2. **Pathways** — `python scripts/pathway_probe.py <addr> --rpc <rpc> --out <dir>`: per function, dynamic sender-diff access probe + revert-reason classify + static auth-pattern + fund-flow selector scan ⇒ `pathways.json` (access, funds, confidence, evidence).
3. **Fund-flow truth (when a candidate appears)** — simulate the permissionless fund-moving function (`debug_traceCall` / fork) and confirm real token movement + direction + counterparty.
4. **LLM reconstruction (only the target path)** — read `decompiled.sol` + `pathways.json` + storage samples; reconstruct the target function readably, map storage slots → vars, resolve `Unresolved_<sel>` via 4byte/behaviour (tag `inferred:`). Write the audit note (access, fund flow, oracle/price source, candidate bug, PoC-gate + FIRE-vs-DISCLOSE).
5. **Report** — Interface table (fn → access, funds, confidence) → Storage map → Target path reconstruction → Audit notes. Hand a gate-passing candidate to `foundry-poc-mainnet-fork`.

## Rules
- Reconstruction is a hypothesis; the chain + fork decide. Confirm a drain with a static `eth_call`, the real storage slot, and a fork PoC before claiming it.
- Tag every inferred name/type `inferred:`. Never present an engine guess as certain.
- Emit only `high`-confidence access/fund claims; downgrade the rest to `unknown` — a wrong "permissionless" is worse than an honest "unknown".
- Windows: run scripts with `python` (not bash); Heimdall runs if installed.
- Roadmap (build out as a project): Dedaub/Panoramix adapters, `debug_traceCall` fund-flow tracer, the verified-contract validation corpus with a tracked accuracy score, storage-layout inference, and a batch mode (score a whole deployer's unverified contracts for permissionless-fund-movers).
