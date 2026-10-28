#!/usr/bin/env python3
"""Combined q+low live desk for the registered paper profiles.

This is the real-money sibling of ``combined_shadow.py``.  It deliberately
does not carry its own strategy defaults: the quote config comes from
``combined_live_preview.TAIL5`` and the target rows come from the same
``combined_shadow.quote_combined`` call used by the paper arm.  Alongside that
it keeps the live plumbing from ``live.py``: real positions, protective
opposite-leg cancels, reconcile, merge/redeem, and the live unlock.

Dry-run is the default.  Real orders require all of:
  * --live --confirm-live
  * the existing live unlock (ALLOW_LIVE marker or POLY_ALLOW_LIVE=1)
  * data/CONCLUSION_READY.json with symmetric_ready=true (the legacy A/B
    branch is retained in the same file but is not the live-desk gate)

The executor is intentionally a separate entry point so the legacy
single-sleeve live path is not silently changed.
"""
import argparse
import json
import os
import signal
import sys
import threading
import time


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import combined_live_preview as preview
import combined_shadow as cs
import live
import live_fill_watch
import live_heartbeat
import live_ledger
import pmlib
import shadow


DEFAULT_STATE = 'data/live_combined_state.json'
DEFAULT_LEDGER = 'data/live_combined_state_ledger.jsonl'
DEFAULT_SEED_BYTES = 8 * 1024 * 1024
DEFAULT_MAX_LAG_BYTES = 128 * 1024 * 1024
LEDGER_SNAPSHOT_EVERY = 10
TAIL5_CONFIG = preview.TAIL5
FORWARD_ARMS = {
    'b': 'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095',
    'b200': 'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095',
    'b250': 'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095',
    'b300': 'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095',
    'b250_atcap3c': 'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095',
    'lowonly_s250_atcap3c': 'shadow_combined_lowonly_m3_s250_atcap3c_8095',
    'cap1000_atcap3c': 'shadow_combined_cap1000_q25_low20_atcap3c_8095',
    'tail5': 'shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095',
}
PAPER_STATES = {
    'b': 'data/shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095',
    'b200': 'data/shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095',
    'b250': 'data/shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095',
    'b300': 'data/shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095',
    'b250_atcap3c': 'data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095',
    'lowonly_s250_atcap3c': 'data/shadow_combined_lowonly_m3_s250_atcap3c_8095',
    'cap1000_atcap3c': 'data/shadow_combined_cap1000_q25_low20_atcap3c_8095',
    'tail5': 'data/shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095',
}


class ContextLoader:
    """Incremental books/universe loader with a bounded cold-start read.

    ``live.load_ctx`` rereads the entire books tape.  That file is currently
    >1 GiB, so doing it every 30 seconds is both slow and needless.  The paper
    desk already keeps an offset and the last book per condition; this mirrors
    that for live while falling back to the tail of the file only on a cold
    start or after a long interruption.
    """

    def __init__(self, seed_bytes=DEFAULT_SEED_BYTES,
                 max_lag_bytes=DEFAULT_MAX_LAG_BYTES):
        self.seed_bytes = int(seed_bytes)
        self.max_lag_bytes = int(max_lag_bytes)

    def load(self, st):
        path = shadow.BOOKS_FILE
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        off = int(st.get('book_off') or 0)
        if (off <= 0 or off > size
                or size - off > self.max_lag_bytes):
            off = max(0, size - self.seed_bytes)
        # A byte-bounded cold seed (or an offset written by an old loader) can
        # land in the middle of a JSONL row.  Never feed that partial row to the
        # strict parser; start at the next complete line instead.
        aligned = align_jsonl_offset(path, off)
        if aligned != off:
            print(f'WARNING: {path} book_off {off} was mid-line; '
                  f'aligned to {aligned}', flush=True)
            off = aligned
        rows, new_off = shadow.tail_jsonl(path, off)
        st['book_off'] = new_off
        keep = float(live.CFG.get('book_keep') or 300)
        books = shadow.latest_books(rows, st, keep)

        uni, tok, vol, tick = shadow.load_universe()
        if live.HIGHEST_ONLY:
            tok, vol, tick = shadow.highest_only_filter(uni, tok, vol, tick)
        pys = shadow.load_pyes()[0] if shadow.GATE else {}
        return books, tok, vol, tick, pys


def align_jsonl_offset(path, off, max_scan=1024 * 1024):
    """Return ``off`` if it is a row boundary, else the next row boundary."""
    off = max(0, int(off or 0))
    if off == 0 or not os.path.exists(path):
        return off
    with open(path, 'rb') as fh:
        fh.seek(off - 1)
        if fh.read(1) == b'\n':
            return off
        fh.seek(off)
        data = fh.read(max_scan)
    nl = data.find(b'\n')
    if nl < 0:
        raise ValueError(f'{path}: no line boundary within {max_scan} bytes '
                         f'of offset {off}')
    return off + nl + 1


def configure_profile(cfg=None):
    """Apply the paper arm's exact q+low configuration to the live process."""
    cfg = preview.configure_tail5(cfg or TAIL5_CONFIG)
    live.HIGHEST_ONLY = True
    live.CFG['min_size'] = 5
    live.CFG['max_exposure'] = float(cfg['exposure'])
    live.CFG['book_keep'] = float(cfg['book_keep'])
    shadow.GATE = True
    return cfg


def configure_tail5(cfg=None):
    """Backward-compatible alias for the default tail5 profile."""
    return configure_profile(cfg or TAIL5_CONFIG)


def conclusion_ready(path='data/CONCLUSION_READY.json'):
    try:
        payload = pmlib.load_json_strict(path)
    except Exception as exc:
        return False, f'cannot read {path}: {type(exc).__name__}'
    # B is deployed symmetric-only by explicit operator decision.  A legacy
    # A/B batch-delta loss must remain visible in the file, but it is not a
    # blocker for the symmetric desk.  Fail closed if the status file predates
    # the scope split, so an old marker cannot silently authorize live money.
    if 'symmetric_ready' not in payload:
        return False, ('CONCLUSION_READY has no symmetric_ready field; '
                       'rerun finalize_watch/batch_summary')
    if not payload.get('symmetric_ready'):
        return False, (payload.get('symmetric_reason')
                       or 'symmetric deployment is not ready')
    return True, ''


