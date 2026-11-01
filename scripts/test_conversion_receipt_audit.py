import conversion_receipt_audit as cra


def test_positions_converted_topic_is_stable():
    assert cra.POSITIONS_CONVERTED.startswith('0x')
    assert len(cra.POSITIONS_CONVERTED) == 66
