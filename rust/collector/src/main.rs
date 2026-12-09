#![recursion_limit = "256"]

use anyhow::{bail, Context, Result};
use clap::{Parser, Subcommand, ValueEnum};
use polyweather_collector::book::ContinuityPolicy;
use polyweather_collector::catalog::{ProfileSpec, ShardCapacity};
use polyweather_collector::client::PublicClient;
use polyweather_collector::collector::{run_collector, CollectorOptions};
use polyweather_collector::coverage::{
    measure_storage, scan_journal_path_with_postrun, scan_journal_with_postrun,
    IndependentDenominators,
};
use polyweather_collector::denominators::{
    attested_denominators_json, parse_coverage_window_json, sha256_hex,
    sweep_public_trade_denominator, DenominatorSweepOptions, DenominatorWindow,
};
use polyweather_collector::journal::{read_journal_part, EventPayload, JournalRecord};
use polyweather_collector::model::MarketMetadata;
use polyweather_collector::postrun::{
    read_membership_snapshot, resolution_from_gamma, PostrunResolutionEvidence, POSTRUN_SCHEMA,
};
use polyweather_collector::readiness::{evaluate_readiness, ReadinessPolicy};
use polyweather_collector::replay::{
    replay_journal_path, replay_journal_path_for_tokens, replay_records, ReplayClock,
};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::time::Duration;

#[derive(Debug, Parser)]
#[command(
    name = "polyweather-collector",
    version,
    about = "Read-only Polymarket public market data collector"
)]
struct Cli {
    /// Read journals written before the SessionEnd marker existed.
    ///
    /// An unclosed journal cannot be distinguished from a truncated one, so
    /// this is opt-in and every report produced under it must be labelled
    /// unverified.
    #[arg(long, global = true, default_value_t = false)]
    allow_unverified_journal: bool,
    /// Replace an existing evidence file instead of refusing the write.
    ///
    /// Evidence outputs are append-only by default: re-running a command with
    /// the same `--out` must be an explicit operator decision, never a silent
    /// clobber of the earlier artifact.
    #[arg(long, global = true, default_value_t = false)]
    allow_overwrite: bool,
    #[command(subcommand)]
    command: Command,
}

