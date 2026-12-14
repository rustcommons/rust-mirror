mod common;
use common::{hash, Fixture, HOST, ORIGIN};
use rust_mirror::{
    selection::{self, Config, Selection},
    signatures::VerificationResult,
    ErrorKind,
};
use std::{fs, sync::Mutex};
const MANIFEST: &[u8] = include_bytes!("fixtures/openpgp/channel-rust-1.40.0.toml");
const SIGNATURE: &[u8] = include_bytes!("fixtures/openpgp/channel-rust-1.40.0.toml.asc");
fn config(allow: bool) -> Config {
    Config {
        schema: 1,
        retention: None,
        network: None,
        rustup_version: "1.28.2".into(),
        max_download_bytes: 10 * 1024 * 1024 * 1024,
        selections: vec![Selection {
            name: "signed".into(),
            toolchain: "1.40.0".into(),
            hosts: vec![HOST.into()],
            profile: "minimal".into(),
            components: vec![],
            targets: vec![],
            allow_unsigned_manifest: allow,
        }],
    }
}
fn source() -> Fixture {
    let mut f = Fixture::new();
    let path = format!("{ORIGIN}dist/channel-rust-1.40.0.toml");
    f.files.insert(path.clone(), MANIFEST.into());
    f.files
        .insert(format!("{path}.sha256"), hash(MANIFEST).into_bytes());
    f.files.insert(format!("{path}.asc"), SIGNATURE.into());
    f
}
#[test]
fn signed_plan_records_evidence_and_preserves_original_bytes() {
    let t = tempfile::tempdir().unwrap();
    let plan = selection::resolve(&config(false), "signed", &source()).unwrap();
    assert_eq!(
        plan.plan.verification.as_ref().unwrap().result,
        VerificationResult::Verified
    );
    let root = t.path().join("plan");
    plan.save(&root).unwrap();
    assert_eq!(fs::read(root.join("manifest.toml")).unwrap(), MANIFEST);
    assert_eq!(fs::read(root.join("manifest.asc")).unwrap(), SIGNATURE);
    assert_eq!(selection::load_plan(&root).unwrap().plan, plan.plan);
}
#[test]
fn missing_signature_refuses_before_parsing_or_trusting_forged_hashes_and_opt_out_is_recorded() {
    let mut f = source();
    let path = format!("{ORIGIN}dist/channel-rust-1.40.0.toml.asc");
    f.files.remove(&path);
    let error = selection::resolve(&config(false), "signed", &f)
        .err()
        .unwrap();
    assert_eq!(
        rust_mirror::error_kind(error.as_ref()),
        ErrorKind::Signature
    );
    let unsigned = selection::resolve(&config(true), "signed", &f).unwrap();
    let t = tempfile::tempdir().unwrap();
    let root = t.path().join("unsigned");
    unsigned.save(&root).unwrap();
    assert!(!root.join("manifest.asc").exists());
    assert!(unsigned.plan.selection.allow_unsigned_manifest);
    assert_eq!(
        unsigned.plan.verification.as_ref().unwrap().result,
        VerificationResult::AllowedUnsigned
    );
    assert_eq!(selection::load_plan(&root).unwrap().plan, unsigned.plan);
    for invalid in [Vec::new(), b"malformed".to_vec()] {
        f.files.insert(path.clone(), invalid);
        assert_eq!(
            rust_mirror::error_kind(
                selection::resolve(&config(true), "signed", &f)
                    .err()
                    .unwrap()
                    .as_ref()
            ),
            ErrorKind::Signature
        );
    }
    f.files.insert(path, SIGNATURE.into());
    f.files.insert(
        format!("{ORIGIN}dist/channel-rust-1.40.0.toml"),
        b"not TOML".to_vec(),
    );
    f.files.insert(
        format!("{ORIGIN}dist/channel-rust-1.40.0.toml.sha256"),
        hash(b"not TOML").into_bytes(),
    );
    assert_eq!(
        rust_mirror::error_kind(
            selection::resolve(&config(true), "signed", &f)
                .err()
                .unwrap()
                .as_ref()
        ),
        ErrorKind::Signature
    );
}
struct Recorded {
    f: Fixture,
    urls: Mutex<Vec<String>>,
}
impl rust_mirror::Source for Recorded {
    fn fetch(
        &self,
        url: &str,
        out: &mut dyn std::io::Write,
        limit: u64,
    ) -> rust_mirror::Result<()> {
        self.urls.lock().unwrap().push(url.into());
        rust_mirror::Source::fetch(&self.f, url, out, limit)
    }
}
#[test]
fn old_cache_requires_online_signature_repair_without_mutating_original_or_refreshing_metadata() {
    let t = tempfile::tempdir().unwrap();
    let root = t.path().join("old");
    let mut plan = selection::resolve(&config(false), "signed", &source()).unwrap();
    plan.plan.verification = None;
    plan.save(&root).unwrap();
    fs::remove_file(root.join("manifest.asc")).unwrap();
    let original = fs::read(root.join("plan.toml")).unwrap();
    assert_eq!(
        rust_mirror::error_kind(selection::load_plan(&root).err().unwrap().as_ref()),
        ErrorKind::Signature
    );
    let f = Recorded {
        f: source(),
        urls: Mutex::new(vec![]),
    };
    let repaired = selection::load_plan_with_source(&root, &f).unwrap();
    assert_eq!(
        repaired.plan.verification.unwrap().result,
        VerificationResult::Verified
    );
    assert_eq!(
        *f.urls.lock().unwrap(),
        vec![format!("{ORIGIN}dist/channel-rust-1.40.0.toml.asc")]
    );
    assert_eq!(fs::read(root.join("plan.toml")).unwrap(), original);
    assert!(!root.join("manifest.asc").exists());
    // A present broken sidecar is never replaced with an online good one.
    fs::write(root.join("manifest.asc"), b"bad armor").unwrap();
    f.urls.lock().unwrap().clear();
    assert!(selection::load_plan_with_source(&root, &f).is_err());
    assert!(f.urls.lock().unwrap().is_empty());
}

