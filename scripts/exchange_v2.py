#!/usr/bin/env python3
"""Polymarket **CTF Exchange v2** order construction for neg-risk weather markets.

WHY THIS EXISTS
---------------
Polymarket migrated its neg-risk (weather) markets to a new on-chain exchange:

    old (dead)  NegRisk CTF Exchange   0xC5d563A36AE78145C45a50134d48A1215220f80a
    new (live)  Polymarket CTF Exchange v2  0xe2222d279d744050d28e00520010520000310f59

The bundled client (`py-clob-client` 0.34.6 / `py_order_utils` 0.3.2) still
signs for the OLD exchange with EIP-712 domain version "1" and the OLD 13-field
Order struct, so every order it produces is rejected (wrong verifying contract
*and* wrong typehash).  Verified on-chain 2026-10-14:

  * the old neg-risk exchange emitted 0 logs in the last ~5h; the new one
    emitted >160k;
  * every recent fill for the target wallet is `matchOrders` on 0xe2222d27;
  * the new exchange's EIP-712 domain is
    (name="Polymarket CTF Exchange", version="2", chainId=137,
     verifyingContract=0xe2222d27);
  * the live Order struct is (Structs.sol, verified source on Sourcify):
        struct Order {
            uint256 salt; address maker; address signer; uint256 tokenId;
            uint256 makerAmount; uint256 takerAmount; uint8 side;
            uint8 signatureType; uint256 timestamp; bytes32 metadata;
            bytes32 builder; bytes signature;
        }
    ORDER_TYPEHASH = keccak256("Order(uint256 salt,address maker,address signer,
        uint256 tokenId,uint256 makerAmount,uint256 takerAmount,uint8 side,
        uint8 signatureType,uint256 timestamp,bytes32 metadata,bytes32 builder)");
  * `hashOrder(order)` on the exchange reproduces our local digest exactly, and
    the two maker orders in a real fill tx recover to the order's `signer` field.

Collateral for this exchange is **pUSD** (Polymarket USD, 0xc011a7e1...), NOT
USDC; the CTF positions are wcol-collateralised (see scripts/ctf.py).  The
NegRiskAdapter still pays out USDC on merge.

This module is a *reference implementation*: it is dependency-free (eth_hash +
eth_account only) and its hashing/format is byte-for-byte identical to the
official SDK's (verified in scripts/test_exchange_v2.py).  Order SUBMISSION is
done through the official `polymarket-client` SDK in scripts/live.py.
"""
import os, json, time, secrets, subprocess
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN

from eth_hash.auto import keccak

EXCHANGE_V2   = "0xe2222d279d744050d28e00520010520000310f59"
COLLATERAL    = "0xc011a7e12a19f7b1f670d46f03b03f3342e82dfb"   # pUSD
DOMAIN_NAME   = "Polymarket CTF Exchange"
DOMAIN_VERSION = "2"
CHAIN_ID      = 137

ORDER_TYPE      = ("Order(uint256 salt,address maker,address signer,uint256 tokenId,"
                   "uint256 makerAmount,uint256 takerAmount,uint8 side,uint8 signatureType,"
                   "uint256 timestamp,bytes32 metadata,bytes32 builder)")
EIP712_DOMAIN_TYPE = ("EIP712Domain(string name,string version,uint256 chainId,"
                      "address verifyingContract)")

ORDER_TYPEHASH      = keccak(ORDER_TYPE.encode())
EIP712_DOMAIN_TYPEHASH = keccak(EIP712_DOMAIN_TYPE.encode())

SIDE_BUY, SIDE_SELL = 0, 1
# SignatureType enum (Structs.sol)
SIG_EOA, SIG_POLY_PROXY, SIG_POLY_GNOSIS_SAFE, SIG_POLY_1271 = 0, 1, 2, 3

_P = 21888242871839275222246405745257275088696311157297823662689037894645226208583  # unused, kept for parity

# --------------------------------------------------------------------- hashing
def _word(x):
    return x.to_bytes(32, "big") if isinstance(x, int) else bytes(x).rjust(32, b"\x00")


def _addr(a):
    """Address as a 32-byte EIP-712 word (left-padded)."""
    a = a.lower().replace("0x", "")
    return bytes.fromhex(a.rjust(64, "0"))