#[derive(Debug, Subcommand)]
enum Command {
    /// Print the exact executable digest and build-time source commit.
    BuildInfo,
    /// Fetch one public Gamma catalog snapshot.
    Catalog {
        #[arg(long, default_value = "rust/profiles/weather.toml")]
        profile: PathBuf,
        #[arg(long)]
        out: Option<PathBuf>,
        #[arg(long)]
        proxy: Option<String>,
    },
    /// Run a public-market collection session.
    Collect {
        #[arg(long, default_value = "rust/profiles/weather.toml")]
        profile: PathBuf,
        #[arg(long, default_value = "data/rust")]
        out: PathBuf,
        #[arg(long, value_parser = parse_duration_arg)]
        duration: Option<Duration>,
        #[arg(long)]
        max_events: Option<u64>,
        #[arg(long)]
        max_markets: Option<usize>,
        #[arg(long)]
        proxy: Option<String>,
        #[arg(long)]
        ws_url: Option<String>,
        /// Stop cleanly when free space on the output filesystem falls below
        /// this reserve. Zero disables the guard.
        #[arg(long, default_value_t = 0)]
        min_free_gib: u64,
    },
    /// Fetch public Gamma resolution evidence for 1..=20 conditions.
    Resolution {
        #[arg(long, required = true)]
        condition: Vec<String>,
        #[arg(long)]
        proxy: Option<String>,
    },
    /// Fetch post-run public Gamma resolution evidence for every admitted condition.
    ResolutionSweep {
        #[arg(long, required = true)]
        events: PathBuf,
        #[arg(long, required = true)]
        out: PathBuf,
        #[arg(long)]
        proxy: Option<String>,
        #[arg(long, default_value_t = 20)]
        batch_size: usize,
        #[arg(long, default_value_t = 500)]
        pause_ms: u64,
        #[arg(long, default_value_t = 0)]
        max_conditions: usize,
    },
    /// Re-query public trades and Gamma post-run evidence to attest independent
    /// readiness denominators.
    DenominatorSweep {
        #[arg(long, required = true)]
        events: PathBuf,
        #[arg(long, required = true)]
        coverage: PathBuf,
        #[arg(long, required = true)]
        postrun: PathBuf,
        #[arg(long, required = true)]
        out_export: PathBuf,
        #[arg(long, required = true)]
        out_attested: PathBuf,
        #[arg(long)]
        proxy: Option<String>,
        #[arg(long, default_value_t = 4)]
        workers: usize,
        #[arg(long, default_value_t = 1000)]
        page_limit: u32,
        #[arg(long, default_value_t = 10)]
        max_pages_per_condition: usize,
        #[arg(long, default_value_t = 8)]
        requests_per_second: u64,
    },
    /// Replay one or more journal files by receive or exchange time.
    Replay {
        #[arg(long, required = true)]
        events: Vec<PathBuf>,
        #[arg(long)]
        token: Vec<String>,
        #[arg(long, default_value = "receive")]
        clock: ClockArg,
        #[arg(long)]
        at_ms: Option<i64>,
        /// Profile whose continuity policy governs replay book readiness.
        /// When omitted, the repository profile is located from the current
        /// working directory or executable path.
        #[arg(long)]
        profile: Option<PathBuf>,
    },
    /// Evaluate data coverage and MM readiness without making a PnL claim.
    Coverage {
        #[arg(long, required = true)]
        events: Vec<PathBuf>,
        #[arg(long, default_value = "rust/profiles/weather.toml")]
        profile: PathBuf,
        #[arg(long, default_value_t = 0)]
        expected_trades: u64,
        #[arg(long, default_value_t = 0)]
        lifecycle_expected: u64,
        /// Attested independent denominator counts. Required whenever
        /// --expected-trades or --lifecycle-expected is supplied.
        #[arg(long)]
        denominators: Option<PathBuf>,
        #[arg(long)]
        resolutions: Option<PathBuf>,
    },
    /// Emit the pilot storage and coverage report.
    PilotReport {
        #[arg(long, required = true)]
        events: Vec<PathBuf>,
        #[arg(long, default_value = "rust/profiles/weather.toml")]
        profile: PathBuf,
        #[arg(long, default_value_t = 0)]
        expected_trades: u64,
        #[arg(long, default_value_t = 0)]
        lifecycle_expected: u64,
        /// Attested independent denominator counts. Required whenever
        /// --expected-trades or --lifecycle-expected is supplied.
        #[arg(long)]
        denominators: Option<PathBuf>,
        #[arg(long)]
        resolutions: Option<PathBuf>,
    },
    /// Replay public events through the bounded queue/fill simulator.
    Simulate {
        #[arg(long, required = true)]
        events: Vec<PathBuf>,
        #[arg(long, default_value = "rust/profiles/weather.toml")]
        profile: PathBuf,
        #[arg(long)]
        token: String,
        #[arg(long, value_enum)]
        side: SideArg,
        #[arg(long, value_parser = parse_decimal_arg)]
        price: rust_decimal::Decimal,
        #[arg(long, value_parser = parse_decimal_arg)]
        size: rust_decimal::Decimal,
        #[arg(long, value_parser = parse_decimal_arg, default_value = "1")]
        participation: rust_decimal::Decimal,
        #[arg(long, default_value_t = 0)]
        latency_ms: u64,
        #[arg(long)]
        entry_at_ms: Option<i64>,
    },
    /// Decide whether the seven-day window may start from a pilot coverage
    /// report. Exits non-zero when the launch is blocked.
    LaunchDecision {
        #[arg(long, required = true)]
        coverage: PathBuf,
        #[arg(long, required = true)]
        out: PathBuf,
    },
    /// Replay one condition's legs through a shared queue/fill portfolio.
    SimulatePortfolio {
        #[arg(long, required = true)]
        events: Vec<PathBuf>,
        #[arg(long, default_value = "rust/profiles/weather.toml")]
        profile: PathBuf,
        /// Repeatable order spec: <token_id>:<buy|sell>:<price>:<size>
        /// optionally followed by :<cancel_at_ms> or by
        /// :<cancel_at_ms|_>:<replace_at_ms|_>:<replace_price|_>:<replace_size|_>
        #[arg(long = "order", required = true, value_parser = parse_order_arg)]
        orders: Vec<SimulationOrderArg>,
        #[arg(long, value_parser = parse_decimal_arg, default_value = "1")]
        participation: rust_decimal::Decimal,
        #[arg(long, default_value_t = 0)]
        latency_ms: u64,
        #[arg(long)]
        entry_at_ms: Option<i64>,
    },
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum SideArg {
    Buy,
    Sell,
}

#[derive(Debug, Clone)]
struct SimulationOrderArg {
    token_id: String,
    side: polyweather_collector::model::Side,
    price: rust_decimal::Decimal,
    size: rust_decimal::Decimal,
    cancel_at_ms: Option<i64>,
    replace_at_ms: Option<i64>,
    replace_price: Option<rust_decimal::Decimal>,
    replace_size: Option<rust_decimal::Decimal>,
}

fn parse_order_arg(raw: &str) -> Result<SimulationOrderArg, String> {
    let parts = raw.split(':').collect::<Vec<_>>();
    if !matches!(parts.len(), 4 | 5 | 8) {
        return Err(
            "order must be <token_id>:<buy|sell>:<price>:<size>[:<cancel_at_ms>] or \
             <token_id>:<buy|sell>:<price>:<size>:<cancel_at_ms|_>:<replace_at_ms|_>:<replace_price|_>:<replace_size|_>"
                .to_string(),
        );
    }
    let token_id = parts[0].trim();
    if token_id.is_empty() {
        return Err("order token id must be non-empty".to_string());
    }
    let side = match parts[1].trim().to_ascii_lowercase().as_str() {
        "buy" => polyweather_collector::model::Side::Buy,
        "sell" => polyweather_collector::model::Side::Sell,
        other => {
            return Err(format!(
                "invalid order side {other:?}; expected buy or sell"
            ))
        }
    };
    let price = parts[2]
        .trim()
        .parse::<rust_decimal::Decimal>()
        .map_err(|_| format!("invalid order price {:?}", parts[2]))?;
    let size = parts[3]
        .trim()
        .parse::<rust_decimal::Decimal>()
        .map_err(|_| format!("invalid order size {:?}", parts[3]))?;
    let parse_optional_i64 = |value: &str, field: &str| -> Result<Option<i64>, String> {
        if value.trim().is_empty() || value.trim() == "_" {
            return Ok(None);
        }
        let parsed = value
            .trim()
            .parse::<i64>()
            .map_err(|_| format!("invalid {field} {:?}", value))?;
        if parsed < 0 {
            return Err(format!("{field} must be non-negative"));
        }
        Ok(Some(parsed))
    };
    let parse_optional_decimal =
        |value: &str, field: &str| -> Result<Option<rust_decimal::Decimal>, String> {
            if value.trim().is_empty() || value.trim() == "_" {
                return Ok(None);
            }
            value
                .trim()
                .parse::<rust_decimal::Decimal>()
                .map(Some)
                .map_err(|_| format!("invalid {field} {:?}", value))
        };
    let cancel_at_ms = if parts.len() >= 5 {
        parse_optional_i64(parts[4], "cancel_at_ms")?
    } else {
        None
    };
    let (replace_at_ms, replace_price, replace_size) = if parts.len() == 8 {
        (
            parse_optional_i64(parts[5], "replace_at_ms")?,
            parse_optional_decimal(parts[6], "replace_price")?,
            parse_optional_decimal(parts[7], "replace_size")?,
        )
    } else {
        (None, None, None)
    };
    if replace_at_ms.is_some() && (replace_price.is_none() || replace_size.is_none()) {
        return Err(
            "a replacement requires replace_at_ms, replace_price and replace_size".to_string(),
        );
    }
    if replace_at_ms.is_none() && (replace_price.is_some() || replace_size.is_some()) {
        return Err("replace_price/replace_size require replace_at_ms".to_string());
    }
    if cancel_at_ms.is_some() && replace_at_ms.is_some() {
        return Err("cancel_at_ms and replace_at_ms cannot both be scheduled".to_string());
    }
    Ok(SimulationOrderArg {
        token_id: token_id.to_string(),
        side,
        price,
        size,
        cancel_at_ms,
        replace_at_ms,
        replace_price,
        replace_size,
    })
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum ClockArg {
    Receive,
    Exchange,
}

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| "polyweather_collector=info".into()),
        )
        .try_init()
        .ok();
    let cli = Cli::parse();
    polyweather_collector::journal::set_allow_unverified_journal(cli.allow_unverified_journal);
    let allow_overwrite = cli.allow_overwrite;
    match cli.command {
        Command::BuildInfo => {
            let provenance = polyweather_collector::provenance::Provenance::current();
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "schema": "polyweather.build_info.v1",
                    "binary_version": provenance.binary_version,
                    "git_sha": provenance.git_sha,
                    "binary_sha256": provenance.binary_sha256,
                }))?
            );
        }
        Command::Catalog {
            profile,
            out,
            proxy,
        } => {
            let profile = load_profile(&profile)?;
            let client = PublicClient::new(proxy.as_deref())?;
            let page = client
                .fetch_catalog(&profile, now_ms())
                .await
                .context("fetch catalog")?;
            let value = json!({
                "schema": "polyweather.catalog_page.v1",
                "observed_at_ms": page.observed_at_ms,
                "source_sha256": page.source_sha256,
                "market_count": page.markets.len(),
                "leg_count": page.markets.iter().map(|m| m.outcomes.len()).sum::<usize>(),
                "conflicting_conditions": page.conflicting_conditions,
                "markets": page.markets,
            });
            write_or_print(out.as_deref(), &value, allow_overwrite)?;
        }
        Command::Collect {
            profile,
            out,
            duration,
            max_events,
            max_markets,
            proxy,
            ws_url,
            min_free_gib,
        } => {
            let mut options = CollectorOptions::new(profile, out);
            options.duration = duration;
            options.max_events = max_events;
            options.max_markets = max_markets;
            options.proxy = proxy;
            options.min_free_bytes =
                (min_free_gib > 0).then(|| min_free_gib.saturating_mul(1024 * 1024 * 1024));
            if let Some(ws_url) = ws_url {
                options.ws_url = ws_url;
            }
            let report = run_collector(options).await?;
            println!("{}", serde_json::to_string_pretty(&report)?);
            if !collect_exit_is_success(&report.stop_reason, &report.status) {
                bail!(
                    "collector ended with stop_reason {} and status {}",
                    report.stop_reason,
                    report.status
                );
            }
        }
        Command::Resolution { condition, proxy } => {
            let client = PublicClient::new(proxy.as_deref())?;
            let page = client
                .fetch_gamma_resolutions(&condition)
                .await
                .context("fetch Gamma resolutions")?;
            let rows = page
                .rows
                .iter()
                .map(|row| {
                    json!({
                        "condition_id": row.condition_id,
                        "closed": row.closed,
                        "closed_time_ms": row.closed_time_ms,
                        "uma_resolution_status": row.uma_resolution_status,
                        "exact_settlement": row.exact_settlement,
                        "winning_token_id": row.winning_token_id,
                        "outcomes": row.outcomes.iter().map(|outcome| json!({
                            "token_id": outcome.token_id,
                            "label": outcome.label,
                            "price": outcome.price.map(|value| value.to_string()),
                        })).collect::<Vec<_>>(),
                    })
                })
                .collect::<Vec<_>>();
            let value = json!({
                "schema": "polyweather.gamma_resolution_page.v1",
                "requested_conditions": condition,
                "rows": rows,
                "invalid_rows": page.invalid_rows,
                "pnl_status": polyweather_collector::PNL_STATUS,
                "production": polyweather_collector::PRODUCTION_STATUS,
            });
            println!("{}", serde_json::to_string_pretty(&value)?);
        }
        Command::ResolutionSweep {
            events,
            out,
            proxy,
            batch_size,
            pause_ms,
            max_conditions,
        } => {
            if events == out
                || (out.exists() && events.canonicalize().ok() == out.canonicalize().ok())
            {
                bail!("resolution-sweep output must not overwrite the source journal");
            }
            let (session_id, markets) = read_membership_snapshot(&events)
                .with_context(|| format!("read membership snapshot from {}", events.display()))?;
            // Record the pre-truncation count so a `--max-conditions` sweep can
            // never be mistaken for a complete one.
            let admitted_conditions = markets.len();
            let mut admitted = markets.into_values().collect::<Vec<_>>();
            let swept_conditions = apply_max_conditions(&mut admitted, max_conditions);
            let batch_size = batch_size.clamp(1, 20);
            let batch_count = admitted.len().div_ceil(batch_size);
            let client = PublicClient::new(proxy.as_deref())?;
            tracing::info!(
                conditions = admitted.len(),
                batches = batch_count,
                batch_size,
                "starting post-run Gamma resolution sweep"
            );
            let mut conditions = Vec::with_capacity(admitted.len());
            let mut invalid_rows = 0usize;
            for (batch_index, batch) in admitted.chunks(batch_size).enumerate() {
                tracing::info!(
                    batch = batch_index + 1,
                    batches = batch_count,
                    conditions = batch.len(),
                    "fetching post-run Gamma resolution batch"
                );
                let condition_ids = batch
                    .iter()
                    .map(|market| market.condition_id.clone())
                    .collect::<Vec<_>>();
                let page = {
                    let mut attempt = 0;
                    loop {
                        attempt += 1;
                        match client.fetch_gamma_resolutions(&condition_ids).await {
                            Ok(page) => break page,
                            Err(error) if attempt < 3 => {
                                tracing::warn!(
                                    batch = batch_index + 1,
                                    attempt,
                                    error = %error,
                                    "transient Gamma resolution fetch failure; retrying"
                                );
                                tokio::time::sleep(Duration::from_millis(500 * attempt as u64))
                                    .await;
                            }
                            Err(error) => {
                                return Err(error).with_context(|| {
                                    format!(
                                        "fetch Gamma resolutions for batch {} of {}",
                                        batch_index + 1,
                                        batch_count
                                    )
                                })
                            }
                        }
                    }
                };
                let observed_at_ms = now_ms();
                invalid_rows = invalid_rows.saturating_add(page.invalid_rows);
                let rows_by_condition = page
                    .rows
                    .iter()
                    .map(|row| (row.condition_id.as_str(), row))
                    .collect::<BTreeMap<_, _>>();
                for market in batch {
                    conditions.push(resolution_from_gamma(
                        market,
                        rows_by_condition.get(market.condition_id.as_str()).copied(),
                        observed_at_ms,
                    ));
                }
                if pause_ms > 0 && batch_index + 1 < batch_count {
                    tokio::time::sleep(Duration::from_millis(pause_ms)).await;
                }
            }
            let generated_at_ms = now_ms();
            let source_journal_sha256 = sha256_file(&events)?;
            let source_journal_bytes = std::fs::metadata(&events)
                .with_context(|| format!("stat source journal {}", events.display()))?
                .len();
            let evidence = PostrunResolutionEvidence {
                schema: POSTRUN_SCHEMA.to_string(),
                generated_at_ms,
                source_journal: events.to_string_lossy().to_string(),
                source_journal_sha256: Some(source_journal_sha256),
                source_journal_bytes: Some(source_journal_bytes),
                session_id,
                postrun: true,
                conditions,
                note: format!(
                    "postrun=true; public Gamma close/settlement evidence is not backdated into event-time replay; invalid_gamma_rows={invalid_rows}"
                ),
                admitted_conditions,
                swept_conditions,
                sweep_complete: sweep_is_complete(admitted_conditions, swept_conditions),
            };
            write_or_print(
                Some(&out),
                &serde_json::to_value(evidence)?,
                allow_overwrite,
            )?;
        }
        Command::DenominatorSweep {
            events,
            coverage,
            postrun,
            out_export,
            out_attested,
            proxy,
            workers,
            page_limit,
            max_pages_per_condition,
            requests_per_second,
        } => {
            if out_export == out_attested {
                bail!("trade export and attested denominator outputs must be different files");
            }
            let coverage_bytes = std::fs::read(&coverage)
                .with_context(|| format!("read coverage report {}", coverage.display()))?;
            let (coverage_session, window) = parse_coverage_window_json(&coverage_bytes)?;
            let (journal_session, markets) = read_membership_snapshot(&events)
                .with_context(|| format!("read membership snapshot from {}", events.display()))?;
            if coverage_session != journal_session {
                bail!(
                    "coverage report session {coverage_session} does not match journal session {journal_session}"
                );
            }
            let postrun_evidence = PostrunResolutionEvidence::load(&postrun)
                .with_context(|| "load post-run Gamma resolution evidence")?;
            if postrun_evidence.session_id != journal_session {
                bail!(
                    "post-run evidence session {} does not match journal session {journal_session}",
                    postrun_evidence.session_id
                );
            }
            if !same_file_path(&postrun_evidence.source_journal, &events) {
                bail!(
                    "post-run evidence source journal {} does not match {}",
                    postrun_evidence.source_journal,
                    events.display()
                );
            }
            verify_postrun_journal_binding(&postrun_evidence, &events)?;
            if postrun_evidence.admitted_conditions != markets.len() {
                bail!(
                    "post-run evidence admitted {} condition(s), but the journal membership has {}",
                    postrun_evidence.admitted_conditions,
                    markets.len()
                );
            }
            if !postrun_evidence.sweep_complete {
                bail!(
                    "post-run Gamma evidence is incomplete: admitted={} swept={}",
                    postrun_evidence.admitted_conditions,
                    postrun_evidence.swept_conditions
                );
            }
            let (missing, invalid) = postrun_evidence.resolution_health();
            if missing != 0 || invalid != 0 {
                bail!(
                    "post-run Gamma evidence contains {missing} missing and {invalid} inconsistent condition row(s); refusing to attest denominators"
                );
            }
            let client = PublicClient::new(proxy.as_deref())?;
            let generated_at_ms = now_ms();
            tracing::info!(
                conditions = markets.len(),
                workers,
                page_limit,
                max_pages_per_condition,
                requests_per_second,
                "starting independent public trade denominator re-sweep"
            );
            let export = sweep_public_trade_denominator(
                &client,
                journal_session.clone(),
                window,
                &markets,
                DenominatorSweepOptions {
                    workers,
                    page_limit,
                    max_pages_per_condition,
                    requests_per_second,
                },
                generated_at_ms,
            )
            .await?;
            write_or_print(
                Some(&out_export),
                &serde_json::to_value(&export)?,
                allow_overwrite,
            )?;
            if !export.sweep_complete {
                bail!(
                    "independent trade denominator export is incomplete: {} condition(s) failed; refusing to attest",
                    export.incomplete_conditions
                );
            }
            if export.unique_trades == 0 {
                bail!("independent trade denominator is zero; refusing to attest");
            }
            let lifecycle_closes =
                postrun_evidence.closed_within(window.started_at_ms, window.ended_at_ms) as u64;
            if lifecycle_closes == 0 {
                bail!("post-run evidence has no lifecycle closes inside the journal window");
            }
            let trade_export_sha256 =
                sha256_hex(&std::fs::read(&out_export).with_context(|| {
                    format!("read trade denominator export {}", out_export.display())
                })?);
            let postrun_sha256 = sha256_hex(
                &std::fs::read(&postrun)
                    .with_context(|| "read post-run evidence for attestation hash")?,
            );
            let source = format!(
                "independent public Data API condition re-sweep ({}) + Gamma postrun evidence; trade_export_sha256={trade_export_sha256}; postrun_sha256={postrun_sha256}; expected_public_trades={}; lifecycle_closes={lifecycle_closes}; session={}; window={}..{}",
                export.conditions.len(),
                export.unique_trades,
                journal_session,
                window.started_at_ms,
                window.ended_at_ms
            );
            let combined_source_sha256 = attested_source_sha256(AttestedSourceHash {
                source: &source,
                trade_export_sha256: &trade_export_sha256,
                postrun_sha256: &postrun_sha256,
                observed_at_ms: generated_at_ms,
                expected_public_trades: export.unique_trades,
                lifecycle_closes,
                session_id: &journal_session,
                window,
            });
            let mut attested = attested_denominators_json(
                &source,
                &combined_source_sha256,
                generated_at_ms,
                export.unique_trades,
                lifecycle_closes,
            )?;
            if let Some(object) = attested.as_object_mut() {
                object.insert(
                    "trade_export_sha256".to_string(),
                    serde_json::json!(trade_export_sha256),
                );
                object.insert(
                    "postrun_evidence_sha256".to_string(),
                    serde_json::json!(postrun_sha256),
                );
                object.insert("session_id".to_string(), serde_json::json!(journal_session));
                object.insert(
                    "window".to_string(),
                    serde_json::json!({
                        "started_at_ms": window.started_at_ms,
                        "ended_at_ms": window.ended_at_ms,
                    }),
                );
            }
            write_or_print(Some(&out_attested), &attested, allow_overwrite)?;
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "schema": "polyweather.denominator_sweep_report.v1",
                    "session_id": journal_session,
                    "conditions": export.conditions.len(),
                    "unique_trades": export.unique_trades,
                    "lifecycle_closes": lifecycle_closes,
                    "trade_export_sha256": trade_export_sha256,
                    "postrun_evidence_sha256": postrun_sha256,
                    "attested_path": out_attested.to_string_lossy(),
                    "pnl_status": polyweather_collector::PNL_STATUS,
                    "production": polyweather_collector::PRODUCTION_STATUS,
                }))?
            );
        }
        Command::Replay {
            events,
            token,
            clock,
            at_ms,
            profile,
        } => {
            let replay_clock = match clock {
                ClockArg::Receive => ReplayClock::Receive,
                ClockArg::Exchange => ReplayClock::Exchange,
            };
            let profile_path = profile.unwrap_or_else(default_profile_path);
            let (profile, profile_sha256) = load_profile_with_sha256(&profile_path)?;
            let continuity_policy = profile_continuity_policy(&profile)?;
            let require_hash_verification = continuity_policy.requires_hash_verification();
            let (engine, input_records) = if events.len() == 1
                && events[0].is_file()
                && at_ms.is_none()
            {
                if token.is_empty() {
                    let engine =
                        replay_journal_path(replay_clock, &events[0], 100_000, continuity_policy)?;
                    let records = engine.summary().records;
                    (engine, records)
                } else {
                    replay_journal_path_for_tokens(
                        replay_clock,
                        &events[0],
                        &token,
                        100_000,
                        continuity_policy,
                    )?
                }
            } else {
                let records = load_records(&events)?;
                let filtered = filter_records(&records, clock, at_ms);
                let count = filtered.len() as u64;
                (
                    replay_records(replay_clock, &filtered, continuity_policy)?,
                    count,
                )
            };
            let snapshots = token
                .iter()
                .map(|token| {
                    let view = engine.snapshot(token);
                    let view = view
                        .map(|view| {
                            json!({
                                "token_id": view.token_id,
                                "shard": view.shard,
                                "generation": view.generation,
                                "ready": view.ready,
                                "execution_ready": view.execution_ready,
                                "repair_required": view.repair_required,
                                "bbo_verified": view.bbo_verified,
                                "pending_mismatch": view.pending_mismatch,
                                "version": view.version,
                                "best_bid": view.best_bid.map(|v| v.to_string()),
                                "best_ask": view.best_ask.map(|v| v.to_string()),
                                "bids": view.bids.iter().map(|l| json!({"price": l.price.to_string(), "size": l.size.to_string()})).collect::<Vec<_>>(),
                                "asks": view.asks.iter().map(|l| json!({"price": l.price.to_string(), "size": l.size.to_string()})).collect::<Vec<_>>(),
                                "exchange_sequence": view.exchange_sequence,
                                "exchange_ts_ms": view.exchange_ts_ms,
                                "received_ts_ms": view.received_ts_ms,
                                "tick_size": view.tick_size.map(|v| v.to_string()),
                                "min_order_size": view.min_order_size.map(|v| v.to_string()),
                            })
                        })
                        .unwrap_or(serde_json::Value::Null);
                    (token.clone(), view)
                })
                .collect::<serde_json::Map<_, _>>();
            let clock_name = match clock {
                ClockArg::Receive => "receive",
                ClockArg::Exchange => "exchange",
            };
            let value = json!({
                "schema": "polyweather.replay_report.v1",
                "clock": clock_name,
                "pit_safe": matches!(clock, ClockArg::Receive),
                "journal_verified": !cli.allow_unverified_journal,
                "journal_verification_note": if cli.allow_unverified_journal {
                    "journal was read with --allow-unverified-journal; it is not completed-window evidence"
                } else {
                    "journal terminated with SessionEnd and passed the hash/sequence checks"
                },
                "profile": {
                    "path": profile_path.to_string_lossy(),
                    "sha256": profile_sha256,
                },
                "continuity_policy": profile.continuity_policy,
                "hash_verification_required": require_hash_verification,
                "records": input_records,
                "summary": {
                    "records": engine.summary().records,
                    "out_of_scope_events": engine.summary().out_of_scope_events,
                    "duplicate_public_trades": engine.summary().duplicate_public_trades,
                    "future_observed_events": engine.summary().future_observed_events,
                    "gaps": engine.summary().gaps,
                    "touch_mismatches": engine.summary().touch_mismatches,
                    "reconnects": engine.summary().reconnects,
                    "ready_tokens": engine.summary().ready_tokens,
                    "execution_ready_tokens": engine.summary().execution_ready_tokens,
                    "hash_verified_snapshots": engine.book_stats().hash_verified_snapshots,
                    "hash_unverified_snapshots": engine.book_stats().hash_unverified_snapshots,
                    "hash_verified_deltas": engine.book_stats().hash_verified_deltas,
                    "hash_unverified_deltas": engine.book_stats().hash_unverified_deltas,
                    "hash_mismatches": engine.book_stats().hash_mismatches,
                    "bbo_verified_deltas": engine.book_stats().bbo_verified_deltas,
                    "hash_context_pending_tokens": engine.book_stats().hash_context_pending_tokens,
                    "shard_rebalances": engine.summary().shard_rebalances,
                    "last_shard_rebalance_observed_at_ms": engine.summary().last_shard_rebalance_observed_at_ms,
                    "canonical_public_trades": engine.trades().len(),
                    "settlements": engine.settlements().len(),
                    "lifecycle_conditions": engine.lifecycle().len(),
                    "last_received_at_ms": engine.summary().last_received_at_ms,
                },
                "snapshots": snapshots,
                "pnl_status": polyweather_collector::PNL_STATUS,
                "production": polyweather_collector::PRODUCTION_STATUS,
            });
            // A replay report is evidence, so it names the binary that
            // produced it; a stale binary must be diagnosable from the
            // artifact alone. See `polyweather_collector::provenance`.
            let mut value = value;
            if let Some(object) = value.as_object_mut() {
                object.insert(
                    "provenance".to_string(),
                    json!(polyweather_collector::provenance::Provenance::for_events(
                        &events
                    )),
                );
                let (session_id, session_id_note) = journal_session_id(&events);
                object.insert("session_id".to_string(), json!(session_id));
                object.insert("session_id_note".to_string(), json!(session_id_note));
            }
            println!("{}", serde_json::to_string_pretty(&value)?);
        }
        Command::Coverage {
            events,
            profile,
            expected_trades,
            lifecycle_expected,
            denominators,
            resolutions,
        }
        | Command::PilotReport {
            events,
            profile,
            expected_trades,
            lifecycle_expected,
            denominators,
            resolutions,
        } => {
            // A bare integer is not provenance: `--expected-trades 1` used to
            // be labelled an independent denominator and made coverage pass.
            // An attested file names its own source and is hash-bound.
            if (expected_trades > 0 || lifecycle_expected > 0) && denominators.is_none() {
                bail!(
                    "--expected-trades/--lifecycle-expected require --denominators, \
                     an attested JSON file naming the independent source and its counts"
                );
            }
            let attested = denominators
                .as_deref()
                .map(load_attested_denominators)
                .transpose()?;
            if let Some(attested) = &attested {
                if expected_trades > 0 && expected_trades != attested.expected_public_trades {
                    bail!(
                        "--expected-trades {expected_trades} does not match the attested count {}",
                        attested.expected_public_trades
                    );
                }
                if lifecycle_expected > 0 && lifecycle_expected != attested.lifecycle_closes {
                    bail!(
                        "--lifecycle-expected {lifecycle_expected} does not match the attested count {}",
                        attested.lifecycle_closes
                    );
                }
            }
            // A bare integer is never an independent denominator. Only the
            // explicitly typed, source-bound form reaches the coverage
            // library and can set the IndependentSupplied basis.
            let independent = attested
                .as_ref()
                .map(|value| {
                    IndependentDenominators::new(
                        value.expected_public_trades,
                        value.lifecycle_closes,
                        value.source.clone(),
                        value.source_sha256.clone(),
                        value.observed_at_ms,
                        value.session_id.clone(),
                        value.window,
                    )
                })
                .transpose()?;
            let profile_path = profile.clone();
            let (profile, profile_sha256) = load_profile_with_sha256(&profile_path)?;
            let continuity_policy = profile_continuity_policy(&profile)?;
            let postrun = resolutions
                .as_deref()
                .map(PostrunResolutionEvidence::load)
                .transpose()?;
            if let Some(postrun) = &postrun {
                if events.len() != 1 || !events[0].is_file() {
                    bail!("post-run evidence requires exactly one journal file");
                }
                if !same_file_path(&postrun.source_journal, &events[0]) {
                    bail!(
                        "post-run evidence source journal {} does not match {}",
                        postrun.source_journal,
                        events[0].display()
                    );
                }
                verify_postrun_journal_binding(postrun, &events[0])?;
            }
            let mut scan = if events.len() == 1 && events[0].is_file() {
                scan_journal_path_with_postrun(
                    &events[0],
                    independent.as_ref(),
                    None,
                    100_000,
                    postrun.as_ref(),
                    continuity_policy,
                )?
            } else {
                let records = load_records(&events)?;
                let duration_ms = records
                    .iter()
                    .map(|record| record.received_at_ms)
                    .max()
                    .unwrap_or(0)
                    .saturating_sub(
                        records
                            .iter()
                            .map(|record| record.received_at_ms)
                            .min()
                            .unwrap_or(0),
                    )
                    .max(0) as u64;
                let storage = measure_storage(&events, records.len() as u64, duration_ms).ok();
                scan_journal_with_postrun(
                    &records,
                    independent.as_ref(),
                    storage,
                    postrun.as_ref(),
                    continuity_policy,
                )?
            };
            if let Some(first) = events.first() {
                scan.facts.collector_append_errors = collector_append_errors_from_siblings(first);
                scan.facts.collector_parse_errors = collector_parse_errors_from_siblings(first);
                // Capacity evidence is required for a collector-produced
                // journal. An old session without the object is unknown, not
                // a pass; readiness must fail closed.
                scan.facts.shard_capacity_ok = false;
                if let Some(capacity) = collector_shard_capacity_from_siblings(first) {
                    scan.facts.shard_capacity_ok = capacity.readiness_ok();
                    scan.shard_capacity = Some(capacity);
                }
            }
            if scan.facts.storage.is_none() {
                let duration_ms = scan
                    .facts
                    .session_ended_at_ms
                    .saturating_sub(scan.facts.session_started_at_ms)
                    .max(0) as u64;
                scan.facts.storage = if scan.logical_bytes > 0 {
                    polyweather_collector::coverage::measure_storage_fast(
                        &events,
                        scan.replay.records,
                        duration_ms,
                        scan.logical_bytes,
                    )
                    .ok()
                } else {
                    measure_storage(&events, scan.replay.records, duration_ms).ok()
                };
            }
            let policy = ReadinessPolicy::from_profile(&profile);
            let mut readiness = evaluate_readiness(&policy, &scan.facts);
            if cli.allow_unverified_journal {
                readiness = downgrade_unverified_readiness(readiness);
            }
            // An unclosed journal may be truncated, so its numbers are not
            // evidence of completeness and must be labelled.
            let journal_verified = !cli.allow_unverified_journal;
            let journal_note = if cli.allow_unverified_journal {
                Some("read with --allow-unverified-journal: the journal has no SessionEnd marker, so it may be truncated and these figures are unverified")
            } else {
                None
            };
            let value = json!({
                "schema": "polyweather.coverage_report.v1",
                "profile": {
                    "path": profile_path.to_string_lossy(),
                    "sha256": profile_sha256,
                },
                "continuity_policy": scan.continuity_policy,
                "hash_verification_required": scan.hash_verification_required,
                "membership_epochs": scan.membership_epochs,
                "catalog_polls": scan.catalog_polls,
                "catalog_incomplete_polls": scan.catalog_incomplete_polls,
                "catalog_complete": scan.facts.catalog_complete,
                "catalog_complete_polls": scan.catalog_complete_polls,
                "catalog_offset_fallback_polls": scan.catalog_offset_fallback_polls,
                "catalog_max_gap_ms": scan.catalog_max_gap_ms,
                "postrun_missing_conditions": scan.postrun_missing_conditions,
                "postrun_invalid_conditions": scan.postrun_invalid_conditions,
                "resolution_evidence_complete": scan.facts.resolution_evidence_complete,
                "collector_append_errors": scan.facts.collector_append_errors,
                "collector_parse_errors": scan.facts.collector_parse_errors,
                "shard_capacity": scan.shard_capacity,
                "shard_capacity_ok": scan.facts.shard_capacity_ok,
                "membership_tokens": scan.shard_capacity.map(|capacity| capacity.membership_tokens),
                "subscribed_tokens": scan.shard_capacity.map(|capacity| capacity.subscribed_tokens),
                "peak_subscribed_tokens": scan.shard_capacity.map(|capacity| capacity.peak_subscribed_tokens),
                "final_heartbeat_ready_tokens": scan.final_heartbeat_ready_tokens,
                "heartbeat_ready_mismatch": scan.heartbeat_ready_mismatch,
                "rest_repair_events": scan.rest_repair_events,
                "rest_repair_failed_events": scan.rest_repair_failed_events,
                "rest_repair_returned_token_events": scan.rest_repair_returned_token_events,
                "rest_repair_applied_token_events": scan.rest_repair_applied_token_events,
                "rest_repair_periodic_applied_token_events": scan.rest_repair_periodic_applied_token_events,
                "rest_repair_unbacked_applied_token_events": scan.rest_repair_unbacked_applied_token_events,
                "hash_context_pending_tokens": scan.facts.hash_context_pending_tokens,
                "event_types": scan.event_types,
                "max_gap": {
                    "token_id": scan.max_gap_token,
                    "reason": scan.max_gap_reason,
                    "seconds": scan.facts.unresolved_gap_seconds,
                },
                    "sequence_continuity": scan.facts.sequence_continuity,
                "diagnostics": {
                    "gap_reason_counts": scan.gap_reason_counts,
                    "unready_tokens": scan.unready_tokens,
                    "server_time_regressions": scan.server_time_regressions,
                    "public_trades_before_window": scan.public_trades_before_window,
                    "cross_shard_deltas": scan.cross_shard_deltas,
                    "cross_shard_duplicate_deltas": scan.cross_shard_duplicate_deltas,
                    "cross_shard_deferred_deltas": scan.cross_shard_deferred_deltas,
                    "cross_shard_unmatched_deltas": scan.cross_shard_unmatched_deltas,
                    "cross_shard_snapshots": scan.cross_shard_snapshots,
                    "postrun_closes_applied": scan.postrun_closes_applied,
                    "postrun_settlements_applied": scan.postrun_settlements_applied,
                    "postrun_future_observed_terminals": scan.postrun_future_observed_terminals,
                    "late_gaps_after_close": scan.late_gaps_after_close,
                },
                "postrun_resolution_evidence": {
                    "path": resolutions.as_ref().map(|path| path.to_string_lossy().to_string()),
                    "applied": scan.postrun_closes_applied > 0 || scan.postrun_settlements_applied > 0,
                },
                "replay": {
                    "records": scan.replay.records,
                    "out_of_scope_events": scan.replay.out_of_scope_events,
                    "future_observed_events": scan.replay.future_observed_events,
                    "gaps": scan.replay.gaps,
                    "touch_mismatches": scan.replay.touch_mismatches,
                    "reconnects": scan.replay.reconnects,
                    "ready_tokens": scan.replay.ready_tokens,
                    "execution_ready_tokens": scan.replay.execution_ready_tokens,
                    "shard_rebalances": scan.replay.shard_rebalances,
                    "last_shard_rebalance_observed_at_ms": scan.replay.last_shard_rebalance_observed_at_ms,
                },
                "facts": {
                    "session_started_at_ms": scan.facts.session_started_at_ms,
                    "session_ended_at_ms": scan.facts.session_ended_at_ms,
                    "admitted_legs": scan.facts.admitted_legs,
                    "metadata_complete_legs": scan.facts.metadata_complete_legs,
                    "leg_active_ms": scan.facts.leg_active_ms,
                    "leg_ready_ms": scan.facts.leg_ready_ms,
                    "leg_ready_fraction": if scan.facts.leg_active_ms == 0 {
                        "0".to_string()
                    } else {
                        (rust_decimal::Decimal::from(scan.facts.leg_ready_ms)
                            / rust_decimal::Decimal::from(scan.facts.leg_active_ms))
                        .to_string()
                    },
                    "minimum_leg_ready_fraction": scan.facts.minimum_leg_ready_fraction.to_string(),
                    "max_short_leg_unready_ms": scan.facts.max_short_leg_unready_ms,
                    "max_startup_latency_ms": scan.facts.max_startup_latency_ms,
                    "never_ready_legs": scan.facts.never_ready_legs,
                    "unready_at_end_legs": scan.facts.unready_at_end_legs,
                    "out_of_scope_events": scan.facts.out_of_scope_events,
                    "unresolved_gap_seconds": scan.facts.unresolved_gap_seconds,
                    "book_delta_events": scan.facts.book_delta_events,
                    "touch_mismatch_events": scan.facts.touch_mismatch_events,
                    "touch_mismatch_fraction": if scan.facts.book_delta_events == 0 {
                        "0".to_string()
                    } else {
                        (rust_decimal::Decimal::from(scan.facts.touch_mismatch_events)
                            / rust_decimal::Decimal::from(scan.facts.book_delta_events))
                        .to_string()
                    },
                    "leg_repair_required_ms": scan.leg_repair_required_ms,
                    "delivery_latency": {
                        "note": "received_at_ms minus the exchange send timestamp on websocket book deltas; receive-time replay applies a frame when it arrives",
                        "samples": scan.facts.delivery_latency.samples,
                        "negative": scan.facts.delivery_latency.negative,
                        "max_ms": scan.facts.delivery_latency.max_ms,
                        "ge_1s": scan.facts.delivery_latency.ge_1s,
                        "ge_10s": scan.facts.delivery_latency.ge_10s,
                        "ge_60s": scan.facts.delivery_latency.ge_60s,
                        "within_100ms": scan.facts.delivery_latency.within_fraction(100).to_string(),
                        "within_500ms": scan.facts.delivery_latency.within_fraction(500).to_string(),
                        "within_1s": scan.facts.delivery_latency.within_fraction(1_000).to_string(),
                        "within_5s": scan.facts.delivery_latency.within_fraction(5_000).to_string(),
                        "at_least_60s_fraction": scan.facts.delivery_latency.at_least_fraction(60_000).to_string(),
                    },
                    "worst_leg": scan.worst_leg_token.as_ref().map(|token| json!({
                        "token_id": token,
                        "active_ms": scan.worst_leg_active_ms,
                        "ready_ms": scan.worst_leg_ready_ms,
                        "startup_latency_ms": scan.worst_leg_startup_latency_ms,
                    })),
                    "public_trades": scan.facts.public_trades,
                    "expected_public_trades": scan.facts.expected_public_trades,
                    "trade_coverage": scan.facts.trade_coverage().to_string(),
                    "trade_coverage_basis": scan.trade_denominator_basis.as_str(),
                    "denominator_source": scan.denominator_source,
                    "denominator_source_sha256": scan.denominator_source_sha256,
                    "trade_sweeps_total": scan.facts.trade_sweeps_total,
                    "trade_sweeps_complete": scan.facts.trade_sweeps_complete,
                    "settled_legs": scan.facts.settled_legs,
                    "active_event_clusters": scan.facts.active_event_clusters,
                    "lifecycle_closes_expected": scan.facts.lifecycle_closes_expected,
                    "lifecycle_closes_observed": scan.facts.lifecycle_closes_observed,
                    "lifecycle_coverage_basis": scan.facts.lifecycle_denominator_basis.as_str(),
                    "replay_pass": scan.facts.replay_pass,
                    "replay_fidelity_pass": scan.facts.replay_fidelity_pass,
                    "membership_monotonic": scan.facts.membership_monotonic,
                    "storage": scan.facts.storage.map(|s| json!({
                        "logical_bytes": s.logical_bytes,
                        "compressed_bytes": s.compressed_bytes,
                        "events": s.events,
                        "bytes_per_event": s.bytes_per_event.to_string(),
                        "growth_bytes_per_day": s.growth_bytes_per_day,
                        "projected_7d_bytes": s.projected_7d_bytes,
                        "projected_14d_bytes": s.projected_14d_bytes,
                    })),
                },
                "readiness": {
                    "status": readiness.status.as_str(),
                    "pilot_pass": readiness.pilot_pass,
                    "mm_pass": readiness.mm_pass,
                    "continuity_basis": readiness.continuity_basis,
                    "reasons": readiness.reasons,
                },
                "pnl_status": readiness.pnl_status,
                "production": readiness.production,
                "private_lifecycle": polyweather_collector::PRIVATE_LIFECYCLE_STATUS,
            });

            // Injected after construction: the json! macro is already at its
            // recursion limit in this report.
            let mut value = value;
            if let Some(object) = value.as_object_mut() {
                object.insert(
                    "policy".to_string(),
                    serde_json::to_value(&policy).context("serialize readiness policy")?,
                );
                object.insert("journal_verified".to_string(), json!(journal_verified));
                object.insert("journal_verification_note".to_string(), json!(journal_note));
                // A coverage report is the artifact a launch gate reads, so it
                // names the binary that produced it. On 2026-12-04 15:56 a
                // coverage run died under `--allow-unverified-journal` and left
                // a 0-byte report; nothing in the output identified the
                // producer, so the failure was undiagnosable from the artifacts
                // alone. See `polyweather_collector::provenance`.
                object.insert(
                    "provenance".to_string(),
                    json!(polyweather_collector::provenance::Provenance::for_events(
                        &events
                    )),
                );
                let (session_id, session_id_note) = journal_session_id(&events);
                object.insert("session_id".to_string(), json!(session_id));
                object.insert("session_id_note".to_string(), json!(session_id_note));
            }
            println!("{}", serde_json::to_string_pretty(&value)?);
        }
        Command::Simulate {
            events,
            profile,
            token,
            side,
            price,
            size,
            participation,
            latency_ms,
            entry_at_ms,
        } => {
            let profile = load_profile(&profile)?;
            let side = match side {
                SideArg::Buy => polyweather_collector::model::Side::Buy,
                SideArg::Sell => polyweather_collector::model::Side::Sell,
            };
            let report = if events.len() == 1 && events[0].is_file() {
                polyweather_collector::execution::simulate_journal_path_with_queue_model(
                    &events[0],
                    &token,
                    side,
                    price,
                    size,
                    participation,
                    &profile.queue_model,
                    profile_continuity_policy(&profile)?,
                    latency_ms,
                    entry_at_ms,
                )?
            } else {
                let records = load_records(&events)?;
                polyweather_collector::execution::simulate_records_with_queue_model(
                    polyweather_collector::execution::SimulationSpec {
                        records: &records,
                        token_id: &token,
                        side,
                        price,
                        size,
                        participation,
                        latency_ms,
                        entry_at_ms,
                    },
                    &profile.queue_model,
                    profile_continuity_policy(&profile)?,
                )?
            };
            println!("{}", serde_json::to_string_pretty(&report)?);
        }
        Command::LaunchDecision { coverage, out } => {
            let bytes = std::fs::read(&coverage)
                .with_context(|| format!("read coverage report {}", coverage.display()))?;
            let report: serde_json::Value = serde_json::from_slice(&bytes)
                .with_context(|| format!("parse coverage report {}", coverage.display()))?;
            // `coverage`/`pilot-report` emit readiness at the top level;
            // `window_snapshot` nests it under `scan`. Accept both so the
            // transition cannot silently fail on a shape mismatch.
            let readiness = report
                .get("readiness")
                .or_else(|| report.get("scan").and_then(|scan| scan.get("readiness")))
                .ok_or_else(|| anyhow::anyhow!("coverage report has no readiness section"))?;
            let mut pilot_pass = readiness
                .get("pilot_pass")
                .and_then(serde_json::Value::as_bool)
                .ok_or_else(|| anyhow::anyhow!("coverage report has no readiness.pilot_pass"))?;
            let mut reasons = readiness
                .get("reasons")
                .and_then(serde_json::Value::as_array)
                .map(|values| {
                    values
                        .iter()
                        .filter_map(serde_json::Value::as_str)
                        .map(ToString::to_string)
                        .collect::<Vec<_>>()
                })
                .unwrap_or_default();
            let journal_verified = report
                .get("journal_verified")
                .or_else(|| {
                    report
                        .get("scan")
                        .and_then(|scan| scan.get("journal_verified"))
                })
                .and_then(serde_json::Value::as_bool)
                .unwrap_or(false);
            if !journal_verified {
                if !reasons
                    .iter()
                    .any(|reason| reason.starts_with("journal has no terminal SessionEnd"))
                {
                    reasons.push(
                        "journal has no terminal SessionEnd; unverified pilot evidence cannot authorize a full window"
                            .to_string(),
                    );
                }
                pilot_pass = false;
            }
            let pilot_status = readiness
                .get("status")
                .and_then(serde_json::Value::as_str)
                .unwrap_or("");
            if pilot_pass && !matches!(pilot_status, "DATA_COMPLETE" | "MM_BACKTEST_READY") {
                reasons.push(format!(
                    "pilot readiness status {pilot_status:?} is not a passing data status"
                ));
                pilot_pass = false;
            }
            let decision = polyweather_collector::launch::decide_launch(pilot_pass, &reasons);
            let doc = serde_json::json!({
                "schema": "polyweather.full_launch_decision.v1",
                "pilot_coverage": coverage.display().to_string(),
                "pilot_pass": pilot_pass,
                "pilot_status": readiness.get("status"),
                "pilot_reasons": reasons,
                "allow_exception": false,
                "pilot_exception": null,
                "decision": decision.as_str(),
                "pnl_status": polyweather_collector::PNL_STATUS,
                "production": polyweather_collector::PRODUCTION_STATUS,
            });
            ensure_overwrite_allowed(&out, allow_overwrite)?;
            std::fs::write(&out, serde_json::to_vec_pretty(&doc)?)
                .with_context(|| format!("write launch decision {}", out.display()))?;
            println!("{}", serde_json::to_string_pretty(&doc)?);
            if !decision.launches() {
                bail!("pilot gate did not pass; seven-day launch is blocked");
            }
        }
        Command::SimulatePortfolio {
            events,
            profile,
            orders,
            participation,
            latency_ms,
            entry_at_ms,
        } => {
            if events.len() != 1 || !events[0].is_file() {
                bail!("portfolio simulation currently requires exactly one journal file");
            }
            let profile = load_profile(&profile)?;
            let orders = orders
                .into_iter()
                .enumerate()
                .map(
                    |(index, order)| polyweather_collector::execution::SimulationOrderSpec {
                        order_id: format!("simulated-order-{index}-{}", order.token_id),
                        token_id: order.token_id,
                        side: order.side,
                        price: order.price,
                        size: order.size,
                        cancel_at_ms: order.cancel_at_ms,
                        replace_at_ms: order.replace_at_ms,
                        replace_price: order.replace_price,
                        replace_size: order.replace_size,
                    },
                )
                .collect::<Vec<_>>();
            let report =
                polyweather_collector::execution::simulate_journal_path_orders_with_queue_model(
                    &events[0],
                    &orders,
                    participation,
                    &profile.queue_model,
                    profile_continuity_policy(&profile)?,
                    latency_ms,
                    entry_at_ms,
                )?;
            println!("{}", serde_json::to_string_pretty(&report)?);
        }
    }
    Ok(())
}

