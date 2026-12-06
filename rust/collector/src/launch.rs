//! Pilot-to-full-window launch decision.
//!
//! The decision is deliberately kept in Rust so it is unit-testable. The shell
//! transition script must not re-implement it: an untested shell copy is how a
//! pilot that died early was allowed to authorize a seven-day window.

/// Reasons that only concern the full-window gates, which a 24h pilot can
/// never satisfy. They never justify launching on an incomplete pilot.
const FULL_WINDOW_ONLY_PREFIXES: [&str; 4] = [
    "full duration",
    "active event clusters",
    "public trades",
    "settled legs",
];

/// Reasons that describe a real pilot-window data defect. These are the only
/// reasons an operator-requested exception may cover.
const PILOT_DATA_DEFECT_PREFIXES: [&str; 4] = [
    "minimum leg ready fraction",
    "ready leg fraction",
    "unresolved gap",
    "journal has no terminal SessionEnd",
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LaunchDecision {
    StartFull,
    StartFullWithPilotException,
    BlockedPilotGate,
}

impl LaunchDecision {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::StartFull => "START_7D",
            Self::StartFullWithPilotException => "START_7D_WITH_PILOT_EXCEPTION",
            Self::BlockedPilotGate => "BLOCKED_PILOT_GATE",
        }
    }

    pub fn launches(self) -> bool {
        !matches!(self, Self::BlockedPilotGate)
    }
}

/// Decide whether the seven-day window may start.
///
/// `pilot_pass` is the evaluator verdict. `reasons` are the evaluator's
/// readiness reasons. `allow_exception` records an explicit operator request.
///
/// A pilot that did not run for its full duration is never eligible for an
/// exception: duration is not a data defect, it means the window was not
/// collected at all.
pub fn decide_launch(
    pilot_pass: bool,
    reasons: &[String],
    allow_exception: bool,
) -> LaunchDecision {
    if pilot_pass {
        return LaunchDecision::StartFull;
    }
    if !allow_exception || reasons.is_empty() {
        return LaunchDecision::BlockedPilotGate;
    }
    let covered = reasons.iter().all(|reason| {
        PILOT_DATA_DEFECT_PREFIXES
            .iter()
            .chain(FULL_WINDOW_ONLY_PREFIXES.iter())
            .any(|prefix| reason.starts_with(prefix))
    });
    let has_pilot_defect = reasons.iter().any(|reason| {
        PILOT_DATA_DEFECT_PREFIXES
            .iter()
            .any(|prefix| reason.starts_with(prefix))
    });
    if covered && has_pilot_defect {
        LaunchDecision::StartFullWithPilotException
    } else {
        LaunchDecision::BlockedPilotGate
    }
}
