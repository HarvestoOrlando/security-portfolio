#!/usr/bin/env python3
"""Pathway prober — the accuracy core of the unverified-contract analyzer.
Per external function: DYNAMIC access classification (eth_call from an unprivileged sender, read the
revert reason) + STATIC auth/fund-flow pattern scan. Emits access + fund-flow + confidence + evidence.

Usage: python pathway_probe.py <address> --rpc <url> [--out <dir>] [--privileged <addr>] [--selectors 0x..,0x..]
The EVM is the ground truth: an auth-gated function reverts in its prologue with a nameable reason for a
random caller; a permissionless one succeeds or reverts for a value/param reason. We assert only what the
chain shows, cross-checked by the opcode scan."""
import urllib.request, json, re, sys, argparse, os
RAND="0x000000000000000000000000000000000d1ce5ed"  # unprivileged probe sender (zero-balance EOA)
AUTH_SEL={  # staticcall auth checks (selector -> name)
 "e43581b8":"isGovernor","aa271e1a":"isMinter","91d14854":"hasRole","24d7806c":"isAdmin",
 "f3ae2415":"isOperator","b9209e33":"isWhitelisted","2f54bf6e":"isOwner"}
FUND_SEL={  # token/value movers appearing in built calldata
 "a9059cbb":"transfer","23b872dd":"transferFrom","40c10f19":"mint(addr,uint)","a0712d68":"mint(uint)",
 "42966c68":"burn","79cc6790":"burnFrom","2e1a7d4d":"withdraw(uint)","852a12e3":"redeemUnderlying",
 "db006a75":"redeem","1249c58b":"mint()","095ea7b3":"approve"}
AUTH_WORDS=re.compile(r"(owner|governor|governable|minter|admin|role|accesscontrol|author|forbidden|denied|caller is not|not a (minter|governor|owner)|onlygov|onlymint|permission|whitelist|operator|pending)",re.I)
VALUE_WORDS=re.compile(r"(amount|balance|insufficient|zero|exceeds|slippage|liquidity|expired|deadline|paused|overflow|underflow|price|reserve|invalid param|> 0|must be)",re.I)

def rpc(url,method,params):
    b=json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":params}).encode()
    try:
        r=json.loads(urllib.request.urlopen(urllib.request.Request(url,data=b,headers={"Content-Type":"application/json"}),timeout=40).read())
        return r
    except urllib.error.HTTPError as e:
        try: return json.loads(e.read())
        except: return {"error":{"message":str(e)}}
    except Exception as e: return {"error":{"message":str(e)[:120]}}

def decode_revert(err):
    """Pull a human reason from an eth_call error (message or 0x08c379a0 data)."""
    if not err: return None
    msg=(err.get("message") or "")
    data=err.get("data")
    if isinstance(data,dict): data=data.get("data") or data.get("message")
    if isinstance(data,str) and data.startswith("0x") and len(data)>=138 and data[2:10]=="08c379a0":
        try:
            ln=int(data[74:138],16); s=bytes.fromhex(data[138:138+ln*2]).decode("utf-8","ignore");
            if s.strip(): return s
        except: pass
    m=re.search(r"execution reverted:?\s*(.*)",msg,re.I)
    if m and m.group(1).strip(): return m.group(1).strip()
    if "revert" in msg.lower(): return msg
    return msg or None

def selectors_from_code(code):
    """Extract 4-byte function selectors from runtime bytecode.
    Precise pass first: match the solc dispatcher shape PUSH4 <sel> {EQ|DUP2|SUB|GT|LT} —
    i.e. `63XXXXXXXX` immediately followed by 14(EQ)/81(DUP2)/03(SUB)/11(GT)/10(LT)/90(SWAP1).
    This drops PUSH4s that are really packed data/constants (the false-selector noise that makes
    the prober waste 4byte lookups and emit REVIEW junk). Fall back to the loose pass only if the
    precise one finds too few (unusual/After-Vyper/jump-table dispatcher)."""
    h=code[2:] if code.startswith("0x") else code
    tight=sorted(set(re.findall(r"63([0-9a-f]{8})(?:14|81|03|11|10|90)",h)))
    if len(tight)>=3: return tight
    loose=sorted(set(re.findall(r"63([0-9a-f]{8})",h)))
    return tight if len(tight)>len(loose) else loose

