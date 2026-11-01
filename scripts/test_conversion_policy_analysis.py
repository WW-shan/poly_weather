import conversion_policy_analysis as cpa


def test_winner_accepts_bool_and_binary_dict():
    assert cpa._winner({'x': True}, 'x') is True
    assert cpa._winner({'x': {'yes': False, 'no': True}}, 'x') is False
    assert cpa._winner({'x': {'yes': False, 'no': False}}, 'x') is None


def test_render_markdown_contains_core_sections():
    metrics = {
        'conversion_contexts': 2,
        'events_with_conversions': 1,
        'k_distribution': {2: 2},
        'adjacent_conversions': 1,
        'bits_in_selected': 2,
        'pre_no_bits_covered': 2,
        'pre_no_complement_positive': 1,
        'pre_yes_complement_positive': 2,
        'minted_yes_shares': 10.0,
        'merge_1h': {'conversions_with_merge': 1, 'merged_shares': 5.0, 'selected_share': 1.0},
        'merge_6h': {'conversions_with_merge': 2, 'merged_shares': 10.0, 'selected_share': 1.0},
        'residual_shares': {},
        'residual_value': {},
        'event_cash_residual': {
            'all': {'events': 1, 'net': 1.0, 'mean_net': 1.0, 'positive_events': 1},
            'conversion_positive': {'events': 1, 'net': 1.0, 'mean_net': 1.0, 'positive_events': 1},
            'conversion_zero': {'events': 0, 'net': 0.0, 'mean_net': None, 'positive_events': 0},
            'conversion_ge_10': {'events': 0, 'net': 0.0, 'mean_net': None, 'positive_events': 0},
            'conversion_1_9': {'events': 1, 'net': 1.0, 'mean_net': 1.0, 'positive_events': 1},
        },
        'limitations': ['descriptive only'],
    }
    text = cpa.render_markdown(metrics)
    assert 'Target Conversion Policy' in text
    assert 'selected-bucket inventory reshaping' in text
    assert 'descriptive only' in text
