"""Read-only Base preflight. Checks RPC identity and quote freshness; never signs or sends."""
from __future__ import annotations
import json, os, sys, time
from decimal import Decimal
from pathlib import Path
import requests

RPC = os.getenv("BASE_RPC_URL", "https://mainnet.base.org")
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
WETH = "0x4200000000000000000000000000000000000006"
KYBER = "https://aggregator-api.kyberswap.com/base/api/v1/routes"
CLIENT = os.getenv("KYBER_CLIENT_ID", "flash-arbitrage-readonly-preflight")

def rpc(method, params=None):
    r=requests.post(RPC,json={"jsonrpc":"2.0","id":1,"method":method,"params":params or []},timeout=20)
    r.raise_for_status()
    body=r.json()
    if body.get("error"): raise RuntimeError(str(body["error"]))
    return body["result"]

def quote(token_in, token_out, amount):
    r=requests.get(KYBER,params={"tokenIn":token_in,"tokenOut":token_out,"amountIn":amount},
                   headers={"X-Client-Id":CLIENT},timeout=25)
    r.raise_for_status()
    body=r.json()
    if body.get("code") not in (None,0,"0"): raise RuntimeError(str(body))
    summary=(body.get("data") or {}).get("routeSummary") or {}
    if not summary.get("amountOut"): raise RuntimeError("quote missing amountOut")
    return summary

def main():
    report={"mode":"read_only_preflight","transactions_sent":False,"signing_enabled":False,
            "execution_enabled":False,"checks":{},"block":None,"ready_for_live_execution":False}
    try:
        chain=int(rpc("eth_chainId"),16)
        report["checks"]["base_chain_id"]={"ok":chain==8453,"value":chain}
        block=rpc("eth_getBlockByNumber",["latest",False])
        report["block"]={"number":int(block["number"],16),"hash":block["hash"]}
        report["checks"]["rpc_latest_block"]={"ok":bool(block.get("hash"))}
        # Verify canonical token bytecode exists at the observed latest state.
        for name,address in (("USDC",USDC),("WETH",WETH)):
            code=rpc("eth_getCode",[address,"latest"])
            report["checks"][name+"_contract_code"]={"ok":code not in ("0x","0x0"),"address":address}
        # Fresh route quotes are observations only, not a same-transaction execution simulation.
        first=quote(USDC,WETH,"10000000000")
        second=quote(WETH,USDC,first["amountOut"])
        report["checks"]["two_leg_quotes"]={"ok":True,"method":"sequential quotes only",
            "usdc_to_weth_raw":first["amountOut"],"weth_to_usdc_raw":second["amountOut"]}
        report["checks"]["atomic_flashloan_simulation"]={"ok":False,
            "reason":"No audited receiver contract, pinned local-fork transaction simulation, or verified lender/DEX execution path is configured."}
        report["checks"]["execution_safety"]={"ok":False,"reason":"Live execution is deliberately disabled."}
    except Exception as exc:
        report["checks"]["preflight_error"]={"ok":False,"error":str(exc)}
    report["timestamp_utc"]=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())
    print(json.dumps(report,indent=2))
    return 0 if report["checks"].get("base_chain_id",{}).get("ok") and report["checks"].get("two_leg_quotes",{}).get("ok") else 1

if __name__=="__main__": sys.exit(main())
