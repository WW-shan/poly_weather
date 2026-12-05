//! Generic, read-only Polymarket public-market data collector.
//!
//! The library is intentionally split into deterministic core modules and a
//! separate public transport layer. See `rust/DESIGN.md` for the boundary.

pub mod book;
pub mod catalog;
pub mod client;
pub mod clob;
pub mod collector;
pub mod coverage;
pub mod denominators;
pub mod execution;
pub mod journal;
pub mod launch;
pub mod membership;
pub mod model;
pub mod postrun;
pub mod provenance;
pub mod public_api;
pub mod readiness;
pub mod replay;

pub const PNL_STATUS: &str = "PNL_PENDING";
pub const PRODUCTION_STATUS: &str = "NO-GO";
pub const PRIVATE_LIFECYCLE_STATUS: &str = "DATA_BLOCKED";
