#!/usr/bin/env python3
"""Address-poisoning lookalike detector.

Loads known-legitimate sender addresses from CSV files (one address per
line, quoted) and flags any candidate address that looks like a
CREATE2-mined impersonation of one of them.

No addresses are hardcoded anywhere in this script — every baseline
address and its source label comes from whatever CSVs you point
--baseline-dir at, so the same script works against any address set
(a different CEX, a different chain, your own research exports).
"""
import argparse
import csv
import glob
import json
import os
import re

ADDR_RE = re.compile(r"0x[0-9a-fA-F]{40}")


def load_baseline(baseline_dir):
    """Load every CSV in baseline_dir into {address: [source_labels]}."""
    baseline = {}
    for path in glob.glob(os.path.join(baseline_dir, "*.csv")):
        label = os.path.splitext(os.path.basename(path))[0]
        with open(path, newline="") as f:
            for row in csv.reader(f):
                for cell in row:
                    match = ADDR_RE.search(cell)
                    if match:
                        addr = match.group(0).lower()
                        baseline.setdefault(addr, []).append(label)
    return baseline


def match_lengths(a, b):
    """Return (prefix_match, suffix_match) hex-char counts between two
    addresses, ignoring the 0x prefix."""
    a, b = a[2:].lower(), b[2:].lower()
    prefix = 0
    for ca, cb in zip(a, b):
        if ca != cb:
            break
        prefix += 1
    suffix = 0
    for ca, cb in zip(reversed(a), reversed(b)):
        if ca != cb:
            break
        suffix += 1
    return prefix, suffix


def severity_score(prefix_len, suffix_len):
    """Score a lookalike match 1-10. Hybrid of two agreed design calls:

    - Suffix-weighted: suffix chars count 1.5x prefix chars, since people
      eyeball-check the end of an address more when confirming a paste.
    - Accelerating: score rises slowly near the 4+4 floor (cheap, common
      attacks) and climbs fast past ~10+10 combined (real compute cost).

    Floor case (4 prefix, 4 suffix) scores ~1. A 10-prefix/10-suffix match
    (attacker spent real GPU time) scores 10.
    """
    weighted = prefix_len + suffix_len * 1.5
    floor = 4 + 4 * 1.5          # weighted score at the minimum flagged match
    ceiling = 10 + 10 * 1.5      # weighted score we treat as "maxed out"
    fraction = (weighted - floor) / (ceiling - floor)
    fraction = max(0.0, min(1.0, fraction))  # clip to [0, 1]
    accelerated = fraction ** 2              # slow near 0, fast near 1
    score = 1 + 9 * accelerated
    return round(score)


def find_lookalikes(candidate, baseline, min_match=4):
    """Return every baseline address that candidate looks like, given the
    minimum prefix+suffix match length required to flag at all."""
    candidate = candidate.lower()
    hits = []
    for addr, labels in baseline.items():
        if addr == candidate:
            continue  # exact match is the real address, not a lookalike
        prefix, suffix = match_lengths(candidate, addr)
        if prefix >= min_match and suffix >= min_match:
            hits.append({
                "baseline_address": addr,
                "sources": labels,
                "prefix_match": prefix,
                "suffix_match": suffix,
                "severity": severity_score(prefix, suffix),
            })
    return sorted(hits, key=lambda h: h["severity"], reverse=True)


def main():
    parser = argparse.ArgumentParser(description="Flag address-poisoning lookalikes")
    parser.add_argument("--baseline-dir", required=True,
                         help="Folder of CSVs with known-legitimate addresses")
    parser.add_argument("--candidates", required=True,
                         help="A single address, or a path to a file with one address per line")
    parser.add_argument("--min-match", type=int, default=4,
                         help="Minimum prefix/suffix hex-char match required to flag (default 4)")
    parser.add_argument("--json", action="store_true",
                         help="Emit JSON instead of plain text (for feeding into content/automation)")
    args = parser.parse_args()

    baseline = load_baseline(args.baseline_dir)

    if os.path.isfile(args.candidates):
        with open(args.candidates) as f:
            candidates = [line.strip() for line in f if ADDR_RE.fullmatch(line.strip())]
    else:
        candidates = [args.candidates]

    results = {}
    for candidate in candidates:
        hits = find_lookalikes(candidate, baseline, args.min_match)
        if hits:
            results[candidate] = hits

    if args.json:
        print(json.dumps(results, indent=2))
        return

    if not results:
        print("No lookalikes found.")
        return
    for candidate, hits in results.items():
        print(f"\n{candidate}")
        for hit in hits:
            print(f"  looks like {hit['baseline_address']} "
                  f"(prefix={hit['prefix_match']}, suffix={hit['suffix_match']}, "
                  f"severity={hit['severity']}) - seen as legit sender to: "
                  f"{', '.join(hit['sources'])}")


if __name__ == "__main__":
    main()
