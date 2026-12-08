use crate::catalog::ShardCapacity;
use crate::client::PublicClient;
use crate::clob::{parse_market_frame, ParsedMarketEvent};
use crate::journal::{EventPayload, JournalError, JournalWriter};
use crate::membership::{MembershipJournal, MembershipReason};
use crate::model::{
    trade_identity_key, trade_occurrence_key, trade_payload_key, BookSnapshot, CatalogPollEvent,
    Gap, Heartbeat, LifecycleEvent, LifecycleState, MarketMetadata, PublicTrade, Reconnect,
    RestRepair, SettlementEvent, ShardRebalance, TimestampMs, TradeSweepEvent,
};
use crate::public_api::{GammaMarketResolution, PublicApiError};
use futures_util::{SinkExt, StreamExt};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet, HashSet, VecDeque};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use std::time::Duration;
use thiserror::Error;
use tokio::net::TcpStream;
use tokio::sync::{Mutex, Notify, RwLock, Semaphore};
use tokio::task::JoinHandle;
use tokio_rustls::rustls::pki_types::ServerName;
use tokio_rustls::rustls::{ClientConfig, RootCertStore};
use tokio_rustls::TlsConnector;
use tokio_socks::tcp::Socks5Stream;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::{MaybeTlsStream, WebSocketStream};
use url::Url;
use uuid::Uuid;

const DEFAULT_WS_URL: &str = "wss://ws-subscriptions-clob.polymarket.com/ws/market";

#[derive(Debug, Clone)]
pub struct CollectorOptions {
    pub profile_path: PathBuf,
    pub output_root: PathBuf,
    pub proxy: Option<String>,
    pub ws_url: String,
    pub duration: Option<Duration>,
    pub max_events: Option<u64>,
    pub max_markets: Option<usize>,
    pub min_free_bytes: Option<u64>,
}

impl CollectorOptions {
    pub fn new(profile_path: impl Into<PathBuf>, output_root: impl Into<PathBuf>) -> Self {
        Self {
            profile_path: profile_path.into(),
            output_root: output_root.into(),
            proxy: None,
            ws_url: DEFAULT_WS_URL.to_string(),
            duration: None,
            max_events: None,
            max_markets: None,
            min_free_bytes: None,
        }
    }
}

struct ConnectGate {
    slots: Semaphore,
    next_start: Mutex<tokio::time::Instant>,
    stagger: Duration,
}

impl ConnectGate {
    fn new(concurrency: usize, stagger: Duration) -> Self {
        Self {
            slots: Semaphore::new(concurrency.max(1)),
            next_start: Mutex::new(tokio::time::Instant::now()),
            stagger,
        }
    }

    async fn acquire(&self) -> tokio::sync::SemaphorePermit<'_> {
        let permit = self
            .slots
            .acquire()
            .await
            .expect("connection gate remains open");
        let mut next_start = self.next_start.lock().await;
        let now = tokio::time::Instant::now();
        let start_at = (*next_start).max(now);
        *next_start = start_at + self.stagger;
        drop(next_start);
        tokio::time::sleep_until(start_at).await;
        permit
    }
}

#[derive(Clone)]
struct ShardRuntime {
    ws_url: String,
    proxy: Option<String>,
    ready_timeout: Duration,
    book_resync: Option<Duration>,
    /// Run a full-depth REST repair before consuming the first websocket
    /// frame so point-in-time hash context exists. Disabled by socket-fixture
    /// unit tests that intentionally point the public client at a dead port.
    initial_anchor: bool,
    /// Reconnect a shard whose delivery latency stays above the threshold for
    /// the dwell window. `None` disables the watchdog (tests and smoke runs).
    latency_watchdog: Option<(Duration, Duration)>,
    /// Rolling per-token peak book activity used to plan shards (ADR-071).
    token_activity: Arc<Mutex<TokenActivity>>,
    /// Set when a plan has to overload a shard beyond the token or activity
    /// ceiling to stay inside the hard connection budget.
    capacity_infeasible: Arc<AtomicBool>,
    /// Set when an exact-close shard retirement could not be proven complete.
    /// Kept separate from activity planning so status evidence names the
    /// actual failure mode.
    retirement_failed: Arc<AtomicBool>,
    /// Watchdog trips per shard, kept for the latency-split decision.
    watchdog_trips: Arc<Mutex<BTreeMap<u32, VecDeque<TimestampMs>>>>,
    connect_gate: Arc<ConnectGate>,
    client: PublicClient,
    writer: Arc<Mutex<JournalWriter>>,
    stop: Arc<AtomicBool>,
    event_count: Arc<AtomicU64>,
    append_errors: Arc<AtomicU64>,
    parse_errors: Arc<AtomicU64>,
    ready_tokens: Arc<RwLock<BTreeSet<String>>>,
    last_error: Arc<Mutex<LastErrorHistory>>,
}

/// Separate append-only membership from the set of legs that currently have a
/// live websocket subscription. A closed condition stays in `membership` for
/// point-in-time replay, but its legs must leave `subscribed` so closed markets
/// do not consume the measured connection budget for the rest of the session.
#[derive(Debug, Clone, Default)]
struct SubscriptionRegistry {
    membership: BTreeSet<String>,
    subscribed: BTreeSet<String>,
    /// Every token ever admitted for a condition, not just the latest outcome
    /// list. This is needed when an outcome-list change leaves old legs in the
    /// append-only membership history.
    condition_tokens: BTreeMap<String, BTreeSet<String>>,
    peak_subscribed: usize,
}

impl SubscriptionRegistry {
    fn new<I>(tokens: I) -> Self
    where
        I: IntoIterator<Item = String>,
    {
        let mut registry = Self::default();
        registry.subscribe(tokens);
        registry
    }

    fn from_markets(markets: &[MarketMetadata]) -> Self {
        let tokens = markets
            .iter()
            .filter(|market| market.active && !market.closed)
            .flat_map(|market| market.outcomes.iter().map(|leg| leg.token_id.clone()))
            .collect::<Vec<_>>();
        let mut registry = Self::new(tokens);
        registry.record_condition_tokens(markets);
        registry
    }

    /// Union one admitted catalog epoch into the condition-to-token history.
    /// A token removed from a later outcome list remains addressable for an
    /// exact close of that condition.
    fn record_condition_tokens(&mut self, markets: &[MarketMetadata]) {
        for market in markets {
            let condition_id = market.condition_id.to_ascii_lowercase();
            let tokens = market
                .outcomes
                .iter()
                .map(|leg| leg.token_id.clone())
                .collect::<BTreeSet<_>>();
            self.membership.extend(tokens.iter().cloned());
            self.condition_tokens
                .entry(condition_id)
                .or_default()
                .extend(tokens);
        }
    }

    fn tokens_for_condition(&self, condition_id: &str) -> BTreeSet<String> {
        self.condition_tokens
            .get(&condition_id.to_ascii_lowercase())
            .cloned()
            .unwrap_or_default()
    }

    /// Retire every token ever associated with a condition. The caller's
    /// message tokens are a fallback for journals where the condition map was
    /// not populated (for example, a legacy caller).
    fn retire_condition(&mut self, condition_id: &str, fallback: &[String]) -> BTreeSet<String> {
        let mut candidates = self.tokens_for_condition(condition_id);
        candidates.extend(fallback.iter().cloned());
        self.retire(&candidates)
    }

    /// Record tokens observed in an append-only membership epoch. This does
    /// not create a subscription and does not change the capacity high-water
    /// mark.
    fn record_membership<I>(&mut self, tokens: I)
    where
        I: IntoIterator<Item = String>,
    {
        self.membership.extend(tokens);
    }

    /// Add tokens to the live subscription set. Newly listed legs are also
    /// membership observations even when the caller only passes the shard
    /// delta.
    fn subscribe<I>(&mut self, tokens: I)
    where
        I: IntoIterator<Item = String>,
    {
        for token in tokens {
            self.membership.insert(token.clone());
            self.subscribed.insert(token);
        }
        self.peak_subscribed = self.peak_subscribed.max(self.subscribed.len());
    }

    /// Remove tokens from the live subscription set while retaining both the
    /// historical membership set and the session peak. Returns only tokens
    /// that were actually subscribed, making duplicate retirement messages
    /// harmless.
    fn retire(&mut self, tokens: &BTreeSet<String>) -> BTreeSet<String> {
        let mut retired = BTreeSet::new();
        for token in tokens {
            if self.subscribed.remove(token) {
                retired.insert(token.clone());
            }
        }
        retired
    }

    fn subscribed(&self) -> &BTreeSet<String> {
        &self.subscribed
    }

    fn counts(&self) -> (usize, usize, usize) {
        (
            self.membership.len(),
            self.subscribed.len(),
            self.peak_subscribed,
        )
    }
}

/// A condition whose exact public close has been journaled. The main loop
/// consumes this after the record is durable so a replay can reconstruct the
/// closed market while the live websocket budget is reclaimed.
#[derive(Debug, Clone)]
struct ConditionRetirement {
    condition_id: String,
    tokens: Vec<String>,
    /// Journal sequence of the durable terminal lifecycle record that produced
    /// this message. The main loop retires only when this is still the latest
    /// lifecycle observation for the condition.
    lifecycle_sequence: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct ConditionLifecycleState {
    journal_sequence: u64,
    terminal: bool,
    terminal_at_ms: Option<TimestampMs>,
    latest_exchange_ts_ms: TimestampMs,
}

type ConditionLifecycleRegistry = BTreeMap<String, ConditionLifecycleState>;

fn retirement_is_current(
    states: &ConditionLifecycleRegistry,
    retirement: &ConditionRetirement,
) -> bool {
    states
        .get(&retirement.condition_id.to_ascii_lowercase())
        .is_some_and(|state| {
            state.terminal && state.journal_sequence == retirement.lifecycle_sequence
        })
}

fn close_lifecycle_is_newer(
    states: &ConditionLifecycleRegistry,
    condition_id: &str,
    closed_at_ms: TimestampMs,
) -> bool {
    states
        .get(&condition_id.to_ascii_lowercase())
        .is_none_or(|state| {
            closed_at_ms >= state.latest_exchange_ts_ms
                && (!state.terminal
                    || state
                        .terminal_at_ms
                        .is_none_or(|previous| closed_at_ms > previous))
        })
}

#[derive(Debug, Clone, Serialize)]
pub struct CollectorReport {
    pub schema: String,
    pub session_id: String,
    pub profile: String,
    pub profile_sha256: String,
    pub journal_path: String,
    pub manifest_path: String,
    pub started_at_ms: TimestampMs,
    pub ended_at_ms: TimestampMs,
    pub records: u64,
    pub append_errors: u64,
    pub membership_epochs: usize,
    /// Append-only historical membership observed by this session.
    pub registered_tokens: usize,
    pub membership_tokens: usize,
    pub subscribed_tokens: usize,
    pub peak_subscribed_tokens: usize,
    pub ready_tokens: usize,
    pub shard_capacity: ShardCapacity,
    pub status: String,
    pub stop_reason: String,
    pub last_error: Option<String>,
    pub pnl_status: String,
    pub production: String,
}

fn collector_status(ready_tokens: usize, append_errors: u64, parse_errors: u64) -> &'static str {
    if ready_tokens == 0 || append_errors > 0 || parse_errors > 0 {
        "degraded"
    } else {
        "stopped"
    }
}

#[derive(Debug, Error)]
pub enum CollectorError {
    #[error("profile error: {0}")]
    Profile(String),
    #[error("collector io error: {0}")]
    Io(String),
    #[error("collector api error: {0}")]
    Api(String),
    #[error("collector journal error: {0}")]
    Journal(String),
    #[error("collector error: {0}")]
    Message(String),
}

impl From<PublicApiError> for CollectorError {
    fn from(value: PublicApiError) -> Self {
        Self::Api(value.to_string())
    }
}

impl From<JournalError> for CollectorError {
    fn from(value: JournalError) -> Self {
        Self::Journal(value.to_string())
    }
}

/// Grace period before a planned stop so every shard can complete one full
/// REST resync cycle. A deadline can land in the middle of a transient
/// `repair_required` window; without this, the end-of-window fidelity gate
/// would fail on timing rather than on a real hole. `book_resync_seconds` is
/// the phase-independent upper bound: every shard's next tick is at most one
/// interval away, and the extra 30 s lets the HTTP request and its retries
/// finish before the shard tasks are aborted.
fn end_of_window_drain(resync: Option<Duration>) -> Option<Duration> {
    resync
        .filter(|interval| !interval.is_zero())
        // One full resync interval gets the last periodic repair to start;
        // the repair path can make three 30-second `/books` attempts with
        // short backoffs. A 120-second grace ensures that a tick which lands
        // just after the deadline can finish instead of being aborted mid-
        // repair and failing the final replay-fidelity gate.
        .map(|interval| interval + Duration::from_secs(120))
}

/// Reconnect policy for one websocket shard when its delivery falls behind.
///
/// Measured on the live public feed (2026-12-06): most connections deliver
/// `price_change` frames with `received - server_timestamp` of 200-500 ms, but
/// a minority enter a backlog state in which that latency grows linearly for
/// as long as the connection lives (v3 reached 538 s after 43 minutes with no
/// reconnect; individual v4 connections reached 250-400 s). A backlog that is
/// never cleared distorts receive-time replay, because a book delta from
/// several minutes ago is applied as if it had just arrived. Reconnecting
/// that shard is the only measured remedy: it costs one recorded gap plus a
/// REST repair, which the journal already models honestly.
///
/// A trip requires the latency to stay above `threshold_ms` continuously for
/// `dwell_ms`, with at least [`MIN_SAMPLES`] samples in the episode. A single
/// spike, a clock adjustment, or a brief stall therefore cannot cause a
/// reconnect storm.
#[derive(Debug, Clone)]
struct LatencyWatchdog {
    threshold_ms: TimestampMs,
    dwell_ms: TimestampMs,
    episode_start_ms: Option<TimestampMs>,
    samples: u32,
}

/// Minimum above-threshold samples before a trip. With busy shards producing
/// tens of frames per second, a real backlog supplies this within a second;
/// a quiet shard that sees three frames in a minute is never mistaken for one.
const LATENCY_WATCHDOG_MIN_SAMPLES: u32 = 20;

impl LatencyWatchdog {
    fn new(threshold_ms: TimestampMs, dwell_ms: TimestampMs) -> Self {
        Self {
            threshold_ms,
            dwell_ms,
            episode_start_ms: None,
            samples: 0,
        }
    }

    /// Record one delivery observation. Returns true when the shard should be
    /// reconnected. `now_ms` is the local receive time and `latency_ms` is
    /// `received - exchange_timestamp` for the frame.
    fn observe(&mut self, now_ms: TimestampMs, latency_ms: TimestampMs) -> bool {
        if latency_ms < self.threshold_ms {
            self.episode_start_ms = None;
            self.samples = 0;
            return false;
        }
        let start = *self.episode_start_ms.get_or_insert(now_ms);
        self.samples = self.samples.saturating_add(1);
        if self.samples < LATENCY_WATCHDOG_MIN_SAMPLES {
            return false;
        }
        now_ms.saturating_sub(start) >= self.dwell_ms
    }
}

pub fn disk_reserve_breached(free_bytes: u64, reserve_bytes: u64) -> bool {
    free_bytes < reserve_bytes
}

#[cfg(unix)]
pub fn available_bytes(path: &Path) -> Option<u64> {
    use std::ffi::CString;
    use std::os::unix::ffi::OsStrExt;
    let path_bytes = CString::new(path.as_os_str().as_bytes()).ok()?;
    // SAFETY: `path_bytes` is a valid NUL-terminated path and `stat` points to
    // zeroed storage owned by this function. `statvfs` only writes into it on
    // success.
    let mut stat: libc::statvfs = unsafe { std::mem::zeroed() };
    // SAFETY: both pointers are valid for the duration of the call.
    if unsafe { libc::statvfs(path_bytes.as_ptr(), &mut stat) } != 0 {
        return None;
    }
    let block_size = if stat.f_frsize > 0 {
        stat.f_frsize
    } else {
        stat.f_bsize
    };
    Some((stat.f_bavail as u64).saturating_mul(block_size as u64))
}

#[cfg(not(unix))]
pub fn available_bytes(_path: &Path) -> Option<u64> {
    None
}

/// Acquire the per-`(output_root, profile)` single-collector lock.
///
/// The returned `File` owns an exclusive `flock`. It must stay alive for the
/// whole collector run; the OS releases the lock automatically when the file
/// is closed or the process dies, so a crashed collector cannot wedge the next
/// run behind a stale PID file.
#[cfg(unix)]
fn acquire_collector_lock(
    output_root: &Path,
    profile_name: &str,
) -> Result<std::fs::File, CollectorError> {
    use std::os::unix::io::AsRawFd;

    let profile_root = output_root.join(profile_name);
    std::fs::create_dir_all(&profile_root).map_err(|error| {
        CollectorError::Io(format!(
            "create collector output {}: {error}",
            profile_root.display()
        ))
    })?;
    let lock_path = profile_root.join("collector.lock");
    let file = std::fs::OpenOptions::new()
        .create(true)
        .read(true)
        .write(true)
        .truncate(false)
        .open(&lock_path)
        .map_err(|error| {
            CollectorError::Io(format!(
                "open collector lock {}: {error}",
                lock_path.display()
            ))
        })?;
    // SAFETY: `file` owns a valid descriptor that remains open for the
    // lifetime of the returned handle; `flock` only acts on that descriptor.
    let result = unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) };
    if result != 0 {
        let error = std::io::Error::last_os_error();
        if error.kind() == std::io::ErrorKind::WouldBlock {
            return Err(CollectorError::Message(format!(
                "another collector is already running for profile {} (lock {} is held)",
                profile_name,
                lock_path.display()
            )));
        }
        return Err(CollectorError::Io(format!(
            "acquire collector lock {}: {error}",
            lock_path.display()
        )));
    }
    Ok(file)
}

#[cfg(not(unix))]
#[allow(clippy::unnecessary_wraps)]
fn acquire_collector_lock(
    _output_root: &Path,
    _profile_name: &str,
) -> Result<std::fs::File, CollectorError> {
    // Failing closed is safer than running two collectors. This target is
    // shipped for Unix hosts; a non-Unix port must supply an equivalent
    // OS-level lock rather than a PID-file heuristic.
    Err(CollectorError::Message(
        "single-instance collector locking requires Unix flock on this platform".to_string(),
    ))
}

pub async fn run_collector(options: CollectorOptions) -> Result<CollectorReport, CollectorError> {
    let _ = tokio_rustls::rustls::crypto::ring::default_provider().install_default();
    let profile_text = std::fs::read_to_string(&options.profile_path)
        .map_err(|error| CollectorError::Io(error.to_string()))?;
    let profile_sha256 = crate::denominators::sha256_hex(profile_text.as_bytes());
    let profile = crate::catalog::ProfileSpec::from_toml_str(&profile_text)
        .map_err(|error| CollectorError::Profile(error.to_string()))?;
    if profile.shard_size == 0 {
        return Err(CollectorError::Profile(
            "shard_size must be positive".to_string(),
        ));
    }

    // Hold this for the entire run. It deliberately precedes session-dir
    // creation and every public request: two collectors for the same profile
    // would multiply request rate and produce overlapping journals that a
    // later coverage run could conflate.
    let _collector_lock = acquire_collector_lock(&options.output_root, &profile.name)?;

    let proxy = options
        .proxy
        .as_deref()
        .map(str::trim)
        .filter(|value| !value.is_empty())
        .map(ToString::to_string);
    // Repair requests from every shard share one gate: at most 8 in flight
    // and at least 50 ms between starts, i.e. a sustained ceiling of about
    // 20 requests/s, so a reconnect wave across ~240 small shards is paced
    // instead of arriving as a burst (ADR-069).
    let client = PublicClient::new(proxy.as_deref())?.with_books_gate_and_warmup(
        8,
        Duration::from_millis(50),
        Duration::from_millis(10),
        Duration::from_secs(120),
    );
    let started_at_ms = now_ms();
    let session_id = Uuid::new_v4().simple().to_string();
    let session_dir = options.output_root.join(&profile.name).join(&session_id);
    std::fs::create_dir_all(&session_dir).map_err(|error| CollectorError::Io(error.to_string()))?;
    let journal_path = session_dir.join("events.jsonl.gz");
    let status_path = session_dir.join("status.json");
    let manifest_path = session_dir.join("manifest.json");
    if let Some(reserve) = options.min_free_bytes {
        if let Some(free) = available_bytes(&session_dir) {
            if disk_reserve_breached(free, reserve) {
                return Err(CollectorError::Message(format!(
                    "free space {free} bytes is below disk reserve {reserve} bytes"
                )));
            }
        }
    }

    let market_limit = options.max_markets;
    let mut initial_catalog = client.fetch_catalog(&profile, started_at_ms).await?;
    let mut initial_truncated = false;
    if let Some(limit) = market_limit {
        let original_markets = initial_catalog.markets.len();
        initial_catalog.markets.truncate(limit);
        initial_truncated = original_markets > initial_catalog.markets.len();
    }
    enrich_missing_catalog_metadata(&client, &mut initial_catalog.markets, &BTreeMap::new()).await;
    if initial_catalog.markets.is_empty() {
        return Err(CollectorError::Message(
            "profile admitted no active markets".to_string(),
        ));
    }
    // PIT admission starts only after the catalog and its required enrichment
    // are actually available to this process. The request-start timestamp
    // would otherwise backdate membership by the whole fetch duration.
    let initial_observed_at_ms = now_ms();
    let mut membership = MembershipJournal::new(session_id.clone(), initial_observed_at_ms);
    let latest_markets = Arc::new(RwLock::new(
        initial_catalog
            .markets
            .iter()
            .cloned()
            .map(|market| (market.condition_id.clone(), market))
            .collect::<BTreeMap<String, MarketMetadata>>(),
    ));
    let pending_resolutions = Arc::new(Mutex::new(BTreeMap::<String, MarketMetadata>::new()));
    let settled_conditions = Arc::new(Mutex::new(BTreeSet::<String>::new()));
    {
        let settled = settled_conditions.lock().await;
        let mut pending = pending_resolutions.lock().await;
        for market in initial_catalog
            .markets
            .iter()
            .filter(|market| market.closed)
        {
            queue_resolution_candidate(&mut pending, &settled, market);
        }
    }
    let initial_epoch = membership
        .append(
            initial_observed_at_ms,
            initial_catalog
                .source_sha256
                .as_deref()
                .map(|_| initial_observed_at_ms),
            initial_catalog.source_sha256.clone(),
            MembershipReason::Startup,
            initial_catalog.markets.clone(),
        )
        .map_err(|error| CollectorError::Message(error.to_string()))?
        .ok_or_else(|| CollectorError::Message("initial membership was empty".to_string()))?;

    let mut writer = JournalWriter::create_compressed(&journal_path, &session_id)?;
    writer.append(
        EventPayload::Membership(initial_epoch),
        initial_observed_at_ms,
        initial_observed_at_ms,
        None,
        1,
    )?;
    writer.append(
        EventPayload::CatalogPoll(catalog_poll_event(
            &initial_catalog,
            initial_observed_at_ms,
            initial_truncated,
        )),
        initial_observed_at_ms,
        initial_observed_at_ms,
        None,
        1,
    )?;
    let writer = Arc::new(Mutex::new(writer));
    let stop = Arc::new(AtomicBool::new(false));
    let shutdown_reason: Arc<Mutex<Option<String>>> = Arc::new(Mutex::new(None));
    #[cfg(unix)]
    {
        let stop = Arc::clone(&stop);
        let shutdown_reason = Arc::clone(&shutdown_reason);
        tokio::spawn(async move {
            let Ok(mut signal) =
                tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
            else {
                return;
            };
            signal.recv().await;
            *shutdown_reason.lock().await = Some("interrupted".to_string());
            stop.store(true, Ordering::SeqCst);
        });
    }
    let event_count = Arc::new(AtomicU64::new(2));
    let append_errors = Arc::new(AtomicU64::new(0));
    let parse_errors = Arc::new(AtomicU64::new(0));
    let ready_tokens = Arc::new(RwLock::new(BTreeSet::<String>::new()));
    let subscriptions = Arc::new(RwLock::new(SubscriptionRegistry::from_markets(
        &initial_catalog.markets,
    )));
    let condition_lifecycle = Arc::new(Mutex::new(ConditionLifecycleRegistry::new()));
    let initial_tokens = subscriptions
        .read()
        .await
        .subscribed()
        .iter()
        .cloned()
        .collect::<Vec<_>>();
    let (retirement_tx, mut retirement_rx) =
        tokio::sync::mpsc::unbounded_channel::<ConditionRetirement>();
    let last_error = Arc::new(Mutex::new(VecDeque::new()));

    let mut tasks: Vec<JoinHandle<()>> = Vec::new();
    let mut next_shard_id = 0u32;
    let mut live_shards: BTreeMap<u32, ShardHandle> = BTreeMap::new();
    // Rolling per-token peak activity and per-shard watchdog trips. Neither
    // is reset by a rebalance: quiet tokens decay out of the five-minute
    // window, while a shard that keeps tripping must remain visible long
    // enough to be split into smaller connections.
    let token_activity = Arc::new(Mutex::new(TokenActivity::new()));
    let watchdog_trips: Arc<Mutex<BTreeMap<u32, VecDeque<TimestampMs>>>> =
        Arc::new(Mutex::new(BTreeMap::new()));
    let connect_gate = Arc::new(ConnectGate::new(
        profile.connect_concurrency.max(1),
        Duration::from_millis(profile.connect_stagger_ms),
    ));
    let shard_runtime = ShardRuntime {
        ws_url: options.ws_url.clone(),
        proxy,
        ready_timeout: Duration::from_secs(profile.ready_timeout_seconds.max(1)),
        book_resync: (profile.book_resync_seconds > 0)
            .then(|| Duration::from_secs(profile.book_resync_seconds)),
        initial_anchor: true,
        latency_watchdog: (profile.latency_watchdog_ms > 0
            && profile.latency_watchdog_dwell_ms > 0)
            .then(|| {
                (
                    Duration::from_millis(profile.latency_watchdog_ms),
                    Duration::from_millis(profile.latency_watchdog_dwell_ms),
                )
            }),
        token_activity: Arc::clone(&token_activity),
        capacity_infeasible: Arc::new(AtomicBool::new(false)),
        retirement_failed: Arc::new(AtomicBool::new(false)),
        watchdog_trips: Arc::clone(&watchdog_trips),
        connect_gate,
        client: client.clone(),
        writer: Arc::clone(&writer),
        stop: Arc::clone(&stop),
        event_count: Arc::clone(&event_count),
        append_errors: Arc::clone(&append_errors),
        parse_errors: Arc::clone(&parse_errors),
        ready_tokens: Arc::clone(&ready_tokens),
        last_error: Arc::clone(&last_error),
    };
    spawn_shard_tasks(
        &profile,
        &shard_runtime,
        &initial_tokens,
        profile.max_websocket_shards,
        &mut next_shard_id,
        &mut tasks,
        &mut live_shards,
    )
    .await;

    let mut trade_task = {
        let client = client.clone();
        let writer = Arc::clone(&writer);
        let latest_markets = Arc::clone(&latest_markets);
        let stop = Arc::clone(&stop);
        let event_count = Arc::clone(&event_count);
        let append_errors = Arc::clone(&append_errors);
        let last_error = Arc::clone(&last_error);
        let options = TradeSweepOptions {
            pause: Duration::from_secs(profile.trade_poll_seconds.max(1)),
            workers: profile.trade_sweep_workers.max(1),
            page_limit: profile.trade_page_limit.max(1),
            max_pages: profile.trade_max_pages_per_condition.max(1),
            overlap: Duration::from_secs(profile.trade_overlap_seconds),
            requests_per_second: profile.trade_requests_per_second.max(1),
        };
        tokio::spawn(async move {
            trade_loop(
                client,
                writer,
                latest_markets,
                stop,
                event_count,
                append_errors,
                last_error,
                options,
                started_at_ms,
            )
            .await;
        })
    };

    let mut resolution_task = {
        let client = client.clone();
        let writer = Arc::clone(&writer);
        let pending_resolutions = Arc::clone(&pending_resolutions);
        let settled_conditions = Arc::clone(&settled_conditions);
        let stop = Arc::clone(&stop);
        let event_count = Arc::clone(&event_count);
        let append_errors = Arc::clone(&append_errors);
        let last_error = Arc::clone(&last_error);
        let condition_lifecycle = Arc::clone(&condition_lifecycle);
        let retirement_tx = retirement_tx.clone();
        let interval = Duration::from_secs(profile.resolution_poll_seconds.max(1));
        tokio::spawn(async move {
            resolution_loop(
                client,
                writer,
                pending_resolutions,
                settled_conditions,
                stop,
                event_count,
                append_errors,
                last_error,
                condition_lifecycle,
                retirement_tx,
                interval,
            )
            .await;
        })
    };
    // The resolution worker is the only producer of lifecycle retirement
    // messages. Once its clone is moved into the task, the collector must drop
    // this outer sender so a dead worker closes the channel and is observable
    // in the main select instead of leaving a silent, forever-idle channel.
    drop(retirement_tx);

    let mut catalog_interval =
        tokio::time::interval(Duration::from_secs(profile.catalog_poll_seconds.max(1)));
    let _ = catalog_interval.tick().await;
    let mut status_interval = tokio::time::interval(Duration::from_secs(2));
    let mut disk_interval = tokio::time::interval(Duration::from_secs(60));
    let _ = disk_interval.tick().await;
    let mut rebalance_interval =
        tokio::time::interval(Duration::from_secs(profile.rebalance_seconds.max(1)));
    let _ = rebalance_interval.tick().await;
    let deadline = options
        .duration
        .map(|duration| tokio::time::Instant::now() + duration);
    let mut drain_deadline: Option<tokio::time::Instant> = None;
    let mut final_reason = "stopped".to_string();
    // Number of consecutive rebalance checks in which a shard has been over
    // the peak-activity ceiling. A single burst does not trigger a reconnect
    // wave; a sustained over-limit assignment does.
    let mut over_streak: BTreeMap<u32, u32> = BTreeMap::new();
    let mut retirement_channel_open = true;
    let mut resolution_task_open = true;
    loop {
        tokio::select! {
            _ = tokio::signal::ctrl_c() => {
                final_reason = "interrupted".to_string();
                stop.store(true, Ordering::SeqCst);
                break;
            }
            _ = async {
                match (deadline, drain_deadline) {
                    (Some(deadline), None) => tokio::time::sleep_until(deadline).await,
                    _ => std::future::pending::<()>().await,
                }
            }, if drain_deadline.is_none() => {
                final_reason = "duration_complete".to_string();
                if let Some(drain) = end_of_window_drain(shard_runtime.book_resync) {
                    tracing::info!(
                        drain_seconds = drain.as_secs(),
                        "planned stop: draining one full REST resync cycle plus repair grace before closing the journal"
                    );
                    drain_deadline = Some(tokio::time::Instant::now() + drain);
                } else {
                    stop.store(true, Ordering::SeqCst);
                    break;
                }
            }
            _ = async {
                if let Some(deadline) = drain_deadline {
                    tokio::time::sleep_until(deadline).await;
                } else {
                    std::future::pending::<()>().await;
                }
            }, if drain_deadline.is_some() => {
                stop.store(true, Ordering::SeqCst);
                break;
            }
            _ = &mut resolution_task, if resolution_task_open => {
                resolution_task_open = false;
                if !stop.load(Ordering::SeqCst) {
                    final_reason = "resolution_worker_exited".to_string();
                    shard_runtime.retirement_failed.store(true, Ordering::SeqCst);
                    record_last_error(
                        &last_error,
                        "resolution worker exited before the collection window completed; lifecycle and settlement evidence would be incomplete".to_string(),
                    ).await;
                    stop.store(true, Ordering::SeqCst);
                }
            }
            _ = disk_interval.tick(), if options.min_free_bytes.is_some() => {
                let reserve = options.min_free_bytes.unwrap_or(0);
                if let Some(free) = available_bytes(&session_dir) {
                    if disk_reserve_breached(free, reserve) {
                        final_reason = "disk_reserve".to_string();
                        record_last_error(
                            &last_error,
                            format!("free space {free} bytes is below disk reserve {reserve} bytes"),
                        )
                        .await;
                        stop.store(true, Ordering::SeqCst);
                        break;
                    }
                }
            }
            _ = catalog_interval.tick() => {
                let requested_at = now_ms();
                match client.fetch_catalog(&profile, requested_at).await {
                    Ok(mut page) => {
                        if !page.conflicting_conditions.is_empty() {
                            record_last_error(
                                &last_error,
                                format!(
                                    "catalog poll quarantined {} conflicting condition(s): {}",
                                    page.conflicting_conditions.len(),
                                    page.conflicting_conditions.join(",")
                                ),
                            )
                            .await;
                        }
                        let mut truncated = false;
                        if let Some(limit) = market_limit {
                            let original_markets = page.markets.len();
                            page.markets.truncate(limit);
                            truncated = original_markets > page.markets.len();
                        }
                        let known = latest_markets.read().await.clone();
                        enrich_missing_catalog_metadata(&client, &mut page.markets, &known).await;
                        let observed = now_ms();
                        let membership_before_catalog = membership.clone();
                        let active = subscriptions.read().await.subscribed().clone();
                        let commit = commit_catalog_membership(
                            &writer,
                            &append_errors,
                            &last_error,
                            &event_count,
                            &mut membership,
                            membership_before_catalog,
                            observed,
                            page.source_sha256.clone(),
                            page.markets.clone(),
                            &active,
                        )
                        .await;
                        // The catalog poll is only a complete observation if
                        // its membership admission also succeeded. Journal
                        // the poll after the membership commit so a failed
                        // admission cannot leave a durable `complete=true`
                        // record that hides newly listed legs from every
                        // downstream denominator.
                        if commit == CatalogMembershipCommit::Failed {
                            let failed = failed_catalog_poll_event(
                                observed,
                                "catalog membership admission failed; page not admitted".to_string(),
                            );
                            if append_checked(
                                &writer,
                                &append_errors,
                                &last_error,
                                "failed catalog membership poll append",
                                EventPayload::CatalogPoll(failed),
                                observed,
                                observed,
                                None,
                                1,
                            )
                            .await
                            .is_ok()
                            {
                                event_count.fetch_add(1, Ordering::SeqCst);
                            }
                            continue;
                        }
                        let catalog_poll = catalog_poll_event_after_membership(
                            &commit,
                            &page,
                            observed,
                            truncated,
                        );
                        if append_checked(
                            &writer,
                            &append_errors,
                            &last_error,
                            "catalog poll journal append",
                            EventPayload::CatalogPoll(catalog_poll),
                            observed,
                            observed,
                            None,
                            1,
                        )
                        .await
                        .is_err()
                        {
                            continue;
                        }
                        event_count.fetch_add(1, Ordering::SeqCst);
                        // A failed membership append means this catalog page
                        // was not admitted. Do not let it update
                        // `latest_markets` (which the trade sweeper reads) or
                        // trigger lifecycle/reconciliation side effects.
                        if commit != CatalogMembershipCommit::Failed {
                            // The membership commit's token delta is not a
                            // subscription delta: it includes every leg in a
                            // new epoch and knows nothing about exact
                            // settlement. Compute the live delta only from
                            // the active catalog page minus the current
                            // subscription set below.
                            let mut new_tokens = match commit {
                                CatalogMembershipCommit::Admitted {
                                    membership_tokens,
                                    ..
                                } => {
                                    let mut registry = subscriptions.write().await;
                                    registry.record_membership(membership_tokens);
                                    BTreeSet::new()
                                }
                                CatalogMembershipCommit::Unchanged
                                | CatalogMembershipCommit::Failed => BTreeSet::new(),
                            };
                            {
                                let mut registry = subscriptions.write().await;
                                registry.record_condition_tokens(&page.markets);
                            }
                            // Catalog absence is a soft local observation, not
                            // a public lifecycle fact. The Gamma resolution
                            // poller emits Closed/Settlement only from exact
                            // closedTime / UMA evidence; a transient page
                            // omission must never create an Inactive/Active
                            // lifecycle pair or close a token's coverage
                            // window.
                            let reconciliation = {
                                let latest = latest_markets.read().await;
                                reconcile_catalog(&latest, &page.markets)
                            };
                            {
                                let settled = settled_conditions.lock().await;
                                let mut pending = pending_resolutions.lock().await;
                                queue_catalog_resolution_candidates(
                                    &mut pending,
                                    &settled,
                                    &reconciliation,
                                    &page.markets,
                                );
                            }
                            commit_catalog_reconciliation(
                                &writer,
                                &append_errors,
                                &last_error,
                                &settled_conditions,
                                &condition_lifecycle,
                                &latest_markets,
                                &page.markets,
                                &reconciliation,
                                observed,
                                &event_count,
                            )
                            .await;
                            // Compute this after reconciliation so a
                            // close-to-active observation can re-arm the
                            // condition before its legs are reconsidered.
                            let settled_snapshot = settled_conditions.lock().await.clone();
                            {
                                let registry = subscriptions.read().await;
                                let lifecycle = condition_lifecycle.lock().await;
                                new_tokens.extend(active_catalog_resubscribe_tokens(
                                    &page.markets,
                                    &registry,
                                    &settled_snapshot,
                                    &lifecycle,
                                ));
                            }
                            if !new_tokens.is_empty() {
                                let new_tokens = new_tokens.into_iter().collect::<Vec<_>>();
                                let available_shards = available_shard_slots(
                                    live_shards.len(),
                                    0,
                                    profile.max_websocket_shards,
                                );
                                if available_shards > 0 {
                                    subscriptions
                                        .write()
                                        .await
                                        .subscribe(new_tokens.iter().cloned());
                                    spawn_shard_tasks(
                                        &profile,
                                        &shard_runtime,
                                        &new_tokens,
                                        available_shards,
                                        &mut next_shard_id,
                                        &mut tasks,
                                        &mut live_shards,
                                    )
                                    .await;
                                } else if let Some(shard_id) =
                                    shard_to_merge_for_new_tokens(&live_shards)
                                {
                                    let weights = shard_runtime
                                        .token_activity
                                        .lock()
                                        .await
                                        .snapshot(now_ms())
                                        .unwrap_or_default();
                                    let applied = rebalance_shards(
                                        &mut live_shards,
                                        &[shard_id],
                                        false,
                                        &new_tokens,
                                        &BTreeSet::new(),
                                        &[],
                                        ShardRebalanceReason::ConnectionBudget,
                                        &profile,
                                        &shard_runtime,
                                        weights,
                                        &mut next_shard_id,
                                        &mut tasks,
                                        &writer,
                                        &append_errors,
                                        &last_error,
                                        &event_count,
                                    )
                                    .await;
                                    if applied {
                                        subscriptions
                                            .write()
                                            .await
                                            .subscribe(new_tokens.iter().cloned());
                                    } else {
                                        record_last_error(
                                            &last_error,
                                            format!(
                                                "connection budget exhausted and shard {shard_id} merge failed; stopping without dropping newly admitted legs"
                                            ),
                                        )
                                        .await;
                                        shard_runtime.stop.store(true, Ordering::SeqCst);
                                    }
                                } else {
                                    record_last_error(
                                        &last_error,
                                        "connection budget exhausted with no live shard available for new-token merge"
                                            .to_string(),
                                    )
                                    .await;
                                    shard_runtime.stop.store(true, Ordering::SeqCst);
                                }
                            }
                        }
                    }
                    Err(error) => {
                        let error = error.to_string();
                        record_last_error(&last_error, error.clone()).await;
                        let observed = now_ms();
                        if append_checked(
                            &writer,
                            &append_errors,
                            &last_error,
                            "failed catalog poll journal append",
                            EventPayload::CatalogPoll(failed_catalog_poll_event(observed, error)),
                            observed,
                            observed,
                            None,
                            1,
                        )
                        .await
                        .is_ok()
                        {
                            event_count.fetch_add(1, Ordering::SeqCst);
                        }
                    }
                }
            }
            retirement = retirement_rx.recv(), if retirement_channel_open => {
                let Some(first_retirement) = retirement else {
                    retirement_channel_open = false;
                    shard_runtime.retirement_failed.store(true, Ordering::SeqCst);
                    final_reason = "retirement_channel_closed".to_string();
                    record_last_error(
                        &last_error,
                        "resolution retirement channel closed unexpectedly; refusing to keep collecting without lifecycle retirement evidence".to_string(),
                    ).await;
                    stop.store(true, Ordering::SeqCst);
                    continue;
                };
                // Coalesce a resolution poll's closes into one shard plan. A
                // condition-by-condition loop would reconnect a shared shard
                // once for every closed market in the same poll.
                let mut batch = vec![first_retirement];
                while batch.len() < RETIREMENT_BATCH_LIMIT {
                    match retirement_rx.try_recv() {
                        Ok(next) => batch.push(next),
                        Err(tokio::sync::mpsc::error::TryRecvError::Empty)
                        | Err(tokio::sync::mpsc::error::TryRecvError::Disconnected) => break,
                    }
                }
                let current_batch = {
                    let states = condition_lifecycle.lock().await;
                    batch
                        .into_iter()
                        .filter(|retirement| retirement_is_current(&states, retirement))
                        .collect::<Vec<_>>()
                };
                if current_batch.is_empty() {
                    tracing::debug!(
                        "ignored stale lifecycle retirement messages superseded by a newer active observation"
                    );
                    continue;
                }
                let plan = {
                    let registry = subscriptions.read().await;
                    lifecycle_retirement_plan(&registry, &live_shards, &current_batch)
                };
                if plan.retired_tokens.is_empty() {
                    continue;
                }
                let condition_ids = plan.condition_ids;
                let retire_tokens = plan.retired_tokens;
                let affected = plan.affected_shards;
                if affected.is_empty() {
                    let mut registry = subscriptions.write().await;
                    for retirement in &current_batch {
                        registry.retire_condition(&retirement.condition_id, &retirement.tokens);
                    }
                    ready_tokens
                        .write()
                        .await
                        .retain(|token| !retire_tokens.contains(token));
                    tracing::info!(
                        conditions = condition_ids.len(),
                        retired = retire_tokens.len(),
                        "closed conditions had no live shard subscription"
                    );
                    continue;
                }
                let weights = shard_runtime
                    .token_activity
                    .lock()
                    .await
                    .snapshot(now_ms())
                    .unwrap_or_default();
                let applied = rebalance_shards(
                    &mut live_shards,
                    &affected,
                    false,
                    &[],
                    &retire_tokens,
                    &condition_ids,
                    ShardRebalanceReason::LifecycleRetire,
                    &profile,
                    &shard_runtime,
                    weights,
                    &mut next_shard_id,
                    &mut tasks,
                    &writer,
                    &append_errors,
                    &last_error,
                    &event_count,
                )
                .await;
                if applied {
                    let mut registry = subscriptions.write().await;
                    for retirement in &current_batch {
                        registry.retire_condition(&retirement.condition_id, &retirement.tokens);
                    }
                    tracing::info!(
                        conditions = condition_ids.len(),
                        retired_shards = affected.len(),
                        retired_tokens = retire_tokens.len(),
                        "retired closed conditions from live websocket subscriptions"
                    );
                } else {
                    shard_runtime.retirement_failed.store(true, Ordering::SeqCst);
                    record_last_error(
                        &last_error,
                        format!(
                            "lifecycle retirement for {} condition(s) failed; keeping the current shard topology",
                            condition_ids.len()
                        ),
                    )
                    .await;
                }
            }
            _ = rebalance_interval.tick(), if profile.rebalance_seconds > 0 => {
                let now = now_ms();
                let weights = token_activity.lock().await.snapshot(now);
                if let Some(weights) = weights {
                    let candidates =
                        shards_over_limit(&live_shards, &weights, profile.shard_activity_limit);
                    let mut next_streak = BTreeMap::new();
                    let mut activity_over = Vec::new();
                    for shard_id in candidates {
                        let streak = over_streak
                            .get(&shard_id)
                            .copied()
                            .unwrap_or(0)
                            .saturating_add(1);
                        next_streak.insert(shard_id, streak);
                        if streak >= REBALANCE_MIN_OVER_CHECKS {
                            activity_over.push(shard_id);
                        }
                    }
                    over_streak = next_streak;
                    let latency_split = latency_split_shards(
                        &live_shards,
                        &watchdog_trips,
                        now,
                        WATCHDOG_TRIPS_TO_SPLIT,
                    )
                    .await;
                    let latency_set: BTreeSet<u32> = latency_split.iter().copied().collect();
                    // Latency-split shards are selected first: they are
                    // already known to have failed several reconnects and
                    // must not be starved by the per-tick retirement cap.
                    let mut over: Vec<u32> = latency_split;
                    for shard_id in activity_over {
                        if !latency_set.contains(&shard_id) {
                            over.push(shard_id);
                        }
                    }
                    over.truncate(REBALANCE_MAX_SHARDS_PER_TICK);
                    if !over.is_empty() {
                        let latency_over: Vec<u32> = over
                            .iter()
                            .filter(|shard_id| latency_set.contains(shard_id))
                            .copied()
                            .collect();
                        let activity_over: Vec<u32> = over
                            .iter()
                            .filter(|shard_id| !latency_set.contains(shard_id))
                            .copied()
                            .collect();
                        let latency_applied = if !latency_over.is_empty() {
                            rebalance_shards(
                                &mut live_shards,
                                &latency_over,
                                true,
                                &[],
                                &BTreeSet::new(),
                                &[],
                                ShardRebalanceReason::LatencySplit,
                                &profile,
                                &shard_runtime,
                                weights.clone(),
                                &mut next_shard_id,
                                &mut tasks,
                                &writer,
                                &append_errors,
                                &last_error,
                                &event_count,
                            )
                            .await
                        } else {
                            false
                        };
                        if !activity_over.is_empty() {
                            let _ = rebalance_shards(
                                &mut live_shards,
                                &activity_over,
                                false,
                                &[],
                                &BTreeSet::new(),
                                &[],
                                ShardRebalanceReason::Activity,
                                &profile,
                                &shard_runtime,
                                weights,
                                &mut next_shard_id,
                                &mut tasks,
                                &writer,
                                &append_errors,
                                &last_error,
                                &event_count,
                            )
                            .await;
                        }
                        let mut trips = watchdog_trips.lock().await;
                        for shard_id in &over {
                            // A failed causal append leaves the old shard
                            // live. Keep its trip history so the next check
                            // can retry the split instead of requiring two
                            // fresh watchdog trips.
                            if latency_set.contains(shard_id) && latency_applied {
                                trips.remove(shard_id);
                            }
                        }
                    }
                }
            }
            _ = status_interval.tick() => {
                let now = now_ms();
                let (membership_count, subscribed_count, peak_subscribed_count) =
                    subscriptions.read().await.counts();
                let registered = membership_count;
                let ready = ready_tokens.read().await.len();
                let heartbeat_appended = append_checked(
                    &writer,
                    &append_errors,
                    &last_error,
                    "status heartbeat append",
                    EventPayload::Heartbeat(Heartbeat {
                        received_at_ms: now,
                        registered_tokens: registered,
                        ready_tokens: ready,
                    }),
                    now,
                    now,
                    None,
                    0,
                )
                .await
                .is_ok();
                if heartbeat_appended {
                    event_count.fetch_add(1, Ordering::SeqCst);
                }
                let append_error_count = append_errors.load(Ordering::SeqCst);
                let parse_error_count = parse_errors.load(Ordering::SeqCst);
                let shard_capacity = profile
                    .shard_capacity_for_population(
                        membership_count,
                        subscribed_count,
                        peak_subscribed_count,
                    )
                    .with_activity_infeasible(
                        shard_runtime.capacity_infeasible.load(Ordering::SeqCst),
                    )
                    .with_retirement_failed(
                        shard_runtime.retirement_failed.load(Ordering::SeqCst),
                    );
                let running_status = if append_error_count == 0 && parse_error_count == 0 {
                    "running"
                } else {
                    "degraded"
                };
                write_status(
                    &status_path,
                    &session_id,
                    event_count.load(Ordering::SeqCst),
                    registered,
                    ready,
                    &shard_capacity,
                    running_status,
                    last_error_snapshot(&last_error).await,
                    append_error_count,
                    parse_error_count,
                )?;
            }
        }
        if options
            .max_events
            .is_some_and(|max| event_count.load(Ordering::SeqCst) >= max)
        {
            final_reason = "max_events".to_string();
            stop.store(true, Ordering::SeqCst);
        }
        if stop.load(Ordering::SeqCst) {
            if let Some(reason) = shutdown_reason.lock().await.clone() {
                final_reason = reason;
            }
            break;
        }
    }

    stop.store(true, Ordering::SeqCst);
    for task in tasks {
        task.abort();
        let _ = task.await;
    }
    let drain_grace = Duration::from_secs(35);
    if tokio::time::timeout(drain_grace, &mut trade_task)
        .await
        .is_err()
    {
        trade_task.abort();
        let _ = trade_task.await;
    }
    if tokio::time::timeout(drain_grace, &mut resolution_task)
        .await
        .is_err()
    {
        resolution_task.abort();
        let _ = resolution_task.await;
    }
    let ended_at_ms = now_ms();
    let (membership_count, subscribed_count, peak_subscribed_count) =
        subscriptions.read().await.counts();
    let registered_count = subscribed_count;
    let ready_count_at_end = ready_tokens.read().await.len();
    // Session finalization must stay O(1) in journal size. The writer already
    // owns the exact successful-append count and hash-chain state; streaming
    // the whole journal here would turn a normal 24-hour stop into an OOM.
    let final_heartbeat_appended = append_checked(
        &writer,
        &append_errors,
        &last_error,
        "final heartbeat append",
        EventPayload::Heartbeat(Heartbeat {
            received_at_ms: ended_at_ms,
            registered_tokens: registered_count,
            ready_tokens: ready_count_at_end,
        }),
        ended_at_ms,
        ended_at_ms,
        None,
        0,
    )
    .await
    .is_ok();
    if final_heartbeat_appended {
        event_count.fetch_add(1, Ordering::SeqCst);
    }
    let records_count = {
        let mut writer = writer.lock().await;
        // Close the journal explicitly so a later reader can prove it is
        // complete. Without the terminal marker an interrupted or truncated
        // journal is indistinguishable from a shorter complete one.
        writer.finish(&final_reason)?;
        writer.sequence()
    };
    let ready_count = ready_tokens.read().await.len();
    let logical_bytes = writer.lock().await.logical_bytes();
    let storage = crate::coverage::measure_storage_fast(
        std::slice::from_ref(&journal_path),
        records_count,
        (ended_at_ms - started_at_ms).max(0) as u64,
        logical_bytes,
    )
    .ok();
    let append_error_count = append_errors.load(Ordering::SeqCst);
    let parse_error_count = parse_errors.load(Ordering::SeqCst);
    let shard_capacity = profile
        .shard_capacity_for_population(membership_count, subscribed_count, peak_subscribed_count)
        .with_activity_infeasible(shard_runtime.capacity_infeasible.load(Ordering::SeqCst))
        .with_retirement_failed(shard_runtime.retirement_failed.load(Ordering::SeqCst));
    let status = collector_status(ready_count, append_error_count, parse_error_count);
    let report = CollectorReport {
        schema: "polyweather.collector_report.v1".to_string(),
        session_id: session_id.clone(),
        profile: profile.name.clone(),
        profile_sha256: profile_sha256.clone(),
        journal_path: journal_path.to_string_lossy().to_string(),
        manifest_path: manifest_path.to_string_lossy().to_string(),
        started_at_ms,
        ended_at_ms,
        records: records_count,
        append_errors: append_error_count,
        membership_epochs: membership.epochs().len(),
        registered_tokens: membership_count,
        membership_tokens: membership_count,
        subscribed_tokens: subscribed_count,
        peak_subscribed_tokens: peak_subscribed_count,
        ready_tokens: ready_count,
        shard_capacity,
        status: status.to_string(),
        stop_reason: final_reason.clone(),
        last_error: last_error_snapshot(&last_error).await,
        pnl_status: crate::PNL_STATUS.to_string(),
        production: crate::PRODUCTION_STATUS.to_string(),
    };
    let mut manifest = serde_json::json!({
        "schema": "polyweather.collector_manifest.v1",
        "collector_binary": crate::provenance::Provenance::current(),
        "session_id": session_id,
        "profile": profile.name,
        "profile_sha256": profile_sha256,
        "started_at_ms": started_at_ms,
        "ended_at_ms": ended_at_ms,
        "journal_path": journal_path,
        "records": records_count,
        "parse_errors": parse_error_count,
        "membership_epochs": membership.epochs().len(),
        "registered_tokens": report.membership_tokens,
        "membership_tokens": report.membership_tokens,
        "subscribed_tokens": report.subscribed_tokens,
        "peak_subscribed_tokens": report.peak_subscribed_tokens,
        "ready_tokens": ready_count,
        "shard_capacity": shard_capacity,
        "status": report.status,
        "stop_reason": report.stop_reason,
        "last_error": report.last_error,
        "storage": storage,
        "disk_reserve_bytes": options.min_free_bytes,
        "readiness_boundary": {
            "public_l2_only": true,
            "private_lifecycle": crate::PRIVATE_LIFECYCLE_STATUS,
            "pnl": crate::PNL_STATUS,
            "production": crate::PRODUCTION_STATUS
        }
    });
    attach_append_errors(&mut manifest, report.append_errors);
    write_json_atomic(&manifest_path, &manifest)?;
    write_status(
        &status_path,
        &session_id,
        report.records,
        report.membership_tokens,
        report.ready_tokens,
        &shard_capacity,
        report.status.as_str(),
        report.last_error.clone(),
        report.append_errors,
        parse_error_count,
    )?;
    Ok(report)
}

