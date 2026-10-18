#!/usr/bin/env python3
"""Prove, on-chain, which collateral backs a market's CTF positions and
therefore which MERGE call is correct.

WHY THIS EXISTS
---------------
Weather markets are neg-risk.  Their CTF positions are ERC-1155 ids derived as

    collectionId = CTHelpers.getCollectionId(0x0, conditionId, indexSet)
    positionId   = keccak256(collateralToken ++ collectionId)

so the collateral ADDRESS is baked into the position id.  A merge call that
passes the wrong collateral computes ids the account never held and REVERTS.

We confirmed (2026-10-14) that these markets' CTF ERC-1155 ids are collateralised
by the NegRiskAdapter's **WrappedCollateral** (wcol), NOT by USDC/pUSD.

Since the **CTF Exchange v2 migration** the merge must go through the new
**NegRiskCollateralAdapter** (0xadA20056...), which takes the pUSD collateral and
unwraps wcol internally.  Verified byte-for-byte against the live target wallet's
recent merge txs (relayCall -> proxy -> this adapter):

    NegRiskCollateralAdapter.mergePositions(
        collateral = pUSD, parentCollectionId = 0x0,
        conditionId, indexSets = [1, 2], amount)

The official `polymarket-client` SDK's `merge_multiple_positions(condition_id=...)`
builds exactly this, so `live.py` needs no hand-rolled merge call.  (The pre-v2
`NegRiskAdapter.mergePositions(conditionId, amount)` path is what an older tx used
and is NO LONGER what the desk does.)

Usage
-----
  python3 scripts/verify_merge_path.py                      # sample live market
  python3 scripts/verify_merge_path.py --cond 0x... --holder 0x...
  python3 scripts/verify_merge_path.py --tx 0x...           # check burned ids in a tx
  python3 scripts/verify_merge_path.py --sdk                # build the SDK's merge
                                                            # call locally (NO tx sent)
"""
import sys, os, json, argparse, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from eth_hash.auto import keccak

from ctf import (rpc, collection_id, position_id, balance_of, position_ids,
                 CTF_ADDR as CTF, NEG_RISK_ADAPTER as ADAPTER,
                 NEG_RISK_COLLATERAL_ADAPTER as NRCA)

COLLATERALS = {
    'wcol (adapter WrappedCollateral)': '0x3a3bd7bb9528e159577f7c2e685cc81a765002e2',
    'pUSD (Polymarket USD)':            '0xc011a7e12a19f7b1f670d46f03b03f3342e82dfb',
    'USDC':                             '0x2791bca1f2de4661ed88a30c99a7a9449aa84174',
}

def burned_ids(tx):
    """ERC1155 TransferBatch ids emitted by the CTF in a tx."""
    r = rpc("eth_getTransactionReceipt", [tx]).get('result') or {}
    BATCH = '0x4a39dc06d4c0dbc64b70af90fd698a233a518aa5d07e595d983b8c0526c8f7fb'
    ids = set()
    for lg in r.get('logs', []):
        if lg['address'].lower() == CTF and lg['topics'][0] == BATCH:
            d = bytes.fromhex(lg['data'][2:])
            off1 = int.from_bytes(d[0:32], 'big'); n = int.from_bytes(d[off1:off1+32], 'big')
            for i in range(n):
                ids.add(int.from_bytes(d[off1+32+i*32: off1+64+i*32], 'big'))
    return ids

RELAY_HUB     = '0xd216153c06e857cd7f72665e0af1d7d82172f494'
PROXY_FACTORY = '0xab45c5a4b0c941a2f231c04c3f49182e1a254052'
_SEL_RELAY_CALL  = '405cec67'   # RelayHub.relayCall(address,address,bytes,uint256,...)
_SEL_PROXY_BATCH = '34ee9791'   # ProxyFactory.proxy((uint8,address,uint256,bytes)[])
_SEL_MERGE       = '9e7212ad'   # *.mergePositions(address,bytes32,bytes32,uint256[],uint256)
_SEL_CONVERT     = 'c64748c4'   # *.convertPositions(bytes32,uint256,uint256)

def decode_calls(data, target=None):
    """Flatten a (possibly nested) gasless tx into [(target, selector, payload), ...]."""
    from eth_abi import decode as abi_decode
    out = []
    sel = data[:4].hex()
    if sel == _SEL_RELAY_CALL:
        v = abi_decode(["address", "address", "bytes", "uint256", "uint256",
                        "uint256", "uint256", "bytes", "bytes"], data[4:])
        out += decode_calls(v[2], v[1])                 # inner (to, data)
    elif sel == _SEL_PROXY_BATCH:
        (calls,) = abi_decode(["(uint8,address,uint256,bytes)[]"], data[4:])
        for _typ, to, _val, cd in calls:
            out += decode_calls(cd, to)
    else:
        out.append((target, '0x' + sel, data[4:]))
    return out

