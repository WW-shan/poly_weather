#!/bin/zsh
set -euo pipefail
if [[ $# -ne 2 ]]; then
  echo "usage: $0 PAIR_FILL.json GATE.json" >&2
  exit 2
fi
python3 - "$1" "$2" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / 'scripts'))
import research_backtest as rb

source = Path(sys.argv[1])
output = Path(sys.argv[2])
payload = json.loads(source.read_text())
summary = payload.get('summary') if isinstance(payload, dict) else None
fills = payload.get('fills') if isinstance(payload, dict) else None
if not isinstance(summary, dict):
    raise SystemExit('fill log has no summary object')
if not isinstance(fills, list):
    raise SystemExit('fill log has no fills list')

depth_violation = rb.per_fill_depth_evidence_violation(summary, fills)
fee_violation = rb.per_fill_fee_evidence_violation(fills)
fill_count = len(fills)
expected = int(summary.get('fills') or 0)
count_checks = {
    'fill_count_matches_summary': fill_count == expected,
    'fills_without_full_depth_zero': summary.get('fills_without_full_depth') == 0,
    'fills_missing_depth_provenance_zero': summary.get('fills_missing_depth_provenance') == 0,
    'maker_fills_without_full_depth_zero': summary.get('maker_fills_without_full_depth') == 0,
    'completion_fills_without_full_depth_zero': summary.get('completion_fills_without_full_depth') == 0,
    'fill_depth_coverage_one': summary.get('fill_depth_coverage') == 1.0,
    'fill_depth_sources_full_l2': summary.get('fill_depth_sources') == {'full_l2': fill_count},
    'fill_depth_fallback_reasons_empty': summary.get('fill_depth_fallback_reasons') == {},
    'fills_missing_fee_schedule_zero': summary.get('fills_missing_fee_schedule') == 0,
    'fills_missing_quote_age_zero': summary.get('fills_missing_quote_age') == 0,
    'fills_stale_quote_zero': summary.get('fills_stale_quote') == 0,
}
checks = {
    **count_checks,
    'per_fill_depth_violation_null': depth_violation is None,
    'per_fill_fee_violation_null': fee_violation is None,
}
status = 'PASS' if all(checks.values()) else 'FAIL'
h = hashlib.sha256()
with source.open('rb') as fh:
    for block in iter(lambda: fh.read(1024 * 1024), b''):
        h.update(block)
result = {
    'schema': 'poly_weather_pair_fill_evidence_gate_v1',
    'status': status,
    'source': str(source.resolve()),
    'source_sha256': h.hexdigest(),
    'source_bytes': source.stat().st_size,
    'fills': fill_count,
    'summary_fills': expected,
    'checks': checks,
    'failed_checks': sorted(name for name, ok in checks.items() if not ok),
    'per_fill_depth_violation': depth_violation,
    'per_fill_fee_violation': fee_violation,
    'metrics': {
        'buy_cost': summary.get('buy_cost'),
        'buy_sh': summary.get('buy_sh'),
        'fee_paid': summary.get('fee_paid'),
        'realized_total': summary.get('realized_total'),
        'mark_pnl': summary.get('mark_pnl'),
        'total': summary.get('total'),
        'settlement_coverage': summary.get('settlement_coverage'),
        'unresolved_cost': summary.get('unresolved_cost'),
        'fresh_book_coverage_min': summary.get('fresh_book_coverage_min'),
        'fresh_book_coverage_avg': summary.get('fresh_book_coverage_avg'),
        'fresh_book_coverage_end': summary.get('fresh_book_coverage_end'),
        'stale_book_cost_max': summary.get('stale_book_cost_max'),
        'nobook_book_cost_max': summary.get('nobook_book_cost_max'),
        'fill_quote_age_median': summary.get('fill_quote_age_median'),
        'fill_quote_age_max': summary.get('fill_quote_age_max'),
        'max_inv': summary.get('max_inv'),
        'positions': summary.get('positions'),
        'events': summary.get('event_count'),
        'event_pnl': summary.get('event_pnl'),
    },
}
output.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
print(json.dumps({
    'status': status,
    'failed_checks': result['failed_checks'],
    'fills': fill_count,
    'per_fill_depth_violation': depth_violation,
    'per_fill_fee_violation': fee_violation,
}, indent=2, sort_keys=True))
raise SystemExit(0 if status == 'PASS' else 1)
PY
