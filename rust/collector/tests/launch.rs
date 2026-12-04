use polyweather_collector::launch::{decide_launch, LaunchDecision};

fn reasons(values: &[&str]) -> Vec<String> {
    values.iter().map(|value| value.to_string()).collect()
}

#[test]
fn passing_pilot_starts_the_full_window() {
    assert_eq!(decide_launch(true, &[], false), LaunchDecision::StartFull);
}

#[test]
fn short_pilot_never_gets_an_exception() {
    // A pilot that exited early did not collect the window at all. Duration is
    // not a data defect, so an operator exception must not authorize a launch.
    let short = reasons(&[
        "pilot duration 18000000ms is below 24h",
        "ready leg fraction 0.99 is below 0.995",
    ]);
    assert_eq!(
        decide_launch(false, &short, true),
        LaunchDecision::BlockedPilotGate
    );
}

#[test]
fn duration_only_failure_is_blocked_even_with_an_exception() {
    let short = reasons(&["pilot duration 18000000ms is below 24h"]);
    assert_eq!(
        decide_launch(false, &short, true),
        LaunchDecision::BlockedPilotGate
    );
}

#[test]
fn data_defect_with_full_window_reasons_allows_the_exception() {
    let defect = reasons(&[
        "ready leg fraction 0.9485 is below 0.995",
        "unresolved gap 41655s exceeds 300s",
        "full duration 77384083ms is below 7d",
        "settled legs 72 are below 100",
    ]);
    assert_eq!(
        decide_launch(false, &defect, true),
        LaunchDecision::StartFullWithPilotException
    );
    assert_eq!(
        decide_launch(false, &defect, false),
        LaunchDecision::BlockedPilotGate,
        "the exception must require an explicit operator request"
    );
}

#[test]
fn unrelated_failure_blocks_the_launch() {
    let broken = reasons(&["replay gate failed"]);
    assert_eq!(
        decide_launch(false, &broken, true),
        LaunchDecision::BlockedPilotGate
    );
}

#[test]
fn no_reasons_and_no_pass_blocks_the_launch() {
    assert_eq!(
        decide_launch(false, &[], true),
        LaunchDecision::BlockedPilotGate
    );
}

#[test]
fn only_full_window_reasons_do_not_justify_an_exception() {
    // A pilot can never satisfy the seven-day gates. Without a real pilot data
    // defect there is nothing to except.
    let only_full = reasons(&[
        "full duration 86400000ms is below 7d",
        "settled legs 72 are below 100",
    ]);
    assert_eq!(
        decide_launch(false, &only_full, true),
        LaunchDecision::BlockedPilotGate
    );
}