#[test]
fn assembly_and_publication_require_the_recorded_unsigned_policy() {
    let t = tempfile::tempdir().unwrap();
    let mut cfg = config(true);
    cfg.selections[0].toolchain = "1.90.0".into();
    let fixture = Fixture::new();
    let created =
        selection::sync::run(&cfg, None, &t.path().join("sync"), false, &fixture).unwrap();
    let source_inventory = fs::read(created.mirror.join("snapshot.toml")).unwrap();
    let assembled = selection::collection::assemble(
        std::slice::from_ref(&created.mirror),
        None,
        &t.path().join("assembled"),
        cfg.max_download_bytes,
    )
    .unwrap();
    let inventory_path = assembled.join("snapshot.toml");
    let original = fs::read(&inventory_path).unwrap();
    let mut inventory: selection::collection::CollectionSnapshot =
        toml::from_str(std::str::from_utf8(&original).unwrap()).unwrap();
    assert!(inventory
        .toolchains
        .iter()
        .all(|r| r.verification.as_ref().unwrap().result == VerificationResult::AllowedUnsigned));
    // Simulate a pre-feature mirror without an explicit historical opt-out.
    for r in &mut inventory.toolchains {
        r.verification = None;
        r.selection.allow_unsigned_manifest = false;
    }
    fs::write(&inventory_path, toml::to_string_pretty(&inventory).unwrap()).unwrap();
    let refused = selection::collection::assemble(
        std::slice::from_ref(&assembled),
        None,
        &t.path().join("refused"),
        cfg.max_download_bytes,
    )
    .unwrap_err();
    assert_eq!(
        rust_mirror::error_kind(refused.as_ref()),
        ErrorKind::Signature
    );
    let publish = rust_mirror::publish::Options {
        base_url: "http://127.0.0.1:1/fresh".into(),
        ca_file: None,
        credentials: None,
        allow_loopback_http: true,
    };
    // A local signature refusal occurs before any remote connection/write.
    let refused = rust_mirror::publish::preflight(&assembled, &publish)
        .err()
        .unwrap();
    assert_eq!(
        rust_mirror::error_kind(refused.as_ref()),
        ErrorKind::Signature
    );
    assert_eq!(
        fs::read(created.mirror.join("snapshot.toml")).unwrap(),
        source_inventory
    );
}

