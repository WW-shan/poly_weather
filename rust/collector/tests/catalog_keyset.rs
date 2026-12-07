use polyweather_collector::catalog::{parse_catalog_page, ProfileSpec};
use polyweather_collector::client::PublicClient;
use polyweather_collector::membership::{MembershipJournal, MembershipReason};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::Duration;
use url::Url;

fn profile(include_active: bool, include_closed: bool) -> ProfileSpec {
    ProfileSpec::from_toml_str(&format!(
        r#"
name = "test"
category = "test"
tag_slug = "weather"
include_active = {include_active}
include_closed = {include_closed}
min_volume_24h = "0"
catalog_poll_seconds = 10
trade_poll_seconds = 30
shard_size = 100
ready_timeout_seconds = 90
pilot_min_hours = 24
full_min_days = 7
full_min_active_events = 1
full_min_public_trades = 1
full_min_settled_legs = 1
min_leg_ready_fraction = "1"
max_unresolved_gap_seconds = 300
min_trade_coverage = "1"
queue_model = "public_l2_touch_conservative_v1"
"#
    ))
    .expect("profile parses")
}

fn event(markets: Value) -> Value {
    json!({
        "slug": "open-event",
        "active": true,
        "closed": false,
        "markets": markets,
    })
}

fn market(
    condition_id: &str,
    token_prefix: &str,
    active: bool,
    closed: bool,
    accepting_orders: bool,
) -> Value {
    json!({
        "conditionId": condition_id,
        "slug": condition_id,
        "question": "question",
        "active": active,
        "closed": closed,
        "acceptingOrders": accepting_orders,
        "orderPriceMinTickSize": "0.01",
        "orderMinSize": "5",
        "clobTokenIds": [format!("{token_prefix}-yes"), format!("{token_prefix}-no")],
        "outcomes": ["Yes", "No"],
    })
}

fn condition_ids(page: &polyweather_collector::catalog::CatalogPage) -> Vec<&str> {
    page.markets
        .iter()
        .map(|market| market.condition_id.as_str())
        .collect()
}

#[test]
fn parse_catalog_page_reads_the_keyset_events_object() {
    let page = json!({
        "events": [event(json!([market("0xkeyset", "keyset", true, false, true)]))],
        "next_cursor": "cursor-2",
    });

    let parsed = parse_catalog_page(&profile(true, false), &page, 1_000, "sha")
        .expect("keyset object parses");

    assert_eq!(condition_ids(&parsed), vec!["0xkeyset"]);
}

#[test]
fn parse_catalog_page_keeps_accepting_bare_event_arrays() {
    let page = json!([event(json!([market(
        "0xarray", "array", true, false, true
    )]))]);

    let parsed = parse_catalog_page(&profile(true, false), &page, 1_000, "sha")
        .expect("legacy bare array still parses");

    assert_eq!(condition_ids(&parsed), vec!["0xarray"]);
}

#[test]
fn parse_catalog_page_rejects_an_object_without_an_events_array() {
    let error = parse_catalog_page(
        &profile(true, false),
        &json!({"next_cursor": null}),
        1_000,
        "sha",
    )
    .expect_err("invalid keyset page must fail loudly");

    assert!(
        error.to_string().contains("events"),
        "error must identify the missing events array: {error}"
    );
}

#[test]
fn closed_market_inside_an_open_event_is_admitted_when_closed_is_enabled() {
    let page = json!({
        "events": [event(json!([market("0xclosed", "closed", false, true, false)]))],
        "next_cursor": null,
    });

    let parsed = parse_catalog_page(&profile(true, true), &page, 1_000, "sha")
        .expect("closed market parses");

    assert_eq!(condition_ids(&parsed), vec!["0xclosed"]);
    assert!(!parsed.markets[0].active);
    assert!(parsed.markets[0].closed);
}

