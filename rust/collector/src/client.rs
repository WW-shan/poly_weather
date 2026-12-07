use crate::catalog::{parse_catalog_page, CatalogPage, CatalogPagination, ProfileSpec};
use crate::model::{BookSnapshot, TimestampMs};
use crate::public_api::{
    parse_books_response, parse_clob_market_metadata, parse_gamma_resolution_page,
    parse_trade_page, ClobMarketMetadata, GammaResolutionPage, PublicApiError, TradePage,
};
use reqwest::Client;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::collections::HashSet;
use std::sync::Arc;
use std::time::Duration;
use url::Url;

const GAMMA_BASE: &str = "https://gamma-api.polymarket.com";
const CLOB_BASE: &str = "https://clob.polymarket.com";
const DATA_BASE: &str = "https://data-api.polymarket.com";
const CATALOG_PAGE_LIMIT: usize = 100;
// A hard guard against a cursor graph that never terminates. The old offset
// implementation stopped at 100k rows; keyset pages are followed by cursor,
// not by offset, and this bound is large enough for the weather catalog while
// still failing loudly instead of spinning forever.
const CATALOG_MAX_PAGES: usize = 1_000;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BookBatch {
    pub books: Vec<BookSnapshot>,
    pub missing_token_ids: Vec<String>,
}

fn merge_book_batches(primary: BookBatch, retries: Vec<BookBatch>) -> BookBatch {
    let mut books = primary.books;
    let mut missing = primary.missing_token_ids;
    for batch in retries {
        books.extend(batch.books);
        missing.extend(batch.missing_token_ids);
    }
    let mut seen_books = HashSet::new();
    books.retain(|book| seen_books.insert(book.token_id.clone()));
    let returned: HashSet<&str> = books.iter().map(|book| book.token_id.as_str()).collect();
    missing.retain(|token| !returned.contains(token.as_str()));
    missing.sort();
    missing.dedup();
    BookBatch {
        books,
        missing_token_ids: missing,
    }
}

#[derive(Debug, Clone)]
pub struct PublicClient {
    http: Client,
    gamma_base: Url,
    clob_base: Url,
    data_base: Url,
    books_gate: Option<Arc<BooksGate>>,
}

/// Process-wide gate on CLOB `/books` repair requests.
///
/// Every websocket shard issues its own repair after a reconnect and on each
/// periodic resync. With 25-token shards a reconnect wave or a resync tick is
/// several hundred requests at once. The gate bounds how many are in flight
/// and spaces their starts, so a repair burst cannot be answered with 429s
/// that would turn a latency fix into failed repairs.
#[derive(Debug)]
struct BooksGate {
    slots: tokio::sync::Semaphore,
    next_start: tokio::sync::Mutex<tokio::time::Instant>,
    spacing: Duration,
    /// Start spacing during the initial subscription burst. Every shard asks
    /// for its first full-depth book at once, so pacing 240 requests at the
    /// steady-state 50 ms would leave the last shards' first snapshot ~90 s
    /// after membership and fail the startup-latency gate on timing alone.
    warmup_spacing: Duration,
    warmup_until: tokio::time::Instant,
}

impl BooksGate {
    async fn acquire(&self) -> tokio::sync::SemaphorePermit<'_> {
        let permit = self
            .slots
            .acquire()
            .await
            .expect("books gate is never closed");
        let mut next_start = self.next_start.lock().await;
        let now = tokio::time::Instant::now();
        let spacing = if now < self.warmup_until {
            self.warmup_spacing
        } else {
            self.spacing
        };
        let start_at = (*next_start).max(now);
        *next_start = start_at + spacing;
        drop(next_start);
        tokio::time::sleep_until(start_at).await;
        permit
    }
}

impl PublicClient {
    pub fn new(proxy: Option<&str>) -> Result<Self, PublicApiError> {
        Self::with_base_urls(
            proxy,
            Url::parse(GAMMA_BASE).expect("constant URL"),
            Url::parse(CLOB_BASE).expect("constant URL"),
            Url::parse(DATA_BASE).expect("constant URL"),
        )
    }

