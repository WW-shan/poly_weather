#!/usr/bin/env python3
"""Gnosis Conditional-Tokens helpers for Polymarket's NEG-RISK weather markets.

Weather markets are neg-risk, and their CTF positions are ERC-1155 ids derived as

    collectionId = CTHelpers.getCollectionId(0x0, conditionId, indexSet)
    positionId   = keccak256(collateralToken ++ collectionId)

The COLLATERAL ADDRESS is baked into the position id, and for these markets it is
the NegRiskAdapter's **WrappedCollateral** (wcol) -- NOT USDC.  Verified on-chain
2026-10-14 by matching the ids burned in a real merge tx and by reading a live
holder's balances (scripts/verify_merge_path.py).

Consequence: `CTF.mergePositions(USDC, 0x0, cond, [1,2], amt)` computes ids the
account never held and reverts; the correct call is
`NegRiskAdapter.mergePositions(conditionId, amount)`.

No third-party deps beyond eth_hash (keccak); RPC goes through the SOCKS5 proxy.
"""
import os, json, time, subprocess

RPC = os.environ.get('POLYGON_RPC', 'https://polygon-bor-rpc.publicnode.com')
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')

CTF_ADDR         = "0x4D97DCd97eC945f40cF65F87097ACe5EA0476045"
USDC_ADDR        = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"
NEG_RISK_ADAPTER = "0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296"
WCOL_ADDR        = "0x3a3bd7bb9528e159577f7c2e685cc81a765002e2"

_P  = 21888242871839275222246405745257275088696311157297823662689037894645226208583
_B  = 3

def rpc(method, params, timeout=30):
    from eth_hash.auto import keccak  # noqa: F401  (ensures the dep is present)
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    # The public Polygon RPC intermittently answers with {"result": null,
    # "error": null} while throttling; without a retry that surfaces as a bogus
    # None approval/balance in --preflight.  Retry throttled/empty replies.
    last = {}
    for attempt in range(4):
        r = subprocess.run(['curl', '-s', '--max-time', str(timeout), '-X', 'POST',
                            '-H', 'Content-Type: application/json', '--data', body,
                            '--proxy', PROXY, RPC], capture_output=True, text=True)
        try: last = json.loads(r.stdout)
        except Exception: last = {}
        if last.get('result') is not None:
            return last
        err = last.get('error')
        msg = (err.get('message') if isinstance(err, dict) else str(err)) or ''
        if err and not any(k in msg.lower() for k in ('limit', 'rate', 'throttl', 'too many', 'timeout')):
            return last                        # genuine revert / bad request
        if attempt < 3:
            time.sleep(0.8 * (attempt + 1))
    return last

def _keccak(b):
    from eth_hash.auto import keccak
    return keccak(b)

def collection_id(cond_hex, index_set):
    """CTHelpers.getCollectionId(0, conditionId, indexSet) -- alt_bn128 curve maths."""
    cond = bytes.fromhex(cond_hex[2:])
    x1 = int.from_bytes(_keccak(cond + index_set.to_bytes(32, 'big')), 'big')
    odd = (x1 >> 255) != 0
    while True:
        x1 = (x1 + 1) % _P
        yy = (pow(x1, 3, _P) + _B) % _P
        y1 = pow(yy, (_P + 1) // 4, _P)        # _P % 4 == 3
        if (y1 * y1) % _P == yy: break
    if (odd and y1 % 2 == 0) or ((not odd) and y1 % 2 == 1): y1 = _P - y1
    if y1 % 2 == 1: x1 ^= (1 << 254)
    return x1.to_bytes(32, 'big')

def position_id(collateral, collectionId):
    return int.from_bytes(_keccak(bytes.fromhex(collateral[2:]) + collectionId), 'big')

def position_ids(cond_hex, collateral=WCOL_ADDR):
    """(yes_id, no_id) for a binary market under `collateral`."""
    return (position_id(collateral, collection_id(cond_hex, 1)),
            position_id(collateral, collection_id(cond_hex, 2)))

def balance_of(holder, pos_id, ctf=CTF_ADDR):
    """CTF ERC-1155 balance in whole shares (6 decimals), or None on RPC failure."""
    data = '0x' + _keccak(b"balanceOf(address,uint256)").hex()[:8] + \
           holder[2:].rjust(64, '0') + format(pos_id, '064x')
    r = rpc("eth_call", [{"to": ctf, "data": data}, "latest"])
    res = r.get('result')
    if not res or res == '0x': return None
    return int(res, 16) / 1e6


# ---------------------------------------------------------------- ERC-20 / ERC-1155 approvals
# Contracts a spot/neg-risk weather maker must be approved for (verified on-chain
# against the target wallet, which has MAX pUSD allowance + isApprovedForAll=1
# for exactly these).  NOTE: the SDK's `get_trading_approvals_state` also flags
# the *perps* deposit contract, which is irrelevant to weather trading -- use
# these direct on-chain reads as ground truth.
NEG_RISK_EXCHANGE_V2 = "0xe2222d279d744050d28e00520010520000310F59"
PUSD_ADDR            = "0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB"
COLLATERAL_ADAPTER   = "0xAdA100Db00Ca00073811820692005400218FcE1f"
NEG_RISK_COLLATERAL_ADAPTER = "0xadA2005600Dec949baf300f4C6120000bDB6eAab"

def allowance(token, owner, spender):
    """ERC-20 allowance(owner, spender) in raw base units, or None on RPC failure."""
    data = '0x' + _keccak(b"allowance(address,address)").hex()[:8] + \
           owner[2:].rjust(64, '0') + spender[2:].rjust(64, '0')
    res = rpc("eth_call", [{"to": token, "data": data}, "latest"]).get('result')
    if not res or res == '0x': return None
    return int(res, 16)


def erc20_balance(token, owner):
    """ERC-20 balanceOf(owner) in raw base units, or None on RPC failure."""
    data = '0x' + _keccak(b"balanceOf(address)").hex()[:8] + \
           owner[2:].rjust(64, '0')
    res = rpc("eth_call", [{"to": token, "data": data}, "latest"]).get('result')
    if not res or res == '0x': return None
    return int(res, 16)

def is_approved_for_all(owner, operator, ctf=CTF_ADDR):
    """ERC-1155 isApprovedForAll(owner, operator) -> bool, or None on RPC failure."""
    data = '0x' + _keccak(b"isApprovedForAll(address,address)").hex()[:8] + \
           owner[2:].rjust(64, '0') + operator[2:].rjust(64, '0')
    res = rpc("eth_call", [{"to": ctf, "data": data}, "latest"]).get('result')
    if not res or res == '0x': return None
    return int(res, 16) == 1

def weather_approvals(wallet):
    """On-chain readiness for a spot/neg-risk weather maker.

    Returns dict of {label: bool|None}; None means the RPC read failed.
    """
    out = {}
    for label, spender in (
            ("pUSD -> neg-risk exchange v2", NEG_RISK_EXCHANGE_V2),
            ("pUSD -> neg-risk adapter",     NEG_RISK_ADAPTER),
            ("pUSD -> collateral adapter",   COLLATERAL_ADAPTER),
            ("pUSD -> nr collateral adapter", NEG_RISK_COLLATERAL_ADAPTER)):
        a = allowance(PUSD_ADDR, wallet, spender)
        out[label] = None if a is None else (a > 0)
    for label, op in (
            ("CTF -> neg-risk exchange v2", NEG_RISK_EXCHANGE_V2),
            ("CTF -> neg-risk adapter",     NEG_RISK_ADAPTER)):
        out[label] = is_approved_for_all(wallet, op)
    return out