#[test]
fn admission_honours_include_active_and_include_closed_independently() {
    let page = json!({
        "events": [event(json!([
            market("0xactive", "active", true, false, true),
            market("0xclosed", "closed", false, true, false),
        ]))],
        "next_cursor": null,
    });

    let active_only = parse_catalog_page(&profile(true, false), &page, 1_000, "sha")
        .expect("active-only page parses");
    assert_eq!(condition_ids(&active_only), vec!["0xactive"]);

    let closed_only = parse_catalog_page(&profile(false, true), &page, 1_000, "sha")
        .expect("closed-only page parses");
    assert_eq!(condition_ids(&closed_only), vec!["0xclosed"]);

    let both = parse_catalog_page(&profile(true, true), &page, 1_000, "sha")
        .expect("active-and-closed page parses");
    assert_eq!(condition_ids(&both), vec!["0xactive", "0xclosed"]);
}

#[test]
fn an_active_market_that_is_not_accepting_orders_is_still_admitted() {
    // `acceptingOrders` is point-in-time tradability metadata, not membership.
    // Dropping a paused active market creates both a universe hole and an
    // invisible transition when it stops or resumes accepting orders.
    let page = json!({
        "events": [event(json!([market("0xpaused", "paused", true, false, false)]))],
        "next_cursor": null,
    });

    let parsed = parse_catalog_page(&profile(true, true), &page, 1_000, "sha")
        .expect("paused market page parses");

    assert_eq!(condition_ids(&parsed), vec!["0xpaused"]);
    assert!(parsed.markets[0].active);
    assert!(!parsed.markets[0].closed);
    assert!(!parsed.markets[0].accepting_orders);
}

#[test]
fn an_outcome_token_list_change_creates_a_new_membership_epoch() {
    let page = json!({
        "events": [event(json!([market("0xchanged", "old", true, false, true)]))],
        "next_cursor": null,
    });
    let initial = parse_catalog_page(&profile(true, false), &page, 1_000, "sha")
        .expect("initial catalog parses")
        .markets
        .pop()
        .expect("initial market");
    let mut changed = initial.clone();
    changed.observed_at_ms = 2_000;
    changed.outcomes[0].token_id = "new-yes".to_string();

    let mut journal = MembershipJournal::new("session", 1_000);
    let first = journal
        .append(1_000, None, None, MembershipReason::Startup, vec![initial])
        .expect("first epoch")
        .expect("new condition");
    assert_eq!(first.sequence, 1);

    let second = journal
        .append(
            2_000,
            None,
            None,
            MembershipReason::CatalogNew,
            vec![changed],
        )
        .expect("changed outcome list appends")
        .expect("outcome change must create an epoch");

    assert_eq!(second.sequence, 2);
    assert_eq!(second.markets[0].condition_id, "0xchanged");
    assert_eq!(second.markets[0].outcomes[0].token_id, "new-yes");
    let tokens = journal.tokens_at(2_000);
    assert!(tokens.contains(&"new-yes".to_string()));
    assert!(
        tokens.contains(&"old-yes".to_string()),
        "removed legs have no unsubscription path and must remain represented"
    );
}

#[derive(Debug, Clone)]
struct RecordedRequest {
    path: String,
    query: BTreeMap<String, String>,
}

struct FixtureServer {
    address: SocketAddr,
    stop: Arc<AtomicBool>,
    handle: Option<JoinHandle<()>>,
    requests: Arc<Mutex<Vec<RecordedRequest>>>,
}

impl FixtureServer {
    fn start<F>(mut responder: F) -> Self
    where
        F: FnMut(usize, &RecordedRequest) -> Value + Send + 'static,
    {
        Self::start_with_status(move |index, request| (200, responder(index, request)))
    }