    #[doc(hidden)]
    pub fn with_base_urls(
        proxy: Option<&str>,
        gamma_base: Url,
        clob_base: Url,
        data_base: Url,
    ) -> Result<Self, PublicApiError> {
        let mut builder = Client::builder()
            .timeout(Duration::from_secs(30))
            .user_agent("polyweather-collector/0.1 public-data-only");
        if let Some(proxy) = proxy.filter(|value| !value.trim().is_empty()) {
            builder = builder.proxy(
                reqwest::Proxy::all(proxy)
                    .map_err(|error| PublicApiError::Transport(error.to_string()))?,
            );
        }
        let http = builder
            .build()
            .map_err(|error| PublicApiError::Transport(error.to_string()))?;
        Ok(Self {
            http,
            gamma_base,
            clob_base,
            data_base,
            books_gate: None,
        })
    }

    /// Install a process-wide gate on `/books` requests shared by every clone
    /// of this client: at most `concurrency` in flight and at least `spacing`
    /// between request starts. A zero concurrency leaves the gate off.
    #[doc(hidden)]
    pub fn with_books_gate(self, concurrency: usize, spacing: Duration) -> Self {
        self.with_books_gate_and_warmup(concurrency, spacing, spacing, Duration::ZERO)
    }

    /// Same as [`Self::with_books_gate`], with a faster start spacing for the
    /// first `warmup` of the process, when every shard needs its first book.
    #[doc(hidden)]
    pub fn with_books_gate_and_warmup(
        mut self,
        concurrency: usize,
        spacing: Duration,
        warmup_spacing: Duration,
        warmup: Duration,
    ) -> Self {
        self.books_gate = (concurrency > 0).then(|| {
            Arc::new(BooksGate {
                slots: tokio::sync::Semaphore::new(concurrency),
                next_start: tokio::sync::Mutex::new(tokio::time::Instant::now()),
                spacing,
                warmup_spacing,
                warmup_until: tokio::time::Instant::now() + warmup,
            })
        });
        self
    }

    pub fn from_env() -> Result<Self, PublicApiError> {
        Self::new(std::env::var("PM_PROXY").ok().as_deref())
    }

    /// GET with bounded retries for transport errors and 5xx responses.
    ///
    /// Public Gamma/Data endpoints intermittently return HTTP 500 or close a
    /// keep-alive connection. A single transient response must not create a
    /// catalog hole or make the final independent denominator sweep fail.
    /// Client errors (4xx) are not retried: they are a contract problem, not a
    /// transient one.
    async fn get_with_retry(&self, url: Url) -> Result<reqwest::Response, PublicApiError> {
        let mut last_error = None;
        let mut last_server_status = None;
        for attempt in 0..3u32 {
            match self.http.get(url.clone()).send().await {
                Ok(response) if response.status().is_success() => return Ok(response),
                Ok(response) if response.status().is_server_error() => {
                    last_server_status = Some(response.status().as_u16());
                    last_error = Some(PublicApiError::Transport(format!(
                        "GET {url} returned HTTP {}",
                        response.status()
                    )));
                }
                Ok(response) => {
                    return Err(PublicApiError::HttpStatus {
                        status: response.status().as_u16(),
                        message: format!("GET {url} returned HTTP {}", response.status()),
                    })
                }
                Err(error) => {
                    last_error = Some(PublicApiError::Transport(error.to_string()));
                }
            }
            if attempt < 2 {
                tokio::time::sleep(Duration::from_secs(2u64.pow(attempt + 1))).await;
            }
        }
        if let Some(status) = last_server_status {
            return Err(PublicApiError::HttpStatus {
                status,
                message: format!("GET {url} remained unavailable after three attempts"),
            });
        }
        Err(last_error.unwrap_or_else(|| {
            PublicApiError::Transport(format!("GET {url} failed after three attempts"))
        }))
    }

