import os
#!/usr/bin/env python3
"""Batch mode — the hunting weapon. Enumerate contracts (a deployer's creates, or an explicit list),
prefilter to FUNDED + UNVERIFIED (the drain target class), probe each with the dynamic pathway
classifier, and auto-flag any PERMISSIONLESS FUND-MOVER. Carries the 0-false-permissionless safety:
only high-confidence 'permissionless' + an OUT-shaped fund fn is flagged HOT; ambiguous -> REVIEW.

A HOT flag is a CANDIDATE, not a proven bug — a human/LLM then judges if the outflow is unauthorized
/ mispriced (vs a fair AMM swap). But it cuts a chain of unverified contracts down to the few worth
a fork PoC.

Usage:
  python batch_scan.py --deployer 0x.. --chainid 56 --rpc <url> [--min-usd 1000]
  python batch_scan.py --addresses 0xa,0xb,.. --chainid 1 --rpc <url>
  python batch_scan.py --addresses-file list.txt --chainid 56 --rpc <url> --out <dir>
"""
import urllib.request, json, re, sys, os, argparse, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathway_probe import classify, name4, selectors_from_code
KEY=os.environ.get("ETHERSCAN_KEY","")
# per-chain value basket (token -> (addr, usd_price_approx)); native handled separately
BASKETS={
 1:{"USDC":("0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",1,6),"USDT":("0xdAC17F958D2ee523a2206206994597C13D831ec7",1,6),
    "DAI":("0x6B175474E89094C44Da98b954EedeAC495271d0F",1,18),"WETH":("0xC02aaa39b223FE8D0A0e5C4F27eAD9083C756Cc2",3300,18),
    "WBTC":("0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599",95000,8)},
 56:{"USDT":("0x55d398326f99059fF775485246999027B3197955",1,18),"BUSD":("0xe9e7CEA3DedcA5984780Bafc599bD69ADd087D56",1,18),
    "USDC":("0x8AC76a51cc950d9822D68b83fE1Ad97B32Cd580d",1,18),"WBNB":("0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c",900,18),
    "CAKE":("0x0E09FaBB73Bd3Ade0a17ECC321fD13a19e81cE82",2.5,18),"BTCB":("0x7130d2A12B9BCbFAe4f2634d864A1Ee1Ce3Ead9c",95000,18)},
}
NATIVE_PX={1:3300,56:900,42161:3300,10:3300,8453:3300,137:0.5}
FUND_OUT=re.compile(r"(withdraw|redeem|claim|sweep|rescue|recover|exit|unstake|harvest|collect|sell|remove(liquidity)?|transfer|send|mint|borrow|flash|skim|drain|emergency|migrate|salvage|take)",re.I)
FUND_NEUTRAL=re.compile(r"(deposit|stake|addliquidity|buy|purchase|supply|provide|swapexact|wrap)",re.I)
def esv2(chainid,params):
    u=f"https://api.etherscan.io/v2/api?chainid={chainid}"+"".join(f"&{k}={v}" for k,v in params.items())+f"&apikey={KEY}"
    for _ in range(4):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"r/1"}),timeout=35).read())
        except Exception: time.sleep(1.0)
    return {}
def rpc(url,m,p):
    b=json.dumps({"jsonrpc":"2.0","id":1,"method":m,"params":p}).encode()
    try: return json.loads(urllib.request.urlopen(urllib.request.Request(url,data=b,headers={"Content-Type":"application/json"}),timeout=30).read()).get("result")
    except: return None
def enc_a(a): return a.lower().replace("0x","").rjust(64,"0")
def balof(url,tok,who):
    r=rpc(url,"eth_call",[{"to":tok,"data":"0x70a08231"+enc_a(who)},"latest"])
    try: return int(r,16)
    except: return 0
def enumerate_deployer(chainid,dep):
    seen=set()
    tx=esv2(chainid,{"module":"account","action":"txlist","address":dep,"startblock":0,"endblock":999999999,"page":1,"offset":10000,"sort":"asc"})
    for t in (tx.get("result") or []):
        if isinstance(t,dict) and t.get("to") in ("",None) and t.get("contractAddress"): seen.add(t["contractAddress"].lower())
    itx=esv2(chainid,{"module":"account","action":"txlistinternal","address":dep,"startblock":0,"endblock":999999999,"page":1,"offset":10000,"sort":"asc"})
    for t in (itx.get("result") or []):
        if isinstance(t,dict) and t.get("type")=="create" and t.get("contractAddress"): seen.add(t["contractAddress"].lower())
    return sorted(seen)
