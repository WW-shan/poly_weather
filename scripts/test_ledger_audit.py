#!/usr/bin/env python3
"""Regression test for scripts/ledger_audit.py (events.jsonl vs state.json).

Synthetic ledgers in a temp dir (never touches production files):
  A) crash-duplicate class: 3 identical fill events (same print_ts, different
     write times), state booked ONE -> real mismatch, classified DUP-EXPLAINED,
     and --prune-dups must repair it to 0 mismatches while keeping 1 copy.
  B) self-consistent duplicate class: the state booked BOTH copies (tape
     re-emission) -> no mismatch, and the prune must NOT touch it.
  C) merge/settle replay correctness and float noise (rounding bucket).
Run: python3 scripts/test_ledger_audit.py
"""
import json, os, sys, tempfile
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ledger_audit as la


def test_load_events_rejects_invalid_event_schema(tmp_path):
    path = tmp_path / 'events.jsonl'
    path.write_text('\n'.join([
        json.dumps(dict(ev='fill', ts=1, cond='c', leg='up', size=1, price=0.5)),
        json.dumps(dict(ev='fill', ts='bad', cond='c', leg='yes', size=1, price=0.5)),
        json.dumps(dict(ev='unknown', ts=1, cond='c')),
        json.dumps(dict(ev='complete', ts=1, cond='c', leg='no', size=1)),
    ]) + '\n')
    events, bad = la.load_events(str(path), return_bad=True)
    assert events == []
    assert len(bad) == 4, bad


def test_replay_and_audit_reject_invalid_state_schema(tmp_path):
    with pytest.raises(ValueError, match='fill'):
        la.replay([dict(ev='fill', ts=1, cond='c', leg='yes')], 0)
    (tmp_path / 'state.json').write_text(json.dumps(dict(
        started=0, positions=[dict(yes=1, no=0)])))
    (tmp_path / 'events.jsonl').write_text('')
    with pytest.raises(ValueError, match='positions'):
        la.audit_dir(str(tmp_path), verbose=False)


def test_strict_event_and_state_parsing():
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, 'events.jsonl')
        for raw in (
                r'{"ev":"fill","path":"C:\Users"}' + '\n',
                '{"ev":"fill","size":NaN}\n',
                '{"ev":"fill","size":1,"size":2}\n'):
            open(p, 'w').write(raw)
            _evs, bad = la.load_events(p, return_bad=True)
            assert len(bad) == 1, (raw, bad)

        state = os.path.join(td, 'state.json')
        open(state, 'w').write('{"started":1,"started":2,"positions":{}}')
        try:
            la.audit_dir(td, verbose=False)
        except ValueError:
            pass
        else:
            raise AssertionError('ledger_audit accepted duplicate state keys')
    print("strict event/state parsing               OK")

def write_dir(d, state, events):
    os.makedirs(d, exist_ok=True)
    json.dump(state, open(os.path.join(d, 'state.json'), 'w'))
    with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
        for e in events:
            fh.write(json.dumps(e) + '\n')

def fill(ts, cond, leg, px, sz, pts, cause='mint'):
    return dict(ev='fill', ts=ts, print_ts=pts, cond=cond, leg=leg, price=px,
                size=sz, cause=cause)