    fn start_with_status<F>(mut responder: F) -> Self
    where
        F: FnMut(usize, &RecordedRequest) -> (u16, Value) + Send + 'static,
    {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind fixture server");
        listener
            .set_nonblocking(true)
            .expect("fixture listener nonblocking");
        let address = listener.local_addr().expect("fixture address");
        let stop = Arc::new(AtomicBool::new(false));
        let thread_stop = Arc::clone(&stop);
        let requests = Arc::new(Mutex::new(Vec::new()));
        let thread_requests = Arc::clone(&requests);
        let handle = thread::spawn(move || {
            let mut request_index = 0;
            while !thread_stop.load(Ordering::SeqCst) {
                match listener.accept() {
                    Ok((mut stream, _)) => {
                        stream
                            .set_nonblocking(false)
                            .expect("fixture stream blocking");
                        stream
                            .set_read_timeout(Some(Duration::from_secs(2)))
                            .expect("fixture read timeout");
                        if let Ok(request) = read_http_request(&mut stream) {
                            let recorded = parse_request(&request);
                            thread_requests.lock().unwrap().push(recorded.clone());
                            let (status, response) = responder(request_index, &recorded);
                            let body = serde_json::to_vec(&response).expect("fixture json");
                            request_index += 1;
                            let _ = write_http_json(&mut stream, status, &body);
                        }
                    }
                    Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                        thread::sleep(Duration::from_millis(2));
                    }
                    Err(error) => panic!("fixture accept failed: {error}"),
                }
            }
        });
        Self {
            address,
            stop,
            handle: Some(handle),
            requests,
        }
    }

    fn gamma_url(&self) -> Url {
        Url::parse(&format!("http://{}/", self.address)).expect("fixture url")
    }

    fn requests(&self) -> Vec<RecordedRequest> {
        self.requests.lock().unwrap().clone()
    }
}

impl Drop for FixtureServer {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::SeqCst);
        if let Some(handle) = self.handle.take() {
            if let Err(payload) = handle.join() {
                if !thread::panicking() {
                    std::panic::resume_unwind(payload);
                }
            }
        }
    }
}

fn read_http_request(stream: &mut TcpStream) -> std::io::Result<Vec<u8>> {
    let mut request = Vec::new();
    let mut buffer = [0u8; 4096];
    loop {
        let read = stream.read(&mut buffer)?;
        if read == 0 {
            return Ok(request);
        }
        request.extend_from_slice(&buffer[..read]);
        let Some(headers_end) = request.windows(4).position(|window| window == b"\r\n\r\n") else {
            continue;
        };
        let headers = String::from_utf8_lossy(&request[..headers_end]);
        let content_length = headers
            .lines()
            .find_map(|line| {
                line.split_once(':').and_then(|(name, value)| {
                    name.eq_ignore_ascii_case("content-length")
                        .then(|| value.trim().parse::<usize>().ok())
                        .flatten()
                })
            })
            .unwrap_or(0);
        if request.len() >= headers_end + 4 + content_length {
            return Ok(request);
        }
    }
}

fn parse_request(request: &[u8]) -> RecordedRequest {
    let text = String::from_utf8_lossy(request);
    let target = text
        .lines()
        .next()
        .and_then(|line| line.split_whitespace().nth(1))
        .unwrap_or("/");
    let url = Url::parse(&format!("http://fixture{target}")).expect("request URL");
    RecordedRequest {
        path: url.path().to_string(),
        query: url
            .query_pairs()
            .into_owned()
            .collect::<BTreeMap<String, String>>(),
    }
}

fn write_http_json(stream: &mut TcpStream, status: u16, body: &[u8]) -> std::io::Result<()> {
    let reason = match status {
        200 => "OK",
        404 => "Not Found",
        503 => "Service Unavailable",
        _ => "Error",
    };
    let headers = format!(
        "HTTP/1.1 {status} {reason}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
        body.len()
    );
    stream
        .write_all(headers.as_bytes())
        .and_then(|_| stream.write_all(body))
        .and_then(|_| stream.flush())
}