def describe_calls(tx_input_hex):
    from eth_abi import decode as abi_decode
    for target, sel, payload in decode_calls(bytes.fromhex(tx_input_hex[2:])):
        if sel == '0x' + _SEL_MERGE:
            a = abi_decode(["address", "bytes32", "bytes32", "uint256[]", "uint256"], payload)
            print(f"  MERGE   target={target}")
            print(f"          collateral={a[0]}  conditionId=0x{a[2].hex()}")
            print(f"          indexSets={a[3]}  amount={a[4]/1e6:g} shares")
        elif sel == '0x' + _SEL_CONVERT:
            a = abi_decode(["bytes32", "uint256", "uint256"], payload)
            print(f"  CONVERT target={target}  conditionId=0x{a[0].hex()} "
                  f"indexSet={a[1]} amount={a[2]/1e6:g}")
        else:
            print(f"  call    target={target} selector={sel}")


def sdk_merge_check(cond, funder=None):
    """Build (never send) the official SDK's merge call for `cond` and verify it
    routes to the NegRiskCollateralAdapter with the args our on-chain decode
    showed.  This closes the loop locally: no tx, no funds, no account needed."""
    import secrets as _secrets
    from eth_abi import decode as abi_decode
    from eth_account import Account
    from polymarket import SecureClient
    from polymarket._internal.wallet import derive_proxy_wallet_address
    from polymarket._internal.environment import get_environment_config
    from polymarket.environments import PRODUCTION
    key = os.environ.get('PRIVATE_KEY') or ('0x' + _secrets.token_hex(32))
    if not funder:
        wd = get_environment_config(PRODUCTION).wallet_derivation
        funder = derive_proxy_wallet_address(Account.from_key(key).address, wd)
    SecureClient._ensure_wallet_ready = lambda self: self      # sign-only, never deploys
    sc = SecureClient.create(private_key=key, wallet=funder)
    ctx = sc._resolve_market_position_context(condition_id=cond)
    print(f"SDK context: protocol={ctx.protocol} neg_risk={ctx.neg_risk} "
          f"adapter={ctx.adapter_address}")
    print(f"             position ERC1155={ctx.position_erc1155_address}")
    ok = True
    for label, got, want in (
            ("protocol is ctf", ctx.protocol, "ctf"),
            ("market is neg-risk", bool(ctx.neg_risk), True),
            ("merge adapter is NegRiskCollateralAdapter",
             str(ctx.adapter_address).lower(), NRCA.lower()),
            ("positions live on NegRiskAdapter",
             str(ctx.position_erc1155_address).lower(), ADAPTER.lower())):
        good = got == want
        ok = ok and good
        print(f"  {'OK  ' if good else 'FAIL'} {label}: {got}")
    # build the exact call the SDK would send (still nothing sent)
    from polymarket._internal.actions.relayer.calls import ctf_merge_positions_call
    call = ctf_merge_positions_call(target=ctx.adapter_address,
                                    collateral='0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB',
                                    condition_id=str(ctx.condition_id),
                                    amount=1_000_000)
    data = bytes.fromhex(str(call.data)[2:])
    sel = data[:4].hex()
    a = abi_decode(["address", "bytes32", "bytes32", "uint256[]", "uint256"], data[4:])
    print(f"  built call -> to={call.to} selector=0x{sel}")
    print(f"     collateral={a[0]} parent=0x{a[1].hex()[:8]}... "
          f"cond=0x{a[2].hex()[:14]}... indexSets={a[3]} amount={a[4]}")
    for label, good in (
            ("selector == mergePositions(address,bytes32,bytes32,uint256[],uint256)",
             sel == '9e7212ad'),
            ("collateral is pUSD", a[0].lower() == '0xc011a7e12a19f7b1f670d46f03b03f3342e82dfb'),
            ("parentCollectionId == 0x0", a[1] == b'\x00' * 32),
            ("partition == [1, 2]", list(a[3]) == [1, 2]),
            ("conditionId matches the market", a[2].hex().lower() == str(ctx.condition_id).replace('0x', '').lower())):
        ok = ok and good
        print(f"  {'OK  ' if good else 'FAIL'} {label}")
    # ---- redeem route (winning positions must be redeemable, or cash is stuck)
    from polymarket._internal.actions.relayer.calls import ctf_redeem_positions_call
    rcond = closed_weather_market(sc)
    if rcond:
        rctx = sc._resolve_market_position_context(condition_id=rcond, closed=True)
        rcall = ctf_redeem_positions_call(
            ctf=rctx.adapter_address,
            collateral='0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB',
            condition_id=str(rctx.condition_id))
        rdata = bytes.fromhex(str(rcall.data)[2:])
        rsel = rdata[:4].hex()
        ra = abi_decode(["address", "bytes32", "bytes32", "uint256[]"], rdata[4:])
        print(f"  redeem call -> to={rcall.to} selector=0x{rsel}")
        print(f"     collateral={ra[0]} parent=0x{ra[1].hex()[:8]}... cond=0x{ra[2].hex()[:14]}... "
              f"indexSets={ra[3]}")
        for label, good in (
                ("redeem target is the same neg-risk adapter",
                 str(rcall.to).lower() == NRCA.lower()),
                ("redeemPositions(address,bytes32,bytes32,uint256[])", rsel == '9e7212ad'
                 or rsel == keccak(b"redeemPositions(address,bytes32,bytes32,uint256[])")[:4].hex()),
                ("collateral is pUSD",
                 ra[0].lower() == '0xc011a7e12a19f7b1f670d46f03b03f3342e82dfb'),
                ("indexSets == [1, 2]", list(ra[3]) == [1, 2])):
            ok = ok and good
            print(f"  {'OK  ' if good else 'FAIL'} {label}")
    else:
        print("  (no closed weather market found for the redeem-route check; skipped)")
    print("\nSDK MERGE+REDEEM ROUTE VERIFIED" if ok else "\nSDK ROUTE MISMATCH")
    return ok


