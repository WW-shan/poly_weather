import asyncio

import pytest

import rtt_sampler


class FakeResponse:
    def raise_for_status(self):
        return None


class FakeClient:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.closed = False
        self.requests = 0

    async def get(self, url):
        self.requests += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def aclose(self):
        self.closed = True


def test_sampler_rotates_after_failure_and_counts_recovery():
    clients = [FakeClient([RuntimeError('boom')]), FakeClient([FakeResponse()])]
    rows = []
    errors = []
    ticks = iter([0.0, 0.25, 1.0, 1.4])
    nows = iter([100.0, 101.0, 102.0])

    sampler = rtt_sampler.RttSampler(
        client_factory=lambda: clients.pop(0),
        append_row=rows.append,
        error_sink=errors.append,
        now=lambda: next(nows),
        perf_counter=lambda: next(ticks),
    )

    async def run():
        first = await sampler.sample_once()
        second = await sampler.sample_once()
        await sampler.close()
        return first, second

    first, second = asyncio.run(run())
    assert first['http_ok'] is False
    assert first['rtt_seconds'] is None
    assert second['http_ok'] is True
    assert second['rtt_seconds'] == pytest.approx(0.4)
    assert sampler.failures == 1
    assert sampler.client_rotations == 1
    assert sampler.recoveries == 1
    assert len(sampler.samples) == 1
    assert errors and 'RTT:' in errors[0]
    assert rows == [first, second]


def test_new_rtt_client_is_read_only_http_client():
    client = rtt_sampler.new_rtt_client(None)
    assert client is not None
    asyncio.run(client.aclose())