fn default_profile_path() -> PathBuf {
    let relative = Path::new("rust/profiles/weather.toml");
    if let Ok(cwd) = std::env::current_dir() {
        for ancestor in cwd.ancestors() {
            let candidate = ancestor.join(relative);
            if candidate.is_file() {
                return candidate;
            }
        }
    }
    if let Ok(executable) = std::env::current_exe() {
        for ancestor in executable.ancestors() {
            for candidate in [
                ancestor.join("profiles/weather.toml"),
                ancestor.join(relative),
            ] {
                if candidate.is_file() {
                    return candidate;
                }
            }
        }
    }
    PathBuf::from(relative)
}

fn load_profile(path: &Path) -> Result<ProfileSpec> {
    Ok(load_profile_with_sha256(path)?.0)
}

/// Read and parse one profile byte-for-byte so the reported digest identifies
/// exactly the text whose policy and thresholds were executed.
fn load_profile_with_sha256(path: &Path) -> Result<(ProfileSpec, String)> {
    let bytes = std::fs::read(path).with_context(|| format!("read profile {}", path.display()))?;
    let digest = format!("{:x}", Sha256::digest(&bytes));
    let raw = String::from_utf8(bytes)
        .with_context(|| format!("profile is not valid UTF-8: {}", path.display()))?;
    let profile =
        ProfileSpec::from_toml_str(&raw).map_err(|error| anyhow::anyhow!(error.to_string()))?;
    Ok((profile, digest))
}

