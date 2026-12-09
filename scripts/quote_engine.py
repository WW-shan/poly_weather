#!/usr/bin/env python3
"""Quote engine: turn order books into maker orders.

Strategy
--------
For every temperature bucket we want to own a COMPLETE SET (1 Yes + 1 No).
Buying both legs for less than $1 and calling MERGE locks the difference.

So the engine posts a resting BID on each leg.  Two refinements matter:

1. **Price improvement.**  Joining the best bid puts us at the back of the
   queue; in thin books that rarely trades.  Paying one tick more often wins
   the fill outright.  We only improve while the edge stays above
   `min_edge`.

2. **Inventory skew.**  A one-sided fill is directional risk.  If we are long
   Yes (already hold Yes, no No) we bid more aggressively on No and back off
   on Yes, to pull the book back to balanced.

Sizing respects: exchange min order size, the depth available at our price,
a per-bucket cap and a global notional cap.
"""
import sys, os, json, math

def tick_for(price, default=0.001):
    return default

def market_tick(b, cfg):
    t = b.get('tick') or cfg.get('tick') or 0.001
    return float(t)


def floor_tick(price, tick):
    """Largest valid tick price at or below ``price``."""
    if tick <= 1e-12:
        return round(price, 6)
    return round(math.floor(price / tick + 1e-9) * tick, 6)


def completion_price(base, cap, fraction, tick):
    """Interpolate a pair-completion bid from its ordinary touch to the cap.

    ``fraction=1`` is the existing at-cap behaviour.  ``fraction=0`` leaves
    the completion at the ordinary/touch price.  Intermediate values let the
    research replay test whether paying less than the maximum still-locking
    price improves the merge/edge trade-off.  The result is always a valid
    tick price at or below the hard cap.
    """
    try:
        fraction = float(fraction)
    except (TypeError, ValueError):
        fraction = 1.0
    fraction = min(1.0, max(0.0, fraction))
    if fraction >= 1.0:
        return floor_tick(cap, tick)
    base = min(max(float(base), tick), float(cap))
    target = base + fraction * (float(cap) - base)
    return floor_tick(min(float(cap), target), tick)