def verified(chainid,addr):
    r=esv2(chainid,{"module":"contract","action":"getsourcecode","address":addr})
    res=(r.get("result") or [{}])[0] if isinstance(r.get("result"),list) else {}
    return bool(res.get("ContractName"))
def value_usd(url,chainid,addr):
    tot=0.0
    for sym,(ta,px,dec) in BASKETS.get(chainid,{}).items():
        tot+=balof(url,ta,addr)/10**dec*px
    nat=rpc(url,"eth_getBalance",[addr,"latest"])
    try: tot+=int(nat,16)/1e18*NATIVE_PX.get(chainid,0)
    except: pass
    return tot
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--deployer"); ap.add_argument("--addresses"); ap.add_argument("--addresses-file")
    ap.add_argument("--chainid",type=int,required=True); ap.add_argument("--rpc",required=True)
    ap.add_argument("--min-usd",type=float,default=1000); ap.add_argument("--out",default="."); ap.add_argument("--probe-unfunded",action="store_true")
    a=ap.parse_args(); os.makedirs(a.out,exist_ok=True)
    if a.deployer: cands=enumerate_deployer(a.chainid,a.deployer)
    elif a.addresses: cands=[x.strip().lower() for x in a.addresses.split(",") if x.strip()]
    elif a.addresses_file: cands=[l.strip().lower() for l in open(a.addresses_file) if l.strip().startswith("0x")]
    else: ap.error("need --deployer or --addresses or --addresses-file")
    print(f"candidates: {len(cands)}  (chain {a.chainid}, min ${a.min_usd:,.0f})")
    # prefilter: contract + unverified + funded
    targets=[]
    for c in cands:
        code=rpc(a.rpc,"eth_getCode",[c,"latest"]) or "0x"
        if len(code)<=2: continue
        ver=verified(a.chainid,c)
        val=value_usd(a.rpc,a.chainid,c)
        tag="verified" if ver else "UNVERIFIED"
        if val>=a.min_usd or (a.probe_unfunded and not ver):
            print(f"  {c} ${val:,.0f} {tag}{' (would audit as source)' if ver else ''}")
            if not ver: targets.append((c,val))
    print(f"\nfunded UNVERIFIED targets to probe: {len(targets)}\n")
    hits=[]
    for addr,val in sorted(targets,key=lambda x:-x[1]):
        code=rpc(a.rpc,"eth_getCode",[addr,"latest"]) or ""
        hot=[]; review=[]
        for sel in selectors_from_code(code):
            sig=name4(sel)
            acc,conf,ev=classify(a.rpc,addr,sel,sig,None)
            if acc=="permissionless" and conf=="high":
                nm=sig or ""
                if sig and FUND_OUT.search(nm) and not FUND_NEUTRAL.search(nm): hot.append((f"0x{sel}",sig,ev))
                elif not sig: review.append((f"0x{sel}",None,ev))  # permissionless unknown-name on funded contract
        if hot or review:
            hits.append({"address":addr,"value_usd":round(val),"HOT":hot,"REVIEW":review})
            print(f"=== {addr}  ${val:,.0f} ===")
            for s,n,e in hot: print(f"   HOT    {s} {n}")
            for s,n,e in review: print(f"   review {s} (permissionless, unnamed) {e[:50]}")
    json.dump({"chainid":a.chainid,"min_usd":a.min_usd,"targets":len(targets),"hits":hits},open(os.path.join(a.out,"batch_hits.json"),"w"),indent=1)
    nhot=sum(len(h["HOT"]) for h in hits)
    print(f"\nwrote batch_hits.json. funded-unverified={len(targets)}  contracts-with-HOT={sum(1 for h in hits if h['HOT'])}  total HOT fns={nhot}")
    print("HOT = permissionless + OUT-shaped fund fn on a funded contract -> fork-PoC candidates (judge authorization/pricing). 0-false-permissionless safety carried from the prober.")
if __name__=="__main__": main()