    /// Fetch one point-in-time catalog snapshot through Gamma's deprecated
    /// `/events/keyset` successor.
    ///
    /// Ordering is requested as `order=id&ascending=true` with an opaque
    /// `after_cursor`. This avoids offset pagination's silent skips under
    /// concurrent mutation, but no keyset implementation can prove that the
    /// server's ordering remains consistent while the collection changes.
    /// A repeated cursor or an implausible page count is a protocol failure,
    /// never a silent truncation. The fixture tests below do not validate a
    /// live collector run against Gamma.
    pub async fn fetch_catalog(
        &self,
        profile: &ProfileSpec,
        observed_at_ms: TimestampMs,
    ) -> Result<CatalogPage, PublicApiError> {
        match self
            .fetch_catalog_keyset(profile, observed_at_ms)
            .await
        {
            Ok(page) => Ok(page),
            Err(PublicApiError::Transport(keyset_error)) => match self
                .fetch_catalog_offset(profile, observed_at_ms)
                .await
            {
                Ok(page) => Ok(page),
                Err(PublicApiError::Transport(offset_error)) => {
                    Err(PublicApiError::Transport(format!(
                    "Gamma catalog unavailable: keyset failed: {keyset_error}; offset fallback failed: {offset_error}"
                    )))
                }
                Err(other) => Err(other),
            },
            // A 5xx is transient and may hide the keyset route while the
            // legacy path remains reachable. A 4xx is a contract/auth problem;
            // masking it with a different pagination route would hide the
            // actual client defect.
            Err(PublicApiError::HttpStatus { status, message }) if status >= 500 => {
                match self.fetch_catalog_offset(profile, observed_at_ms).await {
                    Ok(page) => Ok(page),
                    Err(PublicApiError::Transport(offset_error)) => {
                        Err(PublicApiError::Transport(format!(
                            "Gamma catalog unavailable: keyset failed: {status} {message}; offset fallback failed: {offset_error}"
                        )))
                    }
                    Err(other) => Err(other),
                }
            }
            // A malformed keyset page, repeated cursor, or other protocol
            // failure is a contract defect. Falling back would hide it and
            // could label an unverifiable offset snapshot as complete.
            Err(other) => Err(other),
        }
    }

    async fn fetch_catalog_keyset(
        &self,
        profile: &ProfileSpec,
        observed_at_ms: TimestampMs,
    ) -> Result<CatalogPage, PublicApiError> {
        let mut all_events = Vec::new();
        let mut after_cursor: Option<String> = None;
        let mut seen_cursors = HashSet::new();
        let mut seen_page_hashes = HashSet::new();
        let mut reached_terminal_page = false;

        for _ in 0..CATALOG_MAX_PAGES {
            let mut url = self
                .gamma_base
                .join("/events/keyset")
                .map_err(|error| PublicApiError::Transport(error.to_string()))?;
            {
                let mut query = url.query_pairs_mut();
                query.append_pair("tag_slug", &profile.tag_slug);
                query.append_pair("closed", Self::catalog_closed_query_value(profile));
                query.append_pair("limit", &CATALOG_PAGE_LIMIT.to_string());
                query.append_pair("order", "id");
                query.append_pair("ascending", "true");
                if let Some(cursor) = &after_cursor {
                    query.append_pair("after_cursor", cursor);
                }
            }
            let response = self
                .get_with_retry(url)
                .await
                .map_err(|error| match error {
                    PublicApiError::Transport(message) => {
                        PublicApiError::Transport(format!("Gamma events keyset: {message}"))
                    }
                    PublicApiError::HttpStatus { status, message } => PublicApiError::HttpStatus {
                        status,
                        message: format!("Gamma events keyset: {message}"),
                    },
                    other => other,
                })?;
            let page: Value = response
                .json()
                .await
                .map_err(|error| PublicApiError::Json(error.to_string()))?;
            let events = Self::catalog_page_events(&page)?;
            let page_bytes = serde_json::to_vec(events)
                .map_err(|error| PublicApiError::Json(error.to_string()))?;
            let page_hash = hex::encode(Sha256::digest(&page_bytes));
            if !seen_page_hashes.insert(page_hash) {
                let cursor = after_cursor.as_deref().unwrap_or("<first page>");
                return Err(PublicApiError::Protocol(format!(
                    "Gamma keyset pagination repeated page content at cursor {cursor:?}; refusing to claim a complete catalog"
                )));
            }
            all_events.extend(events.iter().cloned());

            match Self::catalog_next_cursor(&page)? {
                Some(next_cursor) => {
                    if !seen_cursors.insert(next_cursor.clone()) {
                        return Err(PublicApiError::Protocol(format!(
                            "Gamma keyset pagination repeated cursor {next_cursor:?}"
                        )));
                    }
                    after_cursor = Some(next_cursor);
                }
                None => {
                    reached_terminal_page = true;
                    break;
                }
            }
        }

        if !reached_terminal_page {
            return Err(PublicApiError::Protocol(format!(
                "Gamma keyset pagination exceeded {CATALOG_MAX_PAGES} page guard"
            )));
        }

        let canonical = serde_json::to_vec(&all_events)
            .map_err(|error| PublicApiError::Json(error.to_string()))?;
        let source_hash = hex::encode(Sha256::digest(canonical));
        let page = serde_json::json!({
            "events": all_events,
            "next_cursor": Value::Null,
        });
        parse_catalog_page(profile, &page, observed_at_ms, &source_hash)
            .map_err(|error| PublicApiError::Protocol(error.to_string()))
    }

