#!/usr/bin/env python3
"""Step 1 of the unverified-contract analyzer: fetch + decompile.
Snapshots the live bytecode (so an upgradeable contract's analysis stays tied to what was actually
read, even if the implementation is swapped later), runs Heimdall for ABI + readable-ish Solidity,
then runs a 4byte.directory supplement pass over whatever Heimdall left as Unresolved_<selector> to
fill in any names Heimdall's own resolver missed.

Usage: python decompile.py <address> --rpc <url> [--out <dir>] [--chain <name>] [--verified-check <etherscan-style-api-url>]
If --verified-check is given and the address verifies as already-source-available, this skips the
Heimdall run entirely and says so — read the real source instead of decompiling it.
"""
import urllib.request, json, re, sys, argparse, os, subprocess, shutil, time

def rpc(url, method, params):
    b = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    try:
        return json.loads(urllib.request.urlopen(urllib.request.Request(url, data=b, headers={"Content-Type": "application/json"}), timeout=40).read())
    except Exception as e:
        return {"error": {"message": str(e)[:200]}}

def name4(sel):
    try:
        r = json.loads(urllib.request.urlopen(urllib.request.Request(f"https://www.4byte.directory/api/v1/signatures/?hex_signature=0x{sel}", headers={"User-Agent": "r/1"}), timeout=12).read())
        res = r.get("results") or []
        return sorted(res, key=lambda x: x["id"])[0]["text_signature"] if res else None
    except Exception:
        return None

def is_verified(api_url, address):
    """Best-effort Etherscan-style getsourcecode check. Returns True/False/None (unknown)."""
    if not api_url:
        return None
    try:
        sep = "&" if "?" in api_url else "?"
        url = f"{api_url}{sep}module=contract&action=getsourcecode&address={address}"
        r = json.loads(urllib.request.urlopen(url, timeout=15).read())
        src = (r.get("result") or [{}])[0].get("SourceCode", "")
        return bool(src and src.strip())
    except Exception:
        return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("address")
    ap.add_argument("--rpc", required=True)
    ap.add_argument("--out", default=".")
    ap.add_argument("--chain", default=None, help="label only, e.g. 'plasma(9745)' — recorded in manifest.json")
    ap.add_argument("--verified-check", default=None, help="Etherscan-style API base URL to check source availability before decompiling")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    manifest = {"address": a.address, "rpc": a.rpc, "chain": a.chain, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    verified = is_verified(a.verified_check, a.address)
    manifest["verified"] = verified
    if verified is True:
        json.dump(manifest, open(os.path.join(a.out, "manifest.json"), "w"), indent=1)
        print(f"{a.address} is already verified — read the real source instead of decompiling it. Skipping Heimdall.")
        return

    code = rpc(a.rpc, "eth_getCode", [a.address, "latest"]).get("result", "")
    if not code or code == "0x":
        print("no code at", a.address, "- not a contract, or wrong chain/rpc"); return
    with open(os.path.join(a.out, "bytecode.hex"), "w") as f:
        f.write(code)
    manifest["bytecode_len_bytes"] = (len(code) - 2) // 2
    print(f"snapshotted {manifest['bytecode_len_bytes']} bytes of runtime bytecode -> bytecode.hex")

    if not shutil.which("heimdall"):
        print("heimdall not found on PATH (install: cargo install heimdall, or bifrost). Stopping after bytecode snapshot.")
        json.dump(manifest, open(os.path.join(a.out, "manifest.json"), "w"), indent=1)
        return

    heim_out = os.path.join(a.out, "heimdall")
    cmd = ["heimdall", "decompile", a.address, "--rpc-url", a.rpc, "--include-sol", "-o", heim_out]
    print("running:", " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    manifest["heimdall_returncode"] = proc.returncode
    if proc.returncode != 0:
        print("heimdall failed:\n", (proc.stdout or "") + (proc.stderr or ""))
        json.dump(manifest, open(os.path.join(a.out, "manifest.json"), "w"), indent=1)
        return

    sol_path = os.path.join(heim_out, "decompiled.sol")
    abi_path = os.path.join(heim_out, "abi.json")
    manifest["decompiled_sol"] = sol_path if os.path.exists(sol_path) else None
    manifest["abi_json"] = abi_path if os.path.exists(abi_path) else None

    # 4byte supplement pass: fill in names Heimdall left as Unresolved_<selector>
    unresolved = []
    if manifest["decompiled_sol"]:
        src = open(sol_path, encoding="utf-8", errors="ignore").read()
        unresolved = sorted(set(re.findall(r"Unresolved_([0-9a-fA-F]{8})", src)))
    supplement = {}
    for sel in unresolved:
        sig = name4(sel.lower())
        if sig:
            supplement[sel] = sig
    if supplement:
        json.dump(supplement, open(os.path.join(a.out, "selectors_4byte.json"), "w"), indent=1)
        print(f"4byte supplement resolved {len(supplement)}/{len(unresolved)} of Heimdall's unresolved selectors -> selectors_4byte.json")
        for sel, sig in supplement.items():
            print(f"  0x{sel} -> {sig}")
    elif unresolved:
        print(f"{len(unresolved)} selectors still unresolved after 4byte lookup (not in that DB either): {['0x'+s for s in unresolved]}")

    manifest["unresolved_selectors"] = unresolved
    manifest["unresolved_resolved_via_4byte"] = len(supplement)
    json.dump(manifest, open(os.path.join(a.out, "manifest.json"), "w"), indent=1)
    print(f"\nwrote manifest.json. decompiled.sol + abi.json in {heim_out}. Next: pathway_probe.py (pass abi.json's signatures via --selectors or let it re-derive from bytecode).")

if __name__ == "__main__":
    main()
