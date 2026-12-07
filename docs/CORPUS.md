# Tracked crate regression corpus

The owner authorized this suite on 2026-11-23. It turns the dated qualification
corpora into reviewed regression inputs. Resolution and planning remain native;
Cargo is a CI oracle only and is never invoked by the product.

## Coverage and execution

The versioned [corpus README](../tests/corpus/README.md) describes each input and
its limits. Definitions carry schema 1, a creation date and source. Top roots use
exact reviewed versions, explicit features and default-feature flags. The current
ranking has 100 roots; tricky cases add named feature/target/links/yank/collision
profiles, and four pinned real project locks retain their original bytes.

Build the checkout's CLI, then run metadata-only planning locally:

```sh
cargo build --locked --bin rust-mirror --jobs 2
python3 scripts/corpus.py run --binary target/debug/rust-mirror --output /tmp/corpus-run
```

Use a new output directory. `--fast` keeps the two complete top-100 native plans,
all synthetic cases, selected live cases and one lock project. CI checks eight
representative Cargo root profiles per top-100 plan **plus every root with a
changed selection**. Additional roots keep their original indices so shared
dependency provenance is matched to the correct root. This obtains the same N1
Cargo evidence for real updates outside the sample, rather than waiving missing
proof. Full weekly/manual CI checks all roots and
all lock projects. CI adds `--oracle`, which refuses outside GitHub Actions.
Local reports qualify planning only; they do not substitute for CI conformance.
A likely upstream resolver change without Cargo proof fails as
`upstream_needs_review`; unchanged local cases can still be clean.
Python uses only its standard library. The loopback TLS fixture uses the existing
OpenSSL certificate helper without installing roots into the machine trust store.

Planning goes through the actual CLI and its fixed-origin, certificate-verified
transport. A bounded, owned CONNECT fixture supplies either the committed frozen
observations or a coherent live sparse-index snapshot. It refuses all archive GETs,
HEADs and non-index CONNECTs. Registry concurrency is one; at most four local
request handlers run. Metadata is bounded to 32 MiB per index and 512 MiB per run.
The existing product User-Agent/contact is used for upstream requests. An optional
private `--cache DIRECTORY` preserves ETags and Last-Modified values across runs;
conditional HTTP 304s reuse original bytes. Within one run every observer, including
Cargo, receives the same bytes. CI hosts are ephemeral and start with a fresh cache.
No repeated ranking API crawl runs here. PR and local runs remain archive-free;
full scheduled/dispatched CI adds the explicit live archive phase below.

## Sampled live archive qualification

Scheduled and full `workflow_dispatch` runs add an explicit native fetch phase
**after** metadata planning and Cargo qualification. PRs, pushes and local runs do
not download archives, even if `--fast` is omitted. No Cargo fetch or compilation
is involved. [The sampler](../scripts/corpus_archives.py) uses the checkout CLI's
real `crates plan` and `crates fetch`, with explicit approval of each frozen plan.

The sample targets eight live top-crates roots, with a minimum of five when
budgets allow. Only roots whose current selected closure is exactly that root are
eligible; no dependencies are cut from a plan. The eligible set is ordered by
SHA-256 of `ISO-year-Wweek:name@version`, making a week's selection reproducible
and rotating it across weeks. If a cohort refused an agreed upstream-yanked root,
independently successful live-root proofs remain eligible. The sample tests
currently selected versions, not an automatic latest-version or ranking refresh.
Large/feature-heavy closures and unsampled archives remain outside this probe;
the separate full Cargo suite covers their resolver behavior.

Admission uses official-CDN HEAD lengths, at most 24 candidates, with the existing
product User-Agent/contact, no redirects and concurrency one. Unknown lengths,
archives above 8 MiB and candidates exceeding the remaining 32 MiB payload budget
are recorded as skipped. At least five archives must be fully verified, even if
other candidates disappeared upstream; fewer always fails coverage. Each
sample plan preserves the exact selected version, checksum and live index-line
bytes. Native transfer policy enforces 8 MiB per archive, 32 MiB across the sample,
concurrency one and one attempt. A confirmed unavailable archive consumes no
verified-sample slot. After a native 404/410, continuation requires its matching
workspace receipt to show zero transferred bytes and all private payload files to
be empty. The sampler continues toward eight verified archives, or until its
24-candidate or byte limit is reached. Other failed streams stop the sample so an
uncertain remaining allowance is never spent twice. HEAD/HTTP framing and metadata
bytes are outside the payload budget.

