# Events protocol 1

This is the owner-approved CLI/GUI contract for rust-mirror 0.2.0, approved
2026-11-11. **Published in 0.2.0; 0.1.x does not implement it.**
Consumers may launch the rust-mirror binary or embed the public library in a
worker child process of their own executable, using the shared event serializer.
Both routes use this protocol without parsing human diagnostics or reproducing
mirroring logic.

## Invocation and discovery

```sh
rust-mirror --events jsonl --version
rust-mirror --events jsonl --cancel-stdin sync --config mirror.toml --output run-001
rust-mirror --events jsonl publish --preflight --source generation-001/mirror --base-url https://nexus.example/repository/rust-new
```

`--events jsonl` is global and opt-in. Each stdout line is one UTF-8 JSON object,
terminated by LF; stdout has no human text in this mode. Diagnostics remain on
stderr. Omit the flag for the existing human CLI. Supported commands include
init/list/import/plan/fetch/sync/assemble/rustup/publish/generations/prune and the
legacy fetch-toolchain command. Help/version are local, cheap discovery operations.

A normal stream starts with `hello`, ends with exactly one `result`, and contains
no events after the result. The first event identifies protocol and backend version. Invalid command labels
use `invalid-command` rather than reflecting potentially sensitive malformed argv.
The version command's successful report repeats `protocol` and `tool_version`.
Do not infer a library ABI or a release from the protocol version.

## Common envelope

