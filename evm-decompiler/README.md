# evm-decompiler — a Claude Code skill for auditing unverified contracts

A custom [Claude Code](https://claude.ai/referral/PFGhz1t0TA) skill I built to reverse-engineer
**unverified** EVM contracts (bytecode only, no source) into the two facts a fund-safety
audit actually needs — with **measured, high-confidence accuracy**, not best-effort
decompilation:

1. **Access** — per external function: permissionless, or gated by what (owner /
   governor / minter / role)?
2. **Fund-flow** — does it move value out, in, or neither? To or from whom?

A permissionless function that moves funds out, reachable with no auth gate, is the
whole game.

> Packaged as a Claude Code skill: [`SKILL.md`](SKILL.md) defines the workflow and the
> rules the agent must follow; a **standalone Python analyzer core** does the
> deterministic work; Claude handles only the final guided reconstruction. The skill is
> built so the AI layer can never quietly overstate what it knows.

## How it's built (the discipline is the product)

Most "AI audited this" tooling hands you a confident answer and no measure of how often
it's right. This skill is built the other way around — it measures itself, three ways:

- **Dynamic observation — standalone, primary.** `eth_call` from an unprivileged sender
  and read the revert reason: an auth string ("not the owner", "!minter",
  "AccessControl:") means GATED; a value/param revert or success means the auth prologue
  passed, i.e. a permissionless candidate. Fund-flow is confirmed by simulating the call
  and watching real Transfers. Watching execution beats interpreting bytecode.
- **Static ensemble — standalone, cross-check.** Heimdall + an opcode-pattern pass
  (CALLER→SLOAD→compare→revert; auth staticcalls; transfer selectors), optionally
  Dedaub/Panoramix. Engines agree → high confidence; disagree → escalate.
- **Measured corpus — standalone, proof.** `validate_corpus.py` runs the analyzer
  against verified contracts with their source hidden and scores its verdicts against
  the real source. Claims below ~99% measured accuracy are downgraded to **"unknown"**
  rather than emitted wrong.
- **Guided reconstruction — the Claude layer.** Only for the target path, the agent
  reads the decompiler output + the pathway verdicts and reconstructs the function
  readably, tagging every inferred name/type as `inferred:` — never presenting a guess
  as certain.

The rule that runs through all of it: a false "this is permissionless" is more dangerous
than an honest "I can't tell" — so the skill is built to prefer the honest one.

## Files
- [`SKILL.md`](SKILL.md) — the Claude Code skill definition (workflow + rules the agent follows).
- `decompile.py` — snapshots live bytecode, runs Heimdall (`abi.json` + `decompiled.sol`),
  supplements unresolved selectors from 4byte.directory.
- `pathway_probe.py` — per-function access + fund-flow verdicts (`pathways.json`).
- `validate_corpus.py` — the self-scoring accuracy harness.
- `batch_scan.py` — score a whole deployer's unverified contracts for permissionless
  fund-movers.

## Running the analyzer core (standalone, no agent required)
    pip install evmdasm
    cargo install heimdall          # or via bifrost
    export ETHERSCAN_KEY=your_key   # required for source/verification checks

    python decompile.py <addr> --rpc <rpc> --out <dir> [--chain <label>] [--verified-check <etherscan-style-api>]
    python pathway_probe.py <addr> --rpc <rpc> --out <dir>

Inside Claude Code the skill wraps these steps and adds the guided reconstruction and
reporting on top.

## Design rules
- Reconstruction is a hypothesis; the chain and a fork decide. Confirm any drain with a
  static eth_call, the real storage slot, and a fork PoC.
- Every inferred name/type is tagged `inferred:` — no engine guess is presented as certain.
- Only high-confidence access/fund claims are asserted; the rest downgrade to `unknown`.
