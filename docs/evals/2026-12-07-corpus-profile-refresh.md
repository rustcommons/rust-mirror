# Non-yanked corpus profile refresh — 2026-12-07

The [failed weekly 47874982454](https://github.com/rustcommons/rust-mirror/actions/runs/47874982454)
refused the maintained top-crates profile `pin-project-lite =0.2.18` after an
upstream yank. Both the native resolver and Cargo refused that exact pin. Its
failed report is incident evidence only; none of its proposals is copied here.
The classifier's refusal-agreement behavior is a separate PR, not part of this
reviewed data update.

## Profile decision

[crates.io's version record](https://crates.io/api/v1/crates/pin-project-lite/0.2.19)
confirms 0.2.19 is not yanked and was published 2026-12-02. It is the nearest
non-yanked patch to 0.2.18; 0.2.17 is also yanked. Change just that root's exact
version to 0.2.19, keeping its features and default-feature choice. The profile's
`source.profile_overrides` entry records the former/new pin, check date and reason.
This is not a new download-ranking snapshot: all 100 root names and their ordering
stay unchanged, with all other explicit root versions and feature choices intact.

## Newly collected evidence

[Full recording dispatch 47893369536](https://github.com/rustcommons/rust-mirror/actions/runs/47893369536)
at `c2732acf8bb8322c9f440202e3c25d75a79ba030` independently collected all 21 cases
with real Cargo: 219 profiles, full and filtered index conformance, independent
native-root checks, all three native guards and zero archive requests. It used
`--record --oracle` on an isolated evidence branch. Its recording-only workflow
change does not enter this PR's history or diff. Product source and dependencies
are unchanged from main `3a982a7`.

Before collection, the allowance row was associated with the explicitly approved
new profile while retaining its zero-native-only allowance. The recording run
replaced Cargo version selections with actual full/filtered results. It did not
invent an allowance from native output or weaken over-selection checks. Cargo and
native both select only `pin-project-lite@0.2.19` for the replacement root. Every
other existing allowance is preserved.

Copy only the successful recording run's changed native expectations/Cargo
observations (top-crates, reqwest-declared and tokio-full) and its combined sparse
index bundle. Top-crates now has a 196-version union. Each changed expected file
names the source commit and recording run. Other expected files remain unchanged.
The frozen 2026-11-13 fixture, sparse bundle and expected document are byte-identical;
the recording run reproduced all 100 frozen roots and their 186-version union.

This is bootstrap evidence, not an ordinary final-baseline classification. A
separate fast PR run and full dispatch **without `--record`** must qualify the
final data head; their exact IDs and results belong in the PR's verification
record. No auto-merge, version bump, product or dependency change is included.
The bot-owned weekly issue remains open until a later clean scheduled run closes it.
