#!/usr/bin/env python3
"""Regression tests for the live layer's pure logic (no network, no auth).

Covers:
  * the §36 invariant on the LIVE side: when one leg fills, the opposite leg's
    resting quotes for that condition must be cancelled, so a stale opposite
    quote can never complete a pair above $1;
  * inventory aggregation (SDK models OR plain dicts) into the shape
    quote_engine expects;
  * merge requests are built per condition with the right sizes;
  * `reconcile` cancels stale orders and places wanted ones (post_only).
Run: python3 scripts/test_live_logic.py
"""
import sys, os, types, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import live

# ---------------------------------------------------------------------------
# The official SDK's list endpoints return `Paginator` objects whose __iter__
# yields `Page` objects -- NOT items.  These fakes MIRROR that shape exactly, so
# any code that forgets to unwrap pages fails here instead of in production.
class Page:
    def __init__(self, items, has_more=False, next_cursor=None):
        self.items = tuple(items)
        self.has_more = has_more
        self.next_cursor = next_cursor


class Paginator:
    def __init__(self, *pages):
        self._pages = list(pages)
    def __iter__(self):
        return iter(self._pages)
    def iter_items(self):
        for pg in self._pages:
            yield from pg.items


def pag(*items, has_more=False):
    return Paginator(Page(items, has_more=has_more))


class ConfirmedHandle:
    transaction_hash = '0xconfirmed'

    def wait(self):
        return dict(transaction_hash=self.transaction_hash)


class FakeClient:
    def __init__(self, open_orders=None):
        self.calls = []
        self.open_orders = open_orders or []
        self.placed = []
        # CLOB reports per-order cancel failures in `not_canceled`
        self.cancel_response = {'canceled': (), 'not_canceled': {}}
        self.reject_next = None
    def cancel_market_orders(self, **kw):
        self.calls.append(('cancel_market_orders', kw))
        token = kw.get('token_id')
        if token:
            self.open_orders = [o for o in self.open_orders
                                if getattr(o, 'asset_id', None) != token]
        return self.cancel_response
    def list_open_orders(self, **kw):
        return pag(*self.open_orders)
    def cancel_orders(self, *, order_ids):
        self.calls.append(('cancel_orders', list(order_ids)))
        wanted = {str(x) for x in order_ids}
        self.open_orders = [o for o in self.open_orders
                            if str(getattr(o, 'id', '')) not in wanted]
        return {'canceled': tuple(order_ids), 'not_canceled': {}}
    def place_limit_order(self, **kw):
        if self.reject_next is not None:
            code, self.reject_next = self.reject_next, None
            return type('RejectedOrder', (), {'ok': False, 'code': code,
                                             'message': 'test'})()
        self.placed.append(kw)
        return type('AcceptedOrder', (), {'ok': True, 'order_id': 'x'})()
    def merge_multiple_positions(self, *, positions):
        self.calls.append(('merge', positions)); return ConfirmedHandle()
    def list_account_trades(self):
        return []

class _Pos:
    def __init__(self, cond):
        self.condition_id = cond

class Order:
    def __init__(self, asset_id, price, id='o1', size=5.0, matched=0.0,
                 side='BUY'):
        self.asset_id = asset_id; self.price = price; self.id = id
        self.side = side
        # Mirror the SDK OpenOrder: remaining = original_size - size_matched.
        self.original_size = size; self.size_matched = matched

def test_cancel_opposite():
    tok = {'0xcondA': ('T_A_yes', 'T_A_no'), '0xcondB': ('T_B_yes', 'T_B_no')}
    c = FakeClient(open_orders=[Order('T_A_no', 0.4, id='n1'),
                                Order('T_B_yes', 0.3, id='y1')])
    assert live.cancel_opposite(c, tok, {'asset_id': 'T_A_yes'}) == 1
    assert c.calls[-1] == ('cancel_market_orders', {'token_id': 'T_A_no'}), c.calls
    print("fill YES -> cancel opposite NO :", c.calls[-1][1])
    assert live.cancel_opposite(c, tok, {'asset_id': 'T_B_no'}) == 1
    assert c.calls[-1] == ('cancel_market_orders', {'token_id': 'T_B_yes'}), c.calls
    print("fill NO  -> cancel opposite YES:", c.calls[-1][1])
    assert live.cancel_opposite(c, tok, {'asset_id': 'T_B_no'}) == -1
    print("no opposite order -> NOT protected: OK")
    assert live.cancel_opposite(c, tok, {'asset_id': 'T_UNKNOWN'}) == -1
    print("unknown asset -> no-op         : OK")


def test_cancel_opposite_empty_listing_is_not_protected():
    c = FakeClient(open_orders=[])
    tok = {'0xcondA': ('T_A_yes', 'T_A_no')}
    assert live.cancel_opposite(
        c, tok, {'asset_id': 'T_A_yes'}) == -1


def test_condition_and_token_cancel_empty_listing_is_not_confirmed(tmp_path):
    import live_ledger

    class Empty:
        def list_open_orders(self):
            return []

    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    state = {'quoted_tokens': ['T1']}
    assert live.cancel_orders_for_conditions(
        Empty(), {'0xc'}, ledger=ledger, cycle=1,
        reason='pre_merge', state=state) == (0, False)
    assert live_ledger.open_order_ambiguities(ledger) == {'T1': []}
    assert live.cancel_open_orders_for_tokens(
        Empty(), {'T1'}, ledger=ledger, cycle=2,
        reason='pre_flatten', state=state) == (0, False)


def _record_active_order(ledger, order_id, token, condition_id):
    intent = dict(token=token, cond=condition_id, leg='no', price=0.4,
                  size=5.0, tick=0.01)
    inflight_id = 'inflight-' + order_id
    ledger.record_order_intent(intent, cycle=1, inflight_id=inflight_id)
    response = types.SimpleNamespace(
        ok=True, order_id=order_id, status='LIVE', code=None, message=None,
        trade_ids=(), transactions_hashes=())
    ledger.record_order_result(
        intent, response, cycle=1, inflight_id=inflight_id)


