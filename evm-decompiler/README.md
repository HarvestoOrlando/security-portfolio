# evm-decompiler — unverified-contract security analyzer

Reverse-engineers an **unverified** EVM contract (bytecode only, no source) into the
two facts a fund-safety audit actually needs — with **measured, high-confidence
accuracy** rather than best-effort decompilation:

1. **Access** — per external function: permissionless, or gated by what (owner /
   governor / minter / role)?
2. **Fund-flow** — does it move value out, in, or neither? To or from whom?

A permissionless function that moves funds out, reachable with no auth gate, is the
whole game.

## Why "measured accuracy"
Most decompilers hand you best-effort Solidity and let you trust it. This one tracks
how often it is actually right, three ways, every run:

- **Dynamic observation (primary).** `eth_call` from an unprivileged sender and read
  the revert reason — an auth string ("not the owner", "!minter", "AccessControl:")
  means GATED; a value/param revert or success means the auth prologue passed, i.e. a
  permissionless candidate. Fund-flow is confirmed by simulating the call and watching
  real Transfers. Watching execution beats interpreting bytecode.
- **Static ensemble (cross-check).** Heimdall + an opcode-pattern pass
  (CALLER→SLOAD→compare→revert; auth staticcalls; transfer selectors), optionally
  Dedaub/Panoramix. Engines agree → high confidence; disagree → escalate.
- **Measured corpus (proof).** `validate_corpus.py` runs the analyzer against verified
  contracts with their source hidden and scores its verdicts against the real source.
  Claims below ~99% measured accuracy are downgraded to **"unknown"** rather than
  emitted wrong — a false "permissionless" is more dangerous than an honest "I can't
  tell."

## Scripts
- `decompile.py` — snapshots live bytecode, runs Heimdall (`abi.json` +
  `decompiled.sol`), supplements unresolved selectors from 4byte.directory.
- `pathway_probe.py` — per-function access + fund-flow verdicts (`pathways.json`).
- `validate_corpus.py` — the self-scoring accuracy harness.
- `batch_scan.py` — score a whole deployer's unverified contracts for permissionless
  fund-movers.

## Setup
    pip install evmdasm
    cargo install heimdall          # or via bifrost
    export ETHERSCAN_KEY=your_key   # required for source/verification checks

## Usage
    python decompile.py <addr> --rpc <rpc> --out <dir> [--chain <label>] [--verified-check <etherscan-style-api>]
    python pathway_probe.py <addr> --rpc <rpc> --out <dir>

## Design rules
- Reconstruction is a hypothesis; the chain and a fork decide. Confirm any drain with a
  static eth_call, the real storage slot, and a fork PoC.
- Every inferred name/type is tagged `inferred:` — no engine guess is presented as certain.
- Only high-confidence access/fund claims are asserted; the rest downgrade to `unknown`.