#[test]
fn old_completed_inventories_are_reverified_without_rewriting_original_proofs() {
    let t = tempfile::tempdir().unwrap();
    let mut cfg = config(true);
    cfg.selections[0].toolchain = "1.90.0".into();
    let f = Fixture::new();
    let root = t.path().join("plan");
    selection::resolve(&cfg, "signed", &f)
        .unwrap()
        .save(&root)
        .unwrap();
    let output = t.path().join("fetch");
    let mirror = selection::fetch(&root, &output, &f).unwrap();
    let path = mirror.join("snapshot.toml");
    let mut inventory: selection::SelectionSnapshot =
        toml::from_str(&fs::read_to_string(&path).unwrap()).unwrap();
    inventory.verification = None;
    fs::write(&path, toml::to_string_pretty(&inventory).unwrap()).unwrap();
    let original = fs::read(&path).unwrap();
    selection::fetch_resuming(&root, &output, &f).unwrap();
    assert_eq!(fs::read(&path).unwrap(), original);

    let output = t.path().join("sync");
    let synced = selection::sync::run(&cfg, None, &output, false, &f).unwrap();
    let path = synced.mirror.join("snapshot.toml");
    let mut inventory: selection::collection::CollectionSnapshot =
        toml::from_str(&fs::read_to_string(&path).unwrap()).unwrap();
    for r in &mut inventory.toolchains {
        r.verification = None;
    }
    fs::write(&path, toml::to_string_pretty(&inventory).unwrap()).unwrap();
    let original = fs::read(&path).unwrap();
    assert_eq!(
        selection::sync::run(&cfg, None, &output, true, &f)
            .unwrap()
            .report
            .status,
        "validated"
    );
    assert_eq!(fs::read(&path).unwrap(), original);
}

#[test]
fn resume_reauthenticates_a_missing_old_cache_signature_before_archive_requests() {
    let t = tempfile::tempdir().unwrap();
    let root = t.path().join("old");
    let mut plan = selection::resolve(&config(false), "signed", &source()).unwrap();
    plan.plan.verification = None;
    plan.save(&root).unwrap();
    fs::remove_file(root.join("manifest.asc")).unwrap();
    // The fixture intentionally has no real 1.40 archives. Both attempts must
    // reach that payload boundary after authentication, without refreshing hashes.
    let source = Recorded {
        f: source(),
        urls: Mutex::new(vec![]),
    };
    let output = t.path().join("fetch");
    for resume in [false, true] {
        source.urls.lock().unwrap().clear();
        let error = if resume {
            selection::fetch_resuming(&root, &output, &source)
        } else {
            selection::fetch(&root, &output, &source)
        }
        .unwrap_err();
        assert_eq!(
            rust_mirror::error_kind(error.as_ref()),
            ErrorKind::Network,
            "{error}"
        );
        let urls = source.urls.lock().unwrap();
        assert_eq!(
            urls[0],
            format!("{ORIGIN}dist/channel-rust-1.40.0.toml.asc")
        );
        assert!(
            urls.iter()
                .skip(1)
                .all(|url| url.ends_with(".tar.gz") || url.ends_with(".tar.xz")),
            "{urls:?}"
        );
    }
    assert!(!root.join("manifest.asc").exists());
}