def domain_separator(exchange=EXCHANGE_V2, chain_id=CHAIN_ID):
    return keccak(EIP712_DOMAIN_TYPEHASH + keccak(DOMAIN_NAME.encode())
                  + keccak(DOMAIN_VERSION.encode())
                  + int(chain_id).to_bytes(32, "big") + _word(_addr(exchange)))


def struct_hash(order):
    """keccak256(ORDER_TYPEHASH ++ salt,maker,signer,tokenId,makerAmount,takerAmount,
    side,signatureType,timestamp,metadata,builder).  Signature is NOT included."""
    return keccak(ORDER_TYPEHASH + b"".join([
        _word(int(order["salt"])),
        _addr(order["maker"]),
        _addr(order["signer"]),
        _word(int(order["tokenId"])),
        _word(int(order["makerAmount"])),
        _word(int(order["takerAmount"])),
        _word(int(order["side"])),
        _word(int(order["signatureType"])),
        _word(int(order["timestamp"])),
        _word(order.get("metadata") or b"\x00" * 32),
        _word(order.get("builder") or b"\x00" * 32),
    ]))


def order_hash(order, exchange=EXCHANGE_V2, chain_id=CHAIN_ID):
    """Full EIP-712 digest: keccak256(0x1901 || domainSeparator || structHash)."""
    return keccak(b"\x19\x01" + domain_separator(exchange, chain_id) + struct_hash(order))


# --------------------------------------------------------------------- signing
def sign_order(order, private_key):
    """EIP-712 ECDSA over the digest (NO EIP-191 prefix -- eth_account._sign_hash)."""
    from eth_account import Account
    sig = Account._sign_hash(order_hash(order), private_key).signature
    order = dict(order)
    order["signature"] = "0x" + sig.hex()
    return order


def poly1271_trailer(order):
    """Trailer appended to a POLY_1271 (sig type 3) signature by the official SDK:
    appDomainSeparator ++ contentsHash ++ hex(orderTypeString) ++ %04x(len).
    Verified byte-for-byte against the taker order of tx 0x3d87beac..."""
    return (domain_separator().hex() + struct_hash(order).hex()
            + ORDER_TYPE.encode().hex() + "%04x" % len(ORDER_TYPE))


def recover_signer(order):
    """Recover the ECDSA signer of a signed order (for tests / audits)."""
    from eth_account import Account
    return Account._recover_hash(order_hash(order), signature=order["signature"])


# --------------------------------------------------------------------- amounts
def _round_down(x, d):
    f = 10 ** d
    return int(x * f) / f