def paper_config_status(profile, state_dir=None):
    """Check the running paper arm's persisted config fingerprint.

    Quote-plan parity is not enough: the historical B evidence uses a 2x FIFO
    queue stress, so a paper process at the old 1x default is a different fill
    model even when its visible quotes match.  The paper desk writes
    ``state.json.config`` on startup; a missing fingerprint is therefore an
    unknown configuration and must fail closed.
    """
    frozen = dict(preview.profile_defaults(profile))
    state_dir = state_dir or PAPER_STATES.get(profile)
    if not state_dir:
        return False, f'no registered paper state for profile {profile!r}'
    path = os.path.join(state_dir, 'state.json')
    try:
        state = pmlib.load_json_strict(path)
    except (OSError, ValueError) as exc:
        return False, f'cannot read paper state {path}: {type(exc).__name__}'
    cfg = state.get('config') if isinstance(state, dict) else None
    if not isinstance(cfg, dict):
        return False, 'paper state has no config fingerprint; restart required'
    for key, want in frozen.items():
        if key == 'profile':
            continue
        # An unpinned queue multiplier is the historical 1x profile.  The
        # remaining parameters must still match exactly.
        if key == 'queue_mult' and want is None:
            continue
        got = cfg.get(key)
        try:
            if isinstance(want, bool):
                same = got is want
            elif isinstance(want, (int, float)):
                same = abs(float(got) - float(want)) <= 1e-9
            elif want is None:
                # state_config_snapshot flattens nullable optional sleeve
                # fields to 0.0.  The nested v2 snapshot below is authoritative,
                # so accept that representation here instead of falsely
                # rejecting a frozen profile with an unset q tail/premium.
                same = got is None or (
                    not isinstance(got, bool)
                    and isinstance(got, (int, float))
                    and abs(float(got)) <= 1e-9)
            else:
                same = str(got) == str(want)
        except (TypeError, ValueError):
            same = False
        if not same:
            return False, f'paper {key}={got!r} != frozen {want!r}'
    # New paper states persist the complete sleeve config.  If present, it is
    # authoritative: a flat-key match is not enough to prove that research
    # flags (pair-at-cap, continuation, hedge limits, etc.) match the frozen
    # profile.
    if cfg.get('config_version') is not None:
        try:
            version = int(cfg.get('config_version'))
        except (TypeError, ValueError):
            return False, f"invalid paper config_version={cfg.get('config_version')!r}"
        if version != 2:
            return False, f"unsupported paper config_version={cfg.get('config_version')!r}"
        for sleeve, current in (('q', cs.Q_CFG), ('low', cs.LOW_CFG),
                                ('yes', cs.YES_CFG),
                                ('combined', cs.COMBINED_CFG)):
            got = cfg.get(sleeve)
            want = cs._canonical_cfg(current)
            if got != want:
                return False, f'paper {sleeve} sleeve config differs from live profile'
        for key, want in (
                ('weather_gate', bool(shadow.GATE)),
                ('books_file', str(shadow.BOOKS_FILE)),
                ('prints_files', list(shadow.PRINTS_FILES))):
            if cfg.get(key) != want:
                return False, f'paper {key} differs from live data source'
        # The live loop cadence and redemption rotation are part of the fill /
        # settlement model, not cosmetic runtime knobs.  A v2 state proves
        # these fields exist; legacy states cannot, so the explicit live gate
        # still requires the matching CLI cadence below.
        for key, want in (('cycle', 30), ('settle_fetch_cycles', 40)):
            got = cfg.get(key)
            try:
                same = int(got) == int(want)
            except (TypeError, ValueError):
                same = False
            if not same:
                return False, f'paper {key}={got!r} != frozen {want!r}'
    heartbeat = os.path.join(state_dir, 'heartbeat.txt')
    try:
        age = time.time() - os.path.getmtime(heartbeat)
    except OSError:
        return False, f'paper heartbeat missing: {heartbeat}'
    if age > 300:
        return False, f'paper heartbeat stale ({age:.0f}s > 300s)'
    if frozen.get('queue_mult') is None:
        return True, 'profile has no queue_mult pin; other config matches'
    return True, ''


def live_forward_gate_status(profile, profile_explicit,
                             start_file='data/forward_h12/start.json',
                             gate_dir='data/forward_h12/gate'):
    if not profile_explicit:
        return False, 'real trading requires an explicit --profile'
    arm = FORWARD_ARMS.get(profile)
    if not arm:
        return False, f'profile {profile!r} has no registered forward gate'
    try:
        starts = pmlib.load_json_strict(start_file).get('arms') or {}
    except (OSError, ValueError) as exc:
        return False, f'cannot read official forward starts: {type(exc).__name__}'
    info = starts.get(arm) or {}
    if not info.get('first_nonzero_quotes_utc'):
        return False, f'{arm} has no official first-quote timestamp'
    if info.get('state_dir') != f'data/{arm}':
        return False, f'{arm} official state directory does not match'

    stage = '120h'
    base = os.path.join(gate_dir, f'{arm}_{stage}')
    done_path, fail_path = base + '.done', base + '.fail'
    done_exists, fail_exists = os.path.exists(done_path), os.path.exists(fail_path)
    if done_exists and fail_exists:
        return False, f'{stage} has conflicting PASS/FAIL markers'
    if fail_exists:
        return False, f'{stage} gate failed'
    if not done_exists:
        return False, f'{stage} gate has not passed'
    try:
        with open(done_path, encoding='utf-8') as fh:
            marker_lines = [line.strip() for line in fh]
    except OSError:
        return False, f'{stage} PASS marker cannot be read'
    if (len(marker_lines) < 3 or marker_lines[0] != 'PASS'
            or marker_lines[2] != info['first_nonzero_quotes_utc']):
        return False, f'{stage} marker is not PASS'
    return True, ''


def live_profile_config_status(profile, cfg):
    try:
        frozen = dict(preview.profile_defaults(profile))
    except KeyError:
        return False, f'profile {profile!r} has no frozen configuration'
    if dict(cfg) != frozen:
        return False, 'live parameters differ from the frozen profile'
    return True, ''


def acquire_live_lock(path):
    """Hold an exclusive process lock for the lifetime of the live desk."""
    import fcntl
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    fh = open(path, 'w')
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    fh.write(str(os.getpid()))
    fh.flush()
    return fh


def load_shadow_inventory(st, state_dir):
    """Refresh dry-run inventory from a paper state without copying its clock.

    The paper desk writes ``state.json`` atomically every cycle.  A dry-run
    must reread it before every quote plan: loading only once makes the dry
    desk keep stale positions after paper fills, merges or settlements, so the
    subsequent budget/event-cap calculations are no longer a paper mirror.

    The paper state is validated with the same fail-closed schema checks as
    the paper loader.  A parseable but structurally invalid file must abort
    the cycle; treating ``positions`` as empty would silently turn a corrupted
    ledger into a fresh portfolio.
    """
    path = os.path.join(state_dir, 'state.json')
    src = pmlib.load_json_strict(path)
    shadow._validate_state(src)
    end = src.get('_end')
    if end is not None and not isinstance(end, dict):
        raise ValueError('paper state._end is not an object')
    books_last = src.get('_books_last')
    if books_last is not None and not isinstance(books_last, dict):
        raise ValueError('paper state._books_last is not an object')
    mid_hist = src.get('_mid_hist')
    if mid_hist is not None and not isinstance(mid_hist, dict):
        raise ValueError('paper state._mid_hist is not an object')
    st['_dry_positions'] = src['positions']
    st['_end'] = shadow.merge_ends(st.get('_end'), src.get('_end'))
    if mid_hist is not None:
        st['_mid_hist'] = mid_hist
    if books_last:
        merged = dict(st.get('_books_last') or {})
        merged.update(books_last)
        st['_books_last'] = merged
    return src


def _managed_tokens(st, tok=None, ledger=None, intents=None):
    """Strategy-owned tokens only; never every token in the universe."""
    managed = live.managed_tokens_from_state(st, ledger=ledger)
    managed |= {str(intent['token']) for intent in (intents or [])
                if intent.get('token')}

    pair_map = dict(st.get('tok_pairs') or {})
    for cond, pair in (tok or {}).items():
        if cond == '_end' or not pair:
            continue
        a, b = str(pair[0]), str(pair[1])
        if a in managed or b in managed:
            managed.update((a, b))
            pair_map.setdefault(a, b)
            pair_map.setdefault(b, a)

    st['quoted_tokens'] = list(dict.fromkeys(managed))[-4000:]
    st['tok_pairs'] = {k: v for k, v in pair_map.items()
                       if k in managed or v in managed}
    st['tok_pairs'] = dict(list(st['tok_pairs'].items())[-4000:])
    return managed


