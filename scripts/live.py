#!/usr/bin/env python3
"""Live execution layer (real orders on Polymarket CLOB).

SAFETY
------
* Default mode is `--dry-run`: it builds the exact order intents and prints
  them; it never signs or sends anything.
* `--live` additionally requires `--confirm-live` AND the env vars
  PRIVATE_KEY + POLY_FUNDER (+ optional POLY_SIG_TYPE, default 1 = proxy
  wallet).  Without all of them it refuses to run.
* All traffic goes through the SOCKS5 proxy (ALL_PROXY env), because this host
  blackholes *.polymarket.com.

What it does per cycle (same quoting logic as shadow.py):
  1. read the latest recorded books, weather p_yes, universe
  2. compute target quotes (quote_engine, weather gating, pair completion)
  3. cancel open orders that are no longer wanted
  4. place the wanted quotes as GTC limit buys (maker)
  5. (optional) merge complete sets back to USDC

The merge step needs the CTF contract call `mergePositions`; it is implemented
but UNTESTED on mainnet (no funded account available here).  Use it first with
a tiny size on one bucket.

NOTE for going live: this file reuses the SHADOW desk's virtual inventory as
the risk input.  In real trading, replace it with the account's actual
positions (data-api /positions?user=<funder>) before sizing any order.
"""
import os, sys, json, time, argparse, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HOST = "https://clob.polymarket.com"
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
for k in ('ALL_PROXY', 'all_proxy', 'HTTPS_PROXY', 'https_proxy'):
    os.environ.setdefault(k, PROXY)

CFG = dict(size=20, min_size=5, min_edge=0.01, tick=0.001, improve=1,
           min_vol24=25, max_spread=0.15, mid_tol=0.02, min_p_side=0.02,
           max_quotes=250, max_exposure=2000.0)

def build_client(live):
    from py_clob_client.client import ClobClient
    key = os.environ.get('PRIVATE_KEY')
    funder = os.environ.get('POLY_FUNDER')
    sig = int(os.environ.get('POLY_SIG_TYPE', '1'))
    if not live:
        return ClobClient(HOST, chain_id=137)          # level 0: read only
    if not key or not funder:
        raise SystemExit("refusing to go live: set PRIVATE_KEY and POLY_FUNDER")
    c = ClobClient(HOST, chain_id=137, key=key, signature_type=sig, funder=funder)
    c.set_api_creds(c.create_or_derive_api_creds())
    return c