/// Activity buckets used for websocket shard planning (ADR-071).
///
/// A 10 s bucket captures the bursts that actually create a per-connection
/// backlog. The rolling window keeps a hot market attributable for five
/// minutes after its burst; the old whole-interval average hid those bursts
/// and let a shard sit far above the frame-rate limit between rebalances.
const ACTIVITY_BUCKET_MS: u64 = 10_000;
const ACTIVITY_WINDOW_BUCKETS: usize = 30;
/// A shard must stay over the ceiling for this many consecutive checks before
/// it is retired, so a one-check fluctuation does not trigger a reconnect
/// wave. A burst that remains the peak of the five-minute window is still
/// isolated after the second check; that is deliberate.
const REBALANCE_MIN_OVER_CHECKS: u32 = 2;
/// At most this many shards are retired in one check. A large first rebalance
/// is spread over several ticks instead of making thousands of legs unready
/// at once.
const REBALANCE_MAX_SHARDS_PER_TICK: usize = 24;
/// Cap one coalesced lifecycle-retirement plan. Further queued conditions are
/// processed on the next select iteration rather than blocking the main loop
/// on an unbounded close burst.
const RETIREMENT_BATCH_LIMIT: usize = 64;
/// Repeated watchdog trips within this window mean reconnecting the same
/// assignment is not enough; the shard is split into smaller connections.
const WATCHDOG_TRIP_WINDOW_MS: TimestampMs = 30 * 60 * 1_000;
const WATCHDOG_TRIPS_TO_SPLIT: usize = 2;

/// Rolling peak activity per token.
///
/// `note` is called once per journalled book delta. A frame that carries
/// several tokens produces one record per token, so summing record peaks over
/// a shard overestimates its frame rate; that is deliberate. A plan that
/// stays under the record ceiling cannot exceed the frame ceiling.
#[derive(Debug)]
struct TokenActivity {
    bucket_ms: u64,
    window_buckets: usize,
    started_bucket: Option<u64>,
    current_bucket: u64,
    current: BTreeMap<String, u64>,
    history: BTreeMap<String, VecDeque<(u64, u64)>>,
}

impl TokenActivity {
    fn new() -> Self {
        Self::with_shape(ACTIVITY_BUCKET_MS, ACTIVITY_WINDOW_BUCKETS)
    }

    fn with_shape(bucket_ms: u64, window_buckets: usize) -> Self {
        Self {
            bucket_ms: bucket_ms.max(1),
            window_buckets: window_buckets.max(1),
            started_bucket: None,
            current_bucket: 0,
            current: BTreeMap::new(),
            history: BTreeMap::new(),
        }
    }

    fn observe(&mut self, token: &str, at_ms: TimestampMs) {
        let bucket = (at_ms.max(0) as u64) / self.bucket_ms;
        // Received time is normally monotonic. A backward clock step must not
        // fold an old frame into the current bucket and inflate its peak.
        if bucket < self.current_bucket {
            return;
        }
        self.advance_to(bucket);
        if self.started_bucket.is_none() {
            self.started_bucket = Some(bucket);
        }
        *self.current.entry(token.to_string()).or_insert(0) += 1;
    }

    fn advance_to(&mut self, bucket: u64) {
        if bucket <= self.current_bucket {
            return;
        }
        if !self.current.is_empty() {
            let old_bucket = self.current_bucket;
            for (token, count) in std::mem::take(&mut self.current) {
                let queue = self.history.entry(token).or_default();
                queue.push_back((old_bucket, count));
                while queue.len() > self.window_buckets {
                    queue.pop_front();
                }
            }
        }
        self.current_bucket = bucket;
        let cutoff = bucket.saturating_sub(self.window_buckets as u64);
        let window_filled = bucket >= self.window_buckets as u64;
        self.history.retain(|_, queue| {
            while queue
                .front()
                .is_some_and(|(stored_bucket, _)| window_filled && *stored_bucket <= cutoff)
            {
                queue.pop_front();
            }
            !queue.is_empty()
        });
    }

    /// Return per-token peak counts once at least one full bucket has elapsed,
    /// otherwise `None`. The current partial bucket is included so a burst is
    /// visible before the bucket closes.
    fn snapshot(&mut self, now_ms: TimestampMs) -> Option<BTreeMap<String, u64>> {
        let bucket = (now_ms.max(0) as u64) / self.bucket_ms;
        self.advance_to(bucket);
        let started = self.started_bucket?;
        if bucket <= started {
            return None;
        }
        let cutoff = bucket.saturating_sub(self.window_buckets as u64);
        let window_filled = bucket >= self.window_buckets as u64;
        let mut peaks = BTreeMap::new();
        for (token, queue) in &self.history {
            let peak = queue
                .iter()
                .filter(|(stored_bucket, _)| !window_filled || *stored_bucket > cutoff)
                .map(|(_, count)| *count)
                .max()
                .unwrap_or(0);
            if peak > 0 {
                peaks.insert(token.clone(), peak);
            }
        }
        for (token, count) in &self.current {
            peaks
                .entry(token.clone())
                .and_modify(|peak| *peak = (*peak).max(*count))
                .or_insert(*count);
        }
        Some(peaks)
    }
}

/// Record one watchdog trip for a shard, pruning trips older than the split
/// window. Two trips inside the window make reconnecting the same assignment
/// a demonstrated non-fix and trigger a smaller shard split.
async fn record_watchdog_trip(
    trips: &Arc<Mutex<BTreeMap<u32, VecDeque<TimestampMs>>>>,
    shard_id: u32,
    at_ms: TimestampMs,
) {
    let mut trips = trips.lock().await;
    let queue = trips.entry(shard_id).or_default();
    queue.push_back(at_ms);
    while queue
        .front()
        .is_some_and(|earlier| at_ms.saturating_sub(*earlier) > WATCHDOG_TRIP_WINDOW_MS)
    {
        queue.pop_front();
    }
}

/// Shards that tripped the watchdog at least `threshold` times inside the
/// window and are still live.
async fn latency_split_shards(
    live: &BTreeMap<u32, ShardHandle>,
    trips: &Arc<Mutex<BTreeMap<u32, VecDeque<TimestampMs>>>>,
    now_ms: TimestampMs,
    threshold: usize,
) -> Vec<u32> {
    let trips = trips.lock().await;
    let mut split: Vec<u32> = trips
        .iter()
        .filter(|(shard_id, queue)| {
            // A one-token shard cannot be split further; recreating it only
            // adds a gap. Leave it to the watchdog, which can still move it to
            // a fresh proxy path, and record the residual in the journal.
            live.get(shard_id)
                .is_some_and(|handle| handle.tokens.len() > 1)
                && queue
                    .iter()
                    .filter(|earlier| now_ms.saturating_sub(**earlier) <= WATCHDOG_TRIP_WINDOW_MS)
                    .count()
                    >= threshold
        })
        .map(|(shard_id, _)| *shard_id)
        .collect();
    split.sort_unstable();
    split
}

/// Assign tokens to websocket shards so that no shard carries more than
/// `max_weight` of measured activity.
///
/// A shard's delivery latency depends on the traffic its connection carries
/// (ADR-069): a connection above about 90 frames/s falls into a backlog that
/// reconnecting cannot clear. Traffic is concentrated in a few markets - one
/// liquid market's two outcome legs can produce 40+ frames/s on their own -
/// so splitting the token list into equal-count chunks still produces
/// overloaded shards. This packs tokens by descending weight (largest-first
/// bin packing): every token goes into the first shard that still has room,
/// so a heavy pair is grouped with light tokens instead of with another heavy
/// pair. A single token heavier than the limit gets a shard of its own; the
/// caller's watchdog remains the backstop for that residual case.
///
/// Tokens absent from `weights` are treated as weight zero and still land in
/// a shard, so a newly listed market is never dropped by a rebalance.
#[cfg(test)]
fn plan_shards_by_weight(
    tokens: &[String],
    weights: &BTreeMap<String, u64>,
    max_weight: u64,
    max_tokens: usize,
) -> Vec<Vec<String>> {
    plan_shards_by_weight_capped(tokens, weights, max_weight, max_tokens, usize::MAX)
}

/// Activity-aware packing with a hard connection-count budget.
///
/// The weighted plan may create many tiny shards for bursty tokens. That is
/// safe only while the host can maintain those websocket connections. Once a
/// connection budget is exhausted, merge the lowest-weight shards first so hot
/// tokens keep their isolation and quiet tokens share the remaining slots.
fn plan_shards_by_weight_capped(
    tokens: &[String],
    weights: &BTreeMap<String, u64>,
    max_weight: u64,
    max_tokens: usize,
    max_shards: usize,
) -> Vec<Vec<String>> {
    // Pack to a target below the ceiling instead of filling every shard to
    // it: measured per-token activity varies with market interest, and a
    // shard planned to exactly the ceiling drifts over the per-connection
    // limit as soon as its markets get busier (v13 measured 24,000-planned
    // shards at 99-116 frames/s). Sixty percent leaves room for that drift
    // while still merging light tokens.
    let max_weight = max_weight.max(1);
    let target_weight = max_weight.saturating_mul(3) / 5;
    let max_tokens = max_tokens.max(1);
    let mut ordered: Vec<(u64, String)> = tokens
        .iter()
        .map(|token| (*weights.get(token).unwrap_or(&0), token.clone()))
        .collect();
    // Descending weight; ties break on token id so the plan is deterministic
    // for the same inputs, which keeps a rebalance decision reproducible.
    ordered.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
    let mut bins: Vec<(u64, Vec<String>)> = Vec::new();
    for (weight, token) in ordered {
        let fits = |load: u64, members: &[String]| {
            members.len() < max_tokens
                && (load + weight <= target_weight
                    || (load == 0 && members.is_empty() && weight <= max_weight))
        };
        let target = bins.iter_mut().find(|(load, members)| fits(*load, members));
        match target {
            Some((load, members)) => {
                *load += weight;
                members.push(token);
            }
            None => bins.push((weight, vec![token])),
        }
    }
    // Shard ids are assigned in membership order elsewhere; keep the token
    // order inside each shard stable and the shards themselves ordered by
    // their first token for deterministic diffs between plans.
    let mut shards: Vec<Vec<String>> = bins
        .into_iter()
        .map(|(_, mut members)| {
            members.sort();
            members
        })
        .collect();
    shards.sort_by(|a, b| a.first().cmp(&b.first()));
    cap_shards_to_budget(shards, weights, max_shards)
}

/// Merge the two lightest shards until the hard shard budget is met.
fn cap_shards_to_budget(
    mut shards: Vec<Vec<String>>,
    weights: &BTreeMap<String, u64>,
    max_shards: usize,
) -> Vec<Vec<String>> {
    let max_shards = max_shards.max(1);
    while shards.len() > max_shards {
        shards.sort_by(|a, b| {
            let a_weight = a
                .iter()
                .map(|token| weights.get(token).copied().unwrap_or(0))
                .sum::<u64>();
            let b_weight = b
                .iter()
                .map(|token| weights.get(token).copied().unwrap_or(0))
                .sum::<u64>();
            a_weight
                .cmp(&b_weight)
                .then_with(|| a.first().cmp(&b.first()))
        });
        let mut first = shards.remove(0);
        let second = shards.remove(0);
        first.extend(second);
        first.sort();
        first.dedup();
        shards.push(first);
    }
    shards.sort_by(|a, b| a.first().cmp(&b.first()));
    shards
}

/// Equal-count fallback that still respects the global shard budget.
fn equal_count_shards(tokens: &[String], max_tokens: usize, max_shards: usize) -> Vec<Vec<String>> {
    if tokens.is_empty() {
        return Vec::new();
    }
    let max_shards = max_shards.max(1);
    let max_tokens = max_tokens.max(1);
    let natural = tokens.len().div_ceil(max_tokens);
    let effective_tokens = if natural > max_shards {
        tokens.len().div_ceil(max_shards).max(max_tokens)
    } else {
        max_tokens
    };
    tokens
        .chunks(effective_tokens)
        .map(<[String]>::to_vec)
        .collect()
}

/// Sum of activity weights in the heaviest planned shard.
#[cfg(test)]
fn heaviest_shard_weight(shards: &[Vec<String>], weights: &BTreeMap<String, u64>) -> u64 {
    shards
        .iter()
        .map(|shard| {
            shard
                .iter()
                .map(|token| weights.get(token).copied().unwrap_or(0))
                .sum::<u64>()
        })
        .max()
        .unwrap_or(0)
}

/// Decide whether the live shard layout must be rebuilt from measured peak
/// activity.
///
/// `weights` are per-token peak book-delta records in one activity bucket.
/// A shard is a candidate when its summed peak exceeds the ceiling and it has
/// more than one token; a single over-limit token cannot be split and remains
/// the latency watchdog's responsibility. The caller applies the consecutive
/// check requirement and the per-tick retirement cap.
fn shards_over_limit(
    live: &BTreeMap<u32, ShardHandle>,
    weights: &BTreeMap<String, u64>,
    limit: u64,
) -> Vec<u32> {
    let mut over: Vec<(u64, u32)> = Vec::new();
    for handle in live.values() {
        let load: u64 = handle
            .tokens
            .iter()
            .map(|token| weights.get(token).copied().unwrap_or(0))
            .sum();
        if load > limit && handle.tokens.len() > 1 {
            over.push((load, handle.shard_id));
        }
    }
    // Worst first, with shard id as the deterministic tie-break. The caller
    // retires only the first REBALANCE_MAX_SHARDS_PER_TICK of them.
    over.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
    over.into_iter().map(|(_, shard_id)| shard_id).collect()
}

struct ShardTaskRetirement {
    timed_out: bool,
    dropped: bool,
}

