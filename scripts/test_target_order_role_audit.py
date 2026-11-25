import target_order_role_audit as audit

TARGET = '0x' + '11' * 20
TOKEN = str(123456789)
EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'


def _word(value):
    if isinstance(value, str) and value.startswith('0x'):
        return value[2:].rjust(64, '0')
    return format(int(value), 'x').rjust(64, '0')


def _address_topic(address):
    return '0x' + address[2:].lower().rjust(64, '0')


def _log(maker, taker, token=TOKEN, side=0):
    data = ''.join([
        _word(side), _word(token), _word(1_000_000),
        _word(2_000_000), _word(0), _word(0), _word(0),
    ])
    return {
        'topics': [
            audit.ORDER_FILLED_TOPIC,
            '0x' + '22' * 32,
            _address_topic(maker),
            _address_topic(taker),
        ],
        'data': '0x' + data,
    }


def test_classify_target_as_maker_and_taker():
    receipt = {'logs': [_log(TARGET, '0x' + '33' * 20)]}
    rows = audit.classify_receipt(receipt, target=TARGET, assets={TOKEN})
    assert len(rows) == 1
    assert rows[0]['role'] == 'maker'


def test_classify_target_as_taker():
    receipt = {'logs': [_log('0x' + '33' * 20, TARGET)]}
    rows = audit.classify_receipt(receipt, target=TARGET, assets={TOKEN})
    assert rows[0]['role'] == 'taker'



def test_classify_target_taker_order_when_event_taker_is_exchange():
    receipt = {'logs': [_log(TARGET, EXCHANGE)]}
    rows = audit.classify_receipt(receipt, target=TARGET, assets={TOKEN})
    assert len(rows) == 1
    assert rows[0]['role'] == 'taker'
    assert rows[0]['order_role'] == 'taker'
    assert rows[0]['target_order'] is True
    assert rows[0]['event_role'] == 'maker'


def test_classify_counterparty_taker_is_not_a_target_order():
    receipt = {'logs': [_log('0x' + '33' * 20, TARGET)]}
    rows = audit.classify_receipt(receipt, target=TARGET, assets={TOKEN})
    assert rows[0]['role'] == 'taker'
    assert rows[0]['order_role'] is None
    assert rows[0]['target_order'] is False
    assert rows[0]['event_role'] == 'taker'


def test_classify_target_on_both_sides():
    receipt = {'logs': [_log(TARGET, TARGET)]}
    rows = audit.classify_receipt(receipt, target=TARGET, assets={TOKEN})
    assert rows[0]['role'] == 'both'


def test_classify_requires_matching_target_asset():
    receipt = {'logs': [_log(TARGET, '0x' + '33' * 20, token='999')]}
    assert audit.classify_receipt(
        receipt, target=TARGET, assets={TOKEN}) == []


def test_proxy_for_requests_converts_socks_shared_port_to_http_mixed_port():
    assert audit.requests_proxy('socks5h://127.0.0.1:10808') == (
        'http://127.0.0.1:10808')


def test_validate_fetch_fails_closed_when_every_batch_failed():
    import pytest
    with pytest.raises(RuntimeError, match='no receipts'):
        audit.validate_fetch({}, ['batch failed'])


def test_validate_fetch_fails_closed_on_missing_receipts():
    import pytest
    with pytest.raises(RuntimeError, match='missing 1'):
        audit.validate_fetch({'a': {}}, [], ['a', 'b'])
