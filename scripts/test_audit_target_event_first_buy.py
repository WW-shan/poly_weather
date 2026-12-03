#!/usr/bin/env python3
"""Focused tests for the independent event-first audit."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_target_event_first_buy as audit


def test_same_compares_distinct_non_numeric_statuses_exactly():
    assert audit._same('DATA_BLOCKED', 'DATA_BLOCKED') is True
    assert audit._same('DATA_BLOCKED', 'REJECTED') is False
