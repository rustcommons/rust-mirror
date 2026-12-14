# OpenPGP dependency inventory, 2026-12-14

Blocked branch dependency: `pgp`, default features disabled, exact upstream git
revision `4113869140cae807474ce8c1be5a0618c35aeaee` (PR #573 merge).
One approved new direct dependency; all other entries below are transitive.
The comparison is against main's root AND fuzz lockfiles at `539f0e2` and lists
every added **name/version pair**, including parallel versions of existing names.
Fuzz uses the same product dependency and no new fuzz-only dependency.

Rust 1.90 builds the product; pgp declares 1.89. Every declared MSRV in the new
resolved graph is <=1.90. No aws-lc or alternative TLS provider is introduced.
PGP's compression support does not enable HTTP response decoding in ureq.

`cargo deny --locked check advisories`: **advisories ok**. The resolved graph
contains rsa 0.10.0 and crypto-bigint 0.7.12; RUSTSEC-2023-0071 and
RUSTSEC-2026-0387 are gone. `cargo deny --locked check licenses sources`:
**licenses ok; sources FAILED**, solely the unapproved temporary git source.
The full check also rejects the absent registry version as a wildcard in bans.
No advisory/license/wildcard exceptions or source-policy relaxation were added.
Cargo registry packaging also refuses the git-only dependency without a registry
version. Full CI outcomes are recorded separately after the branch runs.

The manifest must change to an eligible **published** pgp before merge, followed
by full audit/MSRV/network/release qualification. Published pgp 0.22.1 remains
ineligible; do not normalize the temporary source to that registry version.

113 added package versions (112 transitive; pgp is direct). Licenses below are the SPDX declarations from Cargo metadata; cargo-deny validates their policy acceptance.

| Crate | Version | License | Declared MSRV |
| --- | --- | --- | --- |
| aead | 0.6.1 | MIT OR Apache-2.0 | 1.85 |
| aes | 0.9.4 | MIT OR Apache-2.0 | 1.89 |
| aes-gcm | 0.11.1 | Apache-2.0 OR MIT | 1.85 |
| aes-kw | 0.3.1 | MIT OR Apache-2.0 | 1.85 |
| argon2 | 0.6.0 | MIT OR Apache-2.0 | 1.85 |
| base16ct | 1.0.0 | Apache-2.0 OR MIT | 1.85 |
| base64 | 0.22.1 | MIT OR Apache-2.0 | 1.48.0 |
| base64ct | 1.8.3 | Apache-2.0 OR MIT | 1.85 |
| bitfields | 3.2.4 | MIT | 1.83.0 |
| bitfields-impl | 3.2.4 | MIT | 1.83.0 |
| blake2 | 0.11.0 | MIT OR Apache-2.0 | 1.85 |
| block-padding | 0.4.2 | MIT OR Apache-2.0 | 1.85 |
| blowfish | 0.10.0 | MIT OR Apache-2.0 | 1.85 |
| buffer-redux | 2.0.0 | MIT OR Apache-2.0 | 1.71 |
| byteorder | 1.5.1 | Unlicense OR MIT | 1.60 |
| camellia | 0.2.1 | MIT OR Apache-2.0 | 1.85 |
| cast5 | 0.12.0 | MIT OR Apache-2.0 | 1.85 |
| cfb-mode | 0.9.1 | MIT OR Apache-2.0 | 1.85 |
| cipher | 0.5.2 | MIT OR Apache-2.0 | 1.85 |
| cmac | 0.8.0 | MIT OR Apache-2.0 | 1.85 |
| cmov | 0.5.4 | Apache-2.0 OR MIT | 1.85 |
| convert_case | 0.10.0 | MIT | not declared |
| cpubits | 0.1.1 | MIT OR Apache-2.0 | 1.85 |
| crc | 3.4.0 | MIT OR Apache-2.0 | 1.83 |
| crc-catalog | 2.5.0 | MIT OR Apache-2.0 | not declared |
| crypto-bigint | 0.7.12 | Apache-2.0 OR MIT | 1.87 |
| crypto-primes | 0.7.2 | Apache-2.0 OR MIT | 1.85 |
| ctr | 0.10.1 | MIT OR Apache-2.0 | 1.85 |
| ctutils | 0.4.9 | Apache-2.0 OR MIT | 1.87 |
| curve25519-dalek | 5.1.0 | BSD-3-Clause | 1.85.0 |
| curve25519-dalek-derive | 0.1.1 | MIT/Apache-2.0 | not declared |
| darling | 0.20.11 | MIT | 1.56 |
| darling_core | 0.20.11 | MIT | 1.56 |
| darling_macro | 0.20.11 | MIT | 1.56 |
| dbl | 0.5.0 | MIT OR Apache-2.0 | 1.85 |
| der | 0.8.3 | Apache-2.0 OR MIT | 1.85 |
| derive_builder | 0.20.2 | MIT OR Apache-2.0 | not declared |
| derive_builder_core | 0.20.2 | MIT OR Apache-2.0 | not declared |
| derive_builder_macro | 0.20.2 | MIT OR Apache-2.0 | not declared |
| derive_more | 2.1.1 | MIT | 1.81.0 |
| derive_more-impl | 2.1.1 | MIT | 1.81.0 |
| des | 0.9.0 | MIT OR Apache-2.0 | 1.85 |
| dsa | 0.7.0 | Apache-2.0 OR MIT | 1.85 |
| eax | 0.6.1 | Apache-2.0 OR MIT | 1.85 |
| ecdsa | 0.17.1 | Apache-2.0 OR MIT | 1.87 |
| ed25519 | 3.0.0 | Apache-2.0 OR MIT | 1.85 |
| ed25519-dalek | 3.0.0 | BSD-3-Clause | 1.85 |
| ed448 | 0.5.0 | Apache-2.0 OR MIT | 1.85 |
| ed448-goldilocks | 0.14.0-pre.15 | Apache-2.0 OR MIT | 1.85 |
| elliptic-curve | 0.14.3 | Apache-2.0 OR MIT | 1.87 |
| ff | 0.14.0 | MIT/Apache-2.0 | 1.85 |
| fiat-crypto | 0.3.0 | MIT OR Apache-2.0 OR BSD-1-Clause | 1.83.0 |
| flate2 | 1.1.11 | MIT OR Apache-2.0 | 1.67.0 |
| fnv | 1.0.7 | Apache-2.0 / MIT | not declared |
| getset | 0.1.8 | MIT | not declared |
| ghash | 0.6.0 | Apache-2.0 OR MIT | 1.85 |
| group | 0.14.0 | MIT/Apache-2.0 | 1.85 |
| hash2curve | 0.14.0 | Apache-2.0 OR MIT | 1.85 |
| heck | 0.5.0 | MIT OR Apache-2.0 | 1.56 |
| hkdf | 0.13.0 | MIT OR Apache-2.0 | 1.85 |
| hmac | 0.13.0 | MIT OR Apache-2.0 | 1.85 |
| idea | 0.6.0 | MIT OR Apache-2.0 | 1.85 |
| ident_case | 1.0.1 | MIT/Apache-2.0 | not declared |
| inout | 0.2.6 | MIT OR Apache-2.0 | 1.85 |
| k256 | 0.14.0 | Apache-2.0 OR MIT | 1.85 |
| keccak | 0.2.3 | Apache-2.0 OR MIT | 1.89 |
| md-5 | 0.11.0 | MIT OR Apache-2.0 | 1.85 |
| nom | 8.0.0 | MIT | 1.65.0 |
| num_enum | 0.7.6 | BSD-3-Clause OR MIT OR Apache-2.0 | 1.70.0 |
| num_enum_derive | 0.7.6 | BSD-3-Clause OR MIT OR Apache-2.0 | 1.70.0 |
| ocb3 | 0.2.0 | Apache-2.0 OR MIT | 1.85 |
| p256 | 0.14.0 | Apache-2.0 OR MIT | 1.85 |
| p384 | 0.14.0 | Apache-2.0 OR MIT | 1.85 |
| p521 | 0.14.1 | Apache-2.0 OR MIT | 1.87 |
| password-hash | 0.6.1 | MIT OR Apache-2.0 | 1.85 |
| pgp | 0.22.1 | MIT OR Apache-2.0 | 1.88 |
| phc | 0.6.1 | Apache-2.0 OR MIT | 1.85 |
| pkcs8 | 0.11.0 | Apache-2.0 OR MIT | 1.85 |
| polyval | 0.7.3 | Apache-2.0 OR MIT | 1.85 |
| primefield | 0.14.0 | Apache-2.0 OR MIT | 1.85 |
| primeorder | 0.14.0 | Apache-2.0 OR MIT | 1.85 |
| rand | 0.10.5 | MIT OR Apache-2.0 | 1.85 |
| rand_core | 0.10.1 | MIT OR Apache-2.0 | 1.85 |
| replace_with | 0.1.8 | MIT OR Apache-2.0 | not declared |
| rfc6979 | 0.6.0 | Apache-2.0 OR MIT | 1.85 |
| ripemd | 0.2.0 | MIT OR Apache-2.0 | 1.85 |
| rsa | 0.10.0 | MIT OR Apache-2.0 | 1.87 |
| rustc_version | 0.4.1 | MIT OR Apache-2.0 | 1.32 |
| rustversion | 1.0.23 | MIT OR Apache-2.0 | 1.31 |
| sec1 | 0.8.1 | Apache-2.0 OR MIT | 1.85 |
| serdect | 0.4.3 | Apache-2.0 OR MIT | 1.85 |
| sha1 | 0.11.0 | MIT OR Apache-2.0 | 1.85 |
| sha1-checked | 0.11.0-rc.0 | MIT OR Apache-2.0 | 1.85 |
| sha3 | 0.12.0 | MIT OR Apache-2.0 | 1.85 |
| shake | 0.1.0 | MIT OR Apache-2.0 | 1.85 |
| signature | 3.0.0 | Apache-2.0 OR MIT | 1.85 |
| smallvec | 1.16.6 | MIT OR Apache-2.0 | not declared |
| snafu | 0.9.2 | MIT OR Apache-2.0 | 1.65 |
| snafu-derive | 0.9.2 | MIT OR Apache-2.0 | 1.65 |
| spki | 0.8.1 | Apache-2.0 OR MIT | 1.85 |
| sponge-cursor | 0.1.0 | MIT OR Apache-2.0 | 1.85 |
| strsim | 0.11.1 | MIT | 1.56 |
| strum | 0.28.0 | MIT | 1.71 |
| strum_macros | 0.28.0 | MIT | 1.71 |
| twofish | 0.8.0 | MIT OR Apache-2.0 | 1.85 |
| unicode-segmentation | 1.14.0 | MIT OR Apache-2.0 | 1.85.0 |
| unicode-xid | 0.2.6 | MIT OR Apache-2.0 | 1.17 |
| universal-hash | 0.6.1 | MIT OR Apache-2.0 | 1.85 |
| wnaf | 0.14.1 | Apache-2.0 OR MIT | 1.85 |
| x25519-dalek | 3.0.0 | BSD-3-Clause | 1.85 |
| x448 | 0.14.0-pre.12 | Apache-2.0 OR MIT | 1.85 |
| zeroize_derive | 1.5.0 | Apache-2.0 OR MIT | 1.85 |
| zlib-rs | 0.6.9 | Zlib | 1.75 |

Machine-readable source/license inventory: [JSON](2026-12-14-openpgp-dependencies.json).

The optional full license audit of the fuzz workspace also exposes two pre-existing
conditions: its private package declares no license, and approved fuzz-only
libfuzzer-sys 0.4.13 carries `(MIT OR Apache-2.0) AND NCSA`, outside the product's
allowlist. Neither is introduced by this feature or enters the shipped graph;
no exception was added. The fuzz advisory check passes. The product license
check passes for every newly added transitive package.