fn client(server: &FixtureServer) -> PublicClient {
    PublicClient::with_base_urls(
        None,
        server.gamma_url(),
        Url::parse("http://127.0.0.1:9/").expect("clob fixture url"),
        Url::parse("http://127.0.0.1:9/").expect("data fixture url"),
    )
    .expect("fixture client")
}

#[tokio::test]
async fn catalog_fetch_follows_keyset_cursor_without_offset_pagination() {
    let server = FixtureServer::start(|index, _request| match index {
        0 => json!({
            "events": [event(json!([market("0xfirst", "first", true, false, true)]))],
            "next_cursor": "cursor-1",
        }),
        1 => json!({
            "events": [event(json!([market("0xsecond", "second", true, false, true)]))],
            "next_cursor": null,
        }),
        _ => panic!("unexpected extra catalog request"),
    });

    let page = client(&server)
        .fetch_catalog(&profile(true, false), 1_000)
        .await
        .expect("keyset catalog fetch succeeds");

    assert_eq!(condition_ids(&page), vec!["0xfirst", "0xsecond"]);
    let requests = server.requests();
    assert_eq!(requests.len(), 2);
    assert_eq!(requests[0].path, "/events/keyset");
    assert_eq!(
        requests[0].query.get("closed").map(String::as_str),
        Some("false")
    );
    assert_eq!(
        requests[0].query.get("order").map(String::as_str),
        Some("id")
    );
    assert_eq!(
        requests[0].query.get("ascending").map(String::as_str),
        Some("true")
    );
    assert_eq!(requests[0].query.get("after_cursor"), None);
    assert_eq!(
        requests[1].query.get("after_cursor").map(String::as_str),
        Some("cursor-1")
    );
    for request in &requests {
        assert!(
            !request.query.contains_key("offset"),
            "offset pagination is forbidden"
        );
    }
}

#[tokio::test]
async fn catalog_fetch_uses_closed_any_when_both_admission_flags_are_enabled() {
    let server = FixtureServer::start(|_, _request| json!({"events": [], "next_cursor": null}));

    client(&server)
        .fetch_catalog(&profile(true, true), 1_000)
        .await
        .expect("empty keyset page is valid");

    let requests = server.requests();
    assert_eq!(requests.len(), 1);
    assert_eq!(requests[0].path, "/events/keyset");
    assert_eq!(
        requests[0].query.get("closed").map(String::as_str),
        Some("any")
    );
}

#[tokio::test]
async fn catalog_fetch_rejects_has_more_without_a_cursor() {
    let server = FixtureServer::start(|_, _request| {
        json!({
            "events": [event(json!([market("0xtruncated", "truncated", true, false, true)]))],
            "has_more": true,
            "next_cursor": null,
        })
    });

    let error = client(&server)
        .fetch_catalog(&profile(true, false), 1_000)
        .await
        .expect_err("has_more=true without a cursor is a truncated catalog page");
    assert!(error.to_string().contains("next_cursor"));
    assert_eq!(server.requests().len(), 1);
}

#[tokio::test]
async fn catalog_fetch_rejects_a_repeated_page_with_a_new_cursor() {
    let server = FixtureServer::start(|index, _request| match index {
        0 => json!({
            "events": [event(json!([market("0xduplicate", "duplicate", true, false, true)]))],
            "next_cursor": "cursor-1",
        }),
        1 => json!({
            "events": [event(json!([market("0xduplicate", "duplicate", true, false, true)]))],
            "next_cursor": null,
        }),
        _ => panic!("unexpected extra catalog request"),
    });

    let error = client(&server)
        .fetch_catalog(&profile(true, false), 1_000)
        .await
        .expect_err("a repeated page with a new cursor must fail closed");

    assert!(
        error.to_string().contains("repeated page"),
        "error must identify repeated page content: {error}"
    );
    assert_eq!(
        server.requests().len(),
        2,
        "the loop must stop after detecting a repeated page"
    );
}