    /// Offset-pagination fallback for the Gamma events catalog.
    ///
    /// The keyset route has failed independently in production while the
    /// legacy `/events` route remained reachable. This fallback restarts the
    /// catalog from page zero and never mixes keyset and offset pages.
    async fn fetch_catalog_offset(
        &self,
        profile: &ProfileSpec,
        observed_at_ms: TimestampMs,
    ) -> Result<CatalogPage, PublicApiError> {
        let mut all_events = Vec::new();
        let mut offset = 0usize;
        let mut seen_page_hashes = HashSet::new();
        let mut reached_terminal_page = false;
        for _ in 0..CATALOG_MAX_PAGES {
            let mut url = self
                .gamma_base
                .join("/events")
                .map_err(|error| PublicApiError::Transport(error.to_string()))?;
            {
                let mut query = url.query_pairs_mut();
                query.append_pair("tag_slug", &profile.tag_slug);
                query.append_pair("closed", Self::catalog_closed_query_value(profile));
                query.append_pair("limit", &CATALOG_PAGE_LIMIT.to_string());
                query.append_pair("order", "id");
                query.append_pair("ascending", "true");
                query.append_pair("offset", &offset.to_string());
            }
            let response = self
                .get_with_retry(url)
                .await
                .map_err(|error| match error {
                    PublicApiError::Transport(message) => {
                        PublicApiError::Transport(format!("Gamma events offset: {message}"))
                    }
                    PublicApiError::HttpStatus { status, message } => PublicApiError::HttpStatus {
                        status,
                        message: format!("Gamma events offset: {message}"),
                    },
                    other => other,
                })?;
            let payload: Value = response
                .json()
                .await
                .map_err(|error| PublicApiError::Json(error.to_string()))?;
            let events = Self::catalog_offset_page_events(&payload)?;
            let page_bytes = serde_json::to_vec(&events)
                .map_err(|error| PublicApiError::Json(error.to_string()))?;
            let page_hash = hex::encode(Sha256::digest(&page_bytes));
            if !seen_page_hashes.insert(page_hash) {
                return Err(PublicApiError::Protocol(format!(
                    "Gamma offset pagination repeated a page at offset {offset}; refusing to claim a complete catalog"
                )));
            }
            let page_len = events.len();
            all_events.extend(events);
            if page_len < CATALOG_PAGE_LIMIT {
                reached_terminal_page = true;
                break;
            }
            offset = offset.saturating_add(page_len);
        }
        if !reached_terminal_page {
            return Err(PublicApiError::Protocol(format!(
                "Gamma offset pagination exceeded {CATALOG_MAX_PAGES} page guard"
            )));
        }
        let canonical = serde_json::to_vec(&all_events)
            .map_err(|error| PublicApiError::Json(error.to_string()))?;
        let source_hash = hex::encode(Sha256::digest(canonical));
        let page = serde_json::json!({
            "events": all_events,
            "next_cursor": Value::Null,
        });
        let mut page = parse_catalog_page(profile, &page, observed_at_ms, &source_hash)
            .map_err(|error| PublicApiError::Protocol(error.to_string()))?;
        page.pagination = CatalogPagination::OffsetFallback;
        Ok(page)
    }

    fn catalog_offset_page_events(payload: &Value) -> Result<Vec<Value>, PublicApiError> {
        if let Some(events) = payload.as_array() {
            return Ok(events.clone());
        }
        payload
            .get("events")
            .and_then(Value::as_array)
            .cloned()
            .ok_or_else(|| {
                PublicApiError::Protocol(
                    "Gamma events offset response must be an array or contain an events array"
                        .to_string(),
                )
            })
    }