def _round_up(x, d):
    f = 10 ** d
    return -((-int(x * f) - (0 if abs(x * f - int(x * f)) < 1e-9 else 1)) // 1) / f


_AMOUNT_DECIMALS = {
    Decimal("0.1"): 3,
    Decimal("0.01"): 4,
    Decimal("0.005"): 5,
    Decimal("0.0025"): 6,
    Decimal("0.001"): 5,
    Decimal("0.0001"): 6,
}


def _decimal(value):
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _decimal_places(value):
    exponent = value.normalize().as_tuple().exponent
    return max(0, -int(exponent)) if isinstance(exponent, int) else 0


def _round_amount(value, decimals):
    if _decimal_places(value) <= decimals:
        return value
    value = value.quantize(Decimal(1).scaleb(-(decimals + 4)),
                           rounding=ROUND_CEILING)
    if _decimal_places(value) > decimals:
        value = value.quantize(Decimal(1).scaleb(-decimals),
                               rounding=ROUND_FLOOR)
    return value


def _parse_amount(value):
    return int((value * Decimal(1_000_000)).quantize(
        Decimal(1), rounding=ROUND_HALF_EVEN))


def round_price(price, tick):
    tick_d = _decimal(tick)
    if tick_d <= 0:
        raise ValueError("tick must be positive")
    steps = (_decimal(price) / tick_d).quantize(
        Decimal(1), rounding=ROUND_HALF_EVEN)
    return float(steps * tick_d)


def get_order_amounts(side, size, price, tick=0.01):
    """(makerAmount, takerAmount) in 6-decimals, matching the pinned SDK.

    BUY : maker pays collateral  -> makerAmount = size*price, takerAmount = size
    SELL: maker gives shares     -> makerAmount = size,        takerAmount = size*price
    """
    tick_d = _decimal(tick)
    if tick_d not in _AMOUNT_DECIMALS:
        raise ValueError(f"unsupported tick size: {tick}")
    p = (_decimal(price) / tick_d).quantize(
        Decimal(1), rounding=ROUND_HALF_EVEN) * tick_d
    size_d = _decimal(size).quantize(Decimal("0.01"), rounding=ROUND_FLOOR)
    notional = _round_amount(size_d * p, _AMOUNT_DECIMALS[tick_d])
    maker, taker = ((notional, size_d) if side == SIDE_BUY
                    else (size_d, notional))
    return _parse_amount(maker), _parse_amount(taker)


# --------------------------------------------------------------------- builder
def build_order(token_id, side, size, price, maker, signer, private_key,
                signature_type=SIG_POLY_PROXY, timestamp_ms=None, tick=0.01,
                metadata=None, builder=None, salt=None):
    """Build AND sign a v2 order.  Returns the order dict (with signature)."""
    ma, ta = get_order_amounts(side, size, price, tick)
    o = dict(
        salt=int(salt if salt is not None else secrets.randbits(53)),
        maker=maker, signer=signer,
        tokenId=str(int(token_id)),
        makerAmount=str(ma), takerAmount=str(ta),
        side=int(side), signatureType=int(signature_type),
        timestamp=int(timestamp_ms if timestamp_ms is not None else time.time() * 1000),
        metadata=(metadata or b"\x00" * 32),
        builder=(builder or b"\x00" * 32),
    )
    if isinstance(o["metadata"], str):
        o["metadata"] = bytes.fromhex(o["metadata"].replace("0x", "").rjust(64, "0"))
    if isinstance(o["builder"], str):
        o["builder"] = bytes.fromhex(o["builder"].replace("0x", "").rjust(64, "0"))
    return sign_order(o, private_key)


def order_to_api_json(order, owner, order_type="GTC", post_only=True,
                      defer_exec=False, expiration=0):
    """The exact CLOB /order body used by the official `polymarket-client` SDK
    (Polymarket/py-sdk, src/.../actions/orders/post.py::_build_send_order_payload).

    Note the schema differs from the dead py-clob-client: `deferExec` at the top
    level, and the order carries `timestamp` (ms) + `expiration`, with no
    legacy `taker`/`nonce`/`feeRateBps`.
    """
    o = dict(order)
    if isinstance(o.get("metadata"), (bytes, bytearray)):
        o["metadata"] = "0x" + bytes(o["metadata"]).hex()
    if isinstance(o.get("builder"), (bytes, bytearray)):
        o["builder"] = "0x" + bytes(o["builder"]).hex()
    payload = {
        "deferExec": bool(defer_exec),
        "order": {
            "builder": o["builder"],
            "expiration": str(expiration),
            "maker": o["maker"],
            "makerAmount": str(o["makerAmount"]),
            "metadata": o["metadata"],
            "salt": int(o["salt"]),
            "side": int(o["side"]),
            "signature": o["signature"],
            "signatureType": int(o["signatureType"]),
            "signer": o["signer"],
            "takerAmount": str(o["takerAmount"]),
            "timestamp": str(o["timestamp"]),
            "tokenId": str(o["tokenId"]),
        },
        "orderType": order_type,
        "owner": owner,
    }
    if post_only:
        payload["postOnly"] = True
    return payload


# --------------------------------------------------------------------- on-chain check
def hash_order_onchain(order, exchange=EXCHANGE_V2, rpc=None, proxy=None, timeout=30):
    """Call exchange.hashOrder(order) and return the hex digest (for verification)."""
    rpc = rpc or os.environ.get('POLYGON_RPC', 'https://polygon-bor-rpc.publicnode.com')
    proxy = proxy or os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
    sig = order.get("signature") or b""
    if isinstance(sig, str):
        sig = bytes.fromhex(sig.replace("0x", ""))
    static = [_word(int(order["salt"])), _addr(order["maker"]), _addr(order["signer"]),
              _word(int(order["tokenId"])), _word(int(order["makerAmount"])),
              _word(int(order["takerAmount"])), _word(int(order["side"])),
              _word(int(order["signatureType"])), _word(int(order["timestamp"])),
              _word(order.get("metadata") or b"\x00" * 32),
              _word(order.get("builder") or b"\x00" * 32)]
    tuple_body = b"".join(static) + _word(384) + _word(len(sig)) + sig
    arg = _word(32) + tuple_body
    sel = keccak(b"hashOrder((uint256,address,address,uint256,uint256,uint256,uint8,"
                 b"uint8,uint256,bytes32,bytes32,bytes))")[:4]
    r = _eth_call("0x" + (sel + arg).hex(), exchange, rpc, proxy, timeout)
    return r.get('result')


def _eth_call(data, to, rpc=None, proxy=None, timeout=30):
    rpc = rpc or os.environ.get('POLYGON_RPC', 'https://polygon-bor-rpc.publicnode.com')
    proxy = proxy or os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_call",
                       "params": [{"to": to, "data": data}, "latest"]})
    # The public Polygon RPC intermittently answers a throttled call with
    # {"result": null, "error": null} (or a transient transport failure).  That
    # is NOT a real answer -- without a retry it shows up as a spurious
    # hashOrder=None / validateOrderSignature=False in --sign-check.  Retry those,
    # but return a genuine revert immediately (it is a definitive answer).
    last = {}
    for attempt in range(4):
        r = subprocess.run(['curl', '-s', '--max-time', str(timeout), '-X', 'POST',
                            '-H', 'Content-Type: application/json', '--data', body,
                            '--proxy', proxy, rpc], capture_output=True, text=True)
        try:
            last = json.loads(r.stdout)
        except Exception:
            last = {}
        if last.get('result') is not None:
            return last                       # definitive value
        err = last.get('error')
        if err and not _is_throttle(err):
            return last                       # genuine revert / bad request
        if attempt < 3:
            time.sleep(0.8 * (attempt + 1))
    return last