fn profile_continuity_policy(profile: &ProfileSpec) -> Result<ContinuityPolicy> {
    profile
        .continuity_policy
        .parse()
        .map_err(|error: String| anyhow::anyhow!(error))
}

/// Hash a file without loading it into memory. Post-run provenance binds the
/// evidence to exact journal bytes; a same-path replacement must not pass.
fn sha256_file(path: &Path) -> Result<String> {
    let mut file =
        std::fs::File::open(path).with_context(|| format!("open {} for sha256", path.display()))?;
    let mut hasher = Sha256::new();
    std::io::copy(&mut file, &mut hasher).with_context(|| format!("hash {}", path.display()))?;
    Ok(format!("{:x}", hasher.finalize()))
}

/// Verify that post-run evidence names this journal by full-file digest and,
/// when recorded, size. Historical evidence without a digest is refused for
/// a final attestation; it must be regenerated from the completed journal.
fn verify_postrun_journal_binding(
    evidence: &PostrunResolutionEvidence,
    journal: &Path,
) -> Result<()> {
    let Some(expected) = evidence.source_journal_sha256.as_deref() else {
        bail!(
            "post-run evidence lacks source_journal_sha256; regenerate it against the completed journal"
        );
    };
    let actual = sha256_file(journal)?;
    if !actual.eq_ignore_ascii_case(expected) {
        bail!(
            "post-run evidence journal sha256 {expected} does not match current journal {actual}"
        );
    }
    if let Some(expected_bytes) = evidence.source_journal_bytes {
        let actual_bytes = std::fs::metadata(journal)
            .with_context(|| format!("stat journal {}", journal.display()))?
            .len();
        if expected_bytes != actual_bytes {
            bail!(
                "post-run evidence journal bytes {expected_bytes} do not match current journal {actual_bytes}"
            );
        }
    }
    Ok(())
}

