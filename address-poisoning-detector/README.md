# Address-Poisoning Lookalike Detector

Flags CREATE2-mined lookalike addresses — the bug class behind the $68-71M WBTC
address-poisoning theft (May 2024) and the $50M USDT case (Dec 2025). An
attacker brute-forces a vanity address that shares a few characters at the
start and end with a real address you've paid before, sends it to you (often
as a zero-value or dust transfer) so it lands in your transaction history,
and waits for you to copy the wrong one next time you pay that counterparty.

## How it works

`poison_detector.py` compares a candidate address against a baseline of
known-legitimate addresses and flags any pair that shares **≥4 prefix hex
characters AND ≥4 suffix hex characters** (configurable via `--min-match`).

**Why 4+4:** the chance of two unrelated addresses coincidentally matching
that much is `16^-8` (~1 in 4.3 billion). Across a realistic monitoring load
(~5,000 new counterparties/day, ~100-address baseline each), that floor
produces roughly **1 false alarm per year** — while a real attacker can mine
a matching CREATE2 address in seconds to minutes. Cheap for the attacker,
rare as noise for the detector: that asymmetry is what makes the threshold
useful.

**Severity scoring (1-10):** a hybrid of two design choices:
- *Suffix-weighted* — suffix characters count 1.5x prefix characters, since
  people tend to eyeball-check the end of an address more when confirming a
  paste.
- *Accelerating* — the score rises slowly near the 4+4 floor (cheap, common
  attacks) and climbs fast past ~10+10 combined (real attacker compute cost).

A 4-prefix/4-suffix match scores ~1. A 10-prefix/10-suffix match scores 10.

## No hardcoded addresses

The script contains **zero embedded addresses or exchange labels**. Every
baseline address and its source label is loaded at runtime from whatever CSVs
you point `--baseline-dir` at — so the same script works against any address
set: a different exchange, a different chain, your own research export.

## Usage

```powershell
python poison_detector.py --baseline-dir poison_research --candidates 0xSOME_ADDRESS
```

```powershell
python poison_detector.py --baseline-dir poison_research --candidates path\to\addresses.txt --json
```

| Flag | Meaning |
|---|---|
| `--baseline-dir` (required) | Folder of CSVs, one quoted address per line, no header |
| `--candidates` (required) | A single address, or a file with one address per line |
| `--min-match` | Minimum prefix/suffix hex-char match to flag (default 4) |
| `--json` | Emit JSON instead of plain text |

## Dataset: `poison_research/`

35 CSVs of real on-chain sender addresses to major CEX hot wallets on
Ethereum and Base, pulled via Dune (`ethereum.transactions`,
`base.transactions`, `erc20_ethereum.evt_transfer`, `erc20_base.evt_transfer`).
Each file is named `<exchange>_<chain>_<asset>.csv` (e.g.
`gateio_base_USDC.csv` = top senders of USDC, on Base, to Gate.io's hot
wallet). Files suffixed `_24h` are a fresh last-24-hours pull rather than the
original top-100-all-time pull.

This dataset exists to **build and test the detector above** — it is not a
targeting or outreach list, and the addresses in it have not been contacted
or acted on in any way.

## Verified test cases

1. A real address checked against itself → correctly excluded (no false
   positive on the legitimate address itself).
2. A synthetic 4-prefix/4-suffix clone of a real baseline address → flagged,
   severity 1 (floor case).
3. A synthetic 10-prefix/10-suffix clone → flagged, severity 10 (ceiling
   case).