    fn catalog_closed_query_value(profile: &ProfileSpec) -> &'static str {
        match (profile.include_active, profile.include_closed) {
            (true, true) => "any",
            (true, false) => "false",
            (false, true) => "true",
            (false, false) => "false",
        }
    }

    fn catalog_page_events(page: &Value) -> Result<&[Value], PublicApiError> {
        page.get("events")
            .and_then(Value::as_array)
            .map(Vec::as_slice)
            .ok_or_else(|| {
                PublicApiError::Protocol(
                    "Gamma keyset page must contain an events array".to_string(),
                )
            })
    }

    fn catalog_next_cursor(page: &Value) -> Result<Option<String>, PublicApiError> {
        let has_more = match page.get("has_more") {
            None => None,
            Some(Value::Bool(value)) => Some(*value),
            Some(_) => {
                return Err(PublicApiError::Protocol(
                    "Gamma keyset has_more must be a boolean".to_string(),
                ))
            }
        };
        let cursor = match page.get("next_cursor") {
            None | Some(Value::Null) => None,
            Some(Value::String(cursor)) if cursor.trim().is_empty() => None,
            Some(Value::String(cursor)) => Some(cursor.clone()),
            Some(_) => {
                return Err(PublicApiError::Protocol(
                    "Gamma keyset next_cursor must be a string or null".to_string(),
                ))
            }
        };
        if has_more == Some(true) && cursor.is_none() {
            return Err(PublicApiError::Protocol(
                "Gamma keyset has_more=true requires a non-empty next_cursor".to_string(),
            ));
        }
        Ok(cursor)
    }

    pub async fn fetch_books(
        &self,
        tokens: &[String],
    ) -> Result<Vec<BookSnapshot>, PublicApiError> {
        let batch = self.fetch_books_partial(tokens).await?;
        if !batch.missing_token_ids.is_empty() {
            return Err(PublicApiError::IncompleteBooks {
                returned_token_ids: batch
                    .books
                    .iter()
                    .map(|book| book.token_id.clone())
                    .collect(),
                missing_token_ids: batch.missing_token_ids,
            });
        }
        Ok(batch.books)
    }

    /// Fetch a batch and retry omitted tokens in smaller batches.
    ///
    /// The public `/books` endpoint sometimes omits otherwise live books from
    /// a large batch even though an individual request returns them. Treating
    /// that omission as a missing book leaves active legs permanently
    /// unready. The first response is still authoritative for what it
    /// returned; only the omitted tokens are retried, in chunks of four, so a
    /// 25-token repair does not fan out into 25 simultaneous requests.
    pub async fn fetch_books_with_individual_retry(
        &self,
        tokens: &[String],
    ) -> Result<BookBatch, PublicApiError> {
        let primary = self.fetch_books_partial(tokens).await?;
        if primary.missing_token_ids.is_empty() {
            return Ok(primary);
        }
        let mut retries = Vec::new();
        for chunk in primary.missing_token_ids.chunks(4) {
            match self.fetch_books_partial(chunk).await {
                Ok(batch) => retries.push(batch),
                Err(_) => {
                    // Preserve the tokens as missing. The caller's outer retry
                    // loop will try the whole repair again.
                    retries.push(BookBatch {
                        books: Vec::new(),
                        missing_token_ids: chunk.to_vec(),
                    });
                }
            }
        }
        Ok(merge_book_batches(primary, retries))
    }

    /// Fetch a batch while preserving the books that the endpoint did return.
    ///
    /// The public `/books` endpoint can omit illiquid or recently closed
    /// tokens. A single omission must not discard the other returned
    /// full-depth snapshots; the repair caller applies the returned books and
    /// reports the missing token IDs separately.
    pub async fn fetch_books_partial(
        &self,
        tokens: &[String],
    ) -> Result<BookBatch, PublicApiError> {
        let url = self
            .clob_base
            .join("/books")
            .map_err(|error| PublicApiError::Transport(error.to_string()))?;
        let body = tokens
            .iter()
            .map(|token| serde_json::json!({"token_id": token}))
            .collect::<Vec<_>>();
        let _permit = match &self.books_gate {
            Some(gate) => Some(gate.acquire().await),
            None => None,
        };
        let response = self
            .http
            .post(url)
            .json(&body)
            .send()
            .await
            .map_err(|error| PublicApiError::Transport(error.to_string()))?;
        let status = response.status();
        if !status.is_success() {
            return Err(PublicApiError::Transport(format!(
                "CLOB /books returned HTTP {status}"
            )));
        }
        let payload: Value = response
            .json()
            .await
            .map_err(|error| PublicApiError::Json(error.to_string()))?;
        let books = parse_books_response(&payload)?;
        let mut returned = HashSet::new();
        for book in &books {
            returned.insert(book.token_id.clone());
        }
        let mut missing_token_ids = Vec::new();
        let mut missing = HashSet::new();
        for token in tokens {
            if !returned.contains(token.as_str()) && missing.insert(token.clone()) {
                missing_token_ids.push(token.clone());
            }
        }
        Ok(BookBatch {
            books,
            missing_token_ids,
        })
    }

    pub async fn fetch_clob_market_metadata(
        &self,
        condition_id: &str,
    ) -> Result<ClobMarketMetadata, PublicApiError> {
        let url = self
            .clob_base
            .join(&format!("/markets/{condition_id}"))
            .map_err(|error| PublicApiError::Transport(error.to_string()))?;
        let response = self
            .http
            .get(url)
            .send()
            .await
            .map_err(|error| PublicApiError::Transport(error.to_string()))?;
        let status = response.status();
        if !status.is_success() {
            return Err(PublicApiError::Transport(format!(
                "CLOB market metadata returned HTTP {status}"
            )));
        }
        let payload: Value = response
            .json()
            .await
            .map_err(|error| PublicApiError::Json(error.to_string()))?;
        parse_clob_market_metadata(&payload)
    }

    pub async fn fetch_gamma_resolutions(
        &self,
        condition_ids: &[String],
    ) -> Result<GammaResolutionPage, PublicApiError> {
        if condition_ids.is_empty() || condition_ids.len() > 20 {
            return Err(PublicApiError::Transport(
                "Gamma resolution fetch requires 1..=20 condition ids".to_string(),
            ));
        }
        let mut url = self
            .gamma_base
            .join("/markets")
            .map_err(|error| PublicApiError::Transport(error.to_string()))?;
        {
            let mut query = url.query_pairs_mut();
            for condition_id in condition_ids {
                query.append_pair("condition_ids", condition_id);
            }
            query.append_pair("closed", "true");
        }
        let response = self
            .http
            .get(url)
            .send()
            .await
            .map_err(|error| PublicApiError::Transport(error.to_string()))?;
        let status = response.status();
        if !status.is_success() {
            return Err(PublicApiError::Transport(format!(
                "Gamma market resolutions returned HTTP {status}"
            )));
        }
        let payload: Value = response
            .json()
            .await
            .map_err(|error| PublicApiError::Json(error.to_string()))?;
        parse_gamma_resolution_page(&payload)
    }

    pub async fn fetch_trade_page(
        &self,
        condition_id: &str,
        cursor: Option<&str>,
        limit: u32,
    ) -> Result<TradePage, PublicApiError> {
        let mut url = self
            .data_base
            .join("/v2/trades")
            .map_err(|error| PublicApiError::Transport(error.to_string()))?;
        {
            let mut query = url.query_pairs_mut();
            query.append_pair("limit", &limit.to_string());
            query.append_pair("condition", condition_id);
            query.append_pair("takerOnly", "true");
            if let Some(cursor) = cursor {
                query.append_pair("cursor", cursor);
            }
        }
        let response = self
            .get_with_retry(url)
            .await
            .map_err(|error| match error {
                PublicApiError::Transport(message) => {
                    PublicApiError::Transport(format!("Data API trades: {message}"))
                }
                other => other,
            })?;
        let payload: Value = response
            .json()
            .await
            .map_err(|error| PublicApiError::Json(error.to_string()))?;
        parse_trade_page(&payload)
    }
}

#[cfg(test)]
mod tests {
    use super::{merge_book_batches, BookBatch};
    use crate::model::BookSnapshot;

    fn book(token: &str) -> BookSnapshot {
        BookSnapshot {
            token_id: token.to_string(),
            exchange_ts_ms: 1,
            sequence: None,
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

    #[test]
    fn retry_batches_fill_batch_omissions_and_remove_recovered_tokens() {
        let primary = BookBatch {
            books: vec![book("a")],
            missing_token_ids: vec!["b".to_string(), "c".to_string()],
        };
        let retries = vec![
            BookBatch {
                books: vec![book("b")],
                missing_token_ids: Vec::new(),
            },
            BookBatch {
                books: vec![book("c"), book("b")],
                missing_token_ids: vec!["d".to_string()],
            },
        ];
        let merged = merge_book_batches(primary, retries);
        let ids: Vec<&str> = merged
            .books
            .iter()
            .map(|book| book.token_id.as_str())
            .collect();
        assert_eq!(ids, vec!["a", "b", "c"]);
        assert_eq!(merged.missing_token_ids, vec!["d".to_string()]);
    }
}
