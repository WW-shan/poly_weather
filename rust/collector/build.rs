//! Record which source tree produced a binary.
//!
//! On 2026-12-04 15:56 the 24h finalizer ran `coverage
//! --allow-unverified-journal` against a release binary that predated the
//! commit adding that flag, so it died and left a 0-byte coverage report. The
//! flag was correct on the command line; the binary was stale. Nothing in the
//! output recorded which binary produced the evidence.
//!
//! This script is deliberately dependency-free and never fabricates a value:
//! when git is unavailable, or the tree is dirty (so the commit does not
//! describe the bytes that were compiled), it emits `unknown`.
//!
//! The value is only re-derived when it could change: a commit, or a file that
//! `git status` reports as modified. Without that filter a dirty working tree
//! would force a full rebuild on every `cargo` invocation, because
//! `cargo:rerun-if-changed` cannot express "any tracked file changed".

use std::process::Command;

const UNKNOWN: &str = "unknown";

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

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    // `HEAD` covers the committed state; the index/working-tree stamp covers
    // uncommitted edits to tracked files. Both are cheap and change on exactly
    // the events that change the answer.
    for path in [".git/HEAD", ".git/index"] {
        if std::path::Path::new(path).exists() {
            println!("cargo:rerun-if-changed={path}");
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
