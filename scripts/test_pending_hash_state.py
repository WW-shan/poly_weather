import pending_hash_state


def test_hash_state_retries_after_backoff_then_resolves():
    state = pending_hash_state.PendingHashState(
        max_attempts=3,
        retry_backoff=(0.25, 0.5),
        clock=lambda: 100.0,
    )
    assert state.observe('0xabc', seen_ts=99.0) is True
    first = state.next_request()
    assert first['hash'] == '0xabc'
    assert first['attempt'] == 1

    state.mark_error('0xabc', 'not found')
    assert state.next_request() is None
    assert state.next_request(now=100.25)['attempt'] == 2
    state.mark_resolved('0xabc', latency_ms=325.0)

    assert state.stats()['resolved'] == 1
    assert state.stats()['failed'] == 0
    assert state.stats()['fully_accounted'] is True


def test_hash_state_requeues_inflight_request_after_disconnect():
    state = pending_hash_state.PendingHashState(clock=lambda: 100.0)
    state.observe('0xabc', seen_ts=99.0)
    assert state.next_request()['attempt'] == 1

    state.mark_disconnect(now=100.1)

    retry = state.next_request(now=100.1)
    assert retry['hash'] == '0xabc'
    assert retry['attempt'] == 2


def test_hash_state_marks_exhausted_retries_as_failure():
    state = pending_hash_state.PendingHashState(
        max_attempts=2, retry_backoff=(0.0,), clock=lambda: 100.0)
    state.observe('0xabc', seen_ts=99.0)
    state.next_request()
    state.mark_error('0xabc', 'not found')
    state.next_request(now=100.0)
    state.mark_error('0xabc', 'not found')

    stats = state.stats()
    assert stats['failed'] == 1
    assert stats['resolved'] == 0
    assert stats['fully_accounted'] is True


def test_hash_state_counts_duplicate_frames_without_new_requests():
    state = pending_hash_state.PendingHashState(clock=lambda: 100.0)
    assert state.observe('0xabc', seen_ts=99.0) is True
    assert state.observe('0xabc', seen_ts=99.1) is False

    stats = state.stats()
    assert stats['messages'] == 2
    assert stats['duplicates'] == 1
    assert stats['unique'] == 1


def test_hash_state_limits_inflight_requests():
    state = pending_hash_state.PendingHashState(
        max_inflight=2, clock=lambda: 100.0)
    for value in ('0xa', '0xb', '0xc'):
        state.observe(value, seen_ts=99.0)

    assert state.next_request()['hash'] == '0xa'
    assert state.next_request()['hash'] == '0xb'
    assert state.next_request() is None


def test_hash_state_counts_unresolved_at_finalization():
    state = pending_hash_state.PendingHashState(clock=lambda: 100.0)
    state.observe('0xabc', seen_ts=99.0)
    state.next_request()

    assert state.finalize() == 1
    stats = state.stats()
    assert stats['unresolved'] == 1
    assert stats['fully_accounted'] is True
