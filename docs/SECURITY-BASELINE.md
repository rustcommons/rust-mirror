# Repository security automation

The organization security policy and private reporting route are maintained in
[rustcommons/.github](https://github.com/rustcommons/.github/security/policy).
This guide describes this repository's build/dependency automation, not a separate
disclosure policy or an assertion that all software is vulnerability-free.

## Source and dependency gates

All main changes require a PR, including administrative maintenance. Preserve the
required lf-only check, reviewable commits and other CI checks. Never force-push or
delete main; protected v* tags cannot be updated or deleted. Do not use the ruleset's
administrative bypass as a normal workflow. The coordinator enabled the provider
settings on 2026-11-15; this PR does not alter repository settings.

Workflows name explicit runner images (ubuntu-22.04, ubuntu-24.04, windows-2025,
macos-15, macos-15-intel), never moving *-latest labels; GitHub began moving
ubuntu-latest to Ubuntu 26.04 on 2026-10-19. Moving any job to Ubuntu 26.04 (or a
newer Windows/macOS image) is a deliberate, reviewed change with its own CI proof,
not a side effect of a label. Actions are pinned by full commit SHA with an exact
`# vX.Y.Z` comment and must target a supported Node runtime (Node 24 since
2026-11-21). dtolnay/rust-toolchain is pinned to the commit of its exact-version
branch (currently 1.90.0) with no `toolchain:` input; a SHA pin ignores that input.

The owner amended the baseline on 2026-11-15 after the initial update wave exhausted
runner capacity. Dependabot checks Cargo and Actions monthly, groups minor/patch
version updates, limits each ecosystem to two open version-update PRs, and keeps
the seven-day version cooldown.
GitHub security updates bypass that cooldown and schedule. All direct third-party
actions use full commits with version comments. Checkout credentials are not
persisted. Top-level tokens are read-only; job privileges are listed below.

PRs run [zizmor](../.github/workflows/security.yml) 1.32.0 and cargo-deny 0.20.2.
[deny.toml](../deny.toml) checks the full cross-platform feature graph: RustSec
vulnerabilities and yanks refuse, unmaintained/unsound reports remain visible across
all dependencies as informational warnings pending maintainer assessment, licenses use the explicit current-graph allowlist, duplicate
versions warn, and non-crates.io/git dependency sources refuse. There are no ignored
advisories. The remaining getrandom/syn splits are transitive major versions, with
warning rather than unrelated API migration. Recheck changing upstream findings.


Dependabot-authored PRs keep Ubuntu fmt/Clippy/Rust and Python tests, cargo-deny,
zizmor, required lf-only and provider-managed CodeQL. They skip package installation,
client/Nexus qualification, release/reproducibility and glibc matrices at job entry,
before allocating matrix runners. Guards use the PR author, so maintainer activity
on the same bot PR does not accidentally enable heavy jobs. Manual dispatch/main
and version-tag runs retain full checks; CI also supports manual dispatch for the
full core OS matrix. Release-document branch-push duplicates are removed; its
main/tag/release/manual checks remain, and non-bot PRs keep the check.

All repository PR-entry workflows use workflow/event/PR concurrency groups and
cancel superseded PR runs. Non-PR runs are not cancelled by that policy; the
existing serialized no-overwrite release uploader remains unchanged. Reusable
build cores inherit caller cancellation instead of sharing a group that could
cancel parallel comparison builds. Default CodeQL setup is GitHub-managed and
remains enabled; its generated workflow concurrency is not set in this repository.

After merge, refresh existing Dependabot branches before starting fresh runs.
[Re-running an old run](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs)
uses its original SHA/ref and can execute the pre-amendment heavy workflow. To
qualify an approved update fully, dispatch the maintained qualification workflows
against the refreshed branch. No open bot PR is approved, merged or closed here;
major updates require explicit migration/MSRV/runtime review, not just a green bot
core check. See [Dependabot scheduling/cooldown semantics](https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference).

OpenSSF Scorecard runs on main pushes and weekly, publishes results and uploads
SARIF. Its badge is not a promised score; main activation was observed in run43770689989.
CodeQL default setup and organization security features remain provider-managed.
OpenSSF Best Practices registration is handled by the owner; no badge is fabricated.

## URL origin advisory assessment — 2026-11-22

[RUSTSEC-2026-0592](https://rustsec.org/advisories/RUSTSEC-2026-0592)
([upstream fix](https://github.com/servo/rust-url/pull/1186)) affects `url` through
2.5.8: calling `Url::origin` or `url::quirks::origin` on sufficiently nested
`blob:` URLs can overflow the stack and abort the process. Parsing a URL alone
is not the affected operation.

Published rust-mirror 0.6.1 locks `url` 2.5.7 through ureq 2.12.1, so cargo-deny
correctly refuses that dependency graph. Source inspection of rust-mirror's
`src/` at release commit `3c11d914bce9a06cb92ef7f39179e3a42f98cab0` and the registry
source of ureq 2.12.1 found no calls to either affected function. The local
`origin` helper in `src/crates/lockfile/parse.rs` formats scheme, host and port;
it does not call the `url` origin API. On that inspected call graph, published
0.6.1 is not affected in practice by this advisory. This assessment is specific
to these versions and functions, not a claim that all dependency code is safe.

Owner-authorized maintenance updates both `Cargo.lock` and `fuzz/Cargo.lock`
to `url` 2.5.9, with required companion `form_urlencoded` 1.2.3. No crate names,
manifest requirements, application source or version change. Cargo-deny remains
enforced with no advisory ignore or policy exception. Per the owner's decision,
no repository advisory or patch release is created for this finding; published
0.6.1 and its immutable lockfile/assets remain unchanged. Future origin-API use
requires a fresh exposure assessment.

## Pinned installs and SAST

The owner extended the baseline on 2026-11-17. Never use `[skip ci]` or `[ci skip]`
in commit or merge messages: these suppress CI and GitHub-managed CodeQL. Keep
CodeQL default setup enabled; this change does not replace it with a custom workflow.

Every direct action uses a full SHA and version comment. Cargo tool installs use
`--locked` and an exact `--version =X.Y.Z`, including source installs (also bound
to inspected source commits) and package proofs (bound to the validated manifest).
Pip installs must use `pip install --require-hashes -r FILE` with all transitives
and hashes in FILE; currently no workflow installs Python packages. Containers,
including legacy measurement images and the fuzz builder, use SHA-256 digests.
Never execute a downloaded installer before checking a committed expected SHA-256.
The fuzz builder contains its dated nightly and cargo-fuzz inside the pinned image;
it downloads no installer in this repository's Dockerfile. SHA-pinned actions can
still have their own transitive tool/image downloads: the pin binds action source,
not every external service or the mutable GitHub-hosted runner image.

GNU jobs use the runner's preinstalled Clang 18/GCC/binutils and record versions,
rather than installing floating packages. The musl compiler packages use exact
Ubuntu package versions; the historical Alma8 build experiment uses explicit RPM
NEVRAs. Distribution dependency resolution and hosted OS images are not hermetic
or a whole-OS lockfile. Refresh pins with review when repositories retire versions;
fail instead of silently falling back to latest.

[Parser fuzzing](FUZZING.md) covers external lock/catalog/index/manifest/event/
network/inventory input with a separate unpublished Cargo workspace and bounded,
offline adapters. ClusterFuzzLite runs 300 seconds per applicable PR and 1800 seconds
weekly, skips Dependabot, cancels superseded PR runs and produces crash artifacts
and SARIF (code-scanning upload only when permitted). Fuzzing is finite evidence,
not a guarantee of parser correctness; fixes and regressions remain mandatory.
Local Scorecard checks assess source patterns; main's public score also depends on
provider observations and prior CI history, so no new SAST score is promised here.

## Release privilege boundaries

| Job/path | Token permissions beyond contents read | Guard |
| --- | --- | --- |
| Native build, tests, SBOM generation, comparison | None | Frozen commit; no signing token or upload authority |
| Build / Checksums and attestations (inside reusable build-binaries.yml) | id-token write, attestations write | Exact v* tag push; tag record, source and workflow SHA equal; exact file set and SHA256SUMS of the build it ran; no candidate signing. The calling `build` job grants these two only for this nested job; core build jobs hold contents read |
| Release creation and upload (`github-release`) | contents write | Bundle equal to GitHub's stored attestations and SBOM bindings before upload; draft first; existing release must match tag/title/body/state; never replaces an existing asset |
| crates.io publish | id-token write | v* tag, main ancestry, crates-io environment and owner review; nothing compiles in this job (`cargo package --no-verify` and `cmp`, then `cargo publish --no-verify`); the token is minted last and only the publish step receives it |
| Scorecard | id-token write, security-events write | Main push or schedule only; no PR code |

Build execution is fixed to the invoking PR/branch/tag SHA, never an arbitrary
input ref in a main-scoped job. Dispatch a future historical release against its
exact immutable version tag; unrelated main revisions cannot build alternate refs.

Since phase 2 (2026-11-21), trusted-publishing.yml's `build` job calls the isolated
reusable [build-binaries.yml](../.github/workflows/build-binaries.yml), which runs
[the shared read-only core](../.github/workflows/build-binaries-core.yml) for the
crate and all binaries and, only on a v* tag push, signs that build's output in its
own Checksums and attestations job after re-checking the tag, commit, file set and
SHA256SUMS. The caller cannot hand the signer other bytes, so a build-binaries.yml
signature proves the qualified build produced them; the signing identity is the
reusable workflow, not the caller. Dry-run/repro
callers use the same core with no signing-capable job; core jobs explicitly downgrade
to contents read. The uploader has no OIDC permission. Reproducibility jobs never
attest or upload release assets.

This follows [GitHub's reusable-workflow SLSA Build L3 design](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/increase-security-rating).
It does not upgrade existing v0.5.1/v0.5.2 provenance. There is no SLSA3 badge until
an owner-approved future release actually produces and verifies the new provenance.
For that profile, verify with signer workflow
rustcommons/rust-mirror/.github/workflows/build-binaries.yml and require both
--source-digest and --signer-digest to equal the independently inspected immutable
release commit; refuse self-hosted runners. The automated upload/download verifiers
enforce these checks ([CLI policy reference](https://cli.github.com/manual/gh_attestation_verify)). Historical releases
still require their original release-binaries.yml signer. Same-repository ./ calls
bind the caller commit; inline zizmor notes explain why current actionlint cannot
yet parse the newer $/ spelling. No broad audit suppression is configured.

## SBOM and release assets

The next authorized release has five archives, rust-mirror-VERSION.cdx.json, and
one SHA256SUMS covering the five archives AND SBOM in sorted order. All seven files
receive provenance; every archive additionally receives a CycloneDX SBOM attestation.
From v0.6.0 an eighth asset, rust-mirror-VERSION.intoto.jsonl, attaches the signed
SLSA provenance Sigstore bundle(s) from the signer job so offline verifiers and
Scorecard Signed-Releases can see them. It must equal GitHub's stored attestation, cover
exactly the seven signed files and stay out of SHA256SUMS (circular otherwise; it is
self-authenticating). The signer keeps id-token/attestations write; the uploader
keeps contents write only. Never edit or backfill assets on v0.5.4 or earlier.
The generator is cargo-cyclonedx0.5.9, installed with --locked. It reads a clean
frozen source copy, keeps the lock byte-identical and verifies every registry
component checksum against it. SOURCE_DATE_EPOCH fixes time metadata; temporary
local package IDs are rewritten consistently to the exact source commit, preserving
the dependency graph; local file-download qualifiers are removed only from purls. Source commit and lock SHA-256 are recorded in the SBOM.

This is an all-target/all-feature Cargo dependency inventory, including build-time
dependencies. It is a superset for any individual target; it does not inventory OS
runtime libraries, SDKs, the Rust compiler or CI tools. An attestation binds this
scope to archive bytes, not a claim of complete binary composition or license review.

v0.5.1 retains four archives/one manifest; v0.5.2 retains five archives/one manifest.
Never attach an SBOM, second manifest or replacement asset to those immutable
releases under this task. A failed partial future upload needs an owner recovery
decision; no deletion/clobber repair is automated.

## Reproducibility measurements

[The measurement workflow](../.github/workflows/reproducible-builds.yml) builds each
of the five targets twice on independent fresh hosted runners without target
caches, using the same frozen source and pinned toolchain. It compares real binary
and archive SHA-256s and reports SBOM hashes. Its JSON/Markdown artifacts and PR
comment record the measured results; green measurement CI alone does not assert
that the bytes match.

Windows release builds scope /Brepro to the linker alongside static CRT to reduce
nondeterministic PE/PDB metadata; ordinary CI/development flags are unchanged.
Actual identity is still measured, not inferred from the flag.

Differences stay differences: the comparator identifies equal extracted contents
with different archive representation, and detects PE timestamp or Mach-O UUID/
signature-only changes for diagnosis. It never normalizes published bytes or treats
normalized matches as bit identity. Other differences are explicitly unresolved
and require review. Repeated-build success is bounded to those two environments,
not a universal reproducibility claim or proof on old native kernels.

<a id="optional-trusted-publishing"></a>

## Trusted Publishing only

The owner revoked the PC crates.io token on 2026-11-16. There is no owner-machine
or manual-token fallback: [trusted-publishing.yml](../.github/workflows/trusted-publishing.yml)
is the only authorized publish route. Do not create/restore a long-lived Cargo
token or upload crates from a workstation. Earlier manual publication records remain
historical; the legacy section anchor above preserves their existing deep links.

The workflow follows the Rust Commons standard pipeline (2026-11-21; see
[the release flow](RELEASING.md#standard-release-pipeline)). Its read-only `gate`
requires an annotated tag, main ancestry with green CI, a dated changelog entry
and notes, exact manifest/tag identity and one expected workspace crate; `build`
packages, audits and installs the crate. In `publish`, an already-published exact
source is verified (API/index/archive checksum and payload) and OIDC/publish are
skipped. This idempotent check preserves existing releases; it does not authorize
manual upload. Existing versions with mismatched content or dirty VCS refuse.

For a missing version, the crates-io environment requires the owner's approval and
permits only v* tags. After approval the job rechecks registry state, exchanges
GitHub OIDC for a short-lived token using pinned rust-lang/crates-io-auth-action,
publishes rust-mirror with --locked only if the repackaged crate equals the attested
one, and `verify` checks the official checksum/clean-tag payload. Authentication action cleanup revokes the token. No long-lived Cargo
secret, implicit fallback token or token in command arguments is introduced.
The one-crate workspace order is rust-mirror only; expanding it needs review.

The owner must register exactly this publisher in crates.io settings:

| Field | Value |
| --- | --- |
| Crate | rust-mirror |
| Repository owner | rustcommons |
| Repository name | rust-mirror |
| Workflow filename | trusted-publishing.yml |
| Environment | crates-io |

Owner-approved production publications are verified in the
[0.5.3 checkpoint](evals/2026-11-16-publication-0.5.3.md) and
[0.5.4 record](evals/2026-11-16-publication-0.5.4.md). The dated security-baseline
PR's no-publication observations remain historical. Do not create a test v* tag,
weaken protected tags or remove owner review to exercise this route. For each
separately authorized release, tag the reviewed merge and obtain owner environment
approval. Since phase 2 the pipeline builds and signs before that approval and then
creates the release with all assets itself; there is no release wait or recovery
dispatch. (Up to 0.6.0 binary automation waited ten minutes for a hand-created
release; 0.6.0 needed an exact-tag dispatch after that wait expired.)
The former manual publish-then-tag process is not an available fallback.

## Toolchain manifest signature assurance

The pending 0.7.0 feature on this branch verifies toolchain manifest signatures
before trusting their hashes, with primary fingerprint
`108F66205EAEB0AAA8DD5E1C85AB96E6FA1BE5FE`. This does not authenticate Rustup
bootstrap installers, crates.io metadata or release discovery. See
[SIGNATURES.md](SIGNATURES.md) for the trust boundary, signed/unsigned evidence,
`--allow-unsigned-manifest` and per-selection configuration, old-cache and online
repair behavior, public API changes and the temporary dependency merge gate.
Published 0.6.1 retains its earlier behavior.
