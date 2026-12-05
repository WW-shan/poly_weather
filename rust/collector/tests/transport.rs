use polyweather_collector::clob::parse_market_frame;
use polyweather_collector::journal::EventPayload;
use polyweather_collector::model::Side;
use rust_decimal::Decimal;
use serde_json::json;
use std::str::FromStr;

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("decimal")
}

#[test]
fn parses_full_depth_book_with_exchange_timestamp_and_metadata() {
    let raw = json!({
        "event_type": "book",
        "asset_id": "token-1",
        "market": "condition-1",
        "timestamp": "1700000000123",
        "hash": "book-hash",
        "tick_size": "0.01",
        "min_order_size": "5",
        "bids": [{"price": ".39", "size": "7"}, {"price": ".40", "size": "5"}],
        "asks": [{"price": ".45", "size": "8"}, {"price": ".46", "size": "9"}]
    })
    .to_string();
    let frame = parse_market_frame(&raw, 1_700_000_001_000).expect("frame parses");
    assert_eq!(frame.events.len(), 1);
    assert!(frame.rejected.is_empty());
    assert_eq!(frame.events[0].exchange_ts_ms, 1_700_000_000_123);
    let EventPayload::BookSnapshot(book) = &frame.events[0].payload else {
        panic!("expected book");
    };
    assert_eq!(book.token_id, "token-1");
    assert_eq!(book.hash.as_deref(), Some("book-hash"));
    assert_eq!(book.bids.len(), 2);
    assert_eq!(book.asks.len(), 2);
    assert_eq!(book.tick_size, Some(d("0.01")));
    assert_eq!(book.min_order_size, Some(d("5")));
}

#[test]
fn parses_price_changes_into_one_delta_per_token() {
    let raw = json!({
        "event_type": "price_change",
        "market": "condition-1",
        "timestamp": "1700000001123",
        "price_changes": [
            {"asset_id": "token-1", "price": ".45", "size": "3", "side": "SELL", "hash": "state-1", "best_bid": "0.40", "best_ask": "0.45"},
            {"asset_id": "token-2", "price": ".55", "size": "4", "side": "BUY"}
        ]
    })
    .to_string();
    let frame = parse_market_frame(&raw, 1_700_000_002_000).expect("frame parses");
    assert_eq!(frame.events.len(), 2);
    assert!(frame.rejected.is_empty());
    let mut tokens = Vec::new();
    for event in frame.events {
        let EventPayload::BookDelta(delta) = event.payload else {
            panic!("expected delta");
        };
        assert_eq!(delta.changes.len(), 1);
        if delta.token_id == "token-1" {
            assert_eq!(delta.hash.as_deref(), Some("state-1"));
            assert_eq!(delta.best_bid, Some(d("0.40")));
            assert_eq!(delta.best_ask, Some(d("0.45")));
        }
        tokens.push(delta.token_id);
    }
    tokens.sort();
    assert_eq!(tokens, vec!["token-1".to_string(), "token-2".to_string()]);
    let _ = Side::Sell;
}

#[test]
fn parses_public_trade_and_tick_change() {
    let trade = json!({
        "event_type": "last_trade_price",
        "asset_id": "token-1",
        "timestamp": "1700000002123",
        "price": ".41",
        "size": "3",
        "side": "BUY"
    })
    .to_string();
    let frame = parse_market_frame(&trade, 1_700_000_003_000).expect("trade parses");
    assert!(frame.rejected.is_empty());
    let EventPayload::PublicTrade(trade) = &frame.events[0].payload else {
        panic!("expected trade");
    };
    assert_eq!(trade.token_id, "token-1");
    assert_eq!(trade.price, d("0.41"));
    assert_eq!(trade.side, Side::Buy);

    let tick = json!({
        "event_type": "tick_size_change",
        "asset_id": "token-1",
        "timestamp": "1700000003123",
        "old_tick_size": "0.01",
        "new_tick_size": "0.001"
    })
    .to_string();
    let frame = parse_market_frame(&tick, 1_700_000_004_000).expect("tick parses");
    assert!(frame.rejected.is_empty());
    let EventPayload::TickSizeChange(tick) = &frame.events[0].payload else {
        panic!("expected tick");
    };
    assert_eq!(tick.new_tick_size, d("0.001"));
}

