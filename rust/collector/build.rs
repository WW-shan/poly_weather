//! Record which source tree produced a binary.
//!
//! On 2026-12-04 15:56 the 24h finalizer died and left a 0-byte coverage
//! report. Nothing in the output recorded which binary produced the evidence,
//! which made the failure undiagnosable from the artifacts alone.
//!
//! This script is deliberately dependency-free and never fabricates a value:
//! when git is unavailable, or the tree is dirty (so the commit does not
//! describe the bytes that were compiled), it emits `unknown`.
//!
//! The value is re-derived when package inputs or git state change. Source
//! directories are watched recursively rather than as individual files, so a
//! newly added source file is covered without maintaining a file list. Those
//! watches keep an unchanged tree from forcing this script to run on every
//! `cargo` invocation.

use std::path::Path;
use std::process::Command;

const UNKNOWN: &str = "unknown";
const PACKAGE_INPUTS: &[&str] = &[
    "build.rs",
    "Cargo.toml",
    "Cargo.lock",
    ".cargo",
    "rust-toolchain",
    "rust-toolchain.toml",
    "src",
    "tests",
    "benches",
    "examples",
    "scripts",
];

fn git(args: &[&str]) -> Option<String> {
    let output = Command::new("git").args(args).output().ok()?;
    if !output.status.success() {
        return None;
    }
    let text = String::from_utf8(output.stdout).ok()?;
    let text = text.trim();
    if text.is_empty() {
        None
    } else {
        Some(text.to_string())
    }
}

fn git_path(path: &str) -> Option<String> {
    git(&["rev-parse", "--git-path", path])
}

fn rerun_if_changed(path: &str) {
    println!("cargo:rerun-if-changed={path}");
}

fn rerun_if_exists(path: &str) {
    if Path::new(path).exists() {
        rerun_if_changed(path);
    }
}

fn main() {
    for path in PACKAGE_INPUTS {
        rerun_if_exists(path);
    }

    // Resolve git metadata through git so linked worktrees work too: there
    // `.git` is a file, and `.git/HEAD` / `.git/index` do not exist.
    for path in ["HEAD", "index", "packed-refs", "logs/HEAD"] {
        if let Some(path) = git_path(path) {
            rerun_if_exists(&path);
        }
    }
    if let Some(head_ref) = git(&["symbolic-ref", "--quiet", "HEAD"]) {
        if let Some(path) = git_path(&head_ref) {
            rerun_if_exists(&path);
        }
    }

    let sha = match git(&["rev-parse", "HEAD"]) {
        // A dirty tree means the commit does not describe the compiled bytes,
        // so reporting the commit would misattribute the evidence.
        Some(sha) if git(&["status", "--porcelain", "--untracked-files=no"]).is_none() => sha,
        _ => UNKNOWN.to_string(),
    };

    println!("cargo:rustc-env=POLYWEATHER_GIT_SHA={sha}");
}
