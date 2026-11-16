#!/usr/bin/env python3
"""Run the frozen H-070 execution-readiness matrix exactly once."""
from __future__ import annotations

import hashlib
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ARTIFACT = Path(__file__).resolve().parent
REPO = ARTIFACT.parents[6]
MANIFEST_PATH = ARTIFACT / 'SCENARIO_MANIFEST.json'
PREREG_PATH = ARTIFACT / 'PREREG.json'
LOCKED_PATH = ARTIFACT / 'LOCKED_SOURCES.json'
JUNIT = ARTIFACT / 'pytest-junit.xml'
NETWORK_LOG = ARTIFACT / 'NETWORK_ATTEMPTS.jsonl'
STDOUT = ARTIFACT / 'pytest_stdout.txt'
STDERR = ARTIFACT / 'pytest_stderr.txt'


def utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_hashes_match():
    locked = json.loads(LOCKED_PATH.read_text(encoding='utf-8'))['sources']
    observed = {rel: sha256(REPO / rel) for rel in locked}
    return observed == locked, observed


def junit_nodeid(case):
    name = case.get('name', '')
    file_attr = case.get('file')
    if file_attr:
        relative = Path(file_attr).as_posix()
        if relative.startswith('./'):
            relative = relative[2:]
    else:
        classname = case.get('classname', '')
        relative = classname.replace('.', '/') + '.py'
    return f'{relative}::{name}'


def parse_junit():
    root = ET.parse(JUNIT).getroot()
    cases = {}
    unknown = []
    for case in root.iter('testcase'):
        node_id = junit_nodeid(case)
        if node_id in cases:
            raise RuntimeError(f'duplicate JUnit case: {node_id}')
        if case.find('failure') is not None:
            status = 'failed'
        elif case.find('error') is not None:
            status = 'error'
        elif case.find('skipped') is not None:
            status = 'skipped'
        else:
            status = 'passed'
        cases[node_id] = {
            'status': status,
            'time_s': float(case.get('time', '0') or 0),
            'file': case.get('file'),
            'classname': case.get('classname'),
            'name': case.get('name'),
        }
    return cases, unknown


def write_json(path, payload):
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n',
                    encoding='utf-8')