def _record_live_snapshot(client, ledger, st, phase, tokens):
    """Record a post-event wallet snapshot without making it a hard failure."""
    if ledger is None:
        return
    try:
        rows = live.fetch_positions(
            client, user=live._funder(client), tokens=tokens)
        _raw, collateral_usd = live.fetch_collateral(client)
        ledger.record_position_snapshot(
            rows, cycle=st['cycle'], phase=phase,
            collateral_usd=collateral_usd)
    except Exception as exc:
        try:
            ledger.append('snapshot_error',
                          dict(phase=phase,
                               error=f'{type(exc).__name__}: {exc}'),
                          cycle=st['cycle'])
        except Exception:
            pass


def cap_intents_by_cash(intents, cash_usd):
    """Keep planner-ordered intents that fit in available pUSD collateral."""
    if cash_usd is None:
        return [], 0.0, len(intents)
    cash = max(0.0, float(cash_usd))
    kept, used = [], 0.0
    for intent in intents:
        try:
            cost = float(intent['price']) * float(intent['size'])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if used + cost <= cash + 1e-9:
            kept.append(intent)
            used += cost
    return kept, used, len(intents) - len(kept)


def run_cycle(client, live_mode, st, ctx=None, loader=None, cfg=None,
              do_merge=True, do_redeem=True, redeem_every=40,
              dry_state_dir=None, ledger=None, placement_allowed=True):
    cfg = cfg or configure_tail5()
    st['cycle'] = int(st.get('cycle') or 0) + 1
    pending_block = False
    pending_reason = None
    merge_pending = {str(cond).lower()
                     for cond in (st.get('_merge_reflection_pending') or [])
                     if cond}
    accounting_block = bool(st.get('_settlement_read_failed', False))
    cooldown = int(st.pop('_pending_recovery_cooldown', 0) or 0)
    pending_before = (live_ledger.pending_transactions(ledger)
                      if ledger is not None else [])
    pending = list(pending_before)
    if pending_before and live_mode:
        live.reconcile_pending_transactions(client, ledger, cycle=st['cycle'])
        pending = live_ledger.pending_transactions(ledger)
        if not pending:
            st['_pending_recovery_cooldown'] = 1
    if pending_before or pending:
        pending_block = True
        pending_reason = 'pending merge/redeem confirmation'
        print(f'  placement skipped: {len(pending)} pending merge/redeem '
              f'transaction(s) are not confirmed (recovered this cycle: '
              f'{len(pending_before) - len(pending)})', flush=True)
        if ledger is not None:
            ledger.append('pending_transaction_guard',
                          dict(pending=pending,
                               recovered=len(pending_before) - len(pending)),
                          cycle=st['cycle'])
    elif cooldown > 0:
        pending_block = True
        pending_reason = 'pending transaction recovery cooldown'
        print('  placement skipped: one-cycle recovery cooldown', flush=True)
        if ledger is not None:
            ledger.append('pending_transaction_guard',
                          dict(pending=[], recovered=0, cooldown=cooldown),
                          cycle=st['cycle'])
    elif accounting_block:
        pending_block = True
        pending_reason = 'previous settlement read failed'
        print('  placement skipped: previous settlement read failed', flush=True)
        if ledger is not None:
            ledger.append('settlement_read_guard', cycle=st['cycle'])

    batch = None
    prior_snapshot = None
    if live_mode:
        if ledger is not None:
            # Capture the baseline before process_fill_batch appends new fill
            # evidence and before the current-cycle snapshot is recorded.
            prior_snapshot = ledger.latest('position_snapshot')
        # Run fill detection/protection before loading the large book tape.
        # A websocket wake-up then reaches the protective cancel immediately,
        # instead of waiting for the incremental context load.  The state pair
        # map is sufficient here; the universe map is refreshed below.
        batch = live.process_fill_batch(
            client, st, tok={}, ledger=ledger, cycle=st['cycle'],
            pair_cap=1.0 - float(cs.COMBINED_CFG.get('min_edge', 0.02)),
            commit=False)
        protected = batch['protected']
        if not protected and not pending_block:
            # A failed protective cancel is a state-changing safety failure,
            # not just a reason to skip new quotes.  Do not merge/redeem while
            # an unsafe opposite order may still be resting.
            pending_block = True
            pending_reason = 'protective cancel not confirmed'
            print('  placement skipped: protective cancel not confirmed',
                  flush=True)
            if ledger is not None:
                ledger.append(
                    'protective_cancel_guard',
                    dict(reason=pending_reason), cycle=st['cycle'])
        if batch.get('pending'):
            if not pending_block:
                pending_block = True
                pending_reason = 'pending account trade finality'
                print('  placement skipped: account trade is not CONFIRMED',
                      flush=True)
            if ledger is not None:
                ledger.append(
                    'pending_trade_guard',
                    dict(pending=len(batch['pending']),
                         trade_keys=[list(live._trade_key(trade))
                                     for trade in batch['pending']]),
                    cycle=st['cycle'])

    if not live_mode and dry_state_dir:
        # Refresh before inventory is consumed.  The source is the paper
        # desk's atomic state file, not a startup-only snapshot.
        load_shadow_inventory(st, dry_state_dir)
    ctx = ctx or (loader.load(st) if loader is not None else live.load_ctx())
    books, tok, vol, tick, pys = ctx
    if books:
        last = dict(st.get('_books_last') or {})
        last.update(books)
        st['_books_last'] = last

    if live_mode:
        scope = _managed_tokens(st, tok=tok, ledger=ledger)
        if ledger is not None:
            record_snapshot = (st['cycle'] == 1
                               or st['cycle'] % LEDGER_SNAPSHOT_EVERY == 0)
            if batch and (batch.get('fills') or batch.get('pending')):
                # Never persist a possibly stale wallet view as the baseline
                # that a later fill-reflection check will trust.
                record_snapshot = False
            snapshot = live.collect_account_snapshot(
                client, ledger=ledger, cycle=st['cycle'], phase='start',
                record=record_snapshot)
            position_rows = snapshot['positions']
            collateral_usd = snapshot.get('collateral_usd')
        else:
            position_rows = live.fetch_positions(
                client, user=live._funder(client))
            collateral_usd = None
        inv = live.inventory_from_positions(position_rows, tokens=scope)
        if merge_pending:
            still = [cond for cond in sorted(merge_pending)
                     if cond in inv
                     and min(float(inv[cond].get('yes') or 0.0),
                             float(inv[cond].get('no') or 0.0)) > 1e-9]
            if still:
                if not pending_block:
                    pending_block = True
                    pending_reason = 'previous merge not reflected in wallet positions'
                    print('  placement skipped: previous merge is not yet '
                          'visible in wallet positions', flush=True)
                if ledger is not None:
                    ledger.append('merge_reflection_guard',
                                  dict(conditions=still), cycle=st['cycle'])
            else:
                st.pop('_merge_reflection_pending', None)
        if (ledger is not None and batch and batch.get('fills')
                and not pending_block):
            reflected, mismatches = live.fills_reflected_in_positions(
                ledger, batch['fills'], position_rows, snapshot=prior_snapshot)
            if not reflected:
                pending_block = True
                pending_reason = 'confirmed fill not reflected in wallet positions'
                print('  placement skipped: confirmed fill is not yet visible '
                      'in wallet positions', flush=True)
                ledger.append('fill_reflection_guard',
                              dict(mismatches=mismatches[:20]),
                              cycle=st['cycle'])
            else:
                # Only now is it safe to advance the fill cursor.  If the
                # wallet position view was still stale, the next cycle will
                # re-detect the same fill (ledger booking is idempotent) and
                # retry the protective/reflection check instead of quoting
                # from an inventory that does not include it.
                live.commit_fill_cursor(st)
                if record_snapshot is False:
                    ledger.record_position_snapshot(
                        position_rows, cycle=st['cycle'], phase='post_fill',
                        collateral_usd=collateral_usd,
                        open_orders=snapshot.get('open_orders'))
    else:
        inv = st.get('_dry_positions') or {}
        collateral_usd = None

    if do_merge and not pending_block:
        if live_mode:
            # Cancel pre-merge quotes before the on-chain merge.  The merge
            # transaction can take seconds; leaving completion orders resting
            # during that window can create an unplanned naked leg after the
            # inventory they were hedging has already been burned.
            merged = live.merge_complete_sets(
                client, inv, cancel_first=True,
                ledger=ledger, cycle=st['cycle'], tokens=scope)
            if merged:
                rows = live.fetch_positions(
                    client, user=live._funder(client), tokens=scope)
                post_inv = live.inventory_from_positions(rows, tokens=scope)
                stale = []
                for cond, pos in inv.items():
                    before_yes = float(pos.get('yes') or 0.0)
                    before_no = float(pos.get('no') or 0.0)
                    after = post_inv.get(cond) or {}
                    after_yes = float(after.get('yes') or 0.0)
                    after_no = float(after.get('no') or 0.0)
                    if min(before_yes, before_no) > 1e-9:
                        # A merged pair must disappear; a residual one-sided
                        # leg is fine.  Both legs still present means stale.
                        if min(after_yes, after_no) > 1e-9:
                            stale.append(cond)
                    elif (after_yes + 1e-9 < before_yes
                          or after_no + 1e-9 < before_no):
                        # A one-sided position cannot vanish because of a merge.
                        stale.append(cond)
                _raw_balance, collateral_usd = live.fetch_collateral(client)
                if stale:
                    st['_merge_reflection_pending'] = sorted(stale)
                    if not pending_block:
                        pending_block = True
                        pending_reason = 'merge not reflected in wallet positions'
                        print('  placement skipped: merge is not yet visible in '
                              'wallet positions', flush=True)
                    if ledger is not None:
                        ledger.append('merge_reflection_guard',
                                      dict(conditions=sorted(stale)),
                                      cycle=st['cycle'])
                elif ledger is not None:
                    ledger.record_position_snapshot(
                        rows, cycle=st['cycle'], phase='post_merge',
                        collateral_usd=collateral_usd)
                inv = post_inv
        else:
            live.print_merge_plan(inv)
    if live_mode and ledger is not None:
        failed_merge = sorted({
            str((event.get('data') or {}).get('condition_id'))
            for event in ledger.events('merge_failed')
            if event.get('cycle') == st['cycle']
            and (event.get('data') or {}).get('condition_id')})
        if failed_merge:
            if not pending_block:
                pending_block = True
                pending_reason = 'merge failed; inventory is uncertain'
                print('  placement skipped: merge failed this cycle', flush=True)
            ledger.append('merge_failure_guard',
                          dict(conditions=failed_merge), cycle=st['cycle'])

    now = time.time()
    shadow.update_mid_hist(st, books, now)
    qstate = preview.prepare_state(st, inv, tok, books)
    out = preview.build_intents(books, tok, vol, tick, pys, qstate, cfg)
    managed = _managed_tokens(st, tok, ledger=ledger, intents=out['kept'])
    cash_trimmed = 0
    cash_guard_ok = None
    if live_mode and ledger is not None:
        kept, used, cash_trimmed = cap_intents_by_cash(
            out['kept'], collateral_usd)
        out['kept'] = kept
        out['kept_notional'] = used
        cash_guard_ok = (collateral_usd is not None
                         and used <= float(collateral_usd) + 1e-9
                         and cash_trimmed == 0)
        if cash_trimmed or collateral_usd is None:
            print('  pUSD cash guard:',
                  'UNKNOWN balance -> no new quotes' if collateral_usd is None
                  else f'${collateral_usd:.2f} available, '
                       f'${out["kept_notional"]:.2f} kept, '
                       f'{cash_trimmed} intent(s) dropped', flush=True)
        ledger.append(
            'collateral_guard',
            dict(collateral_usd=collateral_usd,
                 planner_kept=len(out['kept']) + cash_trimmed,
                 kept=len(out['kept']), kept_notional=out['kept_notional'],
                 dropped=cash_trimmed, ok=cash_guard_ok,
                 note='merge/redeem proceeds settle in pUSD; balance is re-read next cycle'),
            cycle=st['cycle'])

    sample = ''
    if not live_mode and out['kept']:
        first = out['kept'][0]
        sample = (f"  sample {first['cond'][:10]}… {first['leg']:<3} "
                  f"px {first['price']:.3f} sz {first['size']:g}")
    print(f"[{time.strftime('%H:%M:%S')}] cycle {st['cycle']} "
          f"rows {len(out['rows'])} intents {len(out['intents'])} "
          f"kept {len(out['kept'])} event-adj {len(out['trimmed'])} "
          f"(drop {out['event_dropped']}/resize {out['event_resized']}) "
          f"inv ${out['inventory_cost']:.0f} budget ${out['budget']:.0f} "
          f"resting ${out['kept_notional']:.0f} "
          f"event-max ${out['max_event_usage']:.0f}{sample}", flush=True)
    if ledger is not None:
        ledger.append(
            'quote_plan',
            dict(rows=len(out['rows']), intents=len(out['intents']),
                 kept=len(out['kept']), inventory_cost=out['inventory_cost'],
                 budget=out['budget'], kept_notional=out['kept_notional'],
                 event_cap=out['event_cap'],
                 max_event_usage=out['max_event_usage'],
                 off_grid=len(out['off_grid']),
                 undersized=len(out['undersized'])),
            cycle=st['cycle'])

    allow_now = (placement_allowed() if callable(placement_allowed)
                 else placement_allowed)
    cash_unknown = (live_mode and ledger is not None
                    and collateral_usd is None)
    if live_mode and (not protected or not allow_now or pending_block
                      or cash_unknown):
        reason = (pending_reason if pending_block
                  else 'protective cancel not confirmed' if not protected
                  else 'pUSD balance is unknown' if cash_unknown
                  else 'order heartbeat is stale')
        print(f'  placement skipped: {reason}', flush=True)
        placed = 0
        if ledger is not None:
            ledger.append('placement_skipped',
                          dict(reason=reason),
                          cycle=st['cycle'])
    else:
        kwargs = dict(managed=managed, preserve_partial=True,
                      quote_meta=st.setdefault('quote_meta', {}))
        if ledger is not None:
            kwargs.update(ledger=ledger, cycle=st['cycle'])
        placed = live.reconcile(client, out['kept'], live_mode, **kwargs)
    # Paper books final settlements every cycle.  Redeem is rate-limited below
    # because it sends an on-chain transaction, but the accounting read must
    # not wait 40 cycles or live P&L/inventory would diverge from paper.
    settlement_groups = None
    settlement_added = False
    if live_mode and ledger is not None:
        settlement_before = len(ledger.events('settlement'))
        try:
            settlement_groups = live.record_live_settlements(
                client, ledger, cycle=st['cycle'], tokens=managed)
            st.pop('_settlement_read_failed', None)
        except Exception as exc:
            st['_settlement_read_failed'] = f'{type(exc).__name__}: {exc}'
            raise
        settlement_added = len(ledger.events('settlement')) > settlement_before
    if settlement_added:
        _record_live_snapshot(client, ledger, st, 'post_settle', managed)
    # Paper settles AFTER its quote cycle; redeeming before the quote plan
    # makes the live desk pause on a slow on-chain transaction and use a
    # different inventory snapshot.  Keep the same order here: quote/reconcile
    # first, redeem last, and let the next cycle see the updated inventory.
    if do_redeem and not pending_block:
        if live_mode:
            # Paper credits a final settlement immediately.  Live cannot spend
            # pUSD until redeem, so retry every cycle while any resolved
            # position is still visible.  ``redeem_resolved`` skips conditions
            # whose latest settlement is already covered by a confirmed redeem,
            # so this retries failures without re-sending successful calls.
            # The periodic rotation remains a fallback for a resolved position
            # that the managed-token settlement read missed.
            if settlement_groups:
                redeemed = live.redeem_resolved(
                    client, dry=False, ledger=ledger, cycle=st['cycle'],
                    tokens=managed, groups=settlement_groups)
                if redeemed:
                    _record_live_snapshot(client, ledger, st,
                                          'post_redeem', managed)
            elif (st['cycle'] == 1
                  or st['cycle'] % max(1, int(redeem_every)) == 0):
                redeemed = live.redeem_resolved(
                    client, dry=False, ledger=ledger, cycle=st['cycle'],
                    tokens=managed)
                if redeemed:
                    _record_live_snapshot(client, ledger, st,
                                          'post_redeem', managed)
        else:
            live.redeem_resolved(client, dry=True)
    out.update(live_mode=live_mode, placed=placed, cycle=st['cycle'],
               pending_block=pending_block)
    out.update(collateral_usd=collateral_usd, cash_guard_ok=cash_guard_ok,
               cash_trimmed=cash_trimmed)
    if ledger is not None:
        ledger.append('cycle_completed',
                      dict(placed=placed, kept=len(out['kept'])),
                      cycle=st['cycle'])
    return out