/// Read the collector's own append-error counter from the session directory.
///
/// A hash-valid journal cannot prove that an append the collector intended to
/// make actually reached disk. The manifest is authoritative after a clean
/// stop; `status.json` is the live checkpoint used for in-progress scans.
fn collector_append_errors_from_siblings(journal_path: &Path) -> Option<u64> {
    let parent = journal_path.parent()?;
    for name in ["manifest.json", "status.json"] {
        let path = parent.join(name);
        let Ok(bytes) = std::fs::read(path) else {
            continue;
        };
        let Ok(value) = serde_json::from_slice::<serde_json::Value>(&bytes) else {
            continue;
        };
        let schema = value
            .get("schema")
            .and_then(serde_json::Value::as_str)
            .unwrap_or_default();
        if !schema.starts_with("polyweather.collector_") {
            continue;
        }
        if let Some(errors) = value
            .get("append_errors")
            .and_then(serde_json::Value::as_u64)
        {
            return Some(errors);
        }
    }
    None
}

/// Read the collector's own parse-error counter from the session directory.
/// A hash-valid journal cannot prove that every public frame was understood.
fn collector_parse_errors_from_siblings(journal_path: &Path) -> Option<u64> {
    let parent = journal_path.parent()?;
    for name in ["manifest.json", "status.json"] {
        let path = parent.join(name);
        let Ok(bytes) = std::fs::read(path) else {
            continue;
        };
        let Ok(value) = serde_json::from_slice::<serde_json::Value>(&bytes) else {
            continue;
        };
        let schema = value
            .get("schema")
            .and_then(serde_json::Value::as_str)
            .unwrap_or_default();
        if !schema.starts_with("polyweather.collector_") {
            continue;
        }
        if let Some(errors) = value
            .get("parse_errors")
            .and_then(serde_json::Value::as_u64)
        {
            return Some(errors);
        }
    }
    None
}

/// Read the collector's shard-capacity evidence from its session directory.
///
/// The manifest is authoritative after a clean stop; `status.json` is the live
/// checkpoint used by in-progress scans. Older binaries do not carry this
/// object, so `None` means the evidence is unavailable rather than a pass.
fn collector_shard_capacity_from_siblings(journal_path: &Path) -> Option<ShardCapacity> {
    let parent = journal_path.parent()?;
    for name in ["manifest.json", "status.json"] {
        let path = parent.join(name);
        let Ok(bytes) = std::fs::read(path) else {
            continue;
        };
        let Ok(value) = serde_json::from_slice::<serde_json::Value>(&bytes) else {
            continue;
        };
        let schema = value
            .get("schema")
            .and_then(serde_json::Value::as_str)
            .unwrap_or_default();
        if !schema.starts_with("polyweather.collector_") {
            continue;
        }
        if let Some(capacity) = value.get("shard_capacity") {
            if let Ok(mut capacity) = serde_json::from_value::<ShardCapacity>(capacity.clone()) {
                // Old status/manifest objects only carried the legacy
                // `registered_tokens` field. Normalize that evidence as the
                // then-current population instead of reporting zeroes for the
                // newer explicit fields.
                if !capacity.evidence_complete
                    && capacity.membership_tokens == 0
                    && capacity.subscribed_tokens == 0
                {
                    // Read old status files for diagnostics, but never turn
                    // that compatibility projection into a readiness pass.
                    capacity.membership_tokens = capacity.registered_tokens;
                    capacity.subscribed_tokens = capacity.registered_tokens;
                    capacity.peak_subscribed_tokens = capacity.registered_tokens;
                }
                return Some(capacity);
            }
        }
    }
    None
}

fn ensure_no_records_after_terminal(
    previous: &[JournalRecord],
    next_path: &std::path::Path,
) -> Result<()> {
    if previous
        .last()
        .is_some_and(|record| matches!(record.payload, EventPayload::SessionEnd(_)))
    {
        bail!(
            "journal files continue after a terminal SessionEnd marker before {}",
            next_path.display()
        );
    }
    Ok(())
}

fn load_records(paths: &[PathBuf]) -> Result<Vec<JournalRecord>> {
    let mut records: Vec<JournalRecord> = Vec::new();
    let mut session_id: Option<String> = None;
    let mut previous_hash: Option<String> = None;
    for (index, path) in paths.iter().enumerate() {
        if !records.is_empty() {
            ensure_no_records_after_terminal(&records, path)?;
        }
        let chunk = read_journal_part(path, index + 1 == paths.len())
            .with_context(|| format!("read {}", path.display()))?;
        for record in &chunk {
            match &session_id {
                Some(expected) if expected != &record.session_id => {
                    bail!(
                        "refusing to merge journals from different sessions: expected {expected}, got {} in {}",
                        record.session_id,
                        path.display()
                    );
                }
                None => session_id = Some(record.session_id.clone()),
                Some(_) => {}
            }
        }
        if let (Some(previous), Some(first)) = (previous_hash.as_ref(), chunk.first()) {
            if let Some(expected_sequence) = records.last().map(|record| record.sequence + 1) {
                if first.sequence != expected_sequence {
                    bail!(
                        "journal files are not one continuous sequence: expected {}, got {} in {}",
                        expected_sequence,
                        first.sequence,
                        path.display()
                    );
                }
            }
            if first.prev_hash.as_ref() != Some(previous) {
                bail!(
                    "journal files do not share one hash chain at {}",
                    path.display()
                );
            }
        }
        previous_hash = chunk.last().map(|record| record.record_hash.clone());
        records.extend(chunk);
    }
    Ok(records)
}

