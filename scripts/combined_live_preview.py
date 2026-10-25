#!/usr/bin/env python3
"""Read-only parity preview for a combined q+low live desk.

This does not place, sign, or cancel orders.  It loads the same tape/universe
as ``live.py``, takes inventory from an existing combined shadow state, runs
``combined_shadow.quote_combined``, and converts the merged rows into live
order intents.  The output is intended to be diffed against the shadow's
resting intervals and to catch tick/min-size/shared-event-cap violations before
the live execution path is implemented.

Run:
  python3 scripts/combined_live_preview.py \
    --state-dir data/shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095
"""
import argparse
import json
import os
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import combined_shadow as cs
import live
import shadow


TAIL5 = dict(
    q_base_size=5, q_fav_size=200, q_fav_size_min=0.88,
    q_premium_size=67, q_premium_size_min=0.90,
    q_tail_size=5, q_tail_size_min=0.92,
    q_min_leg=0.85, q_max_leg=0.95,
    q_min_hours=3, q_max_hours=12,
    low_size=150, low_min_edge=0.03,
    exposure=7500, max_event=500, max_quotes=300,
)


def configure_tail5(cfg=None):
    cfg = dict(TAIL5 if cfg is None else cfg)
    cs.configure_sleeves(
        q_base_size=cfg['q_base_size'], q_fav_size=cfg['q_fav_size'],
        q_fav_size_min=cfg['q_fav_size_min'],
        q_premium_size=cfg['q_premium_size'],
        q_premium_size_min=cfg['q_premium_size_min'],
        q_tail_size=cfg['q_tail_size'], q_tail_size_min=cfg['q_tail_size_min'],
        q_min_leg=cfg['q_min_leg'], q_max_leg=cfg['q_max_leg'],
        q_min_hours=cfg['q_min_hours'], q_max_hours=cfg['q_max_hours'],
        low_size=cfg['low_size'], low_min_edge=cfg['low_min_edge'])
    cs.configure_priority(('low', 'q'))
    for arm_cfg in (cs.Q_CFG, cs.LOW_CFG, cs.COMBINED_CFG):
        arm_cfg['max_exposure'] = cfg['exposure']
        arm_cfg['max_event_exposure'] = cfg['max_event']
        arm_cfg['max_quotes'] = cfg['max_quotes']
    return cfg


def event_of(cond, books, positions=None):
    b = (books or {}).get(cond) or {}
    slug = b.get('slug') or ((positions or {}).get(cond) or {}).get('slug')
    return shadow.event_key(slug) if slug else cond


def event_costs(intents, positions, books):
    costs = {}
    for cond, pos in (positions or {}).items():
        ev = event_of(cond, books, positions)
        costs[ev] = costs.get(ev, 0.0) + float(pos.get('yes_cost', 0.0)) + \
            float(pos.get('no_cost', 0.0))
    return costs


def cap_intents_by_event(intents, positions, books, max_event):
    """Apply the shared event cap BEFORE resting orders are placed.

    The shadow fill loop caps event exposure at fill time.  A live desk can
    rest both sleeves' quotes at once, so it must cap the merged intent set too.
    """
    costs = event_costs(intents, positions, books)
    kept, trimmed = [], []
    for intent in intents:
        ev = event_of(intent['cond'], books, positions)
        cost = float(intent['price']) * float(intent['size'])
        room = float(max_event) - costs.get(ev, 0.0)
        if cost <= room + 1e-9:
            kept.append(intent)
            costs[ev] = costs.get(ev, 0.0) + cost
        else:
            trimmed.append(dict(intent, event=ev, room=max(0.0, room)))
    return kept, trimmed


def rows_to_intents(rows, tick, tok, min_size=5.0):
    intents, off_grid, undersized = [], [], []
    for row in rows:
        cond = row['cond']
        t = float(tick.get(cond) or row.get('tick') or 0.001)
        price = live.snap_price(float(row['price']), t)
        size = float(row['size'])
        if price <= 0 or price >= 1 or abs(round(price / t) * t - price) > 1e-6:
            off_grid.append(row)
            continue
        if size < float(min_size):
            undersized.append(row)
            continue
        pair = tok.get(cond) or ()
        token = pair[0] if row['leg'] == 'yes' else pair[1]
        if not token:
            off_grid.append(row)
            continue
        intents.append(dict(cond=cond, leg=row['leg'], token=token,
                            price=price, size=size, tick=t,
                            sleeves=row.get('sleeves'),
                            sleeve_sizes=row.get('sleeve_sizes')))
    return intents, off_grid, undersized


def preview(state_dir, cfg=None):
    cfg = configure_tail5(cfg)
    live.HIGHEST_ONLY = True
    books, tok, vol, tick, pys = live.load_ctx()
    state = json.load(open(os.path.join(state_dir, 'state.json')))
    state['_end'] = shadow.merge_ends(state.get('_end'), tok.get('_end'))
    positions = state.get('positions') or {}
    inv_cost = sum(float(p.get('yes_cost', 0.0)) + float(p.get('no_cost', 0.0))
                   for p in positions.values())
    budget = max(0.0, float(cfg['exposure']) - inv_cost)
    rows, used = cs.quote_combined(books, tok, vol, pys, state, tick,
                                   budget, max_quotes=cfg['max_quotes'])
    intents, off_grid, undersized = rows_to_intents(rows, tick, tok)
    kept, trimmed = cap_intents_by_event(intents, positions, books,
                                         cfg['max_event'])
    return dict(
        state_dir=state_dir,
        inventory_cost=round(inv_cost, 2),
        budget=round(budget, 2),
        quoted_notional=round(used, 2),
        rows=len(rows), intents=len(intents),
        kept=len(kept), event_trimmed=len(trimmed),
        off_grid=len(off_grid), undersized=len(undersized),
        q_rows=sum(1 for r in rows if 'q' in (r.get('sleeves') or [])),
        low_rows=sum(1 for r in rows if 'low' in (r.get('sleeves') or [])),
        intents_sample=kept[:8],
        event_trimmed_sample=trimmed[:5],
        note='READ-ONLY preview; no orders placed or signed',
    )


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--state-dir', required=True)
    ap.add_argument('--json', default=None)
    a = ap.parse_args(argv)
    out = preview(a.state_dir)
    print(json.dumps(out, indent=1, default=str))
    if a.json:
        json.dump(out, open(a.json, 'w'), indent=1, default=str)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