def summary(out):
    keys = ('cycle', 'live_mode', 'inventory_cost', 'budget', 'budget_ok',
            'rows_notional', 'kept_notional', 'event_cap',
            'max_event_usage', 'event_cap_ok', 'rows', 'intents', 'kept',
            'event_dropped', 'event_resized', 'off_grid', 'undersized',
            'price_snapped',
            'duplicate_merges', 'placed', 'collateral_usd', 'cash_guard_ok',
            'cash_trimmed', 'pending_block')
    result = {k: out.get(k) for k in keys}
    result['rows'] = len(out['rows'])
    result['intents'] = len(out['intents'])
    result['kept'] = len(out['kept'])
    result['event_adjusted'] = len(out['trimmed'])
    result['off_grid'] = len(out['off_grid'])
    result['undersized'] = len(out['undersized'])
    result['budget'] = round(float(result['budget']), 2)
    result['rows_notional'] = round(float(result['rows_notional']), 2)
    result['kept_notional'] = round(float(result['kept_notional']), 2)
    result['inventory_cost'] = round(float(result['inventory_cost']), 2)
    result['max_event_usage'] = round(float(result['max_event_usage']), 2)
    if result.get('collateral_usd') is not None:
        result['collateral_usd'] = round(float(result['collateral_usd']), 2)
    return result