/// Resolve which journal session a report describes.
///
/// Only the first record of each journal is read. A disagreement or any read
/// failure yields an honest null plus an operator-facing note: a report with a
/// wrong session id is worse evidence than one that says it could not tell.
fn journal_session_id(events: &[PathBuf]) -> (Option<String>, Option<String>) {
    let mut resolved: Option<String> = None;
    for path in events {
        let session_id = match polyweather_collector::provenance::first_session_id(path) {
            Ok(session_id) => session_id,
            Err(error) => {
                return (
                    None,
                    Some(format!(
                        "could not read first journal record: {}: {error}",
                        path.display()
                    )),
                );
            }
        };
        if let Some(existing) = &resolved {
            if existing != &session_id {
                return (None, Some("multiple journals disagree".to_string()));
            }
        } else {
            resolved = Some(session_id);
        }
    }
    if resolved.is_none() {
        return (None, Some("no journal paths supplied".to_string()));
    }
    (resolved, None)
}

/// An unclosed journal cannot prove that no records were lost after its last
/// readable byte. It may still be useful for pilot diagnostics, but it must
/// never retain an MM-ready claim.
fn downgrade_unverified_readiness(
    mut readiness: polyweather_collector::readiness::ReadinessReport,
) -> polyweather_collector::readiness::ReadinessReport {
    if readiness.pilot_pass || readiness.mm_pass {
        use polyweather_collector::readiness::ReadinessStatus;
        readiness.status = ReadinessStatus::DataIncomplete;
        readiness.pilot_pass = false;
        readiness.mm_pass = false;
        readiness.reasons.push(
            "journal has no terminal SessionEnd; unverified data cannot satisfy a pilot or MM readiness claim"
                .to_string(),
        );
    }
    readiness
}

fn filter_records(
    records: &[JournalRecord],
    clock: ClockArg,
    at_ms: Option<i64>,
) -> Vec<JournalRecord> {
    let Some(at_ms) = at_ms else {
        return records.to_vec();
    };
    records
        .iter()
        .filter(|record| match clock {
            ClockArg::Receive => record.received_at_ms <= at_ms,
            // `--clock exchange` selects the ordering, not what was knowable.
            // A lifecycle or settlement record carries the market's historical
            // `closedTime` as `exchange_ts_ms` but the moment the collector
            // observed it as `received_at_ms`, so filtering on exchange time
            // alone would admit an observation that did not exist at `at_ms`.
            // Both bounds must hold: the event belongs to the window AND it
            // had been observed by then.
            ClockArg::Exchange => record.exchange_ts_ms <= at_ms && record.received_at_ms <= at_ms,
        })
        .cloned()
        .collect()
}

/// Refuse to replace an existing evidence file unless the operator opted in.
///
/// This is deliberately checked before the atomic tmp+rename write so a
/// refused run cannot disturb the artifact that is already on disk.
fn ensure_overwrite_allowed(path: &Path, allow_overwrite: bool) -> Result<()> {
    if path.exists() && !allow_overwrite {
        bail!(
            "refusing to overwrite existing evidence file {}; pass --allow-overwrite to replace it",
            path.display()
        );
    }
    Ok(())
}

fn write_or_print(
    path: Option<&Path>,
    value: &serde_json::Value,
    allow_overwrite: bool,
) -> Result<()> {
    let text = serde_json::to_string_pretty(value)?;
    if let Some(path) = path {
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent)?;
        }
        ensure_overwrite_allowed(path, allow_overwrite)?;
        let tmp = path.with_extension(format!("tmp-{}", std::process::id()));
        {
            use std::io::Write;
            let mut file = std::fs::File::create(&tmp)?;
            file.write_all(format!("{text}\n").as_bytes())?;
            file.sync_all()?;
        }
        std::fs::rename(&tmp, path)?;
        polyweather_collector::journal::sync_parent_dir(path)?;
    } else {
        println!("{text}");
    }
    Ok(())
}

fn now_ms() -> i64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|duration| duration.as_millis() as i64)
        .unwrap_or(0)
}

fn parse_decimal_arg(raw: &str) -> Result<rust_decimal::Decimal, String> {
    raw.parse::<rust_decimal::Decimal>()
        .map_err(|_| format!("invalid decimal {raw:?}"))
}

fn parse_duration_arg(raw: &str) -> Result<Duration, String> {
    let raw = raw.trim();
    let (number, unit) = raw.split_at(raw.len().saturating_sub(1));
    let value = number
        .parse::<u64>()
        .map_err(|_| format!("invalid duration {raw:?}"))?;
    let seconds = match unit {
        "s" => value,
        "m" => value * 60,
        "h" => value * 3_600,
        "d" => value * 86_400,
        _ => return Err("duration must end with s, m, h, or d".to_string()),
    };
    Ok(Duration::from_secs(seconds))
}

/// An operator-attested independent denominator.
///
/// The journal cannot audit its own completeness, so a coverage claim needs a
/// count that came from somewhere else. This file records where that count came
/// from so the claim is checkable instead of asserted.
#[derive(Debug, serde::Deserialize)]
struct AttestedDenominators {
    schema: String,
    source: String,
    source_sha256: String,
    observed_at_ms: i64,
    expected_public_trades: u64,
    lifecycle_closes: u64,
    trade_export_sha256: String,
    postrun_evidence_sha256: String,
    session_id: String,
    window: DenominatorWindow,
}

struct AttestedSourceHash<'a> {
    source: &'a str,
    trade_export_sha256: &'a str,
    postrun_sha256: &'a str,
    observed_at_ms: i64,
    expected_public_trades: u64,
    lifecycle_closes: u64,
    session_id: &'a str,
    window: DenominatorWindow,
}

const ATTESTED_DENOMINATORS_SCHEMA: &str = "polyweather.attested_denominators.v1";
const ATTESTED_INDEPENDENT_SOURCE_PREFIX: &str = "independent public Data API condition re-sweep";

fn attested_source_sha256(binding: AttestedSourceHash<'_>) -> String {
    sha256_hex(
        format!(
            "source={}\ntrade_export_sha256={}\npostrun_sha256={}\nobserved_at_ms={}\nexpected_public_trades={}\nlifecycle_closes={}\nsession_id={}\nwindow_started_at_ms={}\nwindow_ended_at_ms={}\n",
            binding.source,
            binding.trade_export_sha256,
            binding.postrun_sha256,
            binding.observed_at_ms,
            binding.expected_public_trades,
            binding.lifecycle_closes,
            binding.session_id,
            binding.window.started_at_ms,
            binding.window.ended_at_ms
        )
        .as_bytes(),
    )
}

fn is_sha256_hex(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|byte| byte.is_ascii_hexdigit())
}

fn load_attested_denominators(path: &Path) -> Result<AttestedDenominators> {
    let bytes = std::fs::read(path)
        .with_context(|| format!("read attested denominators {}", path.display()))?;
    let value: AttestedDenominators = serde_json::from_slice(&bytes)
        .with_context(|| format!("parse attested denominators {}", path.display()))?;
    if value.schema != ATTESTED_DENOMINATORS_SCHEMA {
        bail!(
            "attested denominators schema must be {ATTESTED_DENOMINATORS_SCHEMA}, got {}",
            value.schema
        );
    }
    if !value.source.starts_with(ATTESTED_INDEPENDENT_SOURCE_PREFIX) {
        bail!(
            "attested denominators source must name the independent public Data API re-sweep, got {:?}",
            value.source
        );
    }
    if !is_sha256_hex(&value.source_sha256)
        || !is_sha256_hex(&value.trade_export_sha256)
        || !is_sha256_hex(&value.postrun_evidence_sha256)
    {
        bail!("attested denominators must carry lowercase-or-uppercase 64-hex SHA-256 values");
    }
    let expected_source_sha256 = attested_source_sha256(AttestedSourceHash {
        source: &value.source,
        trade_export_sha256: &value.trade_export_sha256,
        postrun_sha256: &value.postrun_evidence_sha256,
        observed_at_ms: value.observed_at_ms,
        expected_public_trades: value.expected_public_trades,
        lifecycle_closes: value.lifecycle_closes,
        session_id: &value.session_id,
        window: value.window,
    });
    if value.source_sha256 != expected_source_sha256 {
        bail!(
            "attested denominator source hash does not bind its trade export and post-run evidence"
        );
    }
    if value.observed_at_ms <= 0 {
        bail!("attested denominators must record when the count was observed");
    }
    if value.session_id.trim().is_empty() {
        bail!("attested denominators must name the journal session they describe");
    }
    if value.window.started_at_ms <= 0 || value.window.ended_at_ms < value.window.started_at_ms {
        bail!("attested denominators must carry a valid journal window");
    }
    Ok(value)
}

#[cfg(test)]
fn validate_attested_scope(
    attested: &AttestedDenominators,
    journal_session_id: &str,
    started_at_ms: i64,
    ended_at_ms: i64,
) -> Result<()> {
    if attested.session_id != journal_session_id {
        bail!(
            "attested denominator session {} does not match journal session {journal_session_id}",
            attested.session_id
        );
    }
    if attested.window.started_at_ms != started_at_ms || attested.window.ended_at_ms != ended_at_ms
    {
        bail!(
            "attested denominator window {}..{} does not match journal window {started_at_ms}..{ended_at_ms}",
            attested.window.started_at_ms,
            attested.window.ended_at_ms
        );
    }
    Ok(())
}

/// Compare a recorded source-journal path with the journal selected for a
/// scan. Canonicalization handles relative paths and symlinks when both paths
/// exist; otherwise the literal paths must match.
fn same_file_path(recorded: &str, selected: &Path) -> bool {
    let recorded = Path::new(recorded);
    match (recorded.canonicalize(), selected.canonicalize()) {
        (Ok(left), Ok(right)) => left == right,
        _ => recorded == selected,
    }
}

/// Truncate the admitted condition list to `max_conditions` (0 means no limit)
/// and return how many conditions the sweep will actually query. Keeping this
/// pure makes the truncation decision testable without a live Gamma sweep.
fn apply_max_conditions(admitted: &mut Vec<MarketMetadata>, max_conditions: usize) -> usize {
    if max_conditions > 0 {
        admitted.truncate(max_conditions);
    }
    admitted.len()
}

/// A sweep is complete only when it queried every admitted condition. A
/// `--max-conditions` truncation must never be reported as complete evidence.
fn sweep_is_complete(admitted_conditions: usize, swept_conditions: usize) -> bool {
    swept_conditions == admitted_conditions
}

fn collect_exit_is_success(stop_reason: &str, status: &str) -> bool {
    matches!(stop_reason, "stopped" | "duration_complete") && status == "stopped"
}

#[cfg(test)]
mod tests {
    use super::{apply_max_conditions, parse_order_arg, sweep_is_complete, write_or_print};
    use super::{
        attested_source_sha256, downgrade_unverified_readiness, load_attested_denominators,
        validate_attested_scope, AttestedSourceHash, ATTESTED_DENOMINATORS_SCHEMA,
    };
    use super::{
        collect_exit_is_success, collector_append_errors_from_siblings,
        collector_shard_capacity_from_siblings, ensure_no_records_after_terminal, filter_records,
        load_profile_with_sha256, sha256_file, verify_postrun_journal_binding, ClockArg,
    };
    use polyweather_collector::denominators::DenominatorWindow;
    use polyweather_collector::journal::{read_journal, EventPayload, JournalWriter};
    use polyweather_collector::membership::{MembershipJournal, MembershipReason};
    use polyweather_collector::model::{
        BookSnapshot, Heartbeat, LifecycleEvent, LifecycleState, MarketMetadata,
    };
    use tempfile::tempdir;

    #[test]
    fn collector_health_reports_sibling_append_errors() {
        let dir = tempdir().expect("tempdir");
        let journal = dir.path().join("events.jsonl.gz");
        std::fs::write(&journal, b"placeholder").expect("journal placeholder");
        std::fs::write(
            dir.path().join("status.json"),
            serde_json::to_vec(&serde_json::json!({
                "schema": "polyweather.collector_status.v1",
                "status": "degraded",
                "append_errors": 3,
            }))
            .expect("status json"),
        )
        .expect("status");
        assert_eq!(
            collector_append_errors_from_siblings(&journal),
            Some(3),
            "coverage must consume the collector's append-error counter"
        );
    }