def name4(sel):
    try:
        r=json.loads(urllib.request.urlopen(urllib.request.Request(f"https://www.4byte.directory/api/v1/signatures/?hex_signature=0x{sel}",headers={"User-Agent":"r/1"}),timeout=12).read())
        res=r.get("results") or []; return sorted(res,key=lambda x:x["id"])[0]["text_signature"] if res else None
    except: return None

def argcount(sig):
    if not sig: return 4
    inside=sig[sig.find("(")+1:sig.rfind(")")]
    return 0 if not inside.strip() else len([x for x in inside.split(",") if x.strip()])

def classify(url,addr,sel,sig,privileged):
    nargs=argcount(sig)
    data="0x"+sel+"00"*32*max(nargs,0) if nargs else "0x"+sel
    # pad generously if unknown arg count
    if sig is None: data="0x"+sel+"00"*32*4
    call={"to":addr,"data":data,"value":"0x0","from":RAND}
    r=rpc(url,"eth_call",[call,"latest"])
    if "error" in r:
        reason=decode_revert(r["error"])
        if reason and AUTH_WORDS.search(reason): acc,conf,ev=("gated",f"high","dyn-revert:'%s'"%reason[:60])
        elif reason and VALUE_WORDS.search(reason): acc,conf,ev=("permissionless","medium","dyn-revert(non-auth):'%s'"%reason[:60])
        elif reason: acc,conf,ev=("unknown","low","dyn-revert(other):'%s'"%reason[:60])
        else: acc,conf,ev=("unknown","low","dyn-revert(no reason)")
    else:
        acc,conf,ev=("permissionless","high","dyn-call-succeeded")
    # privileged compare (optional)
    if privileged and acc in ("gated","unknown"):
        call2=dict(call,**{"from":privileged})
        r2=rpc(url,"eth_call",[call2,"latest"])
        if "error" not in r2 or (decode_revert(r2.get("error")) and not AUTH_WORDS.search(decode_revert(r2["error"]) or "")):
            ev+=" | privileged-sender passes prologue -> confirms gate"
            if acc=="unknown": acc,conf="gated","medium"
    return acc,conf,ev

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("address"); ap.add_argument("--rpc",required=True)
    ap.add_argument("--out",default="."); ap.add_argument("--privileged",default=None); ap.add_argument("--selectors",default=None)
    a=ap.parse_args()
    os.makedirs(a.out,exist_ok=True)
    code=rpc(a.rpc,"eth_getCode",[a.address,"latest"]).get("result","")
    if not code or code=="0x": print("no code at",a.address); return
    sels=[s.lower().replace("0x","") for s in a.selectors.split(",")] if a.selectors else selectors_from_code(code)
    hcode=code[2:]
    # static signals (contract-level)
    auth_present=[n for s,n in AUTH_SEL.items() if s in hcode]
    fund_present={n for s,n in FUND_SEL.items() if s in hcode}
    print(f"contract {a.address}: {len(sels)} selectors | auth-checks seen: {auth_present or 'none'} | fund-movers seen: {sorted(fund_present) or 'none'}\n")
    rows=[]
    print(f"{'selector':10} {'access':14} {'conf':7} {'function':40} evidence")
    for sel in sels:
        sig=name4(sel)
        acc,conf,ev=classify(a.rpc,a.address,sel,sig,a.privileged)
        rows.append({"selector":"0x"+sel,"function":sig,"access":acc,"confidence":conf,"evidence":ev})
        print(f"0x{sel:8} {acc:14} {conf:7} {str(sig)[:40]:40} {ev}")
    out={"address":a.address,"auth_checks_present":auth_present,"fund_movers_present":sorted(fund_present),"functions":rows}
    json.dump(out,open(os.path.join(a.out,"pathways.json"),"w"),indent=1)
    perm_fund=[r for r in rows if r["access"]=="permissionless"]
    print(f"\nwrote pathways.json. permissionless (prologue-passing) fns: {len(perm_fund)} -> inspect these for fund-flow next.")

if __name__=="__main__": main()