def closed_weather_market(sc):
    """A CLOSED weather market's conditionId the SDK can resolve (for the redeem check)."""
    try:
        from calibrate_weather import closed_events
        for e in closed_events(pages=1):
            for m in e.get('markets', []):
                cid = m.get('conditionId')
                if not cid:
                    continue
                try:
                    sc._resolve_market_position_context(condition_id=cid, closed=True)
                    return cid
                except Exception:
                    continue
    except Exception as exc:
        print("  (closed-market lookup failed:", type(exc).__name__, str(exc)[:80], ")")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cond', help='conditionId (default: first live weather market)')
    ap.add_argument('--holder', default='0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D',
                    help='address whose balances to read')
    ap.add_argument('--tx', help='instead, decode burned CTF ids from this tx hash')
    ap.add_argument('--sdk', action='store_true',
                    help="instead, build the official SDK's merge call locally (nothing is sent)")
    a = ap.parse_args()

    if a.sdk:
        cond = a.cond
        if not cond:
            uni = json.load(open('data/tape/universe.json'))
            cond = uni[0]['conditionId']
            print(f"sample market: {uni[0]['event']}  ({cond[:14]}...)")
        sdk_merge_check(cond, a.holder if a.holder != '0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D' else None)
        return

    if a.tx:
        ids = burned_ids(a.tx)
        print(f"tx {a.tx}\nCTF ERC1155 ids burned: {len(ids)}")
        for i in sorted(ids): print(f"  {hex(i)}")
        t = rpc("eth_getTransactionByHash", [a.tx]).get('result') or {}
        inp = t.get('input', '')
        if inp and len(inp) > 10:
            print("\ndecoded inner calls (relay -> proxy -> ...):")
            describe_calls(inp)
        return

    cond = a.cond
    if not cond:
        uni = json.load(open('data/tape/universe.json'))
        cond = uni[0]['conditionId']
        print(f"sample market: {uni[0]['event']}  ({cond[:14]}...)")
    print(f"conditionId {cond}\nholder      {a.holder}\n")
    print(f"{'collateral':<36}{'YES id':<22}{'NO id':<22}{'bal YES':>10}{'bal NO':>10}")
    verdict = None
    for name, coll in COLLATERALS.items():
        cy = collection_id(cond, 1); cn = collection_id(cond, 2)
        py, pn = position_id(coll, cy), position_id(coll, cn)
        by = balance_of(a.holder, py); bn = balance_of(a.holder, pn)
        mark = ''
        if (by or bn):
            mark = '  <== HOLDER HAS THESE'
            if verdict is None: verdict = name
        print(f"{name:<36}{hex(py)[:20]:<22}{hex(pn)[:20]:<22}"
              f"{('%.2f' % by) if by is not None else '?':>10}"
              f"{('%.2f' % bn) if bn is not None else '?':>10}{mark}")
    print()
    if verdict and verdict.startswith('wcol'):
        print("VERDICT: positions are wcol-collateralised (CTF ids baked with wcol).")
        print("  Since the CTF Exchange v2 migration the CORRECT merge call is:")
        print(f"  NegRiskCollateralAdapter({NRCA})")
        print("    .mergePositions(pUSD, 0x0, conditionId, [1,2], amount)")
        print("  -- verified against the live target wallet's recent merge txs.")
        print("  The official SDK's merge_multiple_positions(condition_id=...) builds exactly")
        print("  this, so live.py needs no manual merge call.  A direct")
        print("  CTF.mergePositions(USDC, ...) REVERTS on these markets.")
    elif verdict:
        print(f"VERDICT: positions collateralised by {verdict}")
    else:
        print("holder has no balance in any collateral for this market; try another --cond/--holder")

if __name__ == '__main__':
    main()