Only the sampler retries transient HEAD 5xx/connection errors once after 0.25 s.
Native fetch 5xx/connection errors get one sampler retry with `--resume` on the same
approved plan **only** when the matching receipt and payload files prove zero
bytes were transferred. Product `attempts=1` is unchanged. A partial stream, TLS or
checksum error, 404/410, or upstream backoff is never retried. A second failure is a
regression. Per-candidate HEAD/fetch attempt counts and the first native fetch
error are recorded; at most two admission HEAD attempts per candidate are made.

The native fetch verifies each archive against its index checksum. Python then
independently checks the completed archive's path, length and SHA-256 against the
same live index record and checks the native byte/completion receipt. JSON
`live_archives` and the Markdown summary report the week, eligible/sample roots,
HEAD estimates and skips, actual verified bytes, per-root plan/fetch/total timing,
checksums, approval identities and failures. Failed streams have a conservative
transfer-byte upper bound, not invented successful-byte counts. Plans and CLI
logs are artifacts; downloaded archives are not uploaded.

Failures are `regression` unless the **exact** object returns HTTP 404/410 and a
fresh independent HEAD confirms 404/410. A fresh sparse-index request must also
confirm that this exact row is now yanked (with its identity/checksum unchanged),
that this version's row is gone, or HTTP 404/410 for that crate's index. A listed,
unyanked version must remain downloadable: its 404/410 is a regression, even with
a metadata backfill or a yank of another version/crate. The report retains the
URL, both statuses, fresh index hash/record and original selected record, and says
**yanked upstream** or **removed upstream**. An unrelated yank, checksum/dependency
mutation, checksum failure, TLS/auth error, generic network outage or missing
evidence cannot earn this exemption. Proven upstream disappearance is reported
individually; it never waives the five-verified-archive minimum.
Archive-only upstream changes update the weekly issue without proposing resolver
baseline changes. Existing C1/N1, over-selection and source-ordinal rules stay in
force for all metadata cases.

## Historical MVP archive qualification

The `top100-conformance` job in [crates-mvp.yml](../.github/workflows/crates-mvp.yml)
uses [prove_crates_top100.py](../scripts/prove_crates_top100.py) to plan the unchanged
2026-11-13 roots against the same SHA-256-pinned frozen index bundle as this suite.
Its historical pin-project-lite 0.2.17 observation predates the upstream yank; the
maintained corpus's former 0.2.18 pin is a separate profile. No fixture line or
production yank rule is changed to make either version eligible against today's
live index.

Both native planning and Cargo's full/filtered comparison use historical metadata.
A missing frozen path fails closed: the native CONNECT fixture has no live-index
fallback, and the Cargo oracle's `--offline-index` requires an explicit cache and
frozen plan. The harness verifies all native observation hashes against the bundle
and requires 100 roots, matching native/Cargo 186-version unions, and zero planning
or oracle archive requests. Snapshot/fixture hash changes fail before planning.

This job remains distinct from the metadata-only corpus: after planning and Cargo
qualification it explicitly approves the frozen plan, downloads the historical
archives from the official CDN, verifies their hashes and measures actual byte
overfetch. It requires the recorded 45,125,358-byte archive union with zero extra
bytes. It does not claim that those historical versions are currently unyanked or
build their code. Plans, original index bytes, Cargo locks and the measured-byte
report remain CI artifacts. The other native HTTPS client/resume/Nexus jobs remain
separate coverage. No new dependency or production-code exception is involved.

A local planning-only check (no Cargo or archive downloads) is available:

```sh
python3 scripts/prove_crates_top100.py --driver target/debug/examples/crates_mvp --oracle-driver target/debug/examples/crates_phase0 --work /tmp/top100-plan --plan-only
```

