use polyweather_collector::book::BookCache;
use polyweather_collector::model::{BookDelta, BookSnapshot, Level, LevelChange, Side};
use rust_decimal::Decimal;
use serde_json::Value;
use std::str::FromStr;

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("decimal")
}

fn levels(value: &Value) -> Vec<Level> {
    value
        .as_array()
        .expect("array")
        .iter()
        .map(|row| Level {
            price: d(row["price"].as_str().unwrap_or_default()),
            size: d(row["size"].as_str().unwrap_or_default()),
        })
        .collect()
}

#[test]
fn rust_book_cache_matches_python_oracle_normalization() {
    let input: Value =
        serde_json::from_str(include_str!("../../fixtures/oracle/book_cache_input.json"))
            .expect("input json");
    let expected: Value = serde_json::from_str(include_str!(
        "../../fixtures/oracle/book_cache_expected.json"
    ))
    .expect("expected json");
    let book = &input["book"];
    let delta = &input["delta"];
    let token = input["token_id"].as_str().expect("token");
    let snapshot = BookSnapshot {
        token_id: token.to_string(),
        exchange_ts_ms: book["timestamp"]
            .as_str()
            .expect("timestamp")
            .parse()
            .expect("timestamp number"),
        sequence: None,
        hash: book["hash"].as_str().map(ToString::to_string),
        bids: levels(&book["bids"]),
        asks: levels(&book["asks"]),
        tick_size: Some(d(book["tick_size"].as_str().expect("tick"))),
        min_order_size: Some(d(book["min_order_size"].as_str().expect("min size"))),
        market: None,
        neg_risk: None,
        version: None,
        last_trade_price: None,
    };
    let changes = delta["price_changes"]
        .as_array()
        .expect("changes")
        .iter()
        .map(|row| LevelChange {
            price: d(row["price"].as_str().expect("price")),
            size: d(row["size"].as_str().expect("size")),
            side: match row["side"].as_str().expect("side") {
                "SELL" => Side::Sell,
                "BUY" => Side::Buy,
                other => panic!("unexpected side {other}"),
            },
        })
        .collect();
    let delta = BookDelta {
        token_id: token.to_string(),
        exchange_ts_ms: delta["timestamp"]
            .as_str()
            .expect("timestamp")
            .parse()
            .expect("timestamp number"),
        sequence: None,
        hash: None,
        best_bid: None,
        best_ask: None,
        changes,
    };
    let mut cache = BookCache::new(8);
    cache.register(
        token,
        0,
        1,
        snapshot.tick_size,
        snapshot.min_order_size,
        None,
    );
    cache
        .apply_snapshot(&snapshot, snapshot.exchange_ts_ms, 0, 1)
        .expect("snapshot");
    cache
        .apply_delta(&delta, delta.exchange_ts_ms, 0, 1)
        .expect("delta");
    let actual = cache.snapshot(token).expect("snapshot");

    assert_eq!(actual.ready, expected["ready"].as_bool().expect("ready"));
    assert_eq!(
        actual.best_bid.map(|value| value.normalize().to_string()),
        expected["best_bid"].as_str().map(ToString::to_string)
    );
    assert_eq!(
        actual.best_ask.map(|value| value.normalize().to_string()),
        expected["best_ask"].as_str().map(ToString::to_string)
    );
    assert_eq!(
        actual
            .bids
            .iter()
            .map(|level| level.price.normalize().to_string())
            .collect::<Vec<_>>(),
        expected["bids"]
            .as_array()
            .expect("bids")
            .iter()
            .map(|level| level["price"].as_str().expect("price").to_string())
            .collect::<Vec<_>>()
    );
    assert_eq!(
        actual
            .asks
            .iter()
            .map(|level| level.size.normalize().to_string())
            .collect::<Vec<_>>(),
        expected["asks"]
            .as_array()
            .expect("asks")
            .iter()
            .map(|level| level["size"].as_str().expect("size").to_string())
            .collect::<Vec<_>>()
    );
}