def test_shared_wallet_cancels_only_ledger_owned_orders(tmp_path):
    import live_ledger

    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    _record_active_order(ledger, 'o-token', 'T1', '0xc1')
    _record_active_order(ledger, 'o-cond', 'T2', '0xc2')

    class C:
        def __init__(self):
            self.orders = [
                Order('T1', 0.4, id='o-token'),
                Order('T1', 0.4, id='manual-token'),
                Order('T2', 0.4, id='o-cond'),
                Order('T2', 0.4, id='manual-cond'),
            ]
            for order in self.orders:
                order.condition_id = (
                    '0xc1' if order.asset_id == 'T1' else '0xc2')
            self.cancelled = []

        def list_open_orders(self, **_kwargs):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            self.cancelled.extend(order_ids)
            wanted = {str(order_id) for order_id in order_ids}
            self.orders = [order for order in self.orders
                           if str(order.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    client = C()
    assert live.cancel_open_orders_for_tokens(
        client, {'T1'}, ledger=ledger, cycle=2,
        reason='shared_token') == (1, True)
    assert client.cancelled == ['o-token'], client.cancelled

    assert live.cancel_orders_for_conditions(
        client, {'0xc2'}, ledger=ledger, cycle=3,
        reason='shared_condition') == (1, True)
    assert client.cancelled == ['o-token', 'o-cond'], client.cancelled
    assert {str(order.id) for order in client.orders} == {
        'manual-token', 'manual-cond'}


def test_shared_wallet_protective_cancel_uses_exact_owned_order_id(tmp_path):
    import live_ledger

    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    _record_active_order(ledger, 'owned-opposite', 'T_NO', '0xc')

    class C:
        def __init__(self):
            self.orders = [Order('T_NO', 0.4, id='owned-opposite'),
                           Order('T_NO', 0.4, id='manual-opposite')]
            self.cancelled = []

        def list_open_orders(self, **kwargs):
            token = kwargs.get('asset_id')
            return [order for order in self.orders
                    if token is None or order.asset_id == token]

        def cancel_orders(self, *, order_ids):
            self.cancelled.extend(order_ids)
            wanted = {str(order_id) for order_id in order_ids}
            self.orders = [order for order in self.orders
                           if str(order.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

        def cancel_market_orders(self, **_kwargs):
            raise AssertionError('token-wide cancel would touch the shared wallet')

    client = C()
    tok = {'0xc': ('T_YES', 'T_NO')}
    assert live.cancel_opposite(
        client, tok, {'asset_id': 'T_YES'}, ledger=ledger) == 1
    assert client.cancelled == ['owned-opposite'], client.cancelled
    assert [order.id for order in client.orders] == ['manual-opposite']


def test_reconcile_never_cancels_manual_order_on_a_managed_token(tmp_path):
    import live_ledger

    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    _record_active_order(ledger, 'historical', 'T0', '0x0')
    ledger.record_cancel_result(
        ['historical'], ['historical'], {}, cycle=1)

    class C(FakeClient):
        def __init__(self):
            super().__init__(open_orders=[
                Order('T1', 0.40, id='manual-same-token', size=5)])
            self.cancel_calls = []

        def cancel_orders(self, *, order_ids):
            self.cancel_calls.append(list(order_ids))
            return super().cancel_orders(order_ids=order_ids)

    client = C()
    intent = dict(token='T1', cond='0xc', leg='yes', price=0.50,
                  size=5.0, tick=0.01)
    placed = live.reconcile(
        client, [intent], True, managed={'T1'}, ledger=ledger,
        cycle=1, state={})

    assert placed == 1, placed
    assert client.cancel_calls == [], client.cancel_calls
    assert [order.id for order in client.open_orders] == ['manual-same-token']


def test_reconcile_cancels_partial_remainder_without_replacing_same_cycle(
        tmp_path):
    import live_ledger

    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    _record_active_order(ledger, 'part', 'T1', '0xc')

    class C(FakeClient):
        def __init__(self):
            super().__init__(open_orders=[
                Order('T1', 0.40, id='part', size=5, matched=3)])

        def get_order(self, *, order_id):
            assert order_id == 'part'
            row = Order('T1', 0.40, id='part', size=5, matched=3)
            row.status = 'CANCELED'
            return row

    client = C()
    intent = dict(token='T1', cond='0xc', leg='yes', price=0.60,
                  size=5.0, tick=0.01)
    state = {}
    placed = live.reconcile(
        client, [intent], True, managed={'T1'}, ledger=ledger,
        cycle=1, state=state)

    assert placed == 0, placed
    assert client.placed == [], client.placed
    assert client.open_orders == [], client.open_orders
    assert state.get('_partial_fill_guards'), state
    assert live_ledger.partial_fill_guards(ledger, state=state)

    ledger.record_fill(dict(
        id='partial-fill', asset_id='T1', condition_id='0xc', outcome='Yes',
        side='BUY', price='0.40', size='3', matched_at=100,
        status='CONFIRMED', order_id='part'), cycle=2)

    placed = live.reconcile(
        client, [intent], True, managed={'T1'}, ledger=ledger,
        cycle=2, state=state, open_orders=[])

    assert placed == 1, placed
    assert live_ledger.partial_fill_guards(ledger, state=state) == []


def test_reconcile_rechecks_partial_fill_immediately_before_cancel(tmp_path):
    import live_ledger

    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    _record_active_order(ledger, 'part', 'T1', '0xc')

    class C:
        def __init__(self):
            self.open_orders = [Order('T1', 0.40, id='part', size=5, matched=0)]
            self.list_calls = 0
            self.cancel_calls = []

        def list_open_orders(self):
            self.list_calls += 1
            if not self.cancel_calls:
                return [Order('T1', 0.40, id='part', size=5, matched=3)]
            return list(self.open_orders)

        def cancel_orders(self, *, order_ids):
            self.cancel_calls.append(list(order_ids))
            self.open_orders = []
            return dict(canceled=tuple(order_ids), not_canceled={})

        def place_limit_order(self, **_kwargs):
            return types.SimpleNamespace(ok=True, order_id='replacement')

    client = C()
    snapshot = [Order('T1', 0.40, id='part', size=5, matched=0)]
    intent = dict(token='T1', cond='0xc', leg='yes', price=0.60,
                  size=5.0, tick=0.01)
    state = {}
    placed = live.reconcile(
        client, [intent], True, managed={'T1'}, ledger=ledger,
        cycle=1, state=state, open_orders=snapshot)

    assert placed == 0, placed
    assert client.list_calls >= 1, client.list_calls
    assert client.cancel_calls == [['part']], client.cancel_calls
    assert client.open_orders == []
    assert live_ledger.partial_fill_guards(ledger, state=state)


def test_reconcile_checks_final_order_status_after_cancel_for_fill_race(
        tmp_path):
    import live_ledger

    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    _record_active_order(ledger, 'part', 'T1', '0xc')

    class C:
        def __init__(self):
            self.open_orders = [Order('T1', 0.40, id='part', size=5, matched=0)]
            self.cancelled = False
            self.placed = []

        def list_open_orders(self):
            return [] if self.cancelled else list(self.open_orders)

        def cancel_orders(self, *, order_ids):
            self.cancelled = True
            self.open_orders = []
            return dict(canceled=tuple(order_ids), not_canceled={})

        def get_order(self, *, order_id):
            assert order_id == 'part'
            row = Order('T1', 0.40, id='part', size=5, matched=3)
            row.status = 'CANCELED'
            return row

        def place_limit_order(self, **kwargs):
            self.placed.append(kwargs)
            return types.SimpleNamespace(ok=True, order_id='replacement')

    client = C()
    snapshot = [Order('T1', 0.40, id='part', size=5, matched=0)]
    intent = dict(token='T1', cond='0xc', leg='yes', price=0.60,
                  size=5.0, tick=0.01)
    state = {}
    placed = live.reconcile(
        client, [intent], True, managed={'T1'}, ledger=ledger,
        cycle=1, state=state, open_orders=snapshot)

    assert placed == 0, placed
    assert client.placed == [], client.placed
    assert live_ledger.partial_fill_guards(ledger, state=state)


def test_unknown_inventory_cost_does_not_fall_back_to_fill_price():
    fill = dict(asset_id='T_A_yes', condition_id='0xc', outcome='Yes',
                price=0.70, size=5)
    positions = {'0xc': dict(yes=5.0, no=0.0,
                             yes_cost=0.0, no_cost=0.0)}
    assert live._fill_leg_avg(fill, positions) is None


def test_merge_cancel_first_blocks_on_empty_open_order_listing():
    class P:
        condition_id = '0xaa'

    class C(FakeClient):
        wallet = '0xW'

        def list_positions(self, **kw):
            return pag(P())

        def list_open_orders(self, **kw):
            return []

        def merge_multiple_positions(self, *, positions):
            self.calls.append(('merge', positions))
            return ConfirmedHandle()

    c = C()
    assert live.merge_complete_sets(c, {}, cancel_first=True) == 0
    assert not any(call[0] == 'merge' for call in c.calls), c.calls


def test_redeem_cancel_first_blocks_on_empty_open_order_listing():
    class C:
        wallet = '0xw'

        def list_open_orders(self):
            return []

        def redeem_positions(self, *, condition_id):
            raise AssertionError('redeem must be blocked on an empty listing')

    groups = {'0xc': dict(payout=5.0, cost=4.0, rows=[])}
    assert live.redeem_resolved(
        C(), dry=False, groups=groups, cancel_first=True) == 0


def test_cancel_opposite_keeps_pair_safe_orders_only():
    """Live protective cancel must match the paper pair-cap rule."""
    tok = {'0xcondA': ('T_A_yes', 'T_A_no')}
    fill = dict(asset_id='T_A_yes', condition_id='0xcondA', outcome='Yes',
                price=0.70, size=5)

    class C(FakeClient):
        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel_orders', list(order_ids)))
            wanted = {str(x) for x in order_ids}
            self.open_orders = [o for o in self.open_orders
                                if str(o.id) not in wanted]
            return {'canceled': tuple(order_ids), 'not_canceled': {}}

    safe = C(open_orders=[Order('T_A_no', 0.20, id='safe')])
    assert live.cancel_opposite(
        safe, tok, fill, pair_cap=0.98, filled_avg=0.70) == 0
    assert not any(call[0] == 'cancel_orders' for call in safe.calls)
    assert [o.id for o in safe.open_orders] == ['safe']

    unsafe = C(open_orders=[Order('T_A_no', 0.40, id='unsafe')])
    assert live.cancel_opposite(
        unsafe, tok, fill, pair_cap=0.98, filled_avg=0.70) == 1
    assert unsafe.open_orders == []
    assert unsafe.calls[-1] == ('cancel_orders', ['unsafe'])


def test_process_fill_batch_uses_pair_cap_for_protective_cancel(tmp_path):
    """End-to-end fill booking keeps only pair-cap-safe opposite orders."""
    import live_ledger

    tok = {'0xcondA': ('T_A_yes', 'T_A_no')}
    trade = dict(id='tr1', condition_id='0xcondA', asset_id='T_A_yes',
                 outcome='Yes', side='BUY', price='0.70', size='5',
                 matched_at=100, status='CONFIRMED', transaction_hash='0xt')

    class C(FakeClient):
        def __init__(self, opposite_price):
            super().__init__(open_orders=[
                Order('T_A_no', opposite_price, id='opp')])
            self.trade = trade

        def list_account_trades(self):
            return pag(self.trade)

        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel_orders', list(order_ids)))
            wanted = {str(x) for x in order_ids}
            self.open_orders = [o for o in self.open_orders
                                if str(o.id) not in wanted]
            return {'canceled': tuple(order_ids), 'not_canceled': {}}

    safe = C(0.20)
    ledger = live_ledger.LiveLedger(tmp_path / 'safe.jsonl', wallet='0xw')
    ledger.record_position_snapshot([
        dict(asset_id='T_A_yes', condition_id='0xcondA', outcome='Yes',
             current_size=5, avg_price=0.70)], cycle=0, phase='startup')
    st = dict(last_trade_ts=0, seen_trade_keys=[], tok_pairs={
        'T_A_yes': 'T_A_no', 'T_A_no': 'T_A_yes'})
    out = live.process_fill_batch(safe, st, tok=tok, ledger=ledger,
                                  cycle=1, pair_cap=0.98)
    assert out['protected'] is True
    assert len(out['fills']) == 1
    assert [o.id for o in safe.open_orders] == ['opp']
    assert ledger.events('protective_cancel')[-1]['data']['result'] == 0

    unsafe = C(0.40)
    ledger2 = live_ledger.LiveLedger(tmp_path / 'unsafe.jsonl', wallet='0xw')
    ledger2.record_position_snapshot([
        dict(asset_id='T_A_yes', condition_id='0xcondA', outcome='Yes',
             current_size=5, avg_price=0.70)], cycle=0, phase='startup')
    st2 = dict(last_trade_ts=0, seen_trade_keys=[], tok_pairs={
        'T_A_yes': 'T_A_no', 'T_A_no': 'T_A_yes'})
    out2 = live.process_fill_batch(unsafe, st2, tok=tok, ledger=ledger2,
                                   cycle=1, pair_cap=0.98)
    assert out2['protected'] is True
    assert unsafe.open_orders == []
    assert ledger2.events('protective_cancel')[-1]['data']['result'] == 1


def test_protective_cancel_exception_is_not_recorded_as_protected(
        tmp_path, monkeypatch):
    import live_ledger

    trade = dict(id='tr1', condition_id='0xcondA', asset_id='T_A_yes',
                 outcome='Yes', side='BUY', price=0.70, size=5,
                 matched_at=100, status='CONFIRMED', transaction_hash='0xt')

    class C(FakeClient):
        def list_account_trades(self):
            return pag(trade)

    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw')
    ledger.record_position_snapshot([], cycle=0, phase='startup')
    st = dict(last_trade_ts=0, seen_trade_keys=[],
              quoted_tokens=['T_A_yes'],
              tok_pairs={'T_A_yes': 'T_A_no', 'T_A_no': 'T_A_yes'})

    def boom(*args, **kwargs):
        raise RuntimeError('cancel transport failed')

    monkeypatch.setattr(live, 'cancel_opposite', boom)
    out = live.process_fill_batch(C(), st, ledger=ledger, cycle=1,
                                  pair_cap=0.98)
    assert out['protected'] is False
    event = ledger.events('protective_cancel')[-1]['data']
    assert event['result'] == -1
    assert event['protected'] is False

    restarted = {}
    ledger.recover_state(restarted)
    assert restarted['last_trade_ts'] <= 100
    assert ['id', 'tr1'] not in restarted['seen_trade_keys']


def test_inventory():
    rows = [dict(conditionId='0xC', outcome='Yes', size=10, avgPrice=0.4),
            dict(conditionId='0xC', outcome='No',  size=6,  avgPrice=0.55),
            dict(conditionId='0xC', outcome='Yes', size=5,  avgPrice=0.5)]
    p = live.inventory_from_positions(rows)['0xC']
    assert abs(p['yes'] - 15) < 1e-9 and abs(p['no'] - 6) < 1e-9
    assert abs(p['yes_cost'] - (10*0.4 + 5*0.5)) < 1e-9 and abs(p['no_cost'] - 6*0.55) < 1e-9
    print("inventory aggregation (dicts)  : OK ->", {k: round(v, 3) for k, v in p.items()})

    class P:
        condition_id = '0xD'; outcome = 'Yes'; current_size = 7; avg_price = 0.3
    p2 = live.inventory_from_positions([P()])['0xD']
    assert abs(p2['yes'] - 7) < 1e-9 and abs(p2['yes_cost'] - 2.1) < 1e-9
    print("inventory aggregation (models) : OK ->", {k: round(v, 3) for k, v in p2.items()})


def test_inventory_rejects_missing_cost_for_a_held_position():
    try:
        live.inventory_from_positions([
            dict(condition_id='0xC', asset_id='T1', outcome='Yes',
                 current_size=5, avg_price=None),
        ])
    except ValueError as exc:
        assert 'cost' in str(exc).lower(), exc
    else:
        raise AssertionError('unknown position cost was accepted as zero')


def test_fetch_positions_rejects_an_incomplete_paginator():
    class IncompletePage:
        items = (dict(asset_id='T1'),)
        has_more = True
        next_cursor = None
        limit_reached = True

    class Incomplete:
        def __iter__(self):
            yield IncompletePage()

        def list_positions(self, **_kw):
            return self

    try:
        live.fetch_positions(Incomplete())
    except ValueError as exc:
        assert 'complete' in str(exc).lower(), exc
    else:
        raise AssertionError('incomplete position listing was accepted')


def test_position_snapshot_guard_rejects_partial_size_shrink():
    prior = dict(data=dict(positions=[
        dict(asset_id='T1', condition_id='0xc', outcome='Yes',
             current_size=10, avg_price=0.5)]))
    current = [dict(asset_id='T1', condition_id='0xc', outcome='Yes',
                    current_size=5, avg_price=0.5)]
    guard = live.position_snapshot_guard(prior, current)
    assert guard and guard['changed_assets'][0]['asset_id'] == 'T1', guard


def test_fetch_positions_excludes_resolved_history():
    class Client:
        def list_positions(self, **kw):
            self.kw = kw
            return pag()

    c = Client()
    assert live.fetch_positions(c, user='0xwallet') == []
    assert c.kw['status'] == 'OPEN', c.kw
    print("quote inventory uses OPEN positions only: OK")


def test_managed_tokens_expands_only_owned_pairs():
    st = dict(quoted_tokens=['A_yes'], tok_pairs={})
    tok = {'0xc1': ('A_yes', 'A_no'), '0xc2': ('B_yes', 'B_no')}
    got = live.managed_tokens_from_state(st, tok=tok)
    assert got == {'A_yes', 'A_no'}, got


def test_preflight_requires_profile_collateral(monkeypatch):
    class Client:
        signer = '0xsigner'
        wallet = '0xwallet'
        wallet_type = 'POLY_PROXY'

        def __init__(self, usd):
            self.usd = usd

        def is_gasless_ready(self):
            return True

        def get_trading_approvals_state(self):
            return types.SimpleNamespace(
                is_fully_approved=True,
                missing=types.SimpleNamespace(erc20=(), erc1155=()))

        def get_balance_allowance(self, *, asset_type, token_id=None):
            if asset_type == 'COLLATERAL':
                return dict(balance=int(round(self.usd * 1_000_000)),
                            allowances={})
            return dict(balance=0, allowances={})

        def list_open_orders(self):
            return pag()

        def list_positions(self, **kw):
            return pag()

    monkeypatch.setattr(live.ctf, 'weather_approvals',
                        lambda wallet: {})
    monkeypatch.setattr(live.ctf, 'erc20_balance',
                        lambda token, wallet: 5_000_000_000)
    assert live.cmd_preflight(Client(999.0), required_collateral=1000.0) is False
    assert live.cmd_preflight(Client(1000.0), required_collateral=1000.0) is True
    monkeypatch.setattr(live.ctf, 'erc20_balance',
                        lambda token, wallet: 999_000_000)
    assert live.cmd_preflight(Client(1000.0), required_collateral=1000.0) is False


def test_preflight_fails_closed_when_required_rpc_is_unknown(monkeypatch):
    class Client:
        signer = '0xsigner'
        wallet = '0xwallet'
        wallet_type = 'POLY_PROXY'

        def is_gasless_ready(self):
            return True

        def get_trading_approvals_state(self):
            return types.SimpleNamespace(
                is_fully_approved=True,
                missing=types.SimpleNamespace(erc20=(), erc1155=()))

        def get_balance_allowance(self, *, asset_type, token_id=None):
            return dict(balance=1_000_000, allowances={})

        def list_open_orders(self):
            return pag()

        def list_positions(self, **kw):
            return pag()

    monkeypatch.setattr(live.ctf, 'weather_approvals',
                        lambda wallet: {'approval': None})
    monkeypatch.setattr(live.ctf, 'erc20_balance',
                        lambda token, wallet: None)
    assert live.cmd_preflight(Client(), required_collateral=1000.0) is False


def test_fill_and_settlement_scope_excludes_manual_wallet_rows():
    class Trade:
        def __init__(self, ident, asset, ts):
            self.id = ident
            self.matched_at = ts
            self.status = 'CONFIRMED'
            self.asset_id = asset
            self.side = 'BUY'
            self.condition_id = '0xmanual' if asset == 'OTHER' else '0xours'
            self.outcome = 'No'
            self.price = 0.8
            self.size = 5

    class Client(FakeClient):
        def list_account_trades(self):
            return pag(Trade('manual', 'OTHER', 99), Trade('ours', 'TY', 100))

        def list_positions(self, *, user=None, status=None, **kw):
            rows = [
                dict(condition_id='0xmanual', asset_id='OTHER', outcome='No',
                     current_size=5, current_value=4, avg_price=0.8),
                dict(condition_id='0xours', asset_id='TY', outcome='No',
                     current_size=5, current_value=4, avg_price=0.8),
            ]
            return pag(*rows)

    c = Client()
    st = {'last_trade_ts': 0}
    fills, pending = live.detect_new_fills(
        c, st, advance=True, return_pending=True, managed_tokens={'TY'})
    assert [row.id for row in fills] == ['ours'], fills
    assert not pending and st['last_trade_ts'] == 100, (pending, st)

    assert live.mergeable_conditions(c, user='0xw', tokens={'TY'}) == ['0xours']
    groups = live._settlement_groups(c, '0xw', tokens={'TY'})
    assert set(groups) == {'0xours'}, groups

    inv = live.inventory_from_positions(
        live.sdk_items(c.list_positions(user='0xw', status='OPEN')), tokens={'TY'})
    assert set(inv) == {'0xours'}, inv
    print('managed-token scope excludes manual rows: OK')


def test_final_settlement_payout_uses_status_not_market_mark():
    class C(FakeClient):
        def list_positions(self, *, status=None, **kw):
            if status == 'REDEEMABLE':
                return pag(dict(condition_id='0xc', asset_id='WIN',
                                outcome='Yes', current_size=5,
                                avg_price=0.8, total_cost_usdc=4,
                                current_value=0.02))
            if status == 'REDEEMABLE_LOST':
                return pag(dict(condition_id='0xc', asset_id='LOSE',
                                outcome='No', current_size=5,
                                avg_price=0.1, total_cost_usdc=0.5,
                                current_value=0.01))
            return pag()

    groups = live._settlement_groups(C(), '0xw', tokens={'WIN', 'LOSE'})
    assert set(groups) == {'0xc'}
    assert groups['0xc']['payout'] == 5.0
    assert abs(groups['0xc']['cost'] - 4.5) < 1e-9
    print('settlement uses final 0/1 status   : OK')


def test_lost_position_overlap_is_never_booked_as_a_win():
    """The lost filter is a view; the same row can appear in both listings."""
    class C(FakeClient):
        def list_positions(self, *, status=None, **kw):
            win = dict(condition_id='0xc', asset_id='WIN', outcome='Yes',
                       current_size=5, avg_price=0.8, total_cost_usdc=4)
            lose = dict(condition_id='0xc', asset_id='LOSE', outcome='No',
                        current_size=5, avg_price=0.1, total_cost_usdc=0.5)
            if status == 'REDEEMABLE':
                return pag(win, lose)
            if status == 'REDEEMABLE_LOST':
                return pag(lose)
            return pag()

    groups = live._settlement_groups(C(), '0xw', tokens={'WIN', 'LOSE'})
    assert set(groups) == {'0xc'}, groups
    assert groups['0xc']['payout'] == 5.0, groups
    assert abs(groups['0xc']['cost'] - 4.5) < 1e-9, groups


def test_settlement_cost_falls_back_when_total_cost_is_zero():
    class C(FakeClient):
        def list_positions(self, *, status=None, **kw):
            if status == 'REDEEMABLE':
                return pag(dict(condition_id='0xc', asset_id='WIN',
                                outcome='Yes', current_size=5,
                                avg_price=0.8, total_cost_usdc=0,
                                entry_cost_usdc=4.0, current_value=5.0))
            return pag()

    groups = live._settlement_groups(C(), '0xw', tokens={'WIN'})
    assert groups['0xc']['cost'] == 4.0
    assert groups['0xc']['payout'] == 5.0


def test_settlement_listing_failure_never_books_partial_pnl():
    class C(FakeClient):
        def list_positions(self, *, status=None, **kw):
            if status == 'REDEEMABLE':
                return pag(dict(condition_id='0xc', asset_id='WIN',
                                current_size=5, avg_price=0.8))
            raise RuntimeError('lost listing down')

    try:
        live._settlement_groups(C(), '0xw', tokens={'WIN'})
    except RuntimeError as exc:
        assert 'REDEEMABLE_LOST' in str(exc)
    else:
        raise AssertionError('partial settlement listing was accepted')


def test_settlement_accounting_rejects_missing_position_cost(monkeypatch):
    row = dict(condition_id='0xc', asset_id='T1', outcome='Yes',
               current_size=5, current_value=5, avg_price=None)
    assert live._position_cost(row, 5) is None
    monkeypatch.setattr(live, '_settlement_rows',
                        lambda *_a, **_k: [(row, 'REDEEMABLE')])

    try:
        live._settlement_groups(object(), user='0xw')
    except ValueError as exc:
        assert 'cost' in str(exc).lower(), exc
    else:
        raise AssertionError('unknown settlement cost was booked as zero')


def test_reconcile_batches_signed_orders_at_sdk_limit():
    class Client(FakeClient):
        def __init__(self):
            super().__init__()
            self.created = []
            self.batches = []

        def create_limit_order(self, **kw):
            self.created.append(kw)
            return ('signed', len(self.created))

        def post_orders(self, orders):
            self.batches.append(len(orders))
            return [type('AcceptedOrder', (),
                         {'ok': True, 'order_id': f'b{len(self.created)}-{i}'})()
                    for i in range(len(orders))]

    intents = [dict(cond='0xc', leg='no', token=f'T{i}', price=0.5,
                    size=5.0) for i in range(31)]
    c = Client()
    placed = live.reconcile(c, intents, True, managed=set())
    assert placed == 31
    assert c.batches == [15, 15, 1], c.batches
    assert len(c.created) == 31 and all(x['post_only'] for x in c.created)
    print('batched order submission (15 per request): OK')


def test_accepted_batch_order_is_cancelled_when_result_ledger_write_fails(
        tmp_path, monkeypatch):
    """An accepted order must not outlive a failed durable result append."""
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)

    class C(FakeClient):
        def __init__(self):
            super().__init__(open_orders=[
                Order('T1', 0.55, id='unrelated'),
            ])

        def create_limit_order(self, **kw):
            return ('signed', kw)

        def post_orders(self, orders):
            self.open_orders.append(Order('T1', 0.40, id='accepted-1'))
            return [type('AcceptedOrder', (),
                         {'ok': True, 'order_id': 'accepted-1'})()]

    class BadResultLedger(live_ledger.LiveLedger):
        def record_order_result(self, intent, response, *, cycle=None):
            raise OSError('ledger disk full')

    client = C()
    ledger = BadResultLedger(tmp_path / 'ledger.jsonl', wallet='0xw',
                             profile='p')
    intent = dict(cond='0xc', leg='yes', token='T1', price=0.40, size=5.0)

    try:
        live._place_order_intents(
            client, [(intent, 5.0)], ledger=ledger, cycle=1)
    except RuntimeError as exc:
        assert 'durably recorded' in str(exc)
    else:
        raise AssertionError('accepted order without a result record was accepted')

    visible = {str(order.id) for order in client.open_orders}
    assert 'accepted-1' not in visible, visible
    assert 'unrelated' in visible, visible
    assert ('cancel_orders', ['accepted-1']) in client.calls, client.calls
    assert ledger.events('cancel_requested')
    assert ledger.events('cancel_result')


def test_accepted_order_falls_back_to_token_cleanup_when_exact_cancel_fails(
        tmp_path, monkeypatch):
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)

    class C(FakeClient):
        def __init__(self):
            super().__init__()
            self.cancel_calls = 0

        def create_limit_order(self, **kw):
            return ('signed', kw)

        def post_orders(self, orders):
            self.open_orders.append(Order('T1', 0.40, id='accepted-1'))
            return [type('AcceptedOrder', (),
                         {'ok': True, 'order_id': 'accepted-1'})()]

        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel_orders', list(order_ids)))
            self.cancel_calls += 1
            if self.cancel_calls == 1:
                raise RuntimeError('exact-id cancel unavailable')
            wanted = {str(x) for x in order_ids}
            self.open_orders = [o for o in self.open_orders
                                if str(o.id) not in wanted]
            return {'canceled': tuple(order_ids), 'not_canceled': {}}

    class BadResultLedger(live_ledger.LiveLedger):
        def record_order_result(self, intent, response, *, cycle=None):
            raise OSError('ledger disk full')

    client = C()
    ledger = BadResultLedger(tmp_path / 'ledger.jsonl', wallet='0xw',
                             profile='p')
    intent = dict(cond='0xc', leg='yes', token='T1', price=0.40, size=5.0)

    try:
        live._place_order_intents(
            client, [(intent, 5.0)], ledger=ledger, cycle=1)
    except RuntimeError as exc:
        assert 'cleanup confirmed' in str(exc)
    else:
        raise AssertionError('accepted order survived a failed result append')

    assert client.open_orders == [], client.open_orders
    assert ('cancel_orders', ['accepted-1']) in client.calls, client.calls
    assert any(call[0] == 'cancel_orders' and 'accepted-1' in call[1]
               for call in client.calls[1:]), client.calls


def test_accepted_order_cleanup_needs_visible_evidence_after_exact_failure(
        tmp_path, monkeypatch):
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)

    class C(FakeClient):
        def __init__(self):
            super().__init__(open_orders=[Order('T1', 0.55, id='unrelated')])
            self.cancel_calls = 0

        def create_limit_order(self, **kw):
            return ('signed', kw)

        def post_orders(self, orders):
            return [type('AcceptedOrder', (),
                         {'ok': True, 'order_id': 'accepted-1'})()]

        def cancel_orders(self, *, order_ids):
            self.cancel_calls += 1
            if 'accepted-1' in order_ids:
                raise RuntimeError('cancel endpoint unavailable')
            wanted = {str(x) for x in order_ids}
            self.open_orders = [o for o in self.open_orders
                                if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    class BadResultLedger(live_ledger.LiveLedger):
        def record_order_result(self, intent, response, *, cycle=None):
            raise OSError('ledger disk full')

    client = C()
    ledger = BadResultLedger(tmp_path / 'ledger.jsonl', wallet='0xw',
                             profile='p')
    intent = dict(cond='0xc', leg='yes', token='T1', price=0.40, size=5.0)

    try:
        live._place_order_intents(
            client, [(intent, 5.0)], ledger=ledger, cycle=1)
    except RuntimeError as exc:
        assert 'cleanup was not confirmed' in str(exc), exc
    else:
        raise AssertionError('missing cleanup evidence was treated as success')
    assert client.cancel_calls == 1, client.cancel_calls


def test_shutdown_cancel_is_scoped_to_managed_tokens():
    class C(FakeClient):
        def __init__(self):
            super().__init__(open_orders=[
                Order('OURS', 0.4, id='our1'),
                Order('MANUAL', 0.6, id='manual1'),
            ])

    c = C()
    n, confirmed = live.cancel_open_orders_for_tokens(
        c, {'OURS'}, reason='shutdown_cancel')
    assert (n, confirmed) == (1, True)
    assert ('cancel_orders', ['our1']) in c.calls, c.calls


def test_ambiguous_batch_waits_for_delayed_order_visibility():
    class DelayedVisibility:
        def __init__(self):
            self.reads = 0
            self.orders = []
            self.cancelled = []

        def list_open_orders(self):
            self.reads += 1
            if self.reads == 3:
                self.orders = [Order('T1', 0.4, id='late')]
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            self.cancelled.append(list(order_ids))
            wanted = {str(x) for x in order_ids}
            self.orders = [o for o in self.orders if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    client = DelayedVisibility()
    assert live._cancel_ambiguous_batch(
        client, {'T1'}, sleep_fn=lambda _delay: None) is True
    assert client.cancelled == [['late']], client.cancelled
    assert client.orders == []


def test_ambiguous_cleanup_fails_closed_when_order_listing_is_unknown():
    class UnknownListing:
        def list_open_orders(self):
            return None

    assert live._cancel_ambiguous_batch(
        UnknownListing(), {'T1'}, sleep_fn=lambda _delay: None) is False


def test_ambiguous_empty_listing_stays_guarded_until_later_order_visible(
        tmp_path, monkeypatch):
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')

    class C:
        def __init__(self):
            self.visible = False
            self.appeared = False
            self.orders = []

        def list_open_orders(self):
            if not self.visible:
                return []
            if not self.appeared:
                self.appeared = True
                self.orders = [Order('T1', 0.40, id='late')]
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            wanted = {str(x) for x in order_ids}
            self.orders = [o for o in self.orders
                           if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    client = C()
    assert live._cancel_ambiguous_batch(
        client, {'T1'}, ledger=ledger, cycle=1,
        sleep_fn=lambda _delay: None) is False
    assert live_ledger.open_order_ambiguities(ledger) == {'T1': []}

    client.visible = True
    ok, remaining = live.resolve_ambiguous_order_guards(
        client, ledger, cycle=2)

    assert ok, remaining
    assert remaining == {}
    assert client.orders == []
    assert live_ledger.open_order_ambiguities(ledger) == {}


def test_direct_ambiguous_cleanup_preserves_existing_unseen_guard(tmp_path):
    import live_ledger

    class C:
        def __init__(self):
            self.orders = [Order('T1', 0.40, id='o2')]
            self.cancel_calls = []

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            self.cancel_calls.append(list(order_ids))
            wanted = {str(x) for x in order_ids}
            self.orders = [o for o in self.orders
                           if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    cases = (
        ('state', True, False),
        ('ledger', False, True),
        ('state_and_ledger', True, True),
    )
    for name, seed_state, seed_ledger in cases:
        ledger = live_ledger.LiveLedger(
            tmp_path / f'{name}.jsonl', wallet='0xw', profile='p')
        state = ({'_ambiguous_order_guards': {'T1': ['o1']}}
                 if seed_state else {})
        if seed_ledger:
            live._record_ambiguous_order_guard(
                ledger, {'T1'}, cycle=1, order_ids=('o1',))

        client = C()
        ok = live._cancel_ambiguous_batch(
            client, {'T1'}, ledger=ledger, cycle=2, state=state,
            sleep_fn=lambda _delay: None)

        assert ok is False, name
        assert client.cancel_calls == [], (name, client.cancel_calls)
        assert state['_ambiguous_order_guards'] == {'T1': ['o1']}, (name, state)
        assert live_ledger.open_order_ambiguities(ledger) == {
            'T1': ['o1']}, (
                name, live_ledger.open_order_ambiguities(ledger))


def test_resolve_ambiguity_cancels_state_guard_when_history_read_fails(
        tmp_path, monkeypatch):
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    real_open_order_ambiguities = live_ledger.open_order_ambiguities

    def fail_guard_read(_ledger):
        raise OSError('guard history unreadable')

    monkeypatch.setattr(live_ledger, 'open_order_ambiguities', fail_guard_read)
    state = {'_ambiguous_order_guards': {'T1': ['o1']}}

    class C:
        def __init__(self):
            self.orders = [Order('T1', 0.40, id='o1')]
            self.cancel_calls = []

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            self.cancel_calls.append(list(order_ids))
            wanted = {str(x) for x in order_ids}
            self.orders = [o for o in self.orders
                           if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    client = C()
    ok, remaining = live.resolve_ambiguous_order_guards(
        client, ledger, cycle=2, state=state)

    assert ok is False
    assert remaining
    assert client.cancel_calls == [['o1']], client.cancel_calls
    assert client.orders == []
    assert state['_ambiguous_order_guards'] == {'T1': []}, state

    monkeypatch.setattr(live_ledger, 'open_order_ambiguities',
                        real_open_order_ambiguities)
    assert real_open_order_ambiguities(ledger) == {'T1': []}


def test_resolve_guard_read_failure_does_not_erase_guard_on_empty_listing(
        tmp_path, monkeypatch):
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    live._record_ambiguous_order_guard(
        ledger, {'T1'}, cycle=1, order_ids=('o1',))
    real_open_order_ambiguities = live_ledger.open_order_ambiguities

    def fail_guard_read(_ledger):
        raise OSError('guard history unreadable')

    monkeypatch.setattr(live_ledger, 'open_order_ambiguities', fail_guard_read)
    state = {'_ambiguous_order_guards': {'T1': ['o1']}}

    class C:
        def __init__(self):
            self.orders = []

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            wanted = {str(x) for x in order_ids}
            self.orders = [o for o in self.orders
                           if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    client = C()
    for cycle in (2, 3):
        ok, remaining = live.resolve_ambiguous_order_guards(
            client, ledger, cycle=cycle, state=state)
        assert ok is False, (cycle, remaining)
        assert state['_ambiguous_order_guards'].get('T1'), (cycle, state)
        assert remaining == {'T1': ['', 'o1']}, (cycle, remaining)

    monkeypatch.setattr(live_ledger, 'open_order_ambiguities',
                        real_open_order_ambiguities)
    client.orders = [Order('T1', 0.40, id='o1')]
    ok, remaining = live.resolve_ambiguous_order_guards(
        client, ledger, cycle=4, state=state)
    assert ok is False, remaining
    assert remaining == {'T1': []}, remaining
    assert client.orders == []

    ok, remaining = live.resolve_ambiguous_order_guards(
        client, ledger, cycle=5, state=state)
    assert ok is True, remaining
    assert remaining == {}, remaining
    assert live_ledger.open_order_ambiguities(ledger) == {}


def test_ambiguous_cleanup_preserves_unread_ledger_guard_without_state_ids(
        tmp_path, monkeypatch):
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    live._record_ambiguous_order_guard(
        ledger, {'T1'}, cycle=1, order_ids=('o1',))
    real_open_order_ambiguities = live_ledger.open_order_ambiguities

    def fail_guard_read(_ledger):
        raise OSError('guard history unreadable')

    monkeypatch.setattr(live_ledger, 'open_order_ambiguities', fail_guard_read)

    class C:
        def __init__(self):
            self.orders = [Order('T1', 0.40, id='o2')]
            self.cancel_calls = []

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            self.cancel_calls.append(list(order_ids))
            wanted = {str(x) for x in order_ids}
            self.orders = [o for o in self.orders
                           if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    client = C()
    state = {}
    ok = live._cancel_ambiguous_batch(
        client, {'T1'}, ledger=ledger, cycle=2, state=state,
        sleep_fn=lambda _delay: None)

    assert ok is False
    assert client.cancel_calls == [['o2']], client.cancel_calls
    assert state['_ambiguous_order_guards'] == {'T1': []}, state

    monkeypatch.setattr(live_ledger, 'open_order_ambiguities',
                        real_open_order_ambiguities)
    assert real_open_order_ambiguities(ledger) == {'T1': ['', 'o1']}


def test_multi_token_ambiguous_guards_resolve_only_visible_token(
        tmp_path, monkeypatch):
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    live._record_ambiguous_order_guard(ledger, {'T1', 'T2'}, cycle=1)

    class C:
        def __init__(self):
            self.orders = [Order('T1', 0.40, id='visible-t1')]

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            wanted = {str(x) for x in order_ids}
            self.orders = [o for o in self.orders
                           if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    client = C()
    ok, remaining = live.resolve_ambiguous_order_guards(
        client, ledger, cycle=2)

    assert ok is False, remaining
    assert client.orders == []
    assert remaining == {'T2': []}, remaining
    assert live_ledger.open_order_ambiguities(ledger) == {'T2': []}


def test_ambiguous_guard_append_failure_persists_state_across_cycle(
        tmp_path, monkeypatch):
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')

    def fail_append(*_args, **_kwargs):
        raise OSError('ledger disk full')

    monkeypatch.setattr(ledger, 'append', fail_append)
    state = {}

    class EmptyListing:
        def list_open_orders(self):
            return []

    assert live._cancel_ambiguous_batch(
        EmptyListing(), {'T1'}, ledger=ledger, cycle=1, state=state,
        sleep_fn=lambda _delay: None) is False
    assert state['_ambiguous_order_guards'] == {'T1': []}

    class LaggingListing:
        def list_open_orders(self):
            return None

    ok, remaining = live.resolve_ambiguous_order_guards(
        LaggingListing(), ledger, cycle=2, state=state)

    assert ok is False, remaining
    assert remaining == {'T1': []}, remaining
    assert state['_ambiguous_order_guards'] == {'T1': []}


def test_same_token_ambiguous_guard_keeps_unseen_order_guarded(
        tmp_path, monkeypatch):
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    state = {'_ambiguous_order_guards': {'T1': ['o1', 'o2']}}

    class C:
        def __init__(self):
            self.orders = [Order('T1', 0.40, id='o1')]

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            wanted = {str(x) for x in order_ids}
            self.orders = [o for o in self.orders
                           if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    client = C()
    ok, remaining = live.resolve_ambiguous_order_guards(
        client, ledger, cycle=2, state=state)

    assert ok is False, remaining
    assert client.orders == []
    assert remaining == {'T1': ['o2']}, remaining
    assert state['_ambiguous_order_guards'] == {'T1': ['o2']}


def test_empty_ambiguous_sentinel_survives_known_order_resolution(
        tmp_path, monkeypatch):
    import live_ledger
    monkeypatch.setattr(live.time, 'sleep', lambda _seconds: None)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')
    live._record_ambiguous_order_guard(
        ledger, {'T1'}, cycle=1, order_ids=('o1',))
    state = {'_ambiguous_order_guards': {'T1': []}}

    class C:
        def __init__(self):
            self.orders = [Order('T1', 0.40, id='o1')]

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            wanted = {str(x) for x in order_ids}
            self.orders = [o for o in self.orders
                           if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

    client = C()
    ok, remaining = live.resolve_ambiguous_order_guards(
        client, ledger, cycle=2, state=state)

    assert ok is False, remaining
    assert client.orders == []
    assert remaining == {'T1': []}, remaining
    assert state['_ambiguous_order_guards'] == {'T1': []}, state
    assert live_ledger.open_order_ambiguities(ledger) == {'T1': []}

    ok, remaining = live.resolve_ambiguous_order_guards(
        client, ledger, cycle=3, state=state)

    assert ok is False, remaining
    assert remaining == {'T1': []}, remaining
    assert state['_ambiguous_order_guards'] == {'T1': []}, state
    assert live_ledger.open_order_ambiguities(ledger) == {'T1': []}


def test_empty_ambiguous_sentinel_is_not_cleared_by_repeated_empty_lists():
    class Empty:
        def list_open_orders(self):
            return []

    state = {'_ambiguous_order_guards': {'T1': []}}
    for cycle in (1, 2, 3):
        ok, remaining = live.resolve_ambiguous_order_guards(
            Empty(), None, cycle=cycle, state=state)
        assert ok is False, remaining
        assert remaining == {'T1': []}, remaining
        assert state['_ambiguous_order_guards'] == {'T1': []}, state


def test_reconcile_blocks_on_persisted_ambiguous_state_guard():
    client = FakeClient()
    state = {'_ambiguous_order_guards': {'T1': ['o1']}}
    intents = [dict(token='T1', cond='0xc', leg='yes', price=0.40,
                    size=5.0, tick=0.01)]

    placed = live.reconcile(client, intents, True, managed={'T1'}, state=state)

    assert placed == 0
    assert client.placed == []


def test_cancel_still_runs_when_ledger_writes_fail():
    class BadLedger:
        def record_cancel_request(self, *a, **k):
            raise OSError('ledger disk full')

        def record_cancel_result(self, *a, **k):
            raise OSError('ledger disk full')

    c = FakeClient(open_orders=[Order('OURS', 0.4, id='our1')])
    n, confirmed = live.cancel_open_orders_for_tokens(
        c, {'OURS'}, ledger=BadLedger(), reason='shutdown_cancel')
    assert n == 1 and confirmed is False
    assert c.open_orders == []
    assert ('cancel_orders', ['our1']) in c.calls, c.calls


def test_reconcile_cancel_timeout_persists_guard_across_empty_cycle(tmp_path):
    import live_ledger
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')

    class C(FakeClient):
        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel_orders', list(order_ids)))
            raise TimeoutError('cancel response lost')

    client = C(open_orders=[Order('T1', 0.05, id='stale', size=10)])
    placed = live.reconcile(
        client, [dict(token='T1', price='0.06', size=5)], live=True,
        managed={'T1'}, ledger=ledger, cycle=1, state={})

    assert placed == 0
    assert live_ledger.open_order_ambiguities(ledger) == {'T1': ['stale']}

    class Empty:
        def list_open_orders(self):
            return []

    ok, remaining = live.resolve_ambiguous_order_guards(
        Empty(), ledger, cycle=2)
    assert ok is False, remaining
    assert remaining == {'T1': ['stale']}, remaining


def test_condition_cancel_refusal_persists_guard_across_empty_cycle(tmp_path):
    import live_ledger
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')

    class C:
        def list_open_orders(self):
            order = Order('T1', 0.5, id='o1')
            order.condition_id = '0xc'
            return pag(order)

        def cancel_orders(self, *, order_ids):
            return dict(canceled=(), not_canceled={
                str(order_id): 'refused' for order_id in order_ids})

    n, confirmed = live.cancel_orders_for_conditions(
        C(), {'0xc'}, ledger=ledger, cycle=1, reason='pre_merge')

    assert (n, confirmed) == (0, False)
    assert live_ledger.open_order_ambiguities(ledger) == {'T1': ['o1']}

    class Empty:
        def list_open_orders(self):
            return []

    ok, remaining = live.resolve_ambiguous_order_guards(
        Empty(), ledger, cycle=2)
    assert ok is False, remaining
    assert remaining == {'T1': ['o1']}, remaining


def test_token_cancel_connection_loss_persists_guard_across_empty_cycle(
        tmp_path):
    import live_ledger
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xw', profile='p')

    class C:
        def list_open_orders(self):
            return pag(Order('T1', 0.5, id='o1'))

        def cancel_orders(self, *, order_ids):
            raise ConnectionError('cancel transport lost')

    n, confirmed = live.cancel_open_orders_for_tokens(
        C(), {'T1'}, ledger=ledger, cycle=1, reason='shutdown_cancel')

    assert (n, confirmed) == (0, False)
    assert live_ledger.open_order_ambiguities(ledger) == {'T1': ['o1']}

    class Empty:
        def list_open_orders(self):
            return []

    ok, remaining = live.resolve_ambiguous_order_guards(
        Empty(), ledger, cycle=2)
    assert ok is False, remaining
    assert remaining == {'T1': ['o1']}, remaining


def test_condition_cancel_ledger_failure_blocks_follow_on_merge():
    """A verified cancel is not enough if its durable evidence was lost.

    The exchange cancel must still happen, but a merge/redeem/flatten that
    depends on the condition-wide pre-cancel must not proceed when the ledger
    cannot prove the cancel result after a crash.
    """
    class BadLedger:
        def record_cancel_request(self, *a, **k):
            raise OSError('ledger disk full')

        def record_cancel_result(self, *a, **k):
            raise OSError('ledger disk full')

        def record_transaction(self, kind, *a, **k):
            if kind == 'merge_intent':
                raise AssertionError(
                    'merge intent must not be written after lost cancel evidence')

    class C(FakeClient):
        def __init__(self):
            super().__init__(open_orders=[Order('T1', 0.5, id='o1')])
            self.open_orders[0].condition_id = '0xc'
            self.merged = []

        def merge_multiple_positions(self, *, positions):
            self.merged.append(positions)
            raise AssertionError('merge must be blocked without cancel evidence')

    c = C()
    inv = {'0xc': dict(yes=5.0, no=5.0, yes_cost=4.0, no_cost=4.0)}
    n = live.merge_complete_sets(
        c, inv, cancel_first=True, ledger=BadLedger(), cycle=1)
    assert n == 0 and c.merged == [], c.merged
    assert c.open_orders == [], c.open_orders


def test_tx_waits_and_confirms_without_a_ledger():
    class Handle:
        transaction_hash = '0xsubmitted'

        def wait(self):
            return dict(transaction_hash='0xconfirmed')

    tx, confirmed = live._record_tx_event(
        None, 'merge', '0xc', Handle(), cycle=1)
    assert confirmed is True and tx == '0xconfirmed'


def test_tx_handle_without_waiter_is_pending_not_success():
    import tempfile
    import live_ledger

    class Handle:
        transaction_hash = '0xsubmitted'

    with tempfile.TemporaryDirectory() as td:
        ledger = live_ledger.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                                        wallet='0xw', profile='p')
        tx, confirmed = live._record_tx_event(
            ledger, 'merge', '0xc', Handle(), cycle=1, amount=5)
        assert tx == '0xsubmitted' and confirmed is False
        assert ledger.events('merge_pending')
        assert live_ledger.pending_transactions(ledger)


def test_unmanaged_wallet_scope_blocks_manual_positions_and_orders():
    snapshot = dict(
        positions=[
            dict(asset_id='OURS', condition_id='0xc', outcome='No',
                 current_size=5, avg_price=0.8),
            dict(asset_id='MANUAL', condition_id='0xd', outcome='Yes',
                 current_size=3, avg_price=0.5),
        ],
        open_orders=[
            dict(id='ours-o', asset_id='OURS', condition_id='0xc'),
            dict(id='manual-o', asset_id='MANUAL-ORDER', condition_id='0xe'),
        ])
    got = live.unmanaged_wallet_assets(snapshot, {'OURS'})
    assert [x['asset_id'] for x in got['positions']] == ['MANUAL'], got
    assert [x['order_id'] for x in got['orders']] == ['manual-o'], got
    assert live.unmanaged_wallet_assets(snapshot, {'OURS', 'MANUAL',
                                                   'MANUAL-ORDER'}) == dict(
        positions=[], orders=[])
    print('unmanaged wallet scope guard                 : OK')


def test_batch_allowance_rejection_retries_safe_single_path():
    class Rejected:
        ok = False
        code = 'not_enough_balance'
        message = 'refresh allowance'

    class C(FakeClient):
        def create_limit_order(self, **kw):
            return 'signed'

        def post_orders(self, orders):
            return [Rejected()]

    c = C()
    intents = [dict(cond='0xc', leg='no', token='T1', price=0.5, size=5.0)]
    placed = live.reconcile(c, intents, True, managed=set())
    assert placed == 1
    assert c.placed and c.placed[0]['post_only'] is True


def test_sdk_items():
    """sdk_items must unwrap SDK Paginators (and tolerate plain lists)."""
    o1, o2 = Order('T1', 0.1, id='a'), Order('T2', 0.2, id='b')
    assert [o.id for o in live.sdk_items(pag(o1, o2))] == ['a', 'b']
    assert [o.id for o in live.sdk_items([o1, o2])] == ['a', 'b']      # plain list
    assert live.sdk_items([]) == [] and live.sdk_items(None) == []
    # multi-page, and an already-iterated list of Pages
    multi = Paginator(Page((o1,), has_more=True, next_cursor='c'), Page((o2,)))
    assert [o.id for o in live.sdk_items(multi)] == ['a', 'b']
    assert [o.id for o in live.sdk_items(list(multi))] == ['a', 'b']
    print("sdk_items unwraps SDK pagination : OK")


def test_official_sdk_models_parse_with_live_helpers():
    from polymarket.models.clob.account import ClobTrade, OpenOrder
    trade = ClobTrade.model_validate({
        'id': 't1', 'market': '0x' + 'a' * 64, 'asset_id': '1',
        'owner': 'x', 'maker_address': '0x' + 'b' * 40,
        'taker_order_id': 'o', 'side': 'BUY', 'trader_side': 'MAKER',
        'price': '0.8', 'size': '5', 'outcome': 'No',
        'status': 'CONFIRMED', 'fee_rate_bps': '0', 'bucket_index': 0,
        'transaction_hash': None, 'maker_orders': [],
        'match_time': 100, 'last_update': 101,
    })
    order = OpenOrder.model_validate({
        'id': 'o1', 'market': '0x' + 'a' * 64, 'asset_id': '1',
        'owner': 'x', 'maker_address': '0x' + 'b' * 40, 'side': 'BUY',
        'price': '0.5', 'original_size': '10', 'size_matched': '3',
        'outcome': 'No', 'order_type': 'GTC', 'status': 'LIVE',
        'associate_trades': [], 'created_at': 100, 'expiration': None,
    })
    assert live._trade_status(trade) == 'CONFIRMED'
    assert live._ts(trade.matched_at) == 100
    assert live._remaining(order) == 7.0
    assert live._order_key(order) == ('1', 0.5)
    print('official SDK 0.14 models parse    : OK')


def test_live_environment_caps_onchain_wait_below_one_cycle():
    from polymarket._internal.environment import get_environment_config
    from polymarket.environments import PRODUCTION

    env = live.live_environment()
    cfg = get_environment_config(env)
    production = get_environment_config(PRODUCTION)

    wait_s = (cfg.relayer_max_polls * cfg.relayer_poll_frequency_ms) / 1000.0
    assert wait_s <= live.LIVE_TX_MAX_WAIT_S + 1e-9, wait_s
    assert wait_s < 30.0, wait_s
    assert cfg.chain_id == production.chain_id == 137
    assert cfg.clob_url == production.clob_url
    assert cfg.relayer_url == production.relayer_url
    print('live SDK on-chain wait capped     : OK')


def test_merge():
    c = FakeClient()
    inv = {'0xaa': dict(yes=10.0, no=4.0, yes_cost=4.0, no_cost=2.0),
           '0xbb': dict(yes=0.5, no=9.0, yes_cost=0.2, no_cost=5.0)}
    # wallet view (MERGEABLE listing) is the primary source; amount is 'max' so
    # the SDK resolves the size from ON-CHAIN balances.  Local pairs >= 0.5 act
    # as a union/fallback so a lagging listing cannot hide a mergeable pair.
    c.list_positions = lambda **kw: pag(_Pos('0xaa'))
    n = live.merge_complete_sets(c, inv)
    assert n == 2, n
    kind, reqs = c.calls[-1]
    assert kind == 'merge' and reqs[0] == {'condition_id': '0xbb', 'amount': 'max'}, reqs
    got = {r[1][0]['condition_id'] for r in c.calls}
    assert got == {'0xaa', '0xbb'}, got
    print("merge request built (amount=max) : OK ->", reqs)

    # listing-only condition (not in local inventory) is still merged
    c1 = FakeClient()
    c1.list_positions = lambda **kw: pag(_Pos('0xcc'))
    assert live.merge_complete_sets(c1, {}) == 1, c1.calls
    print("merge follows the wallet view    : OK")

    # the listing failing must fall back to local inventory, not silently no-op
    class Bad(FakeClient):
        def list_positions(self, **kw):
            raise RuntimeError('boom')
    c2 = Bad()
    n2 = live.merge_complete_sets(c2, inv)
    assert n2 == 2 and c2.calls[-1][1] == [{'condition_id': '0xbb', 'amount': 'max'}], c2.calls
    print("merge falls back to local inv    : OK")

    # a reverting condition must not stop the others (one call per condition)
    class Flaky(FakeClient):
        def merge_multiple_positions(self, *, positions):
            from polymarket.errors import UserInputError
            self.calls.append(('merge', positions))
            if positions[0]['condition_id'] == '0xaa':
                # A pre-submit input rejection is safe to skip; an
                # unclassified exception must instead block the desk.
                raise UserInputError('revert')
            return ConfirmedHandle()
    c3 = Flaky()
    c3.list_positions = lambda **kw: pag(_Pos('0xaa'), _Pos('0xbb'))
    assert live.merge_complete_sets(c3, {'0xaa': inv['0xaa'], '0xbb': inv['0xbb']}) == 1, c3.calls
    print("merge isolates a pre-submit reject: OK")

    class Unknown(FakeClient):
        def merge_multiple_positions(self, *, positions):
            self.calls.append(('merge', positions))
            raise RuntimeError('unknown post-submit failure')

    c4 = Unknown()
    c4.list_positions = lambda **kw: pag(_Pos('0xaa'))
    try:
        live.merge_complete_sets(c4, {})
    except RuntimeError:
        pass
    else:
        raise AssertionError('unknown merge failure must block placement')
    print("merge blocks on unknown failure   : OK")


def test_merge_reuses_empty_mergeable_listing():
    class C(FakeClient):
        def __init__(self):
            super().__init__()
            self.position_calls = 0

        def list_positions(self, **kw):
            self.position_calls += 1
            return pag()

    c = C()
    assert live.merge_complete_sets(c, {}) == 0
    assert c.position_calls == 1, c.position_calls


def test_merge_skips_one_sided_mergeable_rows():
    class C(FakeClient):
        def list_positions(self, **kw):
            return pag(dict(condition_id='0xc', asset_id='TY', outcome='Yes',
                            current_size=10, avg_price=0.4))

    c = C()
    assert live.merge_complete_sets(c, {}) == 0
    assert not any(call[0] == 'merge' for call in c.calls), c.calls


def test_redeem_reuses_settlement_groups():
    class C:
        wallet = '0xw'

        def list_positions(self, **kw):
            raise AssertionError('redeem should reuse the settlement snapshot')

        def redeem_positions(self, *, condition_id):
            return ConfirmedHandle()

    groups = {'0xc': dict(payout=5.0, cost=4.0, rows=[])}
    assert live.redeem_resolved(C(), dry=False, groups=groups) == 1


def test_redeem_cancel_first_verifies_before_burning_positions():
    class C:
        wallet = '0xw'

        def __init__(self, ok):
            self.ok = ok
            self.open_orders = [dict(
                id='stale', asset_id='Y1', condition_id='0xc', side='BUY',
                price='0.9', original_size='5', size_matched='0')]
            self.calls = []
            self.redeemed = []

        def list_open_orders(self, **kw):
            return list(self.open_orders)

        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel_orders', list(order_ids)))
            if not self.ok:
                return {'canceled': (), 'not_canceled': {'stale': 'ERROR'}}
            self.open_orders = []
            return {'canceled': tuple(order_ids), 'not_canceled': {}}

        def redeem_positions(self, *, condition_id):
            self.redeemed.append(condition_id)
            return ConfirmedHandle()

    groups = {'0xc': dict(payout=5.0, cost=4.0, rows=[])}
    bad = C(False)
    assert live.redeem_resolved(
        bad, dry=False, groups=groups, cancel_first=True) == 0
    assert bad.redeemed == []

    good = C(True)
    assert live.redeem_resolved(
        good, dry=False, groups=groups, cancel_first=True) == 1
    assert good.redeemed == ['0xc']
    assert good.calls[0] == ('cancel_orders', ['stale']), good.calls


def test_merge_cancel_first_cancels_before_merge():
    """Live merge must not leave pre-merge quotes resting while the tx settles."""
    class P:
        condition_id = '0xaa'

    class O:
        id = 'o1'
        condition_id = '0xaa'
        asset_id = 'T1'

    class OOther:
        id = 'o2'
        condition_id = '0xbb'
        asset_id = 'T2'

    class C(FakeClient):
        wallet = '0xW'

        def __init__(self):
            super().__init__(open_orders=[O(), OOther()])

        def list_positions(self, **kw):
            return pag(P())

    c = C()
    n = live.merge_complete_sets(c, {}, cancel_first=True)
    assert n == 1, c.calls
    assert [call[0] for call in c.calls] == ['cancel_orders', 'merge'], c.calls
    assert c.calls[0][1] == ['o1'], c.calls
    print("merge cancels condition orders first: OK")


def test_pending_merge_blocks_next_placement():
    class H:
        transaction_hash = '0xpending'

        def wait(self):
            raise TimeoutError('not mined')

    class C(FakeClient):
        def list_positions(self, **kw):
            return pag(_Pos('0xaa'))

        def merge_multiple_positions(self, *, positions):
            self.calls.append(('merge', positions))
            return H()

    c = C()
    inv = {'0xaa': dict(yes=5.0, no=5.0, yes_cost=4.0, no_cost=4.0)}
    try:
        live.merge_complete_sets(c, inv)
    except RuntimeError as exc:
        assert 'blocking new placement' in str(exc)
    else:
        raise AssertionError('pending merge did not block placement')


def test_merge_cancel_first_blocks_merge_on_refused_cancel():
    """An unconfirmed protective cancel must not be followed by a merge."""
    class P:
        condition_id = '0xaa'

    class O:
        id = 'o1'
        condition_id = '0xaa'
        asset_id = 'T1'

    class C(FakeClient):
        wallet = '0xW'

        def list_positions(self, **kw):
            return pag(P())

        def list_open_orders(self, **kw):
            return pag(O())

        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel_orders', list(order_ids)))
            return self.cancel_response

    c = C()
    c.cancel_response = {'canceled': (), 'not_canceled': {'o1': 'refused'}}
    n = live.merge_complete_sets(c, {}, cancel_first=True)
    assert n == 0, c.calls
    assert [call[0] for call in c.calls] == ['cancel_orders'], c.calls
    print("merge blocked on refused pre-cancel : OK")


def test_merge_precancel_failure_is_recorded():
    import tempfile
    import live_ledger as ll

    class P:
        condition_id = '0xaa'

    class O:
        id = 'o1'
        condition_id = '0xaa'
        asset_id = 'T1'

    class C(FakeClient):
        wallet = '0xW'

        def list_positions(self, **kw):
            return pag(P())

        def list_open_orders(self, **kw):
            return pag(O())

        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel_orders', list(order_ids)))
            return {'canceled': (), 'not_canceled': {'o1': 'refused'}}

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xW', profile='p')
        assert live.merge_complete_sets(
            C(), {}, cancel_first=True, ledger=ledger, cycle=1) == 0
        event = ledger.events('merge_precancel_failed')[-1]['data']
        assert event['extra']['conditions'] == ['0xaa'], event


def test_merge_cancel_first_blocks_on_missing_order_id():
    """An order with no id cannot be cancelled, so the merge must not proceed."""
    class P:
        condition_id = '0xaa'

    class O:
        condition_id = '0xaa'
        asset_id = 'T1'

    class C(FakeClient):
        wallet = '0xW'

        def list_positions(self, **kw):
            return pag(P())

        def list_open_orders(self, **kw):
            return pag(O())

    c = C()
    n = live.merge_complete_sets(c, {}, cancel_first=True)
    assert n == 0, c.calls
    assert c.calls == [], c.calls
    print("merge blocked on missing order id   : OK")


def test_merge_cancel_first_blocks_on_missing_condition_id():
    """An order with no condition id cannot be attributed to the merge set."""
    class P:
        condition_id = '0xaa'

    class O:
        id = 'o1'
        asset_id = 'T1'

    class C(FakeClient):
        wallet = '0xW'

        def list_positions(self, **kw):
            return pag(P())

        def list_open_orders(self, **kw):
            return pag(O())

    c = C()
    n = live.merge_complete_sets(c, {}, cancel_first=True)
    assert n == 0, c.calls
    assert c.calls == [], c.calls
    print("merge blocked on missing condition id: OK")


def test_condition_cancel_listing_failure_persists_guard(tmp_path):
    import live_ledger as ll

    class C:
        def list_open_orders(self):
            raise OSError('listing unavailable')

    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xW', profile='p')
    n, confirmed = live.cancel_orders_for_conditions(
        C(), {'0xaa'}, ledger=ledger, cycle=1,
        state={'quoted_tokens': ['T1']})

    assert (n, confirmed) == (0, False)
    assert ll.open_order_ambiguities(ledger) == {'T1': []}


def test_token_cancel_listing_failure_persists_guard(tmp_path):
    import live_ledger as ll

    class C:
        def list_open_orders(self):
            raise OSError('listing unavailable')

    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xW', profile='p')
    n, confirmed = live.cancel_open_orders_for_tokens(
        C(), {'T1'}, ledger=ledger, cycle=1, state={})

    assert (n, confirmed) == (0, False)
    assert ll.open_order_ambiguities(ledger) == {'T1': []}


def test_condition_cancel_missing_order_id_persists_guard(tmp_path):
    import live_ledger as ll

    class O:
        condition_id = '0xaa'
        asset_id = 'T1'

    class C:
        def list_open_orders(self):
            return pag(O())

    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xW', profile='p')
    n, confirmed = live.cancel_orders_for_conditions(
        C(), {'0xaa'}, ledger=ledger, cycle=1,
        state={'quoted_tokens': ['T1']})

    assert (n, confirmed) == (0, False)
    assert ll.open_order_ambiguities(ledger) == {'T1': []}


def test_condition_cancel_missing_condition_id_persists_guard(tmp_path):
    import live_ledger as ll

    class O:
        id = 'o1'
        asset_id = 'T1'

    class C:
        def list_open_orders(self):
            return pag(O())

    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xW', profile='p')
    n, confirmed = live.cancel_orders_for_conditions(
        C(), {'0xaa'}, ledger=ledger, cycle=1,
        state={'quoted_tokens': ['T1']})

    assert (n, confirmed) == (0, False)
    assert ll.open_order_ambiguities(ledger) == {'T1': []}


def test_token_cancel_missing_order_id_persists_guard(tmp_path):
    import live_ledger as ll

    class O:
        asset_id = 'T1'

    class C:
        def list_open_orders(self):
            return pag(O())

    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xW', profile='p')
    n, confirmed = live.cancel_open_orders_for_tokens(
        C(), {'T1'}, ledger=ledger, cycle=1, state={})

    assert (n, confirmed) == (0, False)
    assert ll.open_order_ambiguities(ledger) == {'T1': []}


def test_real_sdk_open_order_exposes_condition_id():
    """The live merge cancel path must work with the real SDK model.

    ``OpenOrder`` aliases the API's deprecated ``market`` field to
    ``condition_id``.  A fake order with only ``condition_id`` would not catch
    a regression in the real model/alias, so construct the SDK object itself.
    """
    from datetime import datetime, timezone
    from decimal import Decimal
    import polymarket

    order = polymarket.OpenOrder(
        id='order-1',
        market='0xabc',
        asset_id='123',
        owner='0xowner',
        maker_address='0xmaker',
        side='BUY',
        price=Decimal('0.50'),
        original_size=Decimal('10'),
        size_matched=Decimal('0'),
        outcome='Yes',
        order_type='GTC',
        status='LIVE',
        created_at=datetime.now(timezone.utc),
    )
    assert order.condition_id == '0xabc'
    assert live._g(order, 'condition_id', 'conditionId') == '0xabc'


def test_redeem_dedupes_by_condition():
    """Two redeemable rows for one condition must produce one redeem call."""
    class P:
        def __init__(self, cond, value, asset):
            self.condition_id = cond
            self.current_value = value
            self.asset_id = asset
            self.current_size = value
            # Settlement accounting must have a real cost basis; missing cost
            # is now a hard error rather than an inferred zero.
            self.avg_price = 0.99

    class C(FakeClient):
        wallet = '0xW'
        def list_positions(self, *, status=None, **kw):
            if status == 'REDEEMABLE':
                return pag(P('0xC', 1.0, 'C1'), P('0xC', 2.0, 'C2'),
                           P('0xD', 3.0, 'D1'))
            if status == 'REDEEMABLE_LOST':
                return pag()
            return pag()
        def redeem_positions(self, condition_id):
            self.calls.append(('redeem', condition_id))
            return ConfirmedHandle()

    c = C()
    assert live.redeem_resolved(c) == 2, c.calls
    assert [x[1] for x in c.calls if x[0] == 'redeem'] == ['0xC', '0xD'], c.calls
    print("redeem dedupes by condition       : OK")

def test_reconcile():
    # dry-run: nothing cancelled/placed, returns intent count
    c = FakeClient()
    intents = [dict(token='T1', price=0.05, size=5), dict(token='T2', price=0.07, size=5)]
    assert live.reconcile(c, intents, live=False) == 2
    assert c.placed == [] and c.calls == []
    print("reconcile dry-run              : OK")

    # live: a stale order is cancelled, wanted ones placed post_only
    c = FakeClient(open_orders=[Order('T9', 0.99, id='stale')])
    live.reconcile(c, intents, live=True)
    assert ('cancel_orders', ['stale']) in c.calls, c.calls
    assert len(c.placed) == 2 and all(p['post_only'] and p['side'] == 'BUY' for p in c.placed)
    print("reconcile live: cancel stale + place wanted post_only : OK")

    # managed guard: orders OUTSIDE the managed token set are left untouched
    c = FakeClient(open_orders=[Order('T9', 0.99, id='stale'),
                                Order('OTHERMKT', 0.5, id='manual')])
    live.reconcile(c, intents, live=True, managed={'T1', 'T2', 'T9'})
    cancelled = [ids for k, ids in c.calls if k == 'cancel_orders']
    assert cancelled == [['stale']], cancelled
    print("reconcile managed guard: keep other-market orders  : OK")

def test_reconcile_tops_up_partial_fill():
    """A partial cancel stops before replacing until its fill is reconciled."""
    # 5-share quote, 3 matched -> 2 left.  The residual is cancelled, but the
    # replacement waits for the matched shares to appear in fill evidence.
    intents = [dict(token='T1', price=0.05, size=5)]
    c = FakeClient(open_orders=[Order('T1', 0.05, id='part', size=5, matched=3)])
    n = live.reconcile(c, intents, live=True)
    assert n == 0, n
    assert c.placed == [], c.placed
    assert ('cancel_orders', ['part']) in c.calls, c.calls
    print("reconcile: shrink<min -> cancel remainder, defer replacement : OK")

    # 10-share quote, 8 matched -> 2 left.  Even a valid-size increment waits for
    # the observed partial fill to be booked first.
    intents10 = [dict(token='T2', price=0.05, size=10)]
    c = FakeClient(open_orders=[Order('T2', 0.05, id='big', size=10, matched=8)])
    n = live.reconcile(c, intents10, live=True)
    assert n == 0 and c.placed == [], c.placed
    assert c.calls == [], c.calls
    print("reconcile: deficit>=min -> defer incremental top-up : OK")

    # Fully resting order -> nothing placed.
    c = FakeClient(open_orders=[Order('T1', 0.05, id='full', size=5, matched=0)])
    n = live.reconcile(c, intents, live=True)
    assert n == 0 and c.placed == [], (n, c.placed)
    print("reconcile: fully resting order left alone   : OK")

    # A target that SHRINKS must not leave the old larger order resting.  This
    # happens after a fill/inventory increase or when the shared event cap
    # reserves less room this cycle.
    c = FakeClient(open_orders=[Order('T1', 0.05, id='big', size=10, matched=0)])
    n = live.reconcile(c, [dict(token='T1', price=0.05, size=5)], live=True)
    assert n == 1 and abs(c.placed[0]['size'] - 5.0) < 1e-9, c.placed
    assert ('cancel_orders', ['big']) in c.calls, c.calls
    print("reconcile: target shrink -> cancel + re-place exact : OK")

    class FailCancel(FakeClient):
        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel_orders', list(order_ids)))
            return {'canceled': (), 'not_canceled': {order_ids[0]: 'ERROR'}}

    c = FailCancel(open_orders=[Order('T1', 0.05, id='stuck', size=10)])
    n = live.reconcile(c, [dict(token='T1', price=0.05, size=5)], live=True)
    assert n == 0 and c.placed == [], (n, c.placed)
    print("reconcile: failed cancel blocks new orders : OK")

    class FailList(FakeClient):
        def list_open_orders(self, **kw):
            raise RuntimeError('listing unavailable')

    c = FailList()
    n = live.reconcile(c, [dict(token='T1', price=0.05, size=5)], live=True)
    assert n == 0 and c.placed == [], (n, c.placed)
    print("reconcile: unknown open orders blocks new orders : OK")


def test_reconcile_cancels_managed_sell_at_wanted_price():
    intents = [dict(token='T1', price=0.05, size=5)]
    c = FakeClient(open_orders=[Order('T1', 0.05, id='sell1', size=5,
                                      side='SELL')])
    n = live.reconcile(c, intents, live=True, managed={'T1'})
    assert n == 1 and c.placed, (n, c.placed)
    assert ('cancel_orders', ['sell1']) in c.calls, c.calls


def test_reconcile_preserve_partial_matches_paper_sticky():
    """The combined live desk must keep a partial fill's residual size.

    ``shadow.process_prints`` reduces ``interval.remaining`` and the next
    cycle's sticky interval keeps that residual.  It does not place a top-up
    back to the original size.  The legacy ``live.py`` top-up behavior remains
    the default for its old entry point, but the combined executor opts in.
    """
    intents = [dict(token='T1', price=0.05, size=5,
                    sleeve_sizes={'q': 5})]
    c = FakeClient(open_orders=[Order('T1', 0.05, id='part', size=5, matched=3)])
    meta = {'T1|0.05000000': {'size': 5, 'sleeve_sizes': {'q': 5}}}
    n = live.reconcile(c, intents, live=True, preserve_partial=True,
                       quote_meta=meta)
    assert n == 0 and c.placed == [] and c.calls == [], (n, c.placed, c.calls)

    # A changed sleeve mix is a new paper interval even when total size is
    # unchanged; replace it at full size.
    c2 = FakeClient(open_orders=[Order('T1', 0.05, id='part', size=5, matched=3)])
    meta2 = {'T1|0.05000000': {'size': 5, 'sleeve_sizes': {'q': 5}}}
    n2 = live.reconcile(c2, [dict(token='T1', price=0.05, size=5,
                                 sleeve_sizes={'low': 5})],
                        live=True, preserve_partial=True, quote_meta=meta2)
    assert n2 == 0 and c2.placed == []
    assert ('cancel_orders', ['part']) in c2.calls
    assert meta2['T1|0.05000000']['sleeve_sizes'] == {'q': 5}, meta2

    # A changed target size still replaces the order, even when preserving
    # partial fills.
    c3 = FakeClient(open_orders=[Order('T1', 0.05, id='big', size=10)])
    n3 = live.reconcile(c3, [dict(token='T1', price=0.05, size=5)],
                        live=True, preserve_partial=True)
    assert n3 == 1 and c3.placed[0]['size'] == 5

    # Missing quote metadata must NOT be treated as an unchanged target.
    # A legacy/restarted state cannot prove the sleeve mix; paper re-quotes
    # full size in that situation, so live must cancel and re-place too.
    c4 = FakeClient(open_orders=[Order('T1', 0.05, id='part', size=5, matched=3)])
    n4 = live.reconcile(c4, [dict(token='T1', price=0.05, size=5,
                                 sleeve_sizes={'q': 5})],
                        live=True, preserve_partial=True, quote_meta={})
    assert n4 == 0 and c4.placed == []
    assert ('cancel_orders', ['part']) in c4.calls
    print("reconcile: combined sticky preserves residual size : OK")


def test_remaining_prefers_original_minus_matched_over_size():
    """Some clients expose `size` as the ORIGINAL amount alongside matched."""
    class O:
        original_size = 10
        size_matched = 7
        size = 10
    assert live._remaining(O()) == 3

    class Legacy:
        size = 4
    assert live._remaining(Legacy()) == 4
    print("remaining size precedence          : OK")


def test_remaining_and_resting_buy_support_dict_and_sdk_models():
    from polymarket.models.clob.account import OpenOrder

    sdk = OpenOrder.model_validate(dict(
        id='sdk1', market='0x' + 'a' * 64, asset_id='T1',
        owner='0xowner', maker_address='0xmaker', side='BUY',
        price='0.50', original_size='10', size_matched='3',
        outcome='No', order_type='GTC', status='LIVE',
        created_at='1700000000'))
    assert live._remaining(sdk) == 7
    assert live.resting_buy_collateral([sdk]) == 3.5

    row = dict(id='dict1', asset_id='T2', side='BUY', price='0.40',
               original_size='10', size_matched='4')
    assert live._remaining(row) == 6
    assert round(live.resting_buy_collateral([row]), 10) == 2.4
    assert live.resting_buy_collateral([dict(row, price='bad')]) is None
    print("SDK/dict order reservation parsing   : OK")


def test_reconcile_accepts_dict_orders_and_cancels_by_id():
    class C(FakeClient):
        def list_open_orders(self, **kw):
            # The caller-provided snapshot is used for planning; this listing
            # is the post-cancel convergence check and must show it is gone.
            self.calls.append(('list_open_orders', kw))
            return pag()

    c = C(open_orders=[])
    snapshot = [dict(id='stale', asset_id='T1', side='BUY', price='0.05',
                     original_size='5', size_matched='0')]
    n = live.reconcile(
        c, [dict(token='T1', price=0.06, size=5)], live=True,
        managed={'T1'}, open_orders=snapshot)
    assert n == 1 and c.placed, (n, c.placed)
    assert ('cancel_orders', ['stale']) in c.calls, c.calls
    assert c.calls[0] == ('cancel_orders', ['stale']), c.calls
    assert c.placed[0]['price'] == 0.06
    print("reconcile dict orders + snapshot      : OK")


def test_reconcile_blocks_when_cancel_target_has_no_order_id():
    class MissingId(FakeClient):
        def cancel_orders(self, *, order_ids):
            raise AssertionError('cannot safely cancel an order without its id')

    client = MissingId(open_orders=[Order('T1', 0.05, id=None, size=10)])
    placed = live.reconcile(
        client, [dict(token='T2', price=0.05, size=5)], live=True,
        managed={'T1', 'T2'})
    assert placed == 0 and client.placed == []


def test_reconcile_blocks_when_cancel_is_not_reflected_in_open_orders():
    class StickyCancel(FakeClient):
        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel_orders', list(order_ids)))
            return {'canceled': tuple(order_ids), 'not_canceled': {}}

    client = StickyCancel(open_orders=[Order('T1', 0.05, id='stale', size=5)])
    placed = live.reconcile(
        client, [dict(token='T1', price=0.06, size=5)], live=True,
        managed={'T1'})
    assert placed == 0 and client.placed == [], (placed, client.placed)
    assert ('cancel_orders', ['stale']) in client.calls, client.calls
    print("reconcile cancel convergence check   : OK")


def test_fill_detection():
    class T:
        status = 'CONFIRMED'
        def __init__(self, mt, asset):
            self.matched_at = mt
            self.asset_id = asset
            self.id = f'{asset}-{mt}'
            self.condition_id = f'c-{asset}'
            self.side = 'BUY'
            self.price = 0.5
            self.size = 1.0
            self.condition_id = f'c-{asset}'
            self.side = 'BUY'
            self.price = 0.5
            self.size = 1.0
    class C(FakeClient):
        def list_account_trades(self): return pag(T(100, 'A'), T(200, 'B'), T(50, 'C'))
    st = {'last_trade_ts': 60}
    got = live.detect_new_fills(C(), st)
    assert [t.asset_id for t in got] == ['A', 'B'], got
    assert st['last_trade_ts'] == 200, st
    print("new-fill detection + cursor    : OK")


def test_fill_detection_attributes_a_maker_trade_to_our_own_slice():
    wallet = '0x' + 'c' * 40

    class C(FakeClient):
        def __init__(self):
            super().__init__()
            self.wallet = wallet

        def list_account_trades(self):
            return pag(dict(
                id='maker-trade', condition_id='0xc', asset_id='T1',
                outcome='No', trader_side='MAKER', side='SELL',
                price='0.80', size='20', status='CONFIRMED',
                matched_at=200, transaction_hash='0xtx',
                maker_orders=[
                    dict(order_id='other', asset_id='T1', outcome='No',
                         maker_address='0x' + 'd' * 40,
                         owner='0x' + 'd' * 40, side='BUY', price='0.79',
                         matched_amount='15', fee_rate_bps='0'),
                    dict(order_id='ours', asset_id='T1', outcome='No',
                         maker_address=wallet, owner=wallet, side='BUY',
                         price='0.82', matched_amount='5',
                         fee_rate_bps='0'),
                ]))

    st = {'last_trade_ts': 0, 'seen_trade_keys': []}
    got = live.detect_new_fills(C(), st)

    assert len(got) == 1
    assert got[0]['side'] == 'BUY'
    assert got[0]['size'] == 5.0
    assert got[0]['price'] == 0.82
    assert got[0]['maker_order_ids'] == ['ours']
    assert st['last_trade_ts'] == 200


def test_fill_detection_uses_our_maker_slice_on_a_different_outcome():
    wallet = '0x' + 'c' * 40

    class C(FakeClient):
        def __init__(self):
            super().__init__()
            self.wallet = wallet

        def list_account_trades(self):
            return pag(dict(
                id='maker-mint', condition_id='0xc', asset_id='YES',
                outcome='Yes', trader_side='MAKER', side='BUY',
                price='0.50', size='20', status='CONFIRMED',
                matched_at=210, transaction_hash='0xtx',
                maker_orders=[
                    dict(order_id='ours', asset_id='NO', outcome='No',
                         maker_address=wallet, owner=wallet, side='BUY',
                         price='0.49', matched_amount='5',
                         fee_rate_bps='0'),
                ]))

    st = {'last_trade_ts': 0, 'seen_trade_keys': []}
    got = live.detect_new_fills(C(), st)

    assert len(got) == 1
    assert got[0]['asset_id'] == 'NO'
    assert got[0]['outcome'] == 'No'
    assert got[0]['side'] == 'BUY'
    assert got[0]['size'] == 5.0


def test_fill_scope_uses_our_maker_slice_not_the_taker_token():
    wallet = '0x' + 'c' * 40

    class C(FakeClient):
        def __init__(self):
            super().__init__()
            self.wallet = wallet

        def list_account_trades(self):
            return pag(dict(
                id='maker-mint-scoped', condition_id='0xc', asset_id='YES',
                outcome='Yes', trader_side='MAKER', side='BUY',
                price='0.50', size='20', status='CONFIRMED',
                matched_at=220, transaction_hash='0xtx',
                maker_orders=[
                    dict(order_id='ours', asset_id='NO', outcome='No',
                         maker_address=wallet, owner=wallet, side='BUY',
                         price='0.49', matched_amount='5',
                         fee_rate_bps='0'),
                ]))

    st = {'last_trade_ts': 0, 'seen_trade_keys': []}
    got = live.detect_new_fills(C(), st, managed_tokens={'NO'})

    assert len(got) == 1
    assert got[0]['asset_id'] == 'NO'


def test_fill_detection_uses_timestamp_filter_when_supported():
    class T:
        status = 'CONFIRMED'
        def __init__(self, mt, asset):
            self.matched_at = mt
            self.asset_id = asset
            self.id = f'{asset}-{mt}'
            self.condition_id = f'c-{asset}'
            self.side = 'BUY'
            self.price = 0.5
            self.size = 1.0

    class C(FakeClient):
        def __init__(self):
            super().__init__()
            self.after = None

        def list_account_trades(self, after=None):
            self.after = after
            return pag(T(101, 'A'), T(102, 'B'))

    client = C()
    st = {'last_trade_ts': 100}
    got = live.detect_new_fills(client, st)
    assert client.after == '99', client.after
    assert [t.asset_id for t in got] == ['A', 'B'], got


def test_fill_detection_does_not_drop_same_second_boundary():
    class T:
        status = 'CONFIRMED'
        def __init__(self, mt, asset, ident):
            self.matched_at = mt
            self.asset_id = asset
            self.id = ident
            self.condition_id = f'c-{asset}'
            self.side = 'BUY'
            self.price = 0.5
            self.size = 1.0

    class C(FakeClient):
        def list_account_trades(self):
            return pag(T(100, 'A', 'a'), T(100, 'B', 'b'))

    st = {'last_trade_ts': 100,
          'seen_trade_keys': [['id', 'a']]}
    got = live.detect_new_fills(C(), st)
    assert [t.asset_id for t in got] == ['B'], got
    live.commit_fill_cursor(st)
    assert st['last_trade_ts'] == 100, st
    assert live.detect_new_fills(C(), st) == [], st
    print("new-fill detection: same-second boundary : OK")


def test_trade_baseline_does_not_book_boundary_history():
    import tempfile
    import live_ledger as ll

    class C:
        def __init__(self, rows):
            self.rows = rows

        def list_account_trades(self):
            return pag(*self.rows)

    old = dict(id='old', asset_id='T1', condition_id='0xc', side='BUY',
               price='0.8', size='5', matched_at=1000,
               status='CONFIRMED')
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        st = {}
        live.baseline_trade_cursor(C([old]), ledger, st)
        assert st['last_trade_ts'] == 1000
        assert ['id', 'old'] in st['seen_trade_keys']
        assert live.detect_new_fills(C([old]), st, managed_tokens={'T1'}) == []

        fresh = dict(old, id='fresh')
        got = live.detect_new_fills(C([old, fresh]), st,
                                    managed_tokens={'T1'})
        assert [t['id'] for t in got] == ['fresh'], got

        restarted = {'last_trade_ts': 1000}
        ledger.recover_state(restarted)
        assert ['id', 'old'] in restarted['seen_trade_keys'], restarted


def test_trade_baseline_does_not_skip_older_pending_trade():
    import tempfile
    import live_ledger as ll

    class C:
        def __init__(self, rows):
            self.rows = rows

        def list_account_trades(self):
            return pag(*self.rows)

    older_pending = dict(
        id='pending', asset_id='T1', condition_id='0xc', side='BUY',
        price='0.8', size='5', matched_at=900, status='MATCHED')
    old_confirmed = dict(
        id='old', asset_id='T1', condition_id='0xc', side='BUY',
        price='0.8', size='5', matched_at=1000, status='CONFIRMED')
    newer_confirmed = dict(
        id='newer', asset_id='T1', condition_id='0xc', side='BUY',
        price='0.8', size='5', matched_at=1100, status='CONFIRMED')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        st = {}
        live.baseline_trade_cursor(
            C([older_pending, old_confirmed, newer_confirmed]), ledger, st)
        assert st['last_trade_ts'] == 900
        assert ['id', 'old'] in st['seen_trade_keys']
        assert ['id', 'newer'] in st['seen_trade_keys']
        assert ['id', 'pending'] not in st['seen_trade_keys']

        fills, pending = live.detect_new_fills(
            C([older_pending, old_confirmed, newer_confirmed]), st,
            return_pending=True, managed_tokens={'T1'})
        assert fills == []
        assert [row['id'] for row in pending] == ['pending']

        confirmed = dict(older_pending, status='CONFIRMED')
        fills, pending = live.detect_new_fills(
            C([confirmed, old_confirmed, newer_confirmed]), st,
            return_pending=True, managed_tokens={'T1'})
        assert [row['id'] for row in fills] == ['pending']
        assert pending == []

        restarted = {}
        ledger.recover_state(restarted)
        assert ['id', 'old'] in restarted['seen_trade_keys'], restarted
        assert ['id', 'newer'] in restarted['seen_trade_keys'], restarted


def test_trade_baseline_fails_closed_on_unknown_status():
    import tempfile
    import live_ledger as ll

    class C:
        def list_account_trades(self):
            return pag(dict(id='bad', asset_id='T1', condition_id='0xc',
                            side='BUY', price='0.8', size='5',
                            matched_at=1000, status='MYSTERY'))

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        st = {}
        try:
            live.baseline_trade_cursor(C(), ledger, st)
        except ValueError as exc:
            assert 'status' in str(exc).lower(), exc
        else:
            raise AssertionError('unknown baseline status was accepted')
        assert not ledger.events('trade_baseline')
        assert st == {}, st


def test_fill_detection_fails_closed_on_listing_error():
    class C(FakeClient):
        def list_account_trades(self):
            raise RuntimeError('network')

    st = {'last_trade_ts': 0}
    try:
        live.detect_new_fills(C(), st)
    except RuntimeError:
        pass
    else:
        raise AssertionError('fill-listing failure was treated as no fills')
    assert st.get('last_trade_ts', 0) == 0, st
    print("fill listing failure is fail-closed     : OK")


def test_future_trade_cursor_is_rebased_instead_of_skipping_fills():
    now = int(live.time.time())
    trade = dict(id='future-recovery', asset_id='T1', condition_id='0xc',
                 side='BUY', price='0.4', size='5', status='CONFIRMED',
                 matched_at=now - 10)

    class C(FakeClient):
        def list_account_trades(self):
            return pag(trade)

    st = {'last_trade_ts': now + 3600}
    fills = live.detect_new_fills(C(), st)

    assert [row['id'] for row in fills] == ['future-recovery'], fills
    assert st['last_trade_ts'] == now - 10, st


def test_naive_datetime_is_interpreted_as_utc_not_host_local_time():
    import datetime as dt
    naive = dt.datetime(2026, 10, 29, 2, 3, 4)
    aware = naive.replace(tzinfo=dt.timezone.utc)

    assert live._ts(naive) == int(aware.timestamp())
    assert live._ts('2026-10-29T02:03:04') == int(aware.timestamp())


def test_fill_detection_ignores_pending_and_failed_trades():
    class T:
        def __init__(self, mt, asset, ident, status):
            self.matched_at = mt
            self.asset_id = asset
            self.id = ident
            self.status = status
            self.condition_id = f'c-{asset}'
            self.side = 'BUY'
            self.price = 0.5
            self.size = 1.0

    class C(FakeClient):
        def list_account_trades(self):
            return pag(T(100, 'A', 'a', 'CONFIRMED'),
                       T(200, 'B', 'b', 'MATCHED'),
                       T(300, 'C', 'c', 'FAILED'))

    st = {'last_trade_ts': 60}
    got = live.detect_new_fills(C(), st)
    assert [t.asset_id for t in got] == ['A'], got
    # Do not advance past the still-pending B.  FAILED is terminal, but it
    # must never be booked as a fill.
    assert st['last_trade_ts'] == 200, st

    class C2(C):
        def list_account_trades(self):
            return pag(T(100, 'A', 'a', 'CONFIRMED'),
                       T(200, 'B', 'b', 'CONFIRMED'),
                       T(300, 'C', 'c', 'FAILED'))

    got = live.detect_new_fills(C2(), st)
    assert [t.asset_id for t in got] == ['B'], got
    assert st['last_trade_ts'] == 300, st
    print("fill detection: pending/failed statuses: OK")


def test_failed_maker_trade_without_maker_orders_is_terminal():
    class C(FakeClient):
        def list_account_trades(self):
            return pag(dict(
                id='failed-maker', condition_id='0xc', asset_id='T1',
                trader_side='MAKER', side='SELL', price='0.80', size='20',
                status='FAILED', matched_at=100, maker_orders=[]))

    st = {'last_trade_ts': 0, 'seen_trade_keys': []}
    fills, pending, failed = live.detect_new_fills(
        C(), st, return_pending=True, return_failed=True)

    assert fills == []
    assert pending == []
    assert [trade['id'] for trade in failed] == ['failed-maker']
    assert st['last_trade_ts'] == 100


def test_fill_detection_keeps_older_pending_behind_newer_confirmed():
    class T:
        def __init__(self, mt, asset, ident, status):
            self.matched_at = mt
            self.asset_id = asset
            self.id = ident
            self.status = status
            self.condition_id = f'c-{asset}'
            self.side = 'BUY'
            self.price = 0.5
            self.size = 1.0

    class C(FakeClient):
        def list_account_trades(self):
            return pag(T(200, 'B', 'b', 'CONFIRMED'),
                       T(100, 'A', 'a', 'MINED'))

    st = {'last_trade_ts': 0}
    got = live.detect_new_fills(C(), st)
    assert [t.asset_id for t in got] == ['B'], got
    # A is older but still non-terminal.  Advancing to 200 would permanently
    # lose it if it later confirms, so the cursor must stop at A.
    assert st['last_trade_ts'] == 100, st

    class C2(C):
        def list_account_trades(self):
            return pag(T(200, 'B', 'b', 'CONFIRMED'),
                       T(100, 'A', 'a', 'CONFIRMED'))

    got = live.detect_new_fills(C2(), st)
    assert [t.asset_id for t in got] == ['A'], got
    assert st['last_trade_ts'] == 200, st
    print("fill detection: out-of-order pending  : OK")


def test_fill_detection_unknown_status_fails_closed():
    class T:
        matched_at = 100
        asset_id = 'A'
        condition_id = '0xc'
        side = 'BUY'
        price = 0.5
        size = 1.0
        id = 'a'
        status = 'SOMETHING_NEW'

    class C(FakeClient):
        def list_account_trades(self):
            return pag(T())

    st = {'last_trade_ts': 0}
    try:
        live.detect_new_fills(C(), st)
    except ValueError:
        pass
    else:
        raise AssertionError('unknown trade status was treated as a fill')
    assert st.get('last_trade_ts', 0) == 0, st
    print("fill detection: unknown status fail-closed: OK")


def test_pending_fill_cancels_opposite_without_booking():
    import shadow
    cond = '0xcondA'
    ctx = ({}, {cond: ('TY', 'TN'), '_end': {}}, {cond: 1000.0},
           {cond: 0.01}, {cond: 0.32})
    orig_ctx, orig_state = live.load_ctx, shadow.load_state
    live.load_ctx = lambda: ctx
    shadow.load_state = lambda: dict(positions={})

    class T:
        matched_at = 1000
        asset_id = 'TY'
        condition_id = cond
        side = 'BUY'
        price = 0.5
        size = 5.0
        id = 'a'
        status = 'MATCHED'

    class C(FakeClient):
        wallet = '0xW'
        def __init__(self):
            super().__init__(open_orders=[Order('TN', 0.5, id='opp')])
        def list_account_trades(self):
            return pag(T())
        def list_positions(self, **kw):
            return pag()
        def cancel_market_orders(self, **kw):
            self.calls.append(('cancel_market_orders', kw))
            self.open_orders = []
            return {}

    try:
        c = C()
        st = {'last_trade_ts': 0}
        live.run_cycle(c, True, st)
        assert ('cancel_market_orders', {'token_id': 'TN'}) in c.calls, c.calls
        # Protective cancel happens immediately, but the pending trade is not
        # booked and the cursor must stay put until CONFIRMED.
        assert st['last_trade_ts'] == 0, st
        assert not st.get('seen_trade_keys'), st
        print("pending fill: cancel opposite, no booking: OK")
    finally:
        live.load_ctx, shadow.load_state = orig_ctx, orig_state


def test_probe_order_dry_run_never_crosses_and_live_is_disabled(monkeypatch):
    class Book:
        min_order_size = 5

    class Client:
        def __init__(self):
            self.placed = []
            self.cancelled = []
            self.open = False

        def get_order_book(self, **_kw):
            return Book()

        def place_limit_order(self, **kw):
            self.placed.append(kw)
            self.open = True
            return type('Accepted', (), {'ok': True, 'order_id': 'probe1'})()

        def list_open_orders(self):
            return [dict(id='probe1')] if self.open else []

        def cancel_order(self, *, order_id):
            self.cancelled.append(order_id)
            self.open = False
            return dict(canceled=[order_id])

    low = ({'c': dict(yes_bid=0.01, yes_ask=0.02)},
           {'c': ('Y', 'N')}, {}, {'c': 0.01}, {})
    monkeypatch.setattr(live, 'load_ctx', lambda: low)
    client = Client()
    assert live.cmd_probe_order(client, False) is False
    assert client.placed == []

    good = ({'c': dict(yes_bid=0.10, yes_ask=0.12)},
            {'c': ('Y', 'N')}, {}, {'c': 0.01}, {})
    monkeypatch.setattr(live, 'load_ctx', lambda: good)
    client = Client()
    assert live.cmd_probe_order(client, False) is True
    assert client.placed == [] and client.cancelled == []
    assert live.cmd_probe_order(client, True) is False
    assert client.placed == []


def test_funder():
    """_funder must prefer the authenticated wallet over the raw signer EOA."""
    class C1: wallet = '0xWALLET'; signer = '0xSIGNER'
    class C2: signer = '0xSIGNER'
    prev = os.environ.pop('POLY_FUNDER', None)
    try:
        assert live._funder(C1()) == '0xWALLET'
        assert live._funder(C2()) == '0xSIGNER'
        os.environ['POLY_FUNDER'] = '0xFUND'
        assert live._funder(C1()) == '0xFUND'
    finally:
        os.environ.pop('POLY_FUNDER', None)
        if prev is not None:
            os.environ['POLY_FUNDER'] = prev
    print("funder resolution (wallet>signer): OK")


def test_preflight():
    """cmd_preflight returns a GO/NO-GO bool without placing anything."""
    import ctf
    orig = ctf.weather_approvals
    orig_balance = ctf.erc20_balance

    class Good: is_fully_approved = True; missing = None
    class Bad: is_fully_approved = False; missing = type('M', (), {'erc20': (), 'erc1155': ()})()

    class C:
        signer = '0xS'; wallet = '0xW'; wallet_type = 'DEPOSIT_WALLET'
        def __init__(self, approved=True, bal='5000000'):
            self._ap = approved; self._bal = bal
        def is_gasless_ready(self): return True
        def get_trading_approvals_state(self): return Good() if self._ap else Bad()
        def get_balance_allowance(self, *, asset_type, token_id=None):
            return type('B', (), {'balance': self._bal})()
        def list_open_orders(self): return pag()
        def list_positions(self, **kw): return pag()

    try:
        ctf.weather_approvals = lambda w: {'pUSD -> neg-risk exchange v2': True,
                                           'CTF -> neg-risk adapter': True}
        ctf.erc20_balance = lambda token, wallet: 5_000_000_000
        assert live.cmd_preflight(C()) is True
        assert live.cmd_preflight(C(bal='0')) is False           # no pUSD
        # on-chain approvals missing -> NOT READY even if the SDK says otherwise
        ctf.weather_approvals = lambda w: {'pUSD -> neg-risk exchange v2': False}
        assert live.cmd_preflight(C()) is False
    finally:
        ctf.weather_approvals = orig
        ctf.erc20_balance = orig_balance
    print("preflight GO/NO-GO logic       : OK")


def test_run_cycle():
    """Integration: run_cycle detects fills BEFORE quoting, cancels the opposite
    leg, and places post-only quotes.  Merge/redeem must fail closed when the
    open-order view is empty and no durable ledger can prove cancellation."""
    import shadow
    cond = '0xcondA'
    ctx = ({cond: dict(slug='x', tick=0.01, yes_bid=0.30, yes_ask=0.34,
                       no_bid=0.66, no_ask=0.70, yes_bid_sz=100, no_bid_sz=100)},
           {cond: ('TY', 'TN'), '_end': {}},
           {cond: 1000.0}, {cond: 0.01}, {cond: 0.32})
    orig_ctx, orig_state = live.load_ctx, shadow.load_state
    live.load_ctx = lambda: ctx
    shadow.load_state = lambda: dict(positions={})

    class Fill:
        # deliberately wrapped in an SDK-shaped Paginator: a fill that is not
        # unwrapped means the opposite leg is never cancelled.
        matched_at = 1000
        asset_id = 'TY'
        condition_id = cond
        side = 'BUY'
        price = 0.5
        size = 5.0
        id = 'fill-a'
        status = 'CONFIRMED'

    class C(FakeClient):
        wallet = '0xW'          # REDEEMABLE/MERGEABLE listings require a wallet
        def __init__(self, open_orders=None):
            super().__init__(open_orders=(
                [Order('TN', 0.5, id='opp')] if open_orders is None
                else open_orders))
        def list_account_trades(self):
            return pag(Fill())
        def list_positions(self, *, user=None, status=None, page_size=100, **kw):
            if status == 'REDEEMABLE':
                return pag(type('P', (), {'current_value': 1.0,
                                          'condition_id': cond,
                                          'asset_id': 'TN',
                                          'current_size': 1.0,
                                          'avg_price': 0.99})())
            if status == 'REDEEMABLE_LOST':
                return pag()
            if status == 'MERGEABLE':
                return pag(type('P', (), {'condition_id': cond,
                                          'asset_id': 'TY'})())
            return pag(dict(condition_id=cond, asset_id='TY', outcome='Yes',
                            current_size=10, avg_price=0.30),
                       dict(condition_id=cond, asset_id='TN', outcome='No',
                            current_size=10, avg_price=0.66))
        def redeem_positions(self, *, condition_id=None, **kw):
            self.calls.append(('redeem', condition_id))
            return ConfirmedHandle()

    try:
        c = C()
        st = {'last_trade_ts': 0, 'quoted_tokens': ['TY', 'TN'],
              'tok_pairs': {'TY': 'TN', 'TN': 'TY'}}
        intents = live.run_cycle(c, True, st, do_merge=True, do_redeem=True)
        assert ('cancel_market_orders', {'token_id': 'TN'}) in c.calls, c.calls
        assert st['last_trade_ts'] == 1000, st
        assert intents and all(i['token'] in ('TY', 'TN') for i in intents), intents
        assert c.placed and all(o['post_only'] and o['side'] == 'BUY' for o in c.placed)
        # No ledger was supplied and the post-fill open-order listing is empty;
        # an empty listing is not proof that pre-merge cancellation succeeded.
        assert not any(k == 'merge' for k, *_ in c.calls), c.calls
        assert not any(k == 'redeem' for k, *_ in c.calls), c.calls
        # quoted tokens are remembered so a later cycle still manages them
        assert set(st['quoted_tokens']) == {'TY', 'TN'}, st
        print("run_cycle live (fills->cancel->quote, merge/redeem fail closed): OK")
        # a market that DROPS OUT of the universe must still be managed: a stale
        # order on its token has to be cancelled, not orphaned.
        live.load_ctx = lambda: ({}, {}, {}, {}, {})      # empty universe
        c3 = C(open_orders=[Order('TY', 0.31)])
        live.run_cycle(c3, True, st)
        cancelled = [k for k, *_ in c3.calls if k == 'cancel_orders']
        assert cancelled, f"stale order on dropped-out token not cancelled: {c3.calls}"
        print("run_cycle keeps managing tokens that left the universe : OK")
        # dry-run path must not touch the account
        c2 = C()
        live.run_cycle(c2, False, {'last_trade_ts': 0})
        assert c2.calls == [] and c2.placed == [], (c2.calls, c2.placed)
        print("run_cycle dry-run (no account calls)              : OK")
    finally:
        live.load_ctx, shadow.load_state = orig_ctx, orig_state


def test_state_persistence():
    """Live state: atomic write (no torn reads / leftover tmp) and a corrupt
    file must be QUARANTINED (loudly), not silently replaced by an empty dict."""
    import glob, json, tempfile
    d = tempfile.mkdtemp()
    keep, live.STATE_PATH = live.STATE_PATH, os.path.join(d, 'live_state.json')
    try:
        live.save_state({'last_trade_ts': 5, 'quoted_tokens': ['a'],
                         'tok_pairs': {'a': 'b'}})
        assert json.load(open(live.STATE_PATH))['last_trade_ts'] == 5
        live.save_state({'last_trade_ts': 5,
                         '_mid_hist': {'c1': [[100, 0.91], [200, 0.92]]}})
        assert live.load_state()['_mid_hist'] == {
            'c1': [[100, 0.91], [200, 0.92]]}
        assert not glob.glob(live.STATE_PATH + '.*.tmp'), "leftover tmp file"
        open(live.STATE_PATH, 'w').write('{ truncated')
        assert live.load_state() == {'last_trade_ts': 0}
        assert glob.glob(live.STATE_PATH + '.corrupt-*'), "corrupt copy kept"
        for name in glob.glob(live.STATE_PATH + '.corrupt-*'):
            os.remove(name)
        open(live.STATE_PATH, 'w').write(
            '{"last_trade_ts":5,"last_trade_ts":6}')
        assert live.load_state() == {'last_trade_ts': 0}
        assert glob.glob(live.STATE_PATH + '.corrupt-*'), "duplicate-key state kept"
        print("live state atomic + quarantine  : OK")
    finally:
        live.STATE_PATH = keep


def test_state_structure_fails_closed():
    """A parseable state with wrong field types must not become empty inventory."""
    import glob, json, tempfile
    d = tempfile.mkdtemp()
    keep, live.STATE_PATH = live.STATE_PATH, os.path.join(d, 'live_state.json')
    try:
        live.save_state({'last_trade_ts': 0,
                         'quote_meta': {'T|0.5': {'size': 'not-a-number'}}})
        try:
            live.load_state(strict=True)
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('structurally invalid live state was accepted')
        assert os.path.exists(live.STATE_PATH)
        assert live.load_state(strict=False) == {'last_trade_ts': 0}
        assert glob.glob(live.STATE_PATH + '.corrupt-*')
        for name in glob.glob(live.STATE_PATH + '.corrupt-*'):
            os.remove(name)
        try:
            live.save_state({'last_trade_ts': 0,
                             '_mid_hist': {'c1': [[100, 1.2]]}})
        except ValueError:
            pass
        else:
            raise AssertionError('invalid live mid history was persisted')
        with open(live.STATE_PATH, 'w') as fh:
            json.dump({'last_trade_ts': 0, '_mid_hist': {'c1': [[100, 1.2]]}},
                      fh)
        try:
            live.load_state(strict=True)
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('invalid live mid history was accepted')
        assert os.path.exists(live.STATE_PATH)
        assert live.load_state(strict=False) == {'last_trade_ts': 0}
        assert glob.glob(live.STATE_PATH + '.corrupt-*')
        print("live state structure: fail closed + quarantine : OK")
    finally:
        live.STATE_PATH = keep


def test_state_validation_rejects_malformed_ambiguity_guards():
    live._validate_live_state({'_ambiguous_order_guards': {'T1': []}})
    live._validate_live_state({'_ambiguous_order_guards': {'T1': ['o1']}})

    malformed = (
        [],
        {'T1': 'o1'},
        {'': ['o1']},
        {'T1': [None]},
        {'T1': [object()]},
    )
    for guards in malformed:
        try:
            live._validate_live_state({'_ambiguous_order_guards': guards})
        except ValueError as exc:
            assert '_ambiguous_order_guards' in str(exc), exc
        else:
            raise AssertionError(
                f'malformed ambiguity guard state was accepted: {guards!r}')


def test_cancel_opposite_fallbacks():
    """A fill on a market that LEFT the universe must still be protected.

    Token map first; else fall back to the trade's condition_id against the
    live open-order book; else report -1 (unprotected) rather than pretending.
    """
    tok = {'0xcondA': ('T_A_yes', 'T_A_no')}

    # 1) explicit persisted pair map wins (universe may be empty)
    c = FakeClient(open_orders=[Order('X_no', 0.4, id='x1')])
    assert live.cancel_opposite(c, {}, {'asset_id': 'X_yes'}, {'X_yes': 'X_no'}) == 1
    assert ('cancel_market_orders', {'token_id': 'X_no'}) in c.calls, c.calls
    print("cancel via persisted pair map : OK")

    # 2) unknown token, but the trade carries condition_id -> condition sweep
    c2 = FakeClient(open_orders=[Order('OTHER', 0.5, id='o9')])
    Order.__init__(c2.open_orders[0], 'OTHER', 0.5, 'o9')
    c2.open_orders[0].condition_id = '0xC9'
    n = live.cancel_opposite(c2, tok, {'asset_id': 'Z_yes', 'condition_id': '0xC9'})
    assert n == 1 and ('cancel_orders', ['o9']) in c2.calls, c2.calls
    print("cancel via condition fallback: OK")

    # 2a) a response saying "canceled" is not proof the order left the book.
    class StickyCancel(FakeClient):
        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel_orders', list(order_ids)))
            return {'canceled': tuple(order_ids), 'not_canceled': {}}

    c2b = StickyCancel(open_orders=[Order('OTHER', 0.5, id='o9')])
    c2b.open_orders[0].condition_id = '0xC9'
    assert live.cancel_opposite(
        c2b, tok, {'asset_id': 'Z_yes', 'condition_id': '0xC9'}) == -1
    print("condition fallback verifies book: OK")

    # 2b) unknown token, condition known but no open orders -> unproven
    c3 = FakeClient()
    assert live.cancel_opposite(c3, tok, {'asset_id': 'Z_yes', 'condition_id': '0xC9'}) == -1
    print("unknown pair, no resting orders: OK")

    # 3) listing failure must report UNPROTECTED (-1), not success
    class Bad(FakeClient):
        def list_open_orders(self, **kw): raise RuntimeError('net')
    assert live.cancel_opposite(Bad(), tok, {'asset_id': 'Z_yes', 'condition_id': '0xC9'}) == -1
    print("listing failure -> unprotected : OK")

    # 4) universe map still used when pmap is empty
    c4 = FakeClient(open_orders=[Order('T_A_yes', 0.4, id='a1')])
    assert live.cancel_opposite(c4, tok, {'asset_id': 'T_A_no'}) == 1
    assert ('cancel_market_orders', {'token_id': 'T_A_yes'}) in c4.calls, c4.calls
    print("cancel via universe map       : OK")

    # 5) unknown token and no condition id: cannot prove the opposite leg is
    # protected, so this must fail closed rather than pretend there is nothing
    # to cancel.
    c5 = FakeClient()
    assert live.cancel_opposite(c5, {}, {'asset_id': 'UNKNOWN'}) == -1
    print("unidentifiable fill -> unprotected : OK")


def test_cancel_failure_detection():
    """Not_canceled must be treated as failure (§36 must not believe a lie)."""
    n, fails = live.cancel_result({'canceled': ('a',), 'not_canceled': {'b': 'not found'}})
    assert n == 1 and list(fails) == ['b'], (n, fails)
    assert live.cancel_result(None)[0] == 0
    assert live.cancel_result(None)[1], "None response must be unknown/failure"
    assert live.cancel_result('not-a-response')[1], "unrecognized response must fail"
    assert live.cancel_result({'canceled': ('a',),
                               'not_canceled': ['b']})[1], \
        'malformed not_canceled must fail'
    assert live.cancel_result(type('R', (), {'canceled': ('a',), 'not_canceled': {}})()) == (1, {})
    n, fails = live.cancel_result({'canceled': ('other',), 'not_canceled': {}},
                                  expected=['a'])
    assert n == 1 and 'a' in fails, (n, fails)

    tok = {'0xcondA': ('T_A_yes', 'T_A_no')}
    c = FakeClient(open_orders=[Order('T_A_no', 0.4, id='ord1')])
    c.cancel_response = {'canceled': (), 'not_canceled': {'ord1': 'ERROR'}}
    assert live.cancel_opposite(c, tok, {'asset_id': 'T_A_yes'}) == -1, "must report failure"
    c2 = FakeClient(open_orders=[Order('T_A_no', 0.4, id='ord1')])
    c2.cancel_response = {'canceled': ('ord1',), 'not_canceled': {}}
    assert live.cancel_opposite(c2, tok, {'asset_id': 'T_A_yes'}) == 1
    c3 = FakeClient(open_orders=[Order('T_A_no', 0.4, id='ord1')])
    c3.cancel_response = None
    assert live.cancel_opposite(c3, tok, {'asset_id': 'T_A_yes'}) == -1, \
        'missing cancel response must be unprotected'
    print("not_canceled == failure         : OK")


def test_reconcile_rejects():
    """A post-only/balance rejection must not be counted as placed."""
    c = FakeClient()
    intents = [dict(token='T1', price=0.05, size=5), dict(token='T2', price=0.07, size=5)]
    c.reject_next = 'not_enough_balance'
    assert live.reconcile(c, intents, live=True) == 1, c.placed
    assert len(c.placed) == 1 and c.placed[0]['asset_id'] == 'T2', c.placed
    print("rejected order not counted      : OK")


def test_fill_cursor_protection():
    """§36 hardening: the fill cursor may only advance once the protective
    cancel succeeded, otherwise a transient cancel failure would permanently
    drop the "cancel the opposite leg" action."""
    import shadow
    cond = '0xcondA'
    ctx = ({}, {cond: ('TY', 'TN'), '_end': {}}, {cond: 1000.0}, {cond: 0.01},
           {cond: 0.32})
    orig_ctx, orig_state = live.load_ctx, shadow.load_state
    live.load_ctx = lambda: ctx
    shadow.load_state = lambda: dict(positions={})

    class T:
        matched_at = 1000
        asset_id = 'TY'
        condition_id = cond
        side = 'BUY'
        price = 0.5
        size = 5.0
        id = 'fill-a'
        status = 'CONFIRMED'

    class C(FakeClient):
        wallet = '0xW'
        fail = True
        def __init__(self):
            super().__init__(open_orders=[Order('TN', 0.5, id='opp')])
        def list_account_trades(self):
            return pag(T())
        def list_positions(self, **kw):
            return pag()
        def cancel_market_orders(self, **kw):
            if self.fail:
                raise RuntimeError('network')
            self.calls.append(('cancel_market_orders', kw))
            self.open_orders = []
            return {}

    try:
        st = {'last_trade_ts': 0}
        live.run_cycle(C(), True, st)
        assert st.get('last_trade_ts', 0) == 0, st      # NOT advanced
        assert '_pending_ts' not in st, st
        c2 = C(); c2.fail = False
        live.run_cycle(c2, True, st)
        assert st['last_trade_ts'] == 1000, st          # advanced after success
        assert ('cancel_market_orders', {'token_id': 'TN'}) in c2.calls, c2.calls
        print("fill cursor only after cancel ok: OK")
    finally:
        live.load_ctx, shadow.load_state = orig_ctx, orig_state


def test_price_snapping():
    """Off-grid book prices must be floored onto the market tick before an
    order is sent; otherwise the exchange rejects the post-only order."""
    assert live.snap_price(0.037, 0.01) == 0.03
    assert live.snap_price(0.952, 0.01) == 0.95
    assert abs(live.snap_price(0.28, 0.001) - 0.28) < 1e-9
    quotes = [(0, 'c', dict(token='y', price=0.037, size=5),
               dict(token='n', price=0.952, size=5))]
    ints = live.intents_from(quotes, {'c': 0.01})
    assert [i['price'] for i in ints] == [0.03, 0.95], ints
    print("price snapping: off-grid BUY floored   : OK")


def test_intents_from_expands_ladder_without_duplicates():
    """Live ladder orders must match shadow.py's price_ladder semantics."""
    quotes = [(0, 'c', None, dict(token='n', price=0.901, size=10))]
    ints = live.intents_from(quotes, {'c': 0.001}, ladder=3)
    assert [i['price'] for i in ints] == [0.901, 0.900, 0.899, 0.898], ints
    assert all(i['size'] == 10 for i in ints), ints

    floor = [(0, 'd', None, dict(token='n2', price=0.002, size=5))]
    ints2 = live.intents_from(floor, {'d': 0.001}, ladder=3)
    assert [i['price'] for i in ints2] == [0.002, 0.001], ints2
    print("live ladder expands and floors prices   : OK")


def test_intents_from_reserves_base_quotes_before_ladder():
    """Ladder extras must not crowd out base quotes or exceed the budget."""
    quotes = [(2, 'a', None, dict(token='n1', price=0.90, size=10)),
              (1, 'b', None, dict(token='n2', price=0.80, size=10))]
    ints = live.intents_from(quotes, {'a': 0.01, 'b': 0.01},
                             ladder=1, budget=25.91)
    assert [(i['token'], i['price']) for i in ints] == [
        ('n1', 0.90), ('n2', 0.80), ('n1', 0.89)], ints
    assert sum(i['price'] * i['size'] for i in ints) <= 25.91
    print("live ladder reserves base quotes first  : OK")


def test_intents_respect_min_leg_ladder_floor():
    orig = live.CFG.get('min_leg_price')
    live.CFG['min_leg_price'] = 0.80
    try:
        quotes = [(0, 'c', None, dict(token='n', price=0.80, size=10))]
        ints = live.intents_from(quotes, {'c': 0.01}, ladder=3)
        assert [i['price'] for i in ints] == [0.80], ints
        cheap = [(0, 'd', None, dict(token='n2', price=0.10, size=5))]
        ints2 = live.intents_from(cheap, {'d': 0.01}, ladder=3)
        assert [i['price'] for i in ints2] == [0.10, 0.09, 0.08, 0.07], ints2
    finally:
        if orig is None:
            live.CFG.pop('min_leg_price', None)
        else:
            live.CFG['min_leg_price'] = orig
    print("live ladder respects min-leg floor     : OK")


def test_ladder_config_plumbing():
    """--ladder must reach both live.CFG and shadow.CFG."""
    import types, shadow
    orig_live, orig_shadow = dict(live.CFG), dict(shadow.CFG)
    orig_highest = live.HIGHEST_ONLY
    try:
        live.apply_config(types.SimpleNamespace(ladder=2))
        assert live.CFG['ladder'] == 2, live.CFG
        assert shadow.CFG['ladder'] == 2, shadow.CFG
    finally:
        live.CFG.clear(); live.CFG.update(orig_live)
        shadow.CFG.clear(); shadow.CFG.update(orig_shadow)
        live.HIGHEST_ONLY = orig_highest
    print("config plumbing: ladder reaches both   : OK")


def test_book_keep_config_plumbing():
    """Live book freshness must be configurable and match the 300s replay."""
    import types, shadow
    orig_live = dict(live.CFG)
    orig_shadow = dict(shadow.CFG)
    try:
        live.apply_config(types.SimpleNamespace(book_keep=300))
        assert live.CFG['book_keep'] == 300, live.CFG
    finally:
        live.CFG.clear(); live.CFG.update(orig_live)
        shadow.CFG.clear(); shadow.CFG.update(orig_shadow)
    print("config plumbing: book_keep reaches live : OK")


def test_config_plumbing():
    """The live desk must be able to run the paper-proven profile.  Quote
    generation lives in shadow.make_quotes (which reads shadow.CFG), so an
    override that only touched live.CFG would silently run the losing default
    (all-temperature, $2k, size 20)."""
    import types, shadow
    orig_live = dict(live.CFG)
    orig_shadow = dict(shadow.CFG)
    orig_highest = live.HIGHEST_ONLY
    try:
        a = types.SimpleNamespace(max_exposure=8000.0, size=5.0, max_spread=None,
                                  min_edge=None, fav_improve_frac=None,
                                  highest_only=True, pair_complete_at_cap=True,
                                  premium_size=100.0, premium_size_min=0.90)
        live.apply_config(a)
        assert shadow.CFG['max_exposure'] == 8000.0 and shadow.CFG['size'] == 5.0, shadow.CFG
        assert shadow.CFG['pair_complete_at_cap'] is True, shadow.CFG
        assert live.CFG['pair_complete_at_cap'] is True, live.CFG
        assert shadow.CFG['premium_size'] == 100.0, shadow.CFG
        assert shadow.CFG['premium_size_min'] == 0.90, shadow.CFG
        assert live.HIGHEST_ONLY is True
        a2 = types.SimpleNamespace(max_exposure=None, size=None, max_spread=0.05,
                                   min_edge=None, fav_improve_frac=0.5,
                                   highest_only=False)
        live.apply_config(a2)
        assert shadow.CFG['max_spread'] == 0.05 and shadow.CFG['fav_improve_frac'] == 0.5
        assert live.HIGHEST_ONLY is False
    finally:
        live.CFG.clear(); live.CFG.update(orig_live)
        shadow.CFG.clear(); shadow.CFG.update(orig_shadow)
        live.HIGHEST_ONLY = orig_highest
    print("config plumbing: overrides reach shadow.CFG : OK")


def test_legacy_cycle_resolves_guards_before_reconcile(monkeypatch):
    calls = []
    state = {'_ambiguous_order_guards': {'T1': ['o1']}}

    monkeypatch.setattr(live, 'load_ctx',
                        lambda: ({}, {}, {}, 0.01, {}))
    monkeypatch.setattr(live, 'detect_new_fills', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'target_quotes', lambda *a, **k: ([], {}))
    monkeypatch.setattr(live, 'intents_from', lambda *a, **k: [])

    def resolve(client, ledger, cycle=None, state=None):
        calls.append(('resolve', ledger, state))
        return True, {}

    monkeypatch.setattr(live, 'resolve_ambiguous_order_guards', resolve)
    monkeypatch.setattr(
        live, 'reconcile',
        lambda *a, **k: calls.append(('reconcile', k.get('state'))) or 0)

    live.run_cycle(None, True, state)

    assert calls == [('resolve', None, state), ('reconcile', state)], calls


def test_legacy_live_merge_precancels_condition_orders(monkeypatch):
    state = {'last_trade_ts': 0}
    calls = []
    monkeypatch.setattr(live, 'load_ctx',
                        lambda: ({}, {}, {}, 0.01, {}))
    monkeypatch.setattr(live, 'detect_new_fills', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'target_quotes', lambda *a, **k: ([], {}))
    monkeypatch.setattr(live, 'intents_from', lambda *a, **k: [])
    monkeypatch.setattr(live, 'resolve_ambiguous_order_guards',
                        lambda *a, **k: (True, {}))
    monkeypatch.setattr(live, 'reconcile', lambda *a, **k: 0)
    monkeypatch.setattr(
        live, 'merge_complete_sets',
        lambda *a, **k: calls.append(k) or 0)

    live.run_cycle(None, True, state, do_merge=True)

    assert calls and calls[0]['cancel_first'] is True, calls


def test_legacy_one_shot_persists_state_when_cycle_raises(monkeypatch):
    state = {'last_trade_ts': 0}
    saved = []

    monkeypatch.setattr(live, 'build_client', lambda *a, **k: object())
    monkeypatch.setattr(live, 'load_state', lambda: state)

    def fail_cycle(*_args, **_kwargs):
        state['_ambiguous_order_guards'] = {'T1': ['o1']}
        raise RuntimeError('cycle failed')

    monkeypatch.setattr(live, 'run_cycle', fail_cycle)
    monkeypatch.setattr(live, 'save_state',
                        lambda value: saved.append(dict(value)))

    try:
        live.main([])
    except RuntimeError as exc:
        assert str(exc) == 'cycle failed'
    else:
        raise AssertionError('legacy one-shot cycle should propagate failure')

    assert saved == [{
        'last_trade_ts': 0,
        '_ambiguous_order_guards': {'T1': ['o1']},
    }], saved


def test_live_guard():
    """OFFLINE: --live --confirm-live must not be able to place real orders
    unless the operator explicitly unlocked the live path.  The systemd unit
    checks ALLOW_LIVE, but a manual invocation bypassed that check entirely."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        marker = os.path.join(td, 'ALLOW_LIVE')
        # no marker, no env -> refused
        assert live.live_unlocked(marker=marker, env={}) is False
        # env override
        assert live.live_unlocked(marker=marker, env={'POLY_ALLOW_LIVE': '1'}) is True
        assert live.live_unlocked(marker=marker, env={'POLY_ALLOW_LIVE': '0'}) is False
        # marker file
        open(marker, 'w').close()
        assert live.live_unlocked(marker=marker, env={}) is True
    print("live guard: marker/env required          : OK")


def test_legacy_live_strategy_refuses_unmatched_execution_path():
    import shadow
    old_guard = live.require_live_unlocked
    old_client = live.build_client
    old_cfg, old_shadow = dict(live.CFG), dict(shadow.CFG)
    old_highest = live.HIGHEST_ONLY
    calls = []
    try:
        live.require_live_unlocked = lambda: None
        live.build_client = lambda *a, **k: calls.append('client')
        try:
            live.main(['--live', '--confirm-live'])
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('legacy single-sleeve live route was accepted')
    finally:
        live.require_live_unlocked = old_guard
        live.build_client = old_client
        live.CFG.clear(); live.CFG.update(old_cfg)
        shadow.CFG.clear(); shadow.CFG.update(old_shadow)
        live.HIGHEST_ONLY = old_highest
    assert calls == []


def test_paginated_account_reads_fail_closed_on_truncation():
    class TruncatedPage:
        items = (dict(id='truncated'),)
        has_more = True
        limit_reached = True

    class TruncatedPaginator:
        def __iter__(self):
            yield TruncatedPage()

    class Client(FakeClient):
        wallet = '0xW'

        def list_account_trades(self):
            return TruncatedPaginator()

        def list_positions(self, **_kw):
            return pag()

        def list_open_orders(self):
            return TruncatedPaginator()

        def get_balance_allowance(self, *, asset_type):
            return dict(balance=1_000_000)

    try:
        live._list_account_trades(Client())
    except ValueError as exc:
        assert 'incomplete' in str(exc).lower(), exc
    else:
        raise AssertionError('truncated account trades were accepted')

    try:
        live.collect_account_snapshot(Client(), record=False)
    except ValueError as exc:
        assert 'incomplete' in str(exc).lower(), exc
    else:
        raise AssertionError('truncated open orders were accepted')

    class HasMoreOnlyPaginator:
        def __iter__(self):
            yield Page((dict(id='truncated'),), has_more=True)

    try:
        live.sdk_items_complete(HasMoreOnlyPaginator())
    except ValueError as exc:
        assert 'incomplete' in str(exc).lower(), exc
    else:
        raise AssertionError('a terminal has_more page was accepted')


def test_detect_new_fills_rejects_missing_status():
    class Trade:
        matched_at = 100
        asset_id = 'A'
        condition_id = 'C'
        side = 'BUY'
        price = 0.4
        size = 5
        id = 'a'

    class Client(FakeClient):
        def list_account_trades(self):
            return pag(Trade())

    try:
        live.detect_new_fills(Client(), {'last_trade_ts': 0})
    except ValueError as exc:
        assert 'status' in str(exc).lower(), exc
    else:
        raise AssertionError('trade without status was treated as confirmed')


def test_live_probe_order_cli_is_disabled_before_client_creation():
    calls = []
    old_guard = live.require_live_unlocked
    old_client = live.build_client
    try:
        live.require_live_unlocked = lambda: None
        live.build_client = lambda *a, **k: calls.append('client')
        try:
            live.main(['--probe-order', '--live', '--confirm-live'])
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('live probe order CLI was accepted')
    finally:
        live.require_live_unlocked = old_guard
        live.build_client = old_client
    assert calls == []


def test_build_client_requires_explicit_funder(monkeypatch):
    monkeypatch.setenv('PRIVATE_KEY', '0x' + 'a' * 64)
    monkeypatch.delenv('POLY_FUNDER', raising=False)
    monkeypatch.delenv('POLYMARKET_DEPOSIT_WALLET', raising=False)
    try:
        live.build_client(True)
    except SystemExit as exc:
        assert 'POLY_FUNDER' in str(exc) or 'DEPOSIT_WALLET' in str(exc)
    else:
        raise AssertionError('live client was built without a funder')



def test_detect_new_fills_does_not_advance_on_malformed_confirmed_trade():
    trade = dict(
        id='bad', asset_id='A1', side='BUY', price=0.4, size=5,
        matched_at=200, status='CONFIRMED')  # no condition_id

    class Client(FakeClient):
        def list_account_trades(self):
            return pag(trade)

    st = {'last_trade_ts': 0, 'seen_trade_keys': []}
    try:
        live.detect_new_fills(Client(), st)
    except ValueError as exc:
        assert 'condition' in str(exc).lower(), exc
    else:
        raise AssertionError('malformed confirmed trade was booked')
    assert st['last_trade_ts'] == 0, st
    assert st['seen_trade_keys'] == [], st


def test_build_client_verifies_sdk_wallet_and_signer(monkeypatch):
    import polymarket
    from eth_account import Account

    funder = '0x' + 'b' * 40
    key = '0x' + 'a' * 64
    signer = Account.from_key(key).address
    monkeypatch.setenv('PRIVATE_KEY', key)
    monkeypatch.setenv('POLY_FUNDER', funder)
    monkeypatch.setattr(live, 'live_environment', lambda: 'production')
    made = []

    class Client:
        def __init__(self, wallet=funder, signer_address=signer):
            self.wallet = wallet
            self.signer = signer_address
            self.closed = False

        def close(self):
            self.closed = True

    def create(_cls, **kwargs):
        client = Client(**made_client_kwargs)
        made.append((client, kwargs))
        return client

    made_client_kwargs = {}
    monkeypatch.setattr(polymarket.SecureClient, 'create', classmethod(create))
    client = live.build_client(True)
    evidence = live.client_identity_evidence(client)
    assert evidence['wallet'] == funder.lower()
    assert evidence['signer'] == signer.lower()
    assert evidence['verified'] is True


def test_build_client_rejects_wallet_mismatch_and_closes(monkeypatch):
    import polymarket
    from eth_account import Account

    funder = '0x' + 'b' * 40
    key = '0x' + 'a' * 64
    expected_signer = Account.from_key(key).address
    monkeypatch.setenv('PRIVATE_KEY', key)
    monkeypatch.setenv('POLY_FUNDER', funder)
    monkeypatch.setattr(live, 'live_environment', lambda: 'production')
    clients = []

    class Client:
        wallet = '0x' + 'c' * 40

        def __init__(self):
            self.signer = expected_signer

        def close(self):
            self.closed = True

    def create(_cls, **_kwargs):
        client = Client()
        client.closed = False
        clients.append(client)
        return client

    monkeypatch.setattr(polymarket.SecureClient, 'create', classmethod(create))
    try:
        live.build_client(True)
    except SystemExit as exc:
        assert 'wallet' in str(exc).lower(), exc
    else:
        raise AssertionError('SDK wallet mismatch was accepted')
    assert clients and clients[0].closed


def test_build_client_rejects_signer_mismatch_and_closes(monkeypatch):
    import polymarket

    funder = '0x' + 'b' * 40
    key = '0x' + 'a' * 64
    monkeypatch.setenv('PRIVATE_KEY', key)
    monkeypatch.setenv('POLY_FUNDER', funder)
    monkeypatch.setattr(live, 'live_environment', lambda: 'production')
    clients = []

    class Client:
        wallet = funder
        signer = '0x' + 'c' * 40

        def close(self):
            self.closed = True

    def create(_cls, **_kwargs):
        client = Client()
        client.closed = False
        clients.append(client)
        return client

    monkeypatch.setattr(polymarket.SecureClient, 'create', classmethod(create))
    try:
        live.build_client(True)
    except SystemExit as exc:
        assert 'signer' in str(exc).lower(), exc
    else:
        raise AssertionError('SDK signer mismatch was accepted')
    assert clients and clients[0].closed


def test_record_client_identity_persists_only_address_evidence(tmp_path):
    import live_ledger
    ledger = live_ledger.LiveLedger(
        tmp_path / 'ledger.jsonl', wallet='0x' + 'b' * 40, profile='p')

    class Client:
        _poly_weather_identity_evidence = dict(
            verified=True,
            wallet='0x' + 'b' * 40,
            signer='0x' + 'd' * 40,
            source='secureclient_create')

    live.record_client_identity(ledger, Client())
    event = ledger.events('client_identity')[0]
    assert event['data']['verified'] is True
    assert event['data']['wallet'] == '0x' + 'b' * 40
    assert 'private' not in json.dumps(event).lower()



def test_trade_baseline_rejects_malformed_trade_without_advancing(tmp_path):
    import live_ledger
    ledger = live_ledger.LiveLedger(
        tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    bad = dict(id='bad', asset_id='A1', side='BUY', price=0.4, size=5,
               matched_at=200, status='CONFIRMED')  # no condition_id

    class Client:
        def list_account_trades(self):
            return pag(bad)

    st = {}
    try:
        live.baseline_trade_cursor(Client(), ledger, st)
    except ValueError as exc:
        assert 'condition' in str(exc).lower(), exc
    else:
        raise AssertionError('malformed baseline trade was accepted')
    assert st == {}, st
    assert not ledger.events('trade_baseline')



def test_record_trade_ids_rejects_malformed_confirmed_trade(tmp_path):
    import live_ledger
    bad = dict(
        id='tr-bad', asset_id='A1', side='BUY', price=0.4, size=5,
        matched_at=200, status='CONFIRMED')  # no condition_id

    class Client:
        def list_account_trades(self):
            return pag(bad)

    ledger = live_ledger.LiveLedger(
        tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    try:
        live.record_trade_ids(Client(), ledger, ['tr-bad'], cycle=1)
    except ValueError as exc:
        assert 'condition' in str(exc).lower(), exc
    else:
        raise AssertionError('malformed confirmed trade was booked')
    assert ledger.events('fill_confirmed') == []


def main():
    test_cancel_opposite()
    test_inventory()
    test_fetch_positions_excludes_resolved_history()
    test_sdk_items()
    test_official_sdk_models_parse_with_live_helpers()
    test_fill_and_settlement_scope_excludes_manual_wallet_rows()
    test_final_settlement_payout_uses_status_not_market_mark()
    test_settlement_listing_failure_never_books_partial_pnl()
    test_reconcile_batches_signed_orders_at_sdk_limit()
    test_shutdown_cancel_is_scoped_to_managed_tokens()
    test_unmanaged_wallet_scope_blocks_manual_positions_and_orders()
    test_batch_allowance_rejection_retries_safe_single_path()
    test_merge()
    test_merge_cancel_first_cancels_before_merge()
    test_merge_cancel_first_blocks_merge_on_refused_cancel()
    test_merge_cancel_first_blocks_on_missing_order_id()
    test_merge_cancel_first_blocks_on_missing_condition_id()
    test_pending_merge_blocks_next_placement()
    test_real_sdk_open_order_exposes_condition_id()
    test_redeem_dedupes_by_condition()
    test_reconcile()
    test_reconcile_blocks_when_cancel_target_has_no_order_id()
    test_reconcile_tops_up_partial_fill()
    test_reconcile_preserve_partial_matches_paper_sticky()
    test_remaining_prefers_original_minus_matched_over_size()
    test_fill_detection()
    test_fill_detection_fails_closed_on_listing_error()
    test_funder()
    test_preflight()
    test_state_persistence()
    test_state_structure_fails_closed()
    test_cancel_opposite_fallbacks()
    test_cancel_failure_detection()
    test_reconcile_rejects()
    test_fill_cursor_protection()
    test_run_cycle()
    test_price_snapping()
    test_config_plumbing()
    test_live_guard()
    test_legacy_live_strategy_refuses_unmatched_execution_path()
    test_paginated_account_reads_fail_closed_on_truncation()
    test_detect_new_fills_rejects_missing_status()
    test_live_probe_order_cli_is_disabled_before_client_creation()
    test_build_client_requires_explicit_funder()
    test_detect_new_fills_does_not_advance_on_malformed_confirmed_trade()
    test_trade_baseline_rejects_malformed_trade_without_advancing()
    test_record_trade_ids_rejects_malformed_confirmed_trade()
    test_build_client_verifies_sdk_wallet_and_signer()
    test_build_client_rejects_wallet_mismatch_and_closes()
    test_build_client_rejects_signer_mismatch_and_closes()
    test_record_client_identity_persists_only_address_evidence()
    print("\nALL LIVE-LOGIC TESTS PASSED")

if __name__ == '__main__':
    main()