## Reports and metrics

`report.json` contains exact source/binary/corpus identities, per-case and per-root
resolved versions, union, original record identities/reasons, index collisions,
metadata warnings, typed refusals and timings. CI records independent native-root
and full/filtered Cargo timings for sampled/all multi-root profiles. A local aggregate
plan has only aggregate timing; it does not pretend to measure each root separately.
`summary.md` is the short verdict. JSON, Cargo locks/logs and baseline proposals are
retained as workflow artifacts, excluding private keys, Cargo homes and archives.

Cargo independently generates lockfiles against full and proposed filtered sparse
indexes, and must resolve within native per-root coverage. For imported real locks,
Cargo checks exact registry aliases with the original lock as preferences using
`cargo update --workspace`; every registry identity/checksum must equal the native
pin union in both indexes. This is registry-projection conformance, not a project
build or a reconstruction of git/path/workspace dependencies and feature settings.
Native frozen-plan `show` must round-trip its saved data. The events adapter's
optional null fields are normalized to TOML's omitted-field representation; false,
zero, empty arrays and every non-null field remain significant.

Version overfetch is the native-only set divided by the Cargo set. CI fails any
new per-root native-only version beyond its reviewed baseline allowance. `known_archive_bytes`
and `unknown_archives` explicitly distinguish known lengths from missing estimates.
Sparse index records do not provide archive lengths; planning/oracle stages make
no CDN HEAD/GET calls, so their estimates can be zero-known/all-unknown and byte
overfetch is null, never claimed as 0%. The live sample reports its own verified
bytes separately. The historical 45,125,358-byte measurement is labeled as original
qualification evidence here; the separate MVP job remeasures that historical set.

## Baseline and classification rules

Every case first replays the exact committed metadata with the current binary,
then plans against live metadata. Committed deterministic expected results exclude
wall time, observation timestamps and plan IDs, but include original index-line
hashes and native provenance. This frozen control is mandatory even when upstream
metadata changed concurrently.

- **Clean:** frozen replay, expected selection and live inputs/selection agree.
- **Explanatory metadata (informational):** `version_details.reasons`,
  `primary_reason`, `sources` and `root_aliases` explain why a
  version was included. Changes only to these fields never fail, on live or frozen
  replay inputs. They remain in the JSON native output and appear as informational
  differences (including phase, version and changed fields), with counts in the
  Markdown summary. No baseline update is required solely for these explanations.
  The exclusion is an explicit field list: selected versions, checksums, served
  index rows/byte hashes, other resolver state and per-root membership remain
  checked. `source_ordinal` controls served index-line order and remains
  integrity-significant; an ordinal-only change on identical live or frozen
  inputs is a regression. Version/checksum summaries must agree with their served
  index records;
  a new upstream version and Cargo agreement cannot excuse an inconsistent
  checksum or a served line for a different selected version. Root membership is compared **within each root**, so another root's
  provenance or membership changes cannot mark an unchanged shared root as changed.
  Only a root whose own selection changes needs new causal/Cargo evidence; when
  explanations change alongside a real selection change, every rule below still
  applies.
- **Our regression:** current selection differs on frozen inputs, selection changes with
  unchanged inputs, a named edge-case expectation breaks, or an unexplained refusal
  appears. Missing expected cases fail rather than teaching the runner new behavior.
- **Upstream (report, not fail):** frozen replay passes, and for every root whose
  resolved output changes, Cargo's selections equal the native selection exactly
  both before (recorded in the expected baseline) and after (this run). Selection
  identity preserves each root's selected versions/checksums and exact served index
  provenance; explanatory fields cannot hide checksum or byte changes. At least
  one crate in that root's old/new resolved closure must have a real index change:
  a new version, yank or identity-field change. The per-root over-selection guard
  must also pass. This permits transitive shifts: a new serde can pin a different
  existing syn even when syn's own index is unchanged. Changes outside the root's
  resolved closure and formatting-only changes cannot excuse resolver differences.
  Direct existing identity mutation/removal still fails conservatively. Exact
  nonidentity line provenance is reported separately; it never excuses a resolver
  change or invented output. A new refusal uses only the explicit agreement path below.