def quote_bucket(b, cfg, inv=None, p_yes=None, p_alt=None):
    """Return (yes_order, no_order, edge) or (None, None, 0).

    b    : dict with yes_bid/yes_ask/no_bid/no_ask and *_sz
    cfg  : config dict
    inv  : optional (yes_shares, no_shares) currently held in this bucket
    p_yes: weather-model P(bucket wins).  When provided, quotes are gated so
           we never accumulate the LOSING side: a stuck Yes on a dead bucket
           loses its premium, a stuck No on a locked bucket loses ~everything.
           Only bid the side that can redeem at $1:
             yes leg allowed if p_yes   >= min_p_side
             no  leg allowed if p_yes   <= 1 - min_p_side
    """
    yb, ya, nb, na = b['yes_bid'], b['yes_ask'], b['no_bid'], b['no_ask']
    tick = market_tick(b, cfg)

    # --- sanity: the two books must describe the same market -------------
    # yes_mid + no_mid must be ~1.  If both legs only carry lowball bids the
    # "edge" is an artefact and the only fills we would get are the worthless
    # leg (adverse selection).  Reject those.
    p = 0.5 if p_yes is None else p_yes
    q = p if p_alt is None else p_alt          # second opinion (e.g. market mid)
    min_p = cfg.get('min_p_side', 0.02)
    # conservative gating: only quote a leg both opinions agree can win.
    # (buying a leg that is actually dead is the loss-making error)
    allow_yes = min(p, q) >= min_p
    allow_no  = max(p, q) <= 1 - min_p

    ymid, nmid = (yb + ya) / 2, (nb + na) / 2
    if abs(ymid + nmid - 1) > cfg.get('mid_tol', 0.02):
        return (None, None, 0)
    max_mid = cfg.get('max_mid')
    if max_mid is None:
        # Legacy combined configs used ``max_yes_mid`` while the engine read
        # ``max_mid``; that silently disabled the 0.70 cap and let the q/low
        # sleeves quote high-priced YES.  Accept the legacy key as a fallback.
        max_mid = cfg.get('max_yes_mid', 0.97)
    if not (cfg.get('min_mid', 0.03) <= ymid <= float(max_mid)):
        return (None, None, 0)
    # C14: hard floor on the YES mid.  In a low-YES bucket the YES leg is a
    # lottery ticket: it usually expires worthless, and the target desk's
    # open-position tail is exactly this failure mode (9,305 YES positions at
    # <0.1 cost $94.4k, now worth $1.8k).  Do not initiate YES below the floor.
    # Pair completion can still re-enable it below when we already hold NO and
    # qy + no_avg <= 1 - min_edge (a risk-free merge), which is handled later.
    if ymid < float(cfg.get('min_yes_mid') or 0.0):
        allow_yes = False
    if (ya - yb) > cfg.get('max_spread', 0.15):
        return (None, None, 0)
    max_no_spread = cfg.get('max_no_spread')
    if max_no_spread is not None and (na - nb) > float(max_no_spread):
        return (None, None, 0)
    if (b.get('vol24', 0) or 0) < cfg.get('min_vol24', 25):
        return (None, None, 0)
    min_sz = cfg.get('min_size', 5)
    max_sz = cfg.get('size', 20)
    min_edge = cfg.get('min_edge', 0.01)
    # Pair completion may be allowed at a smaller locked edge than a fresh
    # two-leg initiation.  This is the target's observed rule: never pay >$1
    # for a set, but do not require the full initiation edge to hedge a leg we
    # already own.  Existing arms leave this unset, so pair_edge == min_edge.
    pair_edge_raw = cfg.get('pair_complete_min_edge')
    allow_pair_below_init = pair_edge_raw is not None
    pair_edge = (float(pair_edge_raw) if allow_pair_below_init else min_edge)
    allow_single_leg = bool(cfg.get('allow_single_leg_init'))

    inv = inv or (0.0, 0.0, 0.0, 0.0)
    iy, inn = inv[0], inv[1]
    iy_avg = inv[2] if len(inv) > 2 else 0.0
    inn_avg = inv[3] if len(inv) > 3 else 0.0
    iy_age_h = float(inv[4]) if len(inv) > 4 else 0.0
    inn_age_h = float(inv[5]) if len(inv) > 5 else 0.0
    min_hold_h = float(cfg.get('pair_complete_min_hold_hours') or 0.0)
    yes_old_enough = iy_age_h >= min_hold_h - 1e-9
    no_old_enough = inn_age_h >= min_hold_h - 1e-9
    no_cont_max = cfg.get('no_continuation_max_no')
    no_cont_possible = bool(cfg.get('no_continuation')) and inn > 0
    # skew: if long Yes, push No harder and pull Yes back
    skew = max(-2, min(2, (inn - iy) / max(max_sz, 1)))
    improve = int(cfg.get('improve', 1))
    y_improve = improve * tick if skew >= 0 else 0
    n_improve = improve * tick if skew <= 0 else 0

    # A negative improve rests one or more ticks BELOW the touch.  The target
    # desk gets about a quarter of its passive fills there (FINDINGS §244), so
    # this is an explicit depth experiment, not a way to pay above the ask.
    qy = max(tick, floor_tick(yb + y_improve, tick))
    qn = max(tick, floor_tick(nb + n_improve, tick))
    # A BUY at/above the ask is marketable, not a maker order.  Live uses
    # post_only and the exchange rejects it; the replay would otherwise book
    # it as a resting quote.  Keep every ordinary quote strictly below the
    # ask, including when the spread is only one tick.  Pair-completion and
    # favourite-improvement branches below may tighten the price further.
    maker_yes_cap = floor_tick(ya - tick, tick)
    maker_no_cap = floor_tick(na - tick, tick)
    if maker_yes_cap < tick:
        allow_yes = False
        qy = 0.0
    else:
        qy = min(qy, maker_yes_cap)
    if maker_no_cap < tick:
        allow_no = False
        qn = 0.0
    else:
        qn = min(qn, maker_no_cap)
    # favourite-leg aggressiveness (C7).  A 1-tick improve is invisible on a
    # thin book: the leg priced near 1 rarely trades at the touch, so we only
    # ever fill the cheap (toxic) leg.  Bid the >0.5 leg a fraction of the way
    # toward its mid, capped at (ask - tick) so we stay a maker.  The other
    # leg is left at the touch; the pair cap below gives the cheap leg back
    # first, so the improvement is not silently undone.
    fav_frac = float(cfg.get('fav_improve_frac') or 0.0)
    fav_is_yes = None
    if fav_frac > 0:
        if allow_yes and qy >= qn:
            tgt = yb + fav_frac * max(0.0, ymid - yb)
            qy = floor_tick(max(yb, min(tgt, maker_yes_cap)), tick)
            fav_is_yes = True
        elif allow_no:
            tgt = nb + fav_frac * max(0.0, nmid - nb)
            qn = floor_tick(max(nb, min(tgt, maker_no_cap)), tick)
            fav_is_yes = False
    # never pay more than the edge allows
    while qy + qn > 1 - min_edge and qy + qn > 1e-9:
        if fav_is_yes is True and qn > nb:
            qn = floor_tick(qn - tick, tick)
        elif fav_is_yes is False and qy > yb:
            qy = floor_tick(qy - tick, tick)
        elif qy - yb >= qn - nb and qy > yb:
            qy = floor_tick(qy - tick, tick)
        elif qn > nb:
            qn = floor_tick(qn - tick, tick)
        else:
            break
    edge = 1 - (qy + qn)
    # Do not reject a held-leg completion just because the two TOUCH quotes
    # together do not lock the initiation edge.  Pair completion below can
    # still bid only the opposite leg at a valid cap.  With no inventory this
    # early exit is unchanged.
    if (edge + 1e-12 < min_edge
            and (not allow_pair_below_init or (iy <= 1e-9 and inn <= 1e-9))
            and not no_cont_possible):
        if not (allow_single_leg and (allow_yes != allow_no)):
            return (None, None, 0)

    # C19: favourite-only floor.  Clean settlement data (settle_rates.py,
    # 902/933 exact replays) shows only legs priced >=0.60 have positive
    # per-share settlement P&L; 0.4-0.6 is the worst zone.  Do not initiate a
    # cheap leg; pair completion below can still re-enable it when we already
    # hold the other leg and qy + no_avg <= 1 - min_edge.
    min_leg = float(cfg.get('min_leg_price') or 0.0)
    if min_leg > 0:
        if qy < min_leg:
            allow_yes = False
        if qn < min_leg:
            allow_no = False

    # C33: optional ceiling for INITIATION.  Clean single-leg data says
    # NO 0.95-1.00 earns only +2.67c/sh vs +6.10c at 0.90-0.95; cap the
    # expensive tail without blocking pair completion below.
    max_leg = float(cfg.get('max_leg_price') or 1.0)
    if max_leg < 1.0:
        if qy > max_leg:
            allow_yes = False
        if qn > max_leg:
            allow_no = False

    # Optional band-specific horizon: keep near-certain legs (>= premium_min)
    # near expiry while allowing the lower band to extend farther out.  This is
    # an INITIATION gate; pair completion below may still re-enable the leg.
    premium_max_hours = cfg.get('premium_max_hours')
    if (premium_max_hours is not None and
            b.get('hours_to_end') is not None and
            float(b['hours_to_end']) > float(premium_max_hours)):
        premium_min = float(cfg.get('premium_size_min') or 0.90)
        if qy >= premium_min:
            allow_yes = False
        if qn >= premium_min:
            allow_no = False

    # NEVER complete a pair at a combined cost above $1.  We may already hold
    # one leg at a price that has since moved; bidding the other leg now can
    # lock a GUARANTEED loss (e.g. Yes@0.66 + No@0.60 = 1.26 -> -0.26/set).
    # The held leg's average cost therefore caps the opposite leg's bid.
    if iy > 0 and (iy_avg + qn) > 1 - pair_edge:
        allow_no = False
    if inn > 0 and (inn_avg + qy) > 1 - pair_edge:
        allow_yes = False

    # value gate (optional): never bid a leg ABOVE the weather model's fair
    # value.  Buying Yes for qy <= p_yes is +EV, qy > p_yes is -EV; same for No
    # vs (1 - p_yes).  In an efficient book the touch sits half a spread below
    # fair, so both legs still pass; only a genuinely overpriced leg is blocked.
    # Off by default: it bets the weather model has edge over the market.
    if cfg.get('value_gate') and p_yes is not None:
        if qy > p_yes:
            allow_yes = False
        if qn > (1 - p_yes):
            allow_no = False

    # pair-completion exception: when we already hold one leg, buying the other
    # below (1 - average cost) locks a risk-free merge profit even if the
    # probability gate blocks that side.  Size it to the inventory we hold.
    # Capture the ordinary touch quote before any completion branch raises it;
    # the optional cap-fraction experiment interpolates from this price.
    ordinary_yes, ordinary_no = qy, qn
    fixed = (cfg.get('size_map') or {}).get(b['conditionId'])
    pair_yes = pair_no = 0.0
    # Only the unmatched part of the opposite leg can be completed.  Using the
    # whole leg would add another naked share when both sides are already held.
    need_yes = max(0.0, inn - iy)
    need_no = max(0.0, iy - inn)
    # In reward-size mode a pair-completion quote would be capped to the held
    # inventory, silently dropping it below rewardsMinSize and corrupting the
    # C6 experiment.  Keep the reward invariant; the unmatched leg waits.
    if not fixed and not cfg.get('no_pair_completion'):
        if not allow_yes and need_yes > 1e-9 and no_old_enough:
            # If the maker cap disabled the ordinary quote, qy is 0.  Do not
            # re-enable the leg at price 0: choose the highest valid maker
            # price that still locks the pair, or leave the leg disabled.
            cand = qy
            if cand < tick:
                cand = floor_tick(min(maker_yes_cap,
                                      1 - pair_edge - inn_avg), tick)
            if cand >= tick and (inn_avg + cand) <= 1 - pair_edge + 1e-12:
                qy = cand
                allow_yes = True; pair_yes = need_yes
        if not allow_no and need_no > 1e-9 and yes_old_enough:
            cand = qn
            if cand < tick:
                cand = floor_tick(min(maker_no_cap,
                                      1 - pair_edge - iy_avg), tick)
            if cand >= tick and (iy_avg + cand) <= 1 - pair_edge + 1e-12:
                qn = cand
                allow_no = True; pair_no = need_no
    # Optional passive hedge: when holding NO, rest a YES bid at the highest
    # price that still locks min_edge, even if that is below the current YES
    # touch.  This is target-style passive pair completion, not a taker lift;
    # if no seller hits it, the hedge costs nothing.
    hedge_max_no = cfg.get('hedge_yes_max_no')
    if (cfg.get('hedge_yes') and not cfg.get('no_pair_completion') and not fixed and
            need_yes > 1e-9 and no_old_enough and
            (hedge_max_no is None or inn_avg <= float(hedge_max_no)) and
            (not allow_yes or qy > 1 - pair_edge - inn_avg)):
        cap = floor_tick(min(maker_yes_cap, 1 - pair_edge - inn_avg), tick)
        if cap >= tick:
            qy = cap if qy < tick else min(qy, cap)
            allow_yes = True
            pair_yes = need_yes
    # Pair completion is only useful if it actually reaches the market.  When
    # enabled, lift the completing leg to the highest maker price that still
    # locks min_edge against the held leg (and against any other live quote).
    # The default stays off so existing arms remain a clean A/B baseline.
    if cfg.get('pair_complete_at_cap'):
        if pair_yes:
            cap = 1 - pair_edge - inn_avg
            if allow_no:
                cap = min(cap, 1 - pair_edge - qn)
            cap = min(cap, ya - tick)
            if cap >= tick:
                if cap > qy:
                    qy = floor_tick(cap, tick)
                elif qy + qn > 1 - pair_edge + 1e-9:
                    qy = floor_tick(cap, tick)
            else:
                # No valid maker price can lock the pair against the held leg.
                allow_yes = False
                pair_yes = 0.0
        if pair_no:
            cap = 1 - pair_edge - iy_avg
            if allow_yes:
                cap = min(cap, 1 - pair_edge - qy)
            cap = min(cap, na - tick)
            if cap >= tick:
                if cap > qn:
                    qn = floor_tick(cap, tick)
                elif qy + qn > 1 - pair_edge + 1e-9:
                    qn = floor_tick(cap, tick)
            else:
                allow_no = False
                pair_no = 0.0
    # A completion leg's real locked edge is measured against the average cost
    # of the inventory it completes, not against the unrelated touch quote on
    # the other side.  Using the touch-pair edge here could reject a risk-free
    # completion (or mis-rank it) whenever the book has a one-tick spread.
    if pair_yes:
        edge = 1 - (inn_avg + qy)
    elif pair_no:
        edge = 1 - (iy_avg + qn)
    else:
        edge = 1 - (qy + qn)
    no_cont_ok = (no_cont_possible and allow_no and
                  (no_cont_max is None or inn_avg <= float(no_cont_max) + 1e-9))
    # Research isolation: when a held leg can be completed, optionally suppress
    # a fresh quote on the original side.  Without this, lifting the completion
    # leg can also let the original side keep quoting at the touch, so the
    # measured P&L is not attributable to pair completion alone.
    if cfg.get('pair_completion_only'):
        if pair_yes and not pair_no:
            allow_no = False
        elif pair_no and not pair_yes:
            allow_yes = False
    if not (pair_yes or pair_no) and edge + 1e-12 < min_edge:
        if no_cont_ok:
            # no_continuation is permission to keep the held-NO side at the
            # touch, not permission to emit a losing two-leg pair.  If the
            # ordinary YES quote is also enabled, its price plus NO can exceed
            # $1 (e.g. 0.728 + 0.274 = 1.002), which would lock a loss if both
            # fill.  Keep the continuation leg and suppress YES.
            allow_yes = False
        elif not (allow_single_leg and (allow_yes != allow_no)):
            return (None, None, 0)
    if pair_yes or pair_no:
        # no_continuation is a one-leg exception.  It must not bypass the
        # loss check for a completion leg plus an ordinary opposite quote
        # (e.g. YES 0.098 + NO 0.904 = 1.002).  Keep the risk-free completion
        # and suppress the ordinary continuation leg.  This uses the touch
        # pair on purpose: the completion's own edge is measured against the
        # held-leg cost above.
        if no_cont_ok and qy + qn > 1 - pair_edge + 1e-9:
            if pair_yes:
                allow_no = False
            elif pair_no:
                allow_yes = False
        if edge < pair_edge - 1e-9:
            return (None, None, 0)
    if not allow_yes and not allow_no: return (None, None, 0)

    # depth available at our price is at least the touch size
    y_sz = min(max_sz, max(min_sz, b.get('yes_bid_sz', 0)))
    n_sz = min(max_sz, max(min_sz, b.get('no_bid_sz', 0)))
    if fixed:
        # C6 variant (reward-eligibility sizing): the touch itself may be
        # thinner than rewardsMinSize, so ignore the depth cap on purpose.
        y_sz = n_sz = int(fixed)
    # rebalance: shrink the leg we are already long.  NOT in fixed (reward-
    # eligibility) mode: halving a rewardsMinSize-sized quote silently makes it
    # score zero, which would corrupt the C6 reward-size experiment (§95).
    if not fixed:
        if iy > inn: y_sz = max(0, int(y_sz * 0.5))
        if inn > iy and not no_cont_ok: n_sz = max(0, int(n_sz * 0.5))
    # Time-tiered sizing: keep the base quote size for long-dated markets but
    # allocate more capital inside the validated near-expiry window.
    late_sz = cfg.get('late_size')
    if (late_sz and not pair_yes and not pair_no and
            b.get('hours_to_end') is not None and
            float(b['hours_to_end']) <= float(cfg.get('late_hours') or 12.0)):
        if allow_yes: y_sz = max(y_sz, int(late_sz))
        if allow_no: n_sz = max(n_sz, int(late_sz))
    mid_sz = cfg.get('mid_size')
    if (mid_sz and not pair_yes and not pair_no and
            b.get('hours_to_end') is not None):
        lo = float(cfg.get('mid_hours_lo') or 9.0)
        hi = float(cfg.get('mid_hours_hi') or 12.0)
        h = float(b['hours_to_end'])
        if lo <= h < hi:
            if allow_yes: y_sz = max(y_sz, int(mid_sz))
            if allow_no: n_sz = max(n_sz, int(mid_sz))
    if pair_yes: y_sz = max(0, min(y_sz, int(pair_yes)))
    if pair_no:  n_sz = max(0, min(n_sz, int(pair_no)))
    # C10: size up the near-certain (>=0.90) leg.  The target desk's fills at
    # 0.9-1.0 have median size 8 vs 5 elsewhere; a bigger favourite quote raises
    # pair completion without adding cheap-leg risk.
    fav_sz = cfg.get('fav_size')
    fav_min = float(cfg.get('fav_size_min') or 0.90)
    if fav_sz:
        if qy >= fav_min: y_sz = max(y_sz, int(fav_sz))
        if qn >= fav_min: n_sz = max(n_sz, int(fav_sz))

    # Long-horizon target data shows a large edge step between NO 0.80-0.90
    # (+4.33c/sh realized) and 0.90-0.95 (+1.46c/sh).  Keep the high-edge band
    # at the larger size while capping the expensive tail; pair-completion
    # quotes are exempt because they reduce, rather than add, naked inventory.
    premium_sz = cfg.get('premium_size')
    if premium_sz:
        premium_min = float(cfg.get('premium_size_min') or 0.90)
        if not pair_yes and qy >= premium_min:
            y_sz = min(y_sz, int(premium_sz))
        if not pair_no and qn >= premium_min:
            n_sz = min(n_sz, int(premium_sz))

    # Optional micro tail above the premium band.  The target's long-horizon
    # 0.92-0.95 sleeve is positive but lower-edge; a minimum-size quote can
    # add capacity without allocating premium size to that tail.
    tail_sz = cfg.get('tail_size')
    if tail_sz:
        tail_min = float(cfg.get('tail_size_min') or 0.92)
        if not pair_yes and qy >= tail_min:
            y_sz = min(y_sz, int(tail_sz))
        if not pair_no and qn >= tail_min:
            n_sz = min(n_sz, int(tail_sz))

    if no_cont_ok and cfg.get('no_continuation_size'):
        n_sz = min(n_sz, int(cfg['no_continuation_size']))

    # Pair-completion size is an inventory hedge, not a fresh position.  Apply
    # this after all ordinary size tiers (fav/premium/tail/late/mid) so a
    # favourite-size rule cannot silently turn 5 hedged shares into 200 naked
    # shares.
    if pair_yes:
        y_sz = min(y_sz, max(0, int(pair_yes)))
    if pair_no:
        n_sz = min(n_sz, max(0, int(pair_no)))

    # ``need_yes`` and ``need_no`` are mutually exclusive by construction.  If
    # a future branch ever violates that invariant, emit neither completion
    # rather than guessing which leg to reprice.
    if pair_yes and pair_no:
        allow_yes = allow_no = False
        pair_yes = pair_no = 0.0

    # Optional research knob: do not always pay the full at-cap completion
    # price.  This is deliberately applied after all ordinary size tiers and
    # after the at-cap branch, so it can only lower a completion bid, never
    # raise an ordinary quote.  The pair edge check is repeated after the
    # interpolation; a sub-tick result fails closed.
    cap_fraction = cfg.get('pair_complete_cap_fraction')
    if cap_fraction is not None and float(cap_fraction) < 1.0:
        if pair_yes:
            cap = 1 - pair_edge - inn_avg
            if allow_no:
                cap = min(cap, 1 - pair_edge - qn)
            cap = min(cap, ya - tick)
            base = ordinary_yes if ordinary_yes >= tick else min(
                floor_tick(b['yes_bid'], tick), cap)
            qy = completion_price(base, cap, cap_fraction, tick)
            if qy < tick or inn_avg + qy > 1 - pair_edge + 1e-12:
                allow_yes = False
                pair_yes = 0.0
        elif pair_no:
            cap = 1 - pair_edge - iy_avg
            if allow_yes:
                cap = min(cap, 1 - pair_edge - qy)
            cap = min(cap, na - tick)
            base = ordinary_no if ordinary_no >= tick else min(
                floor_tick(b['no_bid'], tick), cap)
            qn = completion_price(base, cap, cap_fraction, tick)
            if qn < tick or iy_avg + qn > 1 - pair_edge + 1e-12:
                allow_no = False
                pair_no = 0.0

    # Final invariant: a post-only BUY must be a valid tick price strictly
    # below the ask.  Pair-completion/hedge branches are allowed to re-enable a
    # leg, so check again after every price adjustment.
    if not (math.isfinite(qy) and tick <= qy < ya - 1e-12):
        allow_yes = False; pair_yes = 0.0
    if not (math.isfinite(qn) and tick <= qn < na - 1e-12):
        allow_no = False; pair_no = 0.0
    if pair_yes:
        edge = 1 - (inn_avg + qy)
    elif pair_no:
        edge = 1 - (iy_avg + qn)
    else:
        edge = 1 - (qy + qn)
    yo = dict(side='BUY', token=b['yes_token'], price=qy, size=y_sz) if (y_sz >= min_sz and allow_yes) else None
    no = dict(side='BUY', token=b['no_token'], price=qn, size=n_sz) if (n_sz >= min_sz and allow_no) else None
    return yo, no, edge

