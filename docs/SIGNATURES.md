# Rust manifest signatures

This feature is on the blocked `feat/openpgp-manifests` branch, intended for a
separately authorized 0.7.0 release. It is not part of published 0.6.1.

Every Rust toolchain channel manifest is authenticated before its component hashes
are trusted. Verification uses rPGP in process, without GnuPG, a keyserver, shell
commands or network access during verification. The matching `.asc` is fetched
from the same fixed `https://static.rust-lang.org/` origin as the manifest.
Original manifest and signature bytes are retained beside one another in output.
Component archives are bound by the authenticated manifest's SHA-256 entries;
archive `.asc` files are not separately fetched or verified. Rustup bootstrap
installers, crates.io index entries and release-discovery metadata are outside
this OpenPGP guarantee. Their existing TLS/checksum protections still apply.

## Pinned trust anchor

The compiled-in [certificate](../src/signatures/rust-release-key.asc) has primary
fingerprint `108F66205EAEB0AAA8DD5E1C85AB96E6FA1BE5FE`. On 2026-12-14 we checked
identical 5,326-byte armor at three independently hosted official source locations:

- [Rust distribution key](https://static.rust-lang.org/rust-key.gpg.ascii).
- [Rustup's pinned embedded copy](https://raw.githubusercontent.com/rust-lang/rustup/bb60b1e89cc01a682dd16f2854329030938d3fe3/src/rust-key.pgp.ascii).
- [Archived Rust website copy](https://raw.githubusercontent.com/rust-lang/prev.rust-lang.org/3c8d24f62264c5dd1bd8cb4acc29c2fa2bbc678e/rust-key.gpg.ascii).

All copies have SHA-256
`e54b09a439647e006b4831eec9785cbaaf3e07ab371c3a6ee6a68e1bdb9fbc6b`.
The parser computes the primary fingerprint; it does not trust an armor header.
A refreshed certificate can add bindings, extend expiry or add subkeys only under
this same primary identity. A different primary key requires a new release.
There is no arbitrary key override in the CLI or configuration.

Verification requires one binary detached signature and an authenticated creation
time. Primary self-certifications and signing-subkey bindings must be valid at
that time. Signing capability, subkey cross-certification, key/subkey creation,
expiry and revocation are checked. A key that expired after signing can still
verify historical data; a key expired or revoked at signing time cannot. This is
not a real-time revocation or freshness service: the compiled certificate bounds
knowledge of revocations. It does not prevent replay of a legitimately signed old
manifest. Original dated metadata remains the historical cohort's proof.

## Explicit historical opt-out

Strict verification is the default. Missing, empty, malformed, tampered or
wrong-signer signatures are hard refusals, with typed error kind `signature` in
library and protocol-1 events results. Authentication failures never fall back to
unsigned mode. Transport, TLS and authentication failures fetching a sidecar also
never mean unsigned. Only an absent sidecar (HTTP 404) may be explicitly allowed.

For an old unsigned channel, set `allow_unsigned_manifest = true` in its
`[[selections]]` table, or pass `--allow-unsigned-manifest` to `list`, `plan`,
`sync` or legacy `fetch-toolchain`. The flag applies to the command's selections.
The policy and per-manifest `verification` evidence appear in previews, saved
plans and inventories. Evidence records `verified` or `allowed_unsigned`, the
policy, primary and actual signer fingerprints, and authenticated creation time
(Unix seconds). Unsigned evidence has no signer or creation time. No dummy `.asc`
is produced. A present invalid signature is refused even with the opt-out.

`fetch`, `assemble` and `publish` cannot take a policy override: they honor the
recorded selection/inventory policy. Start a newly reviewed plan to change it.
Fetch and sync preserve the frozen unsigned outcome rather than silently
upgrading the same plan from today's metadata.

## Old caches and mirrors

Pre-feature plans and inventories have no verification evidence. They are never
trusted merely because a saved checksum or a claimed verification result matches.
They are reconstructed and authenticated against original bytes.

Online fetch/resume can re-fetch a missing cached `.asc` from its original official
manifest path; online CLI assembly can repair missing sidecars into private
storage for the new generation. It does not rewrite previous inputs. Claimed old
signature hashes and lengths must still match. Present invalid sidecars are never
replaced. Missing moving/numeric alias signatures are recovered only from the
matching authenticated dated manifest, never from today's moving channel.

Completed fetch/sync outputs are reverified without rewriting their original
inventories. If an already-completed output lacks sidecars, use online assembly
to produce a repaired generation instead of modifying its original proof.

Offline `load_plan`/`assemble` and publication cannot repair missing signatures.
They refuse unless the explicit unsigned policy is already recorded. A new
verified generation must be assembled online before publication of an old mirror
without sidecars. The native Rust publisher re-verifies local manifest bytes before remote
writes. Legacy stdlib Python HTTP proof helpers do not implement OpenPGP; use the
Rust publisher for authenticated publication. Evidence is diagnostic, not permission to skip cryptographic verification.

## Upgrade and dependency gate

The pending 0.7.0 API adds policy/evidence fields to public `Options`, `Selection`,
`Plan`, `Catalog`, `Snapshot`, `SelectionSnapshot`, collection `ToolchainRecord`
and sync `SelectionStatus`. Downstream struct literals must initialize the new
fields; exhaustive `ErrorKind` matches must handle `Signature`. New authentication
result/evidence types are non-exhaustive. Old schema-1/2/3 data can be read with
the migration above; new evidence fields are not readable by older strict readers.
No patch compatibility is claimed. Derived evidence is excluded from resume plan
identity; the opt-out and original metadata hashes remain identity inputs.

The temporary exact git dependency is **not mergeable or publishable**. The
advisories/license checks must pass without exceptions. The unchanged ban policy
also treats the absent registry version as a wildcard; this is not exempted. Cargo's registry packaging
also refuses a git-only dependency without a registry version, so package-dependent
dry-run jobs cannot pass until a published compatible rPGP exists. Do not give the
git dependency the vulnerable registry version merely to make packaging proceed.
See the [dependency inventory](evals/2026-12-14-openpgp-dependencies.md). Replacing
the temporary source with an eligible published release and repeating full
qualification are required before review for merge; no version bump is in this PR.