- **Agreed upstream yank refusal:** a refused root is `upstream` only when
  rust-mirror's typed `no_matching_version` context names the exact declared pin,
  Cargo independently refuses that same exact pin with its explicit yank diagnostic,
  and the baseline/live index records show that version changing from not-yanked
  to yanked. The rest of that record and the entire declared profile (including
  features/defaults) must be unchanged. An already-yanked, different-version or
  unrelated-crate yank, another refusal reason, missing proof or one-sided refusal
  stays `regression`. This path does not infer a Cargo reason from a nonzero exit.
  The report and weekly issue explicitly say **yanked upstream**.

  A cohort refusal does not mean every root refused. The runner independently
  replays and plans every root, including all roots in a fast run when the cohort
  refuses. Each frozen root must match the reviewed cohort's selected identities,
  checksums, served bytes and `source_ordinal`, and its recorded Cargo selection.
  The derived `lock_only` role can differ between a single-root plan and a
  combined cohort; only that cross-context comparison accounts for it. It remains
  checked on exact aggregate replay and each root's before/after comparison.
  Successful roots retain the ordinary C1/N1 causal/Cargo/provenance checks and
  over-selection guard. The aggregate's typed refusal must name an agreed yanked
  root; an unrelated aggregate error is still a regression. JSON `refusal_roots`
  retains per-root frozen/live outputs, typed refusals, Cargo evidence and verdicts.
  The aggregate remains refused: independent roots are evidence, not a published
  cohort plan. No replacement aggregate baseline is proposed for it. Refresh the
  affected profile in a separate reviewed data PR and qualify it with full Cargo
  before accepting a new successful baseline; never copy the failed weekly's data.
- **Upstream needs review (fail):** `upstream_needs_review` means **likely upstream;
  confirm with a full run**. A changed root has a meaningful closure change but
  lacks before/after Cargo proof, as on local runs or outside the PR fast subset.
  Missing proof cannot be inferred from native versions. This is distinct from a
  demonstrated regression, fails the workflow/release gate, creates/updates the
  weekly tracking issue, and does not produce an accepted baseline proposal.
- **Over-selection regression:** each CI root's native-only version set is compared
  with its committed `oracle_native_only` allowance. Any new extra version fails,
  even when Cargo remains a subset and upstream metadata changed. Allowances come
  from the reviewed full run 45112301249, not the current live output; proposals
  preserve the allowances. Each baseline row also stores actual full/filtered
  `cargo_versions`/`filtered_versions` from that run. Proven upstream proposals
  update Cargo selections while preserving reviewed native-only allowances. All live cases have zero extras. Four synthetic cases intentionally
  retain finite alternate-version coverage (2/2/2/1 extras), recorded explicitly.
  Missing allowances fail CI. Local runs without Cargo cannot qualify this guard.
- **Cargo disagreement (regression):** Cargo/full/filtered coverage, refusal or
  locked checksum results disagree, or a changed root lacks exact before/after
  equality despite available proof. Fail even with concurrent upstream changes.
- **Infrastructure failure:** a timeout, missing output or transport/format error
  prevents qualification. Fail and report it; never propose it as an upstream update.

The [classification tests](../tests/test_corpus.py) exercise these rules, including
concurrent upstream changes that must not mask a frozen-input regression.
The frozen 2026-11-13 control must still reproduce 100/100 roots and the exact
186-version union; a changed total fails. It is distinct from the current ranking.

## Refresh and reviewed baseline proposals

The frozen [2026-11-13 fixture](../tests/fixtures/crates-top100-20261113.json) is
immutable. Refresh only the current ranking explicitly:

```sh
python3 scripts/corpus.py refresh --report /tmp/root-refresh.json
# Review added_roots, removed_roots, changed_profiles and the .proposal.json first.
python3 scripts/corpus.py refresh --write --report /tmp/root-refresh-reviewed.json
```

