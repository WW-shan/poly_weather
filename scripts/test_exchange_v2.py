#!/usr/bin/env python3
"""Regression test pinning the CTF Exchange v2 order format to on-chain facts.

Every value below was read from a REAL fill transaction on the live neg-risk
exchange and cross-checked against `hashOrder()` on the contract:

    tx   0x3d87beacd62ef83cfdbc3dd66a0fe2ed0bc94753b7d8397e3dd53c6d465ad116
    (Guangzhou "35C on Oct 14" weather market, exchange 0xe2222d27)

If Polymarket ever changes the domain / ORDER_TYPEHASH / Order struct, these
assertions fail loudly instead of silently producing un-fillable orders.
No network access is required.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import exchange_v2 as e2

ZERO32 = b"\x00" * 32

TAKER = dict(
    salt=1239291446,
    maker="0x19bbf4fddca1a201bc9a657ca84dea7a455158d5",
    signer="0x19bbf4fddca1a201bc9a657ca84dea7a455158d5",
    tokenId="41063730400039451312714025442022611410097980206618837097526764457508559760099",
    makerAmount="1600000", takerAmount="5000000",
    side=0, signatureType=3, timestamp=1791950177823,
    metadata=ZERO32, builder=ZERO32,
)
TAKER_SIG = ("0xe53341e053f927bbd549edbf25cd580415fde682c8ace039f58373a7b597a2c3"
             "3e62d6fcb8041b7db9b1022adb39f045ca18782084f86f9667a3b23a633345f41c"
             "9b858f53327b0bd13af8ec14cfb35234fb9eb7b0504d1a4e61f433840d30e81a"
             "118b3704b1b778a3e00f99100068f550a0f80a1543ebc7ad74671fc274d578e6"
             "4f726465722875696e743235362073616c742c61646472657373206d616b65722c"
             "61646472657373207369676e65722c75696e7432353620746f6b656e49642c75"
             "696e74323536206d616b6572416d6f756e742c75696e743235362074616b6572"
             "416d6f756e742c75696e743820736964652c75696e7438207369676e61747572"
             "65547970652c75696e743235362074696d657374616d702c6279746573333220"
             "6d657461646174612c62797465733332206275696c6465722900ba")
TAKER_HASH = "0x70219b477d32a755a3b072a7223d9387375bec5f36792830ca7d6f23e1e71801"

MAKER0 = dict(
    salt=2269798476415903,
    maker="0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d",
    signer="0x11d7f472d31556106089a140a1929f3ab0d526db",
    tokenId="30706189107475489625743037034902983819326431284622513860533619234390151366942",
    makerAmount="3450000", takerAmount="5000000",
    side=0, signatureType=1, timestamp=1791950176731,
    metadata=ZERO32, builder=ZERO32,
)
MAKER0_SIG = ("0x128836c5f94e5eb8410fd57127e545c2fef939e572c879c6621ce29f7d242600"
              "0f6ba5747dff348a038149b0d6b6bb60500e9d8522c4e6556de79aeac1f7271a1c")
MAKER0_HASH = "0x3df8e87efbba410613ed12ee5ac62adf865aec95beaf813d719ffbfe0208e4ce"
MAKER0_SIGNER = "0x11d7f472d31556106089a140a1929f3ab0d526db"

_FAILS = []

def check(name, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"        got  {got}\n        want {want}")
        _FAILS.append(name)

def test_constants():
    check("exchange address", e2.EXCHANGE_V2,
          "0xe2222d279d744050d28e00520010520000310f59")
    check("collateral is pUSD", e2.COLLATERAL,
          "0xc011a7e12a19f7b1f670d46f03b03f3342e82dfb")
    check("ORDER_TYPEHASH", "0x" + e2.ORDER_TYPEHASH.hex(),
          "0xbb86318a2138f5fa8ae32fbe8e659f8fcf13cc6ae4014a707893055433818589")
    check("domainSeparator", "0x" + e2.domain_separator().hex(),
          "0x9b858f53327b0bd13af8ec14cfb35234fb9eb7b0504d1a4e61f433840d30e81a")

def test_taker_order_hash():
    o = dict(TAKER, signature=TAKER_SIG)
    check("taker structHash", "0x" + e2.struct_hash(o).hex(),
          "0x118b3704b1b778a3e00f99100068f550a0f80a1543ebc7ad74671fc274d578e6")
    check("taker orderHash", "0x" + e2.order_hash(o).hex(), TAKER_HASH)

def test_maker_signature():
    o = dict(MAKER0, signature=MAKER0_SIG)
    check("maker0 orderHash", "0x" + e2.order_hash(o).hex(), MAKER0_HASH)
    rec = e2.recover_signer(o)
    check("maker0 signature recovers signer", rec.lower(), MAKER0_SIGNER)
    # the desk (target) is the MAKER here, with a POLY_PROXY wallet (sigType 1);
    # the official SDK emits sigType=1 for a POLY_PROXY wallet, matching this.
    check("maker0 is the target proxy", MAKER0["maker"],
          "0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d")
    check("maker0 signatureType is POLY_PROXY(1)",
          MAKER0["signatureType"], e2.SIG_POLY_PROXY)

def test_poly1271_trailer():
    """The 317-byte taker signature = 65-byte ECDSA ++ poly1271 trailer."""
    o = dict(TAKER, signature=TAKER_SIG)
    body = TAKER_SIG[2:]
    check("taker sig length", len(body) // 2, 317)
    check("poly1271 trailer matches on-chain sig", body[130:], e2.poly1271_trailer(o))


def test_amounts():
    # BUY 5 @ 0.69  -> pays 3.45 collateral, receives 5 shares
    check("BUY 5@0.69", e2.get_order_amounts(e2.SIDE_BUY, 5, 0.69, 0.01), (3450000, 5000000))
    # SELL 5 @ 0.69 -> gives 5 shares, receives 3.45 collateral
    check("SELL 5@0.69", e2.get_order_amounts(e2.SIDE_SELL, 5, 0.69, 0.01), (5000000, 3450000))
    check("BUY 20@0.05", e2.get_order_amounts(e2.SIDE_BUY, 20, 0.05, 0.01), (1000000, 20000000))

def test_api_json():
    """The payload must match the official polymarket-client SDK exactly."""
    o = dict(MAKER0, signature=MAKER0_SIG)
    p = e2.order_to_api_json(o, "owner-key", "GTC", post_only=True)
    check("payload deferExec", p["deferExec"], False)
    check("payload orderType", p["orderType"], "GTC")
    check("payload postOnly", p["postOnly"], True)
    check("payload owner", p["owner"], "owner-key")
    inner = p["order"]
    want = {"builder", "expiration", "maker", "makerAmount", "metadata", "salt",
            "side", "signature", "signatureType", "signer", "takerAmount",
            "timestamp", "tokenId"}
    check("payload order keys", set(inner), want)
    check("inner metadata hex", inner["metadata"], "0x" + "00" * 32)
    check("inner builder hex", inner["builder"], "0x" + "00" * 32)
    check("inner timestamp is str", inner["timestamp"], str(MAKER0["timestamp"]))
    check("inner expiration is str", inner["expiration"], "0")
    check("inner salt is int", inner["salt"], MAKER0["salt"])
    check("no legacy taker/nonce/feeRateBps",
          any(k in inner for k in ("taker", "nonce", "feeRateBps")), False)
    p2 = e2.order_to_api_json(o, "k", "GTC", post_only=False)
    check("postOnly omitted when not post-only", "postOnly" in p2, False)


def test_sdk_amount_parity_for_fractional_size():
    # Stage BP regression: Decimal amount rounding must not round a tick-grid
    # price down through binary-float multiplication.
    assert e2.get_order_amounts(e2.SIDE_BUY, 10.019, 0.30, 0.10) == (
        3003000, 10010000)
    assert e2.get_order_amounts(e2.SIDE_SELL, 10.019, 0.30, 0.10) == (
        10010000, 3003000)


def main():
    for fn in (test_constants, test_taker_order_hash, test_maker_signature,
               test_poly1271_trailer, test_amounts, test_api_json,
               test_sdk_amount_parity_for_fractional_size):
        print(fn.__name__)
        fn()
    if _FAILS:
        print(f"\n{len(_FAILS)} FAILED: {_FAILS}")
        return 1
    print("\nALL PASS")
    return 0

if __name__ == '__main__':
    sys.exit(main())
