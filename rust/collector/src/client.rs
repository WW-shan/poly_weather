use crate::catalog::{parse_catalog_page, CatalogPage, ProfileSpec};
use crate::model::{BookSnapshot, TimestampMs};
use crate::public_api::{
    parse_books_response, parse_clob_market_metadata, parse_gamma_resolution_page,
    parse_trade_page, ClobMarketMetadata, GammaResolutionPage, PublicApiError, TradePage,
};
use reqwest::Client;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::collections::HashSet;
use std::time::Duration;
use url::Url;

const GAMMA_BASE: &str = "https://gamma-api.polymarket.com";
const CLOB_BASE: &str = "https://clob.polymarket.com";
const DATA_BASE: &str = "https://data-api.polymarket.com";

#[derive(Debug, Clone)]
pub struct PublicClient {
    http: Client,
    gamma_base: Url,
    clob_base: Url,
    data_base: Url,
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
        })
    }

    pub fn from_env() -> Result<Self, PublicApiError> {
        Self::new(std::env::var("PM_PROXY").ok().as_deref())
    }

    pub async fn fetch_catalog(
        &self,
        profile: &ProfileSpec,
        observed_at_ms: TimestampMs,
    ) -> Result<CatalogPage, PublicApiError> {
        let mut all_events = Vec::new();
        let mut offset = 0usize;
        let limit = 100usize;
        loop {
            let mut url = self
                .gamma_base
                .join("/events")
                .map_err(|error| PublicApiError::Transport(error.to_string()))?;
            {
                let mut query = url.query_pairs_mut();
                query.append_pair("tag_slug", &profile.tag_slug);
                query.append_pair(
                    "closed",
                    if profile.include_closed {
                        "true"
                    } else {
                        "false"
                    },
                );
                query.append_pair("limit", &limit.to_string());
                query.append_pair("offset", &offset.to_string());
                query.append_pair("order", "volume24hr");
                query.append_pair("ascending", "false");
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
                    "Gamma events returned HTTP {status}"
                )));
            }
            let page: Value = response
                .json()
                .await
                .map_err(|error| PublicApiError::Json(error.to_string()))?;
            let rows = page.as_array().ok_or_else(|| {
                PublicApiError::Protocol("Gamma events page must be an array".to_string())
            })?;
            let count = rows.len();
            all_events.extend(rows.iter().cloned());
            if count < limit {
                break;
            }
            offset += limit;
            if offset > 100_000 {
                return Err(PublicApiError::Protocol(
                    "Gamma pagination exceeded safety limit".to_string(),
                ));
            }
        }
        let canonical = serde_json::to_vec(&all_events)
            .map_err(|error| PublicApiError::Json(error.to_string()))?;
        let source_hash = hex::encode(Sha256::digest(canonical));
        parse_catalog_page(
            profile,
            &Value::Array(all_events),
            observed_at_ms,
            &source_hash,
        )
        .map_err(|error| PublicApiError::Protocol(error.to_string()))
    }

    pub async fn fetch_books(
        &self,
        tokens: &[String],
    ) -> Result<Vec<BookSnapshot>, PublicApiError> {
        let url = self
            .clob_base
            .join("/books")
            .map_err(|error| PublicApiError::Transport(error.to_string()))?;
        let body = tokens
            .iter()
            .map(|token| serde_json::json!({"token_id": token}))
            .collect::<Vec<_>>();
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
        let mut returned_token_ids = Vec::new();
        let mut returned = HashSet::new();
        for book in &books {
            if returned.insert(book.token_id.clone()) {
                returned_token_ids.push(book.token_id.clone());
            }
        }
        let mut missing_token_ids = Vec::new();
        let mut missing = HashSet::new();
        for token in tokens {
            if !returned.contains(token.as_str()) && missing.insert(token.clone()) {
                missing_token_ids.push(token.clone());
            }
        }
        if !missing_token_ids.is_empty() {
            return Err(PublicApiError::IncompleteBooks {
                returned_token_ids,
                missing_token_ids,
            });
        }
        Ok(books)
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
            .http
            .get(url)
            .send()
            .await
            .map_err(|error| PublicApiError::Transport(error.to_string()))?;
        let status = response.status();
        if !status.is_success() {
            return Err(PublicApiError::Transport(format!(
                "Data API trades returned HTTP {status}"
            )));
        }
        let payload: Value = response
            .json()
            .await
            .map_err(|error| PublicApiError::Json(error.to_string()))?;
        parse_trade_page(&payload)
    }
}