A refresh performs one bounded official crates.io API request. Existing declared
features/default choices are preserved for retained names; new roots receive
explicit defaults enabled and an empty extra-feature list. Every refresh is a PR
showing added/removed roots and profile/version changes, even when both root-name
lists are empty. The initial 2026-11-23 refresh retains all 100 names, updates 16
root versions, and leaves the frozen fixture untouched.

When live inputs change, the artifact contains `proposed-baseline`, `baseline.patch`
and `baseline-update.md`, a proposed baseline-update PR description. Nothing is
pushed, committed, opened or merged automatically. Review the full JSON metadata
deltas and proposed files. Require a full dispatch before copying proposals into
`tests/corpus`, then run another full dispatch on the baseline-update head. A PR
fast report is an incomplete proposal and never a full release qualification.
Local `--record` can bootstrap deterministic expectations into the output directory;
it never edits committed baselines and is not conformance proof. A failed report
must be investigated before any proposed baseline is accepted. The Repository
Review Agent reviews this suite and later intentional behavior changes before merge.

## Weekly issue and release gate

[corpus.yml](../.github/workflows/corpus.yml) runs weekly, on dispatch and on relevant
PRs; Dependabot PRs skip it. Only the weekly tracking job has `issues: write`.
It opens or updates one issue titled **Crate corpus report** when something changed
or failed, reopens that same issue after a later change, and closes it when clean.
Discovery queries the dedicated `rust-mirror-corpus` label and creator
`github-actions[bot]`, following all pages; the label is created if absent. Updates
and closure additionally require the exact bot author, label and managed marker,
and exclude PRs. Human-created lookalikes, including the same title/marker, are
never edited or closed. Multiple owned matches refuse rather than creating another
issue; title alone is never ownership.
The issue distinguishes `upstream_needs_review` (likely upstream; confirm with a
full run, still failing) from confirmed upstream changes and regressions.
Manual dispatch and PR jobs never write issues. There is no automatic baseline PR
or merge; the tracking issue points to report/proposal artifacts.

Before a release, the latest weekly run must have succeeded with every difference
clean or classified upstream, or a full dispatch on the exact release commit must
pass. A weekly qualifies only on the release commit itself or when no watched
path changed from its ancestor commit to the release commit. The gate reads the
actual PR path filters in `corpus.yml` and uses local Git ancestry/path comparison,
without the API changed-file limit. The shared list covers all `src/**`, root
Cargo files, the corpus runner/transport and imported Python helpers, the native
guard test, corpus data, corpus unit tests and the workflow itself. In particular,
a `src/cli/crates.rs`-only or fixture-helper-only change invalidates an old weekly.
Relevant changes, absent history or an
unsupported filter spelling require an exact-head dispatch. The tag gate uses:

```sh
python3 scripts/corpus.py release-check --repository rustcommons/rust-mirror --sha FULL_COMMIT_SHA
```

A failed/in-progress latest weekly cannot be replaced by an older successful weekly;
only the exact-head dispatch alternative can clear it. See the
[release checklist](RELEASING.md#before-merge-and-publication). No new dependency,
version bump, software release or production registry/Nexus operation is part of
maintaining this suite.

## Initial qualification, 2026-11-23

[Fast PR run 45112299093](https://github.com/rustcommons/rust-mirror/actions/runs/45112299093)
passed all 16 cases. [Full branch dispatch 45112301249](https://github.com/rustcommons/rust-mirror/actions/runs/45112301249)
on implementation commit `9c8277b23492937a4928e47068f2447abb0eaf50` passed all
21 cases, 219 Cargo profiles and three native guards. Both reports were clean,
with no upstream differences or archive requests. Each top-100 corpus reproduced
100/100 roots and matching native/Cargo 186-version unions. The frozen union also
matched every version identity in the original retained qualification artifact.
All four lock projections preserved their 55/153/51/125 registry identities and
checksums. Reports are attached to [PR #84](https://github.com/rustcommons/rust-mirror/pull/84);
artifact retention is 30 days, while inputs and expected results remain committed.
This is bounded metadata-resolution evidence, not archive integrity, compilation,
project build, arbitrary feature completeness or perpetual upstream compatibility.