    #[test]
    fn collector_health_reports_shard_capacity() {
        let dir = tempdir().expect("tempdir");
        let journal = dir.path().join("events.jsonl.gz");
        std::fs::write(&journal, b"placeholder").expect("journal placeholder");
        std::fs::write(
            dir.path().join("status.json"),
            serde_json::to_vec(&serde_json::json!({
                "schema": "polyweather.collector_status.v1",
                "status": "degraded",
                "append_errors": 0,
                "shard_capacity": {
                    "registered_tokens": 6372,
                    "max_websocket_shards": 240,
                    "shard_size": 25,
                    "capacity_tokens": 6000,
                    "effective_max_tokens_per_shard": 27,
                    "infeasible": true
                }
            }))
            .expect("status json"),
        )
        .expect("status");
        let capacity = collector_shard_capacity_from_siblings(&journal)
            .expect("capacity evidence must be readable");
        assert!(capacity.infeasible);
        assert_eq!(capacity.capacity_tokens, 6_000);
        assert_eq!(capacity.effective_max_tokens_per_shard, 27);
        assert_eq!(capacity.membership_tokens, 6_372);
        assert_eq!(capacity.subscribed_tokens, 6_372);
        assert_eq!(capacity.peak_subscribed_tokens, 6_372);
        assert!(
            !capacity.readiness_ok(),
            "legacy capacity evidence must remain readable but must never pass readiness"
        );
    }

    #[test]
    fn collector_health_does_not_fabricate_missing_capacity_evidence() {
        let dir = tempdir().expect("tempdir");
        let journal = dir.path().join("events.jsonl.gz");
        std::fs::write(&journal, b"placeholder").expect("journal placeholder");
        std::fs::write(
            dir.path().join("status.json"),
            serde_json::to_vec(&serde_json::json!({
                "schema": "polyweather.collector_status.v1",
                "status": "running",
                "append_errors": 0
            }))
            .expect("status json"),
        )
        .expect("status");
        assert!(
            collector_shard_capacity_from_siblings(&journal).is_none(),
            "an old/partial status must remain unknown, not pass capacity"
        );
    }

    #[test]
    fn a_claimed_complete_capacity_cannot_hide_missing_population_fields() {
        let dir = tempfile::tempdir().expect("tempdir");
        let journal = dir.path().join("events.jsonl.gz");
        std::fs::write(&journal, b"placeholder").expect("journal placeholder");
        std::fs::write(
            dir.path().join("status.json"),
            serde_json::to_vec(&serde_json::json!({
                "schema": "polyweather.collector_status.v1",
                "status": "running",
                "append_errors": 0,
                "shard_capacity": {
                    "evidence_complete": true,
                    "registered_tokens": 6372,
                    "max_websocket_shards": 240,
                    "shard_size": 25,
                    "capacity_tokens": 6000,
                    "effective_max_tokens_per_shard": 27,
                    "infeasible": false
                }
            }))
            .expect("status json"),
        )
        .expect("status");
        let capacity =
            collector_shard_capacity_from_siblings(&journal).expect("capacity object is present");
        assert!(
            !capacity.readiness_ok(),
            "a producer claiming evidence_complete must write every explicit population field"
        );
    }

    #[test]
    fn postrun_evidence_must_bind_exact_journal_bytes() {
        let dir = tempdir().expect("tempdir");
        let journal = dir.path().join("events.jsonl.gz");
        std::fs::write(&journal, b"journal-bytes").expect("journal");
        let digest = sha256_file(&journal).expect("digest");
        let mut evidence = polyweather_collector::postrun::PostrunResolutionEvidence {
            schema: polyweather_collector::postrun::POSTRUN_SCHEMA.to_string(),
            generated_at_ms: 2,
            source_journal: journal.to_string_lossy().to_string(),
            source_journal_sha256: Some(digest),
            source_journal_bytes: Some(13),
            session_id: "session".to_string(),
            postrun: true,
            conditions: Vec::new(),
            note: String::new(),
            admitted_conditions: 0,
            swept_conditions: 0,
            sweep_complete: true,
        };
        verify_postrun_journal_binding(&evidence, &journal).expect("matching bytes");
        std::fs::write(&journal, b"replaced-journal").expect("replace");
        assert!(
            verify_postrun_journal_binding(&evidence, &journal).is_err(),
            "same path with different bytes must not satisfy post-run provenance"
        );
        evidence.source_journal_sha256 = None;
        assert!(
            verify_postrun_journal_binding(&evidence, &journal).is_err(),
            "missing digest must not be treated as a pass"
        );
    }

    #[test]
    fn profile_provenance_is_derived_from_the_same_bytes_that_are_parsed() {
        let dir = tempdir().expect("tempdir");
        let profile = dir.path().join("profile.toml");
        let bytes = include_bytes!("../../profiles/weather.toml");
        std::fs::write(&profile, bytes).expect("profile");
        let (_, digest) = load_profile_with_sha256(&profile).expect("profile");
        assert_eq!(digest, sha256_file(&profile).expect("digest"));
    }

    #[test]
    fn a_nonterminal_journal_part_can_be_read_as_a_segment() {
        let dir = tempdir().expect("tempdir");
        let path = dir.path().join("part-1.jsonl");
        let mut writer = JournalWriter::create(&path, "segment-session").expect("writer");
        writer
            .append(
                EventPayload::Heartbeat(Heartbeat {
                    received_at_ms: 1_000,
                    registered_tokens: 1,
                    ready_tokens: 1,
                }),
                1_000,
                1_000,
                None,
                0,
            )
            .expect("heartbeat");
        drop(writer);
        assert!(
            read_journal(&path).is_err(),
            "a standalone reader must still require a terminal marker"
        );
        let records = super::read_journal_part(&path, false).expect("segment read");
        assert_eq!(records.len(), 1);
        assert_eq!(records[0].sequence, 1);
    }

    #[test]
    fn a_multi_file_journal_cannot_continue_after_a_terminal_marker() {
        use polyweather_collector::journal::{JournalRecord, SessionEnd};

        let previous = [JournalRecord {
            schema: "polyweather.journal_record.v2".to_string(),
            session_id: "session".to_string(),
            sequence: 1,
            shard: None,
            generation: 0,
            received_at_ms: 1_000,
            exchange_ts_ms: 1_000,
            payload: EventPayload::SessionEnd(SessionEnd {
                reason: "duration_complete".to_string(),
                acknowledged_records: 0,
                unflushed_records: 0,
            }),
            prev_hash: None,
            record_hash: "unused".to_string(),
        }];
        let error =
            ensure_no_records_after_terminal(&previous, std::path::Path::new("part-2.jsonl"))
                .expect_err("records in a later file must not continue after SessionEnd");
        assert!(error.to_string().contains("SessionEnd"), "{error}");
    }

    #[test]
    fn an_unverified_journal_cannot_keep_an_mm_ready_claim() {
        let report = polyweather_collector::readiness::ReadinessReport {
            status: polyweather_collector::readiness::ReadinessStatus::MmBacktestReady,
            pilot_pass: true,
            mm_pass: true,
            continuity_basis: "exchange_sequence".to_string(),
            reasons: Vec::new(),
            pnl_status: "PNL_PENDING".to_string(),
            production: "NO-GO".to_string(),
        };

        let report = downgrade_unverified_readiness(report);

        assert_eq!(
            report.status,
            polyweather_collector::readiness::ReadinessStatus::DataIncomplete
        );
        assert!(!report.mm_pass);
        assert!(report
            .reasons
            .iter()
            .any(|reason| reason.contains("SessionEnd")));
    }

    fn write_test_attestation(
        path: &std::path::Path,
        trade_export_sha256: &str,
        postrun_sha256: &str,
        source_sha256: &str,
        session_id: &str,
        started_at_ms: i64,
        ended_at_ms: i64,
    ) {
        let source = format!(
            "independent public Data API condition re-sweep (1) + Gamma postrun evidence; trade_export_sha256={trade_export_sha256}; postrun_sha256={postrun_sha256}; expected_public_trades=10; lifecycle_closes=2; session={session_id}; window={started_at_ms}..{ended_at_ms}"
        );
        std::fs::write(
            path,
            serde_json::to_vec_pretty(&serde_json::json!({
                "schema": ATTESTED_DENOMINATORS_SCHEMA,
                "source": source,
                "source_sha256": source_sha256,
                "observed_at_ms": 3_000,
                "expected_public_trades": 10,
                "lifecycle_closes": 2,
                "trade_export_sha256": trade_export_sha256,
                "postrun_evidence_sha256": postrun_sha256,
                "session_id": session_id,
                "window": {
                    "started_at_ms": started_at_ms,
                    "ended_at_ms": ended_at_ms,
                },
            }))
            .expect("attestation json"),
        )
        .expect("write attestation");
    }

    #[test]
    fn attested_denominators_are_hash_bound_and_scoped_to_the_journal() {
        let dir = tempdir().expect("temp dir");
        let path = dir.path().join("attested.json");
        let trade_export_sha256 = "11".repeat(32);
        let postrun_sha256 = "22".repeat(32);
        let source = format!(
            "independent public Data API condition re-sweep (1) + Gamma postrun evidence; trade_export_sha256={trade_export_sha256}; postrun_sha256={postrun_sha256}; expected_public_trades=10; lifecycle_closes=2; session=session-a; window=1000..2000"
        );
        let source_sha256 = attested_source_sha256(AttestedSourceHash {
            source: &source,
            trade_export_sha256: &trade_export_sha256,
            postrun_sha256: &postrun_sha256,
            observed_at_ms: 3_000,
            expected_public_trades: 10,
            lifecycle_closes: 2,
            session_id: "session-a",
            window: DenominatorWindow {
                started_at_ms: 1_000,
                ended_at_ms: 2_000,
            },
        });
        write_test_attestation(
            &path,
            &trade_export_sha256,
            &postrun_sha256,
            &source_sha256,
            "session-a",
            1_000,
            2_000,
        );

        let attested = load_attested_denominators(&path).expect("valid attestation");
        validate_attested_scope(&attested, "session-a", 1_000, 2_000)
            .expect("matching journal scope");
        assert!(validate_attested_scope(&attested, "session-b", 1_000, 2_000).is_err());
        assert!(validate_attested_scope(&attested, "session-a", 1_001, 2_000).is_err());
        assert!(validate_attested_scope(&attested, "session-a", 1_000, 1_999).is_err());

        write_test_attestation(
            &path,
            &trade_export_sha256,
            &postrun_sha256,
            &"00".repeat(32),
            "session-a",
            1_000,
            2_000,
        );
        assert!(
            load_attested_denominators(&path).is_err(),
            "a source hash that does not bind its declared exports must be refused"
        );
    }

    #[test]
    fn attested_denominator_counts_are_bound_into_the_source_hash() {
        let dir = tempdir().expect("temp dir");
        let path = dir.path().join("attested-counts.json");
        let trade_export_sha256 = "11".repeat(32);
        let postrun_sha256 = "22".repeat(32);
        let source = "independent public Data API condition re-sweep (1) + Gamma postrun evidence";
        let doc = serde_json::json!({
            "schema": ATTESTED_DENOMINATORS_SCHEMA,
            "source": source,
            "source_sha256": attested_source_sha256(AttestedSourceHash {
                source,
                trade_export_sha256: &trade_export_sha256,
                postrun_sha256: &postrun_sha256,
                observed_at_ms: 3_000,
                expected_public_trades: 10,
                lifecycle_closes: 2,
                session_id: "session-a",
                window: DenominatorWindow { started_at_ms: 1_000, ended_at_ms: 2_000 },
            }),
            "observed_at_ms": 3_000,
            "expected_public_trades": 10,
            "lifecycle_closes": 2,
            "trade_export_sha256": trade_export_sha256,
            "postrun_evidence_sha256": postrun_sha256,
            "session_id": "session-a",
            "window": {"started_at_ms": 1_000, "ended_at_ms": 2_000},
        });
        std::fs::write(&path, serde_json::to_vec(&doc).expect("json")).expect("write");
        load_attested_denominators(&path).expect("valid count-bound attestation");

        let mut tampered = doc;
        tampered["expected_public_trades"] = serde_json::json!(11);
        std::fs::write(&path, serde_json::to_vec(&tampered).expect("json")).expect("write");
        assert!(
            load_attested_denominators(&path).is_err(),
            "changing an attested count without changing its source hash must be refused"
        );
    }

