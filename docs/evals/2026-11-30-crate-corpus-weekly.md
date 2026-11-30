# First scheduled crate corpus triage — 2026-11-30

The [scheduled run 46468342665](https://github.com/rustcommons/rust-mirror/actions/runs/46468342665)
passed at main `c1416e5d6986786be91b0087c5ce76a298ae9bc3`. It performed the full
suite without `--record`: 21 cases, 219 Cargo profiles, 14 clean and seven upstream.
There were no regressions or unconfirmed upstream cases. All three native integrity
guards passed. No archive requests were made; archive-byte estimates remain unknown.
The immutable historical control reproduced 100 roots and the 186-version union.

## Reviewed differences

| Case | Classification | Evidence |
| --- | --- | --- |
| top-crates | upstream | Union 186 to 189: adds allocator-api2 0.2.22, cc 1.12.0, find-msvc-tools 0.1.16, toml_parser 1.1.7+spec-1.1.0, zerocopy/zerocopy-derive 0.8.66; removes allocator-api2 0.2.21, find-msvc-tools 0.1.15 and toml_parser 1.1.6+spec-1.1.0. Cargo agrees for changed roots before and after. |
| reqwest-declared | upstream | Replaces cc, find-msvc-tools, h2, hyper and ipnet with newly published versions; union remains 155. Exact Cargo agreement before and after. |
| tokio-full | upstream | New smallvec prerelease index entry; all 24 selected identities and served lines unchanged. |
| lock-ripgrep-12-1-1 | upstream | New cc/clap index entries; all 55 lock-selected identities and served lines unchanged. |
| lock-rust-analyzer-2020-06-01 | upstream | New cc, anyhow, arrayvec, relative-path, salsa/salsa-macros and smallvec entries; all 153 lock-selected identities and served lines unchanged. |
| lock-ripgrep-15-1-0 | upstream | New cc, anyhow and find-msvc-tools entries; all 51 lock-selected identities and served lines unchanged. |
| lock-fd-v10-4-2 | upstream | New cc, anyhow, clap/clap_builder, find-msvc-tools, jiff/jiff-static and libredox entries; all 125 lock-selected identities and served lines unchanged. |

The report also records informational inclusion-reason changes. The triage checked
selected-record consistency, exact upstream line provenance, meaningful index changes
within changed roots' closures, before/after Cargo agreement and no growth in any
per-root native-only allowance. No existing identity mutation or yank was reported.
New versions outside a root's closure do not excuse selection changes.

## Tracking and release gate

The tracking job correctly opened [issue #90](https://github.com/rustcommons/rust-mirror/issues/90):
creator `github-actions[bot]`, label `rust-mirror-corpus`, managed marker
`<!-- rust-mirror-crate-corpus -->`, and the matching report body. It remains open
while these upstream differences await reviewed baseline acceptance. PR/dispatch
runs do not close the weekly issue; a later clean scheduled run handles closure.

Calling the repository's `release_check` with live GitHub API responses accepted
run 46468342665 for current main `c1416e5`, exactly the weekly's commit. This is
coverage of that main commit, not of future watched-path changes.

## Baseline proposal and limits

This reviewed proposal copies the seven upstream expectations and combined live
sparse-index bundle from the full successful weekly artifact. Each changed expected
file records the source commit and Cargo run. Root profiles, rankings, lock inputs,
frozen historical files and reviewed native-only allowances stay unchanged. No
product, dependency, version or classifier policy changes are included.

The scheduled run provides the full pre-update conformance evidence; a separate
full workflow dispatch on the baseline-update branch must qualify the proposal
before merge. Its result is not implied by the earlier weekly. This PR requires
review and is never automatically merged.