def show_config(cfg, loader):
    st = dict(positions={}, _end={}, _books_last={})
    prewarm = cs.load_prewarm(st)
    books, tok, vol, tick, pys = loader.load(st)
    shadow.update_mid_hist(st, books, time.time())
    st['_end'] = shadow.merge_ends(st.get('_end'), tok.get('_end'))
    qstate = preview.prepare_state(st, {}, tok, books)
    out = preview.build_intents(books, tok, vol, tick, pys, qstate, cfg)
    result = dict(
        profile=cfg.get('profile', 'tail5'),
        config=cfg,
        q=dict(size=cs.Q_CFG['size'], fav=cs.Q_CFG['fav_size'],
               fav_min=cs.Q_CFG['fav_size_min'],
               premium=cs.Q_CFG['premium_size'],
               premium_min=cs.Q_CFG['premium_size_min'],
               tail=cs.Q_CFG['tail_size'],
               tail_min=cs.Q_CFG['tail_size_min'],
               leg=[cs.Q_CFG['min_leg_price'], cs.Q_CFG['max_leg_price']],
               hours=[cs.Q_CFG['min_hours_to_end'],
                      cs.Q_CFG['max_hours_to_end']],
               improve=cs.Q_CFG.get('improve')),
        low=dict(size=cs.LOW_CFG['size'],
                 leg=[cs.LOW_CFG['min_leg_price'],
                      cs.LOW_CFG['max_leg_price']],
                 hours=[cs.LOW_CFG['min_hours_to_end'],
                        cs.LOW_CFG['max_hours_to_end']],
                 min_edge=cs.LOW_CFG['min_edge'],
                 improve=cs.LOW_CFG.get('improve'),
                 pair_at_cap=cs.LOW_CFG.get('pair_complete_at_cap', False),
                 pair_min_edge=cs.LOW_CFG.get('pair_complete_min_edge')),
        priority=list(cs.SLEEVE_ORDER),
        prewarm_conditions=prewarm,
        universe_conditions=len(tok),
        books=len(books),
        rows=len(out['rows']), intents=len(out['intents']),
        kept=len(out['kept']), event_trimmed=len(out['trimmed']),
        event_dropped=out['event_dropped'],
        event_resized=out['event_resized'],
        off_grid=len(out['off_grid']), undersized=len(out['undersized']),
        price_snapped=out['price_snapped'],
        duplicate_merges=out['duplicate_merges'],
        rows_notional=round(out['rows_notional'], 2),
        kept_notional=round(out['kept_notional'], 2),
        max_event_usage=round(out['max_event_usage'], 2),
        budget_ok=out['budget_ok'], event_cap_ok=out['event_cap_ok'])
    print(json.dumps(result, indent=1, default=str))
    return result