def build_quotes(buckets, cfg, inventory=None):
    inventory = inventory or {}
    quotes, skipped = [], 0
    notional = 0.0
    cap = cfg.get('max_notional', 1e9)
    for b in buckets:
        yo, no, edge = quote_bucket(b, cfg, inventory.get(b['conditionId']), b.get('p_yes'))
        if not yo and not no: skipped += 1; continue
        cost = 0.0
        for o in (yo, no):
            if o: cost += o['price'] * o['size']
        if notional + cost > cap: continue
        notional += cost
        quotes.append(dict(conditionId=b['conditionId'], bucket=b['bucket'], edge=edge,
                           yes=yo, no=no))
    return quotes, dict(notional=round(notional, 2), quoted=len(quotes), skipped=skipped)

if __name__ == '__main__':
    import glob
    from pmlib import load_json
    from scan import books as fetch_books, get_events
    fs = sorted(glob.glob('data/snapshots/*.json'))
    snap = load_json(fs[-1])
    cfg = dict(size=20, min_size=5, min_edge=0.01, max_notional=5000, tick=0.001,
               min_vol24=25, max_spread=0.15, mid_tol=0.02)
    # token ids are not in the snapshot; re-read them from gamma
    evs = get_events()
    tok = {}
    for e in evs:
        for m in e.get('markets', []):
            t = m.get('clobTokenIds')
            if not t: continue
            try: t = json.loads(t) if isinstance(t, str) else t
            except Exception: continue
            if len(t) == 2: tok[m['conditionId']] = t
    buckets = []
    for b in snap['buckets']:
        t = tok.get(b['conditionId'])
        if not t: continue
        b = dict(b); b['yes_token'], b['no_token'] = t
        buckets.append(b)
    quotes, meta = build_quotes(buckets, cfg)
    print("config:", cfg)
    print("buckets in:", len(buckets), " quoted:", meta['quoted'], " skipped:", meta['skipped'],
          " notional: $%.0f" % meta['notional'])
    print("\ntop 10 quotes by edge:")
    for q in sorted(quotes, key=lambda z: -z['edge'])[:10]:
        y = q['yes']; n = q['no']
        print(f"  edge {q['edge']*100:5.2f}%  "
              f"Yes {y['price'] if y else '-':>6} x {y['size'] if y else 0:<4} "
              f"No {n['price'] if n else '-':>6} x {n['size'] if n else 0:<4}  {q['bucket'][:20]:<22} {q['conditionId'][:12]}")
