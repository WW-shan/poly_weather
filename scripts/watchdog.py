#!/usr/bin/env python3
"""Keep the tape/desk daemons (and the settlement adjudicator) alive.

A silent daemon death (e.g. the sweeper once crashed on a closed file handle)
stops the authoritative tape without any visible error.  This watchdog checks
every `--interval` seconds that recorder / sweeper / shadow are running and
restarts any that are missing, using the same start_new_session flags so they
survive the parent shell.

  python3 scripts/watchdog.py --interval 60 --minutes 1440
"""
import os, sys, time, subprocess, argparse, signal, fcntl, shutil, json, re, math
import record_h12_start

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
LOCK_PATH = os.path.join(ROOT, '.watchdog.lock')
PREWARM_PATH = os.path.join(ROOT, 'data/state/prewarm_mid_hist.json')
STOP = False
signal.signal(signal.SIGINT, lambda *a: globals().__setitem__('STOP', True))


def child_argv(argv):
    """Run child daemons with the interpreter that owns this watchdog.

    The LaunchAgent environment does not inherit the login shell's PATH.  A
    bare ``python3`` therefore resolved to Apple's 3.9 while the watchdog ran
    under Homebrew 3.11 (observed 2026-10-23), silently changing the runtime
    of every restarted desk.  Keep the command's first element stable across
    launchd/manual starts.
    """
    argv = list(argv)
    if argv and argv[0] == 'python3':
        argv[0] = sys.executable
    return argv


def acquire_lock(path=LOCK_PATH):
    """Return an exclusive lock handle, or None if another watchdog owns it.

    Process-name checks are not enough on macOS: `pgrep` can briefly miss a
    live process and two supervisors then start stateful daemons twice.  The
    lock is the authoritative singleton guard.
    """
    fh = open(path, 'a+')
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    return fh


def visible_daemon_lines(text):
    """Return real daemon lines, excluding pgrep's own command line.

    `pgrep -fl <alternation>` matches itself because the pattern is in its
    argv, which made status.py report a phantom duplicate recorder.
    """
    return [line.strip() for line in (text or '').splitlines()
            if 'scripts/' in line]

