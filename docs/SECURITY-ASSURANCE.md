# Manifest authentication assurance

The pending 0.7.0 branch implements independent authentication of original Rust
channel manifests using the compiled official primary key. See
[SIGNATURES.md](SIGNATURES.md) for the precise pinned-key policy and migration,
[REQUIREMENTS.md](REQUIREMENTS.md) for traceability and
[SECURITY-BASELINE.md](SECURITY-BASELINE.md) for the repository's wider controls.

This closes the earlier independent OpenPGP-validation gap **for toolchain
manifests on this branch only**. Component checksums are taken from authenticated
manifests; component `.asc` signatures are not checked separately. TLS remains
necessary. Rustup bootstrap hashes, crate index metadata, release discovery,
current revocation discovery and protection against replaying an old legitimate
manifest remain outside this guarantee. Older publication/proof records keep their
original evidence bounds; published 0.6.1 does not gain this behavior retroactively.

Evidence includes unchanged signed Rust 1.10.0 and 1.40.0 manifests; typed refusal
before parsing a forged manifest; genuine primary/subkey expiry and revocation;
a refreshed same-primary certificate; explicit unsigned recordings; offline
refusal and online repair of a missing old sidecar without rewriting original
input. The bounded OpenPGP fuzz target covers certificate/signature parsing.
Tests cannot establish universal OpenPGP interoperability or an upstream audit.

This draft is blocked on a published dependency with an advisory-clean graph.
The [complete dependency inventory](evals/2026-12-14-openpgp-dependencies.md)
records all new packages/licenses and the temporary source/packaging refusals.
Do not treat an advisory-clean git checkout as a mergeable registry release.