def _is_throttle(err):
    msg = (err.get('message') if isinstance(err, dict) else str(err)) or ''
    return any(k in msg.lower() for k in ('limit', 'rate', 'throttl', 'too many', 'timeout'))


def _order_tuple(order):
    sig = order.get("signature") or b""
    if isinstance(sig, str):
        sig = bytes.fromhex(sig.replace("0x", ""))
    static = [_word(int(order["salt"])), _addr(order["maker"]), _addr(order["signer"]),
              _word(int(order["tokenId"])), _word(int(order["makerAmount"])),
              _word(int(order["takerAmount"])), _word(int(order["side"])),
              _word(int(order["signatureType"])), _word(int(order["timestamp"])),
              _word(order.get("metadata") or b"\x00" * 32),
              _word(order.get("builder") or b"\x00" * 32)]
    return b"".join(static) + _word(384) + _word(len(sig)) + sig


def validate_order_onchain(order, exchange=EXCHANGE_V2, rpc=None, proxy=None, timeout=30):
    """exchange.validateOrderSignature(orderHash, order) -> True if ACCEPTED.

    A view function with no return value: it reverts on a bad signature, so a
    successful eth_call (result == '0x') means the exchange accepts our order.
    """
    sel = keccak(b"validateOrderSignature(bytes32,(uint256,address,address,uint256,"
                 b"uint256,uint256,uint8,uint8,uint256,bytes32,bytes32,bytes))")[:4]
    arg = _word(order_hash(order, exchange)) + _word(64) + _order_tuple(order)
    r = _eth_call("0x" + (sel + arg).hex(), exchange, rpc, proxy, timeout)
    return ('result' in r) and (r['result'] == '0x')


def main():
    import argparse
    ap = argparse.ArgumentParser(description="CTF Exchange v2 order tool")
    ap.add_argument('--verify', action='store_true',
                    help='build a sample order and check hashOrder() on-chain')
    ap.add_argument('--exchange', default=EXCHANGE_V2)
    a = ap.parse_args()

    print(f"exchange        {EXCHANGE_V2}  (Polymarket CTF Exchange v{DOMAIN_VERSION})")
    print(f"collateral      {COLLATERAL}  (pUSD)")
    print(f"domainSeparator 0x{domain_separator().hex()}")
    print(f"orderTypehash   0x{ORDER_TYPEHASH.hex()}")

    if a.verify:
        from eth_account import Account
        acct = Account.create()
        o = build_order(token_id=123456789, side=SIDE_BUY, size=5, price=0.69,
                        maker=acct.address, signer=acct.address,
                        private_key=acct.key, signature_type=SIG_EOA)
        local = '0x' + order_hash(o).hex()
        onchain = hash_order_onchain(o, exchange=a.exchange)
        print("local digest    ", local)
        print("on-chain hashOrder", onchain)
        print("MATCH           ", local == onchain)
        print("recover signer  ", recover_signer(o), " expected", acct.address)
        print("validateOrderSignature", validate_order_onchain(o, exchange=a.exchange))


if __name__ == '__main__':
    main()