def build_parser(defaults=None):
    defaults = defaults or preview.TAIL5
    ap = argparse.ArgumentParser()
    ap.add_argument('--show-config', action='store_true',
                    help='print the effective profile config and quote plan; no orders')
    ap.add_argument('--check-live-gates', action='store_true',
                    help='read-only check of explicit profile, forward gates, and conclusion readiness')
    ap.add_argument('--preflight', action='store_true',
                    help='read-only wallet/approval/collateral preflight (requires PRIVATE_KEY)')
    ap.add_argument('--loop', action='store_true')
    ap.add_argument('--minutes', type=float, default=1440)
    ap.add_argument('--interval', type=float, default=30)
    ap.add_argument('--live', action='store_true')
    ap.add_argument('--confirm-live', action='store_true')
    ap.add_argument('--state-path', default=DEFAULT_STATE)
    ap.add_argument('--ledger-path', default=None,
                    help='append-only live JSONL ledger (default: derived from --state-path)')
    ap.add_argument('--audit-live', action='store_true',
                    help='read-only reconciliation of ledger vs wallet trades, positions, orders, activity')
    ap.add_argument('--flatten', action='store_true',
                    help='exit the managed/weather positions; with --live --confirm-live, cancel then SELL')
    ap.add_argument('--flatten-all', action='store_true',
                    help='flatten every OPEN wallet position (requires --live for orders)')
    ap.add_argument('--flatten-condition', action='append', default=[],
                    metavar='CONDITION_ID',
                    help='limit flatten/audit exit to a condition; repeatable')
    ap.add_argument('--flatten-slippage', type=float, default=0.02,
                    help='SELL min-price floor = best bid - this (default 0.02)')
    ap.add_argument('--flatten-min-price', type=float, default=None,
                    help='absolute SELL min-price floor (default: bid-slippage only)')
    ap.add_argument('--flatten-order-type', choices=('FAK', 'FOK'),
                    default='FAK')
    ap.add_argument('--flatten-wait-seconds', type=float, default=60.0)
    ap.add_argument('--shadow-state', default=None,
                    help='dry-run inventory source: a combined shadow state directory')
    ap.add_argument('--no-shadow-state', action='store_true',
                    help='dry-run with empty inventory instead of the profile paper state')
    ap.add_argument('--merge', dest='merge', action='store_true', default=True,
                    help='merge complete sets at cycle start (default on; matches paper)')
    ap.add_argument('--no-merge', dest='merge', action='store_false')
    ap.add_argument('--redeem', dest='redeem', action='store_true', default=True,
                    help='redeem resolved positions (default on; matches paper settlement)')
    ap.add_argument('--no-redeem', dest='redeem', action='store_false')
    ap.add_argument('--redeem-every', type=int, default=40,
                    help='redeem listing interval in cycles (default 40)')
    ap.add_argument('--no-fill-ws', action='store_true',
                    help='disable the authenticated user-event wake-up; '
                         'keep the account-trades polling fallback')
    ap.add_argument('--no-prewarm', action='store_true',
                    help='do not load data/state/prewarm_mid_hist.json')
    ap.add_argument('--seed-mb', type=float,
                    default=DEFAULT_SEED_BYTES / (1024.0 * 1024.0),
                    help='cold-start book tape tail (MiB, default 8)')
    ap.add_argument('--json-out', default=None)
    ap.add_argument('--profile', choices=sorted(preview.PROFILES),
                    default=defaults.get('profile', 'tail5'))
    preview.add_config_args(ap, defaults=defaults)
    return ap


def _write_json(path, payload):
    if not path:
        return
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, 'w') as fh:
        json.dump(payload, fh, indent=1, default=str)


def default_ledger_path(state_path):
    if state_path.endswith('.json'):
        return state_path[:-5] + '_ledger.jsonl'
    return state_path + '.ledger.jsonl'


def _start_order_heartbeat(ledger, st):
    """Start the API-key-wide cancel-on-timeout heartbeat."""
    def heartbeat_event(kind, **data):
        if kind == 'heartbeat_ok':
            return
        try:
            ledger.append(kind, data, cycle=st.get('cycle'))
        except Exception as exc:
            print('heartbeat ledger event failed:', type(exc).__name__,
                  str(exc)[:120], flush=True)

    heartbeat = live_heartbeat.OrderHeartbeatMonitor(
        lambda: live.build_client(True), on_event=heartbeat_event)
    try:
        heartbeat.start()
    except Exception as exc:
        print('REFUSED: live order heartbeat unavailable ->',
              type(exc).__name__, str(exc)[:160])
        raise SystemExit(2)
    ledger.append('heartbeat_started',
                  dict(heartbeat_id=heartbeat.heartbeat_id,
                       interval_s=heartbeat.interval_s,
                       max_age_s=heartbeat.max_age_s),
                  cycle=st.get('cycle'))
    return heartbeat


def _start_heartbeat_or_cancel(client, ledger, st):
    """Start the API-key-wide heartbeat; if unavailable, cancel our orders."""
    try:
        return _start_order_heartbeat(ledger, st)
    except BaseException:
        try:
            n, confirmed = live.cancel_open_orders_for_tokens(
                client, live.managed_tokens_from_state(st, ledger=ledger),
                ledger=ledger, cycle=st.get('cycle'),
                reason='heartbeat_start_failed')
            print(f'heartbeat startup cleanup: cancelled={n} '
                  f'confirmed={confirmed}', flush=True)
        except Exception as exc:
            print('heartbeat startup cleanup failed:',
                  type(exc).__name__, str(exc)[:140], flush=True)
        raise


def _wait_for_fill_or_stop(stop_event, watcher, timeout):
    """Wait for a fill wake-up or shutdown, with a short stop poll."""
    deadline = time.monotonic() + max(0.0, float(timeout))
    while not stop_event.is_set():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        if watcher is None:
            stop_event.wait(remaining)
            return False
        if watcher.wait(min(0.5, remaining)):
            watcher.consume()
            return True
    return False


def _shutdown_managed_orders(client, st, ledger, heartbeat=None):
    """Cancel this desk's orders, verify, then stop the heartbeat."""
    scope = live.managed_tokens_from_state(st, ledger=ledger)
    n, confirmed = 0, False
    try:
        n, confirmed = live.cancel_open_orders_for_tokens(
            client, scope, ledger=ledger, cycle=st.get('cycle'),
            reason='shutdown_cancel')
    except Exception as exc:
        print('shutdown cancel raised:', type(exc).__name__, str(exc)[:160],
              flush=True)
    try:
        ledger.append(
            'shutdown_cancel',
            dict(cancelled=n, confirmed=confirmed, tokens=len(scope)),
            cycle=st.get('cycle'))
    except Exception as exc:
        print('shutdown cancel ledger event failed:', type(exc).__name__,
              str(exc)[:120], flush=True)
    finally:
        if heartbeat is not None:
            heartbeat.stop()
    print(f'shutdown: cancelled {n} managed order(s), confirmed={confirmed}; '
          'heartbeat backup will cancel any residual orders after timeout',
          flush=True)
    return n, confirmed


def _state_defaults():
    st = live.load_state(strict=False)
    st.setdefault('_books_last', {})
    st.setdefault('tok_pairs', {})
    st.setdefault('quoted_tokens', [])
    return st


def cmd_audit_live(args):
    """Reconcile the ledger with wallet endpoints; recover visible tx evidence."""
    client = live.build_client(True)
    st = _state_defaults()
    path = args.ledger_path or default_ledger_path(args.state_path)
    ledger = live_ledger.LiveLedger(
        path, wallet=live._funder(client), profile=args.profile,
        repair=False)
    ledger.recover_state(st)
    print(f'ledger: {path}  events={len(ledger.events())}', flush=True)
    result = live.audit_live_account(
        client, ledger, st, cycle=st.get('cycle'), recover_pending=True)
    print(json.dumps(result, indent=1, default=str), flush=True)
    return 0 if result.get('ok') else 2