Every event contains `type`, `seq` (strictly increasing, starting at 0), and
`elapsed_ms` (monotonic milliseconds since this command's event session began).
Unknown additive fields and unknown nonterminal event types must be ignored.
Reject an unsupported protocol major; protocol 1 is the integer `1`. Existing
fields/types/units cannot change meaning within protocol 1. Breaking changes
require a new protocol version. Tool release versions and protocol versions differ.
Each event is flushed promptly. Consumers must bound their input buffers; event
reports can include inventories and exact pruning plans, not merely short messages.

## Event fields

| type | Additional fields | Meaning |
| --- | --- | --- |
| `hello` | `protocol`: integer, `tool_version`: string, `command`: string | First event; no network needed |
| `stage` | `name`: string, `index`: integer, `total`: integer or null | Named workflow phase; index starts at 1; total null when unknown |
| `artifact` | `path`: string, `action`: string, `offset`: integer, `expected_bytes`: integer or null | Begin an operation; action is download/resume/reuse/restart/verify/copy/upload/head/delete; unknown future actions are displayable strings |
| `bytes` | `path`: string, `count`: integer | Cumulative bytes for the current operation on this path, including its resume offset; reset on a new artifact event, not a global transfer total |
| `hashing` | `path`: string, `count`: integer, `total`: integer or null | Cumulative bytes hashed for the current hash pass; starts at 0 and ends at total on success |
| `heartbeat` | `stage`: string, `operation`: string, `path`: string or null, `progress_seq`: integer, `cancel_requested`: boolean | Latest declared work, not proof of completed I/O or freshness |
| `result` | `ok`: boolean, `report`: object or null, `error`: object or null | Terminal outcome; exactly one of successful report or error is present |

Sizes/counts/offsets are nonnegative byte integers. Unknown sizes are null, never
zero estimates. Paths are filesystem paths or relative mirror artifact names, not
credential-bearing URLs. Hashing/copying/reuse and upstream transfers have distinct
operations; byte events must not be summed across them as network traffic.

The heartbeat is emitted by an independent thread about once per second, including
during blocked network reads and long hashing/copying. `progress_seq` is the last
non-heartbeat progress event sequence, so continued heartbeats with unchanged
progress can be distinguished from loss of the backend itself. Before any stage,
heartbeat stage/operation is `starting`; an unknown current path is null.
A heartbeat describes the most recently declared work; it cannot establish that a
blocked syscall made progress. OS suspension, process death, blocked stdout or an
unresponsive event sink can prevent delivery. The GUI owns its monotonic watchdog,
stall warning, grace period and eventual process kill; no network timeout substitutes
for that watchdog. It must keep draining both output pipes to avoid pipe deadlock.

## Reports and typed errors

`result.report` is command-specific JSON data. Plans, catalogs, publication/preflight
reports and retention plans/apply reports contain the same fields as their library
counterparts. Path-returning preparation commands use `{"mirror":"PATH"}`;
init/import use `{"path":"PATH"}`. Sync additionally includes its structured
`report` alongside `mirror`. Help returns `{"text":"..."}`. Version returns
`{"tool_version":"0.2.0","protocol":1}` for the 0.2.0 binary.

An unsuccessful result has `report: null` and:

```json
{"kind":"cancelled","message":"operation cancelled","report":null}
```

`error.kind` is a stable machine identifier: `output_exists`, `resume_mismatch`,
`locked`, `network`, `integrity`, `budget`, `remote_exists`, `auth`, `tls`, `cancelled`,
`invalid`, `io`, `signature`, or `internal`. Unknown future kinds are generic failures.
`message` is human context, never a field to parse. `error.report` optionally carries
partial-operation evidence (not success), notably the successful prefix of pruning.
Credentials, authorization headers and private key bytes never belong in events.

Exit codes are 0 for success, 1 for failure, 130 for cooperative cancellation.
Force termination, OS failures and broken output pipes may leave no terminal result;
the GUI must not synthesize success from an earlier event or exit alone.

## Stop, cancellation and recovery

With `--cancel-stdin`, keep stdin open while working. Send the control record
`{"type":"cancel"}` followed by LF, or close stdin to request cancellation.
Whitespace between its literal tokens is allowed; other records are ignored.
Without this flag stdin is not a control channel and EOF does not cancel.
Ctrl-C and supported process-stop signals request the same cancellation token.
Uncatchable termination cannot emit a result. A cancellation request is idempotent.

Cancellation is checked between files and within transfer/copy/hash loops. A blocked
synchronous request/read may not return before its transport timeout; heartbeats
continue while it waits. After a user-defined grace period the GUI may kill the
process. The final cancelled result means the operation stopped, not that writes
were rolled back. Recovery is operation-specific:

- Fetch/sync keep initialized private frozen-plan state for explicit `--resume`.
  If stopped before initialization committed, inspect the output and use a new
  directory or the documented explicit restart route; never fabricate saved state.
- Assemble/rustup preserve completed inputs and previous generations. Unfinished
  staging is not served. Retry with a new output directory; these operations do not
  claim resumable in-place assembly.
- Publish/preflight preserve local inputs. Preflight makes no remote writes.
  Cancelled/interrupted publication can leave partial remote content. Inspect it
  and use a fresh prefix; no remote resume, overwrite, rollback or deletion is implied.
- Pruning can already have unlinked approved files. Its error report identifies the
  successful prefix when available; a killed process can lose that report. Incomplete
  snapshots fail validation. Inspect/restore them explicitly before another preview.

## Publish preflight and trust

`publish --preflight` and the library preflight API validate local closure,
URL/CA/credential policy, TLS/auth responses and absence of every remote path,
including the late inventory marker. They perform no PUT or DELETE and do not
change server settings. A successful HEAD check is not proof that the server will
permit a later PUT. Actual publish repeats preflight immediately before writing;
preflight is not a reservation or an overwrite token. Publication emits upload and
GET verification progress, verifies bytes, and sends the inventory marker last.
Keep no-redeploy server policy and exclusive publishers. Credentials remain in
`NEXUS_USERNAME`/`NEXUS_PASSWORD` for the CLI; the library takes explicit options.

## Rust embedding API

The 0.2.0 public names are `events::{PROTOCOL_VERSION, Event, EventKind,
Observer, CancelToken, Control, JsonLines}`, root `ErrorKind`, `Error` and
`error_kind`, plus `cli::run_with_events(args, writer, cancel)` for a shared command
adapter. `JsonLines<W: Write>` is the canonical serializer so embeddings need not
reproduce encoding. Controlled operations use additive `_with_control` variants:
`sync::{run_with_control, run_forced_with_control}`, `selection::{fetch_with_control,
fetch_resuming_with_control}`, `collection::assemble_with_control`,
`rustup::prepare_with_control`, `publish::{preflight_with_control,publish_with_control}`
and retention preview/apply variants. Existing convenience calls remain usable.

Observers receive structured progress and heartbeats; callbacks must be quick,
thread-safe and must not reenter the same control. The library does not install
process signal handlers. A CLI session owns hello/result framing, signal/control
input handling and final flushing; library-only callers use the same event types,
control and serializer. A source implementation does not establish registry publication; publication is
verified separately in the release record.

<a id="planned-030-additive-network-operations"></a>

## 0.3.0 additive network operations

The [corporate-network contract](NETWORK.md) specifies public API names,
configuration, secret handling, certificate diagnostics, estimates and caching.
These additions are published in 0.3.0 and retain
protocol 1; 0.2.0 does not implement them.

`check-network`, `releases` and opt-in size measurement use the existing hello,
stage/artifact/bytes/heartbeat and final typed-result framing. Check failures use
`error.report` for the ordered diagnostic report; success returns it in `report`.
Proxy/environment/certificate details in reports are bounded and sanitized.
No credential values, authorization headers or private keys enter events. A TLS
error can include only certificates actually presented; it never changes trust.

An additive `transfer_summary` event carries `completed_bytes`,
`transferred_bytes`, nullable `expected_bytes`, nullable `bytes_per_second`, nullable
`eta_seconds` and `estimated: true`. Completed bytes represent logical transfer
coverage including resumed prefixes; transferred bytes count newly received bytes
in this invocation, excluding reuse/copy/hash. Unknown whole-operation totals and
rate/ETA remain null. Consumers must not treat an estimate as verified completion.
Existing `artifact.expected_bytes` continues to describe that artifact operation.
Unknown additive events/fields remain ignorable; no existing meaning changes.

## Crate mirroring MVP: protocol 1 additions

Owner-approved Phase 1 contract, 2026-11-13; introduced in 0.4.0. Implementation
status and library names are tracked in [the crate contract](CRATES.md). This is an
additive protocol-1 extension: existing envelopes, units, event meanings and terminal
rules remain unchanged. Phase 0 research report schema 0 is not a fetch plan.

New command labels: `crates-plan`, `crates-explain`, `crates-fetch`, `crates-sync`.
Stages include `catalog`, `resolve`, `closure-check`, `measure`, `approval`,
`download`, `verify`, `assemble`, `preflight` and `publish`. Independent heartbeats
continue while waiting for a retry, worker I/O or hashing, carrying the current
stage/operation. Missed heartbeats remain the embedding GUI's watchdog concern.

Use existing artifact actions (`head`, `download`, `resume`, `restart`, `reuse`,
`verify`, `copy`, `upload`) with the generation-relative path, offset and optional
`expected_bytes`. Concurrent artifacts can interleave; per-path cumulative counts
must remain ordered within an operation. Do not interpret arrival order as a global
byte counter. Hashing/copying and network transfer are distinct work. Retry attempts
start another artifact operation with the correct persisted offset.

`result.report` for plan has `schema`, `plan_id`, `roots`, `versions`, `witnesses`,
`counts`, `size_estimate`, `budgets`, `previous_inventory_sha256` and `warnings`.
Unknown archive sizes remain null/unknown counts; HEAD estimates do not prove hashes
or authorize an over-budget stream. Reasons include parent/alias/requirement,
requested features/defaults, target and `lock_only`; explain returns chains to roots.
Fetch reports identify the completed mirror, plan/inventory hashes, transferred and
reused bytes/files. Sync reports have `status: "needs_approval" | "completed"`,
`plan_id`, the frozen plan path, and a mirror only after verified completion.
`needs_approval` is successful preview preparation, not a completed mirror.

Whole-preview consent is bound to `plan_id`: CLI `--approve-plan ID`, or library
`Approval { plan_id }`. The GUI must show the saved preview before supplying that ID.
A resumed operation uses the exact approved frozen plan without live re-resolution.
Mismatched approval is `invalid`; changed persisted identity is `resume_mismatch`;
locked output, checksum/path corruption and budget refusals use existing stable
kinds. No secret, arbitrary URL or unredacted transport diagnostic belongs in reports.
Publication/pruning keep their existing explicit authorization and typed error rules.

Crate concurrency adds three optional nonterminal event types:

| type | Additional fields | Meaning |
| --- | --- | --- |
| `artifact_complete` | `path`, `action`, `bytes`: integer or null, `verified`: boolean | Terminal success of the matching path/action operation; HEAD completion does not imply verified content. |
| `crate_summary` | `files_completed`: integer, `files_total`: integer or null, `transferred_bytes`, `reused_bytes`: integers | Whole crate-fetch counters; finished files count only after complete hash verification/reuse. |
| `retry` | `path`, `attempt`: integer, `wait_seconds`: integer, `kind`: rate_limited/unavailable/transport, `reason`: string | Bounded 429/503/transport retry wait; no raw headers or secret-bearing errors. Heartbeats continue. |

`crates-show` performs local bounded saved-preview loading, with no network.
Plan reports include `observed_at`, per-version typed rows, change classification,
precomputed budget flags and warnings; needs-approval sync includes that exact
preview. Explain reports include bounded `chains`, `total_chains`, `truncated`.
See [GUI field shapes](CRATES.md#gui-field-shapes-and-local-editing) for row, paste,
round-trip and error-context contracts. Unknown additive events/fields remain
ignorable under protocol 1. No GUI consumer should infer completion from the next
artifact's start or parse a TOML catalog in its own code.

## 0.5.0 lock imports (protocol 1)

[Lock import](LOCK-IMPORT.md) ships in 0.5.0 after contract review;
published 0.4.0 does not expose it. Command labels are
`crates-import-lock` and `crates-remove-lock`. Reuse `stage` and independent
heartbeats with stages `lock-read`, `lock-parse`, `lock-diff`, `lock-write`; operation
context is bounded source name/basename, never raw input or git/registry credentials.
Controlled library calls check cancellation during entry processing. No new event
envelope or protocol bump is needed.

Final success carries the contract's `ImportReport`, including typed source/pin
diffs, skipped entries, `accepted`, `written`, and a proposed typed catalog. Rejected
imports emit final `invalid` (checksum conflicts: `integrity`) with the same report
in `error.report`; no partial catalog write. Syntax/version/source/checksum/budget
refusals have line/column diagnostics, bounded totals and truncation flags. Pure
library preview reports can have `accepted: false`; callers must not write them.

Plan version rows add `sources` and default-false `locked_yanked`; an omitted flag
means false in legacy-compatible serialization. Direct lock explain chains have
`source` plus exact `identity`, rather than fabricated native feature steps.
Crate prune previews add `keep_sources: [{ path, sources }]` with structured
`{ kind: lock|manual|pinned, name, digest }` reasons alongside the shared policy prose.
Discovery can report completed crate workspaces as `pruned` when their whole mirror
is absent; this never treats an unfinished/partial mirror as a completed prune. Frozen-plan schema 2 / crate-inventory schema 5 are distinct from
protocol 1; old plan/inventory readers refuse the new schemas. Whole-plan approval,
metadata-only preview loading, immutable replay/resume and existing error meanings
remain unchanged. Lock sources need no original file after import.

## 0.5.1 index collision reports (protocol 1)

Crate plan/show and needs_approval.preview add optional `index_warnings` (absent means
empty). Each entry has `kind: "build_metadata_collision"`, `name`,
`normalized_version`, and `versions: [{version, checksum, yanked}, ...]`. These
observations retain full upstream identities and are bound into frozen approval;
existing human `warnings` strings remain separate. Groups are bounded to 32 records,
1,024 warning groups per plan and 1,024 bytes per version string. A budget refusal
replaces silent truncation. Fetch/resume does not refresh these frozen observations.

Selecting or retaining a normalized identity whose observed records disagree on
checksum fails with error.kind `invalid`, error.report.kind
`index_version_collision`, the same name/normalized_version/versions context, and
`selected_version`. The human message names a conflicting pair and both checksums.
Yanked/nonmatching records stay outside ordinary candidate selection; no checksum
or original index line is merged. Same-checksum variants retain distinct full
identities. Other validation and resource refusals still apply.

Public library types are `crates::{IndexWarning, IndexWarningKind, CollisionVersion}`;
`Plan`, `mirror::FrozenPlan`, `Cohort` and `RetentionObservation` expose
`index_warnings`. Empty arrays are omitted so legacy canonical identities remain
unchanged. Rust callers constructing these structs must initialize the new fields.
An older 0.5.0 strict reader refuses a new plan containing these fields; use 0.5.1
throughout such a plan's lifecycle. The framing/protocol version remains 1.

### Nonidentity crate metadata warnings (0.6.1)

CLI plan/show/explain result reports and sync `needs_approval` reports may add
optional `metadata_warnings`: `{kind: "upstream_metadata_drift", identity:
{name, version}, fields: ["rust_version", ...]}` records. Missing means empty.
These diagnostics come from `FrozenPlan::metadata_warnings()` and are presentation
fields only: saved frozen-plan JSON and its `plan_id` are unchanged. In a sync
result, the field is beside `preview`; the `preview` itself stays unchanged.
Explanation diagnostics are limited to the requested package/version.

Protocol 1's existing rule requires consumers to ignore unknown additive fields,
including these command-report fields. This rule does not relax the strict saved
plan schema. Persist the plan file produced by the command, not an enriched CLI
report. Library callers obtain typed warnings through the method; `FrozenPlan`,
`ExplainReport` and `SyncReport` gain no fields. See [crate semantics](CRATES.md).

Manifest authentication adds typed result error kind `signature`. Plan/catalog
and sync reports include per-manifest verification evidence and the explicit
unsigned policy; evidence is recomputed from original bytes, not trusted as a
claim. See [SIGNATURES.md](SIGNATURES.md).
