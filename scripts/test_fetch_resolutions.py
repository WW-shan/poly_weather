import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_resolutions as fr


def test_parse_market_accepts_exclusive_winner():
    assert fr.parse_market(dict(closed=True, tokens=[
        dict(outcome='Yes', winner=False), dict(outcome='No', winner=True)])) == {
            'yes': False, 'no': True}


def test_parse_market_rejects_open_market():
    assert fr.parse_market(dict(closed=False, tokens=[
        dict(outcome='Yes', winner=False), dict(outcome='No', winner=False)])) is None


def test_parse_market_rejects_closed_but_unresolved():
    assert fr.parse_market(dict(closed=True, tokens=[
        dict(outcome='Yes', winner=False), dict(outcome='No', winner=False)])) is None


def test_market_status_separates_unresolved_from_network_error():
    assert fr.market_status(dict(closed=False, tokens=[])) == 'unresolved'
    assert fr.market_status(None) == 'error'