def cmd_flatten_live(args):
    """Operator-controlled exit: cancel orders, then FAK/FOK SELL shares."""
    live_requested = bool(args.live)
    if live_requested and not args.confirm_live:
        print('REFUSED: --live --flatten requires --confirm-live')
        return 2
    if args.flatten_min_price is not None and not (
            0.0 <= float(args.flatten_min_price) <= 1.0):
        print('REFUSED: --flatten-min-price must be in [0, 1]')
        return 2
    st = _state_defaults()
    conditions = [c.lower() for c in args.flatten_condition] or None
    tokens = None
    if not conditions and not args.flatten_all:
        tokens = sorted(live.managed_tokens_from_state(st))
        if not tokens:
            print('REFUSED: --flatten has no managed token set; use '
                  '--flatten-condition or explicit --flatten-all')
            return 2
    if live_requested:
        live.require_live_unlocked()
    secure = live_requested or bool(live._env_private_key())
    client = live.build_client(secure)
    lock_handle = None
    if live_requested:
        lock_path = os.environ.get('PM_LIVE_COMBINED_LOCK',
                                   args.state_path + '.lock')
        lock_handle = acquire_live_lock(lock_path)
        if lock_handle is None:
            print('REFUSED: another live_combined process holds', lock_path)
            return 2
    path = args.ledger_path or default_ledger_path(args.state_path)
    ledger = live_ledger.LiveLedger(
        path, wallet=live._funder(client), profile=args.profile,
        repair=live_requested)
    ledger.record_run_started(
        state_path=args.state_path, pid=os.getpid(), executable='flatten',
        config=dict(profile=args.profile, dry=not live_requested,
                    conditions=args.flatten_condition,
                    slippage=args.flatten_slippage,
                    min_price=args.flatten_min_price,
                    order_type=args.flatten_order_type))
    heartbeat = None
    if live_requested:
        heartbeat = _start_heartbeat_or_cancel(client, ledger, st)
    result = None
    try:
        result = live.flatten_positions(
            client,
            conditions=conditions,
            tokens=tokens,
            dry=not live_requested,
            slippage=args.flatten_slippage,
            min_price=args.flatten_min_price,
            order_type=args.flatten_order_type,
            ledger=ledger,
            cycle=max(1, int(st.get('cycle') or 0) + 1),
            wait_timeout_s=args.flatten_wait_seconds)
    finally:
        if live_requested:
            _n, shutdown_ok = _shutdown_managed_orders(
                client, st, ledger, heartbeat=heartbeat)
            if not shutdown_ok and result is not None:
                result = dict(result, ok=False,
                              errors=list(result.get('errors') or []) +
                              ['flatten shutdown cancel was not confirmed'])
    if live_requested:
        ledger.recover_state(st)
        live.save_state(st)
    return 0 if result.get('ok') else 2


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    defaults = preview.profile_defaults(preview.profile_from_argv(argv))
    args = build_parser(defaults).parse_args(argv)
    cfg = configure_profile(preview.config_from_args(args, base=defaults))
    live.STATE_PATH = args.state_path
    loader = ContextLoader(seed_bytes=max(1, int(args.seed_mb * 1024 * 1024)))

    if args.check_live_gates:
        profile_explicit = any(
            item == '--profile' or item.startswith('--profile=')
            for item in argv)
        config_ready, config_reason = live_profile_config_status(
            args.profile, cfg)
        forward_ready, forward_reason = live_forward_gate_status(
            args.profile, profile_explicit)
        # A caller-supplied dry-run state must never satisfy a live gate.
        paper_ok, paper_reason = paper_config_status(args.profile)
        conclusion_ok, conclusion_reason = conclusion_ready()
        print(json.dumps(dict(
            profile=args.profile,
            frozen_profile_ok=config_ready,
            frozen_profile_reason=config_reason,
            forward_gates_ok=forward_ready,
            forward_gates_reason=forward_reason,
            paper_config_ok=paper_ok,
            paper_config_reason=paper_reason,
            conclusion_ready=conclusion_ok,
            conclusion_reason=conclusion_reason), indent=1))
        if (not config_ready or not forward_ready or not paper_ok
                or not conclusion_ok):
            raise SystemExit(2)
        return

    if args.show_config:
        show_config(cfg, loader)
        return

    if args.preflight:
        key = live._env_private_key()
        if not key:
            print('REFUSED: --preflight needs PRIVATE_KEY or '
                  'POLYMARKET_PRIVATE_KEY (read-only; no order is sent)')
            raise SystemExit(2)
        client = live.build_client(True)
        try:
            ok = live.cmd_preflight(
                client, required_collateral=float(cfg['exposure']))
        finally:
            close = getattr(client, 'close', None)
            if callable(close):
                close()
        raise SystemExit(0 if ok else 2)

    if args.audit_live and (
            args.flatten or args.flatten_all or args.flatten_condition):
        print('REFUSED: use --audit-live separately from --flatten')
        raise SystemExit(2)
    if args.audit_live:
        raise SystemExit(cmd_audit_live(args))
    if args.flatten or args.flatten_all or args.flatten_condition:
        raise SystemExit(cmd_flatten_live(args))

    live_mode = bool(args.live)
    if live_mode:
        if not args.confirm_live:
            print('REFUSED: --live requires --confirm-live')
            raise SystemExit(2)
        config_ready, config_reason = live_profile_config_status(
            args.profile, cfg)
        if not config_ready:
            print('REFUSED: live profile is not frozen ->', config_reason)
            raise SystemExit(2)
        # Always check the canonical paper state.  In live mode --shadow-state
        # is ignored for inventory, so it must not be usable as a gate bypass.
        paper_ok, paper_reason = paper_config_status(args.profile)
        if not paper_ok:
            print('REFUSED: paper config is not aligned ->', paper_reason)
            raise SystemExit(2)
        if (abs(float(args.interval) - 30.0) > 1e-9
                or int(args.redeem_every) != 40):
            print('REFUSED: live cadence must match the frozen paper profile '
                  '(interval=30s, redeem-every=40)')
            raise SystemExit(2)
        profile_explicit = any(
            item == '--profile' or item.startswith('--profile=')
            for item in argv)
        forward_ready, forward_reason = live_forward_gate_status(
            args.profile, profile_explicit)
        if not forward_ready:
            print('REFUSED: forward profile is not live-eligible ->',
                  forward_reason)
            raise SystemExit(2)
        ready, reason = conclusion_ready()
        if not ready:
            print('REFUSED: conclusion is not ready ->', reason)
            raise SystemExit(2)
        live.require_live_unlocked()
    elif args.confirm_live:
        print('note: --confirm-live ignored without --live (dry-run)')

    st = live.load_state(strict=live_mode)
    if live_mode:
        prior_profile = st.get('profile')
        if prior_profile and str(prior_profile) != args.profile:
            print('REFUSED: live state belongs to profile '
                  f'{prior_profile!r}, not {args.profile!r}')
            raise SystemExit(2)
        st['profile'] = args.profile
    st.setdefault('_books_last', {})
    st.setdefault('tok_pairs', {})
    st.setdefault('quoted_tokens', [])
    if not args.no_prewarm:
        n = cs.load_prewarm(st)
        if n:
            print(f'prewarm_mid: {n} conditions loaded', flush=True)
    if args.shadow_state:
        if live_mode:
            print('note: --shadow-state ignored in live mode')
        else:
            load_shadow_inventory(st, args.shadow_state)
    elif not live_mode and not args.no_shadow_state:
        # A dry run must mirror the selected profile by default.  Using an
        # empty inventory silently changes budget/event-cap/pair-completion
        # decisions and is not a paper/live parity rehearsal.
        paper_state = PAPER_STATES.get(args.profile)
        if paper_state and os.path.isdir(paper_state):
            load_shadow_inventory(st, paper_state)
            print(f'dry-run inventory: {paper_state}', flush=True)

    lock_handle = None
    if live_mode:
        lock_path = os.environ.get('PM_LIVE_COMBINED_LOCK',
                                   args.state_path + '.lock')
        lock_handle = acquire_live_lock(lock_path)
        if lock_handle is None:
            print('REFUSED: another live_combined process holds', lock_path)
            raise SystemExit(2)

    client = live.build_client(True) if live_mode else None
    ledger = None
    if live_mode:
        ledger_path = args.ledger_path or default_ledger_path(args.state_path)
        ledger = live_ledger.LiveLedger(
            ledger_path, wallet=live._funder(client), profile=args.profile)
        ledger.record_run_started(
            state_path=args.state_path, pid=os.getpid(),
            executable='live_combined', config=cfg)
        # Check the raw wallet scope BEFORE establishing a trade baseline or
        # cancelling/booking anything.  A shared/manual position outside this
        # desk's token set would otherwise be invisible to the budget and to
        # protective cancels, while still consuming real account risk.
        startup_scope = live.managed_tokens_from_state(st, ledger=ledger)
        startup_snapshot = live.collect_account_snapshot(
            client, ledger=ledger, cycle=st.get('cycle'), phase='startup')
        unmanaged = live.unmanaged_wallet_assets(
            startup_snapshot, startup_scope)
        if unmanaged['positions'] or unmanaged['orders']:
            ledger.append(
                'startup_scope_refused', unmanaged, cycle=st.get('cycle'))
            live.save_state(st)
            print('REFUSED: wallet contains OPEN assets outside this desk\'s '
                  'managed token set:', json.dumps(unmanaged, default=str),
                  flush=True)
            print('Use a dedicated live wallet, recover the matching state, or '
                  'explicitly flatten/adopt the assets before starting.',
                  flush=True)
            raise SystemExit(2)
        live.baseline_trade_cursor(client, ledger, st)
        recovered = live.process_fill_batch(
            client, st, tok={}, ledger=ledger,
            cycle=max(1, int(st.get('cycle') or 0) + 1),
            pair_cap=1.0 - float(cs.COMBINED_CFG.get('min_edge', 0.02)))
        if recovered['fills'] or recovered['pending']:
            print('startup fills recovered: confirmed={} pending={}'.format(
                len(recovered['fills']), len(recovered['pending'])),
                flush=True)
        startup_scope = live.managed_tokens_from_state(st, ledger=ledger)
        live.record_live_settlements(
            client, ledger, user=live._funder(client), cycle=st.get('cycle'),
            tokens=startup_scope)
        live.save_state(st)
        print(f'live ledger: {ledger_path}  events={len(ledger.events())}',
              flush=True)
        audit = live.audit_live_account(
            client, ledger, st, cycle=st.get('cycle'), recover_pending=True)
        print('startup audit:', json.dumps(audit, default=str), flush=True)
        if not audit.get('ok'):
            live.save_state(st)
            # The process will not enter the loop, so no heartbeat will be
            # running to provide the server-side cancel-all backstop.  Cancel
            # this desk's managed orders before refusing startup; unrelated
            # wallet assets were already rejected by the scope check above.
            try:
                n_cancelled, cancel_ok = live.cancel_open_orders_for_tokens(
                    client, startup_scope, ledger=ledger,
                    cycle=st.get('cycle'), reason='startup_audit_failed')
                print(f'startup audit cleanup: cancelled={n_cancelled} '
                      f'confirmed={cancel_ok}', flush=True)
            except Exception as exc:
                print('startup audit cleanup failed:',
                      type(exc).__name__, str(exc)[:140], flush=True)
            print('REFUSED: live ledger/wallet reconciliation failed; '
                  'fix the errors above before placing orders')
            raise SystemExit(2)
        if audit.get('recovered_pending'):
            # The chain activity proves the tx, but the position view may still
            # be one API refresh behind.  Give the next cycle a clean inventory
            # snapshot before merging/redeeming the same condition again.
            st['_pending_recovery_cooldown'] = 1
            live.save_state(st)

    def one(allow_placement=True):
        try:
            out = run_cycle(client, live_mode, st, loader=loader, cfg=cfg,
                            do_merge=args.merge, do_redeem=args.redeem,
                            redeem_every=args.redeem_every,
                            dry_state_dir=(None if live_mode
                                           else args.shadow_state),
                            ledger=ledger,
                            placement_allowed=allow_placement)
            result = summary(out)
            print(json.dumps(result, indent=1, default=str), flush=True)
            _write_json(args.json_out, result)
            return result
        finally:
            # Persist cursor/token/quote metadata even if a later part of the
            # cycle raises.  Otherwise a placed order or a successful protective
            # cancel could be forgotten and replayed next cycle.
            if live_mode:
                live.save_state(st)

    heartbeat = None
    if not args.loop:
        if live_mode:
            heartbeat = _start_heartbeat_or_cancel(client, ledger, st)
        try:
            one(allow_placement=(heartbeat.check if heartbeat else True))
        finally:
            if live_mode:
                _n, confirmed = _shutdown_managed_orders(
                    client, st, ledger, heartbeat=heartbeat)
                if not confirmed:
                    raise SystemExit(2)
        if not live_mode:
            print('\nDRY RUN: nothing signed or sent. '
                  'Add --live --confirm-live to trade.')
        return

    fill_watcher = None
    if live_mode:
        heartbeat = _start_heartbeat_or_cancel(client, ledger, st)
        if not args.no_fill_ws:
            try:
                fill_watcher = live_fill_watch.FillWatcher(
                    private_key=live._env_private_key(),
                    wallet=live._funder(client),
                    credentials=getattr(client, 'credentials', None))
                fill_watcher.start()
                print('fill websocket: starting (account-trades polling '
                      'remains authoritative)', flush=True)
                try:
                    ledger.append('fill_ws_started', fill_watcher.status(),
                                  cycle=st.get('cycle'))
                except Exception as exc:
                    print('fill websocket ledger start event failed:',
                          type(exc).__name__, str(exc)[:120], flush=True)
            except Exception as exc:
                fill_watcher = None
                print('fill websocket unavailable; using polling fallback:',
                      type(exc).__name__, str(exc)[:160], flush=True)

    end = time.time() + max(0.0, args.minutes) * 60.0
    stop_requested = threading.Event()

    def request_stop(signum, _frame):
        print(f'stop requested by signal {signum}; entering cancel/shutdown',
              flush=True)
        stop_requested.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    try:
        while time.time() < end and not stop_requested.is_set():
            started = time.time()
            allow_placement = (True if heartbeat is None
                               else heartbeat.check)
            try:
                one(allow_placement=allow_placement)
            except Exception as exc:
                print('cycle error:', type(exc).__name__, str(exc)[:160],
                      flush=True)
            spent = time.time() - started
            if spent < args.interval:
                woke = _wait_for_fill_or_stop(
                    stop_requested, fill_watcher, args.interval - spent)
                if woke:
                    print('fill websocket wake: running protective cycle now',
                          flush=True)
    finally:
        if fill_watcher is not None:
            stopped = fill_watcher.stop()
            try:
                ledger.append(
                    'fill_ws_stopped',
                    dict(stopped=stopped, **fill_watcher.status()),
                    cycle=st.get('cycle'))
            except Exception as exc:
                print('fill websocket ledger stop event failed:',
                      type(exc).__name__, str(exc)[:120], flush=True)
        if heartbeat is not None:
            _shutdown_managed_orders(client, st, ledger, heartbeat=heartbeat)


if __name__ == '__main__':
    main()
