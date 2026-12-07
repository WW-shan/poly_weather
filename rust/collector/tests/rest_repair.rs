use polyweather_collector::client::PublicClient;
use polyweather_collector::collector::repair_tokens;
use polyweather_collector::journal::{read_journal, EventPayload, JournalWriter};
use polyweather_collector::model::RestRepair;
use serde_json::{json, Value};
use std::collections::BTreeSet;
use std::io::{BufReader, Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use std::thread::{self, JoinHandle};
use std::time::Duration;
use tempfile::tempdir;
use tokio::sync::{Mutex, RwLock};
use url::Url;

struct FixtureServer {
    address: SocketAddr,
    stop: Arc<AtomicBool>,
    handle: Option<JoinHandle<()>>,
}

impl FixtureServer {
    fn start(body: Value) -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind fixture server");
        listener
            .set_nonblocking(true)
            .expect("fixture listener nonblocking");
        let address = listener.local_addr().expect("fixture address");
        let body = serde_json::to_vec(&body).expect("fixture json");
        let stop = Arc::new(AtomicBool::new(false));
        let thread_stop = Arc::clone(&stop);
        let handle = thread::spawn(move || {
            while !thread_stop.load(Ordering::SeqCst) {
                match listener.accept() {
                    Ok((mut stream, _)) => {
                        stream
                            .set_nonblocking(false)
                            .expect("fixture stream blocking");
                        stream
                            .set_read_timeout(Some(Duration::from_secs(2)))
                            .expect("fixture read timeout");
                        if read_http_request(&mut stream).is_ok() {
                            let _ = write_http_json(&mut stream, &body);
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
        }
    }

    fn clob_url(&self) -> Url {
        Url::parse(&format!("http://{}/", self.address)).expect("fixture url")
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

fn read_http_request(stream: &mut TcpStream) -> std::io::Result<()> {
    let mut request = Vec::new();
    let mut buffer = [0u8; 4096];
    loop {
        let read = stream.read(&mut buffer)?;
        if read == 0 {
            return Ok(());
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
            return Ok(());
        }
    }
}

fn write_http_json(stream: &mut TcpStream, body: &[u8]) -> std::io::Result<()> {
    let headers = format!(
        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
        body.len()
    );
    stream
        .write_all(headers.as_bytes())
        .and_then(|_| stream.write_all(body))
        .and_then(|_| stream.flush())
}

fn book(token: &str, timestamp: i64) -> Value {
    json!({
        "token_id": token,
        "timestamp": timestamp.to_string(),
        "hash": format!("hash-{token}"),
        "bids": [{"price": "0.40", "size": "5"}],
        "asks": [{"price": "0.45", "size": "7"}],
        "tick_size": "0.01",
        "min_order_size": "5"
    })
}

fn tokens() -> Vec<String> {
    vec!["token-a".to_string(), "token-b".to_string()]
}

fn client(server: &FixtureServer) -> PublicClient {
    PublicClient::with_base_urls(
        None,
        Url::parse("http://127.0.0.1:9/").expect("gamma fixture url"),
        server.clob_url(),
        Url::parse("http://127.0.0.1:9/").expect("data fixture url"),
    )
    .expect("fixture client")
}

fn rest_repairs(records: &[polyweather_collector::journal::JournalRecord]) -> Vec<&RestRepair> {
    records
        .iter()
        .filter_map(|record| match &record.payload {
            EventPayload::RestRepair(repair) => Some(repair),
            _ => None,
        })
        .collect()
}

#[tokio::test]
async fn complete_repair_records_requested_and_returned_tokens() {
    let server = FixtureServer::start(json!([book("token-a", 1_000), book("token-b", 1_001)]));
    let directory = tempdir().expect("tempdir");
    let journal_path = directory.path().join("events.jsonl");
    let writer = Arc::new(Mutex::new(
        JournalWriter::create(&journal_path, "rest-repair-complete").expect("journal"),
    ));
    let ready = Arc::new(RwLock::new(BTreeSet::new()));
    let last_error = Arc::new(Mutex::new(None));
    let event_count = Arc::new(AtomicU64::new(0));
    let append_errors = Arc::new(AtomicU64::new(0));
    let requested = tokens();

    repair_tokens(
        &client(&server),
        &writer,
        &event_count,
        &ready,
        &last_error,
        &append_errors,
        7,
        7,
        &requested,
        "fixture",
    )
    .await;

    assert_eq!(
        ready.read().await.clone(),
        requested.iter().cloned().collect::<BTreeSet<_>>(),
        "only fully journaled books may be ready"
    );
    writer
        .lock()
        .await
        .finish("test-complete")
        .expect("finish journal");
    let records = read_journal(&journal_path).expect("read journal");
    let repairs = rest_repairs(&records);
    assert_eq!(repairs.len(), 1);
    let repair = repairs[0];
    assert_eq!(repair.token_ids, requested);
    assert_eq!(
        repair.returned_token_ids,
        vec!["token-a".to_string(), "token-b".to_string()]
    );
    assert_eq!(
        repair.applied_token_ids,
        vec!["token-a".to_string(), "token-b".to_string()],
        "only durably journaled returned books count as applied repair evidence"
    );
    assert!(repair.ok);
    assert_eq!(repair.error, None);
}

#[tokio::test]
async fn partial_repair_is_recorded_as_failed_and_clears_readiness() {
    let server = FixtureServer::start(json!([book("token-a", 1_000)]));
    let directory = tempdir().expect("tempdir");
    let journal_path = directory.path().join("events.jsonl");
    let writer = Arc::new(Mutex::new(
        JournalWriter::create(&journal_path, "rest-repair-partial").expect("journal"),
    ));
    let ready = Arc::new(RwLock::new(BTreeSet::new()));
    let last_error = Arc::new(Mutex::new(None));
    let event_count = Arc::new(AtomicU64::new(0));
    let append_errors = Arc::new(AtomicU64::new(0));
    let requested = tokens();

    repair_tokens(
        &client(&server),
        &writer,
        &event_count,
        &ready,
        &last_error,
        &append_errors,
        7,
        7,
        &requested,
        "fixture",
    )
    .await;

    assert_eq!(
        ready.read().await.clone(),
        BTreeSet::from(["token-a".to_string()]),
        "a partial repair must journal the returned book and leave only the missing token unready"
    );
    writer
        .lock()
        .await
        .finish("test-partial")
        .expect("finish journal");
    let records = read_journal(&journal_path).expect("read journal");
    let repairs = rest_repairs(&records);
    assert_eq!(repairs.len(), 1);
    let repair = repairs[0];
    assert_eq!(repair.token_ids, requested);
    assert_eq!(repair.returned_token_ids, vec!["token-a".to_string()]);
    assert!(!repair.ok);
    assert!(
        repair
            .error
            .as_deref()
            .is_some_and(|error| error.contains("token-b")),
        "the failure must identify the omitted requested token: {:?}",
        repair.error
    );
    let repaired_tokens = records
        .iter()
        .filter_map(|record| match &record.payload {
            EventPayload::BookSnapshot(snapshot) => Some(snapshot.token_id.clone()),
            _ => None,
        })
        .collect::<Vec<_>>();
    assert_eq!(
        repaired_tokens,
        vec!["token-a".to_string()],
        "a partial repair must journal only the returned full-depth book"
    );
}

#[tokio::test]
async fn empty_repair_response_is_recorded_as_failed_and_clears_readiness() {
    let server = FixtureServer::start(json!([]));
    let directory = tempdir().expect("tempdir");
    let journal_path = directory.path().join("events.jsonl");
    let writer = Arc::new(Mutex::new(
        JournalWriter::create(&journal_path, "rest-repair-empty").expect("journal"),
    ));
    let ready = Arc::new(RwLock::new(BTreeSet::new()));
    let last_error = Arc::new(Mutex::new(None));
    let event_count = Arc::new(AtomicU64::new(0));
    let append_errors = Arc::new(AtomicU64::new(0));
    let requested = tokens();

    repair_tokens(
        &client(&server),
        &writer,
        &event_count,
        &ready,
        &last_error,
        &append_errors,
        7,
        7,
        &requested,
        "fixture",
    )
    .await;

    assert!(
        ready.read().await.is_empty(),
        "an empty response must not leave requested tokens ready"
    );
    writer
        .lock()
        .await
        .finish("test-empty")
        .expect("finish journal");
    let records = read_journal(&journal_path).expect("read journal");
    let repairs = rest_repairs(&records);
    assert_eq!(repairs.len(), 1);
    let repair = repairs[0];
    assert_eq!(repair.token_ids, requested);
    assert!(repair.returned_token_ids.is_empty());
    assert!(!repair.ok);
    assert!(repair.error.is_some());
    assert!(
        !records
            .iter()
            .any(|record| matches!(record.payload, EventPayload::BookSnapshot(_))),
        "an empty response must not journal a snapshot"
    );
}

#[cfg(unix)]
#[tokio::test]
async fn failed_snapshot_journal_append_does_not_mark_tokens_ready() {
    use std::ffi::CString;
    use std::fs::File;
    use std::os::unix::ffi::OsStrExt;

    let directory = tempdir().expect("tempdir");
    let fifo_path = directory.path().join("events.fifo");
    let fifo_name = CString::new(fifo_path.as_os_str().as_bytes()).expect("fifo path");
    let result = unsafe { libc::mkfifo(fifo_name.as_ptr(), 0o600) };
    assert_eq!(
        result,
        0,
        "mkfifo failed: {}",
        std::io::Error::last_os_error()
    );

    let reader_path = fifo_path.clone();
    let reader = thread::spawn(move || {
        let reader = File::open(reader_path).expect("open fifo reader");
        drop(BufReader::new(reader));
    });
    let writer = JournalWriter::create(&fifo_path, "rest-repair-failed-append")
        .expect("journal writer on fifo");
    reader.join().expect("fifo reader");

    let server = FixtureServer::start(json!([book("token-a", 1_000), book("token-b", 1_001)]));
    let writer = Arc::new(Mutex::new(writer));
    let ready = Arc::new(RwLock::new(tokens().into_iter().collect::<BTreeSet<_>>()));
    let last_error = Arc::new(Mutex::new(None));
    let event_count = Arc::new(AtomicU64::new(0));
    let append_errors = Arc::new(AtomicU64::new(0));
    let requested = tokens();

    repair_tokens(
        &client(&server),
        &writer,
        &event_count,
        &ready,
        &last_error,
        &append_errors,
        7,
        7,
        &requested,
        "fixture",
    )
    .await;

    assert!(
        ready.read().await.is_empty(),
        "tokens whose snapshot append failed must not remain ready"
    );
    let error = last_error.lock().await.clone();
    assert!(
        error
            .as_deref()
            .is_some_and(|error| error.contains("append") || error.contains("Broken pipe")),
        "the journal append failure must be retained: {error:?}"
    );
    assert!(
        append_errors.load(Ordering::SeqCst) > 0,
        "a failed snapshot append must be counted as an append error"
    );
}

#[test]
fn legacy_rest_repair_records_default_the_new_returned_token_list() {
    let legacy = json!({
        "shard": 3,
        "token_ids": ["token-a"],
        "received_at_ms": 42,
        "trigger": "periodic_resync",
        "ok": false,
        "error": "transport failure"
    });
    let repair: RestRepair = serde_json::from_value(legacy).expect("legacy record");
    assert_eq!(repair.token_ids, vec!["token-a".to_string()]);
    assert!(repair.returned_token_ids.is_empty());
    assert!(!repair.ok);
    let serialized = serde_json::to_value(&repair).expect("serialize legacy-compatible record");
    assert!(
        serialized.get("returned_token_ids").is_none(),
        "an empty new field must be omitted to preserve old journal hashes"
    );
}

#[tokio::test]
async fn duplicate_books_in_one_rest_response_are_reported_not_silently_dropped() {
    let server = FixtureServer::start(json!([
        book("token-a", 1_000),
        book("token-a", 1_000),
        book("token-b", 1_001)
    ]));
    let directory = tempdir().expect("tempdir");
    let journal_path = directory.path().join("events.jsonl");
    let writer = Arc::new(Mutex::new(
        JournalWriter::create(&journal_path, "rest-repair-duplicate").expect("journal"),
    ));
    let ready = Arc::new(RwLock::new(BTreeSet::new()));
    let last_error = Arc::new(Mutex::new(None));
    let event_count = Arc::new(AtomicU64::new(0));
    let append_errors = Arc::new(AtomicU64::new(0));
    let requested = tokens();

    repair_tokens(
        &client(&server),
        &writer,
        &event_count,
        &ready,
        &last_error,
        &append_errors,
        7,
        7,
        &requested,
        "fixture",
    )
    .await;

    writer
        .lock()
        .await
        .finish("test-duplicate")
        .expect("finish journal");
    let records = read_journal(&journal_path).expect("read journal");
    let repairs = rest_repairs(&records);
    assert_eq!(repairs.len(), 1);
    assert!(
        !repairs[0].ok,
        "a duplicate token row is a protocol anomaly and must fail the repair record"
    );
    assert!(
        repairs[0]
            .error
            .as_deref()
            .is_some_and(|error| error.contains("duplicate book")),
        "the duplicate must be named in the repair error: {:?}",
        repairs[0].error
    );
}

/// `/books` repair requests from every shard share one gate. With 25-token
/// shards a reconnect wave or a periodic resync issues several hundred
/// requests at once; unthrottled, that is a burst the public endpoint may
/// answer with 429s, which would turn a latency fix into a repair failure.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn books_requests_share_a_global_concurrency_and_rate_gate() {
    use std::sync::Mutex as StdMutex;
    use std::time::Instant;

    let in_flight = Arc::new(AtomicU64::new(0));
    let max_in_flight = Arc::new(AtomicU64::new(0));
    let arrivals = Arc::new(StdMutex::new(Vec::<Instant>::new()));
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0")
        .await
        .expect("bind throttle fixture");
    let address = listener.local_addr().expect("fixture address");
    let server = tokio::spawn({
        let in_flight = Arc::clone(&in_flight);
        let max_in_flight = Arc::clone(&max_in_flight);
        let arrivals = Arc::clone(&arrivals);
        async move {
            loop {
                let Ok((mut stream, _)) = listener.accept().await else {
                    return;
                };
                let in_flight = Arc::clone(&in_flight);
                let max_in_flight = Arc::clone(&max_in_flight);
                let arrivals = Arc::clone(&arrivals);
                tokio::spawn(async move {
                    arrivals.lock().expect("arrivals").push(Instant::now());
                    let now = in_flight.fetch_add(1, Ordering::SeqCst) + 1;
                    max_in_flight.fetch_max(now, Ordering::SeqCst);
                    let mut buf = [0u8; 4096];
                    let _ = tokio::io::AsyncReadExt::read(&mut stream, &mut buf).await;
                    tokio::time::sleep(Duration::from_millis(80)).await;
                    let body = "[]";
                    let response = format!(
                        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                        body.len(),
                        body
                    );
                    let _ =
                        tokio::io::AsyncWriteExt::write_all(&mut stream, response.as_bytes()).await;
                    let _ = tokio::io::AsyncWriteExt::shutdown(&mut stream).await;
                    in_flight.fetch_sub(1, Ordering::SeqCst);
                });
            }
        }
    });

    let client = PublicClient::with_base_urls(
        None,
        Url::parse("http://127.0.0.1:9/").expect("gamma fixture"),
        Url::parse(&format!("http://{address}/")).expect("clob fixture"),
        Url::parse("http://127.0.0.1:9/").expect("data fixture"),
    )
    .expect("fixture client")
    .with_books_gate(4, Duration::from_millis(25));
    let tokens = tokens();
    let mut tasks = Vec::new();
    for _ in 0..24 {
        let client = client.clone();
        let tokens = tokens.clone();
        tasks.push(tokio::spawn(async move {
            client.fetch_books_partial(&tokens).await.expect("books")
        }));
    }
    for task in tasks {
        task.await.expect("join");
    }
    server.abort();

    let observed_max = max_in_flight.load(Ordering::SeqCst);
    assert!(
        observed_max <= 4,
        "no more than four /books requests may be in flight, saw {observed_max}"
    );
    let mut arrival_times = arrivals.lock().expect("arrivals").clone();
    arrival_times.sort();
    let gaps: Vec<u128> = arrival_times
        .iter()
        .zip(arrival_times.iter().skip(1))
        .map(|(a, b)| b.duration_since(*a).as_millis())
        .collect();
    // A token-bucket style minimum spacing cannot be sub-millisecond tight
    // under a loaded test runner; require that the bursts are gone, i.e. the
    // mean spacing is close to the configured minimum.
    let mean = gaps.iter().sum::<u128>() as f64 / gaps.len().max(1) as f64;
    assert!(
        mean >= 20.0,
        "mean inter-request spacing {mean:.1}ms is below the configured 25ms gate"
    );
}

/// The first-book burst at startup is paced faster than the steady state so
/// the last shard's first snapshot is not delayed by the repair queue.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn books_gate_warms_up_before_settling_to_the_steady_spacing() {
    // The gate is internal; its behaviour is observed through the public
    // request path against a fixture that answers immediately. Requests issued
    // inside the warmup window must complete well inside the steady spacing.
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0")
        .await
        .expect("bind warmup fixture");
    let address = listener.local_addr().expect("fixture address");
    let server = tokio::spawn(async move {
        loop {
            let Ok((mut stream, _)) = listener.accept().await else {
                return;
            };
            tokio::spawn(async move {
                let mut buf = [0u8; 4096];
                let _ = tokio::io::AsyncReadExt::read(&mut stream, &mut buf).await;
                let body = "[]";
                let response = format!(
                    "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                    body.len(),
                    body
                );
                let _ = tokio::io::AsyncWriteExt::write_all(&mut stream, response.as_bytes()).await;
                let _ = tokio::io::AsyncWriteExt::shutdown(&mut stream).await;
            });
        }
    });
    let client = PublicClient::with_base_urls(
        None,
        Url::parse("http://127.0.0.1:9/").expect("gamma fixture"),
        Url::parse(&format!("http://{address}/")).expect("clob fixture"),
        Url::parse("http://127.0.0.1:9/").expect("data fixture"),
    )
    .expect("fixture client")
    .with_books_gate_and_warmup(
        1,
        Duration::from_millis(200),
        Duration::from_millis(5),
        Duration::from_secs(5),
    );
    let tokens = tokens();
    let started = std::time::Instant::now();
    for _ in 0..3 {
        let _ = client.fetch_books_partial(&tokens).await.expect("books");
    }
    let warm = started.elapsed();
    assert!(
        warm < Duration::from_millis(300),
        "three warmup requests must not wait on the 200ms steady spacing, took {warm:?}"
    );
    server.abort();
}
