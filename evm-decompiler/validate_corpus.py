import os
#!/usr/bin/env python3
"""Validation corpus — measures the prober's hit-rate so this is a project, not a guess.
For each VERIFIED contract: parse per-function auth modifiers from source = GROUND TRUTH, then run
the dynamic access probe on bytecode only = PREDICTION, and score. Reports accuracy + precision/recall
on 'gated' detection. Re-run on every change to the prober (regression guard).

Usage: python validate_corpus.py            # runs the built-in seed corpus
       python validate_corpus.py --rpc <bsc-rpc>   # override RPC
Add contracts to CORPUS below. Ground truth is only as good as the modifier list + source parse;
tune AUTH_MODS/EXCLUDE and re-run."""
import urllib.request, json, re, subprocess, sys, os, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathway_probe import classify
KEY=os.environ.get("ETHERSCAN_KEY","")
AUTH_MODS=re.compile(r"\b(onlyOwner|onlyGovernor|onlyGovernance|onlyMinter|onlyRole|onlyGuardian|onlyGuardianOrGovernor|onlyAdmin|onlyOperator|onlyController|onlyManager|onlyKeeper|onlyFeeToSetter|authorized|restricted|requiresAuth|onlyEOA|onlyTimelock|onlyPCVController|onlyBurner)\b")
# seed corpus: (label, chainid, address). verified contracts spanning gated + permissionless fns.
CORPUS=[
 ("Mars USDMToken",56,"0xBb0fA2fBE9b37444f5D1dBD22e0e5bdD2afbbE85"),
 ("Mars XMSToken",56,"0x7859b01bbf675d67da8cd128a50d155cd881b576"),
 ("CAKE",56,"0x0E09FaBB73Bd3Ade0a17ECC321fD13a19e81cE82"),
 ("MarsSwapRouter",56,"0xb68825c810e67d4e444ad5b9deb55ba56a66e72d"),
 ("MarsSwapFactory",56,"0x6f12482D9869303B998C54D91bCD8bCcba81f3bE"),
]
def esv2(chainid,params):
    u=f"https://api.etherscan.io/v2/api?chainid={chainid}"+"".join(f"&{k}={v}" for k,v in params.items())+f"&apikey={KEY}"
    return json.loads(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"r/1"}),timeout=35).read())
def get_source(chainid,addr):
    r=esv2(chainid,{"module":"contract","action":"getsourcecode","address":addr}); res=r.get("result",[{}])[0]
    src=res.get("SourceCode") or ""
    if src.startswith("{"):  # multi-file json
        try:
            j=json.loads(src[1:-1]) if src.startswith("{{") else json.loads(src)
            src="\n".join((o.get("content","") if isinstance(o,dict) else str(o)) for o in (j.get("sources") or j).values())
        except: pass
    return src
def norm_types(params):
    # "address _to, uint256 amount" -> "address,uint256"
    out=[]
    for p in params.split(","):
        p=p.strip()
        if not p: continue
        p=re.sub(r"\b(memory|calldata|storage|payable|indexed)\b","",p).strip()
        t=p.split()[0] if p.split() else p
        out.append(t)
    return ",".join(out)
def truth_functions(src):
    """external/public state-changing functions -> {canonical_sig: gated_bool}. Best-effort source parse."""
    truth={}
    # match: function NAME( params ) <tail up to { or ;>
    for m in re.finditer(r"function\s+([A-Za-z0-9_]+)\s*\(([^;{}]*?)\)\s*([^;{}]*?)\{", src, re.S):
        name,params,tail=m.group(1),m.group(2),m.group(3)
        if not re.search(r"\b(external|public)\b",tail): continue
        if re.search(r"\b(view|pure)\b",tail): continue  # access only meaningful for state-changing
        sig=f"{name}({norm_types(params)})"
        gated=bool(AUTH_MODS.search(tail))
        truth[sig]=gated
    return truth
def selector(sig):
    try: return subprocess.run(["cast","sig",sig],capture_output=True,text=True,timeout=15).stdout.strip()
    except: return None
def predict(rpcurl,addr,sel,sig):
    acc,conf,ev=classify(rpcurl,addr,sel[2:],sig,None)  # -> 'gated' | 'permissionless' | 'unknown'
    return acc,ev
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--rpc",default="https://bsc-rpc.publicnode.com"); a=ap.parse_args()
    total=0; caught=0; safe_unknown=0; DANGER=0; false_gated=0; perm_ok=0; conservative=0
    for label,chainid,addr in CORPUS:
        src=get_source(chainid,addr)
        if not src: print(f"[skip] {label}: no source"); continue
        truth=truth_functions(src); c_tot=0; c_danger=0
        for sig,gated in truth.items():
            sel=selector(sig)
            if not sel or not sel.startswith("0x"): continue
            pred,ev=predict(a.rpc,addr,sel,sig)
            total+=1; c_tot+=1
            if gated:
                if pred=="gated": caught+=1
                elif pred=="unknown": safe_unknown+=1
                else: DANGER+=1; c_danger+=1; print(f"  !! FALSE-PERMISSIONLESS {label}.{sig}  (gated truth, pred perm) ev={ev}")
            else:
                if pred=="permissionless": perm_ok+=1
                elif pred=="unknown": conservative+=1
                else: false_gated+=1; print(f"  ~ false-gated {label}.{sig} ev={ev}")
        print(f"[{label}] {c_tot} fns, dangerous={c_danger}")
    print(f"\n=== CORPUS (3-way: gated / permissionless / unknown) ===  functions={total}")
    print(f"  gated truth : caught={caught}  safe-unknown={safe_unknown}  DANGEROUS false-perm={DANGER}")
    print(f"  perm  truth : correct={perm_ok}  conservative-unknown={conservative}  false-gated={false_gated}")
    print(f"  SAFETY METRIC (false-permissionless on a gated fn) = {DANGER}  [MUST be 0]")
    asserted=caught+perm_ok+false_gated
    print(f"  asserted correct = {(caught+perm_ok)}/{asserted} ; {safe_unknown+conservative} downgraded to unknown (manual)")
    print("  target: DANGEROUS=0 (never call a gated fn permissionless); maximize caught+perm_ok; minimize unknowns over time.")
if __name__=="__main__": main()