def main():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    prereg = json.loads(PREREG_PATH.read_text(encoding='utf-8'))
    all_nodes = sorted({
        node_id
        for scenario in manifest['scenarios']
        for node_id in scenario['node_ids']
    })
    source_ok, observed_sources = source_hashes_match()
    started = utc_now()
    launch = {
        'schema': 'poly_weather.h070.launch.v1',
        'started_utc': started,
        'runner_pid': os.getpid(),
        'command': [sys.executable, '-m', 'pytest', '-q',
                    '-p', 'no:cacheprovider', '--junitxml', str(JUNIT),
                    *all_nodes],
        'cwd': str(REPO),
        'unique_node_count': len(all_nodes),
        'source_hashes_match': source_ok,
        'network_permitted': False,
        'live_orders_permitted': False,
        'credentials_permitted': False,
    }
    write_json(ARTIFACT / 'LAUNCH.json', launch)
    if not source_ok:
        write_json(ARTIFACT / 'RUN_STATUS.json', {
            'schema': 'poly_weather.h070.run_status.v1',
            'lifecycle': 'INVALIDATED',
            'reason': 'LOCKED_SOURCE_HASH_MISMATCH',
            'started_utc': started,
            'ended_utc': utc_now(),
        })
        print('LOCKED_SOURCE_HASH_MISMATCH')
        return 2

    NETWORK_LOG.write_text('', encoding='utf-8')
    work = Path(tempfile.mkdtemp(prefix='h070-pytest-'))
    env = dict(os.environ)
    for key in (
        'PRIVATE_KEY', 'POLY_PRIVATE_KEY', 'POLYMARKET_PRIVATE_KEY',
        'POLY_API_KEY', 'POLY_API_SECRET', 'POLY_PASSPHRASE',
        'POLY_WALLET', 'POLY_ALLOW_BOOTSTRAP_SMOKE',
    ):
        env.pop(key, None)
    env.update({
        'PYTHONDONTWRITEBYTECODE': '1',
        'PYTHONHASHSEED': '0',
        'H070_NETWORK_ATTEMPTS_FILE': str(NETWORK_LOG),
        'PYTHONPATH': str(ARTIFACT / 'offline_guard') + os.pathsep + env.get(
            'PYTHONPATH', ''),
    })
    cmd = [
        sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
        f'--basetemp={work}', f'--junitxml={JUNIT}', *all_nodes,
    ]
    timeout = int(prereg['resource_budget']['matrix_timeout_s'])
    proc = None
    timed_out = False
    try:
        proc = subprocess.Popen(
            cmd, cwd=REPO, env=env, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE)
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            stdout, stderr = proc.communicate()
    finally:
        child_pid = proc.pid if proc is not None else None
        child_rc = proc.returncode if proc is not None else None
        STDOUT.write_text(stdout if 'stdout' in locals() else '', encoding='utf-8')
        STDERR.write_text(stderr if 'stderr' in locals() else '', encoding='utf-8')
        shutil.rmtree(work, ignore_errors=True)

    child_usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    peak_rss_bytes = int(child_usage.ru_maxrss)
    if sys.platform != 'darwin':
        peak_rss_bytes *= 1024
    peak_rss_mib = peak_rss_bytes / (1024 * 1024)

    cases, _ = parse_junit() if JUNIT.is_file() else ({}, [])
    scenarios = []
    for definition in manifest['scenarios']:
        tests = []
        for node_id in definition['node_ids']:
            status = cases.get(node_id, {}).get('status', 'missing')
            tests.append({'node_id': node_id, 'status': status})
        passed = all(row['status'] == 'passed' for row in tests)
        scenarios.append({
            'id': definition['id'],
            'passed': passed,
            'test_count': len(tests),
            'failed_test_count': sum(
                row['status'] != 'passed' for row in tests),
            'tests': tests,
        })

    network_attempts = []
    if NETWORK_LOG.is_file():
        network_attempts = [
            json.loads(line) for line in
            NETWORK_LOG.read_text(encoding='utf-8').splitlines() if line.strip()
        ]
    expected = set(all_nodes)
    executed = set(cases)
    gates = {
        'source_hashes_match': source_ok,
        'all_required_scenarios_present': (
            sorted(row['id'] for row in scenarios)
            == manifest['required_scenarios']),
        'all_scenarios_have_tests': all(
            row['test_count'] > 0 for row in scenarios),
        'all_scenarios_pass': all(row['passed'] for row in scenarios),
        'all_selected_tests_executed': executed == expected,
        'no_skipped_tests': all(
            row['status'] != 'skipped' for row in cases.values()),
        'no_failed_or_errored_tests': all(
            row['status'] == 'passed' for row in cases.values()),
        'no_network_attempts': network_attempts == [],
        'pytest_exit_zero': child_rc == 0 and not timed_out,
    }
    ok = all(gates.values())
    ended = utc_now()
    summary = {
        'schema': 'poly_weather.h070.summary.v1',
        'hypothesis': 'H-070',
        'started_utc': started,
        'ended_utc': ended,
        'runner_pid': os.getpid(),
        'child_pid': child_pid,
        'child_returncode': child_rc,
        'timed_out': timed_out,
        'child_peak_rss_bytes': peak_rss_bytes,
        'child_peak_rss_mib': peak_rss_mib,
        'unique_node_count': len(all_nodes),
        'executed_case_count': len(cases),
        'scenario_count': len(scenarios),
        'scenario_pass_count': sum(row['passed'] for row in scenarios),
        'gates': gates,
        'ok': ok,
        'verdict': (
            'OFFLINE_EXECUTION_SEMANTICS_SUPPORTED_EXTERNAL_E2E_BLOCKED'
            if ok else 'OFFLINE_EXECUTION_SEMANTICS_REJECTED'),
        'network_attempts': network_attempts,
        'external_status': manifest['external_status'],
        'scenarios': scenarios,
        'scope_boundary': {
            'offline_fake_exchange_only': True,
            'real_orders_submitted': 0,
            'live_account_orders_signed': 0,
            'credential_values_read_by_runner': 0,
            'pnl_computed': False,
        },
    }
    write_json(ARTIFACT / 'SUMMARY.json', summary)
    with (ARTIFACT / 'SCENARIO_RESULTS.tsv').open('w', encoding='utf-8') as fh:
        fh.write('scenario_id\tstatus\ttest_count\tfailed_test_count\n')
        for row in scenarios:
            fh.write(
                f"{row['id']}\t{'PASS' if row['passed'] else 'FAIL'}\t"
                f"{row['test_count']}\t{row['failed_test_count']}\n")
    write_json(ARTIFACT / 'RUN_STATUS.json', {
        'schema': 'poly_weather.h070.run_status.v1',
        'lifecycle': 'COMPLETE' if ok else 'REJECTED',
        'terminal_classification': summary['verdict'],
        'started_utc': started,
        'ended_utc': ended,
        'child_returncode': child_rc,
        'timed_out': timed_out,
        'child_peak_rss_bytes': peak_rss_bytes,
        'child_peak_rss_mib': peak_rss_mib,
        'observed_sources_sha256': observed_sources,
    })
    print(json.dumps({
        'ok': ok,
        'verdict': summary['verdict'],
        'unique_node_count': len(all_nodes),
        'scenario_pass_count': summary['scenario_pass_count'],
        'gates': gates,
    }, indent=2, sort_keys=True))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