/// Prove a shard task future is gone before a replacement may subscribe.
///
/// The first wait allows cooperative retirement. On timeout the task is
/// aborted and a second wait requires the drop guard's permit; merely sending
/// an abort is not proof that a task blocked in connect or REST repair has
/// actually released its connection and readiness writes.
async fn wait_for_shard_task_drop(
    finished: &Arc<tokio::sync::Semaphore>,
    abort: &tokio::task::AbortHandle,
    drain_limit: Duration,
    abort_limit: Duration,
) -> ShardTaskRetirement {
    let first_wait = tokio::time::timeout(drain_limit, Arc::clone(finished).acquire_owned()).await;
    if matches!(first_wait, Ok(Ok(_))) {
        return ShardTaskRetirement {
            timed_out: false,
            dropped: true,
        };
    }
    abort.abort();
    let abort_wait = tokio::time::timeout(abort_limit, Arc::clone(finished).acquire_owned()).await;
    ShardTaskRetirement {
        timed_out: true,
        dropped: matches!(abort_wait, Ok(Ok(_))),
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum ShardRebalanceReason {
    ConnectionBudget,
    LatencySplit,
    Activity,
    LifecycleRetire,
}

impl ShardRebalanceReason {
    fn as_str(self) -> &'static str {
        match self {
            Self::ConnectionBudget => "connection_budget",
            Self::LatencySplit => "latency_split",
            Self::Activity => "activity",
            Self::LifecycleRetire => "lifecycle_retire",
        }
    }
}

/// Return only the live shards that contain at least one token being retired.
/// A lifecycle close must not reconnect unaffected shards.
fn shards_containing_tokens(
    live: &BTreeMap<u32, ShardHandle>,
    tokens: &BTreeSet<String>,
) -> Vec<u32> {
    live.iter()
        .filter(|(_, handle)| handle.tokens.iter().any(|token| tokens.contains(token)))
        .map(|(shard_id, _)| *shard_id)
        .collect()
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct LifecycleRetirementPlan {
    retired_tokens: BTreeSet<String>,
    condition_ids: Vec<String>,
    affected_shards: Vec<u32>,
}

/// Build the complete lifecycle-retirement decision without mutating either the
/// registry or the live shard topology. The main loop uses this as the only
/// source of retirement tokens and affected shard ids, keeping duplicate
/// channel messages, legacy caller tokens and outcome-list history consistent.
fn lifecycle_retirement_plan(
    registry: &SubscriptionRegistry,
    live: &BTreeMap<u32, ShardHandle>,
    batch: &[ConditionRetirement],
) -> LifecycleRetirementPlan {
    let mut tokens = BTreeSet::new();
    let mut conditions = BTreeSet::new();
    for retirement in batch {
        conditions.insert(retirement.condition_id.to_ascii_lowercase());
        tokens.extend(registry.tokens_for_condition(&retirement.condition_id));
        tokens.extend(retirement.tokens.iter().cloned());
    }
    let retired_tokens = tokens
        .into_iter()
        .filter(|token| registry.subscribed().contains(token))
        .collect::<BTreeSet<_>>();
    LifecycleRetirementPlan {
        affected_shards: shards_containing_tokens(live, &retired_tokens),
        retired_tokens,
        condition_ids: conditions.into_iter().collect(),
    }
}

fn tokens_for_rebalance_plan(
    live: &BTreeMap<u32, ShardHandle>,
    over: &[u32],
    additional_tokens: &[String],
    excluded_tokens: &BTreeSet<String>,
) -> Vec<String> {
    let mut tokens = Vec::new();
    for shard_id in over {
        if let Some(handle) = live.get(shard_id) {
            tokens.extend(handle.tokens.iter().cloned());
        }
    }
    tokens.extend(additional_tokens.iter().cloned());
    tokens.retain(|token| !excluded_tokens.contains(token));
    tokens.sort();
    tokens.dedup();
    tokens
}

#[cfg(not(test))]
const SHARD_DRAIN_ACK_TIMEOUT: Duration = Duration::from_secs(5);
#[cfg(test)]
const SHARD_DRAIN_ACK_TIMEOUT: Duration = Duration::from_millis(25);
#[cfg(not(test))]
const SHARD_DRAIN_ABORT_GRACE: Duration = Duration::from_secs(5);
#[cfg(test)]
const SHARD_DRAIN_ABORT_GRACE: Duration = Duration::from_millis(50);

#[allow(clippy::too_many_arguments)]
/// Retire the over-limit shards and replan every token they carried.
///
/// The rebalance is journalled before any shard is stopped, so a replay sees
/// the plan that produced the following gaps and reconnects. Shards that are
/// within the limit keep their connections and their generation counters.
///
/// A handle leaves `live` only after its task future is proven dropped. If a
/// drain cannot be proven, the still-live handles remain in `live` and the
/// runtime stops. That failed topology must never be reported as a successful
/// replacement plan.
async fn rebalance_shards(
    live: &mut BTreeMap<u32, ShardHandle>,
    over: &[u32],
    latency_split: bool,
    additional_tokens: &[String],
    excluded_tokens: &BTreeSet<String>,
    retired_condition_ids: &[String],
    reason: ShardRebalanceReason,
    profile: &crate::catalog::ProfileSpec,
    runtime: &ShardRuntime,
    weights: BTreeMap<String, u64>,
    next_shard_id: &mut u32,
    tasks: &mut Vec<JoinHandle<()>>,
    writer: &Arc<Mutex<JournalWriter>>,
    append_errors: &Arc<AtomicU64>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    event_count: &Arc<AtomicU64>,
) -> bool {
    if over.is_empty() {
        return false;
    }
    // Build the whole plan from immutable references first. The live layout is
    // changed only after the causal record is durable.
    let tokens = tokens_for_rebalance_plan(live, over, additional_tokens, excluded_tokens);
    let max_tokens = if latency_split {
        profile.latency_split_shard_size.max(1)
    } else {
        profile.shard_size.max(1)
    };
    let available_shards =
        available_shard_slots(live.len(), over.len(), profile.max_websocket_shards).max(1);
    let plan = plan_shards_by_weight_capped(
        &tokens,
        &weights,
        profile.shard_activity_limit,
        max_tokens,
        available_shards,
    );
    let first_new_id = *next_shard_id;
    let created: Vec<u32> = (0..plan.len() as u32)
        .map(|index| first_new_id + index)
        .collect();
    let observed = now_ms();
    // Only the retired tokens' weights are needed to explain this plan.
    // Keeping all several thousand observations would make every rebalance
    // record hundreds of kilobytes for no replay benefit.
    let relevant_weights: BTreeMap<String, u64> = tokens
        .iter()
        .filter_map(|token| weights.get(token).map(|weight| (token.clone(), *weight)))
        .collect();
    let record = ShardRebalance {
        observed_at_ms: observed,
        token_weights: relevant_weights,
        max_weight_per_shard: profile.shard_activity_limit,
        retired_shards: over.to_vec(),
        created_shards: created.clone(),
        plan: plan.clone(),
        reason: Some(reason.as_str().to_string()),
        retired_tokens: excluded_tokens.iter().cloned().collect(),
        condition_ids: retired_condition_ids.to_vec(),
        max_tokens_per_shard: Some(max_tokens),
        activity_bucket_ms: Some(ACTIVITY_BUCKET_MS),
        activity_window_buckets: Some(ACTIVITY_WINDOW_BUCKETS),
    };
    if append_checked(
        writer,
        append_errors,
        last_error,
        "shard rebalance journal append",
        EventPayload::ShardRebalance(record),
        observed,
        observed,
        None,
        1,
    )
    .await
    .is_err()
    {
        // Fail closed: no shard has been stopped and no replacement has been
        // spawned, so the live layout still matches the pre-rebalance journal.
        runtime.retirement_failed.store(true, Ordering::SeqCst);
        return false;
    }
    event_count.fetch_add(1, Ordering::SeqCst);

    // Stop and drain every retired task before the replacements subscribe.
    // A retired task writes one final gap and REST repair; letting it overlap
    // the new task can clear readiness after the new snapshot has landed and
    // can journal duplicate deltas from two live subscriptions.
    let mut retired = Vec::new();
    for shard_id in over {
        if let Some(handle) = live.get(shard_id) {
            handle.stop.store(true, Ordering::SeqCst);
            handle.wake.notify_one();
            retired.push((
                *shard_id,
                handle.tokens.clone(),
                Arc::clone(&handle.finished),
                handle.abort.clone(),
            ));
        }
    }
    // Drain the retired tasks concurrently. A `Notify` receipt is not enough:
    // the task future must actually be dropped before replacements subscribe.
    // Otherwise an aborted task can still wake from connect/REST repair and
    // clear readiness after the replacement installed a fresh snapshot.
    let waits = retired.into_iter().map(|(shard_id, tokens, finished, abort)| {
        let last_error = Arc::clone(last_error);
        async move {
            let retirement = wait_for_shard_task_drop(
                &finished,
                &abort,
                SHARD_DRAIN_ACK_TIMEOUT,
                SHARD_DRAIN_ABORT_GRACE,
            )
            .await;
            if retirement.timed_out {
                record_last_error(
                    &last_error,
                    format!(
                        "shard {shard_id} did not acknowledge retirement within 5 s; task aborted"
                    ),
                )
                .await;
            }
            if !retirement.dropped {
                record_last_error(
                    &last_error,
                    format!(
                        "shard {shard_id} could not be proven terminated after abort; refusing replacement"
                    ),
                )
                .await;
            }
            (shard_id, tokens, retirement.timed_out, retirement.dropped)
        }
    });
    let drained = futures_util::future::join_all(waits).await;
    let mut all_dropped = true;
    let mut undropped = Vec::new();
    for (shard_id, tokens, timed_out, dropped) in drained {
        all_dropped &= dropped;
        if dropped {
            // The task future has been dropped; its old ownership is over and
            // only now may the live topology forget it.
            live.remove(&shard_id);
        } else {
            // Keep the stopped-but-unproven handle in the topology. The
            // runtime is about to fail closed, and the retained handle tells
            // status/evidence readers that this shard was not successfully
            // replaced.
            undropped.push(shard_id);
        }
        if timed_out {
            // The task was cancelled before it could journal its final gap.
            // Preserve the handoff evidence and clear readiness centrally.
            append_gaps(
                writer,
                shard_id,
                0,
                &tokens,
                "shard_rebalance_timeout",
                event_count,
                &runtime.ready_tokens,
                append_errors,
                last_error,
            )
            .await;
        }
    }
    if !all_dropped {
        // Starting any replacement while an old task may still be alive would
        // create dual ownership of the same token. Fail the whole collection
        // closed instead of silently risking duplicate books.
        runtime.stop.store(true, Ordering::SeqCst);
        runtime.retirement_failed.store(true, Ordering::SeqCst);
        record_last_error(
            last_error,
            format!(
                "shard rebalance failed to prove all retired tasks dropped; retained live handles for shard(s) {undropped:?}"
            ),
        )
        .await;
        // The plan record above is deliberately durable before stopping the
        // old tasks. Append an explicit failed outcome as well; otherwise a
        // reader would see `created_shards`/`plan` and no indication that no
        // replacement was ever committed.
        let failure_observed = now_ms();
        let failure = ShardRebalance {
            observed_at_ms: failure_observed,
            token_weights: BTreeMap::new(),
            max_weight_per_shard: profile.shard_activity_limit,
            retired_shards: over.to_vec(),
            created_shards: Vec::new(),
            plan: Vec::new(),
            reason: Some("shard_rebalance_failed".to_string()),
            retired_tokens: excluded_tokens.iter().cloned().collect(),
            condition_ids: retired_condition_ids.to_vec(),
            max_tokens_per_shard: Some(max_tokens),
            activity_bucket_ms: Some(ACTIVITY_BUCKET_MS),
            activity_window_buckets: Some(ACTIVITY_WINDOW_BUCKETS),
        };
        if append_checked(
            writer,
            append_errors,
            last_error,
            "failed shard rebalance journal append",
            EventPayload::ShardRebalance(failure),
            failure_observed,
            failure_observed,
            None,
            1,
        )
        .await
        .is_ok()
        {
            event_count.fetch_add(1, Ordering::SeqCst);
        }
        return false;
    }
    tracing::info!(
        retired = over.len(),
        created = created.len(),
        reason = reason.as_str(),
        "rebalancing websocket shards by measured activity"
    );
    spawn_shard_tasks_with_plan(
        profile,
        runtime,
        &tokens,
        ShardSpawnRequest {
            plan: Some(plan),
            max_shards: profile.max_websocket_shards,
        },
        next_shard_id,
        tasks,
        live,
    )
    .await;
    true
}

/// One live shard: its id, its tokens, and the handles that retire it.
///
/// `stop` is the fast flag checked in hot paths; `wake` interrupts a select
/// that is waiting for socket traffic; `done` lets a rebalance wait until the
/// retired task has journalled its final gap and REST repair before starting a
/// replacement. Without the drain, an old task can clear a token from
/// `ready_tokens` after the new shard has already installed a fresh snapshot.
struct ShardHandle {
    shard_id: u32,
    tokens: Vec<String>,
    stop: Arc<AtomicBool>,
    wake: Arc<Notify>,
    /// Semaphore permit emitted only when the task future is dropped. Waiting
    /// on this, not merely receiving a stop notification, proves that an old
    /// shard cannot mutate readiness after a replacement starts.
    finished: Arc<tokio::sync::Semaphore>,
    /// Cancels the task if it does not acknowledge retirement before the
    /// bounded drain deadline. This closes the old/new subscription overlap
    /// window even when the task is blocked in a REST repair or connect.
    abort: tokio::task::AbortHandle,
}

struct TaskFinishedGuard(Arc<tokio::sync::Semaphore>);

impl Drop for TaskFinishedGuard {
    fn drop(&mut self) {
        self.0.add_permits(1);
    }
}

/// Remaining websocket slots after accounting for shards that will be retired.
fn available_shard_slots(live_count: usize, retiring: usize, max_shards: usize) -> usize {
    max_shards.saturating_sub(live_count.saturating_sub(retiring))
}

/// At a full connection budget, merge newly listed tokens into the existing
/// shard carrying the fewest tokens. This keeps the hard connection bound
/// without dropping newly admitted legs from the append-only membership.
fn shard_to_merge_for_new_tokens(live: &BTreeMap<u32, ShardHandle>) -> Option<u32> {
    live.iter()
        .min_by_key(|(shard_id, handle)| (handle.tokens.len(), **shard_id))
        .map(|(shard_id, _)| *shard_id)
}

/// Start one websocket shard per planned token group.
///
/// Tokens are first packed by measured activity when weights are available
/// (ADR-069), falling back to equal-count chunks when they are not, so the
/// first launch before any measurement behaves exactly as before.
async fn spawn_shard_tasks(
    profile: &crate::catalog::ProfileSpec,
    runtime: &ShardRuntime,
    tokens: &[String],
    max_shards: usize,
    next_shard_id: &mut u32,
    tasks: &mut Vec<JoinHandle<()>>,
    live: &mut BTreeMap<u32, ShardHandle>,
) {
    spawn_shard_tasks_with_plan(
        profile,
        runtime,
        tokens,
        ShardSpawnRequest {
            plan: None,
            max_shards,
        },
        next_shard_id,
        tasks,
        live,
    )
    .await;
}

struct ShardSpawnRequest {
    plan: Option<Vec<Vec<String>>>,
    max_shards: usize,
}

/// Whether a concrete shard plan had to exceed a measured per-connection
/// limit because the connection budget cannot grow. A single over-limit token
/// is not a capacity-plan failure: it is unsplittable and remains the latency
/// watchdog's responsibility.
fn shard_plan_capacity_infeasible(
    groups: &[Vec<String>],
    weights: Option<&BTreeMap<String, u64>>,
    shard_size: usize,
    activity_limit: u64,
) -> bool {
    let token_over = groups.iter().any(|group| group.len() > shard_size);
    let activity_over = weights.is_some_and(|weights| {
        groups.iter().any(|group| {
            group.len() > 1
                && group
                    .iter()
                    .map(|token| weights.get(token).copied().unwrap_or(0))
                    .sum::<u64>()
                    > activity_limit
        })
    });
    token_over || activity_over
}

/// Start shards, optionally from an explicit plan produced by a rebalance.
async fn spawn_shard_tasks_with_plan(
    profile: &crate::catalog::ProfileSpec,
    runtime: &ShardRuntime,
    tokens: &[String],
    request: ShardSpawnRequest,
    next_shard_id: &mut u32,
    tasks: &mut Vec<JoinHandle<()>>,
    live: &mut BTreeMap<u32, ShardHandle>,
) {
    let weights = runtime.token_activity.lock().await.snapshot(now_ms());
    let groups = match request.plan {
        Some(plan) => plan,
        None => match &weights {
            Some(weights) => {
                let heaviest_unplanned = tokens
                    .iter()
                    .map(|token| weights.get(token).copied().unwrap_or(0))
                    .max()
                    .unwrap_or(0);
                // Plan by activity only when the measurement says some token
                // is heavy; otherwise keep the deterministic equal-count
                // layout so a quiet catalog does not reshuffle on every tick.
                if heaviest_unplanned >= profile.shard_activity_limit {
                    plan_shards_by_weight_capped(
                        tokens,
                        weights,
                        profile.shard_activity_limit,
                        profile.shard_size.max(1),
                        request.max_shards,
                    )
                } else {
                    equal_count_shards(tokens, profile.shard_size.max(1), request.max_shards)
                }
            }
            None => equal_count_shards(tokens, profile.shard_size.max(1), request.max_shards),
        },
    };
    if shard_plan_capacity_infeasible(
        &groups,
        weights.as_ref(),
        profile.shard_size.max(1),
        profile.shard_activity_limit,
    ) {
        runtime.capacity_infeasible.store(true, Ordering::SeqCst);
    }
    for shard_tokens in groups {
        let shard_id = *next_shard_id;
        *next_shard_id = next_shard_id.saturating_add(1);
        let stop = Arc::new(AtomicBool::new(false));
        let wake = Arc::new(Notify::new());
        let finished = Arc::new(tokio::sync::Semaphore::new(0));
        let finished_guard = TaskFinishedGuard(Arc::clone(&finished));
        let runtime = runtime.clone();
        let shard_stop = Arc::clone(&stop);
        let shard_wake = Arc::clone(&wake);
        let tokens_for_task = shard_tokens.clone();
        let task = tokio::spawn(async move {
            let _finished_guard = finished_guard;
            shard_loop_with_stop(shard_id, tokens_for_task, runtime, shard_stop, shard_wake).await;
        });
        let abort = task.abort_handle();
        tasks.push(task);
        live.insert(
            shard_id,
            ShardHandle {
                shard_id,
                tokens: shard_tokens,
                stop,
                wake,
                finished,
                abort,
            },
        );
    }
}

fn event_token_id(event: &EventPayload) -> Option<&str> {
    match event {
        EventPayload::BookSnapshot(snapshot) => Some(snapshot.token_id.as_str()),
        EventPayload::BookDelta(delta) => Some(delta.token_id.as_str()),
        EventPayload::PublicTrade(trade) => Some(trade.token_id.as_str()),
        EventPayload::TickSizeChange(change) => Some(change.token_id.as_str()),
        _ => None,
    }
}

fn event_is_for_shard(event: &EventPayload, tokens: &HashSet<&str>) -> bool {
    event_token_id(event).is_none_or(|token| tokens.contains(token))
}

const LAST_ERROR_HISTORY_LIMIT: usize = 8;

/// Bounded structured error history. Storing entries separately is
/// load-bearing: `"; "` is the public report separator and also a legal
/// substring of an individual error message, so joined text can never be
/// parsed back into the entries that produced it.
type LastErrorHistory = VecDeque<String>;

fn last_error_report(history: &LastErrorHistory) -> Option<String> {
    if history.is_empty() {
        None
    } else {
        Some(history.iter().cloned().collect::<Vec<_>>().join("; "))
    }
}

async fn last_error_snapshot(last_error: &Mutex<LastErrorHistory>) -> Option<String> {
    last_error_report(&*last_error.lock().await)
}

async fn record_last_error(last_error: &Mutex<LastErrorHistory>, message: impl Into<String>) {
    let message = message.into();
    let mut history = last_error.lock().await;
    history.retain(|entry| entry != &message);
    history.push_back(message);
    while history.len() > LAST_ERROR_HISTORY_LIMIT {
        history.pop_front();
    }
}

#[allow(clippy::too_many_arguments)]
fn append_checked_locked(
    writer: &mut JournalWriter,
    append_errors: &AtomicU64,
    payload: EventPayload,
    received_at_ms: TimestampMs,
    exchange_ts_ms: TimestampMs,
    shard: Option<u32>,
    generation: u64,
) -> Result<(), JournalError> {
    append_record_checked_locked(
        writer,
        append_errors,
        payload,
        received_at_ms,
        exchange_ts_ms,
        shard,
        generation,
    )
    .map(|_| ())
}

#[allow(clippy::too_many_arguments)]
fn append_record_checked_locked(
    writer: &mut JournalWriter,
    append_errors: &AtomicU64,
    payload: EventPayload,
    received_at_ms: TimestampMs,
    exchange_ts_ms: TimestampMs,
    shard: Option<u32>,
    generation: u64,
) -> Result<crate::journal::JournalRecord, JournalError> {
    match writer.append(payload, received_at_ms, exchange_ts_ms, shard, generation) {
        Ok(record) => Ok(record),
        Err(error) => {
            append_errors.fetch_add(1, Ordering::SeqCst);
            Err(error)
        }
    }
}

#[allow(clippy::too_many_arguments)]
async fn append_checked(
    writer: &Arc<Mutex<JournalWriter>>,
    append_errors: &Arc<AtomicU64>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    context: &str,
    payload: EventPayload,
    received_at_ms: TimestampMs,
    exchange_ts_ms: TimestampMs,
    shard: Option<u32>,
    generation: u64,
) -> Result<(), JournalError> {
    let append_result = {
        let mut writer = writer.lock().await;
        append_checked_locked(
            &mut writer,
            append_errors,
            payload,
            received_at_ms,
            exchange_ts_ms,
            shard,
            generation,
        )
    };
    match append_result {
        Ok(_) => Ok(()),
        Err(error) => {
            record_last_error(last_error, format!("{context}: {error}")).await;
            Err(error)
        }
    }
}

#[allow(clippy::too_many_arguments)]
async fn append_condition_lifecycle(
    writer: &Arc<Mutex<JournalWriter>>,
    append_errors: &Arc<AtomicU64>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    states: &Arc<Mutex<ConditionLifecycleRegistry>>,
    context: &str,
    event: LifecycleEvent,
    received_at_ms: TimestampMs,
    shard: Option<u32>,
    generation: u64,
) -> Result<Option<u64>, JournalError> {
    let append_result = {
        let mut writer = writer.lock().await;
        let mut lifecycle_states = states.lock().await;
        let condition_key = event.condition_id.to_ascii_lowercase();
        let stale = lifecycle_states.get(&condition_key).is_some_and(|state| {
            event.exchange_ts_ms < state.latest_exchange_ts_ms
                || (state.terminal
                    && event.exchange_ts_ms <= state.terminal_at_ms.unwrap_or(event.exchange_ts_ms))
        });
        if stale {
            Ok(None)
        } else {
            let record = append_record_checked_locked(
                &mut writer,
                append_errors,
                EventPayload::Lifecycle(event.clone()),
                received_at_ms,
                event.exchange_ts_ms,
                shard,
                generation,
            );
            if let Ok(record) = &record {
                let terminal = matches!(
                    event.state,
                    LifecycleState::Closed | LifecycleState::Resolved
                );
                let latest_exchange_ts_ms = lifecycle_states
                    .get(&condition_key)
                    .map_or(event.exchange_ts_ms, |previous| {
                        previous.latest_exchange_ts_ms.max(event.exchange_ts_ms)
                    });
                lifecycle_states.insert(
                    condition_key,
                    ConditionLifecycleState {
                        journal_sequence: record.sequence,
                        terminal,
                        terminal_at_ms: terminal.then_some(event.exchange_ts_ms),
                        latest_exchange_ts_ms,
                    },
                );
            }
            record.map(|record| Some(record.sequence))
        }
    };
    match append_result {
        Ok(sequence) => Ok(sequence),
        Err(error) => {
            record_last_error(last_error, format!("{context}: {error}")).await;
            Err(error)
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn append_repair_snapshot_locked(
    writer: &mut JournalWriter,
    ready_tokens: &mut BTreeSet<String>,
    append_errors: &AtomicU64,
    shard_id: u32,
    generation: u64,
    received_at_ms: TimestampMs,
    book: BookSnapshot,
) -> Result<(), JournalError> {
    let token_id = book.token_id.clone();
    let exchange_ts_ms = book.exchange_ts_ms;
    append_checked_locked(
        writer,
        append_errors,
        EventPayload::BookSnapshot(book),
        received_at_ms,
        exchange_ts_ms,
        Some(shard_id),
        generation,
    )?;
    ready_tokens.insert(token_id);
    Ok(())
}

#[cfg(test)]
#[allow(clippy::too_many_arguments)]
async fn append_repair_snapshot(
    writer: &Arc<Mutex<JournalWriter>>,
    event_count: &Arc<AtomicU64>,
    ready_tokens: &Arc<RwLock<BTreeSet<String>>>,
    append_errors: &Arc<AtomicU64>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    shard_id: u32,
    generation: u64,
    received_at_ms: TimestampMs,
    book: BookSnapshot,
) -> bool {
    let result = {
        let mut writer = writer.lock().await;
        let mut ready_tokens = ready_tokens.write().await;
        append_repair_snapshot_locked(
            &mut writer,
            &mut ready_tokens,
            append_errors,
            shard_id,
            generation,
            received_at_ms,
            book,
        )
    };
    match result {
        Ok(()) => {
            event_count.fetch_add(1, Ordering::SeqCst);
            true
        }
        Err(error) => {
            record_last_error(
                last_error,
                format!("shard {shard_id} REST repair snapshot append: {error}"),
            )
            .await;
            false
        }
    }
}

#[allow(clippy::too_many_arguments)]
async fn append_market_event(
    writer: &Arc<Mutex<JournalWriter>>,
    ready_tokens: &Arc<RwLock<BTreeSet<String>>>,
    event_count: &Arc<AtomicU64>,
    append_errors: &Arc<AtomicU64>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    shard_id: u32,
    generation: u64,
    received_at_ms: TimestampMs,
    event: ParsedMarketEvent,
    token_activity: &Arc<Mutex<TokenActivity>>,
) -> bool {
    let snapshot_token = match &event.payload {
        EventPayload::BookSnapshot(snapshot) => Some(snapshot.token_id.clone()),
        _ => None,
    };
    // Only book deltas create the frame load that the shard plan is about.
    // Trades and tick-size changes are rare enough to ignore here.
    let weight_token = match &event.payload {
        EventPayload::BookDelta(delta) => Some(delta.token_id.clone()),
        _ => None,
    };
    let append_result = append_checked(
        writer,
        append_errors,
        last_error,
        &format!("shard {shard_id} append"),
        event.payload,
        received_at_ms,
        event.exchange_ts_ms,
        Some(shard_id),
        generation,
    )
    .await;
    match append_result {
        Ok(_) => {
            if let Some(token_id) = snapshot_token {
                ready_tokens.write().await.insert(token_id);
            }
            if let Some(token) = weight_token.as_deref() {
                token_activity.lock().await.observe(token, received_at_ms);
            }
            event_count.fetch_add(1, Ordering::SeqCst);
            true
        }
        Err(_) => false,
    }
}

#[cfg(test)]
async fn shard_loop(shard_id: u32, tokens: Vec<String>, runtime: ShardRuntime) {
    shard_loop_with_stop(
        shard_id,
        tokens,
        runtime,
        Arc::new(AtomicBool::new(false)),
        Arc::new(Notify::new()),
    )
    .await;
}

async fn shard_loop_with_stop(
    shard_id: u32,
    tokens: Vec<String>,
    runtime: ShardRuntime,
    shard_stop: Arc<AtomicBool>,
    shard_wake: Arc<Notify>,
) {
    let ShardRuntime {
        ws_url,
        proxy,
        ready_timeout,
        book_resync,
        initial_anchor,
        latency_watchdog,
        token_activity,
        watchdog_trips,
        connect_gate,
        client,
        writer,
        stop,
        event_count,
        append_errors,
        parse_errors,
        ready_tokens,
        last_error,
        ..
    } = runtime;
    let mut watchdog = latency_watchdog.map(|(threshold, dwell)| {
        LatencyWatchdog::new(
            threshold.as_millis() as TimestampMs,
            dwell.as_millis() as TimestampMs,
        )
    });
    // Set when the inner loop exits because the latency watchdog tripped. The
    // gap and reconnect records then name the real cause instead of the
    // generic "disconnected".
    let mut watchdog_disconnect: Option<TimestampMs> = None;
    let mut reconnect_reason = "reconnect";
    let token_set: HashSet<&str> = tokens.iter().map(String::as_str).collect();
    let mut generation = 0u64;
    let mut backoff = Duration::from_secs(1);
    let mut had_connection = false;
    let mut initial_anchor_done = false;
    while !stop.load(Ordering::SeqCst) && !shard_stop.load(Ordering::SeqCst) {
        generation += 1;
        tracing::info!(
            shard = shard_id,
            generation,
            assets = tokens.len(),
            "connecting public market websocket"
        );
        let connection = {
            let _permit = connect_gate.acquire().await;
            tokio::time::timeout(
                ready_timeout,
                connect_market_socket(&ws_url, proxy.as_deref()),
            )
            .await
            .map_err(|_| format!("websocket connect timed out after {ready_timeout:?}"))
            .and_then(|result| result)
        };
        let mut socket = match connection {
            Ok(value) => value,
            Err(error) => {
                record_last_error(&last_error, format!("shard {shard_id} connect: {error}")).await;
                append_reconnect(
                    &writer,
                    &append_errors,
                    &last_error,
                    shard_id,
                    generation,
                    "connect_failed",
                    &event_count,
                )
                .await;
                tokio::time::sleep(backoff).await;
                backoff = (backoff * 2).min(Duration::from_secs(30));
                continue;
            }
        };
        backoff = Duration::from_secs(1);
        if had_connection {
            append_reconnect(
                &writer,
                &append_errors,
                &last_error,
                shard_id,
                generation,
                reconnect_reason,
                &event_count,
            )
            .await;
        }
        had_connection = true;
        let subscription = serde_json::json!({
            "type": "market",
            "assets_ids": tokens,
            "initial_dump": true,
            "level": 2,
            "custom_feature_enabled": false
        });
        tracing::info!(shard = shard_id, generation, "sending market subscription");
        if let Err(error) = socket
            .send(Message::Text(subscription.to_string().into()))
            .await
        {
            record_last_error(&last_error, format!("shard {shard_id} subscribe: {error}")).await;
            continue;
        }
        // The public `book` websocket event normally omits the metadata that
        // the exchange orderbook hash covers (`min_order_size`, `neg_risk`,
        // `last_trade_price`, `version`). Establish a full-depth REST anchor
        // before consuming the first stream frame so later snapshots and
        // deltas have point-in-time hash context instead of being unverified
        // for the entire session.
        if initial_anchor && !initial_anchor_done {
            repair_tokens_with_history(
                &client,
                &writer,
                &event_count,
                &ready_tokens,
                &last_error,
                &append_errors,
                shard_id,
                generation,
                &tokens,
                "initial_anchor",
            )
            .await;
            // Retry the anchor after a reconnect if any token still lacks the
            // full-depth context. Never mark an empty/failed response as the
            // completed initial proof.
            let anchored = {
                let ready = ready_tokens.read().await;
                tokens.iter().all(|token| ready.contains(token))
            };
            initial_anchor_done = anchored;
        }
        let mut heartbeat = tokio::time::interval(Duration::from_secs(10));
        let mut resync = book_resync.map(tokio::time::interval);
        if let Some(timer) = resync.as_mut() {
            timer.tick().await;
        }
        loop {
            if stop.load(Ordering::SeqCst) || shard_stop.load(Ordering::SeqCst) {
                break;
            }
            tokio::select! {
                _ = shard_wake.notified() => {
                    break;
                }
                _ = heartbeat.tick() => {
                    if let Err(error) = socket.send(Message::Text("PING".into())).await {
                        record_last_error(&last_error, format!("shard {shard_id} ping: {error}")).await;
                        break;
                    }
                }
                _ = async {
                    if let Some(timer) = resync.as_mut() {
                        timer.tick().await;
                    } else {
                        std::future::pending::<()>().await;
                    }
                } => {
                    repair_tokens_with_history(
                        &client,
                        &writer,
                        &event_count,
                        &ready_tokens,
                        &last_error,
                        &append_errors,
                        shard_id,
                        generation,
                        &tokens,
                        "periodic_resync",
                    )
                    .await;
                }
                message = socket.next() => {
                    let Some(message) = message else { break; };
                    match message {
                        Ok(Message::Text(text)) => {
                            let received = now_ms();
                            if latency_watchdog_trips(
                                watchdog.as_mut(),
                                &last_error,
                                shard_id,
                                generation,
                                text.as_str(),
                                received,
                            )
                            .await
                            {
                                record_watchdog_trip(&watchdog_trips, shard_id, received).await;
                                watchdog_disconnect = Some(received);
                                break;
                            }
                            match parse_market_frame(text.as_str(), received) {
                                Ok(frame) => {
                                    for rejected in &frame.rejected {
                                        parse_errors.fetch_add(1, Ordering::SeqCst);
                                        record_last_error(
                                            &last_error,
                                            format!("shard {shard_id} parse: {rejected}"),
                                        )
                                        .await;
                                    }
                                    for event in frame.events {
                                        if !event_is_for_shard(&event.payload, &token_set) {
                                            continue;
                                        }
                                        if !append_market_event(
                                            &writer,
                                            &ready_tokens,
                                            &event_count,
                                            &append_errors,
                                            &last_error,
                                            shard_id,
                                            generation,
                                            received,
                                            event,
                                            &token_activity,
                                        ).await {
                                            stop.store(true, Ordering::SeqCst);
                                            break;
                                        }
                                    }
                                }
                                Err(error) => {
                                    parse_errors.fetch_add(1, Ordering::SeqCst);
                                    record_last_error(
                                        &last_error,
                                        format!("shard {shard_id} parse: {error}"),
                                    )
                                    .await;
                                }
                            }
                        }
                        Ok(Message::Binary(bytes)) => {
                            let received = now_ms();
                            let text = String::from_utf8_lossy(&bytes);
                            // The public market feed delivers JSON as binary
                            // websocket frames, so the latency watchdog must
                            // run here as well as on the text path. Observing
                            // only the text arm left the live feed unwatched
                            // while a text-only test passed.
                            if latency_watchdog_trips(
                                watchdog.as_mut(),
                                &last_error,
                                shard_id,
                                generation,
                                &text,
                                received,
                            )
                            .await
                            {
                                record_watchdog_trip(&watchdog_trips, shard_id, received).await;
                                watchdog_disconnect = Some(received);
                                break;
                            }
                            match parse_market_frame(&text, received) {
                                Ok(frame) => {
                                    for rejected in &frame.rejected {
                                        parse_errors.fetch_add(1, Ordering::SeqCst);
                                        record_last_error(
                                            &last_error,
                                            format!("shard {shard_id} parse: {rejected}"),
                                        )
                                        .await;
                                    }
                                    for event in frame.events {
                                        if !event_is_for_shard(&event.payload, &token_set) {
                                            continue;
                                        }
                                        if !append_market_event(
                                            &writer,
                                            &ready_tokens,
                                            &event_count,
                                            &append_errors,
                                            &last_error,
                                            shard_id,
                                            generation,
                                            received,
                                            event,
                                            &token_activity,
                                        ).await {
                                            stop.store(true, Ordering::SeqCst);
                                            break;
                                        }
                                    }
                                }
                                Err(error) => {
                                    parse_errors.fetch_add(1, Ordering::SeqCst);
                                    record_last_error(
                                        &last_error,
                                        format!("shard {shard_id} parse: {error}"),
                                    )
                                    .await;
                                }
                            }
                        }
                        Ok(Message::Ping(payload)) => { let _ = socket.send(Message::Pong(payload)).await; }
                        Ok(Message::Pong(_)) | Ok(Message::Frame(_)) => {}
                        Ok(Message::Close(_)) => break,
                        Err(error) => {
                            record_last_error(&last_error, format!("shard {shard_id} socket: {error}"))
                                .await;
                            break;
                        }
                    }
                }
            }
        }
        let planned_retirement = shard_stop.load(Ordering::SeqCst) && !stop.load(Ordering::SeqCst);
        if planned_retirement {
            // A planned rebalance removes this shard even though the session
            // continues. Journal the handoff as a real gap and clear readiness
            // before the replacement subscribes; otherwise replay would keep
            // using the old book through the interval with no live owner.
            append_gaps(
                &writer,
                shard_id,
                generation,
                &tokens,
                "shard_rebalance",
                &event_count,
                &ready_tokens,
                &append_errors,
                &last_error,
            )
            .await;
        }
        if stop.load(Ordering::SeqCst) || shard_stop.load(Ordering::SeqCst) {
            break;
        }
        let gap_reason = if watchdog_disconnect.take().is_some() {
            reconnect_reason = "latency_watchdog";
            "latency_watchdog"
        } else {
            reconnect_reason = "reconnect";
            "disconnected"
        };
        append_gaps(
            &writer,
            shard_id,
            generation,
            &tokens,
            gap_reason,
            &event_count,
            &ready_tokens,
            &append_errors,
            &last_error,
        )
        .await;
        repair_tokens_with_history(
            &client,
            &writer,
            &event_count,
            &ready_tokens,
            &last_error,
            &append_errors,
            shard_id,
            generation,
            &tokens,
            "reconnect_repair",
        )
        .await;
        tokio::time::sleep(Duration::from_secs(2)).await;
    }
}

enum MarketSocket {
    Direct(WebSocketStream<MaybeTlsStream<TcpStream>>),
    Proxy(WebSocketStream<tokio_rustls::client::TlsStream<Socks5Stream<TcpStream>>>),
}

impl MarketSocket {
    async fn send(&mut self, message: Message) -> Result<(), String> {
        match self {
            Self::Direct(socket) => socket
                .send(message)
                .await
                .map_err(|error| error.to_string()),
            Self::Proxy(socket) => socket
                .send(message)
                .await
                .map_err(|error| error.to_string()),
        }
    }

    async fn next(&mut self) -> Option<Result<Message, String>> {
        match self {
            Self::Direct(socket) => socket
                .next()
                .await
                .map(|item| item.map_err(|error| error.to_string())),
            Self::Proxy(socket) => socket
                .next()
                .await
                .map(|item| item.map_err(|error| error.to_string())),
        }
    }
}

/// Observe one frame's delivery latency and report whether the shard must be
/// reconnected. Shared by the text and binary websocket arms; the public feed
/// uses binary frames, so a watchdog wired into only one arm would never see
/// live traffic.
#[allow(clippy::too_many_arguments)]
async fn latency_watchdog_trips(
    watchdog: Option<&mut LatencyWatchdog>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    shard_id: u32,
    generation: u64,
    text: &str,
    received_ms: TimestampMs,
) -> bool {
    let Some(watchdog) = watchdog else {
        return false;
    };
    let Some(latency) = frame_max_latency_ms(text, received_ms) else {
        return false;
    };
    if !watchdog.observe(received_ms, latency) {
        return false;
    }
    tracing::warn!(
        shard = shard_id,
        generation,
        latency_ms = latency,
        "reconnecting: websocket delivery latency is persistently above the watchdog threshold"
    );
    record_last_error(
        last_error,
        format!(
            "shard {shard_id} latency watchdog: sustained delivery latency {latency}ms; reconnecting"
        ),
    )
    .await;
    true
}

/// Largest `received - server_timestamp` among the market events in one frame.
///
/// Returns `None` when the frame carries no timestamped market event, so a
/// subscription acknowledgement or a pong does not count as a latency sample.
/// Only the cheap timestamp fields are read; the frame is still parsed in full
/// by the regular path afterwards.
fn frame_max_latency_ms(text: &str, received_ms: TimestampMs) -> Option<TimestampMs> {
    let value: serde_json::Value = serde_json::from_str(text).ok()?;
    // The live feed sends a `price_change` as one JSON object and the initial
    // `book` dump as an array of objects. Reading only the array form left the
    // watchdog blind to every incremental frame.
    let events: Vec<&serde_json::Value> = match &value {
        serde_json::Value::Array(items) => items.iter().collect(),
        single @ serde_json::Value::Object(_) => vec![single],
        _ => return None,
    };
    let mut max_latency = None;
    for event in events {
        // Only `price_change` carries the send time of an incremental update.
        // The initial `book` dump is stamped with the book's last change, so
        // a freshly subscribed connection would look backlogged by the age of
        // its quietest book and the watchdog would trip seconds after every
        // reconnect, which is exactly the reconnect storm seen in v8.
        if event.get("event_type").and_then(serde_json::Value::as_str) != Some("price_change") {
            continue;
        }
        // The live feed sends `timestamp` as a JSON string of milliseconds;
        // accept the number form too, exactly as `required_timestamp` does in
        // the frame parser. Reading only numbers left the watchdog blind on
        // real traffic.
        let Some(timestamp) = event
            .get("timestamp")
            .and_then(|value| match value {
                serde_json::Value::Number(number) => number.as_i64(),
                serde_json::Value::String(raw) => raw.parse::<i64>().ok(),
                _ => None,
            })
            .filter(|timestamp| *timestamp > 0)
        else {
            continue;
        };
        let latency = received_ms.saturating_sub(timestamp);
        max_latency =
            Some(max_latency.map_or(latency, |current: TimestampMs| current.max(latency)));
    }
    max_latency
}

async fn connect_market_socket(url: &str, proxy: Option<&str>) -> Result<MarketSocket, String> {
    if let Some(proxy) = proxy {
        let proxy_url = Url::parse(proxy).map_err(|error| error.to_string())?;
        let proxy_host = proxy_url
            .host_str()
            .ok_or_else(|| "proxy URL lacks host".to_string())?
            .to_string();
        let proxy_port = proxy_url.port().unwrap_or(1080);
        let target = Url::parse(url).map_err(|error| error.to_string())?;
        let target_host = target
            .host_str()
            .ok_or_else(|| "websocket URL lacks host".to_string())?
            .to_string();
        let target_port = target.port_or_known_default().unwrap_or(443);
        let socks = Socks5Stream::connect(
            (proxy_host.as_str(), proxy_port),
            (target_host.as_str(), target_port),
        )
        .await
        .map_err(|error| format!("SOCKS5 connect: {error}"))?;
        let mut roots = RootCertStore::empty();
        roots.extend(webpki_roots::TLS_SERVER_ROOTS.iter().cloned());
        let config = ClientConfig::builder()
            .with_root_certificates(roots)
            .with_no_client_auth();
        let connector = TlsConnector::from(Arc::new(config));
        let server_name = ServerName::try_from(target_host)
            .map_err(|error| format!("invalid TLS server name: {error}"))?;
        let tls = connector
            .connect(server_name, socks)
            .await
            .map_err(|error| format!("TLS connect: {error}"))?;
        let (socket, _) = tokio_tungstenite::client_async(url, tls)
            .await
            .map_err(|error| format!("websocket handshake: {error}"))?;
        return Ok(MarketSocket::Proxy(socket));
    }
    let (socket, _) = tokio_tungstenite::connect_async(url)
        .await
        .map_err(|error| error.to_string())?;
    Ok(MarketSocket::Direct(socket))
}

async fn append_reconnect(
    writer: &Arc<Mutex<JournalWriter>>,
    append_errors: &Arc<AtomicU64>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    shard_id: u32,
    generation: u64,
    reason: &str,
    event_count: &Arc<AtomicU64>,
) {
    let now = now_ms();
    let append_result = append_checked(
        writer,
        append_errors,
        last_error,
        &format!("shard {shard_id} reconnect append"),
        EventPayload::Reconnect(Reconnect {
            shard: shard_id,
            generation,
            reason: reason.to_string(),
            received_at_ms: now,
        }),
        now,
        now,
        Some(shard_id),
        generation,
    )
    .await;
    if append_result.is_ok() {
        event_count.fetch_add(1, Ordering::SeqCst);
    }
}

#[allow(clippy::too_many_arguments)]
async fn append_gaps(
    writer: &Arc<Mutex<JournalWriter>>,
    shard_id: u32,
    generation: u64,
    tokens: &[String],
    reason: &str,
    event_count: &Arc<AtomicU64>,
    ready_tokens: &Arc<RwLock<BTreeSet<String>>>,
    append_errors: &Arc<AtomicU64>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
) {
    let now = now_ms();
    for token in tokens {
        let append_result = append_checked(
            writer,
            append_errors,
            last_error,
            &format!("shard {shard_id} gap append"),
            EventPayload::Gap(Gap {
                token_id: token.clone(),
                shard: shard_id,
                generation,
                reason: reason.to_string(),
                exchange_ts_ms: now,
                // A connection-level gap (disconnect, shard restart) is not a
                // sequence jump: the collector has no exchange sequence to
                // report for either end of the hole, so both stay None and the
                // fields are omitted from the serialized record.
                expected_sequence: None,
                observed_sequence: None,
            }),
            now,
            now,
            Some(shard_id),
            generation,
        )
        .await;
        if append_result.is_ok() {
            event_count.fetch_add(1, Ordering::SeqCst);
        }
    }
    // Readiness is an in-memory truth claim, not a journal side effect. Once
    // this shard is disconnected, none of its books are live even if the gap
    // record cannot be persisted; retaining them would let status and shard
    // planning act on stale data. The append failure is separately surfaced
    // through append_errors/last_error and degrades the collector.
    let disconnected: HashSet<&str> = tokens.iter().map(String::as_str).collect();
    ready_tokens
        .write()
        .await
        .retain(|token| !disconnected.contains(token.as_str()));
}

struct RepairApplication {
    returned_token_ids: Vec<String>,
    applied_token_ids: Vec<String>,
    errors: Vec<String>,
}

#[allow(clippy::too_many_arguments)]
fn apply_repair_books(
    requested: &[String],
    books: Vec<BookSnapshot>,
    writer: &mut JournalWriter,
    ready_tokens: &mut BTreeSet<String>,
    append_errors: &AtomicU64,
    shard_id: u32,
    generation: u64,
    received_at_ms: TimestampMs,
) -> RepairApplication {
    let requested_set: HashSet<&str> = requested.iter().map(String::as_str).collect();
    // `ready_tokens` is a status signal, not a repair queue. A periodic
    // resync requests every subscribed token, and the public `/books`
    // endpoint legitimately omits illiquid or recently closed books. Clearing
    // every requested token before reading the response made thousands of
    // valid websocket books look unready forever. Only tokens that are
    // already unready actually need this repair; a token whose WS book is
    // present must keep that state when the REST response omits it.
    let repair_needed: HashSet<&str> = requested
        .iter()
        .filter(|token| !ready_tokens.contains(*token))
        .map(String::as_str)
        .collect();

    let mut returned_token_ids = Vec::new();
    let mut returned = HashSet::new();
    let mut applied_token_ids = Vec::new();
    let mut errors = Vec::new();
    for book in books {
        if !returned.insert(book.token_id.clone()) {
            errors.push(format!(
                "duplicate book for token {} in /books response",
                book.token_id
            ));
            continue;
        }
        let token_id = book.token_id.clone();
        returned_token_ids.push(token_id.clone());
        if !requested_set.contains(token_id.as_str()) {
            continue;
        }
        match append_repair_snapshot_locked(
            writer,
            ready_tokens,
            append_errors,
            shard_id,
            generation,
            received_at_ms,
            book,
        ) {
            Ok(()) => applied_token_ids.push(token_id),
            Err(error) => {
                // A returned snapshot that could not be made durable must not
                // leave the token advertised as ready. This is distinct from
                // an omitted row: an omission preserves an existing WS book,
                // while a failed replacement leaves the status uncertain.
                ready_tokens.remove(&token_id);
                errors.push(format!("{token_id} append: {error}"));
            }
        }
    }

    let missing = requested
        .iter()
        .filter(|token| {
            repair_needed.contains(token.as_str()) && !returned.contains(token.as_str())
        })
        .cloned()
        .collect::<Vec<_>>();
    if !missing.is_empty() {
        errors.push(format!("missing requested books: {}", missing.join(", ")));
    }

    RepairApplication {
        returned_token_ids,
        applied_token_ids,
        errors,
    }
}

/// Compatibility wrapper for callers that still hold the historical
/// single-string error sink. The collector itself stores structured history;
/// this wrapper joins it only at the public boundary and writes the result
/// back to the caller's `Option<String>`.
#[allow(clippy::too_many_arguments)]
pub async fn repair_tokens(
    client: &PublicClient,
    writer: &Arc<Mutex<JournalWriter>>,
    event_count: &Arc<AtomicU64>,
    ready_tokens: &Arc<RwLock<BTreeSet<String>>>,
    last_error: &Arc<Mutex<Option<String>>>,
    append_errors: &Arc<AtomicU64>,
    shard_id: u32,
    generation: u64,
    tokens: &[String],
    trigger: &str,
) {
    let history = Arc::new(Mutex::new(VecDeque::new()));
    if let Some(previous) = last_error.lock().await.clone() {
        if !previous.is_empty() {
            history.lock().await.push_back(previous);
        }
    }
    repair_tokens_with_history(
        client,
        writer,
        event_count,
        ready_tokens,
        &history,
        append_errors,
        shard_id,
        generation,
        tokens,
        trigger,
    )
    .await;
    let report = last_error_snapshot(&history).await;
    // `last_error` is shared with other tasks. Preserve any error published
    // while this compatibility wrapper was repairing instead of overwriting
    // the sink with the pre-repair snapshot.
    let mut sink = last_error.lock().await;
    let concurrent = sink.clone().unwrap_or_default();
    let merged = match (report, concurrent.as_str()) {
        (Some(report), "") => Some(report),
        (Some(report), concurrent) if report.contains(concurrent) => Some(report),
        (Some(report), concurrent) => Some(format!("{report}; {concurrent}")),
        (None, "") => None,
        (None, concurrent) => Some(concurrent.to_string()),
    };
    *sink = merged;
}

#[allow(clippy::too_many_arguments)]
async fn repair_tokens_with_history(
    client: &PublicClient,
    writer: &Arc<Mutex<JournalWriter>>,
    event_count: &Arc<AtomicU64>,
    ready_tokens: &Arc<RwLock<BTreeSet<String>>>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    append_errors: &Arc<AtomicU64>,
    shard_id: u32,
    generation: u64,
    tokens: &[String],
    trigger: &str,
) {
    let token_set: HashSet<&str> = tokens.iter().map(String::as_str).collect();
    // A single transient /books failure should not leave an already-gapped
    // book unresolved for a full 240-second resync cycle. Retry a few times
    // within the same repair pass before recording a failed repair.
    let attempts = 3usize;
    let mut last_failure = None;
    let mut last_returned_token_ids = Vec::new();
    for attempt in 0..attempts {
        match client.fetch_books_with_individual_retry(tokens).await {
            Ok(batch) => {
                let books = batch.books;
                let now = now_ms();
                let application = {
                    let mut writer = writer.lock().await;
                    let mut ready = ready_tokens.write().await;
                    let application = apply_repair_books(
                        tokens,
                        books,
                        &mut writer,
                        &mut ready,
                        append_errors,
                        shard_id,
                        generation,
                        now,
                    );
                    drop(ready);
                    drop(writer);
                    application
                };

                let applied_books = application.applied_token_ids.len() as u64;
                let errors = application.errors;
                let ok = errors.is_empty();
                let error = (!ok).then(|| errors.join("; "));
                let repair = RestRepair {
                    shard: shard_id,
                    token_ids: tokens.to_vec(),
                    received_at_ms: now,
                    trigger: Some(trigger.to_string()),
                    ok,
                    error,
                    returned_token_ids: application.returned_token_ids,
                    applied_token_ids: application.applied_token_ids,
                };
                let append_result = append_checked(
                    writer,
                    append_errors,
                    last_error,
                    &format!("shard {shard_id} REST repair append"),
                    EventPayload::RestRepair(repair),
                    now,
                    now,
                    Some(shard_id),
                    generation,
                )
                .await;
                event_count.fetch_add(applied_books, Ordering::SeqCst);
                match append_result {
                    Ok(_) => {
                        event_count.fetch_add(1, Ordering::SeqCst);
                        if !ok {
                            let message =
                                format!("shard {shard_id} REST repair: {}", errors.join("; "));
                            record_last_error(last_error, message).await;
                        }
                    }
                    Err(error) => {
                        let mut message = errors.join("; ");
                        if !message.is_empty() {
                            message.push_str("; ");
                        }
                        message.push_str(&format!("REST repair append: {error}"));
                        record_last_error(
                            last_error,
                            format!("shard {shard_id} REST repair: {message}"),
                        )
                        .await;
                    }
                }
                return;
            }
            Err(error) => {
                last_returned_token_ids = error
                    .returned_book_token_ids()
                    .map(ToOwned::to_owned)
                    .unwrap_or_default();
                last_failure = Some(error.to_string());
                if attempt + 1 < attempts {
                    let delay = Duration::from_secs(2 + (attempt as u64 * 3));
                    tokio::time::sleep(delay).await;
                }
            }
        }
    }
    let now = now_ms();
    let error = last_failure.unwrap_or_else(|| "REST repair failed".to_string());
    ready_tokens
        .write()
        .await
        .retain(|token| !token_set.contains(token.as_str()));
    let append_result = append_checked(
        writer,
        append_errors,
        last_error,
        &format!("shard {shard_id} REST repair append"),
        EventPayload::RestRepair(RestRepair {
            shard: shard_id,
            token_ids: tokens.to_vec(),
            received_at_ms: now,
            trigger: Some(trigger.to_string()),
            ok: false,
            error: Some(error.clone()),
            returned_token_ids: last_returned_token_ids,
            applied_token_ids: Vec::new(),
        }),
        now,
        now,
        Some(shard_id),
        generation,
    )
    .await;
    let mut final_error = error;
    match append_result {
        Ok(_) => {
            event_count.fetch_add(1, Ordering::SeqCst);
        }
        Err(append_error) => {
            final_error = format!("{final_error}; REST repair append: {append_error}");
        }
    }
    record_last_error(
        last_error,
        format!("shard {shard_id} REST repair: {final_error}"),
    )
    .await;
}

fn mark_settled(settled: &mut BTreeSet<String>, condition_id: &str) -> bool {
    settled.insert(condition_id.to_string())
}

fn queue_resolution_candidate(
    pending: &mut BTreeMap<String, MarketMetadata>,
    settled: &BTreeSet<String>,
    market: &MarketMetadata,
) {
    if !settled.contains(&market.condition_id) {
        pending.insert(market.condition_id.clone(), market.clone());
    }
}

fn select_resolution_batch(
    pending: &BTreeMap<String, MarketMetadata>,
    settled: &BTreeSet<String>,
    after: Option<&str>,
    limit: usize,
) -> Vec<(String, MarketMetadata)> {
    let mut keys = pending
        .keys()
        .filter(|condition_id| !settled.contains(*condition_id))
        .collect::<Vec<_>>();
    if keys.is_empty() {
        return Vec::new();
    }
    let start = after
        .and_then(|cursor| {
            keys.iter()
                .position(|condition_id| condition_id.as_str() > cursor)
        })
        .unwrap_or(0);
    keys.rotate_left(start);
    keys.truncate(limit.max(1));
    keys.into_iter()
        .map(|condition_id| (condition_id.clone(), pending[condition_id].clone()))
        .collect()
}

#[allow(clippy::too_many_arguments)]
async fn resolution_loop(
    client: PublicClient,
    writer: Arc<Mutex<JournalWriter>>,
    pending_resolutions: Arc<Mutex<BTreeMap<String, MarketMetadata>>>,
    settled_conditions: Arc<Mutex<BTreeSet<String>>>,
    stop: Arc<AtomicBool>,
    event_count: Arc<AtomicU64>,
    append_errors: Arc<AtomicU64>,
    last_error: Arc<Mutex<LastErrorHistory>>,
    condition_lifecycle: Arc<Mutex<ConditionLifecycleRegistry>>,
    retirement_tx: tokio::sync::mpsc::UnboundedSender<ConditionRetirement>,
    interval: Duration,
) {
    // Rotate through the pending set. Gamma can keep a closed condition
    // unresolved (or return an ambiguous 0.5/0.5 row) for a long time; always
    // taking the first 20 condition IDs would starve every lexicographically
    // later resolution candidate.
    let mut resolution_cursor: Option<String> = None;
    while !stop.load(Ordering::SeqCst) {
        let batch = {
            // Keep lock order settled -> pending everywhere. Already-settled
            // conditions must not refill the front of the resolution queue:
            // catalog reconciliation reports the same absent markets on every
            // poll, and a repeated settlement record is not new evidence.
            let settled = settled_conditions.lock().await;
            let pending = pending_resolutions.lock().await;
            select_resolution_batch(&pending, &settled, resolution_cursor.as_deref(), 20)
        };
        if batch.is_empty() {
            tokio::time::sleep(interval.min(Duration::from_secs(5))).await;
            continue;
        }
        if let Some((condition_id, _)) = batch.last() {
            resolution_cursor = Some(condition_id.clone());
        }
        let condition_ids = batch
            .iter()
            .map(|(condition_id, _)| condition_id.clone())
            .collect::<Vec<_>>();
        match client.fetch_gamma_resolutions(&condition_ids).await {
            Ok(page) => {
                if page.invalid_rows > 0 {
                    record_last_error(
                        &last_error,
                        format!(
                            "resolution poll: {} malformed Gamma rows",
                            page.invalid_rows
                        ),
                    )
                    .await;
                }
                let by_condition = page
                    .rows
                    .iter()
                    .map(|row| (row.condition_id.as_str(), row))
                    .collect::<BTreeMap<&str, &GammaMarketResolution>>();
                for (condition_id, market) in &batch {
                    let Some(resolution) = by_condition.get(condition_id.as_str()).copied() else {
                        continue;
                    };
                    if !resolution_matches_market(resolution, market) {
                        record_last_error(
                            &last_error,
                            format!("resolution poll: outcome tokens changed for {condition_id}"),
                        )
                        .await;
                        continue;
                    }
                    let observed = now_ms();
                    if resolution.closed && resolution.closed_time_ms.is_some() {
                        let Some(exchange_ts_ms) = resolution
                            .closed_time_ms
                            .filter(|closed_time| *closed_time <= observed)
                        else {
                            record_last_error(
                                &last_error,
                                format!(
                                    "resolution poll: future closedTime for {condition_id}; refusing lifecycle evidence"
                                ),
                            )
                            .await;
                            continue;
                        };
                        let close_is_newer = close_lifecycle_is_newer(
                            &*condition_lifecycle.lock().await,
                            condition_id,
                            exchange_ts_ms,
                        );
                        if close_is_newer {
                            let lifecycle_event = LifecycleEvent {
                                condition_id: condition_id.clone(),
                                state: LifecycleState::Closed,
                                exchange_ts_ms,
                                source: "gamma_closedTime".to_string(),
                            };
                            let append_result = append_condition_lifecycle(
                                &writer,
                                &append_errors,
                                &last_error,
                                &condition_lifecycle,
                                "resolution lifecycle append",
                                lifecycle_event,
                                observed,
                                None,
                                1,
                            )
                            .await;
                            if let Ok(Some(lifecycle_sequence)) = append_result {
                                event_count.fetch_add(1, Ordering::SeqCst);
                                // The lifecycle record is durable before the
                                // live subscription is retired. A replay can
                                // therefore close every leg even if the
                                // process stops during the shard handoff.
                                let retirement = ConditionRetirement {
                                    condition_id: condition_id.clone(),
                                    tokens: market
                                        .outcomes
                                        .iter()
                                        .map(|leg| leg.token_id.clone())
                                        .collect(),
                                    lifecycle_sequence,
                                };
                                if retirement_tx.send(retirement).is_err() {
                                    record_last_error(
                                        &last_error,
                                        "resolution retirement channel closed; stopping collection before lifecycle evidence can be lost"
                                            .to_string(),
                                    )
                                    .await;
                                    stop.store(true, Ordering::SeqCst);
                                    break;
                                }
                            } else {
                                continue;
                            }
                        }
                        if resolution.exact_settlement {
                            if settled_conditions.lock().await.contains(condition_id) {
                                continue;
                            }
                            let Some(winning_token_id) = resolution.winning_token_id.clone() else {
                                continue;
                            };
                            let Some(exchange_ts_ms) = resolution
                                .closed_time_ms
                                .filter(|closed_time| *closed_time <= observed)
                            else {
                                record_last_error(
                                    &last_error,
                                    format!(
                                        "resolution poll: future settlement time for {condition_id}; refusing settlement evidence"
                                    ),
                                )
                                .await;
                                continue;
                            };
                            let result = append_checked(
                                &writer,
                                &append_errors,
                                &last_error,
                                "settlement append",
                                EventPayload::Settlement(SettlementEvent {
                                    condition_id: condition_id.clone(),
                                    winning_token_id,
                                    resolved_at_ms: exchange_ts_ms,
                                    source: "gamma_closedTime_uma_resolved".to_string(),
                                }),
                                observed,
                                exchange_ts_ms,
                                None,
                                1,
                            )
                            .await;
                            if result.is_ok() {
                                event_count.fetch_add(1, Ordering::SeqCst);
                                mark_settled(&mut *settled_conditions.lock().await, condition_id);
                                pending_resolutions.lock().await.remove(condition_id);
                            }
                        }
                    }
                }
            }
            Err(error) => {
                record_last_error(&last_error, format!("resolution poll: {error}")).await;
            }
        }
        tokio::time::sleep(interval).await;
    }
}

pub fn resolution_matches_market(
    resolution: &GammaMarketResolution,
    market: &MarketMetadata,
) -> bool {
    let expected = market
        .outcomes
        .iter()
        .map(|leg| leg.token_id.as_str())
        .collect::<BTreeSet<_>>();
    let observed = resolution
        .outcomes
        .iter()
        .map(|outcome| outcome.token_id.as_str())
        .collect::<BTreeSet<_>>();
    if expected != observed || expected.len() != resolution.outcomes.len() {
        return false;
    }
    resolution
        .winning_token_id
        .as_deref()
        .is_none_or(|token_id| expected.contains(token_id))
}

struct RequestPacer {
    next: Mutex<tokio::time::Instant>,
    interval: Duration,
}

impl RequestPacer {
    fn new(interval: Duration) -> Self {
        Self {
            next: Mutex::new(tokio::time::Instant::now()),
            interval,
        }
    }

    async fn wait(&self) {
        let mut next = self.next.lock().await;
        let now = tokio::time::Instant::now();
        let slot = (*next).max(now);
        *next = slot + self.interval;
        drop(next);
        tokio::time::sleep_until(slot).await;
    }
}

#[derive(Clone, Copy)]
struct TradeSweepOptions {
    pause: Duration,
    workers: usize,
    page_limit: u32,
    max_pages: usize,
    overlap: Duration,
    requests_per_second: u64,
}

/// Keep the diagnostic token sample small enough that one pathological page
/// cannot bloat a sweep result or a status message. Eight distinct token IDs
/// are enough to identify the offending feed without turning the sample into
/// a second copy of the page.
const OUT_OF_SCOPE_TOKEN_SAMPLE_LIMIT: usize = 8;

struct TradeSweepResult {
    condition_id: String,
    trades: Vec<PublicTrade>,
    invalid_rows: usize,
    pages: usize,
    max_exchange_ts_ms: Option<TimestampMs>,
    truncated: bool,
    /// True when the shutdown flag aborted this sweep before it reached the
    /// checkpoint boundary. This is deliberately separate from `truncated`:
    /// an operator shutdown loses nothing the API had already delivered, so
    /// conflating it with a page-cap truncation would report a normal stop as
    /// data loss and force a healthy sweep incomplete.
    interrupted: bool,
    /// Trades returned by the API for an in-scope token whose exchange
    /// timestamp was older than this sweep's `since_ms` checkpoint. They are
    /// filtered out by design, but the count must be visible: a late-arriving
    /// trade below the overlap window would otherwise vanish silently.
    dropped_below_since_ms: u64,
    /// Rows suppressed by the write-side deduplicator for this sweep. Filled
    /// in by `trade_loop` after it applies the cross-sweep seen set and the
    /// ambiguous-identity high-water marks.
    dedup_suppressed: u64,
    /// In-scope rows admitted into the dedup pipeline without a canonical
    /// `trade_id`. They are counted in `sweep_condition_trades` because that
    /// is where the raw page rows are still available.
    ambiguous_identity_rows: u64,
    /// Rows returned by this condition's page loop for tokens outside the
    /// condition scope. Counted before the `oldest_ts` update so pagination is
    /// unchanged.
    out_of_scope_rows: u64,
    /// Up to `OUT_OF_SCOPE_TOKEN_SAMPLE_LIMIT` distinct out-of-scope token IDs
    /// for operator diagnostics.
    out_of_scope_token_ids: Vec<String>,
}

#[allow(clippy::too_many_arguments)]
async fn trade_loop(
    client: PublicClient,
    writer: Arc<Mutex<JournalWriter>>,
    latest_markets: Arc<RwLock<BTreeMap<String, MarketMetadata>>>,
    stop: Arc<AtomicBool>,
    event_count: Arc<AtomicU64>,
    append_errors: Arc<AtomicU64>,
    last_error: Arc<Mutex<LastErrorHistory>>,
    options: TradeSweepOptions,
    session_started_at_ms: TimestampMs,
) {
    let session_start_ms = session_started_at_ms;
    let overlap_ms = options.overlap.as_millis().min(i64::MAX as u128) as i64;
    let interval_ms = (1_000u64 / options.requests_per_second.max(1)).max(1);
    let pacer = Arc::new(RequestPacer::new(Duration::from_millis(interval_ms)));
    let workers = options.workers.max(1);
    let max_pages = options.max_pages.max(1);
    let mut seen: HashSet<String> = HashSet::new();
    let mut seen_order: VecDeque<(TimestampMs, String)> = VecDeque::new();
    let mut last_seen: BTreeMap<String, TimestampMs> = BTreeMap::new();
    // Per-payload high-water mark for rows that have no canonical `trade_id`.
    // The value is `(latest_exchange_ts_ms, occurrence_count_seen)`. A sweep
    // that re-observes a payload with N identical rows emits only ordinals
    // >= the previous high-water mark, so overlap does not double count while
    // a genuinely new occurrence appended to the window still gets emitted.
    let mut ambiguous_high_water: BTreeMap<String, (TimestampMs, u64)> = BTreeMap::new();

    while !stop.load(Ordering::SeqCst) {
        let markets = {
            let latest = latest_markets.read().await;
            latest
                .values()
                .filter(|market| market.active && !market.closed)
                .map(|market| {
                    (
                        market.condition_id.clone(),
                        market
                            .outcomes
                            .iter()
                            .map(|leg| leg.token_id.clone())
                            .collect::<BTreeSet<_>>(),
                    )
                })
                .collect::<Vec<_>>()
        };
        if markets.is_empty() {
            tokio::time::sleep(options.pause).await;
            continue;
        }

        let jobs = markets
            .into_iter()
            .map(|(condition_id, tokens)| {
                let since_ms = last_seen
                    .get(&condition_id)
                    .copied()
                    .unwrap_or(session_start_ms)
                    .saturating_sub(overlap_ms);
                (condition_id, tokens, since_ms)
            })
            .collect::<Vec<_>>();
        let pass_started_at_ms = now_ms();
        let mut pass_succeeded = 0usize;
        let mut pass_failed = 0usize;
        let mut pass_pages = 0u64;
        let mut pass_trades_written = 0u64;
        let mut pass_invalid_rows = 0u64;
        let mut pass_truncated = 0usize;
        let mut pass_interrupted = 0usize;
        let mut pass_dropped_below_since_ms = 0u64;
        let mut pass_dedup_suppressed = 0u64;
        let mut pass_ambiguous_identity_rows = 0u64;
        let mut pass_out_of_scope_rows = 0u64;
        let mut pass_out_of_scope_token_ids: BTreeSet<String> = BTreeSet::new();
        let chunk_size = (workers * 4).max(1);
        for chunk in jobs.chunks(chunk_size) {
            if stop.load(Ordering::SeqCst) {
                break;
            }
            let tile = chunk.to_vec();
            let futures = tile.into_iter().map(|(condition_id, tokens, since_ms)| {
                let client = client.clone();
                let pacer = Arc::clone(&pacer);
                let stop = Arc::clone(&stop);
                async move {
                    sweep_condition_trades(
                        client,
                        pacer,
                        stop,
                        condition_id,
                        tokens,
                        since_ms,
                        session_start_ms,
                        options.page_limit,
                        max_pages,
                    )
                    .await
                }
            });
            let results = futures_util::stream::iter(futures)
                .buffer_unordered(workers)
                .collect::<Vec<_>>()
                .await;
            for result in results {
                let mut result = match result {
                    Ok(result) => result,
                    Err(error) => {
                        pass_failed += 1;
                        record_last_error(&last_error, format!("trade sweep: {error}")).await;
                        continue;
                    }
                };
                pass_succeeded += 1;
                pass_pages += result.pages as u64;
                pass_invalid_rows += result.invalid_rows as u64;
                pass_truncated += usize::from(result.truncated);
                pass_interrupted += usize::from(result.interrupted);
                pass_dropped_below_since_ms =
                    pass_dropped_below_since_ms.saturating_add(result.dropped_below_since_ms);
                pass_ambiguous_identity_rows =
                    pass_ambiguous_identity_rows.saturating_add(result.ambiguous_identity_rows);
                pass_out_of_scope_rows =
                    pass_out_of_scope_rows.saturating_add(result.out_of_scope_rows);
                for token_id in &result.out_of_scope_token_ids {
                    if pass_out_of_scope_token_ids.len() < OUT_OF_SCOPE_TOKEN_SAMPLE_LIMIT
                        && !pass_out_of_scope_token_ids.contains(token_id)
                    {
                        pass_out_of_scope_token_ids.insert(token_id.clone());
                    }
                }
                if result.invalid_rows > 0 {
                    record_last_error(
                        &last_error,
                        format!(
                            "trade sweep {}: {} malformed rows",
                            result.condition_id, result.invalid_rows
                        ),
                    )
                    .await;
                }
                let mut sweep_occurrences: BTreeMap<String, u64> = BTreeMap::new();
                let trades = std::mem::take(&mut result.trades);
                for trade in trades {
                    let has_canonical_id = trade.trade_id.is_some();
                    let (identity_key, suppressed_by_high_water) = if has_canonical_id {
                        (trade_identity_key(&trade), false)
                    } else {
                        let payload_key = trade_payload_key(&trade);
                        let occurrence = sweep_occurrences.entry(payload_key.clone()).or_insert(0);
                        let occurrence_index = *occurrence;
                        *occurrence = occurrence.saturating_add(1);
                        let high_water = ambiguous_high_water
                            .entry(payload_key)
                            .or_insert((trade.exchange_ts_ms, 0));
                        high_water.0 = high_water.0.max(trade.exchange_ts_ms);
                        if occurrence_index < high_water.1 {
                            (String::new(), true)
                        } else {
                            high_water.1 = occurrence_index.saturating_add(1);
                            (trade_occurrence_key(&trade, occurrence_index), false)
                        }
                    };
                    if suppressed_by_high_water {
                        result.dedup_suppressed = result.dedup_suppressed.saturating_add(1);
                        continue;
                    }
                    match append_trade_once(
                        &writer,
                        &append_errors,
                        &last_error,
                        &mut seen,
                        &mut seen_order,
                        &event_count,
                        trade,
                        identity_key,
                        has_canonical_id,
                    )
                    .await
                    {
                        Ok(true) => pass_trades_written += 1,
                        Ok(false) => {
                            result.dedup_suppressed = result.dedup_suppressed.saturating_add(1);
                        }
                        Err(_) => {
                            stop.store(true, Ordering::SeqCst);
                            break;
                        }
                    }
                }
                pass_dedup_suppressed =
                    pass_dedup_suppressed.saturating_add(result.dedup_suppressed);
                if !result.truncated {
                    if let Some(max_exchange_ts_ms) = result.max_exchange_ts_ms {
                        last_seen
                            .entry(result.condition_id)
                            .and_modify(|current| *current = (*current).max(max_exchange_ts_ms))
                            .or_insert(max_exchange_ts_ms);
                    }
                }
            }
        }

        let pass_ended_at_ms = now_ms();
        let sweep_event = TradeSweepEvent {
            started_at_ms: pass_started_at_ms,
            ended_at_ms: pass_ended_at_ms,
            conditions: jobs.len(),
            succeeded: pass_succeeded,
            failed: pass_failed,
            pages: pass_pages,
            trades_written: pass_trades_written,
            invalid_rows: pass_invalid_rows,
            complete: !stop.load(Ordering::SeqCst)
                && pass_failed == 0
                && pass_invalid_rows == 0
                && pass_truncated == 0,
            truncated: pass_truncated > 0,
            interrupted: pass_interrupted > 0,
            dropped_below_since_ms: pass_dropped_below_since_ms,
            dedup_suppressed: pass_dedup_suppressed,
            ambiguous_identity_rows: pass_ambiguous_identity_rows,
            out_of_scope_rows: pass_out_of_scope_rows,
        };
        // Every condition of this pass contributes at most one note to
        // `last_error`, appended rather than overwritten, so a later note can
        // never erase an earlier one. A pass can legitimately produce both a
        // page-cap truncation and a below-since drop, and losing either one
        // would hide a real data-loss signal.
        let mut pass_notes: Vec<String> = Vec::new();
        if pass_truncated > 0 {
            pass_notes.push(format!(
                "trade sweep: {pass_truncated} condition(s) hit the per-sweep page cap"
            ));
        }
        if pass_interrupted > 0 {
            pass_notes.push(format!(
                "trade sweep: {pass_interrupted} condition(s) were interrupted by shutdown before reaching the checkpoint boundary"
            ));
        }
        if pass_out_of_scope_rows > 0 {
            tracing::warn!(
                rows = pass_out_of_scope_rows,
                distinct_tokens = pass_out_of_scope_token_ids.len(),
                "trade sweep skipped rows for tokens outside the condition scope"
            );
            let sample = pass_out_of_scope_token_ids
                .iter()
                .cloned()
                .collect::<Vec<_>>()
                .join(",");
            pass_notes.push(format!(
                "trade sweep: {pass_out_of_scope_rows} row(s) were for tokens outside the sweep scope (sample: {sample})"
            ));
        }
        if pass_dropped_below_since_ms > 0 {
            tracing::warn!(
                dropped = pass_dropped_below_since_ms,
                "trade sweep excluded rows below the since_ms checkpoint"
            );
            // The durable journal record carries `dropped_below_since_ms` too.
            // Surfacing it here keeps the operator status channel honest even
            // when the journal is unavailable. `complete` keeps its original
            // meaning: a nonzero count can also be normal boundary-page
            // pagination, so forcing every such sweep incomplete would erase
            // that signal.
            pass_notes.push(format!(
                "trade sweep: {pass_dropped_below_since_ms} trade(s) arrived below the since_ms checkpoint and were excluded from this pass"
            ));
        }
        for note in pass_notes {
            record_last_error(&last_error, note).await;
        }
        let append_result = append_checked(
            &writer,
            &append_errors,
            &last_error,
            "trade sweep journal append",
            EventPayload::TradeSweep(sweep_event),
            pass_ended_at_ms,
            pass_ended_at_ms,
            None,
            0,
        )
        .await;
        if append_result.is_err() {
            stop.store(true, Ordering::SeqCst);
        } else {
            event_count.fetch_add(1, Ordering::SeqCst);
        }
        let cutoff = now_ms() - 24 * 60 * 60 * 1_000;
        while seen_order
            .front()
            .is_some_and(|(timestamp, _)| *timestamp < cutoff)
        {
            if let Some((_, old_key)) = seen_order.pop_front() {
                seen.remove(&old_key);
            }
        }
        while seen_order.len() > 1_000_000 {
            if let Some((_, old_key)) = seen_order.pop_front() {
                seen.remove(&old_key);
            }
        }
        // Bound the ambiguous-identity state with the same 24-hour horizon as
        // the canonical seen set. Payload keys are only useful across
        // overlapping repair windows, which are far shorter than a day.
        ambiguous_high_water.retain(|_, (last_ts, _)| *last_ts >= cutoff);
        if !stop.load(Ordering::SeqCst) {
            tokio::time::sleep(options.pause).await;
        }
    }
}

#[allow(clippy::too_many_arguments)]
async fn sweep_condition_trades(
    client: PublicClient,
    pacer: Arc<RequestPacer>,
    stop: Arc<AtomicBool>,
    condition_id: String,
    tokens: BTreeSet<String>,
    since_ms: TimestampMs,
    session_start_ms: TimestampMs,
    page_limit: u32,
    max_pages: usize,
) -> Result<TradeSweepResult, String> {
    let mut cursor: Option<String> = None;
    let mut trades = Vec::new();
    let mut invalid_rows = 0usize;
    let mut pages = 0usize;
    let mut max_exchange_ts_ms = None;
    let mut dropped_below_since_ms = 0u64;
    let mut ambiguous_identity_rows = 0u64;
    let mut out_of_scope_rows = 0u64;
    let mut out_of_scope_token_ids: Vec<String> = Vec::new();
    let mut reached_boundary = false;
    let mut interrupted = false;
    // Never treat an in-window late arrival as a pre-window row. The
    // checkpoint-derived `since_ms` may be later than the session start; scan
    // back to the session boundary so a delayed Data API row with an earlier
    // exchange timestamp is still journaled and deduplicated by identity.
    let floor_ms = since_ms.min(session_start_ms);
    for _page in 0..max_pages.max(1) {
        if stop.load(Ordering::SeqCst) {
            interrupted = true;
            break;
        }
        pacer.wait().await;
        let page = client
            .fetch_trade_page(&condition_id, cursor.as_deref(), page_limit)
            .await
            .map_err(|error| format!("{condition_id}: {error}"))?;
        pages += 1;
        invalid_rows += page.invalid_rows;
        let mut oldest_ts = None;
        for trade in page.rows {
            if !tokens.contains(&trade.token_id) {
                out_of_scope_rows = out_of_scope_rows.saturating_add(1);
                if out_of_scope_token_ids.len() < OUT_OF_SCOPE_TOKEN_SAMPLE_LIMIT
                    && !out_of_scope_token_ids
                        .iter()
                        .any(|token_id| token_id == &trade.token_id)
                {
                    out_of_scope_token_ids.push(trade.token_id.clone());
                }
                // Deliberately do not feed out-of-scope rows into `oldest_ts`:
                // pagination has always been driven by in-scope rows only.
                continue;
            }
            oldest_ts = Some(
                oldest_ts.map_or(trade.exchange_ts_ms, |current: TimestampMs| {
                    current.min(trade.exchange_ts_ms)
                }),
            );
            max_exchange_ts_ms = Some(
                max_exchange_ts_ms.map_or(trade.exchange_ts_ms, |current: TimestampMs| {
                    current.max(trade.exchange_ts_ms)
                }),
            );
            if trade.exchange_ts_ms >= floor_ms {
                if trade.trade_id.is_none() {
                    ambiguous_identity_rows = ambiguous_identity_rows.saturating_add(1);
                }
                trades.push(trade);
            } else {
                dropped_below_since_ms = dropped_below_since_ms.saturating_add(1);
            }
        }
        if !page.has_more || oldest_ts.is_some_and(|oldest| oldest < floor_ms) {
            reached_boundary = true;
            break;
        }
        cursor = page.next_cursor;
        if cursor.is_none() {
            reached_boundary = true;
            break;
        }
    }
    Ok(TradeSweepResult {
        condition_id,
        trades,
        invalid_rows,
        pages,
        max_exchange_ts_ms,
        truncated: !reached_boundary && !interrupted,
        interrupted,
        dropped_below_since_ms,
        dedup_suppressed: 0,
        ambiguous_identity_rows,
        out_of_scope_rows,
        out_of_scope_token_ids,
    })
}

#[allow(clippy::too_many_arguments)]
async fn append_trade_once(
    writer: &Arc<Mutex<JournalWriter>>,
    append_errors: &Arc<AtomicU64>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    seen: &mut HashSet<String>,
    seen_order: &mut VecDeque<(TimestampMs, String)>,
    event_count: &Arc<AtomicU64>,
    trade: PublicTrade,
    identity_key: String,
    remember_in_seen: bool,
) -> Result<bool, JournalError> {
    if remember_in_seen && seen.contains(&identity_key) {
        return Ok(false);
    }
    let exchange_ts_ms = trade.exchange_ts_ms;
    append_checked(
        writer,
        append_errors,
        last_error,
        &format!("trade journal append for {}", trade.token_id),
        EventPayload::PublicTrade(trade),
        now_ms(),
        exchange_ts_ms,
        None,
        0,
    )
    .await?;
    if remember_in_seen {
        seen.insert(identity_key.clone());
        seen_order.push_back((exchange_ts_ms, identity_key));
    }
    event_count.fetch_add(1, Ordering::SeqCst);
    Ok(true)
}

fn fill_missing_metadata_from_known(
    market: &mut MarketMetadata,
    known: &BTreeMap<String, MarketMetadata>,
) {
    let Some(previous) = known.get(&market.condition_id) else {
        return;
    };
    if market.tick_size.is_none() {
        market.tick_size = previous.tick_size;
    }
    if market.min_order_size.is_none() {
        market.min_order_size = previous.min_order_size;
    }
}

async fn enrich_missing_catalog_metadata(
    client: &PublicClient,
    markets: &mut [MarketMetadata],
    known: &BTreeMap<String, MarketMetadata>,
) {
    for market in markets {
        fill_missing_metadata_from_known(market, known);
        if market.tick_size.is_some() && market.min_order_size.is_some() {
            continue;
        }
        match client
            .fetch_clob_market_metadata(&market.condition_id)
            .await
        {
            Ok(metadata) => {
                if metadata.condition_id != market.condition_id {
                    tracing::warn!(
                        expected = %market.condition_id,
                        got = %metadata.condition_id,
                        "CLOB metadata response condition id does not match the requested market"
                    );
                    continue;
                }
                if market.tick_size.is_none() {
                    market.tick_size = metadata.minimum_tick_size;
                }
                if market.min_order_size.is_none() {
                    market.min_order_size = metadata.minimum_order_size;
                }
            }
            Err(error) => {
                tracing::warn!(
                    condition = %market.condition_id,
                    error = %error,
                    "could not enrich missing tick/min-size metadata"
                );
            }
        }
    }
}

/// Active legs that belong in the live subscription set but are absent from
/// it. Historical membership is deliberately not used as a delta source: a
/// retired leg stays in append-only membership forever, while an exact
/// settlement must never be revived just because an old catalog page still
/// marks the condition active.
fn active_catalog_resubscribe_tokens(
    markets: &[MarketMetadata],
    registry: &SubscriptionRegistry,
    settled: &BTreeSet<String>,
    lifecycle: &ConditionLifecycleRegistry,
) -> Vec<String> {
    let mut tokens = BTreeSet::new();
    for market in markets {
        if !market.active || market.closed {
            continue;
        }
        if settled
            .iter()
            .any(|condition| condition.eq_ignore_ascii_case(&market.condition_id))
        {
            continue;
        }
        // A catalogs row can lag an exact close. Do not revive a terminal
        // condition just because its old row still says active; a future
        // close-to-active observation records a new Active lifecycle first.
        if lifecycle
            .get(&market.condition_id.to_ascii_lowercase())
            .is_some_and(|state| state.terminal)
        {
            continue;
        }
        for leg in &market.outcomes {
            if !registry.subscribed().contains(&leg.token_id) {
                tokens.insert(leg.token_id.clone());
            }
        }
    }
    tokens.into_iter().collect()
}

#[derive(Debug, Clone, Default)]
struct CatalogReconciliation {
    absent_markets: Vec<(String, MarketMetadata)>,
    closed_present_markets: Vec<MarketMetadata>,
    /// A condition that was previously observed inactive/closed and is now
    /// active again. This is an observation-time `Active` lifecycle event, not
    /// an inference from catalog absence.
    reactivated_markets: Vec<MarketMetadata>,
    metadata_changes: Vec<MarketMetadata>,
}

fn queue_catalog_resolution_candidates(
    pending: &mut BTreeMap<String, MarketMetadata>,
    settled: &BTreeSet<String>,
    reconciliation: &CatalogReconciliation,
    page_markets: &[MarketMetadata],
) {
    for (_, market) in &reconciliation.absent_markets {
        queue_resolution_candidate(pending, settled, market);
    }
    // A closed market can remain inside an otherwise open event/catalog page.
    // Presence is not resolution evidence.
    for market in &reconciliation.closed_present_markets {
        queue_resolution_candidate(pending, settled, market);
    }
    for market in page_markets {
        if !market.closed {
            pending.remove(&market.condition_id);
        }
    }
}

fn reconcile_catalog(
    latest: &BTreeMap<String, MarketMetadata>,
    page: &[MarketMetadata],
) -> CatalogReconciliation {
    let mut reconciliation = CatalogReconciliation::default();
    let current_conditions: BTreeSet<String> = page
        .iter()
        .map(|market| market.condition_id.clone())
        .collect();
    let absent = latest
        .keys()
        .filter(|condition| !current_conditions.contains(*condition))
        .cloned()
        .collect::<Vec<_>>();
    for condition in absent {
        if let Some(market) = latest.get(&condition) {
            reconciliation
                .absent_markets
                .push((condition, market.clone()));
        }
    }
    for market in page {
        if market.closed {
            reconciliation.closed_present_markets.push(market.clone());
        }
        let changed = latest.get(&market.condition_id).is_some_and(|previous| {
            previous.tick_size != market.tick_size
                || previous.min_order_size != market.min_order_size
                || previous.fee_schedule != market.fee_schedule
                || previous.active != market.active
                || previous.closed != market.closed
                || previous.accepting_orders != market.accepting_orders
                || previous.outcomes != market.outcomes
        });
        if changed {
            if latest.get(&market.condition_id).is_some_and(|previous| {
                (!previous.active || previous.closed) && market.active && !market.closed
            }) {
                reconciliation.reactivated_markets.push(market.clone());
            }
            reconciliation.metadata_changes.push(market.clone());
        }
    }
    reconciliation
}

/// Result of committing one catalog poll to append-only membership.
///
/// `Failed` is distinct from `Unchanged`: a failed journal append must stop
/// the caller from applying that page to `latest_markets`, because the trade
/// sweeper reads that map and would otherwise collect trades for conditions
/// that were never admitted.
#[derive(Debug, Clone, PartialEq, Eq)]
enum CatalogMembershipCommit {
    Unchanged,
    Admitted {
        /// All tokens in this append-only membership epoch, including a leg
        /// that is already subscribed or was retired earlier.
        membership_tokens: BTreeSet<String>,
        /// Tokens absent from the live subscription set that need a shard.
        new_tokens: BTreeSet<String>,
    },
    Failed,
}

#[allow(clippy::too_many_arguments)]
async fn commit_catalog_membership(
    writer: &Arc<Mutex<JournalWriter>>,
    append_errors: &Arc<AtomicU64>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    event_count: &Arc<AtomicU64>,
    membership: &mut MembershipJournal,
    before: MembershipJournal,
    observed: TimestampMs,
    source_sha256: Option<String>,
    markets: Vec<MarketMetadata>,
    active: &BTreeSet<String>,
) -> CatalogMembershipCommit {
    let epoch = match membership.append(
        observed,
        source_sha256.as_deref().map(|_| observed),
        source_sha256,
        MembershipReason::CatalogNew,
        markets,
    ) {
        Ok(Some(epoch)) => epoch,
        Ok(None) => return CatalogMembershipCommit::Unchanged,
        Err(error) => {
            *membership = before;
            record_last_error(last_error, error.to_string()).await;
            return CatalogMembershipCommit::Failed;
        }
    };
    let membership_appended = append_checked(
        writer,
        append_errors,
        last_error,
        "catalog membership append",
        EventPayload::Membership(epoch.clone()),
        observed,
        observed,
        None,
        1,
    )
    .await
    .is_ok();
    if !membership_appended {
        *membership = before;
        return CatalogMembershipCommit::Failed;
    }
    event_count.fetch_add(1, Ordering::SeqCst);
    let mut membership_tokens = BTreeSet::new();
    for market in &epoch.markets {
        for leg in &market.outcomes {
            membership_tokens.insert(leg.token_id.clone());
        }
    }
    // A token already covered by a live shard must not spawn a duplicate
    // shard; BTreeSet also collapses a leg repeated across two markets in one
    // epoch.
    let mut new_tokens = BTreeSet::new();
    for market in &epoch.markets {
        for leg in &market.outcomes {
            if !active.contains(&leg.token_id) {
                new_tokens.insert(leg.token_id.clone());
            }
        }
    }
    CatalogMembershipCommit::Admitted {
        membership_tokens,
        new_tokens,
    }
}

#[allow(clippy::too_many_arguments)]
async fn commit_catalog_reconciliation(
    writer: &Arc<Mutex<JournalWriter>>,
    append_errors: &Arc<AtomicU64>,
    last_error: &Arc<Mutex<LastErrorHistory>>,
    settled_conditions: &Arc<Mutex<BTreeSet<String>>>,
    condition_lifecycle: &Arc<Mutex<ConditionLifecycleRegistry>>,
    latest_markets: &Arc<RwLock<BTreeMap<String, MarketMetadata>>>,
    page: &[MarketMetadata],
    reconciliation: &CatalogReconciliation,
    received_at_ms: TimestampMs,
    event_count: &Arc<AtomicU64>,
) {
    let mut failed_metadata = BTreeSet::new();
    for market in &reconciliation.metadata_changes {
        let append_result = append_checked(
            writer,
            append_errors,
            last_error,
            &format!("catalog metadata append for {}", market.condition_id),
            EventPayload::MarketMetadata(market.clone()),
            received_at_ms,
            received_at_ms,
            None,
            1,
        )
        .await;
        match append_result {
            Ok(_) => {
                event_count.fetch_add(1, Ordering::SeqCst);
            }
            Err(_) => {
                failed_metadata.insert(market.condition_id.clone());
            }
        }
    }

    let settled = settled_conditions.lock().await;
    for market in &reconciliation.reactivated_markets {
        if failed_metadata.contains(&market.condition_id) {
            continue;
        }
        if settled
            .iter()
            .any(|condition| condition.eq_ignore_ascii_case(&market.condition_id))
        {
            // Exact settlement is terminal even if a stale catalog page says
            // the market became active again.
            continue;
        }
        let append_result = append_condition_lifecycle(
            writer,
            append_errors,
            last_error,
            condition_lifecycle,
            &format!(
                "catalog reactivation lifecycle append for {}",
                market.condition_id
            ),
            crate::model::LifecycleEvent {
                condition_id: market.condition_id.clone(),
                state: crate::model::LifecycleState::Active,
                exchange_ts_ms: received_at_ms,
                source: "gamma_active_observation".to_string(),
            },
            received_at_ms,
            None,
            1,
        )
        .await;
        match append_result {
            Ok(Some(_)) => {
                event_count.fetch_add(1, Ordering::SeqCst);
            }
            Ok(None) | Err(_) => {
                failed_metadata.insert(market.condition_id.clone());
            }
        }
    }

    let mut latest = latest_markets.write().await;
    for market in page {
        if failed_metadata.contains(&market.condition_id) {
            continue;
        }
        latest.insert(market.condition_id.clone(), market.clone());
    }
}

/// A catalog page is only a complete observation after its membership
/// admission has succeeded. This helper keeps that invariant testable and
/// prevents a failed admission from ever being journaled as `complete=true`.
fn catalog_poll_event_after_membership(
    commit: &CatalogMembershipCommit,
    page: &crate::catalog::CatalogPage,
    observed_at_ms: TimestampMs,
    truncated: bool,
) -> CatalogPollEvent {
    if *commit == CatalogMembershipCommit::Failed {
        return failed_catalog_poll_event(
            observed_at_ms,
            "catalog membership admission failed; page not admitted".to_string(),
        );
    }
    catalog_poll_event(page, observed_at_ms, truncated)
}

fn catalog_poll_event(
    page: &crate::catalog::CatalogPage,
    observed_at_ms: TimestampMs,
    truncated: bool,
) -> CatalogPollEvent {
    let conflicting_conditions = page.conflicting_conditions.len();
    CatalogPollEvent {
        observed_at_ms,
        source_sha256: page.source_sha256.clone(),
        admitted_markets: page.markets.len(),
        admitted_legs: page
            .markets
            .iter()
            .map(|market| market.outcomes.len())
            .sum(),
        conflicting_conditions,
        truncated,
        error: None,
        complete: page.pagination_complete()
            && !truncated
            && conflicting_conditions == 0
            && !page.markets.is_empty(),
        pagination: (!page.pagination_complete()).then(|| page.pagination.as_str().to_string()),
    }
}

fn failed_catalog_poll_event(observed_at_ms: TimestampMs, error: String) -> CatalogPollEvent {
    CatalogPollEvent {
        observed_at_ms,
        source_sha256: None,
        admitted_markets: 0,
        admitted_legs: 0,
        conflicting_conditions: 0,
        truncated: false,
        error: Some(error),
        complete: false,
        pagination: None,
    }
}

fn now_ms() -> TimestampMs {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|duration| duration.as_millis() as TimestampMs)
        .unwrap_or(0)
}

fn attach_append_errors(manifest: &mut serde_json::Value, append_errors: u64) {
    manifest
        .as_object_mut()
        .expect("collector manifest is an object")
        .insert(
            "append_errors".to_string(),
            serde_json::json!(append_errors),
        );
}

#[allow(clippy::too_many_arguments)]
fn write_status(
    path: &Path,
    session_id: &str,
    events: u64,
    registered_tokens: usize,
    ready_tokens: usize,
    shard_capacity: &ShardCapacity,
    status: &str,
    last_error: Option<String>,
    append_errors: u64,
    parse_errors: u64,
) -> Result<(), CollectorError> {
    let value = serde_json::json!({
        "schema": "polyweather.collector_status.v1",
        "session_id": session_id,
        "updated_at_ms": now_ms(),
        "events": events,
        "registered_tokens": registered_tokens,
        "membership_tokens": shard_capacity.membership_tokens,
        "subscribed_tokens": shard_capacity.subscribed_tokens,
        "peak_subscribed_tokens": shard_capacity.peak_subscribed_tokens,
        "ready_tokens": ready_tokens,
        "shard_capacity": shard_capacity,
        "append_errors": append_errors,
        "parse_errors": parse_errors,
        "status": status,
        "last_error": last_error,
        "pnl_status": crate::PNL_STATUS,
        "production": crate::PRODUCTION_STATUS
    });
    write_json_atomic(path, &value)
}

fn write_json_atomic(path: &Path, value: &serde_json::Value) -> Result<(), CollectorError> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(|error| CollectorError::Io(error.to_string()))?;
    }
    let tmp = path.with_extension(format!("tmp-{}", std::process::id()));
    let bytes =
        serde_json::to_vec_pretty(value).map_err(|error| CollectorError::Io(error.to_string()))?;
    {
        let mut file =
            std::fs::File::create(&tmp).map_err(|error| CollectorError::Io(error.to_string()))?;
        use std::io::Write;
        file.write_all(&bytes)
            .map_err(|error| CollectorError::Io(error.to_string()))?;
        file.sync_all()
            .map_err(|error| CollectorError::Io(error.to_string()))?;
    }
    std::fs::rename(&tmp, path).map_err(|error| CollectorError::Io(error.to_string()))?;
    crate::journal::sync_parent_dir(path).map_err(|error| CollectorError::Io(error.to_string()))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    // The FIFO failure tests intentionally hold one process-wide guard across
    // async test bodies so their blocking reader/writer handshakes cannot
    // deadlock when the test harness runs them in parallel.
    #![allow(clippy::await_holding_lock)]

    use super::{
        apply_repair_books, catalog_poll_event, end_of_window_drain, event_is_for_shard,
        failed_catalog_poll_event, fill_missing_metadata_from_known, last_error_report,
        mark_settled, queue_catalog_resolution_candidates, queue_resolution_candidate,
        reconcile_catalog, record_last_error, resolution_matches_market, select_resolution_batch,
        shard_loop, shard_loop_with_stop, sweep_condition_trades, trade_loop, ConnectGate,
        RequestPacer, ShardRuntime, TokenActivity, TradeSweepOptions, LAST_ERROR_HISTORY_LIMIT,
        OUT_OF_SCOPE_TOKEN_SAMPLE_LIMIT,
    };
    use crate::clob::ParsedMarketEvent;
    use crate::journal::{EventPayload, JournalWriter};
    use crate::model::{
        BookDelta, BookSnapshot, Heartbeat, LifecycleEvent, LifecycleState, MarketMetadata,
        OutcomeLeg, TradeSweepEvent,
    };
    use crate::public_api::{GammaMarketResolution, GammaResolutionOutcome};
    use rust_decimal::Decimal;
    use std::collections::{BTreeMap, BTreeSet, HashSet};
    use std::sync::atomic::{
        AtomicBool, AtomicU64, AtomicUsize, Ordering, Ordering as AtomicOrdering,
    };
    use std::sync::Arc;
    use std::time::Duration;
    use tokio::sync::{Mutex, Notify, RwLock};

    fn test_abort_handle() -> tokio::task::AbortHandle {
        tokio::spawn(async {}).abort_handle()
    }

    fn test_finished_handle() -> Arc<tokio::sync::Semaphore> {
        let finished = Arc::new(tokio::sync::Semaphore::new(0));
        finished.add_permits(1);
        finished
    }

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn aborted_shard_task_is_not_retired_until_its_future_drops() {
        use super::{wait_for_shard_task_drop, TaskFinishedGuard};
        let finished = Arc::new(tokio::sync::Semaphore::new(0));
        let guard = TaskFinishedGuard(Arc::clone(&finished));
        let task = tokio::spawn(async move {
            let _guard = guard;
            tokio::time::sleep(Duration::from_secs(60)).await;
        });
        let abort = task.abort_handle();
        let retirement = wait_for_shard_task_drop(
            &finished,
            &abort,
            Duration::from_millis(20),
            Duration::from_secs(2),
        )
        .await;
        assert!(retirement.timed_out, "the cooperative drain must time out");
        assert!(
            retirement.dropped,
            "abort must be followed by proof that the task future dropped"
        );
        assert!(task
            .await
            .expect_err("task must be cancelled")
            .is_cancelled());
    }

    #[cfg(unix)]
    use super::append_trade_once;
    #[cfg(unix)]
    use super::trade_identity_key;
    #[cfg(unix)]
    use crate::journal::JournalReader;
    #[cfg(unix)]
    use crate::membership::{MembershipJournal, MembershipReason};
    #[cfg(unix)]
    use crate::model::{PublicTrade, PublicTradeSource, Side};
    #[cfg(unix)]
    use std::collections::VecDeque;

    #[test]
    fn frame_latency_reads_the_live_string_timestamp_shape() {
        // Shape observed on the public feed: a JSON array whose `timestamp`
        // is a string of milliseconds, mixed with a non-market item.
        let frame = r#"[{"event_type":"price_change","asset_id":"t","timestamp":"1000"},
                        {"event_type":"subscriptions","timestamp":"1000"},
                        {"event_type":"book","timestamp":2500}]"#;
        assert_eq!(
            super::frame_max_latency_ms(frame, 5_000),
            Some(4_000),
            "only the price_change item is a latency sample"
        );
        // A fresh connection's initial book dump is stamped with the book's
        // last change, not with a send time; it must never count.
        assert_eq!(
            super::frame_max_latency_ms(r#"[{"event_type":"book","timestamp":1000}]"#, 900_000),
            None
        );
        // Live `price_change` wire shape: a single object, string timestamp.
        let live = r#"{"market":"0xm","price_changes":[{"asset_id":"t","price":"0.5","size":"1","side":"BUY"}],"timestamp":"7000","event_type":"price_change"}"#;
        assert_eq!(super::frame_max_latency_ms(live, 9_000), Some(2_000));
        // Numeric timestamps and frames without a market event are handled
        // the same way as the frame parser.
        assert_eq!(
            super::frame_max_latency_ms(
                r#"[{"event_type":"price_change","timestamp":3000}]"#,
                3_500
            ),
            Some(500)
        );
        assert_eq!(
            super::frame_max_latency_ms(r#"[{"event_type":"pong"}]"#, 9_000),
            None
        );
        assert_eq!(super::frame_max_latency_ms("not json", 9_000), None);
        assert_eq!(
            super::frame_max_latency_ms(r#"[{"event_type":"book","timestamp":"0"}]"#, 9_000),
            None,
            "a non-positive timestamp is not a latency sample"
        );
    }

    #[test]
    fn a_latency_watchdog_reconnects_only_after_sustained_backlog() {
        use super::LatencyWatchdog;
        let mut watchdog = LatencyWatchdog::new(10_000, 30_000);
        // Healthy, low-latency stream: never reconnect.
        for i in 0..200 {
            let t = i * 500;
            assert!(
                !watchdog.observe(t, 400 + (i % 7) * 50),
                "healthy latency must not trigger a reconnect at t={t}"
            );
        }
        // A single spike is not a backlog.
        assert!(!watchdog.observe(100_500, 45_000));
        assert!(!watchdog.observe(101_000, 500));
        // Sustained latency above the threshold: trips once the condition
        // has held for the full dwell window, and not before.
        let mut tripped_at = None;
        for i in 0..200 {
            let t = 200_000 + i * 1_000;
            if watchdog.observe(t, 25_000) {
                tripped_at = Some(t);
                break;
            }
        }
        let tripped_at = tripped_at.expect("sustained backlog must trip the watchdog");
        // Dwell is measured from the first above-threshold observation
        // (200_000), so the trip happens at about 230_000, not immediately.
        assert!(
            tripped_at >= 229_000,
            "watchdog tripped too early at {tripped_at}"
        );
        assert!(
            tripped_at <= 231_000,
            "watchdog tripped too late at {tripped_at}"
        );
    }

    #[test]
    fn a_latency_watchdog_ignores_clock_noise_and_resets_after_recovery() {
        use super::LatencyWatchdog;
        let mut watchdog = LatencyWatchdog::new(10_000, 30_000);
        // Negative or near-zero samples (clock jitter) are not backlog.
        assert!(!watchdog.observe(0, -50));
        assert!(!watchdog.observe(1_000, 0));
        // Sustained backlog that recovers just before the dwell expires
        // must reset instead of tripping later on stale history.
        for i in 0..20 {
            let t = 10_000 + i * 1_000;
            assert!(!watchdog.observe(t, 20_000), "trip before dwell at {t}");
        }
        assert!(!watchdog.observe(31_000, 300), "recovery sample");
        // Still above threshold later, but the earlier episode was cleared.
        for i in 0..20 {
            let t = 100_000 + i * 1_000;
            assert!(!watchdog.observe(t, 20_000), "stale episode tripped at {t}");
        }
        assert!(
            watchdog.observe(150_000, 20_000),
            "fresh sustained backlog must trip"
        );
    }

    #[test]
    fn a_latency_watchdog_requires_a_minimum_number_of_samples() {
        use super::LatencyWatchdog;
        let mut watchdog = LatencyWatchdog::new(10_000, 5_000);
        // One huge sample cannot trip the watchdog even if the dwell window
        // has nominally elapsed: a single frame is not evidence of backlog.
        assert!(!watchdog.observe(0, 900_000));
        assert!(!watchdog.observe(10_000, 900_000));
        assert!(!watchdog.observe(20_000, 900_000));
    }

    #[test]
    fn activity_table_uses_peak_bucket_and_expires_old_bursts() {
        let mut activity = TokenActivity::with_shape(1_000, 5);
        for i in 0..5 {
            activity.observe("hot", i * 100);
        }
        for i in 0..20 {
            activity.observe("hot", 2_000 + i * 10);
        }
        let peaks = activity.snapshot(3_000).expect("one full bucket");
        assert_eq!(
            peaks.get("hot"),
            Some(&20),
            "the peak bucket must win over the window average"
        );
        let expired = activity.snapshot(10_000).expect("time advanced");
        assert!(
            !expired.contains_key("hot"),
            "a burst older than the rolling window must not steer planning"
        );
    }

    #[test]
    fn activity_table_waits_for_a_full_bucket_before_planning() {
        let mut activity = TokenActivity::with_shape(10_000, 30);
        activity.observe("t", 5_000);
        assert!(
            activity.snapshot(9_999).is_none(),
            "a partial bucket is not a measurement window"
        );
        let peaks = activity.snapshot(10_000).expect("a full bucket");
        assert_eq!(peaks.get("t"), Some(&1));
    }

    #[tokio::test]
    async fn repeated_watchdog_trips_mark_a_live_shard_for_latency_split() {
        use super::{latency_split_shards, record_watchdog_trip, ShardHandle};
        let mut live = BTreeMap::new();
        live.insert(
            1,
            ShardHandle {
                shard_id: 1,
                tokens: vec!["a".to_string(), "b".to_string()],
                stop: Arc::new(AtomicBool::new(false)),
                wake: Arc::new(Notify::new()),
                finished: test_finished_handle(),
                abort: test_abort_handle(),
            },
        );
        live.insert(
            2,
            ShardHandle {
                shard_id: 2,
                tokens: vec!["solo".to_string()],
                stop: Arc::new(AtomicBool::new(false)),
                wake: Arc::new(Notify::new()),
                finished: test_finished_handle(),
                abort: test_abort_handle(),
            },
        );
        let trips = Arc::new(Mutex::new(BTreeMap::new()));
        let now = 10_000_000;
        record_watchdog_trip(&trips, 1, now - 1_000).await;
        assert!(
            latency_split_shards(&live, &trips, now, 2).await.is_empty(),
            "one trip is not enough to prove reconnect is a non-fix"
        );
        record_watchdog_trip(&trips, 1, now - 2_000).await;
        record_watchdog_trip(&trips, 2, now - 1_000).await;
        record_watchdog_trip(&trips, 2, now - 2_000).await;
        assert_eq!(
            latency_split_shards(&live, &trips, now, 2).await,
            vec![1],
            "a one-token shard cannot be split and must stay on the watchdog path"
        );
        // A trip outside the thirty-minute window must age out.
        let later = now + super::WATCHDOG_TRIP_WINDOW_MS + 1;
        assert!(latency_split_shards(&live, &trips, later, 2)
            .await
            .is_empty());
    }

    #[test]
    fn latency_split_caps_tokens_per_created_shard() {
        use super::plan_shards_by_weight;
        let tokens: Vec<String> = (0..25).map(|i| format!("t{i}")).collect();
        let weights: BTreeMap<String, u64> = tokens.iter().map(|t| (t.clone(), 10)).collect();
        let shards = plan_shards_by_weight(&tokens, &weights, 800, 5);
        assert_eq!(shards.len(), 5);
        assert!(shards.iter().all(|shard| shard.len() <= 5));
        assert_eq!(shards.iter().map(Vec::len).sum::<usize>(), 25);
    }

    #[tokio::test]
    async fn rebalance_retires_only_shards_over_the_measured_limit() {
        use super::{shards_over_limit, ShardHandle};
        use std::collections::BTreeMap;
        let mut live = BTreeMap::new();
        for (id, tokens) in [
            (1u32, vec!["a", "b"]),
            (2, vec!["c", "d"]),
            (3, vec!["solo-heavy"]),
        ] {
            live.insert(
                id,
                ShardHandle {
                    shard_id: id,
                    tokens: tokens.iter().map(|t| t.to_string()).collect(),
                    stop: Arc::new(AtomicBool::new(false)),
                    wake: Arc::new(Notify::new()),
                    finished: test_finished_handle(),
                    abort: test_abort_handle(),
                },
            );
        }
        let mut weights = BTreeMap::new();
        weights.insert("a".to_string(), 30_000);
        weights.insert("b".to_string(), 1_000);
        weights.insert("c".to_string(), 100);
        weights.insert("d".to_string(), 100);
        weights.insert("solo-heavy".to_string(), 90_000);
        let over = shards_over_limit(&live, &weights, 24_000);
        assert_eq!(
            over,
            vec![1],
            "only the multi-token shard over the limit is retired; a single heavy token cannot be split"
        );
        // Too few frames in the window: no action even though ratios are high.
        let mut thin = BTreeMap::new();
        thin.insert("a".to_string(), 100);
        thin.insert("b".to_string(), 100);
        assert!(shards_over_limit(&live, &thin, 24_000).is_empty());
    }

    #[tokio::test]
    async fn a_rebalance_is_journalled_and_replans_the_retired_tokens() {
        use super::{rebalance_shards, shards_over_limit, ShardHandle, ShardRebalanceReason};
        use crate::journal::JournalReader;
        let dir = tempfile::tempdir().expect("tempdir");
        let path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&path, "rebalance").expect("journal"),
        ));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let profile = crate::catalog::ProfileSpec {
            shard_activity_limit: 1_000,
            shard_size: 25,
            max_websocket_shards: 240,
            rebalance_seconds: 0,
            ..crate::catalog::ProfileSpec::for_test()
        };
        let mut live = BTreeMap::new();
        live.insert(
            7,
            ShardHandle {
                shard_id: 7,
                tokens: vec!["hot-a".to_string(), "hot-b".to_string(), "cold".to_string()],
                stop: Arc::new(AtomicBool::new(false)),
                wake: Arc::new(Notify::new()),
                finished: test_finished_handle(),
                abort: test_abort_handle(),
            },
        );
        let runtime = ShardRuntime {
            ws_url: "ws://127.0.0.1:9/".to_string(),
            proxy: None,
            ready_timeout: Duration::from_secs(1),
            book_resync: None,
            initial_anchor: false,
            latency_watchdog: None,
            token_activity: Arc::new(Mutex::new(TokenActivity::new())),
            capacity_infeasible: Arc::new(AtomicBool::new(false)),
            retirement_failed: Arc::new(AtomicBool::new(false)),
            watchdog_trips: Arc::new(Mutex::new(BTreeMap::new())),
            connect_gate: Arc::new(ConnectGate::new(1, Duration::ZERO)),
            client: crate::client::PublicClient::with_base_urls(
                None,
                url::Url::parse("http://127.0.0.1:9/").expect("gamma"),
                url::Url::parse("http://127.0.0.1:9/").expect("clob"),
                url::Url::parse("http://127.0.0.1:9/").expect("data"),
            )
            .expect("client"),
            writer: Arc::clone(&writer),
            stop: Arc::new(AtomicBool::new(true)),
            event_count: Arc::new(AtomicU64::new(0)),
            append_errors: Arc::new(AtomicU64::new(0)),
            parse_errors: Arc::new(AtomicU64::new(0)),
            ready_tokens: Arc::new(RwLock::new(BTreeSet::new())),
            last_error: Arc::new(Mutex::new(VecDeque::new())),
        };
        let mut weights = BTreeMap::new();
        weights.insert("hot-a".to_string(), 900);
        weights.insert("hot-b".to_string(), 900);
        weights.insert("cold".to_string(), 5);
        let over = shards_over_limit(&live, &weights, 1_000);
        assert_eq!(over, vec![7]);
        let additional_tokens = vec!["new-cold".to_string()];
        let mut tasks = Vec::new();
        let mut next_shard_id = 8u32;
        let applied = rebalance_shards(
            &mut live,
            &over,
            false,
            &additional_tokens,
            &BTreeSet::new(),
            &[],
            ShardRebalanceReason::ConnectionBudget,
            &profile,
            &runtime,
            weights,
            &mut next_shard_id,
            &mut tasks,
            &writer,
            &append_errors,
            &last_error,
            &event_count,
        )
        .await;
        assert!(
            applied,
            "a durable rebalance must report that it was applied"
        );
        // The retired shard's stop flag is set and it is no longer live.
        assert!(!live.contains_key(&7));
        // The two hot tokens cannot share a shard under the 1_000 ceiling
        // (900+900 > 1_000), so they are in different shards, and every
        // retired token lands in exactly one new shard.
        let created: Vec<&Vec<String>> = live.values().map(|handle| &handle.tokens).collect();
        let hot_a = created
            .iter()
            .find(|t| t.contains(&"hot-a".to_string()))
            .expect("hot-a");
        let hot_b = created
            .iter()
            .find(|t| t.contains(&"hot-b".to_string()))
            .expect("hot-b");
        assert_ne!(hot_a, hot_b, "hot pair must be split: {created:?}");
        let placed: usize = created.iter().map(|t| t.len()).sum();
        assert_eq!(
            placed, 4,
            "every retired token and the newly admitted token must be re-placed: {created:?}"
        );
        assert!(created.iter().any(|t| t.contains(&"new-cold".to_string())));
        for handle in live.values() {
            handle.stop.store(true, Ordering::SeqCst);
        }
        writer.lock().await.finish("test").expect("finish");
        let records = JournalReader::open(&path)
            .expect("open")
            .collect::<Result<Vec<_>, _>>()
            .expect("records");
        let rebalances: Vec<_> = records
            .iter()
            .filter_map(|record| match &record.payload {
                EventPayload::ShardRebalance(event) => Some(event),
                _ => None,
            })
            .collect();
        assert_eq!(rebalances.len(), 1, "the rebalance must be journalled");
        assert_eq!(rebalances[0].retired_shards, vec![7]);
        assert_eq!(rebalances[0].created_shards.len(), 3);
        assert_eq!(rebalances[0].max_weight_per_shard, 1_000);
        assert_eq!(rebalances[0].reason.as_deref(), Some("connection_budget"));
        assert_eq!(rebalances[0].max_tokens_per_shard, Some(25));
        assert_eq!(
            rebalances[0].activity_bucket_ms,
            Some(super::ACTIVITY_BUCKET_MS)
        );
        for task in tasks {
            task.abort();
        }
    }

    #[tokio::test]
    async fn lifecycle_rebalance_journals_retired_tokens_and_only_replaces_affected_shards() {
        use super::{rebalance_shards, ShardHandle, ShardRebalanceReason};
        use crate::journal::JournalReader;
        let dir = tempfile::tempdir().expect("tempdir");
        let path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&path, "lifecycle-rebalance").expect("journal"),
        ));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let profile = crate::catalog::ProfileSpec::for_test();
        let runtime = ShardRuntime {
            ws_url: "ws://127.0.0.1:9/".to_string(),
            proxy: None,
            ready_timeout: Duration::from_millis(100),
            book_resync: None,
            initial_anchor: false,
            latency_watchdog: None,
            token_activity: Arc::new(Mutex::new(TokenActivity::new())),
            capacity_infeasible: Arc::new(AtomicBool::new(false)),
            retirement_failed: Arc::new(AtomicBool::new(false)),
            watchdog_trips: Arc::new(Mutex::new(BTreeMap::new())),
            connect_gate: Arc::new(ConnectGate::new(1, Duration::ZERO)),
            client: crate::client::PublicClient::with_base_urls(
                None,
                url::Url::parse("http://127.0.0.1:9/").expect("gamma"),
                url::Url::parse("http://127.0.0.1:9/").expect("clob"),
                url::Url::parse("http://127.0.0.1:9/").expect("data"),
            )
            .expect("client"),
            writer: Arc::clone(&writer),
            stop: Arc::new(AtomicBool::new(true)),
            event_count: Arc::new(AtomicU64::new(0)),
            append_errors: Arc::new(AtomicU64::new(0)),
            parse_errors: Arc::new(AtomicU64::new(0)),
            ready_tokens: Arc::new(RwLock::new(BTreeSet::new())),
            last_error: Arc::new(Mutex::new(VecDeque::new())),
        };
        let mut live = BTreeMap::new();
        live.insert(
            7,
            ShardHandle {
                shard_id: 7,
                tokens: vec!["closed".to_string(), "open".to_string()],
                stop: Arc::new(AtomicBool::new(false)),
                wake: Arc::new(Notify::new()),
                finished: test_finished_handle(),
                abort: test_abort_handle(),
            },
        );
        let mut tasks = Vec::new();
        let mut next_shard_id = 8u32;
        let applied = rebalance_shards(
            &mut live,
            &[7],
            false,
            &[],
            &BTreeSet::from(["closed".to_string()]),
            &["0xcondition".to_string()],
            ShardRebalanceReason::LifecycleRetire,
            &profile,
            &runtime,
            BTreeMap::new(),
            &mut next_shard_id,
            &mut tasks,
            &writer,
            &append_errors,
            &last_error,
            &event_count,
        )
        .await;
        assert!(applied);
        writer.lock().await.finish("test").expect("finish");
        let records = JournalReader::open(&path)
            .expect("open journal")
            .collect::<Result<Vec<_>, _>>()
            .expect("read journal");
        let rebalance = records
            .iter()
            .find_map(|record| match &record.payload {
                EventPayload::ShardRebalance(rebalance) => Some(rebalance),
                _ => None,
            })
            .expect("rebalance record");
        assert_eq!(rebalance.reason.as_deref(), Some("lifecycle_retire"));
        assert_eq!(rebalance.retired_tokens, vec!["closed".to_string()]);
        assert_eq!(rebalance.condition_ids, vec!["0xcondition".to_string()]);
        assert_eq!(rebalance.plan, vec![vec!["open".to_string()]]);
        for task in tasks {
            task.abort();
        }
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn a_failed_rebalance_append_leaves_the_live_topology_untouched() {
        use super::{rebalance_shards, ShardHandle, ShardRebalanceReason};
        let (_fifo_guard, _dir, writer) = broken_pipe_journal_writer();
        let writer = Arc::new(Mutex::new(writer));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let profile = crate::catalog::ProfileSpec::for_test();
        let mut live = BTreeMap::new();
        live.insert(
            7,
            ShardHandle {
                shard_id: 7,
                tokens: vec!["hot-a".to_string(), "hot-b".to_string()],
                stop: Arc::new(AtomicBool::new(false)),
                wake: Arc::new(Notify::new()),
                finished: test_finished_handle(),
                abort: test_abort_handle(),
            },
        );
        let runtime = ShardRuntime {
            ws_url: "ws://127.0.0.1:9/".to_string(),
            proxy: None,
            ready_timeout: Duration::from_secs(1),
            book_resync: None,
            initial_anchor: false,
            latency_watchdog: None,
            token_activity: Arc::new(Mutex::new(TokenActivity::new())),
            capacity_infeasible: Arc::new(AtomicBool::new(false)),
            retirement_failed: Arc::new(AtomicBool::new(false)),
            watchdog_trips: Arc::new(Mutex::new(BTreeMap::new())),
            connect_gate: Arc::new(ConnectGate::new(1, Duration::ZERO)),
            client: crate::client::PublicClient::with_base_urls(
                None,
                url::Url::parse("http://127.0.0.1:9/").expect("gamma"),
                url::Url::parse("http://127.0.0.1:9/").expect("clob"),
                url::Url::parse("http://127.0.0.1:9/").expect("data"),
            )
            .expect("client"),
            writer: Arc::clone(&writer),
            stop: Arc::new(AtomicBool::new(true)),
            event_count: Arc::new(AtomicU64::new(0)),
            append_errors: Arc::new(AtomicU64::new(0)),
            parse_errors: Arc::new(AtomicU64::new(0)),
            ready_tokens: Arc::new(RwLock::new(BTreeSet::new())),
            last_error: Arc::new(Mutex::new(VecDeque::new())),
        };
        let mut weights = BTreeMap::new();
        weights.insert("hot-a".to_string(), 900);
        weights.insert("hot-b".to_string(), 900);
        let mut tasks = Vec::new();
        let mut next_shard_id = 8u32;
        let applied = rebalance_shards(
            &mut live,
            &[7],
            false,
            &[],
            &BTreeSet::new(),
            &[],
            ShardRebalanceReason::Activity,
            &profile,
            &runtime,
            weights,
            &mut next_shard_id,
            &mut tasks,
            &writer,
            &append_errors,
            &last_error,
            &event_count,
        )
        .await;
        assert!(
            !applied,
            "a failed causal append must report no applied rebalance"
        );
        assert!(
            live.contains_key(&7),
            "the retired shard must stay live when the causal record cannot be journalled"
        );
        assert!(
            tasks.is_empty(),
            "no replacement may start after a failed append"
        );
        assert_eq!(next_shard_id, 8, "shard ids must not be consumed");
        assert_eq!(append_errors.load(Ordering::SeqCst), 1);
        assert_eq!(event_count.load(Ordering::SeqCst), 0);
    }

    #[tokio::test]
    async fn a_failed_shard_drain_keeps_undropped_handles_in_the_failed_topology() {
        use super::{rebalance_shards, ShardHandle, ShardRebalanceReason};
        let dir = tempfile::tempdir().expect("tempdir");
        let path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&path, "drain-failure").expect("journal"),
        ));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let profile = crate::catalog::ProfileSpec::for_test();
        let mut live = BTreeMap::new();
        live.insert(
            7,
            ShardHandle {
                shard_id: 7,
                tokens: vec!["dropped-a".to_string(), "dropped-b".to_string()],
                stop: Arc::new(AtomicBool::new(false)),
                wake: Arc::new(Notify::new()),
                finished: test_finished_handle(),
                abort: test_abort_handle(),
            },
        );
        live.insert(
            8,
            ShardHandle {
                shard_id: 8,
                tokens: vec!["stuck-a".to_string(), "stuck-b".to_string()],
                stop: Arc::new(AtomicBool::new(false)),
                wake: Arc::new(Notify::new()),
                // No permit is ever emitted: this task cannot be proven dead.
                finished: Arc::new(tokio::sync::Semaphore::new(0)),
                abort: test_abort_handle(),
            },
        );
        let runtime = ShardRuntime {
            ws_url: "ws://127.0.0.1:9/".to_string(),
            proxy: None,
            ready_timeout: Duration::from_secs(1),
            book_resync: None,
            initial_anchor: false,
            latency_watchdog: None,
            token_activity: Arc::new(Mutex::new(TokenActivity::new())),
            capacity_infeasible: Arc::new(AtomicBool::new(false)),
            retirement_failed: Arc::new(AtomicBool::new(false)),
            watchdog_trips: Arc::new(Mutex::new(BTreeMap::new())),
            connect_gate: Arc::new(ConnectGate::new(1, Duration::ZERO)),
            client: crate::client::PublicClient::with_base_urls(
                None,
                url::Url::parse("http://127.0.0.1:9/").expect("gamma"),
                url::Url::parse("http://127.0.0.1:9/").expect("clob"),
                url::Url::parse("http://127.0.0.1:9/").expect("data"),
            )
            .expect("client"),
            writer: Arc::clone(&writer),
            stop: Arc::new(AtomicBool::new(false)),
            event_count: Arc::new(AtomicU64::new(0)),
            append_errors: Arc::new(AtomicU64::new(0)),
            parse_errors: Arc::new(AtomicU64::new(0)),
            ready_tokens: Arc::new(RwLock::new(BTreeSet::new())),
            last_error: Arc::new(Mutex::new(VecDeque::new())),
        };
        let weights = BTreeMap::from([
            ("dropped-a".to_string(), 100),
            ("dropped-b".to_string(), 100),
            ("stuck-a".to_string(), 100),
            ("stuck-b".to_string(), 100),
        ]);
        let mut tasks = Vec::new();
        let mut next_shard_id = 9u32;
        let applied = rebalance_shards(
            &mut live,
            &[7, 8],
            false,
            &[],
            &BTreeSet::new(),
            &[],
            ShardRebalanceReason::Activity,
            &profile,
            &runtime,
            weights,
            &mut next_shard_id,
            &mut tasks,
            &writer,
            &append_errors,
            &last_error,
            &event_count,
        )
        .await;
        assert!(!applied, "an unproven drain must fail the rebalance");
        assert!(
            runtime.stop.load(Ordering::SeqCst),
            "collection must stop closed"
        );
        assert!(
            runtime.retirement_failed.load(Ordering::SeqCst),
            "a failed drain must be readiness-blocking"
        );
        assert!(
            !live.contains_key(&7),
            "a shard proven dropped must leave the live topology"
        );
        assert!(
            live.contains_key(&8),
            "an undropped shard must remain represented in the failed topology"
        );
        assert!(
            tasks.is_empty(),
            "no replacement may start after a failed drain"
        );
        assert_eq!(next_shard_id, 9, "shard ids must not be consumed");
        let errors = last_error.lock().await;
        assert!(
            errors
                .iter()
                .any(|error| error.contains("retained live handles") && error.contains("8")),
            "the failure must name the retained shard: {errors:?}"
        );
        drop(errors);
        writer
            .lock()
            .await
            .finish("test")
            .expect("finish failed topology journal");
        let records = crate::journal::JournalReader::open(&path)
            .expect("open failed topology journal")
            .collect::<Result<Vec<_>, _>>()
            .expect("read failed topology journal");
        let failed_record = records
            .iter()
            .find_map(|record| match &record.payload {
                EventPayload::ShardRebalance(rebalance)
                    if rebalance.reason.as_deref() == Some("shard_rebalance_failed") =>
                {
                    Some(rebalance)
                }
                _ => None,
            })
            .expect("failed drain must leave an explicit failed rebalance record");
        assert!(
            failed_record.created_shards.is_empty() && failed_record.plan.is_empty(),
            "a failed rebalance must not claim replacements that were never spawned"
        );
    }

    #[test]
    fn shard_planning_keeps_every_shard_under_the_activity_limit() {
        use super::{heaviest_shard_weight, plan_shards_by_weight};
        use std::collections::BTreeMap;
        // Two hot markets (pairs of 45 each) and 20 cold tokens.
        let mut tokens = Vec::new();
        let mut weights = BTreeMap::new();
        for hot in 0..2 {
            for leg in 0..2 {
                let id = format!("hot-{hot}-{leg}");
                weights.insert(id.clone(), 45);
                tokens.push(id);
            }
        }
        for cold in 0..20 {
            tokens.push(format!("cold-{cold}"));
        }
        let shards = plan_shards_by_weight(&tokens, &weights, 80, 25);
        assert_eq!(
            shards.iter().map(Vec::len).sum::<usize>(),
            tokens.len(),
            "every token must land in exactly one shard"
        );
        let heaviest = heaviest_shard_weight(&shards, &weights);
        assert!(
            heaviest <= 80,
            "no shard may exceed the activity limit, heaviest was {heaviest}"
        );
        // The two hot pairs cannot share a shard (45+45 > 80 is allowed for
        // one pair only: 45+45=90 > 80), so each hot pair is isolated.
        let hot_shards: Vec<usize> = shards
            .iter()
            .filter(|shard| shard.iter().filter(|t| t.starts_with("hot")).count() >= 2)
            .map(|shard| shard.iter().filter(|t| t.starts_with("hot")).count())
            .collect();
        assert!(
            hot_shards.iter().all(|count| *count <= 1
                || shards.iter().any(
                    |s| s.iter().filter(|t| t.starts_with("hot")).count() == 2 && s.len() == 2
                )),
            "two hot pairs must not be packed together: {hot_shards:?}"
        );
    }

    #[test]
    fn activity_planning_honors_the_hard_connection_budget() {
        use super::{heaviest_shard_weight, plan_shards_by_weight_capped};
        use std::collections::BTreeMap;
        let mut tokens = Vec::new();
        let mut weights = BTreeMap::new();
        for hot in 0..20 {
            let id = format!("hot-{hot}");
            weights.insert(id.clone(), 800);
            tokens.push(id);
        }
        for cold in 0..80 {
            let id = format!("cold-{cold}");
            weights.insert(id.clone(), 400);
            tokens.push(id);
        }
        let shards = plan_shards_by_weight_capped(&tokens, &weights, 800, 25, 40);
        assert_eq!(
            shards.len(),
            40,
            "the planner must merge down to the configured websocket budget"
        );
        assert_eq!(shards.iter().map(Vec::len).sum::<usize>(), tokens.len());
        assert!(
            shards.iter().all(|shard| {
                shard
                    .iter()
                    .filter(|token| token.starts_with("hot-"))
                    .count()
                    <= 1
            }),
            "hot tokens keep their one-token shards while cold tokens merge first: {shards:?}"
        );
        assert!(
            heaviest_shard_weight(&shards, &weights) >= 800,
            "a capped plan still records the hot residual rather than dropping it"
        );
    }

    #[test]
    fn shard_plan_capacity_detects_token_and_activity_overload() {
        use super::shard_plan_capacity_infeasible;
        use std::collections::BTreeMap;

        let over_tokens = vec![vec!["a".to_string(), "b".to_string(), "c".to_string()]];
        assert!(shard_plan_capacity_infeasible(&over_tokens, None, 2, 800));

        let groups = vec![vec!["a".to_string(), "b".to_string()]];
        let weights = BTreeMap::from([("a".to_string(), 500u64), ("b".to_string(), 400u64)]);
        assert!(shard_plan_capacity_infeasible(
            &groups,
            Some(&weights),
            25,
            800
        ));

        let single_heavy = vec![vec!["hot".to_string()]];
        let weights = BTreeMap::from([("hot".to_string(), 900u64)]);
        assert!(
            !shard_plan_capacity_infeasible(&single_heavy, Some(&weights), 25, 800),
            "an unsplittable single token is the watchdog's residual, not a plan-capacity failure"
        );

        let quiet = vec![vec!["a".to_string(), "b".to_string()]];
        let weights = BTreeMap::from([("a".to_string(), 400u64), ("b".to_string(), 400u64)]);
        assert!(!shard_plan_capacity_infeasible(
            &quiet,
            Some(&weights),
            25,
            800
        ));
    }

    #[test]
    fn connection_budget_accounts_for_retiring_shards_and_never_grants_a_phantom_slot() {
        use super::available_shard_slots;
        assert_eq!(available_shard_slots(3, 0, 3), 0);
        assert_eq!(available_shard_slots(3, 1, 3), 1);
        assert_eq!(available_shard_slots(1, 0, 3), 2);
        assert_eq!(available_shard_slots(0, 0, 1), 1);
    }

    #[test]
    fn lifecycle_retirement_keeps_append_only_membership_but_removes_subscription() {
        use super::SubscriptionRegistry;
        let mut registry = SubscriptionRegistry::new([
            "closed-yes".to_string(),
            "closed-no".to_string(),
            "open".to_string(),
        ]);
        let retired = registry.retire(&BTreeSet::from(["closed-yes".to_string()]));

        assert_eq!(retired, BTreeSet::from(["closed-yes".to_string()]));
        assert_eq!(
            registry.membership,
            BTreeSet::from([
                "closed-yes".to_string(),
                "closed-no".to_string(),
                "open".to_string()
            ]),
            "a terminal close must never erase historical PIT membership"
        );
        assert_eq!(
            registry.subscribed,
            BTreeSet::from(["closed-no".to_string(), "open".to_string()]),
            "only the retired leg leaves the live subscription set"
        );
        assert_eq!(registry.counts(), (3, 2, 3));
    }

    #[test]
    fn retirement_uses_all_tokens_ever_admitted_for_a_condition() {
        use super::SubscriptionRegistry;
        let mut first = test_market("0xoutcomes");
        first.outcomes[0].token_id = "old-token".to_string();
        let mut registry = SubscriptionRegistry::from_markets(&[first]);
        let mut changed = test_market("0xoutcomes");
        changed.outcomes[0].token_id = "new-token".to_string();
        registry.record_condition_tokens(&[changed]);
        registry.subscribe(["new-token".to_string()]);

        let retired = registry.retire_condition("0xoutcomes", &[]);
        assert_eq!(
            retired,
            BTreeSet::from(["new-token".to_string(), "old-token".to_string()]),
            "an outcome-list change must not leave an old leg subscribed after close"
        );
        assert!(registry.subscribed.is_empty());
        assert_eq!(
            registry.membership,
            BTreeSet::from(["new-token".to_string(), "old-token".to_string()]),
            "the historical membership union must remain append-only"
        );
    }

    #[tokio::test]
    async fn lifecycle_retirement_targets_only_shards_containing_closed_legs() {
        use super::{shards_containing_tokens, ShardHandle};
        let mut live = BTreeMap::new();
        for (id, tokens) in [
            (1u32, vec!["closed".to_string(), "still-open".to_string()]),
            (2, vec!["other".to_string()]),
        ] {
            live.insert(
                id,
                ShardHandle {
                    shard_id: id,
                    tokens,
                    stop: Arc::new(AtomicBool::new(false)),
                    wake: Arc::new(Notify::new()),
                    finished: test_finished_handle(),
                    abort: test_abort_handle(),
                },
            );
        }
        let affected = shards_containing_tokens(&live, &BTreeSet::from(["closed".to_string()]));
        assert_eq!(affected, vec![1]);
        assert!(
            live[&1].tokens.contains(&"still-open".to_string()),
            "unaffected legs in a shared shard must remain covered by the replacement plan"
        );
    }

    #[tokio::test]
    async fn lifecycle_retirement_plan_coalesces_subscribed_tokens_and_affected_shards() {
        use super::{
            lifecycle_retirement_plan, ConditionRetirement, ShardHandle, SubscriptionRegistry,
        };

        let mut condition_a = test_market("condition-a");
        condition_a.outcomes = vec![
            OutcomeLeg {
                token_id: "condition-a-yes".to_string(),
                outcome_index: 0,
                label: "Yes".to_string(),
            },
            OutcomeLeg {
                token_id: "condition-a-no".to_string(),
                outcome_index: 1,
                label: "No".to_string(),
            },
        ];
        let mut condition_b = test_market("condition-b");
        condition_b.outcomes = vec![OutcomeLeg {
            token_id: "condition-b-yes".to_string(),
            outcome_index: 0,
            label: "Yes".to_string(),
        }];
        let mut registry = SubscriptionRegistry::new([
            "condition-a-yes".to_string(),
            "condition-b-yes".to_string(),
        ]);
        registry.record_condition_tokens(&[condition_a, condition_b]);
        let live = BTreeMap::from([
            (
                10,
                ShardHandle {
                    shard_id: 10,
                    tokens: vec!["condition-a-yes".to_string(), "open-token".to_string()],
                    stop: Arc::new(AtomicBool::new(false)),
                    wake: Arc::new(Notify::new()),
                    finished: test_finished_handle(),
                    abort: test_abort_handle(),
                },
            ),
            (
                20,
                ShardHandle {
                    shard_id: 20,
                    tokens: vec!["condition-b-yes".to_string()],
                    stop: Arc::new(AtomicBool::new(false)),
                    wake: Arc::new(Notify::new()),
                    finished: test_finished_handle(),
                    abort: test_abort_handle(),
                },
            ),
        ]);

        let plan = lifecycle_retirement_plan(
            &registry,
            &live,
            &[
                ConditionRetirement {
                    condition_id: "condition-a".to_string(),
                    tokens: vec!["condition-a-no".to_string()],
                    lifecycle_sequence: 1,
                },
                ConditionRetirement {
                    condition_id: "condition-a".to_string(),
                    tokens: vec!["condition-a-yes".to_string()],
                    lifecycle_sequence: 1,
                },
                ConditionRetirement {
                    condition_id: "condition-b".to_string(),
                    tokens: vec!["condition-b-yes".to_string()],
                    lifecycle_sequence: 2,
                },
            ],
        );

        assert_eq!(
            plan.retired_tokens,
            BTreeSet::from(["condition-a-yes".to_string(), "condition-b-yes".to_string()])
        );
        assert_eq!(
            plan.condition_ids,
            vec!["condition-a".to_string(), "condition-b".to_string()]
        );
        assert_eq!(plan.affected_shards, vec![10, 20]);
    }

    #[test]
    fn catalog_reactivation_is_observed_but_absence_is_not() {
        use super::reconcile_catalog;

        let mut previous = test_market("condition-reopen");
        previous.active = false;
        previous.closed = true;
        let next = test_market("condition-reopen");
        let latest = BTreeMap::from([(previous.condition_id.clone(), previous)]);

        let reconciliation = reconcile_catalog(&latest, std::slice::from_ref(&next));
        assert_eq!(reconciliation.reactivated_markets, vec![next]);
        assert!(reconcile_catalog(&latest, &[])
            .reactivated_markets
            .is_empty());
    }

    #[test]
    fn lifecycle_emission_requires_a_newer_close_after_reactivation() {
        use super::{close_lifecycle_is_newer, ConditionLifecycleState};

        let mut states = BTreeMap::from([(
            "condition".to_string(),
            ConditionLifecycleState {
                journal_sequence: 1,
                terminal: true,
                terminal_at_ms: Some(100),
                latest_exchange_ts_ms: 100,
            },
        )]);
        assert!(!close_lifecycle_is_newer(&states, "condition", 100));
        assert!(close_lifecycle_is_newer(&states, "condition", 200));

        states.insert(
            "condition".to_string(),
            ConditionLifecycleState {
                journal_sequence: 2,
                terminal: false,
                terminal_at_ms: None,
                latest_exchange_ts_ms: 100,
            },
        );
        assert!(
            close_lifecycle_is_newer(&states, "condition", 100),
            "an Active observation must re-arm close emission even at the old close timestamp"
        );
    }

    #[tokio::test]
    async fn catalog_resubscription_uses_active_minus_subscribed_and_skips_settled() {
        use super::{active_catalog_resubscribe_tokens, SubscriptionRegistry};
        use std::collections::BTreeSet;

        let active = test_market("0xactive");
        let settled_market = test_market("0xsettled");
        let closed = {
            let mut market = test_market("0xclosed");
            market.closed = true;
            market
        };
        let all_markets = vec![active.clone(), settled_market.clone(), closed.clone()];
        let active_tokens = active
            .outcomes
            .iter()
            .map(|leg| leg.token_id.clone())
            .collect::<Vec<_>>();

        let mut registry = SubscriptionRegistry::default();
        registry.record_condition_tokens(&all_markets);
        registry.subscribe(active_tokens.iter().cloned());
        let retired = registry.retire_condition("0xactive", &[]);
        assert_eq!(retired.len(), active_tokens.len());
        assert!(
            active_tokens
                .iter()
                .all(|token| registry.membership.contains(token)),
            "retired legs stay in append-only membership"
        );

        let settled = BTreeSet::from(["0xsettled".to_string()]);
        let lifecycle = BTreeMap::new();
        let resubscribe = active_catalog_resubscribe_tokens(
            &[active.clone(), settled_market, closed],
            &registry,
            &settled,
            &lifecycle,
        );
        assert_eq!(
            resubscribe, active_tokens,
            "only active, non-settled legs missing from the live subscription set may be re-added"
        );

        registry.subscribe(resubscribe);
        assert!(
            active_catalog_resubscribe_tokens(
                std::slice::from_ref(&active),
                &registry,
                &settled,
                &lifecycle
            )
            .is_empty(),
            "a second catalog poll must not duplicate a live subscription"
        );

        let terminal = BTreeMap::from([(
            "0xactive".to_string(),
            super::ConditionLifecycleState {
                journal_sequence: 3,
                terminal: true,
                terminal_at_ms: Some(200),
                latest_exchange_ts_ms: 200,
            },
        )]);
        assert!(
            active_catalog_resubscribe_tokens(
                &[active],
                &SubscriptionRegistry::default(),
                &settled,
                &terminal
            )
            .is_empty(),
            "a stale active catalog row must not revive a terminal lifecycle condition"
        );
    }

    #[test]
    fn stale_retirement_is_rejected_after_a_newer_active_observation() {
        use super::{retirement_is_current, ConditionLifecycleState, ConditionRetirement};

        let retirement = ConditionRetirement {
            condition_id: "condition".to_string(),
            tokens: vec!["token".to_string()],
            lifecycle_sequence: 7,
        };
        let mut states = BTreeMap::from([(
            "condition".to_string(),
            ConditionLifecycleState {
                journal_sequence: 7,
                terminal: true,
                terminal_at_ms: Some(100),
                latest_exchange_ts_ms: 100,
            },
        )]);
        assert!(retirement_is_current(&states, &retirement));

        states.insert(
            "condition".to_string(),
            ConditionLifecycleState {
                journal_sequence: 8,
                terminal: false,
                terminal_at_ms: None,
                latest_exchange_ts_ms: 100,
            },
        );
        assert!(
            !retirement_is_current(&states, &retirement),
            "a queued close must not retire a newer active subscription"
        );
    }

    #[tokio::test]
    async fn lifecycle_rebalance_excludes_closed_tokens_and_retains_open_legs() {
        use super::{tokens_for_rebalance_plan, ShardHandle};
        let mut live = BTreeMap::new();
        live.insert(
            4,
            ShardHandle {
                shard_id: 4,
                tokens: vec![
                    "closed-yes".to_string(),
                    "open-yes".to_string(),
                    "open-no".to_string(),
                ],
                stop: Arc::new(AtomicBool::new(false)),
                wake: Arc::new(Notify::new()),
                finished: test_finished_handle(),
                abort: test_abort_handle(),
            },
        );
        let plan = tokens_for_rebalance_plan(
            &live,
            &[4],
            &[],
            &BTreeSet::from(["closed-yes".to_string()]),
        );
        assert_eq!(
            plan,
            vec!["open-no".to_string(), "open-yes".to_string()],
            "the closed leg must be removed while every other leg stays subscribed"
        );
    }

    #[tokio::test]
    async fn full_connection_budget_chooses_the_smallest_shard_for_new_token_merge() {
        use super::{shard_to_merge_for_new_tokens, ShardHandle};
        use std::collections::BTreeMap;
        let mut live = BTreeMap::new();
        for (id, token_count) in [(9u32, 4usize), (3, 1), (7, 2)] {
            live.insert(
                id,
                ShardHandle {
                    shard_id: id,
                    tokens: (0..token_count).map(|i| format!("t{id}-{i}")).collect(),
                    stop: Arc::new(AtomicBool::new(false)),
                    wake: Arc::new(Notify::new()),
                    finished: test_finished_handle(),
                    abort: test_abort_handle(),
                },
            );
        }
        assert_eq!(shard_to_merge_for_new_tokens(&live), Some(3));
    }

    #[test]
    fn equal_count_startup_respects_the_connection_budget() {
        use super::equal_count_shards;
        let tokens: Vec<String> = (0..6_064).map(|i| format!("t{i}")).collect();
        let shards = equal_count_shards(&tokens, 25, 240);
        assert!(
            shards.len() <= 240,
            "startup cannot budget above 240 shards"
        );
        assert_eq!(shards.iter().map(Vec::len).sum::<usize>(), tokens.len());
        assert_eq!(
            shards.iter().map(Vec::len).sum::<usize>(),
            tokens.len(),
            "the cap may enlarge shards but must never drop a token"
        );
    }

    #[test]
    fn shard_planning_packs_below_the_ceiling_so_activity_drift_has_room() {
        use super::{heaviest_shard_weight, plan_shards_by_weight};
        use std::collections::BTreeMap;
        // Many medium tokens: a planner that fills to the ceiling would pack
        // exactly 24,000 per shard, which then drifts over the per-connection
        // limit when activity rises.
        let mut tokens = Vec::new();
        let mut weights = BTreeMap::new();
        for i in 0..40 {
            let id = format!("m{i}");
            weights.insert(id.clone(), 4_000);
            tokens.push(id);
        }
        let shards = plan_shards_by_weight(&tokens, &weights, 24_000, 25);
        let heaviest = heaviest_shard_weight(&shards, &weights);
        assert_eq!(shards.iter().map(Vec::len).sum::<usize>(), tokens.len());
        assert!(
            heaviest <= 14_400,
            "shards must be packed to the 60% target (14,400), heaviest was {heaviest}"
        );
        // One token above the ceiling is still isolated and never dropped.
        weights.insert("m0".to_string(), 90_000);
        let shards = plan_shards_by_weight(&tokens, &weights, 24_000, 25);
        assert!(shards.iter().any(|s| s.len() == 1 && s[0] == "m0"));
        assert_eq!(shards.iter().map(Vec::len).sum::<usize>(), tokens.len());
    }

    #[test]
    fn shard_planning_is_deterministic_and_keeps_unknown_tokens() {
        use super::plan_shards_by_weight;
        use std::collections::BTreeMap;
        let tokens: Vec<String> = (0..7).map(|i| format!("t{i}")).collect();
        let mut weights = BTreeMap::new();
        weights.insert("t3".to_string(), 10);
        let a = plan_shards_by_weight(&tokens, &weights, 15, 25);
        let b = plan_shards_by_weight(&tokens, &weights, 15, 25);
        assert_eq!(a, b, "the same inputs must produce the same plan");
        assert_eq!(a.iter().map(Vec::len).sum::<usize>(), 7);
        // A token heavier than the limit still gets its own shard.
        weights.insert("t3".to_string(), 1_000);
        let c = plan_shards_by_weight(&tokens, &weights, 15, 25);
        assert!(
            c.iter().any(|shard| shard.len() == 1 && shard[0] == "t3"),
            "an overweight token must be isolated, got {c:?}"
        );
    }

    #[test]
    fn a_planned_stop_drains_one_full_resync_cycle_plus_repair_grace() {
        assert_eq!(end_of_window_drain(None), None);
        assert_eq!(end_of_window_drain(Some(Duration::ZERO)), None);
        assert_eq!(
            end_of_window_drain(Some(Duration::from_secs(240))),
            Some(Duration::from_secs(360))
        );
    }

    #[cfg(unix)]
    use super::append_checked;
    #[cfg(unix)]
    use super::append_gaps;
    #[cfg(unix)]
    use super::append_market_event;
    #[cfg(unix)]
    use super::append_reconnect;
    #[cfg(unix)]
    use super::append_repair_snapshot;
    use super::attach_append_errors;
    #[cfg(unix)]
    use super::commit_catalog_reconciliation;
    use super::{collector_status, write_status, ShardCapacity};
    #[cfg(unix)]
    use super::{commit_catalog_membership, CatalogMembershipCommit};

    #[cfg(unix)]
    static BROKEN_PIPE_TEST_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());

    fn broken_pipe_journal_writer() -> (
        std::sync::MutexGuard<'static, ()>,
        tempfile::TempDir,
        JournalWriter,
    ) {
        use std::ffi::CString;
        use std::fs::File;
        use std::os::unix::ffi::OsStrExt;
        use std::sync::mpsc;
        use std::thread;

        let guard = BROKEN_PIPE_TEST_LOCK
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        let dir = tempfile::tempdir().expect("tempdir");
        let path = dir.path().join("events.jsonl");
        let path_bytes = CString::new(path.as_os_str().as_bytes()).expect("fifo path");
        // SAFETY: `path_bytes` is a valid NUL-terminated path and `mkfifo`
        // only creates the named pipe at that path.
        assert_eq!(unsafe { libc::mkfifo(path_bytes.as_ptr(), 0o600) }, 0);

        let (opened_tx, opened_rx) = mpsc::channel();
        let (close_tx, close_rx) = mpsc::channel();
        let reader_path = path.clone();
        let reader = thread::spawn(move || {
            let file = File::open(reader_path).expect("open fifo reader");
            opened_tx.send(()).expect("signal reader open");
            close_rx.recv().expect("wait to close reader");
            drop(file);
        });
        let writer = JournalWriter::create(&path, "append-fail-closed").expect("open writer");
        opened_rx.recv().expect("wait for reader");
        close_tx.send(()).expect("close reader");
        reader.join().expect("join fifo reader");
        (guard, dir, writer)
    }

    #[cfg(unix)]
    fn test_public_trade() -> PublicTrade {
        PublicTrade {
            token_id: "token-trade".to_string(),
            exchange_ts_ms: 1_234,
            price: Decimal::new(25, 2),
            size: Decimal::new(10, 0),
            side: Side::Buy,
            trade_id: Some("trade-1".to_string()),
            source: PublicTradeSource::DataApi,
        }
    }

    struct TradePageFixture {
        address: std::net::SocketAddr,
        stop: Arc<AtomicBool>,
        handle: Option<std::thread::JoinHandle<()>>,
    }

    impl TradePageFixture {
        /// Serve `bodies[i]` for the i-th request and repeat the final body
        /// forever. A deterministic sequence is what makes a page-cap
        /// truncation reproducible without racing the shutdown flag.
        fn start_scripted(bodies: Vec<serde_json::Value>) -> Self {
            use std::io::{Read, Write};

            let listener = std::net::TcpListener::bind("127.0.0.1:0").expect("bind fixture");
            listener
                .set_nonblocking(true)
                .expect("fixture listener nonblocking");
            let address = listener.local_addr().expect("fixture address");
            let bodies = bodies
                .into_iter()
                .map(|body| serde_json::to_vec(&body).expect("fixture json"))
                .collect::<Vec<_>>();
            let served = Arc::new(AtomicUsize::new(0));
            let thread_served = Arc::clone(&served);
            let stop = Arc::new(AtomicBool::new(false));
            let thread_stop = Arc::clone(&stop);
            let handle = std::thread::spawn(move || {
                while !thread_stop.load(AtomicOrdering::SeqCst) {
                    match listener.accept() {
                        Ok((mut stream, _)) => {
                            stream
                                .set_nonblocking(false)
                                .expect("fixture stream blocking");
                            stream
                                .set_read_timeout(Some(Duration::from_secs(2)))
                                .expect("fixture read timeout");
                            let mut request = Vec::new();
                            let mut buffer = [0u8; 4096];
                            loop {
                                match stream.read(&mut buffer) {
                                    Ok(0) => break,
                                    Ok(read) => {
                                        request.extend_from_slice(&buffer[..read]);
                                        if request.windows(4).any(|window| window == b"\r\n\r\n") {
                                            break;
                                        }
                                    }
                                    Err(_) => break,
                                }
                            }
                            let index = thread_served.fetch_add(1, AtomicOrdering::SeqCst);
                            let body = bodies
                                .get(index)
                                .unwrap_or_else(|| bodies.last().expect("scripted bodies"));
                            let headers = format!(
                                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
                                body.len()
                            );
                            let _ = stream.write_all(headers.as_bytes());
                            let _ = stream.write_all(body);
                            let _ = stream.flush();
                        }
                        Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                            std::thread::sleep(Duration::from_millis(2));
                        }
                        Err(_) => break,
                    }
                }
            });
            Self {
                address,
                stop,
                handle: Some(handle),
            }
        }

        fn start(body: serde_json::Value) -> Self {
            use std::io::{Read, Write};

            let listener = std::net::TcpListener::bind("127.0.0.1:0").expect("bind fixture");
            listener
                .set_nonblocking(true)
                .expect("fixture listener nonblocking");
            let address = listener.local_addr().expect("fixture address");
            let body = serde_json::to_vec(&body).expect("fixture json");
            let stop = Arc::new(AtomicBool::new(false));
            let thread_stop = Arc::clone(&stop);
            let handle = std::thread::spawn(move || {
                while !thread_stop.load(AtomicOrdering::SeqCst) {
                    match listener.accept() {
                        Ok((mut stream, _)) => {
                            stream
                                .set_nonblocking(false)
                                .expect("fixture stream blocking");
                            stream
                                .set_read_timeout(Some(Duration::from_secs(2)))
                                .expect("fixture read timeout");
                            let mut request = Vec::new();
                            let mut buffer = [0u8; 4096];
                            loop {
                                match stream.read(&mut buffer) {
                                    Ok(0) => break,
                                    Ok(read) => {
                                        request.extend_from_slice(&buffer[..read]);
                                        if request.windows(4).any(|window| window == b"\r\n\r\n") {
                                            break;
                                        }
                                    }
                                    Err(_) => break,
                                }
                            }
                            let headers = format!(
                                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
                                body.len()
                            );
                            let _ = stream.write_all(headers.as_bytes());
                            let _ = stream.write_all(&body);
                            let _ = stream.flush();
                        }
                        Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                            std::thread::sleep(Duration::from_millis(2));
                        }
                        Err(_) => break,
                    }
                }
            });
            Self {
                address,
                stop,
                handle: Some(handle),
            }
        }

        fn url(&self) -> url::Url {
            url::Url::parse(&format!("http://{}/", self.address)).expect("fixture url")
        }
    }

    impl Drop for TradePageFixture {
        fn drop(&mut self) {
            self.stop.store(true, Ordering::SeqCst);
            if let Some(handle) = self.handle.take() {
                let _ = handle.join();
            }
        }
    }

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn a_trade_below_the_since_checkpoint_is_surfaced_as_an_error() {
        let fixture = TradePageFixture::start(serde_json::json!({
            "data": [{
                "asset": "token",
                "timestamp": 5,
                "price": "0.5",
                "size": "1",
                "side": "BUY",
                "transactionHash": "late-trade"
            }],
            "pagination": {"has_more": false, "next_cursor": null}
        }));
        let client = crate::client::PublicClient::with_base_urls(
            None,
            fixture.url(),
            fixture.url(),
            fixture.url(),
        )
        .expect("fixture client");
        let dir = tempfile::tempdir().expect("tempdir");
        let journal_path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&journal_path, "trade-drop-session").expect("journal"),
        ));
        let market = test_market("condition-drop");
        let latest_markets = Arc::new(RwLock::new(BTreeMap::from([(
            market.condition_id.clone(),
            market,
        )])));
        let stop = Arc::new(AtomicBool::new(false));
        let event_count = Arc::new(AtomicU64::new(0));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let handle = tokio::spawn(trade_loop(
            client,
            Arc::clone(&writer),
            latest_markets,
            Arc::clone(&stop),
            event_count,
            append_errors,
            Arc::clone(&last_error),
            TradeSweepOptions {
                pause: Duration::from_millis(5),
                workers: 1,
                page_limit: 10,
                max_pages: 5,
                overlap: Duration::ZERO,
                requests_per_second: 1_000,
            },
            10_000,
        ));

        tokio::time::sleep(Duration::from_millis(150)).await;
        stop.store(true, Ordering::SeqCst);
        handle.await.expect("trade loop");

        let message = last_error_report(&*last_error.lock().await)
            .expect("a dropped below-since trade must be visible in last_error");
        assert!(
            message.contains("below the since_ms checkpoint"),
            "the status error must explain the below-since drop, got: {message}"
        );
        assert!(
            message.contains("trade(s)"),
            "the status error must report a dropped-trade count, got: {message}"
        );

        writer.lock().await.finish("test").expect("finish journal");
        let records = crate::journal::read_journal(&journal_path).expect("read journal");
        let sweeps = records
            .iter()
            .filter_map(|record| match &record.payload {
                EventPayload::TradeSweep(event) => Some(event),
                _ => None,
            })
            .collect::<Vec<_>>();
        assert!(
            !sweeps.is_empty(),
            "the loop must journal at least one sweep"
        );
        assert!(
            sweeps
                .iter()
                .all(|event| event.failed == 0 && event.invalid_rows == 0 && !event.truncated),
            "the fixture sweep itself must be healthy"
        );
        // The final pass can be interrupted by the stop flag, but earlier
        // passes prove that a below-since drop does not by itself rewrite
        // pagination completeness; the count is surfaced via status/logs.
        assert!(
            sweeps.iter().any(|event| event.complete),
            "at least one complete sweep with a nonzero drop counter must stay complete"
        );
    }

    /// Two rows without a canonical `trade_id` can be two genuinely distinct
    /// fills even when every payload field is identical. The first sweep must
    /// journal both; a later overlapping sweep must suppress both repeats.
    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn identical_ambiguous_trades_are_both_journaled_and_overlap_is_suppressed() {
        let timestamp = super::now_ms() - 1_000;
        let fixture = TradePageFixture::start(serde_json::json!({
            "data": [
                {
                    "asset": "token",
                    "timestamp": timestamp,
                    "price": "0.5",
                    "size": "1",
                    "side": "BUY"
                },
                {
                    "asset": "token",
                    "timestamp": timestamp,
                    "price": "0.5",
                    "size": "1",
                    "side": "BUY"
                }
            ],
            "pagination": {"has_more": false, "next_cursor": null}
        }));
        let client = crate::client::PublicClient::with_base_urls(
            None,
            fixture.url(),
            fixture.url(),
            fixture.url(),
        )
        .expect("fixture client");
        let dir = tempfile::tempdir().expect("tempdir");
        let journal_path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&journal_path, "ambiguous-trades").expect("journal"),
        ));
        let market = test_market("condition-ambiguous");
        let latest_markets = Arc::new(RwLock::new(BTreeMap::from([(
            market.condition_id.clone(),
            market,
        )])));
        let stop = Arc::new(AtomicBool::new(false));
        let event_count = Arc::new(AtomicU64::new(0));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let handle = tokio::spawn(trade_loop(
            client,
            Arc::clone(&writer),
            latest_markets,
            Arc::clone(&stop),
            event_count,
            append_errors,
            Arc::clone(&last_error),
            TradeSweepOptions {
                pause: Duration::from_millis(5),
                workers: 1,
                page_limit: 10,
                max_pages: 5,
                overlap: Duration::from_secs(120),
                requests_per_second: 1_000,
            },
            10_000,
        ));

        tokio::time::sleep(Duration::from_millis(150)).await;
        stop.store(true, Ordering::SeqCst);
        handle.await.expect("trade loop");

        writer.lock().await.finish("test").expect("finish journal");
        let records = crate::journal::read_journal(&journal_path).expect("read journal");
        let journaled = records
            .iter()
            .filter_map(|record| match &record.payload {
                EventPayload::PublicTrade(trade) => Some(trade),
                _ => None,
            })
            .collect::<Vec<_>>();
        assert_eq!(
            journaled.len(),
            2,
            "two rows with an identical payload tuple and no trade_id are distinct fills and both must be journaled, got {}",
            journaled.len()
        );
        assert!(
            journaled.iter().all(|trade| trade.trade_id.is_none()),
            "the fixture must exercise the ambiguous-identity path"
        );
        let sweeps = records
            .iter()
            .filter_map(|record| match &record.payload {
                EventPayload::TradeSweep(event) => Some(event),
                _ => None,
            })
            .collect::<Vec<_>>();
        assert!(
            sweeps
                .iter()
                .any(|event| event.trades_written == 2 && event.ambiguous_identity_rows == 2),
            "the first sweep must report both ambiguous rows as written: {:?}",
            sweeps
                .iter()
                .map(|event| (
                    event.trades_written,
                    event.ambiguous_identity_rows,
                    event.dedup_suppressed
                ))
                .collect::<Vec<_>>()
        );
        assert!(
            sweeps.iter().any(|event| {
                event.trades_written == 0
                    && event.dedup_suppressed == 2
                    && event.ambiguous_identity_rows == 2
            }),
            "a re-swept overlapping window must report exactly two suppressed repeats: {:?}",
            sweeps
                .iter()
                .map(|event| (
                    event.trades_written,
                    event.ambiguous_identity_rows,
                    event.dedup_suppressed
                ))
                .collect::<Vec<_>>()
        );
        assert_eq!(
            sweeps.iter().map(|event| event.trades_written).sum::<u64>(),
            2,
            "the overlapping sweeps must not journal a third copy of either row"
        );
    }

    /// A higher occurrence count in an overlapping window means a genuinely
    /// new same-payload trade was appended. The high-water mark must admit
    /// exactly that new occurrence once, not suppress it forever and not
    /// re-journal it on every later sweep.
    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn a_new_occurrence_in_an_overlapping_window_is_journaled_once() {
        let timestamp = super::now_ms() - 1_000;
        let row = serde_json::json!({
            "asset": "token",
            "timestamp": timestamp,
            "price": "0.5",
            "size": "1",
            "side": "BUY"
        });
        let fixture = TradePageFixture::start_scripted(vec![
            serde_json::json!({
                "data": [row.clone(), row.clone()],
                "pagination": {"has_more": false, "next_cursor": null}
            }),
            serde_json::json!({
                "data": [row.clone(), row.clone(), row],
                "pagination": {"has_more": false, "next_cursor": null}
            }),
        ]);
        let client = crate::client::PublicClient::with_base_urls(
            None,
            fixture.url(),
            fixture.url(),
            fixture.url(),
        )
        .expect("fixture client");
        let dir = tempfile::tempdir().expect("tempdir");
        let journal_path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&journal_path, "ambiguous-growth").expect("journal"),
        ));
        let market = test_market("condition-growth");
        let latest_markets = Arc::new(RwLock::new(BTreeMap::from([(
            market.condition_id.clone(),
            market,
        )])));
        let stop = Arc::new(AtomicBool::new(false));
        let event_count = Arc::new(AtomicU64::new(0));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let handle = tokio::spawn(trade_loop(
            client,
            Arc::clone(&writer),
            latest_markets,
            Arc::clone(&stop),
            event_count,
            append_errors,
            Arc::clone(&last_error),
            TradeSweepOptions {
                pause: Duration::from_millis(5),
                workers: 1,
                page_limit: 10,
                max_pages: 5,
                overlap: Duration::from_secs(120),
                requests_per_second: 1_000,
            },
            10_000,
        ));

        tokio::time::sleep(Duration::from_millis(150)).await;
        stop.store(true, Ordering::SeqCst);
        handle.await.expect("trade loop");

        writer.lock().await.finish("test").expect("finish journal");
        let records = crate::journal::read_journal(&journal_path).expect("read journal");
        let journaled = records
            .iter()
            .filter(|record| matches!(record.payload, EventPayload::PublicTrade(_)))
            .count();
        assert_eq!(
            journaled, 3,
            "two first-sweep occurrences plus one genuinely new third occurrence must be journaled exactly once"
        );
        let sweeps = records
            .iter()
            .filter_map(|record| match &record.payload {
                EventPayload::TradeSweep(event) => Some(event),
                _ => None,
            })
            .collect::<Vec<_>>();
        assert!(
            sweeps.iter().any(|event| {
                event.trades_written == 1
                    && event.dedup_suppressed == 2
                    && event.ambiguous_identity_rows == 3
            }),
            "the first growth sweep must write only occurrence #2 and suppress #0/#1: {:?}",
            sweeps
                .iter()
                .map(|event| (
                    event.trades_written,
                    event.dedup_suppressed,
                    event.ambiguous_identity_rows
                ))
                .collect::<Vec<_>>()
        );
        assert_eq!(
            sweeps.iter().map(|event| event.trades_written).sum::<u64>(),
            3,
            "later re-sweeps of the same three occurrences must not write another copy"
        );
    }

    /// Out-of-scope rows are filtered before `oldest_ts`, but they still have
    /// to be visible to the operator instead of vanishing silently.
    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn out_of_scope_trade_rows_are_surfaced_in_status() {
        let timestamp = super::now_ms() - 1_000;
        let fixture = TradePageFixture::start(serde_json::json!({
            "data": [
                {
                    "asset": "outside-a",
                    "timestamp": timestamp,
                    "price": "0.5",
                    "size": "1",
                    "side": "BUY"
                },
                {
                    "asset": "outside-b",
                    "timestamp": timestamp,
                    "price": "0.5",
                    "size": "1",
                    "side": "BUY"
                },
                {
                    "asset": "token",
                    "timestamp": timestamp,
                    "price": "0.5",
                    "size": "1",
                    "side": "BUY"
                }
            ],
            "pagination": {"has_more": false, "next_cursor": null}
        }));
        let client = crate::client::PublicClient::with_base_urls(
            None,
            fixture.url(),
            fixture.url(),
            fixture.url(),
        )
        .expect("fixture client");
        let dir = tempfile::tempdir().expect("tempdir");
        let journal_path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&journal_path, "out-of-scope-trades").expect("journal"),
        ));
        let market = test_market("condition-scope");
        let latest_markets = Arc::new(RwLock::new(BTreeMap::from([(
            market.condition_id.clone(),
            market,
        )])));
        let stop = Arc::new(AtomicBool::new(false));
        let event_count = Arc::new(AtomicU64::new(0));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let handle = tokio::spawn(trade_loop(
            client,
            Arc::clone(&writer),
            latest_markets,
            Arc::clone(&stop),
            event_count,
            append_errors,
            Arc::clone(&last_error),
            TradeSweepOptions {
                pause: Duration::from_millis(5),
                workers: 1,
                page_limit: 10,
                max_pages: 5,
                overlap: Duration::ZERO,
                requests_per_second: 1_000,
            },
            10_000,
        ));

        tokio::time::sleep(Duration::from_millis(150)).await;
        stop.store(true, Ordering::SeqCst);
        handle.await.expect("trade loop");

        let message = last_error_report(&*last_error.lock().await)
            .expect("out-of-scope rows must leave a diagnostic");
        assert!(
            message.contains("outside the sweep scope"),
            "the diagnostic must explain the out-of-scope rows, got: {message}"
        );
        assert!(
            message.contains('2'),
            "the diagnostic must carry the out-of-scope row count, got: {message}"
        );

        writer.lock().await.finish("test").expect("finish journal");
        let records = crate::journal::read_journal(&journal_path).expect("read journal");
        let sweeps = records
            .iter()
            .filter_map(|record| match &record.payload {
                EventPayload::TradeSweep(event) => Some(event),
                _ => None,
            })
            .collect::<Vec<_>>();
        assert!(
            sweeps.iter().any(|event| event.out_of_scope_rows == 2),
            "the journaled sweep must aggregate the two out-of-scope rows: {:?}",
            sweeps
                .iter()
                .map(|event| event.out_of_scope_rows)
                .collect::<Vec<_>>()
        );
    }

    /// Wire-format only: nonzero counters must survive and zero counters must
    /// be absent so old journal record hashes do not change.
    #[test]
    fn trade_sweep_counters_round_trip_and_zero_values_are_omitted() {
        let event: TradeSweepEvent = serde_json::from_value(serde_json::json!({
            "started_at_ms": 100,
            "ended_at_ms": 220,
            "conditions": 1,
            "succeeded": 1,
            "failed": 0,
            "pages": 1,
            "trades_written": 2,
            "invalid_rows": 0,
            "complete": true,
            "dedup_suppressed": 3,
            "ambiguous_identity_rows": 2,
            "out_of_scope_rows": 4
        }))
        .expect("new counters deserialize");
        let encoded = serde_json::to_value(&event).expect("serialize new counters");
        assert_eq!(encoded["dedup_suppressed"], 3);
        assert_eq!(encoded["ambiguous_identity_rows"], 2);
        assert_eq!(encoded["out_of_scope_rows"], 4);

        let zero: TradeSweepEvent = serde_json::from_value(serde_json::json!({
            "started_at_ms": 100,
            "ended_at_ms": 220,
            "conditions": 1,
            "succeeded": 1,
            "failed": 0,
            "pages": 1,
            "trades_written": 2,
            "invalid_rows": 0,
            "complete": true
        }))
        .expect("legacy record deserializes");
        let encoded = serde_json::to_value(&zero).expect("serialize legacy record");
        assert_eq!(
            serde_json::to_string(&zero).expect("canonical legacy bytes"),
            r#"{"started_at_ms":100,"ended_at_ms":220,"conditions":1,"succeeded":1,"failed":0,"pages":1,"trades_written":2,"invalid_rows":0,"complete":true}"#,
            "all omitted zero fields must leave the canonical legacy bytes unchanged"
        );
        for field in [
            "dedup_suppressed",
            "ambiguous_identity_rows",
            "out_of_scope_rows",
        ] {
            assert!(
                encoded.get(field).is_none(),
                "zero counter {field} must be omitted to preserve old journal hashes, got: {encoded}"
            );
        }
    }

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn sweep_condition_trades_counts_rows_below_since() {
        let fixture = TradePageFixture::start(serde_json::json!({
            "data": [
                {
                    "asset": "token",
                    "timestamp": 20,
                    "price": "0.5",
                    "size": "1",
                    "side": "BUY",
                    "transactionHash": "in-window"
                },
                {
                    "asset": "token",
                    "timestamp": 5,
                    "price": "0.5",
                    "size": "1",
                    "side": "BUY",
                    "transactionHash": "below-since"
                },
                {
                    "asset": "other-token",
                    "timestamp": 5,
                    "price": "0.5",
                    "size": "1",
                    "side": "BUY",
                    "transactionHash": "out-of-scope-token"
                },
                {
                    "asset": "token",
                    "timestamp": 30,
                    "price": "0.5",
                    "size": "1",
                    "side": "SELL",
                    "transactionHash": "in-window-2"
                }
            ],
            "pagination": {"has_more": false, "next_cursor": null}
        }));
        let client = crate::client::PublicClient::with_base_urls(
            None,
            fixture.url(),
            fixture.url(),
            fixture.url(),
        )
        .expect("fixture client");

        let result = sweep_condition_trades(
            client,
            Arc::new(RequestPacer::new(Duration::from_millis(1))),
            Arc::new(AtomicBool::new(false)),
            "condition-count".to_string(),
            BTreeSet::from(["token".to_string()]),
            10_000,
            10_000,
            10,
            5,
        )
        .await
        .expect("sweep");

        assert_eq!(result.pages, 1);
        assert_eq!(result.trades.len(), 2, "in-window trades must be kept");
        assert_eq!(
            result.dropped_below_since_ms, 1,
            "only the in-scope trade below since_ms counts as dropped"
        );
        assert_eq!(
            result.out_of_scope_rows, 1,
            "the other-token row must be counted as out of scope"
        );
        assert_eq!(
            result.out_of_scope_token_ids,
            vec!["other-token".to_string()],
            "the out-of-scope sample must name the skipped token"
        );
        assert!(!result.truncated);
    }

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn sweep_condition_trades_bounds_the_out_of_scope_token_sample() {
        let mut rows = Vec::new();
        for index in 0..12 {
            rows.push(serde_json::json!({
                "asset": format!("outside-{index}"),
                "timestamp": 20,
                "price": "0.5",
                "size": "1",
                "side": "BUY",
                "transactionHash": format!("outside-tx-{index}")
            }));
        }
        rows.push(serde_json::json!({
            "asset": "token",
            "timestamp": 30,
            "price": "0.5",
            "size": "1",
            "side": "BUY",
            "transactionHash": "in-scope-tx"
        }));
        let fixture = TradePageFixture::start(serde_json::json!({
            "data": rows,
            "pagination": {"has_more": false, "next_cursor": null}
        }));
        let client = crate::client::PublicClient::with_base_urls(
            None,
            fixture.url(),
            fixture.url(),
            fixture.url(),
        )
        .expect("fixture client");

        let result = sweep_condition_trades(
            client,
            Arc::new(RequestPacer::new(Duration::from_millis(1))),
            Arc::new(AtomicBool::new(false)),
            "condition-sample".to_string(),
            BTreeSet::from(["token".to_string()]),
            10_000,
            10_000,
            20,
            5,
        )
        .await
        .expect("sweep");

        assert_eq!(result.trades.len(), 1);
        assert_eq!(result.out_of_scope_rows, 12);
        assert_eq!(
            result.out_of_scope_token_ids.len(),
            OUT_OF_SCOPE_TOKEN_SAMPLE_LIMIT,
            "the distinct-token diagnostic sample must stay bounded"
        );
        assert!(result
            .out_of_scope_token_ids
            .iter()
            .all(|token_id| token_id.starts_with("outside-")));
    }

    /// A later pass that hits the per-sweep page cap must not erase the
    /// below-since drop evidence an earlier pass already recorded. This is
    /// deterministic: pass 1 reaches its boundary and drops a late trade,
    /// pass 2 is capped at one page while `has_more` is still true.
    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn a_page_capped_pass_does_not_erase_an_earlier_below_since_drop() {
        let fixture = TradePageFixture::start_scripted(vec![
            serde_json::json!({
                "data": [{
                    "asset": "token",
                    "timestamp": 5,
                    "price": "0.5",
                    "size": "1",
                    "side": "BUY",
                    "transactionHash": "late-trade"
                }],
                "pagination": {"has_more": false, "next_cursor": null}
            }),
            serde_json::json!({
                "data": [{
                    "asset": "token",
                    "timestamp": 20,
                    "price": "0.5",
                    "size": "1",
                    "side": "BUY",
                    "transactionHash": "in-window-trade"
                }],
                "pagination": {"has_more": true, "next_cursor": "page-2"}
            }),
        ]);
        let client = crate::client::PublicClient::with_base_urls(
            None,
            fixture.url(),
            fixture.url(),
            fixture.url(),
        )
        .expect("fixture client");
        let dir = tempfile::tempdir().expect("tempdir");
        let journal_path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&journal_path, "page-cap-session").expect("journal"),
        ));
        let market = test_market("condition-drop");
        let latest_markets = Arc::new(RwLock::new(BTreeMap::from([(
            market.condition_id.clone(),
            market,
        )])));
        let stop = Arc::new(AtomicBool::new(false));
        let event_count = Arc::new(AtomicU64::new(0));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let handle = tokio::spawn(trade_loop(
            client,
            Arc::clone(&writer),
            latest_markets,
            Arc::clone(&stop),
            event_count,
            append_errors,
            Arc::clone(&last_error),
            TradeSweepOptions {
                pause: Duration::from_millis(5),
                workers: 1,
                page_limit: 10,
                // One page per sweep, so the second scripted body (has_more)
                // deterministically hits the cap instead of the boundary.
                max_pages: 1,
                overlap: Duration::ZERO,
                requests_per_second: 1_000,
            },
            10_000,
        ));

        tokio::time::sleep(Duration::from_millis(150)).await;
        stop.store(true, Ordering::SeqCst);
        handle.await.expect("trade loop");

        let message = last_error_report(&*last_error.lock().await)
            .expect("the below-since drop must stay visible in last_error");
        assert!(
            message.contains("below the since_ms checkpoint"),
            "a page-capped pass must not erase the below-since drop evidence, got: {message}"
        );
        assert!(
            message.contains("trade(s)"),
            "the status error must report a dropped-trade count, got: {message}"
        );

        writer.lock().await.finish("test").expect("finish journal");
        let records = crate::journal::read_journal(&journal_path).expect("read journal");
        let sweeps = records
            .iter()
            .filter_map(|record| match &record.payload {
                EventPayload::TradeSweep(event) => Some(event),
                _ => None,
            })
            .collect::<Vec<_>>();
        assert!(
            sweeps.iter().any(|event| event.truncated),
            "the scripted second pass must actually hit the page cap"
        );
        // The status channel is not durable, so the same count must reach the
        // journal. Pass 1 drops exactly one below-since trade.
        assert!(
            sweeps.iter().any(|event| event.dropped_below_since_ms == 1),
            "the journaled sweep record must carry the real below-since drop count, got: {:?}",
            sweeps
                .iter()
                .map(|event| event.dropped_below_since_ms)
                .collect::<Vec<_>>()
        );
    }

    fn test_market(condition_id: &str) -> MarketMetadata {
        MarketMetadata {
            condition_id: condition_id.to_string(),
            event_slug: "event".to_string(),
            slug: "slug".to_string(),
            question: "question".to_string(),
            active: true,
            closed: false,
            accepting_orders: true,
            end_time_ms: None,
            tick_size: Some(Decimal::new(1, 2)),
            min_order_size: Some(Decimal::new(5, 0)),
            neg_risk: None,
            fee_schedule: None,
            outcomes: vec![OutcomeLeg {
                token_id: "token".to_string(),
                outcome_index: 0,
                label: "Yes".to_string(),
            }],
            observed_at_ms: 1,
            source: "test".to_string(),
        }
    }

    fn book_snapshot(token_id: &str) -> BookSnapshot {
        BookSnapshot {
            token_id: token_id.to_string(),
            exchange_ts_ms: 2,
            sequence: Some(1),
            hash: None,
            bids: Vec::new(),
            asks: Vec::new(),
            tick_size: None,
            min_order_size: None,
            market: None,
            neg_risk: None,
            version: None,
            last_trade_price: None,
        }
    }

    fn snapshot_event(token_id: &str) -> ParsedMarketEvent {
        ParsedMarketEvent {
            exchange_ts_ms: 2,
            payload: EventPayload::BookSnapshot(book_snapshot(token_id)),
        }
    }

    #[tokio::test(flavor = "multi_thread", worker_threads = 4)]
    async fn connection_gate_bounds_concurrent_connect_starts() {
        let gate = Arc::new(ConnectGate::new(2, Duration::from_millis(5)));
        let active = Arc::new(AtomicUsize::new(0));
        let observed_max = Arc::new(AtomicUsize::new(0));
        let mut tasks = Vec::new();
        for _ in 0..8 {
            let gate = Arc::clone(&gate);
            let active = Arc::clone(&active);
            let observed_max = Arc::clone(&observed_max);
            tasks.push(tokio::spawn(async move {
                let _permit = gate.acquire().await;
                let current = active.fetch_add(1, AtomicOrdering::SeqCst) + 1;
                observed_max.fetch_max(current, AtomicOrdering::SeqCst);
                tokio::time::sleep(Duration::from_millis(20)).await;
                active.fetch_sub(1, AtomicOrdering::SeqCst);
            }));
        }
        for task in tasks {
            task.await.expect("task");
        }
        assert!(observed_max.load(AtomicOrdering::SeqCst) <= 2);
    }

    #[test]
    fn catalog_absence_is_not_a_lifecycle_observation() {
        let market = test_market("0xcondition");
        let latest = BTreeMap::from([(market.condition_id.clone(), market.clone())]);

        let reconciliation = reconcile_catalog(&latest, &[]);

        assert_eq!(reconciliation.absent_markets.len(), 1);
        assert_eq!(reconciliation.absent_markets[0].0, market.condition_id);
        assert!(reconciliation.metadata_changes.is_empty());
        // A missing row in one catalog poll is a resolution candidate only.
        // It must not rewrite the append-only membership state or stop the
        // live trade sweep for that condition.
        assert!(latest[&market.condition_id].active);
        assert!(!latest[&market.condition_id].closed);
    }

    #[test]
    fn catalog_poll_event_marks_conflicts_and_truncation_incomplete() {
        let market = test_market("0xcatalog");
        let page = crate::catalog::CatalogPage {
            observed_at_ms: 1_000,
            source_sha256: Some("sha".to_string()),
            markets: vec![market],
            conflicting_conditions: vec!["0xbad: malformed row".to_string()],
            pagination: crate::catalog::CatalogPagination::Keyset,
        };
        let conflicted = catalog_poll_event(&page, 1_000, false);
        assert!(!conflicted.complete);
        assert_eq!(conflicted.conflicting_conditions, 1);
        assert_eq!(conflicted.admitted_markets, 1);
        assert_eq!(conflicted.admitted_legs, 1);

        let clean_page = crate::catalog::CatalogPage {
            conflicting_conditions: Vec::new(),
            ..page
        };
        let truncated = catalog_poll_event(&clean_page, 1_000, true);
        assert!(!truncated.complete);
        assert!(truncated.truncated);
        assert!(catalog_poll_event(&clean_page, 1_000, false).complete);

        let empty_page = crate::catalog::CatalogPage {
            markets: Vec::new(),
            conflicting_conditions: Vec::new(),
            ..clean_page.clone()
        };
        assert!(
            !catalog_poll_event(&empty_page, 1_000, false).complete,
            "a periodic empty catalog page cannot prove the active universe"
        );

        let fallback_page = crate::catalog::CatalogPage {
            pagination: crate::catalog::CatalogPagination::OffsetFallback,
            ..clean_page
        };
        let fallback = catalog_poll_event(&fallback_page, 1_000, false);
        assert!(
            !fallback.complete,
            "offset pagination is an availability fallback, not completeness proof"
        );
        assert_eq!(fallback.pagination.as_deref(), Some("offset_fallback"));
    }

    #[test]
    fn failed_catalog_poll_is_incomplete_and_carries_the_error() {
        let failed = failed_catalog_poll_event(1_234, "catalog timeout".to_string());
        assert!(!failed.complete);
        assert_eq!(failed.observed_at_ms, 1_234);
        assert_eq!(failed.admitted_markets, 0);
        assert_eq!(failed.admitted_legs, 0);
        assert_eq!(failed.error.as_deref(), Some("catalog timeout"));
    }

    #[test]
    fn a_catalog_page_cannot_be_complete_when_membership_admission_failed() {
        let market = test_market("0xcatalog");
        let page = crate::catalog::CatalogPage {
            observed_at_ms: 1_000,
            source_sha256: Some("sha".to_string()),
            markets: vec![market],
            conflicting_conditions: Vec::new(),
            pagination: crate::catalog::CatalogPagination::Keyset,
        };
        let admitted = super::catalog_poll_event_after_membership(
            &super::CatalogMembershipCommit::Unchanged,
            &page,
            1_000,
            false,
        );
        assert!(admitted.complete);
        let failed = super::catalog_poll_event_after_membership(
            &super::CatalogMembershipCommit::Failed,
            &page,
            1_000,
            false,
        );
        assert!(
            !failed.complete,
            "a page whose membership admission failed must never be complete catalog evidence"
        );
        assert_eq!(failed.admitted_markets, 0);
        assert_eq!(failed.admitted_legs, 0);
        assert!(failed
            .error
            .as_deref()
            .is_some_and(|error| error.contains("membership admission failed")));
    }

    #[test]
    fn outcome_token_change_is_a_catalog_metadata_change() {
        let previous = test_market("0xoutcome");
        let latest = BTreeMap::from([(previous.condition_id.clone(), previous)]);
        let mut changed = test_market("0xoutcome");
        changed.outcomes[0].token_id = "new-token".to_string();

        let reconciliation = reconcile_catalog(&latest, &[changed]);

        assert_eq!(reconciliation.metadata_changes.len(), 1);
        assert_eq!(
            reconciliation.metadata_changes[0].outcomes[0].token_id,
            "new-token"
        );
    }

    #[test]
    fn a_closed_market_present_in_catalog_remains_a_resolution_candidate() {
        let mut market = test_market("0xclosed-present");
        market.active = false;
        market.closed = true;
        market.accepting_orders = false;
        let latest = BTreeMap::new();

        let reconciliation = reconcile_catalog(&latest, &[market]);

        assert!(reconciliation.absent_markets.is_empty());
        assert_eq!(reconciliation.closed_present_markets.len(), 1);
        assert_eq!(
            reconciliation.closed_present_markets[0].condition_id,
            "0xclosed-present"
        );
    }

    #[test]
    fn known_metadata_fills_missing_tick_and_min_size_without_network() {
        let mut previous = test_market("0xknown");
        previous.tick_size = Some(Decimal::new(5, 3));
        previous.min_order_size = Some(Decimal::new(10, 0));
        let known = BTreeMap::from([(previous.condition_id.clone(), previous)]);
        let mut market = test_market("0xknown");
        market.tick_size = None;
        market.min_order_size = None;
        fill_missing_metadata_from_known(&mut market, &known);
        assert_eq!(market.tick_size, Some(Decimal::new(5, 3)));
        assert_eq!(market.min_order_size, Some(Decimal::new(10, 0)));
    }

    #[test]
    fn settled_condition_is_emitted_once_and_not_requeued() {
        let market = test_market("0xsettled");
        let mut settled = std::collections::BTreeSet::new();
        let mut pending = BTreeMap::new();
        queue_resolution_candidate(&mut pending, &settled, &market);
        assert!(pending.contains_key("0xsettled"));
        assert!(mark_settled(&mut settled, "0xsettled"));
        assert!(!mark_settled(&mut settled, "0xsettled"));
        pending.remove("0xsettled");
        queue_resolution_candidate(&mut pending, &settled, &market);
        assert!(!pending.contains_key("0xsettled"));
    }

    #[test]
    fn resolution_must_match_the_admitted_token_set() {
        let market = MarketMetadata {
            condition_id: "0xcondition".to_string(),
            event_slug: "event".to_string(),
            slug: "slug".to_string(),
            question: "question".to_string(),
            active: true,
            closed: false,
            accepting_orders: true,
            end_time_ms: None,
            tick_size: Some(Decimal::new(1, 2)),
            min_order_size: Some(Decimal::new(5, 0)),
            neg_risk: None,
            fee_schedule: None,
            outcomes: vec![
                OutcomeLeg {
                    token_id: "yes".to_string(),
                    outcome_index: 0,
                    label: "Yes".to_string(),
                },
                OutcomeLeg {
                    token_id: "no".to_string(),
                    outcome_index: 1,
                    label: "No".to_string(),
                },
            ],
            observed_at_ms: 1,
            source: "test".to_string(),
        };
        let matching = GammaMarketResolution {
            condition_id: "0xcondition".to_string(),
            closed: true,
            closed_time_ms: Some(2),
            uma_resolution_status: Some("resolved".to_string()),
            outcomes: vec![
                GammaResolutionOutcome {
                    token_id: "yes".to_string(),
                    label: "Yes".to_string(),
                    price: Some(Decimal::ZERO),
                },
                GammaResolutionOutcome {
                    token_id: "no".to_string(),
                    label: "No".to_string(),
                    price: Some(Decimal::ONE),
                },
            ],
            winning_token_id: Some("no".to_string()),
            exact_settlement: true,
        };
        assert!(resolution_matches_market(&matching, &market));
        let mismatched = GammaMarketResolution {
            outcomes: vec![GammaResolutionOutcome {
                token_id: "other".to_string(),
                label: "Other".to_string(),
                price: Some(Decimal::ONE),
            }],
            winning_token_id: Some("other".to_string()),
            ..matching
        };
        assert!(!resolution_matches_market(&mismatched, &market));
    }
    #[test]
    fn shard_event_filter_drops_assets_outside_its_subscription() {
        let tokens: HashSet<&str> = ["token-a", "token-b"].into_iter().collect();
        let outside = EventPayload::BookDelta(BookDelta {
            token_id: "token-c".to_string(),
            exchange_ts_ms: 1,
            sequence: None,
            hash: None,
            best_bid: None,
            best_ask: None,
            changes: Vec::new(),
        });
        assert!(!event_is_for_shard(&outside, &tokens));
        let inside = EventPayload::BookDelta(BookDelta {
            token_id: "token-a".to_string(),
            exchange_ts_ms: 1,
            sequence: None,
            hash: None,
            best_bid: None,
            best_ask: None,
            changes: Vec::new(),
        });
        assert!(event_is_for_shard(&inside, &tokens));
        let heartbeat = EventPayload::Heartbeat(Heartbeat {
            received_at_ms: 1,
            registered_tokens: 1,
            ready_tokens: 1,
        });
        assert!(event_is_for_shard(&heartbeat, &tokens));
    }
    #[cfg(unix)]
    #[tokio::test]
    async fn failed_lifecycle_append_does_not_mark_the_condition_terminal() {
        use super::{append_condition_lifecycle, ConditionLifecycleState};

        let event = LifecycleEvent {
            condition_id: "0xcondition".to_string(),
            state: LifecycleState::Closed,
            exchange_ts_ms: 100,
            source: "test".to_string(),
        };
        let (_fifo_guard, _broken_dir, broken) = broken_pipe_journal_writer();
        let broken = Arc::new(Mutex::new(broken));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let states = Arc::new(Mutex::new(BTreeMap::new()));
        assert!(append_condition_lifecycle(
            &broken,
            &append_errors,
            &last_error,
            &states,
            "lifecycle append",
            event.clone(),
            101,
            None,
            1,
        )
        .await
        .is_err());
        assert!(
            states.lock().await.is_empty(),
            "a failed append must not mark the condition terminal"
        );

        let dir = tempfile::tempdir().expect("tempdir");
        let writer =
            JournalWriter::create(&dir.path().join("lifecycle-retry.jsonl"), "lifecycle-retry")
                .expect("writer");
        let writer = Arc::new(Mutex::new(writer));
        let sequence = append_condition_lifecycle(
            &writer,
            &append_errors,
            &last_error,
            &states,
            "lifecycle retry",
            event,
            101,
            None,
            1,
        )
        .await
        .expect("retry append");
        let sequence = sequence.expect("new lifecycle record must have a journal sequence");
        assert!(sequence > 0);
        assert_eq!(
            states.lock().await.get("0xcondition"),
            Some(&ConditionLifecycleState {
                journal_sequence: sequence,
                terminal: true,
                terminal_at_ms: Some(100),
                latest_exchange_ts_ms: 100,
            })
        );
    }

    #[test]
    fn resolution_batches_rotate_past_unresolved_conditions() {
        let pending = ["a", "b", "c", "d", "e"]
            .into_iter()
            .map(|condition_id| {
                (
                    condition_id.to_string(),
                    test_market(&format!("0x{condition_id}")),
                )
            })
            .collect::<BTreeMap<_, _>>();
        let settled = BTreeSet::new();
        let ids = |batch: Vec<(String, MarketMetadata)>| {
            batch.into_iter().map(|(id, _)| id).collect::<Vec<_>>()
        };
        assert_eq!(
            ids(select_resolution_batch(&pending, &settled, None, 2)),
            vec!["a", "b"]
        );
        assert_eq!(
            ids(select_resolution_batch(&pending, &settled, Some("b"), 2)),
            vec!["c", "d"]
        );
        assert_eq!(
            ids(select_resolution_batch(&pending, &settled, Some("d"), 2)),
            vec!["e", "a"]
        );
        assert_eq!(
            ids(select_resolution_batch(&pending, &settled, Some("e"), 2)),
            vec!["a", "b"]
        );
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn failed_gap_append_still_clears_the_disconnected_token_from_readiness() {
        let (_fifo_guard, _dir, writer) = broken_pipe_journal_writer();
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let token = "token-gap".to_string();
        let tokens = vec![token.clone()];
        let ready_tokens = Arc::new(tokio::sync::RwLock::new(BTreeSet::from([token.clone()])));
        let event_count = Arc::new(AtomicU64::new(0));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));

        append_gaps(
            &writer,
            0,
            1,
            &tokens,
            "disconnected",
            &event_count,
            &ready_tokens,
            &append_errors,
            &last_error,
        )
        .await;

        assert!(
            !ready_tokens.read().await.contains(&token),
            "a disconnected token cannot remain advertised as ready merely because the gap journal append failed"
        );
        assert_eq!(
            event_count.load(AtomicOrdering::SeqCst),
            0,
            "a failed gap append is not a written event"
        );
    }

    #[tokio::test]
    async fn settled_condition_is_not_reactivated_by_a_stale_catalog_row() {
        let dir = tempfile::tempdir().expect("tempdir");
        let path = dir.path().join("settled-reactivation.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&path, "settled-reactivation").expect("journal"),
        ));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let condition_lifecycle = Arc::new(Mutex::new(BTreeMap::new()));
        let mut previous = test_market("0xsettled");
        previous.active = false;
        previous.closed = true;
        let mut next = previous.clone();
        next.active = true;
        next.closed = false;
        let latest_markets = Arc::new(RwLock::new(BTreeMap::from([(
            previous.condition_id.clone(),
            previous,
        )])));
        let reconciliation = {
            let latest = latest_markets.read().await;
            reconcile_catalog(&latest, std::slice::from_ref(&next))
        };
        assert_eq!(reconciliation.reactivated_markets.len(), 1);
        let settled = Arc::new(Mutex::new(BTreeSet::from([next.condition_id.clone()])));

        commit_catalog_reconciliation(
            &writer,
            &append_errors,
            &last_error,
            &settled,
            &condition_lifecycle,
            &latest_markets,
            std::slice::from_ref(&next),
            &reconciliation,
            2,
            &event_count,
        )
        .await;
        writer.lock().await.finish("test").expect("finish");
        let records = crate::journal::JournalReader::open(&path)
            .expect("open journal")
            .collect::<Result<Vec<_>, _>>()
            .expect("read journal");
        assert!(
            !records.iter().any(|record| matches!(
                record.payload,
                EventPayload::Lifecycle(ref event)
                    if event.condition_id == "0xsettled"
                        && event.state == LifecycleState::Active
            )),
            "an exact-settled condition must not be reopened by a stale catalog row"
        );
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn failed_gap_append_is_counted_and_surfaced() {
        let (_fifo_guard, _dir, writer) = broken_pipe_journal_writer();
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let token = "token-gap".to_string();
        let tokens = vec![token.clone()];
        let ready_tokens = Arc::new(tokio::sync::RwLock::new(BTreeSet::from([token])));
        let event_count = Arc::new(AtomicU64::new(0));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));

        append_gaps(
            &writer,
            0,
            1,
            &tokens,
            "disconnected",
            &event_count,
            &ready_tokens,
            &append_errors,
            &last_error,
        )
        .await;

        assert_eq!(
            append_errors.load(AtomicOrdering::SeqCst),
            1,
            "a failed gap append must increment the shared counter"
        );
        assert!(
            last_error_report(&*last_error.lock().await)
                .as_deref()
                .is_some_and(|message| message.contains("gap append")),
            "a failed gap append must surface a useful last_error"
        );
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn failed_metadata_append_does_not_advance_latest_markets() {
        let previous = test_market("0xmetadata");
        let mut next = previous.clone();
        next.tick_size = Some(Decimal::new(5, 3));
        let latest_markets = Arc::new(tokio::sync::RwLock::new(BTreeMap::from([(
            previous.condition_id.clone(),
            previous.clone(),
        )])));
        let reconciliation = {
            let latest = latest_markets.read().await;
            reconcile_catalog(&latest, std::slice::from_ref(&next))
        };
        assert_eq!(reconciliation.metadata_changes.len(), 1);

        let (_fifo_guard, _dir, writer) = broken_pipe_journal_writer();
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));
        let condition_lifecycle = Arc::new(tokio::sync::Mutex::new(BTreeMap::new()));

        commit_catalog_reconciliation(
            &writer,
            &append_errors,
            &last_error,
            &Arc::new(tokio::sync::Mutex::new(BTreeSet::new())),
            &condition_lifecycle,
            &latest_markets,
            std::slice::from_ref(&next),
            &reconciliation,
            2,
            &event_count,
        )
        .await;

        assert_eq!(
            latest_markets
                .read()
                .await
                .get(&previous.condition_id)
                .and_then(|market| market.tick_size),
            previous.tick_size,
            "a failed metadata append must leave the previous market value in place"
        );
        assert_eq!(append_errors.load(AtomicOrdering::SeqCst), 1);
        assert_eq!(event_count.load(AtomicOrdering::SeqCst), 0);
        assert!(
            last_error_report(&*last_error.lock().await)
                .as_deref()
                .is_some_and(|message| message.contains("metadata append")),
            "a failed metadata append must surface a useful last_error"
        );
        let retry = {
            let latest = latest_markets.read().await;
            reconcile_catalog(&latest, std::slice::from_ref(&next))
        };
        assert_eq!(
            retry.metadata_changes.len(),
            1,
            "the next catalog poll must still see the uncommitted metadata change"
        );
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn failed_snapshot_append_does_not_mark_the_token_ready() {
        let (_fifo_guard, _dir, writer) = broken_pipe_journal_writer();
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let ready_tokens = Arc::new(tokio::sync::RwLock::new(BTreeSet::new()));
        let event_count = Arc::new(AtomicU64::new(0));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));
        let token_activity = Arc::new(tokio::sync::Mutex::new(TokenActivity::new()));

        let appended = append_market_event(
            &writer,
            &ready_tokens,
            &event_count,
            &append_errors,
            &last_error,
            3,
            4,
            5,
            snapshot_event("token-snapshot"),
            &token_activity,
        )
        .await;

        assert!(!appended);
        assert!(ready_tokens.read().await.is_empty());
        assert_eq!(event_count.load(AtomicOrdering::SeqCst), 0);
        assert_eq!(append_errors.load(AtomicOrdering::SeqCst), 1);
        assert!(
            last_error_report(&*last_error.lock().await)
                .as_deref()
                .is_some_and(|message| message.contains("append")),
            "a failed websocket append must surface a useful last_error"
        );
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn successful_snapshot_append_counts_the_event_and_marks_ready() {
        let dir = tempfile::tempdir().expect("tempdir");
        let writer = JournalWriter::create(&dir.path().join("events.jsonl"), "successful-append")
            .expect("writer");
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let ready_tokens = Arc::new(tokio::sync::RwLock::new(BTreeSet::new()));
        let event_count = Arc::new(AtomicU64::new(0));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));
        let token_activity = Arc::new(tokio::sync::Mutex::new(TokenActivity::new()));

        let appended = append_market_event(
            &writer,
            &ready_tokens,
            &event_count,
            &append_errors,
            &last_error,
            3,
            4,
            5,
            snapshot_event("token-snapshot"),
            &token_activity,
        )
        .await;

        assert!(appended);
        assert!(ready_tokens.read().await.contains("token-snapshot"));
        assert_eq!(event_count.load(AtomicOrdering::SeqCst), 1);
        assert_eq!(append_errors.load(AtomicOrdering::SeqCst), 0);
        assert!(last_error_report(&*last_error.lock().await).is_none());
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn checked_append_failure_is_counted_and_surfaced() {
        let (_fifo_guard, _dir, writer) = broken_pipe_journal_writer();
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let append_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));

        let result = append_checked(
            &writer,
            &append_errors,
            &last_error,
            "heartbeat append",
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 1,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            1,
            1,
            None,
            0,
        )
        .await;

        assert!(result.is_err());
        assert_eq!(append_errors.load(AtomicOrdering::SeqCst), 1);
        assert!(
            last_error_report(&*last_error.lock().await)
                .as_deref()
                .is_some_and(|message| message.contains("heartbeat append")),
            "a checked append must surface its context and the journal error"
        );
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn failed_reconnect_append_is_not_counted_as_a_written_event() {
        let (_fifo_guard, _dir, writer) = broken_pipe_journal_writer();
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));

        append_reconnect(
            &writer,
            &append_errors,
            &last_error,
            2,
            3,
            "reconnect",
            &event_count,
        )
        .await;

        assert_eq!(append_errors.load(AtomicOrdering::SeqCst), 1);
        assert_eq!(event_count.load(AtomicOrdering::SeqCst), 0);
        assert!(last_error_report(&*last_error.lock().await)
            .as_deref()
            .is_some_and(|message| message.contains("reconnect append")));
    }

    #[test]
    fn periodic_repair_missing_a_ready_token_keeps_it_ready() {
        let dir = tempfile::tempdir().expect("tempdir");
        let mut writer = JournalWriter::create(&dir.path().join("events.jsonl"), "repair-ready")
            .expect("writer");
        let token = "token-already-ready".to_string();
        let mut ready_tokens = BTreeSet::from([token.clone()]);
        let append_errors = AtomicU64::new(0);

        let application = apply_repair_books(
            std::slice::from_ref(&token),
            Vec::new(),
            &mut writer,
            &mut ready_tokens,
            &append_errors,
            1,
            1,
            100,
        );

        assert!(
            ready_tokens.contains(&token),
            "a periodic resync that omits an already-ready WS book must not clear it"
        );
        assert!(
            application.errors.is_empty(),
            "missing books are only errors for tokens that actually need repair: {:?}",
            application.errors
        );
    }

    #[test]
    fn repair_missing_an_unready_token_reports_an_error_and_keeps_it_unready() {
        let dir = tempfile::tempdir().expect("tempdir");
        let mut writer = JournalWriter::create(&dir.path().join("events.jsonl"), "repair-unready")
            .expect("writer");
        let token = "token-needs-repair".to_string();
        let mut ready_tokens = BTreeSet::new();
        let append_errors = AtomicU64::new(0);

        let application = apply_repair_books(
            std::slice::from_ref(&token),
            Vec::new(),
            &mut writer,
            &mut ready_tokens,
            &append_errors,
            1,
            1,
            100,
        );

        assert!(!ready_tokens.contains(&token));
        assert!(
            application
                .errors
                .iter()
                .any(|error| error.contains("missing requested books")),
            "missing repair for an unready token must stay a visible failure: {:?}",
            application.errors
        );
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn failed_repair_snapshot_append_keeps_the_book_unready() {
        let (_fifo_guard, _dir, writer) = broken_pipe_journal_writer();
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let ready_tokens = Arc::new(tokio::sync::RwLock::new(BTreeSet::new()));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));

        let appended = append_repair_snapshot(
            &writer,
            &event_count,
            &ready_tokens,
            &append_errors,
            &last_error,
            2,
            3,
            4,
            book_snapshot("token-repair"),
        )
        .await;

        assert!(!appended);
        assert!(ready_tokens.read().await.is_empty());
        assert_eq!(event_count.load(AtomicOrdering::SeqCst), 0);
        assert_eq!(append_errors.load(AtomicOrdering::SeqCst), 1);
        assert!(last_error_report(&*last_error.lock().await)
            .as_deref()
            .is_some_and(|message| message.contains("REST repair snapshot append")));
    }

    #[cfg(unix)]
    fn drain_broken_pipe_after_writer(
        dir: &tempfile::TempDir,
        writer: Arc<tokio::sync::Mutex<JournalWriter>>,
    ) -> Vec<u8> {
        use std::fs::File;
        use std::io::Read;
        use std::sync::mpsc;
        use std::thread;

        let path = dir.path().join("events.jsonl");
        let (opened_tx, opened_rx) = mpsc::channel();
        let reader = thread::spawn(move || {
            let mut file = File::open(path).expect("open fifo reader");
            opened_tx.send(()).expect("signal reader open");
            let mut bytes = Vec::new();
            file.read_to_end(&mut bytes).expect("read fifo bytes");
            bytes
        });
        opened_rx.recv().expect("wait for reader");
        drop(writer);
        reader.join().expect("join fifo reader")
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn failed_trade_append_does_not_mark_the_trade_seen_or_write_a_record() {
        let (_fifo_guard, dir, writer) = broken_pipe_journal_writer();
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));
        let mut seen = HashSet::new();
        let mut seen_order = VecDeque::new();
        let trade = test_public_trade();
        let key = trade_identity_key(&trade);

        let result = append_trade_once(
            &writer,
            &append_errors,
            &last_error,
            &mut seen,
            &mut seen_order,
            &event_count,
            trade,
            key.clone(),
            true,
        )
        .await;

        assert!(
            result.is_err(),
            "a failed journal append must report failure"
        );
        assert!(
            !seen.contains(&key),
            "a trade whose append failed must remain eligible for retry"
        );
        assert!(
            seen_order.iter().all(|(_, seen_key)| seen_key != &key),
            "a trade whose append failed must not enter the dedup order"
        );
        assert!(seen_order.is_empty());
        assert_eq!(event_count.load(AtomicOrdering::SeqCst), 0);
        assert_eq!(append_errors.load(AtomicOrdering::SeqCst), 1);
        assert!(
            last_error_report(&*last_error.lock().await)
                .as_deref()
                .is_some_and(|message| message.contains("trade journal append")),
            "the failed trade append must surface a useful last_error"
        );
        assert_eq!(writer.lock().await.acknowledged_records(), 0);
        let journal_bytes = drain_broken_pipe_after_writer(&dir, writer);
        assert!(
            journal_bytes.is_empty(),
            "a failed trade append must not leave a journal record"
        );
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn distinct_canonical_trade_ids_with_identical_payloads_are_both_journaled() {
        let dir = tempfile::tempdir().expect("tempdir");
        let path = dir.path().join("events.jsonl");
        let writer = JournalWriter::create(&path, "trade-canonical-ids").expect("writer");
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));
        let mut seen = HashSet::new();
        let mut seen_order = VecDeque::new();
        let first_trade = test_public_trade();
        let mut second_trade = first_trade.clone();
        second_trade.trade_id = Some("trade-2".to_string());
        let first_key = trade_identity_key(&first_trade);
        let second_key = trade_identity_key(&second_trade);
        assert_ne!(first_key, second_key);

        assert!(append_trade_once(
            &writer,
            &append_errors,
            &last_error,
            &mut seen,
            &mut seen_order,
            &event_count,
            first_trade,
            first_key,
            true,
        )
        .await
        .expect("first canonical trade"));
        assert!(append_trade_once(
            &writer,
            &append_errors,
            &last_error,
            &mut seen,
            &mut seen_order,
            &event_count,
            second_trade,
            second_key,
            true,
        )
        .await
        .expect("second canonical trade"));
        assert_eq!(event_count.load(AtomicOrdering::SeqCst), 2);
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn successful_trade_append_marks_seen_once_and_suppresses_the_duplicate() {
        let dir = tempfile::tempdir().expect("tempdir");
        let path = dir.path().join("events.jsonl");
        let writer = JournalWriter::create(&path, "trade-success").expect("create journal writer");
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));
        let mut seen = HashSet::new();
        let mut seen_order = VecDeque::new();
        let trade = test_public_trade();
        let key = trade_identity_key(&trade);

        let first = append_trade_once(
            &writer,
            &append_errors,
            &last_error,
            &mut seen,
            &mut seen_order,
            &event_count,
            trade.clone(),
            key.clone(),
            true,
        )
        .await;
        let duplicate = append_trade_once(
            &writer,
            &append_errors,
            &last_error,
            &mut seen,
            &mut seen_order,
            &event_count,
            trade.clone(),
            key.clone(),
            true,
        )
        .await;

        assert!(first.expect("first trade append"));
        assert!(!duplicate.expect("duplicate trade append"));
        assert_eq!(seen.len(), 1);
        assert!(seen.contains(&key));
        assert_eq!(
            seen_order,
            VecDeque::from([(trade.exchange_ts_ms, key.clone())]),
            "a successful trade must be recorded in dedup order exactly once"
        );
        assert_eq!(event_count.load(AtomicOrdering::SeqCst), 1);
        assert_eq!(append_errors.load(AtomicOrdering::SeqCst), 0);
        assert!(last_error_report(&*last_error.lock().await).is_none());
        assert_eq!(writer.lock().await.acknowledged_records(), 1);

        let records = JournalReader::open(&path)
            .expect("open journal")
            .collect::<Result<Vec<_>, _>>()
            .expect("read journal records");
        assert_eq!(
            records.len(),
            1,
            "the duplicate trade must not append a second journal record"
        );
        assert_eq!(records[0].payload, EventPayload::PublicTrade(trade));
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn failed_catalog_membership_append_rolls_back_and_returns_no_shard_tokens() {
        let active_market = test_market("0xactive");
        let mut membership = MembershipJournal::new("catalog-membership", 1);
        assert!(membership
            .append(
                1,
                Some(1),
                Some("initial".to_string()),
                MembershipReason::Startup,
                vec![active_market.clone()],
            )
            .expect("initial membership append")
            .is_some());
        let before = membership.clone();
        let mut new_market = test_market("0xnew");
        new_market.outcomes = vec![
            OutcomeLeg {
                token_id: "token".to_string(),
                outcome_index: 0,
                label: "Yes".to_string(),
            },
            OutcomeLeg {
                token_id: "token-new".to_string(),
                outcome_index: 1,
                label: "No".to_string(),
            },
        ];
        let active = BTreeSet::from(["token".to_string()]);
        let (_fifo_guard, dir, writer) = broken_pipe_journal_writer();
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));

        let commit = commit_catalog_membership(
            &writer,
            &append_errors,
            &last_error,
            &event_count,
            &mut membership,
            before.clone(),
            2,
            Some("catalog-sha".to_string()),
            vec![active_market, new_market],
            &active,
        )
        .await;

        assert_eq!(
            commit,
            CatalogMembershipCommit::Failed,
            "a failed membership append must be distinguishable from an unchanged page"
        );
        assert_eq!(
            membership.epochs(),
            before.epochs(),
            "a failed membership journal append must restore the in-memory epochs"
        );
        assert_eq!(membership.tokens_at(2), before.tokens_at(2));
        assert!(
            !membership
                .conditions_at(2)
                .iter()
                .any(|condition| condition == "0xnew"),
            "a condition whose membership append failed must not appear in membership state"
        );
        assert_eq!(event_count.load(AtomicOrdering::SeqCst), 0);
        assert_eq!(append_errors.load(AtomicOrdering::SeqCst), 1);
        assert!(
            last_error_report(&*last_error.lock().await)
                .as_deref()
                .is_some_and(|message| message.contains("catalog membership append")),
            "the failed membership append must surface a useful last_error"
        );
        assert_eq!(writer.lock().await.acknowledged_records(), 0);
        let journal_bytes = drain_broken_pipe_after_writer(&dir, writer);
        assert!(
            journal_bytes.is_empty(),
            "a condition whose membership append failed must not appear in the journal"
        );
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn successful_catalog_membership_append_advances_once_and_excludes_active_tokens() {
        let active_market = test_market("0xactive");
        let mut membership = MembershipJournal::new("catalog-membership", 1);
        assert!(membership
            .append(
                1,
                Some(1),
                Some("initial".to_string()),
                MembershipReason::Startup,
                vec![active_market.clone()],
            )
            .expect("initial membership append")
            .is_some());
        let before = membership.clone();
        let mut new_market = test_market("0xnew");
        new_market.outcomes = vec![
            OutcomeLeg {
                token_id: "token".to_string(),
                outcome_index: 0,
                label: "Yes".to_string(),
            },
            OutcomeLeg {
                token_id: "token-new".to_string(),
                outcome_index: 1,
                label: "No".to_string(),
            },
        ];
        let active = BTreeSet::from(["token".to_string()]);
        let dir = tempfile::tempdir().expect("tempdir");
        let path = dir.path().join("events.jsonl");
        let writer =
            JournalWriter::create(&path, "catalog-membership").expect("create journal writer");
        let writer = Arc::new(tokio::sync::Mutex::new(writer));
        let append_errors = Arc::new(AtomicU64::new(0));
        let event_count = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(tokio::sync::Mutex::new(VecDeque::new()));

        let commit = commit_catalog_membership(
            &writer,
            &append_errors,
            &last_error,
            &event_count,
            &mut membership,
            before,
            2,
            Some("catalog-sha".to_string()),
            vec![active_market, new_market.clone()],
            &active,
        )
        .await;
        let CatalogMembershipCommit::Admitted {
            membership_tokens,
            new_tokens,
        } = commit
        else {
            panic!("expected a committed membership epoch, got {commit:?}");
        };

        assert_eq!(
            membership_tokens,
            BTreeSet::from(["token".to_string(), "token-new".to_string()]),
            "the epoch must report every membership token, not only the subscription delta"
        );
        assert_eq!(
            new_tokens,
            BTreeSet::from(["token-new".to_string()]),
            "only legs absent from the active shard set may be returned"
        );
        assert_eq!(
            membership.epochs().len(),
            2,
            "one catalog update must advance membership by exactly one epoch"
        );
        assert_eq!(membership.epochs()[1].markets, vec![new_market]);
        assert_eq!(event_count.load(AtomicOrdering::SeqCst), 1);
        assert_eq!(append_errors.load(AtomicOrdering::SeqCst), 0);
        assert!(last_error_report(&*last_error.lock().await).is_none());
        assert_eq!(writer.lock().await.acknowledged_records(), 1);

        let records = JournalReader::open(&path)
            .expect("open journal")
            .collect::<Result<Vec<_>, _>>()
            .expect("read journal records");
        assert_eq!(records.len(), 1);
        let EventPayload::Membership(epoch) = &records[0].payload else {
            panic!("expected a membership journal record");
        };
        assert_eq!(epoch.markets.len(), 1);
        assert_eq!(epoch.markets[0].condition_id, "0xnew");
    }

    #[test]
    fn catalog_resolution_queue_consumes_absent_closed_present_open_and_settled_markets() {
        let absent = test_market("0xabsent");
        let mut closed_present = test_market("0xclosed-present");
        closed_present.active = false;
        closed_present.closed = true;
        closed_present.accepting_orders = false;
        let open_present = test_market("0xopen-present");
        let mut settled_present = test_market("0xsettled-present");
        settled_present.closed = true;
        settled_present.accepting_orders = false;
        let latest = BTreeMap::from([(absent.condition_id.clone(), absent.clone())]);
        let page_markets = vec![
            closed_present.clone(),
            open_present.clone(),
            settled_present.clone(),
        ];
        let reconciliation = reconcile_catalog(&latest, &page_markets);
        let settled = BTreeSet::from(["0xsettled-present".to_string()]);
        let mut pending =
            BTreeMap::from([(open_present.condition_id.clone(), open_present.clone())]);

        queue_catalog_resolution_candidates(&mut pending, &settled, &reconciliation, &page_markets);

        assert!(
            pending.contains_key("0xabsent"),
            "an absent catalog market must become a resolution candidate"
        );
        assert!(
            pending.contains_key("0xclosed-present"),
            "a closed market present in the catalog page must become a resolution candidate"
        );
        assert!(
            !pending.contains_key("0xopen-present"),
            "an open market present in the current page must clear its stale candidate"
        );
        assert!(
            !pending.contains_key("0xsettled-present"),
            "an already-settled condition must not be requeued"
        );
        assert_eq!(pending.len(), 2);
    }

    /// A shard whose frames keep arriving far later than their exchange
    /// timestamp is in a backlog state that never clears on its own (ADR-068).
    /// The watchdog must drop that connection, journal a named gap, and
    /// reconnect, instead of letting the backlog distort receive-time replay.
    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn a_backlogged_websocket_is_reconnected_by_the_latency_watchdog() {
        use futures_util::{SinkExt, StreamExt};
        use tokio_tungstenite::tungstenite::Message;

        let listener = tokio::net::TcpListener::bind("127.0.0.1:0")
            .await
            .expect("bind websocket fixture");
        let address = listener.local_addr().expect("fixture address");
        let server = tokio::spawn(async move {
            let mut connections = 0usize;
            while let Ok((stream, _)) = listener.accept().await {
                connections += 1;
                let Ok(mut socket) = tokio_tungstenite::accept_async(stream).await else {
                    continue;
                };
                match socket.next().await {
                    Some(Ok(Message::Text(_))) => {}
                    _ => continue,
                }
                // First connection: every frame claims to be 20 s old, so the
                // watchdog sees a sustained backlog. Second connection: frames
                // are fresh, so the shard stays attached.
                let lag_ms: i64 = if connections == 1 { 20_000 } else { 0 };
                // The initial dump uses the book's last-change timestamp,
                // which is old on a quiet book; it must not trip the watchdog.
                let dump = serde_json::json!([{
                    "event_type": "book",
                    "asset_id": "token-1",
                    "timestamp": (crate::collector::now_ms() - 3_600_000).to_string(),
                    "bids": [{"price": "0.49", "size": "5"}],
                    "asks": [{"price": "0.51", "size": "5"}],
                    "hash": "dump-hash",
                }]);
                let _ = socket
                    .send(Message::Binary(dump.to_string().into_bytes().into()))
                    .await;
                for i in 0..200u64 {
                    let now = crate::collector::now_ms();
                    // Live wire shape: one JSON object per price_change,
                    // delivered as a binary websocket frame, with the
                    // timestamp as a string of milliseconds.
                    let frame = serde_json::json!({
                        "event_type": "price_change",
                        "market": "0xmarket",
                        "timestamp": (now - lag_ms).to_string(),
                        "price_changes": [{
                            "asset_id": "token-1",
                            "price": "0.50",
                            "size": "10",
                            "side": "BUY",
                            "hash": format!("hash-{i}"),
                            "best_bid": "0.50",
                            "best_ask": "0.52",
                        }],
                    });
                    // The public feed sends JSON as binary frames; use the
                    // same framing so the test covers the live path.
                    if socket
                        .send(Message::Binary(frame.to_string().into_bytes().into()))
                        .await
                        .is_err()
                    {
                        break;
                    }
                    tokio::time::sleep(Duration::from_millis(20)).await;
                }
                let _ = socket.close(None).await;
            }
        });

        // A local CLOB mock answers /books immediately with an empty page, so
        // the post-reconnect repair finishes at once instead of waiting on
        // connection-refused retries against a closed port.
        let clob_listener = tokio::net::TcpListener::bind("127.0.0.1:0")
            .await
            .expect("bind clob mock");
        let clob_address = clob_listener.local_addr().expect("clob mock address");
        let clob_mock = tokio::spawn(async move {
            while let Ok((mut stream, _)) = clob_listener.accept().await {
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
            }
        });

        let dir = tempfile::tempdir().expect("tempdir");
        let journal_path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&journal_path, "latency-watchdog").expect("journal"),
        ));
        let stop = Arc::new(AtomicBool::new(false));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let runtime = ShardRuntime {
            ws_url: format!("ws://{address}"),
            proxy: None,
            ready_timeout: Duration::from_secs(2),
            book_resync: None,
            initial_anchor: false,
            // 1 s threshold, 1 s dwell, with the 20-sample minimum.
            latency_watchdog: Some((Duration::from_secs(1), Duration::from_secs(1))),
            token_activity: Arc::new(Mutex::new(TokenActivity::new())),
            capacity_infeasible: Arc::new(AtomicBool::new(false)),
            retirement_failed: Arc::new(AtomicBool::new(false)),
            watchdog_trips: Arc::new(Mutex::new(BTreeMap::new())),
            connect_gate: Arc::new(ConnectGate::new(1, Duration::ZERO)),
            client: crate::client::PublicClient::with_base_urls(
                None,
                url::Url::parse("http://127.0.0.1:9/").expect("gamma fixture"),
                url::Url::parse(&format!("http://{clob_address}/")).expect("clob mock"),
                url::Url::parse("http://127.0.0.1:9/").expect("data fixture"),
            )
            .expect("fixture client"),
            writer: Arc::clone(&writer),
            stop: Arc::clone(&stop),
            event_count: Arc::new(AtomicU64::new(0)),
            append_errors: Arc::new(AtomicU64::new(0)),
            parse_errors: Arc::new(AtomicU64::new(0)),
            ready_tokens: Arc::new(RwLock::new(BTreeSet::new())),
            last_error: Arc::clone(&last_error),
        };
        let handle = tokio::spawn(shard_loop(0, vec!["token-1".to_string()], runtime));

        tokio::time::timeout(Duration::from_secs(10), async {
            loop {
                let history = last_error_report(&*last_error.lock().await).unwrap_or_default();
                if history.contains("latency watchdog") {
                    break;
                }
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
        })
        .await
        .expect("the watchdog must trip on the backlogged connection");

        // Give the reconnect path time to re-establish the socket and journal
        // the named reconnect record (it is written after the new connection
        // succeeds, not when the old one drops).
        tokio::time::timeout(Duration::from_secs(5), async {
            loop {
                let written = {
                    let writer = writer.lock().await;
                    writer.acknowledged_records() > 0
                };
                let reconnected = JournalReader::open(&journal_path)
                    .map(|reader| {
                        reader
                            .filter_map(|item| item.ok())
                            .any(|record| matches!(&record.payload, EventPayload::Reconnect(reconnect) if reconnect.reason == "latency_watchdog"))
                    })
                    .unwrap_or(false);
                if written && reconnected {
                    break;
                }
                tokio::time::sleep(Duration::from_millis(50)).await;
            }
        })
        .await
        .expect("the named reconnect record must be journaled");
        stop.store(true, Ordering::SeqCst);
        let _ = tokio::time::timeout(Duration::from_secs(2), handle).await;
        server.abort();
        clob_mock.abort();

        let records = JournalReader::open(&journal_path)
            .expect("open journal")
            .collect::<Result<Vec<_>, _>>()
            .expect("read journal records");
        let gap_reasons: Vec<&str> = records
            .iter()
            .filter_map(|record| match &record.payload {
                EventPayload::Gap(gap) => Some(gap.reason.as_str()),
                _ => None,
            })
            .collect();
        let reconnect_reasons: Vec<&str> = records
            .iter()
            .filter_map(|record| match &record.payload {
                EventPayload::Reconnect(reconnect) => Some(reconnect.reason.as_str()),
                _ => None,
            })
            .collect();
        assert!(
            gap_reasons.contains(&"latency_watchdog"),
            "the backlog must be journaled as a latency_watchdog gap, got {gap_reasons:?}"
        );
        assert!(
            reconnect_reasons.contains(&"latency_watchdog"),
            "the reconnect must name the watchdog, got {reconnect_reasons:?}"
        );
        // Deltas that arrived before the trip were still journaled; the
        // watchdog adds evidence, it does not discard received data.
        assert!(
            records
                .iter()
                .any(|record| matches!(record.payload, EventPayload::BookDelta(_))),
            "frames received before the trip must remain in the journal"
        );
    }

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn a_planned_shard_stop_journals_a_gap_and_clears_ready_tokens() {
        use futures_util::{SinkExt, StreamExt};
        use tokio_tungstenite::tungstenite::Message;

        let listener = tokio::net::TcpListener::bind("127.0.0.1:0")
            .await
            .expect("bind websocket fixture");
        let address = listener.local_addr().expect("fixture address");
        let server = tokio::spawn(async move {
            let (stream, _) = listener.accept().await.expect("accept websocket");
            let mut socket = tokio_tungstenite::accept_async(stream)
                .await
                .expect("websocket handshake");
            let _ = socket.next().await;
            let dump = serde_json::json!([{
                "event_type": "book",
                "asset_id": "token-1",
                "timestamp": crate::collector::now_ms().to_string(),
                "bids": [{"price": "0.49", "size": "5"}],
                "asks": [{"price": "0.51", "size": "5"}],
                "hash": "planned-stop-dump",
            }]);
            socket
                .send(Message::Text(dump.to_string().into()))
                .await
                .expect("send initial book");
            tokio::time::sleep(Duration::from_secs(5)).await;
        });

        let dir = tempfile::tempdir().expect("tempdir");
        let journal_path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&journal_path, "planned-shard-stop").expect("journal"),
        ));
        let stop = Arc::new(AtomicBool::new(false));
        let shard_stop = Arc::new(AtomicBool::new(false));
        let wake = Arc::new(Notify::new());
        let ready_tokens = Arc::new(RwLock::new(BTreeSet::new()));
        let runtime = ShardRuntime {
            ws_url: format!("ws://{address}"),
            proxy: None,
            ready_timeout: Duration::from_secs(2),
            book_resync: None,
            initial_anchor: false,
            latency_watchdog: None,
            token_activity: Arc::new(Mutex::new(TokenActivity::new())),
            capacity_infeasible: Arc::new(AtomicBool::new(false)),
            retirement_failed: Arc::new(AtomicBool::new(false)),
            watchdog_trips: Arc::new(Mutex::new(BTreeMap::new())),
            connect_gate: Arc::new(ConnectGate::new(1, Duration::ZERO)),
            client: crate::client::PublicClient::with_base_urls(
                None,
                url::Url::parse("http://127.0.0.1:9/").expect("gamma fixture"),
                url::Url::parse("http://127.0.0.1:9/").expect("clob fixture"),
                url::Url::parse("http://127.0.0.1:9/").expect("data fixture"),
            )
            .expect("fixture client"),
            writer: Arc::clone(&writer),
            stop: Arc::clone(&stop),
            event_count: Arc::new(AtomicU64::new(0)),
            append_errors: Arc::new(AtomicU64::new(0)),
            parse_errors: Arc::new(AtomicU64::new(0)),
            ready_tokens: Arc::clone(&ready_tokens),
            last_error: Arc::new(Mutex::new(VecDeque::new())),
        };
        let handle = tokio::spawn(shard_loop_with_stop(
            7,
            vec!["token-1".to_string()],
            runtime,
            shard_stop.clone(),
            wake.clone(),
        ));

        tokio::time::timeout(Duration::from_secs(5), async {
            loop {
                if ready_tokens.read().await.contains("token-1") {
                    break;
                }
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
        })
        .await
        .expect("the initial book must become ready");

        shard_stop.store(true, Ordering::SeqCst);
        wake.notify_one();
        tokio::time::timeout(Duration::from_secs(3), handle)
            .await
            .expect("retired shard must stop promptly")
            .expect("shard task");
        writer.lock().await.finish("test").expect("finish journal");

        assert!(
            ready_tokens.read().await.is_empty(),
            "a retired shard must not leave its tokens advertised as ready"
        );
        let records = crate::journal::read_journal(&journal_path).expect("read journal");
        let gaps = records
            .iter()
            .filter_map(|record| match &record.payload {
                EventPayload::Gap(gap) => Some(gap),
                _ => None,
            })
            .collect::<Vec<_>>();
        assert_eq!(gaps.len(), 1, "the retirement must be journaled as a gap");
        assert_eq!(gaps[0].reason, "shard_rebalance");
        assert_eq!(gaps[0].token_id, "token-1");
        server.abort();
    }

    /// A frame that cannot be parsed at the top level is real data loss just
    /// like a rejected item inside a parseable array. Both the Text and Binary
    /// websocket arms must count exactly one parse error for it.
    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn whole_frame_parse_failures_count_once_for_text_and_binary() {
        use futures_util::{SinkExt, StreamExt};
        use tokio_tungstenite::tungstenite::Message;

        let listener = tokio::net::TcpListener::bind("127.0.0.1:0")
            .await
            .expect("bind websocket fixture");
        let address = listener.local_addr().expect("fixture address");
        let server = tokio::spawn(async move {
            let (stream, _) = listener.accept().await.expect("accept websocket client");
            let mut socket = tokio_tungstenite::accept_async(stream)
                .await
                .expect("accept websocket");
            let _subscription = socket
                .next()
                .await
                .expect("subscription frame")
                .expect("read subscription");
            socket
                .send(Message::Text("{this is not json".into()))
                .await
                .expect("send malformed text frame");
            // Valid JSON but an invalid top-level market event: a second
            // whole-frame parse error, this time through the Binary arm.
            socket
                .send(Message::Binary(br#"{"event_type":"book"}"#.to_vec().into()))
                .await
                .expect("send malformed binary frame");
            tokio::time::sleep(Duration::from_millis(500)).await;
        });

        let dir = tempfile::tempdir().expect("tempdir");
        let journal_path = dir.path().join("events.jsonl");
        let writer = Arc::new(Mutex::new(
            JournalWriter::create(&journal_path, "parse-errors").expect("journal"),
        ));
        let stop = Arc::new(AtomicBool::new(false));
        let parse_errors = Arc::new(AtomicU64::new(0));
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        let runtime = ShardRuntime {
            ws_url: format!("ws://{address}"),
            proxy: None,
            ready_timeout: Duration::from_secs(2),
            book_resync: None,
            initial_anchor: false,
            latency_watchdog: None,
            token_activity: Arc::new(Mutex::new(TokenActivity::new())),
            capacity_infeasible: Arc::new(AtomicBool::new(false)),
            retirement_failed: Arc::new(AtomicBool::new(false)),
            watchdog_trips: Arc::new(Mutex::new(BTreeMap::new())),
            connect_gate: Arc::new(ConnectGate::new(1, Duration::ZERO)),
            client: crate::client::PublicClient::with_base_urls(
                None,
                url::Url::parse("http://127.0.0.1:9/").expect("gamma fixture"),
                url::Url::parse("http://127.0.0.1:9/").expect("clob fixture"),
                url::Url::parse("http://127.0.0.1:9/").expect("data fixture"),
            )
            .expect("fixture client"),
            writer: Arc::clone(&writer),
            stop: Arc::clone(&stop),
            event_count: Arc::new(AtomicU64::new(0)),
            append_errors: Arc::new(AtomicU64::new(0)),
            parse_errors: Arc::clone(&parse_errors),
            ready_tokens: Arc::new(RwLock::new(BTreeSet::new())),
            last_error: Arc::clone(&last_error),
        };
        let handle = tokio::spawn(shard_loop(0, vec!["token-1".to_string()], runtime));

        tokio::time::timeout(Duration::from_secs(5), async {
            loop {
                let parse_messages = last_error_report(&*last_error.lock().await)
                    .map(|history| history.matches("parse:").count())
                    .unwrap_or(0);
                if parse_messages >= 2 {
                    break;
                }
                tokio::time::sleep(Duration::from_millis(10)).await;
            }
        })
        .await
        .expect("both malformed frames must reach the parse error path");

        let counted = parse_errors.load(Ordering::SeqCst);
        stop.store(true, Ordering::SeqCst);
        let _ = tokio::time::timeout(Duration::from_secs(2), handle).await;
        server.abort();
        let history = last_error_report(&*last_error.lock().await).expect("last error");
        assert_eq!(
            counted, 2,
            "each whole-frame parse failure must increment parse_errors exactly once; history: {history}"
        );
    }

    /// `"; "` is the public report's join separator. It is also legal inside
    /// an individual error message (for example a path or a nested context),
    /// so the stored history must never be recovered by splitting that text.
    #[tokio::test]
    async fn last_error_history_does_not_split_a_message_on_its_own_separator() {
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        record_last_error(&last_error, "first error").await;
        record_last_error(&last_error, "disk failure: open: /tmp/out; retry: 2").await;
        record_last_error(&last_error, "third error").await;
        // This is a suffix of the middle message, not a duplicate of it. The
        // old implementation had already fragmented that message, so it
        // incorrectly deduplicated this distinct message away.
        record_last_error(&last_error, "retry: 2").await;

        let report = last_error_report(&*last_error.lock().await).expect("last error");
        assert_eq!(
            report, "first error; disk failure: open: /tmp/out; retry: 2; third error; retry: 2",
            "a message containing '; ' must stay one history entry"
        );
    }

    #[tokio::test]
    async fn last_error_history_preserves_earlier_messages_and_stays_bounded() {
        let last_error = Arc::new(Mutex::new(VecDeque::new()));
        record_last_error(&last_error, "first error").await;
        record_last_error(&last_error, "second error").await;
        assert_eq!(
            last_error_report(&*last_error.lock().await).as_deref(),
            Some("first error; second error")
        );

        for index in 0..10 {
            record_last_error(&last_error, format!("error {index}")).await;
        }
        let history = last_error_report(&*last_error.lock().await).expect("last error");
        let entries = history.split("; ").collect::<Vec<_>>();
        assert_eq!(entries.len(), LAST_ERROR_HISTORY_LIMIT);
        assert_eq!(entries.last().copied(), Some("error 9"));
        assert!(!history.contains("first error"));
    }

    #[test]
    fn append_errors_degrade_an_otherwise_clean_stop() {
        assert_eq!(collector_status(1, 0, 0), "stopped");
        assert_eq!(collector_status(1, 1, 0), "degraded");
        assert_eq!(collector_status(1, 0, 1), "degraded");
        assert_eq!(collector_status(0, 0, 0), "degraded");
    }

    #[test]
    fn status_surfaces_shard_capacity_evidence() {
        let dir = tempfile::tempdir().expect("tempdir");
        let path = dir.path().join("status.json");
        let capacity = ShardCapacity {
            evidence_complete: true,
            registered_tokens: 6_372,
            membership_tokens: 6_372,
            subscribed_tokens: 5_598,
            peak_subscribed_tokens: 6_372,
            max_websocket_shards: 240,
            shard_size: 25,
            capacity_tokens: 6_000,
            effective_max_tokens_per_shard: 27,
            activity_infeasible: false,
            retirement_failed: false,
            infeasible: true,
        };
        write_status(
            &path, "session", 43_301_865, 6_372, 5_598, &capacity, "running", None, 0, 0,
        )
        .expect("status write");
        let value: serde_json::Value =
            serde_json::from_slice(&std::fs::read(path).expect("read status")).expect("json");
        assert_eq!(value["shard_capacity"]["infeasible"], true);
        assert_eq!(value["shard_capacity"]["capacity_tokens"], 6_000);
        assert_eq!(value["membership_tokens"], 6_372);
        assert_eq!(value["subscribed_tokens"], 5_598);
        assert_eq!(value["peak_subscribed_tokens"], 6_372);
        assert_eq!(value["registered_tokens"], 6_372);
        assert_eq!(
            value["shard_capacity"]["effective_max_tokens_per_shard"],
            27
        );
    }

    #[test]
    fn manifest_surfaces_append_errors_without_expanding_the_json_macro() {
        let mut manifest = serde_json::json!({
            "schema": "polyweather.collector_manifest.v1",
            "status": "degraded"
        });
        attach_append_errors(&mut manifest, 3);
        assert_eq!(manifest["append_errors"], 3);
        assert_eq!(manifest["status"], "degraded");
    }

    /// A shutdown that interrupts a sweep mid-pagination is NOT a page-cap
    /// truncation. `reached_boundary` stays false when `stop` breaks the loop
    /// early, so `truncated: !reached_boundary` used to report a normal
    /// operator shutdown as data loss: it tripped the `last_error` page-cap
    /// note, and it forced `complete = false` for a sweep that lost nothing.
    /// The two signals must be distinct.
    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn an_interrupted_sweep_is_not_reported_as_page_cap_truncation() {
        // `has_more` stays true forever, so the only reason to stop paging is
        // the shutdown flag. The sweep is still on page 1 when stop is set.
        let fixture = TradePageFixture::start_scripted(vec![serde_json::json!({
            "data": [{
                "asset": "token",
                "timestamp": 20,
                "price": "0.5",
                "size": "1",
                "side": "BUY",
                "transactionHash": "in-window"
            }],
            "pagination": {"has_more": true, "next_cursor": "page-2"}
        })]);
        let client = crate::client::PublicClient::with_base_urls(
            None,
            fixture.url(),
            fixture.url(),
            fixture.url(),
        )
        .expect("fixture client");
        let stop = Arc::new(AtomicBool::new(true));

        let result = sweep_condition_trades(
            client,
            Arc::new(RequestPacer::new(Duration::from_millis(1))),
            Arc::clone(&stop),
            "condition".to_string(),
            BTreeSet::from(["token".to_string()]),
            10_000,
            10_000,
            10,
            5,
        )
        .await
        .expect("sweep");

        assert_eq!(result.pages, 0, "stop was set before the first page");
        assert!(
            result.interrupted,
            "a sweep aborted by the stop flag must report interruption"
        );
        assert!(
            !result.truncated,
            "an interrupted sweep must not masquerade as a page-cap truncation"
        );
    }

    /// The converse: a sweep that genuinely exhausts `max_pages` while the API
    /// still has more rows must stay classified as truncated, and must not be
    /// mislabelled as an operator interruption.
    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn a_page_capped_sweep_is_truncated_and_not_interrupted() {
        let fixture = TradePageFixture::start_scripted(vec![serde_json::json!({
            "data": [{
                "asset": "token",
                "timestamp": 20,
                "price": "0.5",
                "size": "1",
                "side": "BUY",
                "transactionHash": "in-window"
            }],
            "pagination": {"has_more": true, "next_cursor": "page-2"}
        })]);

        let client = crate::client::PublicClient::with_base_urls(
            None,
            fixture.url(),
            fixture.url(),
            fixture.url(),
        )
        .expect("fixture client");

        let result = sweep_condition_trades(
            client,
            Arc::new(RequestPacer::new(Duration::from_millis(1))),
            Arc::new(AtomicBool::new(false)),
            "condition".to_string(),
            BTreeSet::from(["token".to_string()]),
            10_000,
            10_000,
            10,
            1,
        )
        .await
        .expect("sweep");

        assert_eq!(result.pages, 1, "the page cap must bound the sweep");
        assert!(
            result.truncated,
            "exhausting max_pages with has_more still true is real truncation"
        );
        assert!(
            !result.interrupted,
            "a page-capped sweep was not interrupted by shutdown"
        );
    }
}