    #[test]
    fn collect_exit_is_success_only_for_a_clean_completion() {
        assert!(collect_exit_is_success("stopped", "stopped"));
        assert!(collect_exit_is_success("duration_complete", "stopped"));

        assert!(!collect_exit_is_success("interrupted", "stopped"));
        assert!(!collect_exit_is_success("disk_reserve", "stopped"));
        assert!(!collect_exit_is_success("max_events", "stopped"));

        assert!(!collect_exit_is_success("duration_complete", "degraded"));
        assert!(!collect_exit_is_success("unknown_future_reason", "stopped"));
    }

    #[test]
    fn a_future_membership_epoch_cannot_admit_a_token_into_an_earlier_decision() {
        // The requirement is that point-in-time selection never uses a future
        // catalog to backfill the past. A membership epoch observed after the
        // decision time must not admit its tokens, otherwise a replay at
        // decision time would know about a market that was not yet listed.
        let dir = tempdir().expect("temp dir");
        let path = dir.path().join("pit-membership.jsonl");
        let mut writer = JournalWriter::create(&path, "pit-membership").expect("writer");

        // An early heartbeat proves the filter is not dropping everything.
        writer
            .append(
                EventPayload::Heartbeat(Heartbeat {
                    received_at_ms: 1_000,
                    registered_tokens: 0,
                    ready_tokens: 0,
                }),
                1_000,
                1_000,
                Some(0),
                1,
            )
            .expect("heartbeat");

        // The catalog epoch is only observed at 900_000.
        let epoch = MembershipJournal::new("pit-membership", 900_000)
            .append(
                900_000,
                None,
                None,
                MembershipReason::Startup,
                vec![MarketMetadata {
                    condition_id: "condition-future".to_string(),
                    event_slug: "future-event".to_string(),
                    slug: "future-market".to_string(),
                    question: "Will it?".to_string(),
                    active: true,
                    closed: false,
                    accepting_orders: true,
                    end_time_ms: Some(2_000_000),
                    tick_size: Some(rust_decimal::Decimal::new(1, 2)),
                    min_order_size: Some(rust_decimal::Decimal::new(5, 0)),
                    neg_risk: None,
                    fee_schedule: None,
                    outcomes: vec![polyweather_collector::model::OutcomeLeg {
                        token_id: "future-token".to_string(),
                        outcome_index: 0,
                        label: "YES".to_string(),
                    }],
                    observed_at_ms: 900_000,
                    source: "test".to_string(),
                }],
            )
            .expect("membership")
            .expect("new");
        writer
            .append(EventPayload::Membership(epoch), 900_000, 900_000, None, 1)
            .expect("membership");

        // A book snapshot for the future token, also observed late.
        writer
            .append(
                EventPayload::BookSnapshot(BookSnapshot {
                    token_id: "future-token".to_string(),
                    exchange_ts_ms: 900_000,
                    sequence: Some(1),
                    hash: Some("h".to_string()),
                    bids: vec![],
                    asks: vec![],
                    tick_size: Some(rust_decimal::Decimal::new(1, 2)),
                    min_order_size: Some(rust_decimal::Decimal::new(5, 0)),
                    market: None,
                    neg_risk: None,
                    version: None,
                    last_trade_price: None,
                }),
                900_000,
                900_000,
                None,
                1,
            )
            .expect("snapshot");
        writer.finish("test").expect("finish");

        let records = read_journal(&path).expect("records");

        // Decision at 3_000 predates the catalog observation at 900_000, so
        // neither the epoch nor its snapshot may be visible.
        let early = filter_records(&records, ClockArg::Receive, Some(3_000));
        assert!(
            early
                .iter()
                .all(|record| !matches!(record.payload, EventPayload::Membership(_))),
            "a membership epoch observed after the decision time must be excluded"
        );
        assert!(
            early.iter().all(|record| match &record.payload {
                EventPayload::BookSnapshot(snapshot) => snapshot.token_id != "future-token",
                _ => true,
            }),
            "a snapshot for a token not yet listed at the decision time must be excluded"
        );

        // At a decision time after the observation, both are visible, proving
        // the filter is a time bound and not a blanket rejection.
        let late = filter_records(&records, ClockArg::Receive, Some(950_000));
        assert!(
            late.iter()
                .any(|record| matches!(record.payload, EventPayload::Membership(_))),
            "the epoch must be visible once it has been observed"
        );
    }

    #[test]
    fn max_conditions_truncation_is_reported_and_never_claims_completeness() {
        let build = |count: usize| {
            (0..count)
                .map(|index| MarketMetadata {
                    condition_id: format!("condition-{index}"),
                    event_slug: "event".to_string(),
                    slug: format!("slug-{index}"),
                    question: "Will it?".to_string(),
                    active: true,
                    closed: false,
                    accepting_orders: true,
                    end_time_ms: None,
                    tick_size: None,
                    min_order_size: None,
                    neg_risk: None,
                    fee_schedule: None,
                    outcomes: vec![],
                    observed_at_ms: 1,
                    source: "test".to_string(),
                })
                .collect::<Vec<_>>()
        };

        // A truncated sweep must report the reduced count, so sweep_complete
        // computed from admitted vs swept is false.
        let mut admitted = build(10);
        let swept = apply_max_conditions(&mut admitted, 3);
        assert_eq!(swept, 3);
        assert_eq!(admitted.len(), 3);
        assert_ne!(swept, 10, "truncation must not report full coverage");

        // No limit leaves the list intact and the sweep complete.
        let mut all = build(10);
        let swept_all = apply_max_conditions(&mut all, 0);
        assert_eq!(swept_all, 10);
        assert_eq!(all.len(), 10);

        // A limit at or above the admitted count is still a complete sweep.
        let mut at_limit = build(4);
        let swept_at_limit = apply_max_conditions(&mut at_limit, 4);
        assert_eq!(swept_at_limit, 4);

        // A limit larger than the admitted count must not invent conditions.
        let mut over = build(2);
        assert_eq!(apply_max_conditions(&mut over, 99), 2);
    }

    #[test]
    fn a_truncated_sweep_is_never_reported_as_complete() {
        // The defect this guards: a `--max-conditions` sweep emitting evidence
        // that looks like a complete pass over every admitted condition.
        assert!(
            !sweep_is_complete(10, 3),
            "a sweep that queried 3 of 10 must not claim completeness"
        );
        assert!(
            !sweep_is_complete(10, 0),
            "a sweep that queried nothing must not claim completeness"
        );
        assert!(
            !sweep_is_complete(10, 9),
            "one missing condition is still incomplete"
        );
        assert!(sweep_is_complete(10, 10), "a full sweep is complete");
        assert!(
            sweep_is_complete(0, 0),
            "no admitted conditions is vacuously complete"
        );
    }

    #[test]
    fn an_exchange_clock_filter_excludes_a_record_not_yet_observed_at_the_decision_time() {
        let dir = tempdir().expect("temp dir");
        let path = dir.path().join("pit-filter.jsonl");
        let mut writer = JournalWriter::create(&path, "pit-filter").expect("writer");

        // The exchange says the market closed at 2_000, but the collector only
        // learned that at 900_000. A decision at 3_000 must not see the close.
        writer
            .append(
                EventPayload::Lifecycle(LifecycleEvent {
                    condition_id: "condition-late".to_string(),
                    state: LifecycleState::Closed,
                    exchange_ts_ms: 2_000,
                    source: "gamma_closedTime".to_string(),
                }),
                900_000,
                2_000,
                None,
                1,
            )
            .expect("late lifecycle");

        // A control record observed at the decision time proves the filter is
        // not simply dropping every record under the exchange clock.
        writer
            .append(
                EventPayload::Heartbeat(Heartbeat {
                    received_at_ms: 1_000,
                    registered_tokens: 1,
                    ready_tokens: 1,
                }),
                1_000,
                1_000,
                Some(0),
                1,
            )
            .expect("heartbeat");
        writer.finish("test").expect("finish");

        let records = read_journal(&path).expect("records");
        let exchange_at_decision = filter_records(&records, ClockArg::Exchange, Some(3_000));
        assert_eq!(exchange_at_decision.len(), 1);
        assert!(matches!(
            exchange_at_decision[0].payload,
            EventPayload::Heartbeat(_)
        ));

        // Receive time is a different clock: the late record is also
        // unavailable at 3_000 in that clock, while the control record is.
        let receive_at_decision = filter_records(&records, ClockArg::Receive, Some(3_000));
        assert_eq!(receive_at_decision.len(), 1);
        assert!(matches!(
            receive_at_decision[0].payload,
            EventPayload::Heartbeat(_)
        ));

        // Once its actual observation time is reached, the late record is
        // included under both clocks; this separates "not observed yet" from
        // "never part of the replay window".
        let exchange_at_observation = filter_records(&records, ClockArg::Exchange, Some(900_000));
        assert!(exchange_at_observation
            .iter()
            .any(|record| matches!(record.payload, EventPayload::Lifecycle(_))));
        let receive_at_observation = filter_records(&records, ClockArg::Receive, Some(900_000));
        assert!(receive_at_observation
            .iter()
            .any(|record| matches!(record.payload, EventPayload::Lifecycle(_))));
    }

    #[test]
    fn write_or_print_refuses_to_clobber_existing_evidence_by_default() {
        let dir = tempdir().expect("temp dir");
        let path = dir.path().join("catalog.json");
        std::fs::write(&path, b"original evidence").expect("seed evidence");

        let error = write_or_print(Some(&path), &serde_json::json!({"new": true}), false)
            .expect_err("an existing evidence file must not be silently replaced");
        let message = error.to_string();
        assert!(
            message.contains(path.to_str().expect("path")),
            "the refusal must name the existing path, got: {message}"
        );
        assert!(
            message.contains("--allow-overwrite"),
            "the refusal must tell the operator to pass --allow-overwrite, got: {message}"
        );
        assert_eq!(
            std::fs::read(&path).expect("read evidence"),
            b"original evidence",
            "a refused write must leave the existing evidence untouched"
        );
    }

    #[test]
    fn write_or_print_replaces_existing_evidence_with_the_opt_in() {
        let dir = tempdir().expect("temp dir");
        let path = dir.path().join("catalog.json");
        std::fs::write(&path, b"stale evidence").expect("seed evidence");

        write_or_print(Some(&path), &serde_json::json!({"new": true}), true)
            .expect("explicit overwrite must succeed");

        let value: serde_json::Value =
            serde_json::from_slice(&std::fs::read(&path).expect("read evidence"))
                .expect("written JSON");
        assert_eq!(value, serde_json::json!({"new": true}));
    }

    #[test]
    fn write_or_print_creates_a_missing_evidence_file() {
        let dir = tempdir().expect("temp dir");
        let path = dir.path().join("catalog.json");

        write_or_print(Some(&path), &serde_json::json!({"new": true}), false)
            .expect("a missing destination is written");

        let value: serde_json::Value =
            serde_json::from_slice(&std::fs::read(&path).expect("read evidence"))
                .expect("written JSON");
        assert_eq!(value, serde_json::json!({"new": true}));
    }

    #[test]
    fn portfolio_order_parser_accepts_explicit_cancel_and_replace_schedules() {
        let cancel = parse_order_arg("token:buy:0.40:5:130000").expect("cancel schedule");
        assert_eq!(cancel.cancel_at_ms, Some(130_000));
        assert_eq!(cancel.replace_at_ms, None);
        assert_eq!(cancel.replace_price, None);
        assert_eq!(cancel.replace_size, None);

        let replace =
            parse_order_arg("token:buy:0.40:5:_:130000:0.42:5").expect("replace schedule");
        assert_eq!(replace.cancel_at_ms, None);
        assert_eq!(replace.replace_at_ms, Some(130_000));
        assert_eq!(
            replace.replace_price,
            Some(rust_decimal::Decimal::new(42, 2))
        );
        assert_eq!(replace.replace_size, Some(rust_decimal::Decimal::new(5, 0)));
    }

    #[test]
    fn portfolio_order_parser_rejects_an_incomplete_replace_schedule() {
        let error = parse_order_arg("token:buy:0.40:5:_:130000:_:5")
            .expect_err("an incomplete replace must be refused");

        assert!(error.contains("replace_price"), "{error}");
    }
}