def main():
    test_strict_event_and_state_parsing()
    # complete_naked() and flatten_naked() change inventory without writing a
    # fill event.  The audit must replay both or every arm using them looks
    # massively over/under-inventoried.
    events = [
        fill(1001, '0x' + 'd' * 62, 'yes', 0.40, 5.0, 900),
        dict(ev='complete', ts=1002, cond='0x' + 'd' * 62, leg='no',
             price=0.50, size=5.0),
        dict(ev='merge', ts=1003, cond='0x' + 'd' * 62, size=5.0),
        fill(1004, '0x' + 'd' * 62, 'yes', 0.40, 5.0, 901),
        dict(ev='flatten', ts=1005, cond='0x' + 'd' * 62, leg='yes',
             price=0.30, size=5.0, pnl=-0.5),
    ]
    pos = la.replay(events, 0)['0x' + 'd' * 62]
    assert abs(pos['yes']) < 1e-9 and abs(pos['no']) < 1e-9, pos
    print("replay complete/flatten inventory       OK")

    # Distinct wallets at the same print/price/size are separate trades, not
    # crash duplicates.  A malformed complete line is corruption; a torn tail
    # (no newline) is allowed while the desk is appending.
    assert not la.dup_groups([
        fill(1, 'c', 'yes', 0.4, 5, 1, cause='sell') | dict(wallet='w1'),
        fill(1, 'c', 'yes', 0.4, 5, 1, cause='sell') | dict(wallet='w2'),
    ], 0)
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, 'events.jsonl')
        open(p, 'w').write('{broken}\n' + json.dumps(fill(1, 'c', 'yes', 0.4, 5, 1)) + '\n')
        evs, bad = la.load_events(p, return_bad=True)
        assert len(evs) == 1 and bad == [(1, 'JSONDecodeError')], (evs, bad)
        open(p, 'w').write(json.dumps(fill(1, 'c', 'yes', 0.4, 5, 1)) + '\n{torn')
        evs, bad = la.load_events(p, return_bad=True)
        assert len(evs) == 1 and bad == [], (evs, bad)
    print("distinct wallets / bad line / torn tail  OK")

    with tempfile.TemporaryDirectory() as tmp:
        A, B, C = '0x' + 'a' * 62, '0x' + 'b' * 62, '0x' + 'c' * 62
        base = 1000  # anchor
        state = dict(started=base - 10, cycle=5, ev_size=None, positions={
            A: dict(yes=5.0, no=0.0, yes_cost=0.2, no_cost=0.0),          # booked once
            B: dict(yes=6.0, no=0.0, yes_cost=1.74, no_cost=0.0),         # booked twice
            C: dict(yes=5.000000001, no=0.0, yes_cost=0.25, no_cost=0.0),  # float noise
        })
        events = [
            fill(1001, A, 'yes', 0.04, 5.0, 900),                          # original
            fill(1002, A, 'yes', 0.04, 5.0, 900),                          # dup copy 1
            fill(1003, A, 'yes', 0.04, 5.0, 900),                          # dup copy 2
            fill(1001, B, 'yes', 0.29, 3.0, 901), fill(1002, B, 'yes', 0.29, 3.0, 901),
            fill(1001, C, 'yes', 0.05, 5.0, 902),
            dict(ev='merge', ts=1004, cond=B, size=0.0, yes_avg=0, no_avg=0, gain=0),
        ]
        d = os.path.join(tmp, 'shadow')
        write_dir(d, state, events)

        res = la.audit_dir(d, verbose=False)
        real = {(r['cond'], 'yes'): r for r in res['real']}
        assert (A, 'yes') in real, [r['cond'] for r in res['real']]
        assert abs(real[(A, 'yes')]['d_yes'] - 10.0) < 1e-9, real[(A, 'yes')]
        assert real[(A, 'yes')]['dup_explained'] is True
        assert not any(r['cond'] == B for r in res['real']), "B is self-consistent; must not be flagged"
        assert not any(r['cond'] == C for r in res['real']), "C is float noise; must be rounding only"
        assert len(res['rounding']) == 1, res['rounding']
        print("A/B/C detection  OK")

        fails = la.prune_dups(res)
        assert fails == 0, f"prune should reconcile, got {fails}"
        after = la.audit_dir(d, verbose=False)
        assert not after['real'] and not after['stale'], after
        n = sum(1 for l in open(os.path.join(d, 'events.jsonl')) if l.strip())
        assert n == len(events) - 2, f"expected 2 copies dropped, {len(events)} -> {n}"
        keep = [json.loads(l) for l in open(os.path.join(d, 'events.jsonl'))]
        assert any(e.get('cond') == B for e in keep), "B's events must be untouched"
        backups = [f for f in os.listdir(d) if f.startswith('events.jsonl.bak_')]
        assert backups, "a backup must exist after the prune"
        print("prune + verify + backup  OK")

        # pruning a ledger with nothing to fix must be a no-op
        write_dir(d, state, events)
        res2 = la.audit_dir(d, verbose=False)
        n0 = sum(1 for l in open(os.path.join(d, 'events.jsonl')) if l.strip())
        la.prune_dups(res2)
        assert sum(1 for l in open(os.path.join(d, 'events.jsonl')) if l.strip()) == n0 - 2
        res3 = la.audit_dir(d, verbose=False)
        assert not res3['real']
        assert la.prune_dups(res3) == 0
        assert sum(1 for l in open(os.path.join(d, 'events.jsonl')) if l.strip()) == n0 - 2, "second prune must not touch anything"
        print("idempotent second prune  OK")
    print("test_ledger_audit: all checks passed")

if __name__ == '__main__':
    main()
