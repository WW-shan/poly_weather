use polyweather_collector::execution::{ExecutionSimulator, OrderIntent, QueueModel};
use polyweather_collector::model::{
    BookSnapshot, FeeSchedule, Level, MarketMetadata, OutcomeLeg, PublicTrade, PublicTradeSource,
    Side,
};
use rust_decimal::Decimal;
use std::str::FromStr;

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("valid decimal")
}

fn market() -> MarketMetadata {
    MarketMetadata {
        condition_id: "c-dedup".to_string(),
        event_slug: "event".to_string(),
        slug: "market".to_string(),
        question: "question".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("1")),
        neg_risk: None,
        fee_schedule: Some(FeeSchedule {
            rate: Decimal::ZERO,
            exponent: 0,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: false,
            source: "test".to_string(),
        }),
        outcomes: vec![
            OutcomeLeg {
                token_id: "yes".to_string(),
                outcome_index: 0,
                label: "YES".to_string(),
            },
            OutcomeLeg {
                token_id: "no".to_string(),
                outcome_index: 1,
                label: "NO".to_string(),
            },
        ],
        observed_at_ms: 1_000,
        source: "test".to_string(),
    }
}

fn snapshot() -> BookSnapshot {
    BookSnapshot {
        token_id: "yes".to_string(),
        exchange_ts_ms: 1_000,
        sequence: Some(1),
        hash: Some("snapshot".to_string()),
        bids: vec![Level {
            price: d("0.30"),
            size: d("1"),
        }],
        asks: vec![Level {
            price: d("0.60"),
            size: d("1"),
        }],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("1")),
        market: None,
        neg_risk: None,
        version: None,
        last_trade_price: None,
    }
}

fn simulator_with_resting_buy(size: &str) -> ExecutionSimulator {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market());
    sim.apply_snapshot(&snapshot(), 1_000, 0, 1).expect("book");
    sim.submit_order(OrderIntent {
        order_id: "maker".to_string(),
        condition_id: "c-dedup".to_string(),
        token_id: "yes".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d(size),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("order");
    sim
}

fn trade(trade_id: Option<&str>) -> PublicTrade {
    PublicTrade {
        token_id: "yes".to_string(),
        exchange_ts_ms: 1_020,
        price: d("0.40"),
        size: d("2"),
        side: Side::Sell,
        trade_id: trade_id.map(str::to_string),
        source: PublicTradeSource::DataApi,
    }
}

#[test]
fn a_duplicate_public_trade_id_fills_at_most_once() {
    let mut sim = simulator_with_resting_buy("4");
    let first = sim
        .on_public_trade(&trade(Some("trade-1")), 1_020)
        .expect("first print");
    assert_eq!(first.len(), 1);
    assert_eq!(sim.inventory("yes"), d("2"));

    let duplicate = sim
        .on_public_trade(&trade(Some("trade-1")), 1_021)
        .expect("duplicate print");
    assert!(
        duplicate.is_empty(),
        "a repeated trade id must not fill twice"
    );
    assert_eq!(
        sim.inventory("yes"),
        d("2"),
        "the overlapping sweep must not inflate inventory"
    );
}

#[test]
fn ambiguous_prints_are_retained_within_a_sweep_and_collapsed_across_overlaps() {
    let mut sim = simulator_with_resting_buy("8");
    sim.on_public_trade(&trade(None), 1_020).expect("first row");
    sim.on_public_trade(&trade(None), 1_020)
        .expect("second distinct row");
    assert_eq!(
        sim.inventory("yes"),
        d("4"),
        "two identical rows in one sweep are two genuine fills"
    );

    sim.reset_public_trade_sweep();
    let overlapped = sim
        .on_public_trade(&trade(None), 1_020)
        .expect("overlapping re-sweep");
    assert!(
        overlapped.is_empty(),
        "a replay of the same payload occurrence must not fill again"
    );
    assert_eq!(sim.inventory("yes"), d("4"));
}