def target_quotes():
    """Same quote generation as the shadow desk, from the recorded tape."""
    import shadow
    st = shadow.load_state()
    books_new, _ = shadow.tail_jsonl('data/tape/books.jsonl', 0)
    books = shadow.latest_books(books_new, {'_books_last': {}}, 900)
    uni, tok, vol = shadow.load_universe()
    pys, _ = shadow.load_pyes()
    inv = {c: (p['yes'], p['no'],
               (p['yes_cost'] / p['yes'] if p['yes'] else 0.0),
               (p['no_cost'] / p['no'] if p['no'] else 0.0))
           for c, p in st['positions'].items() if p['yes'] or p['no']}
    return shadow.make_quotes(books, tok, vol, pys, st), st

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='connectivity + market reads only')
    ap.add_argument('--live', action='store_true')
    ap.add_argument('--confirm-live', action='store_true')
    ap.add_argument('--merge', action='store_true', help='also merge complete sets')
    a = ap.parse_args()

    live = a.live and a.confirm_live
    c = build_client(live)
    print(f"client mode: {'LIVE' if live else 'read-only'}   host={HOST}")

    if a.check:
        print("get_ok        :", c.get_ok())
        print("server time   :", c.get_server_time())
        u = json.load(open('data/tape/universe.json'))
        tok = u[0]['yes']
        print("tick size     :", c.get_tick_size(tok), "  (sample token)")
        print("neg risk      :", c.get_neg_risk(tok))
        if live:
            print("address       :", c.get_address())
            print("balance       :", c.get_balance_allowance())
        return

    quotes, st = target_quotes()
    intents = []
    for score, cond, yo, no in quotes:
        for leg, o in (('yes', yo), ('no', no)):
            if o: intents.append(dict(cond=cond, leg=leg, token=o['token'],
                                      price=o['price'], size=o['size']))
    print(f"target quotes: {len(intents)} legs over {len(quotes)} buckets "
          f"(inventory cost ${sum(p['yes_cost']+p['no_cost'] for p in st['positions'].values()):.0f})")
    for it in intents[:12]:
        print(f"  BUY {it['leg']:<3} {it['price']:.3f} x {it['size']:<4} {it['cond'][:16]}")
    if len(intents) > 12: print(f"  ... +{len(intents)-12} more")

    if not live:
        print("\nDRY RUN: nothing signed or sent.  Add --live --confirm-live to trade.")
        return

    from py_clob_client.clob_types import OrderArgs, OrderType
    from py_clob_client.order_builder.constants import BUY
    # cancel orders we no longer want
    open_orders = c.get_orders() or []
    want = {(i['token'], round(i['price'], 4)) for i in intents}
    stale = [o for o in open_orders
             if (o.get('asset_id'), round(float(o.get('price', 0)), 4)) not in want]
    if stale:
        ids = [o['id'] for o in stale]
        print(f"cancelling {len(ids)} stale orders")
        c.cancel_orders(ids)
    have = {(o.get('asset_id'), round(float(o.get('price', 0)), 4)) for o in (c.get_orders() or [])}
    placed = 0
    for it in intents:
        if (it['token'], round(it['price'], 4)) in have: continue
        try:
            order = c.create_order(OrderArgs(token_id=it['token'], price=it['price'],
                                             size=it['size'], side=BUY))
            r = c.post_order(order, OrderType.GTC)
            placed += 1
            print("placed", r.get('orderID'), it['cond'][:14], it['leg'], it['price'], it['size'])
        except Exception as e:
            print("order error:", type(e).__name__, str(e)[:160])
    print(f"placed {placed} orders")
    if a.merge:
        merge_complete_sets(c, st)

def merge_complete_sets(client, st):
    """Merge 1 Yes + 1 No back into $1 USDC via the CTF contract.

    UNTESTED here (no funded wallet).  Requires web3 + the conditional tokens
    ABI; partition [1, 2] = binary outcome slots.
    """
    from web3 import Web3
    rpc = os.environ.get('POLYGON_RPC', 'https://polygon-rpc.com')
    w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs=dict(proxies=dict(https=PROXY, http=PROXY))))
    ct = w3.to_checksum_address("0x4D97DCd97eC945f40cF65F87097ACe5EA0476045")
    usdc = w3.to_checksum_address("0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174")
    zero32 = b'\x00' * 32
    abi = [dict(name='mergePositions', type='function', stateMutability='nonpayable',
                inputs=[dict(name='collateralToken', type='address'),
                        dict(name='parentCollectionId', type='bytes32'),
                        dict(name='conditionId', type='bytes32'),
                        dict(name='partition', type='uint256[]'),
                        dict(name='amount', type='uint256')],
                outputs=[])]
    c = w3.eth.contract(address=ct, abi=abi)
    acct = w3.eth.account.from_key(os.environ['PRIVATE_KEY'])
    for cond, pos in st['positions'].items():
        m = min(pos['yes'], pos['no'])
        if m < 1: continue
        amt = int(m * 10**6)   # USDC has 6 decimals
        tx = c.functions.mergePositions(usdc, zero32, bytes.fromhex(cond[2:]), [1, 2], amt) \
              .build_transaction(dict(from_=acct.address, nonce=w3.eth.get_transaction_count(acct.address),
                                      gas=300000, maxFeePerGas=w3.to_wei(60, 'gwei'),
                                      maxPriorityFeePerGas=w3.to_wei(30, 'gwei')))
        signed = acct.sign_transaction(tx)
        h = w3.eth.send_raw_transaction(signed.raw_transaction)
        print("merge", cond[:14], amt/1e6, "->", h.hex())

if __name__ == '__main__':
    main()