#[test]
fn rejects_malformed_book_prices() {
    let raw = json!({
        "event_type": "book",
        "asset_id": "token-1",
        "timestamp": "1700000000123",
        "bids": [{"price": "1.20", "size": "1"}],
        "asks": []
    })
    .to_string();
    assert!(parse_market_frame(&raw, 1_700_000_001_000).is_err());
}

#[test]
fn array_frame_keeps_valid_events_when_one_item_is_malformed() {
    let raw = json!([
        {
            "event_type": "last_trade_price",
            "asset_id": "token-1",
            "timestamp": "1700000002123",
            "price": ".41",
            "size": "3",
            "side": "BUY"
        },
        {
            "event_type": "book",
            "asset_id": "token-bad",
            "timestamp": "not-a-number",
            "bids": [],
            "asks": []
        },
        {
            "event_type": "last_trade_price",
            "asset_id": "token-2",
            "timestamp": "1700000003123",
            "price": ".42",
            "size": "4",
            "side": "SELL"
        }
    ])
    .to_string();
    let frame = parse_market_frame(&raw, 1_700_000_001_000).expect("frame parses");
    assert_eq!(frame.events.len(), 2);
    assert_eq!(frame.rejected.len(), 1);
    assert!(frame.rejected[0].contains("item 1"));
    let mut tokens = Vec::new();
    for event in frame.events {
        let EventPayload::PublicTrade(trade) = event.payload else {
            panic!("expected trade");
        };
        tokens.push(trade.token_id);
    }
    assert_eq!(tokens, vec!["token-1".to_string(), "token-2".to_string()]);
}

#[test]
fn array_frame_with_two_valid_items_reports_no_rejections() {
    let raw = json!([
        {
            "event_type": "last_trade_price",
            "asset_id": "token-1",
            "timestamp": "1700000002123",
            "price": ".41",
            "size": "3",
            "side": "BUY"
        },
        {
            "event_type": "tick_size_change",
            "asset_id": "token-2",
            "timestamp": "1700000003123",
            "old_tick_size": "0.01",
            "new_tick_size": "0.001"
        }
    ])
    .to_string();
    let frame = parse_market_frame(&raw, 1_700_000_001_000).expect("frame parses");
    assert_eq!(frame.events.len(), 2);
    assert!(frame.rejected.is_empty());
}

#[test]
fn unknown_event_types_are_not_counted_as_rejected() {
    let raw = json!([
        {
            "event_type": "last_trade_price",
            "asset_id": "token-1",
            "timestamp": "1700000002123",
            "price": ".41",
            "size": "3",
            "side": "BUY"
        },
        {"event_type": "future_event_type", "payload": {"ignored": true}}
    ])
    .to_string();
    let frame = parse_market_frame(&raw, 1_700_000_001_000).expect("frame parses");
    assert_eq!(frame.events.len(), 1);
    assert!(frame.rejected.is_empty());
}

/// Defect 1 precondition: both malformed shapes take the whole-frame `Err`
/// path rather than producing a `ParsedMarketFrame` with rejected items.
#[test]
fn malformed_top_level_frames_are_whole_frame_errors() {
    assert!(
        parse_market_frame("{not json", 1_700_000_001_000).is_err(),
        "invalid JSON must fail the whole frame"
    );
    assert!(
        parse_market_frame(r#"{"event_type":"book"}"#, 1_700_000_001_000).is_err(),
        "a single non-array object that fails validation must fail the whole frame"
    );
}