# name -> (log file, argv, pgrep pattern).  Patterns must be DISTINCT so that a
# live A/B process never masks a dead one (e.g. the value-gate shadow vs main).
PROCS = {
    'recorder': ('logs_recorder.txt',
                 ['python3', 'scripts/recorder.py', '--minutes', '1440',
                  '--book-every', '120', '--trade-every', '4', '--refresh-every', '1800'],
                 'scripts/recorder.py'),
    'sweeper':  ('logs_sweeper.txt',
                 ['python3', 'scripts/sweeper.py', '--minutes', '1440', '--workers', '4',
                  '--hours', '6', '--refresh-every', '1800'],
                 'scripts/sweeper.py'),
    # Weather probability refresh is deliberately outside shadow.py: calling
    # it from every quote loop stalled all 15 official arms for ~2 min on
    # 2026-10-24 12:02 CST.
    'weather': ('logs_weather.txt',
                ['python3', 'scripts/weather_daemon.py', '--interval', '1200',
                 '--timeout', '900', '--minutes', '1440'],
                'scripts/weather_daemon.py'),
    'shadow':   ('logs_shadow.txt',
                 ['python3', 'scripts/shadow.py', '--minutes', '1440', '--cycle', '90'],
                 # Must match ONLY the canonical main desk.  The old generic
                 # `scripts/shadow.py --minutes` matched every shadow A/B arm,
                 # so when the main desk died the watchdog saw a different arm
                 # and never restarted it (settlement then stalled for hours).
                 'scripts/shadow.py --minutes 1440 --cycle 90'),
    'shadow_vg': ('logs_shadow_vg.txt',
                 ['python3', 'scripts/shadow.py', '--value-gate', '--state-dir', 'data/shadow_vg',
                  '--minutes', '1440', '--cycle', '90'],
                 'scripts/shadow.py --value-gate'),
    # C6 A/B: skip the 12 persistent-negative cities (FINDINGS §89)
    'shadow_nc': ('logs_shadow_nc.txt',
                  ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_nc',
                   '--exclude-cities', 'atlanta,shenzhen,munich,chongqing,ankara,london,'
                   'kuala-lumpur,milan,moscow,karachi,istanbul,seattle',
                   '--minutes', '1440', '--cycle', '90'],
                  'scripts/shadow.py --state-dir data/shadow_nc'),
    # C6 A/B: reward-eligibility sizing (size = rewardsMinSize where a pool is live)
    'shadow_rs': ('logs_shadow_rs.txt',
                  ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_rs',
                   '--reward-size', '--minutes', '1440', '--cycle', '90'],
                  'scripts/shadow.py --state-dir data/shadow_rs'),
    # post-settlement verdict: runs the frozen 4g pipeline the moment each
    # cohort's markets resolve (idles after writing its .done marker)
    'post_settle': ('logs_post_settle.txt',
                    ['python3', 'scripts/post_settle.py', '--watch',
                     '--interval', '1800'],
                    'scripts/post_settle.py'),
    # one-shot OOS runner: exits after writing done.json, so DONE_MARKERS
    # prevents the supervisor from starting it again forever
    'oos_watch': ('data/research/end_horizon/oos_watch_2026-10-25.log',
                  ['python3', 'scripts/oos_watch.py', '--poll', '600'],
                  'scripts/oos_watch.py'),
    # frozen 120h gate runner: polling loop, no terminal marker
    'gate_watch': ('logs_gate_watch.txt',
                   ['python3', 'scripts/gate_watch.py', '--poll', '600'],
                   'scripts/gate_watch.py'),
    # post-verdict finalizer: when a report lands, draft the CONCLUSION
    # fold-in (batch_summary + blocking acceptance + pre-registered branch)
    'finalize_watch': ('logs_finalize.txt',
                       ['python3', 'scripts/finalize_watch.py', '--watch',
                        '--interval', '1200', '--minutes', '1440'],
                       'scripts/finalize_watch.py'),
    # settlement adjudicator: logs the main-vs-value-gate verdict once markets settle
    'adjudicate': ('logs_adjudicate.txt',
                   ['python3', 'scripts/adjudicate.py', '--watch', '--interval', '3600',
                    '--equity-live'],
                   'scripts/adjudicate.py'),
    # C6 variants (FINDINGS §95): contested-only / min_edge 2% / half capital
    'shadow_ct': ('logs_shadow_ct.txt',
                  ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_ct',
                   '--contested-band', '0.15,0.85', '--minutes', '1440', '--cycle', '90'],
                  'scripts/shadow.py --state-dir data/shadow_ct'),
    'shadow_e2': ('logs_shadow_e2.txt',
                  ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_e2',
                   '--min-edge', '0.02', '--minutes', '1440', '--cycle', '90'],
                  'scripts/shadow.py --state-dir data/shadow_e2'),
    'shadow_c1k': ('logs_shadow_c1k.txt',
                   ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_c1k',
                    '--max-exposure', '1000', '--minutes', '1440', '--cycle', '90'],
                   'scripts/shadow.py --state-dir data/shadow_c1k'),
    # Target-address market-type match: its activity sample is 100% highest-
    # temperature; our 3% lowest-temperature slice realized -$90.7.
    'shadow_h': ('logs_shadow_h.txt',
                 ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h',
                  '--highest-only', '--minutes', '1440', '--cycle', '90'],
                 'scripts/shadow.py --state-dir data/shadow_h'),
    # 2x2 completion: highest-only + $5k separates market type from capital.
    'shadow_h5k': ('logs_shadow_h5k.txt',
                   ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h5k',
                    '--highest-only', '--max-exposure', '5000',
                    '--minutes', '1440', '--cycle', '90'],
                   'scripts/shadow.py --state-dir data/shadow_h5k'),
    # User-approved live capital target: $8,000.
    'shadow_c8k': ('logs_shadow_c8k.txt',
                   ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_c8k',
                    '--max-exposure', '8000', '--minutes', '1440', '--cycle', '90'],
                   'scripts/shadow.py --state-dir data/shadow_c8k'),
    # Target-address size match: target mean fill is 5.18 shares vs our 8.8-9.8.
    'shadow_c8s5': ('logs_shadow_c8s5.txt',
                    ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_c8s5',
                     '--max-exposure', '8000', '--size', '5',
                     '--minutes', '1440', '--cycle', '90'],
                    'scripts/shadow.py --state-dir data/shadow_c8s5'),
    # Exact target-address replication: 100% highest-temperature + $8k cap +
    # 5-share quotes (target mean fill 5.18 shares, 4.6 fills/min).
    'shadow_h8s5': ('logs_shadow_h8s5.txt',
                    ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8s5',
                     '--highest-only', '--max-exposure', '8000', '--size', '5',
                     '--minutes', '1440', '--cycle', '90'],
                    'scripts/shadow.py --state-dir data/shadow_h8s5'),
    # Long-horizon target match.  The reference desk's Aug-Oct regime is
    # size~5, 200+ conditions, buys both legs, then MERGE/CONVERSION.  h8s5 is
    # the closest shadow arm and was the only pair-making arm with a positive
    # mark after 33h (+$326).  This variant removes only the YES<0.10 deep
    # tail (6% of target YES notional, but 18% of h8s5 YES fills) while keeping
    # size/breadth/cycle unchanged.  Evaluate on 24h marked net + settled
    # cohort; do not treat the 33h h8s5 sample as proof.
    'shadow_h8s5y10': ('logs_shadow_h8s5y10.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8s5y10',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--min-yes-mid', '0.10', '--minutes', '1440', '--cycle', '90'],
                       'scripts/shadow.py --state-dir data/shadow_h8s5y10'),
    # C42: isolate JOIN vs IMPROVE1 on h8s5.  Historical 24h quote-engine replay
    # (10/20) had join slightly better and more volume: h8s5_i1 -$31 vs
    # h8s5_i0 +$1.  The forward A/B must use the same 90s cycle and no filters.
    'shadow_h8s5j': ('logs_shadow_h8s5j.txt',
                     ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8s5j',
                      '--highest-only', '--max-exposure', '8000', '--size', '5',
                      '--improve', '0', '--minutes', '1440', '--cycle', '90'],
                     'scripts/shadow.py --state-dir data/shadow_h8s5j'),
    # C43: historical 10/20 quote-engine replay found size10 + join + min YES
    # 0.10 at target-level volume: buy $18.8K, fills 7.5K, merge/buy 34.4%,
    # pair cost 0.9649, max inventory $5.3K, total +$156 (one day, no queue).
    # size20 degraded (max inventory $7.3K, merge/buy 32%, total +$46).
    'shadow_h8s10y10j': ('logs_shadow_h8s10y10j.txt',
                         ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8s10y10j',
                          '--highest-only', '--max-exposure', '8000', '--size', '10',
                          '--min-yes-mid', '0.10', '--improve', '0',
                          '--minutes', '1440', '--cycle', '90'],
                         'scripts/shadow.py --state-dir data/shadow_h8s10y10j'),
    # C44: NO-first target match.  min_yes_mid=1.0 blocks YES initiation, but
    # quote_engine's pair-completion exception still buys YES when we already
    # hold NO and the pair is < $1.  Historical 10/20-10/22 replay: NO$ 85.2%-
    # 85.6% (target 83%-86%), buy $14.5K-$18.1K, merge/buy 32.8%-34.0%,
    # merge +$471-$719, but marks made total +$58/-$103/-$396.  Forward A/B only.
    'shadow_h8s10n0j': ('logs_shadow_h8s10n0j.txt',
                        ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8s10n0j',
                         '--highest-only', '--max-exposure', '8000', '--size', '10',
                         '--min-yes-mid', '1.0', '--improve', '0',
                         '--minutes', '1440', '--cycle', '90'],
                        'scripts/shadow.py --state-dir data/shadow_h8s10n0j'),
    # C7 applied to the best execution profile: highest-only + $8k + 5 shares
    # + favourite-leg bid halfway to mid.  Isolates C7 against shadow_h8s5.
    'shadow_h8f50': ('logs_shadow_h8f50.txt',
                     ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8f50',
                      '--highest-only', '--max-exposure', '8000', '--size', '5',
                      '--fav-improve-frac', '0.5',
                      '--minutes', '1440', '--cycle', '90'],
                     'scripts/shadow.py --state-dir data/shadow_h8f50'),
    # C9: re-quote speed.  Target does 7 fills/condition (median) vs our 2 and
    # merges in 176s vs our 418s.  A 30s cycle tracks the touch and re-fills
    # the same market far more often than the 90s default.
    'shadow_h8c30': ('logs_shadow_h8c30.txt',
                     ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8c30',
                      '--highest-only', '--max-exposure', '8000', '--size', '5',
                      '--cycle', '30', '--minutes', '1440'],
                     'scripts/shadow.py --state-dir data/shadow_h8c30'),
    # C10: favourite-leg sizing.  Target fills at 0.9-1.0 have median size 8
    # vs 5 elsewhere; size up the near-certain leg to raise pair completion
    # without adding cheap-leg risk.
    'shadow_h8fs': ('logs_shadow_h8fs.txt',
                    ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fs',
                     '--highest-only', '--max-exposure', '8000', '--size', '5',
                     '--fav-size', '10', '--minutes', '1440', '--cycle', '90'],
                    'scripts/shadow.py --state-dir data/shadow_h8fs'),
    # C11: dead-leg filter.  Our <0.3 cheap legs lose -5..-13c/share in every
    # cohort; skip legs the model puts within 0.08 of 0/1.  This is a narrow
    # risk overlay, NOT a full value gate: it only removes near-certain losers
    # and keeps the symmetric market-making book otherwise intact.
    # C12: match the target desk's hard ceiling -- it trades 0% of shares in
    # buckets whose YES mid is above 0.7.  Quoting high-YES buckets leaves
    # cheap-NO residual (loses whenever the likely bucket wins).
    # C13: dose-response on the insurance leg.  Target's cheap-leg p90 is ~20
    # shares; h8fs uses 10, base uses 5.  Does sizing the >=0.90 leg to 20 lift
    # merge recovery / residual quality toward the target?
    'shadow_h8f20': ('logs_shadow_h8f20.txt',
                     ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8f20',
                      '--highest-only', '--max-exposure', '8000', '--size', '5',
                      '--fav-size', '20', '--minutes', '1440', '--cycle', '90'],
                     'scripts/shadow.py --state-dir data/shadow_h8f20'),
    # C12b: the only profitable entry band in real settlement was YES 0.1-0.3;
    # 0.7-0.9 was -33% ROI.  Restrict quoting to YES mid <= 0.3.
    # C14: composite optimised candidate.  Combine the individually-validated
    # levers: max-YES 0.7 (nearly free, kills toxic cheap-NO tail), fav-size 10
    # (better merge margin), 30s cycle (more turnover).  This is the candidate
    # to compare against h8s5 once it has >=4h steady-state.
    'shadow_h8best': ('logs_shadow_h8best.txt',
                      ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8best',
                       '--highest-only', '--max-exposure', '8000', '--size', '5',
                       '--max-yes-mid', '0.7', '--fav-size', '10',
                       '--cycle', '30', '--minutes', '1440'],
                      'scripts/shadow.py --state-dir data/shadow_h8best'),
    # C14: the target's actual open-position tail is 9,305 YES positions at
    # <0.1 (cost $94.4k, now $1.8k).  h8clean refuses to INITIATE YES below a
    # floor, while still allowing pair completion against an existing NO leg.
    'shadow_h8clean': ('logs_shadow_h8clean.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8clean',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--max-yes-mid', '0.7', '--min-yes-mid', '0.10',
                        '--fav-size', '10', '--cycle', '30', '--minutes', '1440'],
                       'scripts/shadow.py --state-dir data/shadow_h8clean'),
    'shadow_h8clean2': ('logs_shadow_h8clean2.txt',
                        ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8clean2',
                         '--highest-only', '--max-exposure', '8000', '--size', '5',
                         '--max-yes-mid', '0.7', '--min-yes-mid', '0.20',
                         '--fav-size', '10', '--cycle', '30', '--minutes', '1440'],
                        'scripts/shadow.py --state-dir data/shadow_h8clean2'),
    # C15: the only bucket where the target's own open positions are net
    # positive is YES 0.1-0.3 (+$11.1k across 876 positions); <0.1 is -$64.4k.
    # Quote the sweet spot only: NO insurance in <0.1, both legs in 0.1-0.3.
    'shadow_h8sweet': ('logs_shadow_h8sweet.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8sweet',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--min-yes-mid', '0.10', '--max-yes-mid', '0.30',
                        '--cycle', '30', '--minutes', '1440'],
                       'scripts/shadow.py --state-dir data/shadow_h8sweet'),
    'shadow_h8sweetf': ('logs_shadow_h8sweetf.txt',
                        ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8sweetf',
                         '--highest-only', '--max-exposure', '8000', '--size', '5',
                         '--min-yes-mid', '0.10', '--max-yes-mid', '0.30',
                         '--fav-size', '10', '--fav-size-min', '0.70',
                         '--cycle', '30', '--minutes', '1440'],
                        'scripts/shadow.py --state-dir data/shadow_h8sweetf'),
    'shadow_h8fs7': ('logs_shadow_h8fs7.txt',
                     ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fs7',
                      '--highest-only', '--max-exposure', '8000', '--size', '5',
                      '--max-yes-mid', '0.7', '--min-yes-mid', '0.10',
                      '--fav-size', '10', '--fav-size-min', '0.70',
                      '--cycle', '30', '--minutes', '1440'],
                     'scripts/shadow.py --state-dir data/shadow_h8fs7'),
    # C17: target entry edge is +1.94c vs our +0.9~1.3c.  Test joining the
    # touch instead of paying one tick; target likely queues rather than improves.
    'shadow_h8join': ('logs_shadow_h8join.txt',
                      ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8join',
                       '--highest-only', '--max-exposure', '8000', '--size', '5',
                       '--improve', '0', '--cycle', '30', '--minutes', '1440'],
                      'scripts/shadow.py --state-dir data/shadow_h8join'),
    'shadow_h8join7': ('logs_shadow_h8join7.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8join7',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--max-yes-mid', '0.7', '--min-yes-mid', '0.10',
                        '--fav-size', '10', '--fav-size-min', '0.70',
                        '--improve', '0', '--cycle', '30', '--minutes', '1440'],
                       'scripts/shadow.py --state-dir data/shadow_h8join7'),
    # C18: scale the current best clean profile.  h8fs is the first arm with a
    # positive marked net; size 10/20 tests whether the edge survives depth.
    'shadow_h8fs10': ('logs_shadow_h8fs10.txt',
                      ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fs10',
                       '--highest-only', '--max-exposure', '8000', '--size', '10',
                       '--max-yes-mid', '0.7', '--min-yes-mid', '0.10',
                       '--fav-size', '20', '--fav-size-min', '0.70',
                       '--cycle', '30', '--minutes', '1440'],
                      'scripts/shadow.py --state-dir data/shadow_h8fs10'),
    'shadow_h8fs20': ('logs_shadow_h8fs20.txt',
                      ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fs20',
                       '--highest-only', '--max-exposure', '8000', '--size', '20',
                       '--max-yes-mid', '0.7', '--min-yes-mid', '0.10',
                       '--fav-size', '40', '--fav-size-min', '0.70',
                       '--cycle', '30', '--minutes', '1440'],
                      'scripts/shadow.py --state-dir data/shadow_h8fs20'),
    # C19: clean replay says only legs priced >=0.60 have positive per-share
    # settlement P&L; 0.4-0.6 is the worst zone.  Quote the favourite only.
    'shadow_h8fav6': ('logs_shadow_h8fav6.txt',
                      ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6',
                       '--highest-only', '--max-exposure', '8000', '--size', '5',
                       '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                       '--cycle', '30', '--minutes', '1440'],
                      'scripts/shadow.py --state-dir data/shadow_h8fav6'),
    'shadow_h8fav6f': ('logs_shadow_h8fav6f.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6f',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                        '--fav-size', '10', '--fav-size-min', '0.60',
                        '--cycle', '30', '--minutes', '1440'],
                       'scripts/shadow.py --state-dir data/shadow_h8fav6f'),
    'shadow_h8fav7': ('logs_shadow_h8fav7.txt',
                      ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav7',
                       '--highest-only', '--max-exposure', '8000', '--size', '5',
                       '--max-yes-mid', '0.7', '--min-leg-price', '0.70',
                       '--cycle', '30', '--minutes', '1440'],
                      'scripts/shadow.py --state-dir data/shadow_h8fav7'),
    'shadow_h8fav6j': ('logs_shadow_h8fav6j.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6j',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                        '--improve', '0', '--cycle', '30', '--minutes', '1440'],
                       'scripts/shadow.py --state-dir data/shadow_h8fav6j'),
    # C19w: favourite-only with no high-YES cap.  At YES 0.7-1.0 the cheap NO
    # leg is blocked, so the high-YES bucket is no longer toxic; test whether
    # those favourite YES legs add positive carry.
    'shadow_h8fav6w': ('logs_shadow_h8fav6w.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6w',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--min-leg-price', '0.60', '--cycle', '30', '--minutes', '1440'],
                       'scripts/shadow.py --state-dir data/shadow_h8fav6w'),
    # C26: NO-only favourite.  Out-of-sample settle split shows NO legs >=0.60
    # are robustly +EV (early +5.25c / late +4.34c) while YES legs are noise/
    # negative; min-yes-mid 0.99 blocks all YES initiation (pair-completion YES
    # to merge a held NO is still re-enabled).  One-variable A/B vs h8fav6f.
    'shadow_h8fav6n': ('logs_shadow_h8fav6n.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6n',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--min-leg-price', '0.60', '--min-yes-mid', '0.99',
                        '--fav-size', '10', '--fav-size-min', '0.60',
                        '--cycle', '30', '--minutes', '1440'],
                       'scripts/shadow.py --state-dir data/shadow_h8fav6n'),
    # C27: MID-BAND engine.  Target's net-by-bucket attribution (FINDINGS §136)
    # shows the real long-term profit is buying YES 0.1-0.6 (market underprices
    # moderate-probability temperature buckets); deep cheap YES (<0.1) and NO
    # 0.9-1.0 LOSE.  Quote both sides only on buckets whose YES mid is 0.1-0.6.
    'shadow_h8mid': ('logs_shadow_h8mid.txt',
                     ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8mid',
                      '--highest-only', '--max-exposure', '8000', '--size', '5',
                      '--min-mid', '0.10', '--max-yes-mid', '0.60',
                      '--cycle', '30', '--minutes', '1440'],
                     'scripts/shadow.py --state-dir data/shadow_h8mid'),
    # C19g: favourite-only, size up only the >=0.80 (lowest-variance) legs.
    'shadow_h8fav6g': ('logs_shadow_h8fav6g.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6g',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                        '--fav-size', '10', '--fav-size-min', '0.80',
                        '--cycle', '30', '--minutes', '1440'],
                       'scripts/shadow.py --state-dir data/shadow_h8fav6g'),
    # C21: size 8 favourite-only.  Target edge by size is strongest 5-10 and
    # turns negative at 10-20; size 8 should capture most absolute size while
    # staying inside the good bucket.
    'shadow_h8fav6s8': ('logs_shadow_h8fav6s8.txt',
                        ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6s8',
                         '--highest-only', '--max-exposure', '8000', '--size', '8',
                         '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                         '--cycle', '30', '--minutes', '1440'],
                        'scripts/shadow.py --state-dir data/shadow_h8fav6s8'),
    # C22: target's actual matched-pair spread is ~0.40c; our 1.0c min_edge
    # may be skipping profitable pair completions.  Test 0.5c on h8fav6f.
    'shadow_h8fav6f_e5': ('logs_shadow_h8fav6f_e5.txt',
                          ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6f_e5',
                           '--highest-only', '--max-exposure', '8000', '--size', '5',
                           '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                           '--fav-size', '10', '--fav-size-min', '0.60',
                           '--min-edge', '0.005', '--cycle', '30', '--minutes', '1440'],
                          'scripts/shadow.py --state-dir data/shadow_h8fav6f_e5'),
    # C23: join the touch + size 10 favourites.  h8fav6j already showed
    # +1.50c entry edge vs +0.91c for improve=1; this tests the combined arm.
    'shadow_h8fav6jf': ('logs_shadow_h8fav6jf.txt',
                        ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6jf',
                         '--highest-only', '--max-exposure', '8000', '--size', '5',
                         '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                         '--fav-size', '10', '--fav-size-min', '0.60',
                         '--improve', '0', '--cycle', '30', '--minutes', '1440'],
                        'scripts/shadow.py --state-dir data/shadow_h8fav6jf'),
    # C24: pair completion currently sits at the far-away touch.  Lift the
    # cheap completing leg to the highest maker price that still locks 1c
    # against the held favourite.  One-variable A/B against h8fav6f/g.
    'shadow_h8fav6p': ('logs_shadow_h8fav6p.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6p',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                        '--fav-size', '10', '--fav-size-min', '0.60',
                        '--pair-complete-at-cap', '--cycle', '30', '--minutes', '1440'],
                       'scripts/shadow.py --state-dir data/shadow_h8fav6p'),
    'shadow_h8fav6gp': ('logs_shadow_h8fav6gp.txt',
                        ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6gp',
                         '--highest-only', '--max-exposure', '8000', '--size', '5',
                         '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                         '--fav-size', '10', '--fav-size-min', '0.80',
                         '--pair-complete-at-cap', '--cycle', '30', '--minutes', '1440'],
                        'scripts/shadow.py --state-dir data/shadow_h8fav6gp'),
    # C25: target's same-condition p25 refill gap is ~19s.  Test whether a
    # 10s cycle captures the fast refill without changing any quote rule.
    'shadow_h8fav6c10': ('logs_shadow_h8fav6c10.txt',
                         ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6c10',
                          '--highest-only', '--max-exposure', '8000', '--size', '5',
                          '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                          '--fav-size', '10', '--fav-size-min', '0.60',
                          '--cycle', '10', '--minutes', '1440'],
                         'scripts/shadow.py --state-dir data/shadow_h8fav6c10'),
    'shadow_h8y3': ('logs_shadow_h8y3.txt',
                    ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8y3',
                     '--highest-only', '--max-exposure', '8000', '--size', '5',
                     '--max-yes-mid', '0.3', '--minutes', '1440', '--cycle', '90'],
                    'scripts/shadow.py --state-dir data/shadow_h8y3'),
    'shadow_h8y7': ('logs_shadow_h8y7.txt',
                    ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8y7',
                     '--highest-only', '--max-exposure', '8000', '--size', '5',
                     '--max-yes-mid', '0.7', '--minutes', '1440', '--cycle', '90'],
                    'scripts/shadow.py --state-dir data/shadow_h8y7'),
    'shadow_h8dg': ('logs_shadow_h8dg.txt',
                    ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8dg',
                     '--highest-only', '--max-exposure', '8000', '--size', '5',
                     '--min-p-side', '0.08', '--minutes', '1440', '--cycle', '90'],
                    'scripts/shadow.py --state-dir data/shadow_h8dg'),
    # C8: tight-book test.  All-temperature books have pair sum ~0.91 (fake
    # edge); highest-only books are ~0.99.  Isolate whether TIGHTNESS (not the
    # highest-temp label) is the causal filter, which would unlock more volume.
    'shadow_tight': ('logs_shadow_tight.txt',
                     ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_tight',
                      '--max-spread', '0.05', '--minutes', '1440', '--cycle', '90'],
                     'scripts/shadow.py --state-dir data/shadow_tight'),
    # C7: favourite-leg aggressiveness.  Primary desk fills 25% of its orders
    # below 0.10 but only 2% above 0.90; the target desk is 11% / 14.7%.  Bid
    # the >0.5 leg halfway from touch to mid, everything else identical.
    'shadow_f50': ('logs_shadow_f50.txt',
                   ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_f50',
                    '--fav-improve-frac', '0.5', '--minutes', '1440', '--cycle', '90'],
                   'scripts/shadow.py --state-dir data/shadow_f50'),
    # Symmetric-only scaling test: the primary desk is pinned at its $2k cap
    # (inventory ~= $1.9k), so fills are budget-limited.  $5k isolates whether
    # more capital raises fill density / pair completion without changing the
    # signal or the value gate.
    'shadow_c5k': ('logs_shadow_c5k.txt',
                   ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_c5k',
                    '--max-exposure', '5000', '--minutes', '1440', '--cycle', '90'],
                   'scripts/shadow.py --state-dir data/shadow_c5k'),
    # C1 step 2: non-weather (crypto threshold-ladder + friends) read-only
    # shadow desk on its own tape (FINDINGS §94)
    'shadow_nw': ('logs_shadow_nw.txt',
                  ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_nw',
                   '--universe-file', 'data/tape/nonweather_universe.json',
                   '--books-file', 'data/tape/nonweather_books.jsonl',
                   '--empty-books-file', 'data/tape/nonweather_books_empty.jsonl',
                   '--prints-files', 'data/tape/nonweather_trades.jsonl',
                   '--no-weather-gate', '--minutes', '1440', '--cycle', '90'],
                  'scripts/shadow.py --state-dir data/shadow_nw'),
    # C1 step 2: daily cross-category tag scan (persistence watch, FINDINGS §88/§93)
    'scan_tags': ('logs_scan_tags.txt',
                  ['python3', 'scripts/tag_scan_daily.py'],
                  'scripts/tag_scan_daily.py'),
    # daily pre-registration freeze: write-once per UTC date, so a restart or
    # a rerun is harmless; without it future cohorts lose the model-vs-market
    # sample (FINDINGS §78)
    'prereg': ('logs_prereg.txt',
               ['python3', 'scripts/prereg_watch.py', '--minutes', '1440'],
               'scripts/prereg_watch.py'),
    # C28: pair-arb with naked-leg flatten.  Identical to shadow_h8fs7 (the
    # clean pair-making profile) EXCEPT it sells residual naked shares at the
    # touch each cycle instead of holding them to settlement.  This isolates the
    # target desk's dominant failure mode (FINDINGS §139: paired merge +$168K
    # but naked legs -$136K) -- the A/B is h8fs7 (hold) vs h8parb (flatten).
    'shadow_h8parb': ('logs_shadow_h8parb.txt',
                      ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8parb',
                       '--highest-only', '--max-exposure', '8000', '--size', '5',
                       '--max-yes-mid', '0.7', '--min-yes-mid', '0.10',
                       '--fav-size', '10', '--fav-size-min', '0.70',
                       '--flatten-naked', '--flatten-min', '1', '--flatten-grace', '900',
                       '--flatten-max-loss-frac', '0.25',
                       '--cycle', '30', '--minutes', '1440'],
                      'scripts/shadow.py --state-dir data/shadow_h8parb'),
    # C28b: same as h8parb but only flatten CHEAP legs (avg entry <=0.5); HOLD
    # expensive favourites that likely redeem at $1.  Live h8parb flattens NO
    # 0.88/0.94 and forfeits ~$1.13 of likely payout for a $0.06 spread saving,
    # so the entry gate should strictly dominate.  3-way A/B:
    # h8fs7 (hold all) vs h8parb (flatten all) vs h8parb_c (flatten cheap only).
    'shadow_h8parb_c': ('logs_shadow_h8parb_c.txt',
                        ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8parb_c',
                         '--highest-only', '--max-exposure', '8000', '--size', '5',
                         '--max-yes-mid', '0.7', '--min-yes-mid', '0.10',
                         '--fav-size', '10', '--fav-size-min', '0.70',
                         '--flatten-naked', '--flatten-min', '1', '--flatten-grace', '900',
                         '--flatten-max-entry', '0.5', '--flatten-max-loss-frac', '0.25',
                         '--cycle', '30', '--minutes', '1440'],
                        'scripts/shadow.py --state-dir data/shadow_h8parb_c'),
    # C29: complete-or-flatten.  Same clean profile; each cycle first try to
    # COMPLETE a one-sided leg into a risk-free pair by taking the opposite at
    # its ask (when held_avg+ask <= 1-min_edge -> lock merge profit), then
    # flatten whatever is still un-completable after the grace period.  This is
    # the theoretically dominant policy vs pure hold/flatten (FINDINGS 148).
    'shadow_h8comp': ('logs_shadow_h8comp.txt',
                      ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8comp',
                       '--highest-only', '--max-exposure', '8000', '--size', '5',
                       '--max-yes-mid', '0.7', '--min-yes-mid', '0.10',
                       '--fav-size', '10', '--fav-size-min', '0.70',
                       '--complete-naked',
                       '--flatten-naked', '--flatten-min', '1', '--flatten-grace', '900',
                       '--flatten-max-loss-frac', '0.25',
                       '--cycle', '30', '--minutes', '1440'],
                      'scripts/shadow.py --state-dir data/shadow_h8comp'),
    # C30: scale the current front-runner (favourite-only h8fav6f) up to
    # rewardsMinSize on the favourite leg (fav-size 20 >= 20) -- tests whether
    # the +5-6c/share merge edge survives larger size (absolute profit 2x) and
    # sets up the reward-capture upside that the target (size 5) forfeits.
    'shadow_h8fav6f20': ('logs_shadow_h8fav6f20.txt',
                         ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6f20',
                          '--highest-only', '--max-exposure', '8000', '--size', '5',
                          '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                          '--fav-size', '20', '--fav-size-min', '0.60',
                          '--cycle', '30', '--minutes', '1440'],
                         'scripts/shadow.py --state-dir data/shadow_h8fav6f20'),
    # C31: the same favourite-only book, but only in the last 6h before close.
    # Tape hold-to-settlement: favourite 0.7-0.8 bought at ask is -1.6c at 12h
    # but +6.4c at 6h (and +6.7c at 3h); maker-at-bid is positive at every
    # horizon.  One-variable A/B against h8fav6f (all-day quoting).
    'shadow_h8fav6h6': ('logs_shadow_h8fav6h6.txt',
                        ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav6h6',
                         '--highest-only', '--max-exposure', '8000', '--size', '5',
                         '--max-yes-mid', '0.7', '--min-leg-price', '0.60',
                         '--fav-size', '10', '--fav-size-min', '0.60',
                         '--max-hours-to-end', '6',
                         '--cycle', '30', '--minutes', '1440'],
                        'scripts/shadow.py --state-dir data/shadow_h8fav6h6'),
    # C32: clean closed single-leg data says NO 0.85-0.95 is the sweet spot
    # (+6..+8.9c/sh settlement edge) while 0.60-0.70 is negative.  This arm
    # quotes only >=0.85 favourites (NO side, because max_yes_mid 0.7 blocks
    # high-YES buckets) to test whether a higher floor beats h8fav6f.
    'shadow_h8fav85': ('logs_shadow_h8fav85.txt',
                       ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav85',
                        '--highest-only', '--max-exposure', '8000', '--size', '5',
                        '--max-yes-mid', '0.7', '--min-leg-price', '0.85',
                        '--fav-size', '10', '--fav-size-min', '0.85',
                        '--cycle', '30', '--minutes', '1440'],
                       'scripts/shadow.py --state-dir data/shadow_h8fav85'),
    # C33: the clean-data sweet spot is 0.85-0.95 (+8.85c at 0.85-0.90,
    # +6.10c at 0.90-0.95) while 0.95-1.00 is only +2.67c.  Cap initiation
    # at 0.95 and compare directly with h8fav85 (uncapped).
    'shadow_h8fav8595': ('logs_shadow_h8fav8595.txt',
                         ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav8595',
                          '--highest-only', '--max-exposure', '8000', '--size', '5',
                          '--max-yes-mid', '0.7', '--min-leg-price', '0.85',
                          '--max-leg-price', '0.95',
                          '--fav-size', '10', '--fav-size-min', '0.85',
                          '--cycle', '30', '--minutes', '1440'],
                         'scripts/shadow.py --state-dir data/shadow_h8fav8595'),
    # C34: tape band scan says 0.80-0.95 is the broad sweet spot (12h bid
    # +5.1c/+9.7c/+4.8c across 0.80-0.85/0.85-0.90/0.90-0.95) while 0.95+
    # is +0.5c.  Compare against h8fav85 (0.85+) and h8fav8595 (0.85-0.95).
    'shadow_h8fav8095': ('logs_shadow_h8fav8095.txt',
                         ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav8095',
                          '--highest-only', '--max-exposure', '8000', '--size', '5',
                          '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                          '--max-leg-price', '0.95',
                          '--fav-size', '10', '--fav-size-min', '0.80',
                          '--cycle', '30', '--minutes', '1440'],
                         'scripts/shadow.py --state-dir data/shadow_h8fav8095'),
    # C35: conservative fill_model settlement edge rises with price inside the
    # band: 0.80-0.85 +1.03c, 0.85-0.90 +1.81c, 0.90-0.95 +2.26c.  Isolate
    # the 0.90-0.95 slice; 0.95+ is separately known to collapse to +0.2c.
    'shadow_h8fav9095': ('logs_shadow_h8fav9095.txt',
                         ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav9095',
                          '--highest-only', '--max-exposure', '8000', '--size', '5',
                          '--max-yes-mid', '0.7', '--min-leg-price', '0.90',
                          '--max-leg-price', '0.95',
                          '--fav-size', '10', '--fav-size-min', '0.90',
                          '--cycle', '30', '--minutes', '1440'],
                         'scripts/shadow.py --state-dir data/shadow_h8fav9095'),
    # C36: best band + later entry.  0.90-0.95 already has the best conservative
    # settlement edge and lowest drift; 6h entry lifts turnover from 0.74 to
    # ~0.91 turns/day.  Only quotes 14:00-20:00 CST.
    'shadow_h8fav9095h6': ('logs_shadow_h8fav9095h6.txt',
                           ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav9095h6',
                            '--highest-only', '--max-exposure', '8000', '--size', '5',
                            '--max-yes-mid', '0.7', '--min-leg-price', '0.90',
                            '--max-leg-price', '0.95', '--max-hours-to-end', '6',
                            '--fav-size', '10', '--fav-size-min', '0.90',
                            '--cycle', '30', '--minutes', '1440'],
                           'scripts/shadow.py --state-dir data/shadow_h8fav9095h6'),
    # C37: feature study on 5-day tape: 0.90-0.95 + 3h NO-mid stable within
    # +/-1c + NO spread <2c = +6.32c/sh in both halves (A +6.31c, B +6.33c),
    # 99.75% win, 18,299 shares.  Needs a 3h warm-up before it quotes.
    'shadow_h8fav9095s3t': ('logs_shadow_h8fav9095s3t.txt',
                            ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav9095s3t',
                             '--highest-only', '--max-exposure', '8000', '--size', '5',
                             '--max-yes-mid', '0.7', '--min-leg-price', '0.90',
                             '--max-leg-price', '0.95',
                             '--stable-3h', '0.01', '--max-no-spread', '0.02', '--prewarm-mid',
                             '--fav-size', '10', '--fav-size-min', '0.90',
                             '--cycle', '30', '--minutes', '1440'],
                            'scripts/shadow.py --state-dir data/shadow_h8fav9095s3t'),
    # C38: print-size study: <10sh edge only +1.87c, 10-20 +6.02c, 20-50
    # +7.13c, 50-100 +7.55c.  Size 10 misses the high-edge large prints.
    # 0.85-0.95 stable+tight at size 30 => ~$121/day, size 45 => ~$151/day.
    'shadow_h8fav8595s3t30': ('logs_shadow_h8fav8595s3t30.txt',
                              ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav8595s3t30',
                               '--highest-only', '--max-exposure', '8000', '--size', '30',
                               '--max-yes-mid', '0.7', '--min-leg-price', '0.85',
                               '--max-leg-price', '0.95',
                               '--stable-3h', '0.01', '--max-no-spread', '0.02', '--prewarm-mid',
                               '--fav-size', '30', '--fav-size-min', '0.85',
                               '--cycle', '30', '--minutes', '1440'],
                              'scripts/shadow.py --state-dir data/shadow_h8fav8595s3t30'),
    # C39: nontoxic+tight has ~4x the fills of stable3+tight.  At size 15 the
    # capped capacity is ~$183/day vs stable3 size30 ~$121/day.  Lower per-share
    # edge (~4.8c vs 6.3c) but much higher capacity; 0.85-0.95 band.
    'shadow_h8fav8595nt15': ('logs_shadow_h8fav8595nt15.txt',
                             ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav8595nt15',
                              '--highest-only', '--max-exposure', '8000', '--size', '15',
                              '--max-yes-mid', '0.7', '--min-leg-price', '0.85',
                              '--max-leg-price', '0.95',
                              '--nontoxic', '--max-no-spread', '0.02', '--prewarm-mid',
                              '--fav-size', '15', '--fav-size-min', '0.85',
                              '--cycle', '30', '--minutes', '1440'],
                             'scripts/shadow.py --state-dir data/shadow_h8fav8595nt15'),
    # C40: threshold scan: |3h mom|<=3c is better than <=1c (more fills, higher
    # edge).  1,307 fills, +6.69c, A +6.02/B +7.38, 98.5% win, 8/8 days
    # positive.  Corrected capacity (actual 7.9d span, capped quote size):
    # size15 ~$123/day, size30 ~$191/day; the old $194/day used /5 days.
    'shadow_h8fav8595m3t15': ('logs_shadow_h8fav8595m3t15.txt',
                              ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav8595m3t15',
                               '--highest-only', '--max-exposure', '8000', '--size', '15',
                               '--max-yes-mid', '0.7', '--min-leg-price', '0.85',
                               '--max-leg-price', '0.95',
                               '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                               '--fav-size', '15', '--fav-size-min', '0.85',
                               '--cycle', '30', '--minutes', '1440'],
                              'scripts/shadow.py --state-dir data/shadow_h8fav8595m3t15'),
    # C41: same +/-3c filter at size 30.  Signal-time coverage is 97.9%
    # (m3_coverage), so the old 18-quote coverage caveat was wrong; the binding
    # constraint is print size / queue, not quote-slot count.
    'shadow_h8fav8595m3t30': ('logs_shadow_h8fav8595m3t30.txt',
                              ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav8595m3t30',
                               '--highest-only', '--max-exposure', '8000', '--size', '30',
                               '--max-yes-mid', '0.7', '--min-leg-price', '0.85',
                               '--max-leg-price', '0.95',
                               '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                               '--fav-size', '30', '--fav-size-min', '0.85',
                               '--cycle', '30', '--minutes', '1440'],
                              'scripts/shadow.py --state-dir data/shadow_h8fav8595m3t30'),
    # C41b: size 45 upper-capacity probe.  m3_coverage caps each print at the
    # real quote size: size45 = 3,776 sh/d, $3.45K cost/d, +6.96c upper-bound
    # (full-fill) vs size30 3,117 sh/d.  This is an execution probe, not a
    # promise of $263/day: queue loss and adverse selection are not modeled.
    'shadow_h8fav8595m3t45': ('logs_shadow_h8fav8595m3t45.txt',
                              ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav8595m3t45',
                               '--highest-only', '--max-exposure', '8000', '--size', '45',
                               '--max-yes-mid', '0.7', '--min-leg-price', '0.85',
                               '--max-leg-price', '0.95',
                               '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                               '--fav-size', '45', '--fav-size-min', '0.85',
                               '--cycle', '30', '--minutes', '1440'],
                              'scripts/shadow.py --state-dir data/shadow_h8fav8595m3t45'),
    # C41c: join the touch instead of paying one tick above it.  Historical
    # nine-day m3 replay: join +$486 vs improve1 +$459 over seven settled days;
    # target execution is also predominantly at/below bid (FINDINGS 244/246).
    'shadow_h8fav8595m3t45j': ('logs_shadow_h8fav8595m3t45j.txt',
                               ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav8595m3t45j',
                                '--highest-only', '--max-exposure', '8000', '--size', '45',
                                '--max-yes-mid', '0.7', '--min-leg-price', '0.85',
                                '--max-leg-price', '0.95', '--improve', '0',
                                '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                                '--fav-size', '45', '--fav-size-min', '0.85',
                                '--cycle', '30', '--minutes', '1440'],
                               'scripts/shadow.py --state-dir data/shadow_h8fav8595m3t45j'),
    # C41d: queue-aware capacity probe.  In the nine-day FIFO replay size100
    # improve1 beats size45 (10-19: +$141 vs +$89) while peak inventory stays
    # ~$4.3K, so 100 shares per print is the next live fill-rate test.
    'shadow_h8fav8595m3t100': ('logs_shadow_h8fav8595m3t100.txt',
                               ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav8595m3t100',
                                '--highest-only', '--max-exposure', '8000', '--size', '100',
                                '--max-yes-mid', '0.7', '--min-leg-price', '0.85',
                                '--max-leg-price', '0.95',
                                '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                                '--fav-size', '100', '--fav-size-min', '0.85',
                                '--cycle', '30', '--minutes', '1440'],
                               'scripts/shadow.py --state-dir data/shadow_h8fav8595m3t100'),
    # C41e: queue-aware band/coverage sweep.  0.80-0.95 adds lower-NO
    # conditions that are still positive in the target residual profile;
    # size200 was the capacity maximum before FIFO returns plateaued.
    'shadow_h8fav8095m3t200': ('logs_shadow_h8fav8095m3t200.txt',
                               ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8fav8095m3t200',
                                '--highest-only', '--max-exposure', '8000', '--size', '200',
                                '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                '--max-leg-price', '0.95',
                                '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                                '--fav-size', '200', '--fav-size-min', '0.80',
                                '--cycle', '30', '--minutes', '1440'],
                               'scripts/shadow.py --state-dir data/shadow_h8fav8095m3t200'),
    # C45: FIFO ladder sweep on five fully-settled days.  NO 0.75-0.95,
    # stable3h<=3c, NO spread<2c, size200, 3 extra deeper levels:
    # +$718 / $15.67K buys / 4.58% / max inventory $3.70K.  Target execution
    # audit says 29.5% of its buys print below the touch, so this is the first
    # arm that tests the missing execution mechanism directly.
    'shadow_h8l3_7595': ('logs_shadow_h8l3_7595.txt',
                         ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l3_7595',
                          '--highest-only', '--max-exposure', '8000', '--size', '200',
                          '--max-yes-mid', '0.7', '--min-leg-price', '0.75',
                          '--max-leg-price', '0.95',
                          '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                          '--fav-size', '200', '--fav-size-min', '0.75', '--ladder', '3',
                          '--cycle', '30', '--minutes', '1440'],
                         'scripts/shadow.py --state-dir data/shadow_h8l3_7595'),
    # Same candidate with the target-like 6-48h entry window.  History was
    # +$666 vs +$718 all-hours; keep both to see whether the extra all-hours
    # fills are repeatable or a late-tail artifact.
    'shadow_h8l3_7595h': ('logs_shadow_h8l3_7595h.txt',
                          ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l3_7595h',
                           '--highest-only', '--max-exposure', '8000', '--size', '200',
                           '--max-yes-mid', '0.7', '--min-leg-price', '0.75',
                           '--max-leg-price', '0.95', '--min-hours-to-end', '6',
                           '--max-hours-to-end', '48',
                           '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                           '--fav-size', '200', '--fav-size-min', '0.75', '--ladder', '3',
                           '--cycle', '30', '--minutes', '1440'],
                          'scripts/shadow.py --state-dir data/shadow_h8l3_7595h'),
    # Band control: drop the 0.75-0.80 slice.  History +$606 vs +$718.
    'shadow_h8l3_8095': ('logs_shadow_h8l3_8095.txt',
                         ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l3_8095',
                          '--highest-only', '--max-exposure', '8000', '--size', '200',
                          '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                          '--max-leg-price', '0.95',
                          '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                          '--fav-size', '200', '--fav-size-min', '0.80', '--ladder', '3',
                          '--cycle', '30', '--minutes', '1440'],
                         'scripts/shadow.py --state-dir data/shadow_h8l3_8095'),
    # C47: target-sized ladder replay.  Unlike C45/C46, do NOT force every
    # favorite leg to 200 shares: quote size follows recorded touch depth,
    # capped at 200.  This matches the historical FIFO replay and the target's
    # 5-share median.  With NO 0.80-0.95, stable<=3c, spread<2c, ladder3:
    # normal FIFO +$606/$14.5K; 2x queue-depth stress +$443/$11.1K (4 pos/1 neg,
    # max inventory $2.5K).  This is the long-horizon primary; forced-size arms
    # remain high-capacity controls, not the baseline.
    'shadow_h8l3n_8095': ('logs_shadow_h8l3n_8095.txt',
                          ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l3n_8095',
                           '--highest-only', '--max-exposure', '8000', '--size', '200',
                           '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                           '--max-leg-price', '0.95',
                           '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                           '--ladder', '3', '--cycle', '30', '--minutes', '1440'],
                          'scripts/shadow.py --state-dir data/shadow_h8l3n_8095'),
    # Same as C47 with the 0.75 lower band, as a direct band A/B under the
    # target-sized execution model.  The long-horizon target data does not
    # support 0.75 as the core band, so this is a control only.
    'shadow_h8l3n_7595': ('logs_shadow_h8l3n_7595.txt',
                          ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l3n_7595',
                           '--highest-only', '--max-exposure', '8000', '--size', '200',
                           '--max-yes-mid', '0.7', '--min-leg-price', '0.75',
                           '--max-leg-price', '0.95',
                           '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                           '--ladder', '3', '--cycle', '30', '--minutes', '1440'],
                          'scripts/shadow.py --state-dir data/shadow_h8l3n_7595'),
    # C48: capacity dose-response, aligned with the historical replay.  Five
    # fully settled windows, NO 0.80-0.95, stable<=3c, spread<2c, ladder3:
    # fav-size 50  normal +$1,395 / 2x queue +$1,087 / maxinv ~$5.0K
    # fav-size 100 normal +$1,843 / 2x queue +$1,498 / 3x queue +$1,201
    #              and 3x maxinv $5.39K -> balanced capacity candidate.
    # fav-size 200 normal +$2,149 / 2x queue +$1,988 but maxinv $6.9-7.5K.
    # These arms test whether the dose survives real forward fills.
    # Long-term risk ladder, all at the same $7.5K cap and with the live
    # all-level ladder budget (base rungs first).  Five fully settled windows
    # (10-14..19, book-age 300s, FIFO improve1, ladder3):
    #   size50  +$947 / 24,534 sh / 3.86c, 4/5 pos, maxevent $511
    #   size100 +$1,415 / 32,341 sh / 4.38c, 5/5 pos, maxevent $687
    #   size200 +$1,330 / 35,910 sh / 3.70c, 3/5 pos (dominated)
    #   size300 +$1,596 / 36,310 sh / 4.40c, 4/5 pos, maxevent $1,054
    # 10x FIFO queue: size100 3.90c (3/5), size300 4.57c (4/5).  Keep all
    # three as forward controls; do not pick the long-term winner from 5 days.
    'shadow_h8l3f50_8095': ('logs_shadow_h8l3f50_8095.txt',
                            ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l3f50_8095',
                             '--highest-only', '--max-exposure', '7500', '--size', '50',
                             '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                             '--max-leg-price', '0.95',
                             '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                             '--fav-size', '50', '--fav-size-min', '0.80',
                             '--premium-size', '25', '--premium-size-min', '0.90',
                             '--ladder', '3', '--ladder-budget', '--book-keep', '300',
                             '--cycle', '30', '--minutes', '1440'],
                            'scripts/shadow.py --state-dir data/shadow_h8l3f50_8095'),
    # Defensive research arm: strict six-window improve1 size20 is 3.79c/sh,
    # 5/6 positive, maxevent $260.  It stays an observation arm because the
    # size20 join variant (below) is the cleaner risk-adjusted candidate.
    'shadow_h8l3f20_8095': ('logs_shadow_h8l3f20_8095.txt',
                            ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l3f20_8095',
                             '--highest-only', '--max-exposure', '7500', '--size', '20',
                             '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                             '--max-leg-price', '0.95',
                             '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                             '--fav-size', '20', '--fav-size-min', '0.80',
                             '--premium-size', '10', '--premium-size-min', '0.90',
                             '--ladder', '3', '--ladder-budget', '--book-keep', '300',
                             '--cycle', '30', '--minutes', '1440'],
                            'scripts/shadow.py --state-dir data/shadow_h8l3f20_8095'),
    # Execution A/B: join the touch instead of improving one tick.  Strict six
    # settled windows, size100: normal 4.07c, 10x FIFO 7.89c, maxevent $687.
    # Lower absolute volume than improve1, but much better queue-stress edge.
    'shadow_h8l3j100_8095': ('logs_shadow_h8l3j100_8095.txt',
                             ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l3j100_8095',
                              '--highest-only', '--max-exposure', '7500', '--size', '100',
                              '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                              '--max-leg-price', '0.95',
                              '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                              '--fav-size', '100', '--fav-size-min', '0.80',
                              '--premium-size', '50', '--premium-size-min', '0.90',
                              '--improve', '0', '--ladder', '3', '--ladder-budget',
                              '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
                             'scripts/shadow.py --state-dir data/shadow_h8l3j100_8095'),
    # Execution A/B: small-size join.  Strict six settled windows with sticky
    # FIFO: size20 3.93c normal / 6.58c at 10x depth, maxevent $250; size100
    # join 4.07c / 7.89c, maxevent $687.  This arm tests the lower-risk point
    # forward; the size100 join arm above tests absolute capacity.
    'shadow_h8l3j20_8095': ('logs_shadow_h8l3j20_8095.txt',
                            ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l3j20_8095',
                             '--highest-only', '--max-exposure', '7500', '--size', '20',
                             '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                             '--max-leg-price', '0.95',
                             '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                             '--fav-size', '20', '--fav-size-min', '0.80',
                             '--premium-size', '10', '--premium-size-min', '0.90',
                             '--improve', '0', '--ladder', '3', '--ladder-budget',
                             '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
                            'scripts/shadow.py --state-dir data/shadow_h8l3j20_8095'),
    # Time-to-end A/B: the full-horizon live arm earns only 3.51c on six
    # settled entry windows, while the subset that expires within 12h earns
    # 6.49c (sticky FIFO; 2x queue 7.46c; 5/7 and 6/7 positive respectively).
    # Keep the existing arms unchanged; these two arms test whether the
    # near-expiry edge survives live queue and fill selection.
    'shadow_h12j100_8095': ('logs_shadow_h12j100_8095.txt',
                            ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12j100_8095',
                             '--highest-only', '--max-exposure', '7500', '--size', '100',
                             '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                             '--max-leg-price', '0.95',
                             '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                             '--fav-size', '100', '--fav-size-min', '0.80',
                             '--premium-size', '50', '--premium-size-min', '0.90',
                             '--improve', '0', '--ladder', '3', '--ladder-budget',
                             '--book-keep', '300', '--max-hours-to-end', '12',
                             '--cycle', '30', '--minutes', '1440'],
                            'scripts/shadow.py --state-dir data/shadow_h12j100_8095'),
    'shadow_h12j20_8095': ('logs_shadow_h12j20_8095.txt',
                           ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12j20_8095',
                            '--highest-only', '--max-exposure', '7500', '--size', '20',
                            '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                            '--max-leg-price', '0.95',
                            '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                            '--fav-size', '20', '--fav-size-min', '0.80',
                            '--premium-size', '10', '--premium-size-min', '0.90',
                            '--improve', '0', '--ladder', '3', '--ladder-budget',
                            '--book-keep', '300', '--max-hours-to-end', '12',
                            '--cycle', '30', '--minutes', '1440'],
                           'scripts/shadow.py --state-dir data/shadow_h12j20_8095'),
    # Capacity A/B: the 4c NO-spread variant at size300 is the first local
    # seven-window replay to beat the target's +$1,495 net: +$1,569 / 39,540
    # shares / 3.97c / 6-of-7, maxevent $1,002.  It is intentionally a
    # separate forward arm because it does not meet the 4.0c 120h gate yet.
    'shadow_h12s4j300_8095': ('logs_shadow_h12s4j300_8095.txt',
                              ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12s4j300_8095',
                               '--highest-only', '--max-exposure', '7500', '--size', '300',
                               '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                               '--max-leg-price', '0.95',
                               '--stable-3h', '0.03', '--max-no-spread', '0.04', '--prewarm-mid',
                               '--fav-size', '300', '--fav-size-min', '0.80',
                               '--premium-size', '100', '--premium-size-min', '0.90',
                               '--improve', '0', '--ladder', '3', '--ladder-budget',
                               '--book-keep', '300', '--max-hours-to-end', '12',
                               '--cycle', '30', '--minutes', '1440'],
                              'scripts/shadow.py --state-dir data/shadow_h12s4j300_8095'),
    # Risk A/B: cap correlated city-date event inventory at $500.  Seven
    # windows: +$1,580 / 38,452 shares / 4.11c / 6-of-7, maxevent $500.
    # cap300 is too tight (3.58c); cap600 is +$1,565 / 4.02c.  Keep both the
    # uncapped and capped arms until forward fills decide.
    'shadow_h12s4j300c500_8095': ('logs_shadow_h12s4j300c500_8095.txt',
                                  ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12s4j300c500_8095',
                                   '--highest-only', '--max-exposure', '7500', '--size', '300',
                                   '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                   '--max-leg-price', '0.95',
                                   '--stable-3h', '0.03', '--max-no-spread', '0.04', '--prewarm-mid',
                                   '--fav-size', '300', '--fav-size-min', '0.80',
                                   '--premium-size', '100', '--premium-size-min', '0.90',
                                   '--improve', '0', '--ladder', '3', '--ladder-budget',
                                   '--book-keep', '300', '--max-hours-to-end', '12',
                                   '--max-event-exposure', '500',
                                   '--cycle', '30', '--minutes', '1440'],
                                  'scripts/shadow.py --state-dir data/shadow_h12s4j300c500_8095'),
    # Time-to-end A/B discovered from the candidate's own fills: the last
    # three hours were -2.56c/share, while 3-12h carried the edge.  Seven
    # windows with min-hours-to-end=3 and the $500 event cap: +$1,724 /
    # 33,011 shares / 5.22c / 6-of-7; 2x queue +$1,306 / 5.36c / 6-of-7.
    # This arm differs from c500 only by the 3h floor.
    'shadow_h12s4j300m3c500_8095': ('logs_shadow_h12s4j300m3c500_8095.txt',
                                    ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12s4j300m3c500_8095',
                                     '--highest-only', '--max-exposure', '7500', '--size', '300',
                                     '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                     '--max-leg-price', '0.95',
                                     '--stable-3h', '0.03', '--max-no-spread', '0.04', '--prewarm-mid',
                                     '--fav-size', '300', '--fav-size-min', '0.80',
                                     '--premium-size', '100', '--premium-size-min', '0.90',
                                     '--improve', '0', '--ladder', '3', '--ladder-budget',
                                     '--book-keep', '300', '--min-hours-to-end', '3',
                                     '--max-hours-to-end', '12',
                                     '--max-event-exposure', '500',
                                     '--cycle', '30', '--minutes', '1440'],
                                    'scripts/shadow.py --state-dir data/shadow_h12s4j300m3c500_8095'),
    # Capacity point under the same 3h floor: size200 / premium67 beat size300
    # on both absolute and unit edge.  Seven windows: +$1,791 / 31,566 shares /
    # 5.67c / 6-of-7; 2x FIFO +$1,397 / 5.99c / 6-of-7; 5x +$890 / 6.96c /
    # 5-of-7.  Keep size300 as the capacity A/B.
    'shadow_h12s4j200m3c500_8095': ('logs_shadow_h12s4j200m3c500_8095.txt',
                                    ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12s4j200m3c500_8095',
                                     '--highest-only', '--max-exposure', '7500', '--size', '200',
                                     '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                     '--max-leg-price', '0.95',
                                     '--stable-3h', '0.03', '--max-no-spread', '0.04', '--prewarm-mid',
                                     '--fav-size', '200', '--fav-size-min', '0.80',
                                     '--premium-size', '67', '--premium-size-min', '0.90',
                                     '--improve', '0', '--ladder', '3', '--ladder-budget',
                                     '--book-keep', '300', '--min-hours-to-end', '3',
                                     '--max-hours-to-end', '12',
                                     '--max-event-exposure', '500',
                                     '--cycle', '30', '--minutes', '1440'],
                                    'scripts/shadow.py --state-dir data/shadow_h12s4j200m3c500_8095'),
    # Long-horizon target evidence says the durable clean-NO band is 0.80-0.90
    # (+3.98c realized over six months), not 0.90-0.95 (+0.92c).  The same
    # size200/min3/cap500 rule restricted to 0.80-0.90 earned +$1,248 /
    # 18,400 shares / 6.78c / 6-of-7, and +$48 / 420 / 11.43c on the
    # independent 10-13 pre-window.  This arm tests whether dropping the
    # premium tail improves forward unit edge and consistency.
    'shadow_h12s4j200m3c500_8090': ('logs_shadow_h12s4j200m3c500_8090.txt',
                                     ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12s4j200m3c500_8090',
                                      '--highest-only', '--max-exposure', '7500', '--size', '200',
                                      '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                      '--max-leg-price', '0.90',
                                      '--stable-3h', '0.03', '--max-no-spread', '0.04', '--prewarm-mid',
                                      '--fav-size', '200', '--fav-size-min', '0.80',
                                      '--improve', '0', '--ladder', '3', '--ladder-budget',
                                      '--book-keep', '300', '--min-hours-to-end', '3',
                                      '--max-hours-to-end', '12',
                                      '--max-event-exposure', '500',
                                      '--cycle', '30', '--minutes', '1440'],
                                     'scripts/shadow.py --state-dir data/shadow_h12s4j200m3c500_8090'),
    # Queue-realistic twin of s200m3c500.  The historical +$1,791 uses
    # --queue --sticky (FIFO depth at the touch); the seven original h12 arms
    # have no queue model and are therefore an upper bound.  This arm is the
    # one that should authorize a live probe; it starts independently when its
    # first nonzero quote appears.
    'shadow_h12q200m3c500_8095': ('logs_shadow_h12q200m3c500_8095.txt',
                                   ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12q200m3c500_8095',
                                    '--highest-only', '--max-exposure', '7500', '--size', '200',
                                    '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                    '--max-leg-price', '0.95',
                                    '--stable-3h', '0.03', '--max-no-spread', '0.04', '--prewarm-mid',
                                    '--fav-size', '200', '--fav-size-min', '0.80',
                                    '--premium-size', '67', '--premium-size-min', '0.90',
                                    '--improve', '0', '--ladder', '3', '--ladder-budget',
                                    '--book-keep', '300', '--min-hours-to-end', '3',
                                    '--max-hours-to-end', '12',
                                    '--max-event-exposure', '500',
                                    '--queue', '--queue-mult', '1', '--sticky',
                                    '--cycle', '30', '--minutes', '1440'],
                                   'scripts/shadow.py --state-dir data/shadow_h12q200m3c500_8095'),
    # Queue-position filter discovered in the seven-window replay: skip a join
    # quote when the recorded touch has more than 100 shares ahead.  Seven
    # windows: +$1,837 / 29,089 shares / 6.32c / 7-of-7, top event 5.8%,
    # top-5 events 23.2%; 2x FIFO +$1,430 / 6.49c, 5x +$827 / 6.70c.  The
    # independent 10-13 pre-window was unchanged (+$40 / 456 shares), so this
    # is a pre-registered forward A/B, not a PASS on the historical sample.
    'shadow_h12q200m3c500d100_8095': ('logs_shadow_h12q200m3c500d100_8095.txt',
                                      ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12q200m3c500d100_8095',
                                       '--highest-only', '--max-exposure', '7500', '--size', '200',
                                       '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                       '--max-leg-price', '0.95',
                                       '--stable-3h', '0.03', '--max-no-spread', '0.04', '--prewarm-mid',
                                       '--fav-size', '200', '--fav-size-min', '0.80',
                                       '--premium-size', '67', '--premium-size-min', '0.90',
                                       '--improve', '0', '--ladder', '3', '--ladder-budget',
                                       '--book-keep', '300', '--min-hours-to-end', '3',
                                       '--max-hours-to-end', '12',
                                       '--max-event-exposure', '500',
                                       '--queue', '--queue-mult', '1', '--sticky',
                                       '--max-touch-depth', '100',
                                       '--cycle', '30', '--minutes', '1440'],
                                      'scripts/shadow.py --state-dir data/shadow_h12q200m3c500d100_8095'),
    # Independent low-capacity hedge candidate.  q200 NO initiation is
    # unchanged; the 3c min-edge rejects thin two-leg books before the passive
    # YES completion can fire.  Eight-window q5 +$381 / 4.66c / 6-of-8 and the
    # 10-22 OOS +$61 / 10.34c are preregistered, not a PASS.
    'shadow_h12q200m3c500h3_8095': ('logs_shadow_h12q200m3c500h3_8095.txt',
                                     ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12q200m3c500h3_8095',
                                      '--highest-only', '--max-exposure', '7500', '--size', '200',
                                      '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                      '--max-leg-price', '0.95',
                                      '--stable-3h', '0.03', '--max-no-spread', '0.04', '--prewarm-mid',
                                      '--fav-size', '200', '--fav-size-min', '0.80',
                                      '--premium-size', '67', '--premium-size-min', '0.90',
                                      '--improve', '0', '--ladder', '3', '--ladder-budget',
                                      '--book-keep', '300', '--min-hours-to-end', '3',
                                      '--max-hours-to-end', '12',
                                      '--max-event-exposure', '500',
                                      '--queue', '--queue-mult', '1', '--sticky',
                                      '--hedge-yes', '--min-edge', '0.03',
                                      '--cycle', '30', '--minutes', '1440'],
                                     'scripts/shadow.py --state-dir data/shadow_h12q200m3c500h3_8095'),
    # 2c live-matching hedge candidate.  It differs from h3 only by the
    # minimum locked pair edge (2c instead of 3c).  Exact live-matching q1
    # eight-window replay: +$1,294.68 / 5.03c / 6-of-8 / 962 fills; q2 is
    # +$926.48 / 4.98c / 6-of-8.  q5 fails at 2.93c, so this is a separate
    # low-capacity forward probe, not a replacement for q200/d100/h3.
    'shadow_h12q200m3c500h2_8095': ('logs_shadow_h12q200m3c500h2_8095.txt',
                                     ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h12q200m3c500h2_8095',
                                      '--highest-only', '--max-exposure', '7500', '--size', '200',
                                      '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                      '--max-leg-price', '0.95',
                                      '--stable-3h', '0.03', '--max-no-spread', '0.04', '--prewarm-mid',
                                      '--fav-size', '200', '--fav-size-min', '0.80',
                                      '--premium-size', '67', '--premium-size-min', '0.90',
                                      '--improve', '0', '--ladder', '3', '--ladder-budget',
                                      '--book-keep', '300', '--min-hours-to-end', '3',
                                      '--max-hours-to-end', '12',
                                      '--max-event-exposure', '500',
                                      '--queue', '--queue-mult', '1', '--sticky',
                                      '--hedge-yes', '--min-edge', '0.02',
                                      '--cycle', '30', '--minutes', '1440'],
                                     'scripts/shadow.py --state-dir data/shadow_h12q200m3c500h2_8095'),
    # Independent low-band capacity arm.  The preregistered narrow 0.80-0.85,
    # 24-48h sleeve passed q1/q2/q5: +$607.01/4.41c, +$424.45/4.20c,
    # +$246.89/4.05c over eight windows, 99.1% settlement coverage.  It uses
    # min_vol24=0 to match the prereg replay; do not mix it into q200's book.
    'shadow_low24_48_8085_8095': ('logs_shadow_low24_48_8085_8095.txt',
                                   ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_low24_48_8085_8095',
                                    '--highest-only', '--max-exposure', '3000', '--size', '20',
                                    '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                    '--max-leg-price', '0.85', '--prewarm-mid',
                                    '--fav-size', '20', '--fav-size-min', '0.80',
                                    '--improve', '0', '--ladder', '3', '--ladder-budget',
                                    '--book-keep', '300', '--min-hours-to-end', '24',
                                    '--max-hours-to-end', '48', '--max-event-exposure', '500',
                                    '--max-touch-depth', '100', '--max-no-spread', '0.04',
                                    '--queue', '--queue-mult', '1', '--sticky',
                                    '--min-vol24', '0', '--cycle', '30', '--minutes', '1440'],
                                   'scripts/shadow.py --state-dir data/shadow_low24_48_8085_8095'),
    # A/B twin of the narrow low-band arm with a 2c passive YES hedge.  The
    # eight-window hedge result is q1 +$529.10/6.26c/7-of-8, q2
    # +$478.49/7.38c/7-of-8, q5 +$297.55/7.41c/7-of-8; it trades about $78
    # of q1 absolute return for a much smaller tail.
    'shadow_low24_48_8085_h2_8095': ('logs_shadow_low24_48_8085_h2_8095.txt',
                                      ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_low24_48_8085_h2_8095',
                                       '--highest-only', '--max-exposure', '3000', '--size', '20',
                                       '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                       '--max-leg-price', '0.85', '--prewarm-mid',
                                       '--fav-size', '20', '--fav-size-min', '0.80',
                                       '--improve', '0', '--ladder', '3', '--ladder-budget',
                                       '--book-keep', '300', '--min-hours-to-end', '24',
                                       '--max-hours-to-end', '48', '--max-event-exposure', '500',
                                       '--max-touch-depth', '100', '--max-no-spread', '0.04',
                                       '--queue', '--queue-mult', '1', '--sticky',
                                       '--min-vol24', '0', '--hedge-yes', '--min-edge', '0.02',
                                       '--cycle', '30', '--minutes', '1440'],
                                      'scripts/shadow.py --state-dir data/shadow_low24_48_8085_h2_8095'),
    # Size-30 twin of the low-band 2c hedge.  Eight-window q1 is
    # +$733.69/6.55c/7-of-8; combined with q200 h2 under a shared $500 event
    # cap it is +$1,968.22/5.39c/6-of-8, strict $1,909.61-$1,978.61, versus
    # the target eight-window upper bound $1,857.47.  Independent sample.
    'shadow_low24_48_8085_h2_s30_8095': ('logs_shadow_low24_48_8085_h2_s30_8095.txt',
                                         ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_low24_48_8085_h2_s30_8095',
                                          '--highest-only', '--max-exposure', '3000', '--size', '30',
                                          '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                          '--max-leg-price', '0.85', '--prewarm-mid',
                                          '--fav-size', '30', '--fav-size-min', '0.80',
                                          '--improve', '0', '--ladder', '3', '--ladder-budget',
                                          '--book-keep', '300', '--min-hours-to-end', '24',
                                          '--max-hours-to-end', '48', '--max-event-exposure', '500',
                                          '--max-touch-depth', '100', '--max-no-spread', '0.04',
                                          '--queue', '--queue-mult', '1', '--sticky',
                                          '--min-vol24', '0', '--hedge-yes', '--min-edge', '0.02',
                                          '--cycle', '30', '--minutes', '1440'],
                                         'scripts/shadow.py --state-dir data/shadow_low24_48_8085_h2_s30_8095'),
    # Size-100 twin of the low-band 2c hedge.  Eight-window q1 is
    # +$1,413.77/6.43c/7-of-8; combined with live q200 h2 vol25 under a
    # shared $500 event cap it is +$2,218.77/4.14c/6-of-8, strict
    # $2,069.09-$2,246.19, versus the target upper bound $1,857.47.
    'shadow_low24_48_8085_h2_s100_8095': ('logs_shadow_low24_48_8085_h2_s100_8095.txt',
                                          ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_low24_48_8085_h2_s100_8095',
                                           '--highest-only', '--max-exposure', '7500', '--size', '100',
                                           '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                                           '--max-leg-price', '0.85', '--prewarm-mid',
                                           '--fav-size', '100', '--fav-size-min', '0.80',
                                           '--improve', '0', '--ladder', '3', '--ladder-budget',
                                           '--book-keep', '300', '--min-hours-to-end', '24',
                                           '--max-hours-to-end', '48', '--max-event-exposure', '500',
                                           '--max-touch-depth', '100', '--max-no-spread', '0.04',
                                           '--queue', '--queue-mult', '1', '--sticky',
                                           '--min-vol24', '0', '--hedge-yes', '--min-edge', '0.02',
                                           '--cycle', '30', '--minutes', '1440'],
                                          'scripts/shadow.py --state-dir data/shadow_low24_48_8085_h2_s100_8095'),
    # Shared-inventory portfolio: q200 h2 plus the low-band s100 sleeve.  This
    # is the first arm that re-quotes both sleeves under one $7,500 exposure cap
    # and one $500 event cap, rather than post-hoc merging two fill logs.
    'shadow_combined_q200h2_low_s100_8095': (
        'logs_shadow_combined_q200h2_low_s100_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q200h2_low_s100_8095',
         '--max-exposure', '7500', '--max-event', '500', '--max-quotes', '300',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q200h2_low_s100_8095'),
    # New shared-inventory candidate: keep q200 h2 unchanged, but raise the
    # low-band initiation/pair edge from 2c to 3c and size it at 150.  The
    # low sleeve re-quotes under the same $7,500 / $500 caps.  Eight-window
    # post-hoc merge is +$2,709 / 7.48c / 7-of-8 / worst -$21; the 10-13 OOS
    # is +$152 / 10.48c with only 33 fills.  Independent forward validation is
    # required before any promotion.
    'shadow_combined_q200h2_low_m3_s150_8095': (
        'logs_shadow_combined_q200h2_low_m3_s150_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q200h2_low_m3_s150_8095',
         '--max-exposure', '7500', '--max-event', '500', '--max-quotes', '300',
         '--low-size', '150', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q200h2_low_m3_s150_8095'),
    # High-band truncation A/B.  q200 is unchanged except max-leg 0.95 -> 0.90;
    # low m3 s150 is identical to the arm above.  Eight-window post-hoc merge is
    # +$2,074.94 / 8.93c / 7-of-8 / worst -$57.89 / maxinv $4,315, the first
    # combination above the target's long-run 7.63c unit edge.  OOS 10-13 is
    # +$140.33 / 10.89c but only 26 fills, so forward validation is mandatory.
    'shadow_combined_q200_8090_low_m3_s150_8095': (
        'logs_shadow_combined_q200_8090_low_m3_s150_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q200_8090_low_m3_s150_8095',
         '--max-exposure', '7500', '--max-event', '500', '--max-quotes', '300',
         '--q-max-leg', '0.90', '--low-size', '150', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q200_8090_low_m3_s150_8095'),
    # Capacity A/B: same q200 h2 sleeve, but low size 300 and a $1,000 event
    # cap.  The $500 cap was binding (max $497) and left capital unused.
    'shadow_combined_q200h2_low_s300_c1000_8095': (
        'logs_shadow_combined_q200h2_low_s300_c1000_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q200h2_low_s300_c1000_8095',
         '--max-exposure', '7500', '--max-event', '1000', '--max-quotes', '300',
         '--low-size', '300', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q200h2_low_s300_c1000_8095'),
    # Capacity A/B on the q8090 unit-edge branch.  Same $1,000 event cap and
    # low s300 sleeve; q max-leg stays at 0.90.
    'shadow_combined_q200_8090_low_s300_c1000_8095': (
        'logs_shadow_combined_q200_8090_low_s300_c1000_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q200_8090_low_s300_c1000_8095',
         '--max-exposure', '7500', '--max-event', '1000', '--max-quotes', '300',
         '--q-max-leg', '0.90', '--low-size', '300', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q200_8090_low_s300_c1000_8095'),
    # Target long-run strongest band: q sleeve only 0.85-0.90, with the same
    # low s300 capacity sleeve.  Eight windows: +$2,174 / 10.45c / 8-of-8,
    # 10-13 OOS +$150 / 11.43c.  Independent A/B, not a replacement.
    'shadow_combined_q8590_low_s300_c1000_8095': (
        'logs_shadow_combined_q8590_low_s300_c1000_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q8590_low_s300_c1000_8095',
         '--max-exposure', '7500', '--max-event', '1000', '--max-quotes', '300',
         '--q-min-leg', '0.85', '--q-max-leg', '0.90',
         '--low-size', '300', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q8590_low_s300_c1000_8095'),
    # Allocation A/B: 25-share q sleeve plus low-first shared allocation.
    # Eight windows: +$2,155 / 12.31c / 8-of-8 / event CI 8.59-14.90c;
    # strict lower $2,088 > target upper $1,812.71.  2x queue still passes;
    # 10x fails 200-fill capacity, so this is a candidate, not a PASS.
    'shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095': (
        'logs_shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '1000', '--max-quotes', '300',
         '--q-size', '25', '--q-min-leg', '0.85', '--q-max-leg', '0.90',
         '--sleeve-priority', 'low-q',
         '--low-size', '300', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095'),
    # Long-term-prior A/B: keep q200 and only move to low-first allocation.
    # Eight windows +$2,344 / 10.84c / 8-of-8; 2x queue +$2,099 / 11.86c /
    # 8-of-8 / strict $2,035.70-$2,161.50; target-prior sensitivity 8.04c.
    'shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095': (
        'logs_shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '1000', '--max-quotes', '300',
         '--q-size', '200', '--q-min-leg', '0.85', '--q-max-leg', '0.90',
         '--sleeve-priority', 'low-q',
         '--low-size', '300', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095'),
    # Adverse-selection cut: q sleeve only NO 0.88-0.92.  The target earns in
    # 0.85-0.88 too, but our fills there are materially worse, while both our
    # fills and the target's agree at 0.88-0.92.  Eight windows: +$2,450 /
    # 11.07c / 8-of-8 / event CI 7.91-13.36c / strict $2,383-$2,518.  2x
    # queue still +$2,151 / 12.02c with 405 fills; 10-22 OOS is +$34.78 /
    # 8.23c.  Independent forward validation is still mandatory.
    'shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095': (
        'logs_shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '1000', '--max-quotes', '300',
         '--q-size', '200', '--q-min-leg', '0.88', '--q-max-leg', '0.92',
         '--sleeve-priority', 'low-q',
         '--low-size', '300', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095'),
    # 2026-10-25 11:0x: q 0.85-0.88 small-base tier.  Base size 10 below
    # 0.88, size 200 at 0.88-0.90, premium 67 at 0.90-0.92, low sleeve
    # unchanged.  Eight windows +$2,508 / 11.16c / 8-of-8; 2x queue
    # +$2,174 / 11.92c / 480 fills.  OOS 10-22 added only +$0.72 / 1.72c,
    # so this is a separate falsification arm, not a replacement for q8892.
    'shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095': (
        'logs_shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '1000', '--max-quotes', '300',
         '--q-base-size', '10', '--q-fav-size', '200',
         '--q-fav-size-min', '0.88', '--q-min-leg', '0.85',
         '--q-max-leg', '0.92', '--q-min-hours', '3', '--q-max-hours', '12',
         '--sleeve-priority', 'low-q',
         '--low-size', '300', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095'),
    # 2026-10-25 12:0x: base5 tail.  Smallest allowed base quote; eight
    # windows +$2,508.84 / 11.43c / 8-of-8, 2x 464 fills / 12.14c.  This is
    # a live dose-response A/B against base10, not a replacement.
    'shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095': (
        'logs_shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '1000', '--max-quotes', '300',
         '--q-base-size', '5', '--q-fav-size', '200',
         '--q-fav-size-min', '0.88', '--q-min-leg', '0.85',
         '--q-max-leg', '0.92', '--q-min-hours', '3', '--q-max-hours', '12',
         '--sleeve-priority', 'low-q',
         '--low-size', '300', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095'),
    # 2026-10-25 15:0x: minimum executable high-band tail.  base5 q tiers
    # plus a 5-share q 0.92-0.95 tail and low m3 s150; tail1-4 are invalid
    # because quote_engine's min_size is 5.  Four 120h dedup windows
    # 335/356/352/319 (4/4), +$3,242.56 / 10.99c; 3x FIFO still 4/4,
    # 4x is 0/4 but edge stays positive.  Exact-sleeve 30d P(<4c)=4.78%.
    # Independent forward validation, not a replacement for base5.
    'shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095': (
        'logs_shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '500', '--max-quotes', '300',
         '--q-base-size', '5', '--q-fav-size', '200',
         '--q-fav-size-min', '0.88', '--q-premium-size', '67',
         '--q-premium-size-min', '0.90', '--q-tail-size', '5',
         '--q-tail-size-min', '0.92', '--q-min-leg', '0.85',
         '--q-max-leg', '0.95', '--q-min-hours', '3', '--q-max-hours', '12',
         '--sleeve-priority', 'low-q',
         '--low-size', '150', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095'),
    # 2026-10-25 18:xx: q200 base capacity plus a 5-share 0.92-0.95 tail,
    # with low s150 and low-first allocation.  Eight 24h windows: 1x
    # +$1,899 / 8.44c / worst -$73.84; 2x +$1,482 / 8.96c / worst -$51.71.
    # Three-day OOS 2x +$195.27 / 3-of-3.  Four 120h 2x windows: 314/309/
    # 313/331 fills, +$3,765 / 10.25c / 4-of-4; 4x still 213 fills and
    # +$929.  Target-prior 30d P(edge<4c)=5.68%.  Paper forward only.
    'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095': (
        'logs_shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '500', '--max-quotes', '300',
         '--q-size', '200', '--q-min-leg', '0.80', '--q-max-leg', '0.95',
         '--q-premium-size', '67', '--q-premium-size-min', '0.90',
         '--q-tail-size', '5', '--q-tail-size-min', '0.92',
         '--q-min-hours', '3', '--q-max-hours', '12',
         '--queue-mult', '2.0',
         '--sleeve-priority', 'low-q',
         '--low-size', '150', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095'),
    # 2026-10-27: independent low-size dose-response A/B.  Identical to the
    # s150 B arm except --low-size 200.  Frozen 120h (+72h) evidence:
    # 1,768 fills / +$3,345.29 / 6.387c / 4-of-4; 4x queue still 1,034
    # fills / 7.585c.  A historical candidate only, not a B replacement.
    'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095': (
        'logs_shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '500', '--max-quotes', '300',
         '--q-size', '200', '--q-min-leg', '0.80', '--q-max-leg', '0.95',
         '--q-premium-size', '67', '--q-premium-size-min', '0.90',
         '--q-tail-size', '5', '--q-tail-size-min', '0.92',
         '--q-min-hours', '3', '--q-max-hours', '12',
         '--queue-mult', '2.0',
         '--sleeve-priority', 'low-q',
         '--low-size', '200', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095'),
    # 2026-10-27: exploratory low-size 250 A/B.  Identical to the s150 B arm
    # except --low-size 250.  Frozen 120h (+72h) evidence: 1,731 fills /
    # +$3,592.90 / 6.683c / 4-of-4; 4x queue 1,027 fills / 7.966c; 72h 8w
    # 6.189c.  This is a forward candidate only, not a B replacement.
    'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095': (
        'logs_shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '500', '--max-quotes', '300',
         '--q-size', '200', '--q-min-leg', '0.80', '--q-max-leg', '0.95',
         '--q-premium-size', '67', '--q-premium-size-min', '0.90',
         '--q-tail-size', '5', '--q-tail-size-min', '0.92',
         '--q-min-hours', '3', '--q-max-hours', '12',
         '--queue-mult', '2.0',
         '--sleeve-priority', 'low-q',
         '--low-size', '250', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095'),
    # 2026-10-27: merge/edge at-cap execution A/B.  Identical to s250 except
    # the low sleeve lifts a held-leg completion bid to the highest post-only
    # price that still locks 3c.  Frozen clean-six: +$1,359.66 vs +$1,000.53,
    # 6/6 positive at 2x FIFO and 5/6 at 4x.  Forward paper only.
    'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095': (
        'logs_shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '500', '--max-quotes', '300',
         '--q-size', '200', '--q-min-leg', '0.80', '--q-max-leg', '0.95',
         '--q-premium-size', '67', '--q-premium-size-min', '0.90',
         '--q-tail-size', '5', '--q-tail-size-min', '0.92',
         '--q-min-hours', '3', '--q-max-hours', '12',
         '--queue-mult', '2.0',
         '--sleeve-priority', 'low-q',
         '--low-size', '250', '--low-min-edge', '0.03',
         '--low-pair-at-cap', '--low-pair-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '100000'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095'),
    # 2026-10-28: risk-first sleeve-isolation arm.  q has zero base/favourite
    # size and an empty time window; the low sleeve is the exact s250 at-cap 3c
    # configuration.  Nine settled windows: 9/9 positive at 2x and 4x, about
    # half the drawdown of the combined candidate.  Independent forward gate;
    # never substitute it for the combined arm's evidence.
    'shadow_combined_lowonly_m3_s250_atcap3c_8095': (
        'logs_shadow_combined_lowonly_m3_s250_atcap3c_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_lowonly_m3_s250_atcap3c_8095',
         '--max-exposure', '5000', '--max-event', '500', '--max-quotes', '300',
         '--q-size', '0', '--q-min-hours', '0', '--q-max-hours', '0',
         '--queue-mult', '2.0', '--sleeve-priority', 'low-q',
         '--low-size', '250', '--low-min-edge', '0.03',
         '--low-min-leg', '0.80', '--low-max-leg', '0.85',
         '--low-pair-at-cap', '--low-pair-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '100000'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_lowonly_m3_s250_atcap3c_8095'),
    # 2026-10-29: exact $1K at-cap smoke profile.  This is the configuration
    # audited in merge_edge_atcap/raw/cap1000_atcap3c and
    # small_capital_2026-10-28/atcap_q25_low20, not the older non-at-cap $1K
    # arm.  It has its own paper state and forward clock; never borrow the
    # 5K arm's evidence for a live gate.
    'shadow_combined_cap1000_q25_low20_atcap3c_8095': (
        'logs_shadow_combined_cap1000_q25_low20_atcap3c_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_cap1000_q25_low20_atcap3c_8095',
         '--max-exposure', '1000', '--max-event', '67', '--max-quotes', '75',
         '--q-size', '25', '--q-base-size', '25', '--q-fav-size', '25',
         '--q-fav-size-min', '0.80',
         '--q-premium-size', '10', '--q-premium-size-min', '0.90',
         '--q-tail-size', '5', '--q-tail-size-min', '0.92',
         '--q-min-leg', '0.80', '--q-max-leg', '0.95',
         '--q-min-hours', '3', '--q-max-hours', '12',
         '--queue-mult', '2.0', '--sleeve-priority', 'low-q',
         '--low-size', '20', '--low-min-edge', '0.03',
         '--low-min-leg', '0.80', '--low-max-leg', '0.85',
         '--low-pair-at-cap', '--low-pair-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '100000'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_cap1000_q25_low20_atcap3c_8095'),
    # 2026-10-31: target-replication research arm v4 (v1/v2/v3 were superseded before their
    # evaluators could support a fixed-cutoff 30d verdict). Frozen mechanism
    # reproduction, not a production candidate: NO-only initiation in the
    # target's two positive bands, held-NO YES completion at <= $1, a $500
    # total cap, and explicit event/city/residual caps.  It has its own state
    # directory and 30d research clock; never use it to bypass 3.83c production.
    'shadow_target_like_q8090_low5070_v4': (
        'logs_shadow_target_like_q8090_low5070_v4.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_target_like_q8090_low5070_v4',
         '--max-exposure', '500', '--max-event', '20', '--max-city', '100',
         '--max-residual', '100', '--max-quotes', '200',
         '--q-size', '5', '--q-fav-size', '5', '--q-fav-size-min', '0.80',
         '--q-min-leg', '0.80', '--q-max-leg', '0.90',
         '--q-min-hours', '24', '--q-max-hours', '48',
         '--q-single-leg', '--q-no-only',
         '--q-pair-at-cap', '--q-pair-min-edge', '0',
         '--low-size', '5', '--low-min-edge', '0.005',
         '--low-min-leg', '0.50', '--low-max-leg', '0.70',
         '--low-single-leg', '--low-no-only',
         '--low-pair-at-cap', '--low-pair-min-edge', '0',
         '--sleeve-priority', 'low-q', '--queue-mult', '2.0',
         '--combined-min-edge', '0',
         '--settle-fetch-cycles', '10', '--book-keep', '300',
         '--books-file', 'data/tape/books.jsonl',
         '--empty-books-file', 'data/tape/books_empty.jsonl',
         '--prints-files', 'data/tape/gt.jsonl,data/tape/trades.jsonl',
         '--cycle', '30', '--minutes', '100000', '--no-weather-gate'],
        'scripts/combined_shadow.py --state-dir data/shadow_target_like_q8090_low5070_v4'),
    # 2026-10-27: upper-dose absolute-P&L A/B.  Same as s250 except
    # --low-size 300.  Frozen 120h (+72h): 1,723 fills / +$3,737.50 /
    # 6.793c / 4-of-4; 4x queue 1,033 fills / 8.364c.  Absolute P&L is the
    # highest of the dose sweep, but the 48h/72h edge and tail are worse than
    # s250.  Forward paper only; do not replace B.
    'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095': (
        'logs_shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095.txt',
        ['python3', 'scripts/combined_shadow.py',
         '--state-dir', 'data/shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095',
         '--max-exposure', '7500', '--max-event', '500', '--max-quotes', '300',
         '--q-size', '200', '--q-min-leg', '0.80', '--q-max-leg', '0.95',
         '--q-premium-size', '67', '--q-premium-size-min', '0.90',
         '--q-tail-size', '5', '--q-tail-size-min', '0.92',
         '--q-min-hours', '3', '--q-max-hours', '12',
         '--queue-mult', '2.0',
         '--sleeve-priority', 'low-q',
         '--low-size', '300', '--low-min-edge', '0.03',
         '--settle-fetch-cycles', '40',
         '--book-keep', '300', '--cycle', '30', '--minutes', '1440'],
        'scripts/combined_shadow.py --state-dir data/shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095'),
    'shadow_h8l3f100_8095': ('logs_shadow_h8l3f100_8095.txt',
                             ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l3f100_8095',
                              '--highest-only', '--max-exposure', '7500', '--size', '100',
                              '--max-yes-mid', '0.7', '--min-leg-price', '0.80',
                              '--max-leg-price', '0.95',
                              '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                              '--fav-size', '100', '--fav-size-min', '0.80',
                              '--premium-size', '50', '--premium-size-min', '0.90',
                              '--ladder', '3', '--ladder-budget', '--book-keep', '300',
                              '--cycle', '30', '--minutes', '1440'],
                             'scripts/shadow.py --state-dir data/shadow_h8l3f100_8095'),
    # C49: long-horizon band tiering.  Target's six-month clean NO sample has
    # +4.33c/sh realized in 0.80-0.90 but only +1.46c/sh in 0.90-0.95.  Quote
    # 300 shares in the high-edge band and cap the 0.90-0.95 tail at 100.
    # Five settled windows at a 300s book-age gate (matching the recorder
    # cadence) with the live all-level budget: +$1,596 / 36,310 shares /
    # +4.40c, 4/5 positive, maxinv $6.08K, maxevent $1,054.  The old 900s
    # result (+$2,113) is retained only as a stale-book sensitivity.
    'shadow_h8tier_8090_9095': ('logs_shadow_h8tier_8090_9095.txt',
                                ['python3', 'scripts/shadow.py',
                                 '--state-dir', 'data/shadow_h8tier_8090_9095',
                                 '--highest-only', '--max-exposure', '7500',
                                 '--size', '300', '--max-yes-mid', '0.7',
                                 '--min-yes-mid', '1.0',
                                 '--min-leg-price', '0.80', '--max-leg-price', '0.95',
                                 '--stable-3h', '0.03', '--max-no-spread', '0.02',
                                 '--prewarm-mid', '--fav-size', '300',
                                 '--fav-size-min', '0.80', '--premium-size', '100',
                                 '--premium-size-min', '0.90', '--ladder', '3',
                                 '--ladder-budget', '--book-keep', '300', '--cycle', '30',
                                 '--minutes', '1440'],
                                'scripts/shadow.py --state-dir data/shadow_h8tier_8090_9095'),
    # C46: five fully-settled windows, NO 0.75-0.95, stable3<=3c,
    # spread<2c, size200, five extra/deeper levels, no time-to-end gate:
    # +$741 / $16.87K buys / 4.39% / max inventory $3.98K.  This is the
    # historical absolute-return maximum; ladder3 (+$718) is the control.
    'shadow_h8l5_7595': ('logs_shadow_h8l5_7595.txt',
                         ['python3', 'scripts/shadow.py', '--state-dir', 'data/shadow_h8l5_7595',
                          '--highest-only', '--max-exposure', '8000', '--size', '200',
                          '--max-yes-mid', '0.7', '--min-leg-price', '0.75',
                          '--max-leg-price', '0.95',
                          '--stable-3h', '0.03', '--max-no-spread', '0.02', '--prewarm-mid',
                          '--fav-size', '200', '--fav-size-min', '0.75', '--ladder', '5',
                          '--cycle', '30', '--minutes', '1440'],
                         'scripts/shadow.py --state-dir data/shadow_h8l5_7595'),
}

# The forward experiments are now the only shadow arms that matter.  Keeping
# the historical A/B sweep alive costs ~76 extra Python processes, ~35% of
# memory and constant multi-GB tape scans.  On 2026-10-24 every official arm
# showed a two-minute quote stall while that load was present; causation was
# not established, so pruning removes a known local load source rather than
# claiming it fixes an upstream gap.  Historical definitions stay in PROCS for
# reference/reproduction, but the supervisor starts only this set.
# `--all-arms` restores the old behaviour when a historical arm is needed.
ACTIVE_DAEMONS = frozenset({
    'recorder', 'sweeper', 'adjudicate', 'post_settle', 'prereg',
    'finalize_watch', 'scan_tags', 'weather', 'oos_watch', 'gate_watch',
    # The main/vg desks are the settlement evidence behind CONCLUSION and
    # post_settle; they must be supervised even though the historical A/B
    # sweep is pruned.
    'shadow', 'shadow_vg',
    'shadow_h8l3j20_8095', 'shadow_h8l3j100_8095',
    'shadow_h8tier_8090_9095', 'shadow_h8l3f100_8095',
    'shadow_h8l3f50_8095', 'shadow_h8l3f20_8095',
    'shadow_h12j100_8095', 'shadow_h12j20_8095',
    'shadow_h12s4j300_8095', 'shadow_h12s4j300c500_8095',
    'shadow_h12s4j300m3c500_8095', 'shadow_h12s4j200m3c500_8095',
    'shadow_h12s4j200m3c500_8090', 'shadow_h12q200m3c500_8095',
    'shadow_h12q200m3c500d100_8095', 'shadow_h12q200m3c500h3_8095',
    'shadow_h12q200m3c500h2_8095',
    'shadow_low24_48_8085_8095',
    'shadow_low24_48_8085_h2_8095',
    'shadow_low24_48_8085_h2_s30_8095',
    'shadow_low24_48_8085_h2_s100_8095',
    'shadow_combined_q200h2_low_s100_8095',
    'shadow_combined_q200h2_low_m3_s150_8095',
    'shadow_combined_q200_8090_low_m3_s150_8095',
    'shadow_combined_q200h2_low_s300_c1000_8095',
    'shadow_combined_q200_8090_low_s300_c1000_8095',
    'shadow_combined_q8590_low_s300_c1000_8095',
    'shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095',
    'shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095',
    'shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095',
    'shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095',
    'shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095',
    'shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095',
    'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095',
    'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095',
    'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095',
    'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095',
    'shadow_combined_lowonly_m3_s250_atcap3c_8095',
    'shadow_combined_cap1000_q25_low20_atcap3c_8095',
    'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095',
    'shadow_target_like_q8090_low5070_v4',
})

# One-shot research jobs write a completion marker; do not restart after it.
DONE_MARKERS = {
    'oos_watch': 'data/research/end_horizon/oos_1023_1024_2026-10-25/done.json',
}


def supervision_done(name, markers=None):
    path = (markers if markers is not None else DONE_MARKERS).get(name)
    return bool(path and os.path.exists(path))

# Tape freshness watch: a WEDGED daemon (proxy died) keeps its pid but stops
# writing; process liveness alone cannot see that (2026-10-15: recorder alive
# through a 2.5h proxy wedge, tape frozen).  Ordering here is lenient -- the
# recorder writes books every 120s, the sweeper at least every few minutes --
# so these thresholds only fire on a genuine stall.
TAPE_WATCH = {
    'data/tape/gt.jsonl': ('sweeper', 1800),
}
BOOK_COMMIT_FILE = 'data/tape/books_commit.json'
BOOK_MAIN_TAPE = 'data/tape/books.jsonl'
BOOK_EMPTY_TAPE = 'data/tape/books_empty.jsonl'
# A receipt is written only after both book streams are flushed+fsynced.  It
# is stronger than mtime alone: a receipt proves the sidecar rows and numeric
# rows from one snapshot were both durably published.
BOOK_COMMIT_WATCH = {
    BOOK_COMMIT_FILE: ('recorder', 1200),
}
STALE_COOLDOWN = 1800
STARTUP_GRACE = 300
STARTED_AT = {}


def in_startup_grace(name, now=None):
    """A just-restarted daemon must get a chance to write its first cycle."""
    now = time.time() if now is None else now
    return now - STARTED_AT.get(name, 0) < STARTUP_GRACE


def stale_tape(path, max_age, now=None):
    """True iff the file exists and has not been written for max_age seconds.
    A missing file is NOT stale: on a fresh boot the missing-daemon path is
    what should handle it."""
    now = time.time() if now is None else now
    try:
        return now - os.path.getmtime(path) > max_age
    except OSError:
        return False


def _nonneg_int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def book_receipt_problem(path=BOOK_COMMIT_FILE, now=None, max_age=1200,
                         main_path=None, empty_path=None):
    """Return a human-readable health problem for a book commit receipt.

    The receipt is the recorder's transactional proof: row counts must match
    the universe, and the stream sizes must cover the bytes reported after the
    sidecar-first/main-second commit.  ``None`` means the receipt is healthy.
    """
    now = time.time() if now is None else float(now)
    main_path = BOOK_MAIN_TAPE if main_path is None else main_path
    empty_path = BOOK_EMPTY_TAPE if empty_path is None else empty_path
    try:
        with open(path, encoding='utf-8') as fh:
            receipt = json.load(fh)
    except FileNotFoundError:
        return 'book commit receipt missing'
    except Exception as exc:
        return f'book commit receipt unreadable: {type(exc).__name__}: {exc}'
    if not isinstance(receipt, dict):
        return 'book commit receipt is not an object'
    try:
        committed_at = float(receipt['committed_at'])
        snapshot_ts = float(receipt['snapshot_ts'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return 'book commit receipt has invalid timestamps'
    if (not math.isfinite(committed_at) or not math.isfinite(snapshot_ts)
            or committed_at <= 0 or snapshot_ts <= 0):
        return 'book commit receipt has invalid timestamps'
    age = now - committed_at
    if age > max_age:
        return f'book commit receipt stale ({age:.0f}s)'
    if age < -300:
        return 'book commit receipt timestamp is in the future'
    fields = ('expected_conditions', 'normal_rows', 'tombstone_rows',
              'main_before', 'main_after', 'sidecar_before', 'sidecar_after')
    if any(not _nonneg_int(receipt.get(key)) for key in fields):
        return 'book commit receipt has invalid counters or sizes'
    expected = receipt['expected_conditions']
    normal = receipt['normal_rows']
    tombstone = receipt['tombstone_rows']
    if expected <= 0:
        return 'book commit receipt has empty universe'
    if normal + tombstone != expected:
        return ('book commit receipt row count mismatch: '
                f'{normal}+{tombstone} != {expected}')
    if normal and receipt['main_after'] <= receipt['main_before']:
        return 'book commit receipt says main tape did not grow'
    if tombstone and receipt['sidecar_after'] <= receipt['sidecar_before']:
        return 'book commit receipt says tombstone sidecar did not grow'
    if not normal and receipt['main_after'] < receipt['main_before']:
        return 'book commit receipt says main tape shrank'
    if not tombstone and receipt['sidecar_after'] < receipt['sidecar_before']:
        return 'book commit receipt says tombstone sidecar shrank'
    try:
        main_size = os.path.getsize(main_path)
    except OSError:
        return 'book commit receipt main tape missing'
    if main_size < receipt['main_after']:
        return (f'book commit receipt main tape short: {main_size} < '
                f"{receipt['main_after']}")
    if tombstone:
        try:
            sidecar_size = os.path.getsize(empty_path)
        except OSError:
            return 'book commit receipt tombstone sidecar missing'
        if sidecar_size < receipt['sidecar_after']:
            return (f'book commit receipt tombstone sidecar short: '
                    f"{sidecar_size} < {receipt['sidecar_after']}")
    return None


def check_tape_freshness(pids, stamp, cooldowns, now=None):
    """Restart any daemon that is alive but whose tape has gone stale.
    Cooldowns prevent a restart loop while the upstream is still down."""
    now = time.time() if now is None else now
    acted = False
    for path, (name, max_age) in BOOK_COMMIT_WATCH.items():
        problem = book_receipt_problem(path, now=now, max_age=max_age)
        if not problem:
            continue
        if now - cooldowns.get(name, -1e18) < STALE_COOLDOWN:
            continue
        if in_startup_grace(name, now):
            continue
        spec = PROCS.get(name)
        if not spec:
            continue
        _log, argv, pattern = spec
        real = [p for p in pgrep_pids(pattern) if p != os.getpid()
                and is_daemon(p, argv)]
        if not real:
            continue
        for pid in real:
            print(f"[{stamp}] UNHEALTHY {path}: {problem} with {name} pid "
                  f"{pid} alive -> restarting", flush=True)
            terminate(pid)
        cooldowns[name] = now
        acted = True
    for path, (name, max_age) in TAPE_WATCH.items():
        if not stale_tape(path, max_age, now):
            continue
        if now - cooldowns.get(name, -1e18) < STALE_COOLDOWN:
            continue
        if in_startup_grace(name, now):
            continue
        spec = PROCS.get(name)
        if not spec:
            continue
        _log, argv, pattern = spec
        real = [p for p in pgrep_pids(pattern) if p != os.getpid() and is_daemon(p, argv)]
        if not real:
            continue                      # the missing-daemon path handles it
        age_min = int((now - os.path.getmtime(path)) / 60)
        for pid in real:
            print(f"[{stamp}] STALE {path} ({age_min}min) with {name} pid {pid} "
                  f"alive -> restarting", flush=True)
            terminate(pid)
        cooldowns[name] = now
        acted = True
    return acted


def pgrep_pids(pattern):
    """PIDs whose command line matches `pattern` (empty when none).

    NB: `pgrep -f` matches ANY process whose command line merely contains the
    pattern -- an editor, a `grep`, a shell one-liner.  Never act on this list
    directly (see `is_daemon`); it is only used to decide "is anything of ours
    possibly running".
    """
    out = subprocess.run(['pgrep', '-f', pattern], capture_output=True, text=True)
    return [int(x) for x in out.stdout.split() if x.strip().isdigit()]


def cmdline(pid):
    out = subprocess.run(['ps', '-o', 'args=', '-p', str(pid)],
                         capture_output=True, text=True)
    text = out.stdout.strip()
    # A zombie keeps its pid (and sometimes its old argv) in `ps`; it is NOT
    # a live daemon.  Treating it as alive made a dead recorder mask a 27min
    # tape stall until the stale-tape fallback happened to fire.
    if not text or '<defunct>' in text:
        return ''
    return text


def is_zombie(pid):
    """True for a defunct process (pid still visible, but it cannot work)."""
    out = subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)],
                         capture_output=True, text=True)
    return out.stdout.strip().startswith('Z')


PY_FLAGS_WITHOUT_VALUE = frozenset({
    '-u', '-B', '-E', '-s', '-S', '-I', '-O', '-OO', '-q', '-v',
})


def _script_index(tokens):
    """Index of the script path after the Python executable and safe flags.

    Operators sometimes launch a desk with ``python3 -u script.py`` for
    unbuffered logs.  The identity check must still recognise that process as
    the same canonical daemon; otherwise a live desk becomes invisible to both
    supervision and duplicate protection.  Only value-less interpreter flags
    are skipped.  ``-c``/``-m`` and flags with a separate value remain invalid.
    """
    i = 1
    while i < len(tokens) and tokens[i] in PY_FLAGS_WITHOUT_VALUE:
        i += 1
    return i


def is_daemon(pid, argv):
    """True only if `pid` really IS this daemon.

    Requires argv[0] to be a python interpreter, the script to be the canonical
    one, and the flags to match EXACTLY.  A `sleep 600 scripts/shadow.py ...`
    decoy, a `grep scripts/shadow.py` or a shell command mentioning the script
    must never be mistaken for a live desk -- duplicate handling TERMINATES
    processes and a false positive would kill an unrelated one.
    """
    cl = cmdline(pid)
    if not cl:
        return False
    toks = cl.split()
    if len(toks) < 2:
        return False
    exe = os.path.basename(toks[0]).lower()
    if not exe.startswith('python'):
        return False
    i = _script_index(toks)
    if i >= len(toks) or os.path.basename(toks[i]) != os.path.basename(argv[1]):
        return False
    return toks[i + 1:] == list(argv[2:])


def same_script(pid, argv):
    """True if `pid` is a python process running the SAME script file.

    Looser than is_daemon (flags ignored) but still far stricter than a raw
    pgrep match.  Used for the restart decision: a same-script instance with
    unexpected flags might be a stateful desk and must not be double-started,
    but a shell/grep/editor whose command line merely MENTIONS the pattern
    (e.g. an operator running `pgrep -f scripts/sweeper.py`) must not block a
    restart for as long as it lives -- observed live: a dead sweeper stayed
    down because the watchdog kept seeing a shell command line that contained
    its pattern.
    """
    cl = cmdline(pid)
    if not cl:
        return False
    toks = cl.split()
    if len(toks) < 2:
        return False
    if not os.path.basename(toks[0]).lower().startswith('python'):
        return False
    i = _script_index(toks)
    return i < len(toks) and os.path.basename(toks[i]) == os.path.basename(argv[1])


def alive(pattern):
    return bool(pgrep_pids(pattern))


def terminate(pid, grace=8.0):
    """Stop one process: SIGINT first (the daemons stop gracefully and save
    state), SIGTERM only if it lingers."""
    if is_zombie(pid):
        # Reap our own child so the pid cannot keep masking a restart.
        try:
            os.waitpid(pid, os.WNOHANG)
        except (ChildProcessError, ProcessLookupError):
            pass
        return
    try:
        os.kill(pid, signal.SIGINT)
    except (ProcessLookupError, PermissionError):
        return
    t0 = time.time()
    while time.time() - t0 < grace:
        time.sleep(0.2)
        try:
            os.kill(pid, 0)
        except (ProcessLookupError, PermissionError):
            return
    try:
        os.kill(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    # A process blocked inside a C-level network wait may not service SIGTERM
    # promptly.  Escalate after a short grace so the stale-tape path cannot
    # leave the desk wedged indefinitely.
    t0 = time.time()
    while time.time() - t0 < 3.0:
        time.sleep(0.2)
        try:
            os.kill(pid, 0)
        except (ProcessLookupError, PermissionError):
            return
    try:
        os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def kept_pid(recorded, found):
    """Which instance survives a duplicate: the recorded one if it is alive,
    else the oldest (lowest pid)."""
    try:
        rec = int(recorded)
    except (TypeError, ValueError):
        rec = None
    if rec in found:
        return rec
    return min(found)


def load_pids():
    d = {}
    if os.path.exists('.pids'):
        for l in open('.pids'):
            parts = l.split()
            if len(parts) == 2:
                d[parts[0]] = parts[1]
    return d

def save_pids(d):
    tmp = '.pids.tmp'
    with open(tmp, 'w') as fh:
        fh.write("\n".join(f"{k} {v}" for k, v in d.items()) + "\n")
    os.replace(tmp, '.pids')


def ensure_prewarm(argv, path=PREWARM_PATH, max_age=600, now=None, runner=None):
    """Rebuild the stable3h warm-up file before restarting a prewarm arm.

    A stale prewarm leaves a gap between the file's last sample and the new
    process start; stable3h then rejects every bucket whose 3h-ago sample falls
    in that gap.  Refresh on restart, not on every supervision tick.
    """
    uses_prewarm = ('--prewarm-mid' in argv
                    or any(os.path.basename(x) == 'combined_shadow.py' for x in argv))
    if not uses_prewarm:
        return False
    now = time.time() if now is None else now
    try:
        if now - os.path.getmtime(path) <= max_age:
            return False
    except OSError:
        pass
    runner = runner or subprocess.run
    cmd = [sys.executable, os.path.join(ROOT, 'scripts/build_mid_hist.py')]
    try:
        res = runner(cmd, capture_output=True, text=True, timeout=180)
        if getattr(res, 'returncode', 1) == 0:
            print(f"prewarm refreshed before restart: {(res.stdout or '').strip()}",
                  flush=True)
        else:
            print(f"prewarm refresh failed rc={getattr(res, 'returncode', '?')}: "
                  f"{(getattr(res, 'stderr', '') or '')[:160]}", flush=True)
    except Exception as e:
        print(f"prewarm refresh error: {type(e).__name__}: {str(e)[:160]}", flush=True)
    return True


def tick(pids, stamp=None, only=None):
    """One supervision pass over PROCS.  Returns True if .pids changed.

    * missing  -> (re)start with the canonical argv, append to the same log
    * alive    -> keep .pids pointed at the REAL pid (it drifts after restarts)
    * DUPLICATE-> keep one instance and stop the others: two shadow desks share
                  one state file and would silently overwrite each other.
    """
    stamp = stamp or time.strftime('%H:%M:%S')
    changed = False
    me = os.getpid()
    items = ((name, PROCS[name]) for name in only if name in PROCS) if only else PROCS.items()
    for name, (log, argv, pattern) in items:
        if supervision_done(name):
            continue
        found = pgrep_pids(pattern)               # loose: is anything running?
        me_and_real = [p for p in found if p != me and is_daemon(p, argv)]
        candidates = [p for p in found if p != me and same_script(p, argv)]
        if len(me_and_real) > 1:
            keep = kept_pid(pids.get(name), me_and_real)
            for pid in me_and_real:
                if pid == keep:
                    continue
                print(f"[{stamp}] DUPLICATE {name} pid {pid} -> stopping "
                      f"(keeping {keep})", flush=True)
                terminate(pid)
            me_and_real = [keep]
            changed = True
        if candidates:
            # never restart while a same-script process is alive (a false
            # negative would double-start a stateful desk); shells and greps
            # that merely mention the pattern do NOT block the restart.
            live = me_and_real[0] if me_and_real else candidates[0]
            if pids.get(name) != str(live):
                pids[name] = str(live)
                changed = True
            continue
        ensure_prewarm(argv)
        fh = open(log, 'a')
        p = subprocess.Popen(child_argv(argv), stdout=fh,
                             stderr=subprocess.STDOUT,
                             start_new_session=True)
        pids[name] = str(p.pid)
        STARTED_AT[name] = time.time()
        save_pids(pids)
        print(f"[{stamp}] restarted {name} pid {p.pid}", flush=True)
    if changed:
        save_pids(pids)
    return changed


LOG_MAX_BYTES = 64 * 1024 * 1024      # 64MB per daemon log
LOG_KEEP = 2                          # keep .1 and .2


def rotate_log(path, max_bytes=LOG_MAX_BYTES, keep=LOG_KEEP):
    """Rotate one daemon log with copytruncate semantics.

    The daemon holds its log fd open in append mode (Popen stdout), so a
    rename-only rotation would leave the new file empty until the next
    restart.  Instead: shift .N-1 -> .N, copy the live file to .1, then
    truncate it in place -- the writer keeps appending to the same inode.
    Long-running daemons (the sweeper writes ~730MB in a week) would otherwise
    fill a 100GB VPS disk.  Returns True iff a rotation happened.
    """
    try:
        if not os.path.exists(path) or os.path.getsize(path) < max_bytes:
            return False
    except OSError:
        return False
    try:
        for i in range(keep, 1, -1):
            src, dst = f"{path}.{i-1}", f"{path}.{i}"
            if os.path.exists(src):
                os.replace(src, dst)
        if keep >= 1:
            shutil.copyfile(path, path + '.1')
        with open(path, 'r+') as fh:
            fh.truncate(0)
        return True
    except OSError:
        return False


def rotate_logs():
    """Rotate every daemon log once per watchdog pass (cheap stat calls)."""
    n = 0
    for name, (log, _argv, _pat) in PROCS.items():
        if rotate_log(log):
            n += 1
    return n


FORWARD_H12 = {
    'shadow_h12j100_8095': 'data/shadow_h12j100_8095',
    'shadow_h12j20_8095': 'data/shadow_h12j20_8095',
    'shadow_h12s4j300_8095': 'data/shadow_h12s4j300_8095',
    'shadow_h12s4j300c500_8095': 'data/shadow_h12s4j300c500_8095',
    'shadow_h12s4j300m3c500_8095': 'data/shadow_h12s4j300m3c500_8095',
    'shadow_h12s4j200m3c500_8095': 'data/shadow_h12s4j200m3c500_8095',
    'shadow_h12s4j200m3c500_8090': 'data/shadow_h12s4j200m3c500_8090',
    'shadow_h12q200m3c500_8095': 'data/shadow_h12q200m3c500_8095',
    'shadow_h12q200m3c500d100_8095': 'data/shadow_h12q200m3c500d100_8095',
    'shadow_h12q200m3c500h3_8095': 'data/shadow_h12q200m3c500h3_8095',
    'shadow_h12q200m3c500h2_8095': 'data/shadow_h12q200m3c500h2_8095',
    'shadow_low24_48_8085_8095': 'data/shadow_low24_48_8085_8095',
    'shadow_low24_48_8085_h2_8095': 'data/shadow_low24_48_8085_h2_8095',
    'shadow_low24_48_8085_h2_s30_8095': 'data/shadow_low24_48_8085_h2_s30_8095',
    'shadow_low24_48_8085_h2_s100_8095': 'data/shadow_low24_48_8085_h2_s100_8095',
    'shadow_combined_q200h2_low_s100_8095': 'data/shadow_combined_q200h2_low_s100_8095',
    'shadow_combined_q200h2_low_m3_s150_8095': 'data/shadow_combined_q200h2_low_m3_s150_8095',
    'shadow_combined_q200_8090_low_m3_s150_8095': 'data/shadow_combined_q200_8090_low_m3_s150_8095',
    'shadow_combined_q200h2_low_s300_c1000_8095': 'data/shadow_combined_q200h2_low_s300_c1000_8095',
    'shadow_combined_q200_8090_low_s300_c1000_8095': 'data/shadow_combined_q200_8090_low_s300_c1000_8095',
    'shadow_combined_q8590_low_s300_c1000_8095': 'data/shadow_combined_q8590_low_s300_c1000_8095',
    'shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095': 'data/shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095',
    'shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095': 'data/shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095',
    'shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095': 'data/shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095',
    'shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095': 'data/shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095',
    'shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095': 'data/shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095',
    'shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095': 'data/shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095',
    'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095': 'data/shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095',
    'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095': 'data/shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095',
    'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095': 'data/shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095',
    'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095': 'data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095',
    'shadow_combined_lowonly_m3_s250_atcap3c_8095': 'data/shadow_combined_lowonly_m3_s250_atcap3c_8095',
    'shadow_combined_cap1000_q25_low20_atcap3c_8095': 'data/shadow_combined_cap1000_q25_low20_atcap3c_8095',
    'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095': 'data/shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095',
}
FORWARD_H12_DIR = os.path.join(ROOT, 'data/forward_h12')
FORWARD_H12_FIRST = os.path.join(FORWARD_H12_DIR, 'first_quotes.json')
FORWARD_H12_START = os.path.join(FORWARD_H12_DIR, 'start.json')
FORWARD_HEARTBEAT_DIR = os.path.join(FORWARD_H12_DIR, 'heartbeats')
HEARTBEAT_LAST = {}


def record_heartbeats(names, now=None, root=None, out_dir=None, last=None):
    """Append changed shadow heartbeat files for forward data continuity.

    Logs use HH:MM:SS only and are rotated, which makes a 120-hour gap audit
    ambiguous.  This archive stores epoch + cycle once per changed heartbeat,
    so the gate report can distinguish a quiet market from a stopped desk.
    """
    root = root or ROOT
    out_dir = out_dir or FORWARD_HEARTBEAT_DIR
    last = HEARTBEAT_LAST if last is None else last
    os.makedirs(out_dir, exist_ok=True)
    written = 0
    now = time.time() if now is None else now
    for name in sorted(names):
        path = os.path.join(root, 'data', name, 'heartbeat.txt')
        try:
            st = os.stat(path)
            key = (st.st_mtime_ns, st.st_size)
            if last.get(name) == key:
                continue
            line = open(path, encoding='utf-8').read().strip()
        except OSError:
            continue
        if not line:
            continue
        m = re.search(r'cycle\s+(\d+):', line)
        rec = dict(ts=round(now, 3), mtime=st.st_mtime,
                   mtime_ns=st.st_mtime_ns,
                   cycle=int(m.group(1)) if m else None, line=line)
        with open(os.path.join(out_dir, name + '.jsonl'), 'a',
                  encoding='utf-8') as fh:
            fh.write(json.dumps(rec) + '\n')
        last[name] = key
        written += 1
    return written


def record_forward_h12(now=None):
    """Persist first nonzero h12 quotes from the supervisor loop.

    Running this here (rather than as an unsupervised nohup child) means the
    LaunchAgent restart and the first-quote recorder share a lifetime.  The
    first-seen map is persisted after every pass, so a watchdog restart does
    not move the start forward.
    """
    first = {}
    try:
        with open(FORWARD_H12_FIRST, encoding='utf-8') as fh:
            first = json.load(fh)
    except (OSError, ValueError):
        pass
    before = set(first)
    current = record_h12_start.poll_once(FORWARD_H12, first, now=now)
    new = set(first) - before
    if first:
        os.makedirs(FORWARD_H12_DIR, exist_ok=True)
        tmp = FORWARD_H12_FIRST + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(first, fh, indent=2, sort_keys=True)
            fh.write('\n')
        os.replace(tmp, FORWARD_H12_FIRST)
    if first and (new or not os.path.exists(FORWARD_H12_START)):
        payload = record_h12_start.write_start(
            FORWARD_H12_START, first, current, expected=FORWARD_H12)
        print('forward_h12 start recorded: '
              + json.dumps(payload, sort_keys=True), flush=True)
    return len(first) == len(FORWARD_H12)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--interval', type=int, default=60)
    ap.add_argument('--minutes', type=float, default=1440)
    ap.add_argument('--all-arms', action='store_true',
                    help='supervise every historical PROCS entry, not just ACTIVE_DAEMONS')
    a = ap.parse_args()
    lock = acquire_lock()
    if lock is None:
        print(f"watchdog already running; exiting (lock {LOCK_PATH})", flush=True)
        return
    pids = load_pids()
    # record OUR pid too: a stale 'watchdog' entry in .pids is how a dead
    # supervisor stays invisible.
    pids['watchdog'] = str(os.getpid())
    save_pids(pids)
    t_end = time.time() + a.minutes * 60
    print(f"watchdog up; interval {a.interval}s (pid {os.getpid()})", flush=True)
    cooldowns = {}
    while time.time() < t_end and not STOP:
        try:
            tick(pids, only=None if a.all_arms else ACTIVE_DAEMONS)
        except Exception as e:
            # the supervisor must survive a bad tick: 2026-10-18 it exited on
            # its 24h deadline and nothing was left to restart adjudicate
            print(f"[{time.strftime('%H:%M:%S')}] tick error: "
                  f"{type(e).__name__}: {e}", flush=True)
        try:
            record_forward_h12()
        except Exception as e:
            print('forward_h12 recorder err', e, flush=True)
        try:
            record_heartbeats([n for n in ACTIVE_DAEMONS if n.startswith('shadow_')])
        except Exception as e:
            print('heartbeat recorder err', e, flush=True)
        try:
            check_tape_freshness(pids, time.strftime('%H:%M:%S'), cooldowns)
        except Exception as e:
            print('tape watch err', e, flush=True)
        try:
            n = rotate_logs()
            if n:
                print(f"[{time.strftime('%H:%M:%S')}] rotated {n} daemon log(s)",
                      flush=True)
        except Exception as e:
            print('log rotate err', e, flush=True)
        time.sleep(a.interval)
    print("watchdog stopped", flush=True)

if __name__ == '__main__':
    main()