#[tokio::test]
async fn catalog_fetch_fails_on_a_repeated_next_cursor() {
    let server = FixtureServer::start(|_, _request| {
        json!({
            "events": [event(json!([market("0xloop", "loop", true, false, true)]))],
            "next_cursor": "same-cursor",
        })
    });

    let error = client(&server)
        .fetch_catalog(&profile(true, false), 1_000)
        .await
        .expect_err("a repeated cursor must fail loudly");

    assert!(
        error.to_string().contains("cursor"),
        "error must identify cursor repetition: {error}"
    );
    assert_eq!(
        server.requests().len(),
        2,
        "the loop must stop after detecting the repeated cursor"
    );
}

#[tokio::test]
async fn catalog_fetch_uses_offset_after_exhausted_keyset_server_failures() {
    let server = FixtureServer::start_with_status(move |_, request| match request.path.as_str() {
        "/events/keyset" => (503, json!({"error": "keyset unavailable"})),
        "/events" => (
            200,
            json!([event(json!([market(
                "0xoffset", "offset", true, false, true
            )]))]),
        ),
        path => panic!("unexpected catalog path: {path}"),
    });

    let page = client(&server)
        .fetch_catalog(&profile(true, false), 1_000)
        .await
        .expect("offset fallback should recover a keyset transport failure");

    assert_eq!(condition_ids(&page), vec!["0xoffset"]);
    assert_eq!(page.pagination.as_str(), "offset_fallback");
    assert!(!page.pagination_complete());
    let requests = server.requests();
    assert_eq!(
        requests.len(),
        4,
        "three keyset attempts plus one offset fallback"
    );
    assert!(requests[..3]
        .iter()
        .all(|request| request.path == "/events/keyset"));
    assert_eq!(requests[3].path, "/events");
    assert_eq!(
        requests[3].query.get("offset").map(String::as_str),
        Some("0")
    );
}

#[tokio::test]
async fn catalog_fetch_does_not_mask_a_keyset_client_status_with_offset_fallback() {
    let server = FixtureServer::start_with_status(move |_, request| match request.path.as_str() {
        "/events/keyset" => (404, json!({"error": "keyset endpoint removed"})),
        "/events" => (
            200,
            json!([event(json!([market(
                "0xoffset", "offset", true, false, true
            )]))]),
        ),
        path => panic!("unexpected catalog path: {path}"),
    });

    let error = client(&server)
        .fetch_catalog(&profile(true, false), 1_000)
        .await
        .expect_err("a 4xx contract response must not be hidden by the offset route");

    assert!(
        error.to_string().contains("404"),
        "the original client status must remain visible: {error}"
    );
    let requests = server.requests();
    assert_eq!(
        requests.len(),
        1,
        "the offset route must not be called after 4xx"
    );
    assert_eq!(requests[0].path, "/events/keyset");
}

#[tokio::test]
async fn offset_fallback_rejects_a_repeated_full_page_instead_of_claiming_completion() {
    let events = (0..100)
        .map(|index| {
            event(json!([market(
                &format!("0x{index:03}"),
                &format!("t{index:03}"),
                true,
                false,
                true
            )]))
        })
        .collect::<Vec<_>>();
    let server = FixtureServer::start_with_status(move |_, request| match request.path.as_str() {
        "/events/keyset" => (503, json!({"error": "keyset unavailable"})),
        "/events" => (200, json!(events)),
        path => panic!("unexpected catalog path: {path}"),
    });

    let error = client(&server)
        .fetch_catalog(&profile(true, false), 1_000)
        .await
        .expect_err("a repeated offset page is not a complete catalog");

    assert!(
        error.to_string().contains("repeated a page"),
        "error must name the repeated page: {error}"
    );
    let requests = server.requests();
    assert_eq!(
        requests.len(),
        5,
        "three keyset attempts plus exactly two offset pages before repetition"
    );
    assert!(requests[..3]
        .iter()
        .all(|request| request.path == "/events/keyset"));
    assert!(requests[3..]
        .iter()
        .all(|request| request.path == "/events"));
}