#[test]
fn online_assembly_repairs_old_sidecars_before_enforcing_the_signed_archive_closure() {
    let t = tempfile::tempdir().unwrap();
    let input = t.path().join("old");
    fs::create_dir(&input).unwrap();
    let plan = selection::resolve(&config(false), "signed", &source())
        .unwrap()
        .plan;
    let mut files = Vec::new();
    let mut add = |path: String, data: &[u8]| {
        let target = input.join(&path);
        fs::create_dir_all(target.parent().unwrap()).unwrap();
        fs::write(target, data).unwrap();
        files.push(rust_mirror::SnapshotFile {
            path,
            sha256: hash(data),
            bytes: data.len() as u64,
        });
    };
    for path in [
        &plan.metadata_source,
        &format!("dist/{}/channel-rust-1.40.0.toml", plan.date),
    ] {
        add(path.to_string(), MANIFEST);
        add(format!("{path}.sha256"), hash(MANIFEST).as_bytes());
    }
    let mut fixture = source();
    fixture.files.insert(
        format!("{ORIGIN}dist/{}/channel-rust-1.40.0.toml.asc", plan.date),
        SIGNATURE.to_vec(),
    );
    let bootstrap = format!("rustup/archive/1.28.2/{HOST}/rustup-init.sha256");
    add(
        bootstrap.clone(),
        &fixture.files[&format!("{ORIGIN}{bootstrap}")],
    );
    // Deliberately incomplete archive closure: no large historical archives are
    // checked in or downloaded. Authentication must succeed BEFORE this refusal.
    let inventory = selection::SelectionSnapshot {
        schema: 2,
        verification: None,
        release: plan.resolved_release,
        date: plan.date,
        pinned_toolchain: plan.pinned_toolchain,
        rustup_version: plan.rustup_version,
        selection: plan.selection,
        files,
    };
    let raw = toml::to_string_pretty(&inventory).unwrap();
    fs::write(input.join("snapshot.toml"), &raw).unwrap();
    let roots = vec![input.clone()];
    let offline =
        selection::collection::assemble(&roots, None, &t.path().join("offline"), 10_000_000)
            .unwrap_err();
    assert_eq!(
        rust_mirror::error_kind(offline.as_ref()),
        ErrorKind::Signature
    );
    let source = Recorded {
        f: fixture,
        urls: Mutex::new(vec![]),
    };
    let online = selection::collection::assemble_with_source(
        &roots,
        None,
        &t.path().join("online"),
        10_000_000,
        &source,
    )
    .unwrap_err();
    assert_eq!(
        rust_mirror::error_kind(online.as_ref()),
        ErrorKind::Integrity,
        "{online}"
    );
    assert!(online
        .to_string()
        .contains("source omits a selected artifact"));
    assert_eq!(
        *source.urls.lock().unwrap(),
        vec![format!(
            "{ORIGIN}dist/{}/channel-rust-1.40.0.toml.asc",
            inventory.date
        )]
    );
    assert_eq!(
        fs::read_to_string(input.join("snapshot.toml")).unwrap(),
        raw
    );
    assert!(!input
        .join(format!(
            "dist/{}/channel-rust-1.40.0.toml.asc",
            inventory.date
        ))
        .exists());
}

#[test]
fn moving_channel_resume_fetches_the_frozen_dated_signature_never_todays_alias() {
    let t = tempfile::tempdir().unwrap();
    let mut cfg = config(false);
    cfg.selections[0].toolchain = "stable".into();
    let mut f = source();
    for (suffix, bytes) in [
        ("", MANIFEST.to_vec()),
        (".sha256", hash(MANIFEST).into_bytes()),
        (".asc", SIGNATURE.to_vec()),
    ] {
        f.files.insert(
            format!("{ORIGIN}dist/channel-rust-stable.toml{suffix}"),
            bytes,
        );
    }
    let mut plan = selection::resolve(&cfg, "signed", &f).unwrap();
    plan.plan.verification = None;
    let root = t.path().join("plan");
    plan.save(&root).unwrap();
    fs::remove_file(root.join("manifest.asc")).unwrap();
    let dated = format!(
        "{ORIGIN}dist/{}/channel-rust-stable.toml.asc",
        plan.plan.date
    );
    f.files.insert(dated.clone(), SIGNATURE.to_vec());
    // Today's alias no longer authenticates this historical manifest.
    f.files.insert(
        format!("{ORIGIN}dist/channel-rust-stable.toml.asc"),
        b"changed today".to_vec(),
    );
    let source = Recorded {
        f,
        urls: Mutex::new(vec![]),
    };
    let loaded = selection::load_plan_with_source(&root, &source).unwrap();
    assert_eq!(
        loaded.plan.verification.unwrap().result,
        VerificationResult::Verified
    );
    assert_eq!(*source.urls.lock().unwrap(), vec![dated]);
}
