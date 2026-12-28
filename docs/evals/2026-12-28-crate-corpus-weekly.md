# Weekly crate corpus triage, 2026-12-28

[Scheduled run 52314992754](https://github.com/rustcommons/rust-mirror/actions/runs/52314992754)
passed on main `63befa13b385b6640c8861f93e219aeb71601f58`: 21 cases,
219 Cargo profiles, 13 clean and eight upstream cases. There are no regressions
or upstream_needs_review cases. All three native guards passed. Frozen replay
retains 100 roots and 186 versions. Eight current archives verified through the
native fetch path and independent checksum checks: 4,841,601 bytes in 2.062 seconds,
within the 32 MiB budget.

## Classification review

| Case | Classification and evidence |
| --- | --- |
| top-crates | Upstream: cc 1.16.0 and Tokio 1.55.1 replace selected predecessors; proc-macro2 1.0.113, syn 3.0.12 and rustix 1.1.7 enter the union alongside still-required pinned versions. Matching new index versions and all 100 Cargo root oracles account for the change; union 205. |
| reqwest-declared | Upstream: cc, proc-macro2, syn, Tokio, rustix and the wasm-bindgen/js-sys/web-sys family advance. The new closure includes windows-sys 0.101.0 transitively. Exact Cargo agreement, causal index additions and unchanged over-selection limits pass; union 155. |
| tokio-full | Upstream: proc-macro2 1.0.107 to 1.0.113 and syn 3.0.10 to 3.0.12, with corresponding index additions and Cargo agreement; union 24. |
| ndk-sys-declared | Upstream: proc-macro2 1.0.107 to 1.0.113, with its index addition and Cargo agreement; union 8. |
| lock-ripgrep-12-1-1 | Upstream index observations only; pinned selections, checksums and served selected lines are unchanged (55 versions). |
| lock-rust-analyzer-2020-06-01 | Upstream index observations only; pinned selections, checksums and served selected lines are unchanged (153 versions). |
| lock-ripgrep-15-1-0 | Upstream index observations only; pinned selections, checksums and served selected lines are unchanged (51 versions). |
| lock-fd-v10-4-2 | Upstream index observations only; pinned selections, checksums and served selected lines are unchanged (125 versions). |

Every shared selected row remains unchanged, with no identity/checksum mutation.
Changed real-root profiles have exact Cargo agreement with zero extra selections;
existing synthetic over-selection allowances are preserved, not expanded.
Explanatory metadata remains informational. Unselected upstream additions do not
excuse selection changes.

## Issue and release gate

The sole matching [issue #90](https://github.com/rustcommons/rust-mirror/issues/90)
correctly remains open with this run's exact summary. Ownership was checked using
label `rust-mirror-corpus`, creator `github-actions[bot]` and marker
`<!-- rust-mirror-crate-corpus -->`, excluding PRs.
The production release_check function with live GitHub API data selects this
weekly for current main because its SHA matches exactly. A later baseline merge
changes watched paths and requires fresh release-head qualification or a new
qualifying weekly.

## Reviewed proposal

Adopt only the successful full weekly's four changed expectations and coherent
sparse-index bundle. Preserve all root pins, declared features/defaults, original
project locks, synthetic expectations and frozen historical files. The four lock
expectation documents remain byte-identical. This is not a ranking refresh or a
product/dependency/version change. Ordinary fast PR and full dispatch validation
run on the data head; their results are recorded in the PR before review.
Never auto-merge baseline updates.
