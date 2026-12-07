//! Pilot-to-full-window launch decision.
//!
//! The decision is deliberately kept in Rust so it is unit-testable. The shell
//! transition script must not re-implement it: an untested shell copy is how a
//! pilot that died early was allowed to authorize a seven-day window.
//!
//! Current-source evidence has no operator exception. A pilot either passed
//! every configured readiness gate or the full-window launch is blocked.

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LaunchDecision {
    StartFull,
    BlockedPilotGate,
}

impl LaunchDecision {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::StartFull => "START_7D",
            Self::BlockedPilotGate => "BLOCKED_PILOT_GATE",
        }
    }

    pub fn launches(self) -> bool {
        matches!(self, Self::StartFull)
    }
}

/// Decide whether the seven-day window may start.
///
/// `pilot_pass` is the evaluator verdict. A failed pilot is always blocked;
/// there is no data-defect or old-binary exception.
pub fn decide_launch(pilot_pass: bool, _reasons: &[String]) -> LaunchDecision {
    if pilot_pass {
        LaunchDecision::StartFull
    } else {
        LaunchDecision::BlockedPilotGate
    }
}
