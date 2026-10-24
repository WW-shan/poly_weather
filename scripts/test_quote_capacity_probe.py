#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quote_capacity_probe as qcp


def test_horizon_bucket_boundaries():
    assert qcp.horizon_bucket(2.99) == '0-3'
    assert qcp.horizon_bucket(3.0) == '3-6'
    assert qcp.horizon_bucket(11.999) == '9-12'
    assert qcp.horizon_bucket(12.0) == '12-24'
    assert qcp.horizon_bucket(47.9) == '24-48'
    assert qcp.horizon_bucket(72.0) == '48-72'
    assert qcp.horizon_bucket(72.1) is None


def test_crossing_channel_direct_and_complement():
    assert qcp.crossing_channel('no', 'SELL', 0.80) == 'direct_no'
    assert qcp.crossing_channel('no', 'SELL', 0.95) is None
    assert qcp.crossing_channel('yes', 'BUY', 0.05) == 'comp_yes'
    assert qcp.crossing_channel('yes', 'BUY', 0.20) is None
    assert qcp.crossing_channel('yes', 'SELL', 0.10) is None


if __name__ == '__main__':
    raise SystemExit('run with pytest')
