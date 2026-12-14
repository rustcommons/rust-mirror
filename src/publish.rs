//! Verified, no-overwrite publication to a fresh Nexus Raw/static HTTP prefix.
//!
//! Pass a completed mirror root and explicit [Options] to [publish]. The library
//! takes credentials explicitly; only the CLI reads credential environment variables.
//! It verifies local closure and remote absence before writing and checks GET
//! hashes afterward. This never provisions Nexus, activates routing or installs tools.
use crate::{Result, SnapshotFile, ARTIFACT_LIMIT};
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::File,
    io::Read,
    path::{Path, PathBuf},
    time::Duration,
};

/// Credentials are explicit, never read implicitly by the library or included in Debug output.
/// Explicit connection and authentication settings for [`publish`].
///
/// The library never reads CLI credential environment variables. This type has no
/// `Debug` implementation so credentials are not accidentally formatted.
pub struct Options {
    /// Fresh HTTPS prefix for complete mirror paths; no userinfo, query, fragment or redirects.
    pub base_url: String,
    /// Optional PEM CA bundle for this connection only; defaults to the publisher TLS root store.
    pub ca_file: Option<PathBuf>,
    /// Optional `(username, password)` for HTTPS Basic authentication; both must be nonempty.
    pub credentials: Option<(String, String)>,
    /// Test-only literal IPv4/IPv6 loopback. Credentials still require HTTPS.
    pub allow_loopback_http: bool,
}
#[derive(Serialize)]
/// Successful remote verification summary.
///
/// Returned only after all uploads/GET hashes succeed; it does not mean a Nexus
/// group was activated, a client installed tools or multiple requests switched atomically.
pub struct Report {
    /// Number of uploaded/verified files, including the inventory marker.
    pub files: usize,
    /// Total bytes read back and verified through GET requests.
    pub remote_bytes_verified: u64,
    /// SHA-256 of the exact uploaded `snapshot.toml` bytes.
    pub inventory_sha256: String,
    /// Source inventory schema, not a report-schema version.
    pub schema: u32,
}
fn read(path: &Path, limit: u64) -> Result<Vec<u8>> {
    if !std::fs::metadata(path)?.is_file() {
        return Err("publication input must be a regular file".into());
    }
    let f = File::open(path)?;
    if !f.metadata()?.is_file() {
        return Err("publication input must be a regular file".into());
    }
    let mut bytes = Vec::new();
    f.take(limit + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 > limit {
        return Err(crate::Error::new(
            crate::ErrorKind::Budget,
            "publication metadata exceeds byte budget",
        )
        .into());
    }
    Ok(bytes)
}
fn files(root: &Path, destination: &str) -> Result<(u32, Vec<SnapshotFile>, String)> {
    let directory = std::fs::symlink_metadata(root)?;
    let inventory = std::fs::symlink_metadata(root.join("snapshot.toml"))?;
    if !directory.is_dir()
        || directory.file_type().is_symlink()
        || !inventory.is_file()
        || inventory.file_type().is_symlink()
    {
        return Err("publication needs a real mirror directory and inventory".into());
    }
    let raw = read(&root.join("snapshot.toml"), 64 * 1024 * 1024)?;
    let doc: toml::Value = toml::from_str(std::str::from_utf8(&raw)?)?;
    let schema = doc
        .get("schema")
        .and_then(toml::Value::as_integer)
        .ok_or("missing snapshot schema")?;
    if !matches!(schema, 4 | 5) && raw.len() > 1024 * 1024 {
        return Err(crate::Error::new(
            crate::ErrorKind::Budget,
            "toolchain publication metadata exceeds byte budget",
        )
        .into());
    }
    let mut files = if matches!(schema, 4 | 5) {
        let inventory = crate::crates::mirror::Inventory::load(root)?;
        let configured = inventory
            .plan
            .catalog
            .crate_output
            .base_url
            .trim_end_matches('/');
        if configured != destination {
            return Err(crate::Error::new(crate::ErrorKind::Invalid, format!("crate generation base URL {configured} differs from publication destination {destination}; create a new generation with the intended URL")).into());
        }
        inventory.files
    } else if schema == 1 {
        let s: crate::Snapshot = toml::from_str(std::str::from_utf8(&raw)?)?;
        crate::version(&s.release)?;
        crate::version(&s.rustup_version)?;
        if s.profile != "minimal"
            || s.host != "x86_64-unknown-linux-gnu"
            || s.files.is_empty()
            || s.files.len() > 24
        {
            return Err("unsupported legacy inventory".into());
        }
        let mut names = BTreeSet::from([PathBuf::from("snapshot.toml")]);
        let mut map = BTreeMap::new();
        for f in &s.files {
            crate::safe_path(&f.path)?;
            crate::valid_hash(&f.sha256)?;
            if f.path == "snapshot.toml"
                || f.bytes > ARTIFACT_LIMIT
                || map.insert(f.path.clone(), f.sha256.clone()).is_some()
            {
                return Err("invalid legacy inventory entry".into());
            }
            names.insert(PathBuf::from(&f.path));
        }
        crate::resume::validate_tree(root, &names)?;
        for f in &s.files {
            if crate::resume::hash_file(&root.join(&f.path), f.bytes)?
                != (f.bytes, f.sha256.clone())
            {
                return Err("legacy inventory file changed".into());
            }
        }
        let manifest = format!("dist/channel-rust-{}.toml", s.release);
        let data = read(&root.join(&manifest), crate::METADATA_LIMIT)?;
        if crate::checksum(&read(&root.join(format!("{manifest}.sha256")), 4096)?)?
            != crate::sha256(&data)
        {
            return Err("legacy manifest checksum mismatch".into());
        }
        let signature_path = root.join(format!("{manifest}.asc"));
        let signature = if signature_path.try_exists()? {
            let signature = read(&signature_path, 64 * 1024)?;
            if signature.is_empty() {
                return Err(crate::signatures::invalid(
                    "empty stored manifest signature",
                ));
            }
            signature
        } else {
            Vec::new()
        };
        let evidence = crate::signatures::verify(&data, &signature, s.allow_unsigned_manifest)?;
        if s.verification
            .as_ref()
            .is_some_and(|claimed| claimed != &evidence)
        {
            return Err(crate::signatures::invalid(
                "stored manifest verification claim differs from original bytes",
            ));
        }
        let options = crate::Options {
            release: s.release.clone(),
            host: s.host.clone(),
            rustup_version: s.rustup_version.clone(),
            output: PathBuf::new(),
            allow_unsigned_manifest: s.allow_unsigned_manifest,
        };
        let mut expected = crate::plan(&data, &options)?
            .into_iter()
            .collect::<BTreeMap<_, _>>();
        let bootstrap = format!("rustup/archive/{}/{}/rustup-init", s.rustup_version, s.host);
        let bootstrap_hash =
            crate::checksum(&read(&root.join(format!("{bootstrap}.sha256")), 4096)?)?;
        expected.insert(bootstrap.clone(), bootstrap_hash);
        let mut required = expected.keys().cloned().collect::<BTreeSet<_>>();
        required.extend([
            format!("{bootstrap}.sha256"),
            manifest.clone(),
            format!("{manifest}.sha256"),
        ]);
        if !signature.is_empty() {
            required.insert(format!("{manifest}.asc"));
        }
        if required != map.keys().cloned().collect()
            || expected.iter().any(|(p, h)| map.get(p) != Some(h))
        {
            return Err("legacy inventory omits or changes required content".into());
        }
        s.files
    } else if schema == 2 || schema == 3 {
        crate::selection::collection::publication_files(root)?
    } else {
        return Err("unsupported publication inventory schema".into());
    };
    files.sort_by_key(|f| {
        (
            f.path.contains("/channel-rust-") || f.path == "rustup/release-stable.toml",
            f.path.ends_with(".sha256"),
            f.path.clone(),
        )
    });
    let hash = crate::sha256(&raw);
    files.push(SnapshotFile {
        path: "snapshot.toml".into(),
        sha256: hash.clone(),
        bytes: raw.len() as u64,
    });
    Ok((schema as u32, files, hash))
}
fn base_url(options: &Options) -> Result<String> {
    let base = options.base_url.trim_end_matches('/');
    let (scheme, rest) = base
        .split_once("://")
        .ok_or("publication needs an absolute URL")?;
    let (authority, path) = rest.split_once('/').unwrap_or((rest, ""));
    if authority.is_empty()
        || !authority
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"-.[]:".contains(&c))
        || path.split('/').any(|p| p == "." || p == "..")
        || !path
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"-._/".contains(&c))
    {
        return Err(
            "unsafe publication URL (no credentials, query, fragment or encoded paths)".into(),
        );
    }
    let local = authority == "127.0.0.1"
        || authority == "[::1]"
        || authority.parse::<std::net::SocketAddr>().is_ok_and(|a| {
            a.ip() == std::net::IpAddr::V4(std::net::Ipv4Addr::LOCALHOST)
                || a.ip() == std::net::IpAddr::V6(std::net::Ipv6Addr::LOCALHOST)
        });
    if scheme != "https" && !(scheme == "http" && options.allow_loopback_http && local) {
        return Err("HTTPS required; literal loopback HTTP needs explicit test opt-in".into());
    }
    if scheme != "https" && (options.credentials.is_some() || options.ca_file.is_some()) {
        return Err("credentials and CA configuration require HTTPS".into());
    }
    Ok(base.into())
}
fn authorization(user: &str, password: &str) -> Result<String> {
    if user.is_empty() || password.is_empty() || user.contains(':') {
        return Err(
            crate::Error::new(crate::ErrorKind::Auth, "invalid publication credentials").into(),
        );
    }
    const ALPHABET: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let input = format!("{user}:{password}");
    let mut out = String::from("Basic ");
    for chunk in input.as_bytes().chunks(3) {
        let n = ((chunk[0] as u32) << 16)
            | ((chunk.get(1).copied().unwrap_or(0) as u32) << 8)
            | (chunk.get(2).copied().unwrap_or(0) as u32);
        for i in 0..4 {
            out.push(if i > chunk.len() {
                '='
            } else {
                ALPHABET[((n >> (18 - i * 6)) & 63) as usize] as char
            });
        }
    }
    Ok(out)
}
struct Client {
    agent: ureq::Agent,
    base: String,
    authorization: Option<String>,
}
impl Client {
    fn request(
        &self,
        method: &str,
        name: &str,
        body: Option<&Path>,
        len: u64,
    ) -> Result<ureq::http::Response<ureq::Body>> {
        let mut request = ureq::http::Request::builder()
            .method(method)
            .uri(format!("{}/{name}", self.base));
        if let Some(auth) = &self.authorization {
            request = request.header("Authorization", auth);
        }
        if method == "GET" {
            request = request.header("Accept-Encoding", "identity");
        }
        let result = if let Some(path) = body {
            let mut upload = Upload {
                file: File::open(path)?,
                path: name.into(),
                count: 0,
            };
            self.agent.run(
                self.agent
                    .configure_request(
                        request
                            .header("Content-Length", len.to_string())
                            .header("Content-Type", "application/octet-stream")
                            .header("If-None-Match", "*")
                            .body(ureq::SendBody::from_reader(&mut upload))?,
                    )
                    .http_status_as_error(false)
                    .build(),
            )
        } else {
            self.agent.run(
                self.agent
                    .configure_request(request.body(())?)
                    .http_status_as_error(false)
                    .build(),
            )
        };
        crate::events::check()?;
        match result {
            Ok(r) => Ok(r),
            Err(error) => Err(crate::Error::new(
                crate::error_kind(&error),
                "publication transport failed (check endpoint, TLS trust and network)",
            )
            .into()),
        }
    }
}
/// Validate all local content and every destination's absence before the first PUT.
/// Send the inventory marker last, verify every remote byte, and never retry writes
/// or activate a server/group. Requires an exclusive publisher and no-redeploy server.
///
/// The root must be a completed schema-1/2/3/4 mirror, not private working state.
/// The returned [Report] counts the inventory marker too.
///
/// # Errors
/// Refuses invalid local content, URL/CA/credentials, any pre-existing remote path,
/// TLS/auth/HTTP failures or GET size/hash mismatches. Errors after writes may leave
/// partial remote data: investigate and use fresh storage. No remote rollback,
/// retry, resume or force mode is provided.
pub fn publish(root: &Path, options: &Options) -> Result<Report> {
    crate::events::stage("publish preflight")?;
    let client = client(options)?;
    publish_client(root, &client)
}
fn publish_client(root: &Path, client: &Client) -> Result<Report> {
    let (schema, files, inventory_sha256) = files(root, &client.base)?;
    absent(client, &files)?;
    crate::events::stage("upload and verify publication")?;
    let mut total = 0u64;
    for f in &files {
        crate::events::check()?;
        let path = root.join(&f.path);
        if crate::resume::hash_file(&path, f.bytes)? != (f.bytes, f.sha256.clone()) {
            return Err("snapshot changed before upload".into());
        }
        crate::events::artifact(&f.path, "upload", 0, Some(f.bytes))?;
        let response = client.request("PUT", &f.path, Some(&path), f.bytes)?;
        if ![200, 201, 204].contains(&response.status().as_u16()) {
            return Err(status_error(response.status().as_u16(), "upload failed").into());
        }
        crate::events::complete(&f.path, "upload", Some(f.bytes), false)?;
        crate::events::artifact(&f.path, "verify", 0, Some(f.bytes))?;
        let response = client.request("GET", &f.path, None, 0)?;
        if response.status().as_u16() != 200 {
            return Err(
                status_error(response.status().as_u16(), "remote verification GET failed").into(),
            );
        }
        if response.headers().contains_key("Content-Encoding") {
            return Err(crate::Error::new(
                crate::ErrorKind::Integrity,
                "publication verification GET has Content-Encoding; incomplete publication must not be activated",
            ).into());
        }
        let mut reader = response.into_body().into_reader().take(f.bytes + 1);
        let mut hasher = Sha256::new();
        let mut n = 0u64;
        let mut buffer = [0u8; 64 * 1024];
        loop {
            crate::events::check()?;
            let bytes = reader.read(&mut buffer)?;
            if bytes == 0 {
                break;
            }
            n += bytes as u64;
            hasher.update(&buffer[..bytes]);
            crate::events::bytes(&f.path, n)?;
        }
        if n != f.bytes || hex::encode(hasher.finalize()) != f.sha256 {
            return Err(crate::Error::new(
                crate::ErrorKind::Integrity,
                "remote bytes differ; incomplete publication must not be activated",
            )
            .into());
        }
        crate::events::complete(&f.path, "verify", Some(n), true)?;
        total = total
            .checked_add(n)
            .ok_or("publication byte count overflow")?;
    }
    Ok(Report {
        files: files.len(),
        remote_bytes_verified: total,
        inventory_sha256,
        schema,
    })
}

struct Upload {
    file: File,
    path: String,
    count: u64,
}
impl Read for Upload {
    fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
        crate::events::check().map_err(std::io::Error::other)?;
        let cap = buf.len().min(64 * 1024);
        let n = self.file.read(&mut buf[..cap])?;
        self.count += n as u64;
        crate::events::bytes(&self.path, self.count).map_err(std::io::Error::other)?;
        Ok(n)
    }
}
fn client(options: &Options) -> Result<Client> {
    client_with_timeouts(options, Duration::from_secs(180))
}
fn client_with_timeouts(options: &Options, idle: Duration) -> Result<Client> {
    let base = base_url(options)?;
    let network = crate::NetworkOptions {
        read_timeout: idle,
        ..crate::NetworkOptions::default()
    };
    let target: ureq::http::Uri = base.parse()?;
    let agent = crate::network::agent_with_base_ca(
        &network,
        target.host().ok_or("missing publication host")?,
        crate::network::uri_port(&target)?.unwrap_or(if target.scheme_str() == Some("https") {
            443
        } else {
            80
        }),
        options.ca_file.as_deref(),
    )?;
    let authorization = options
        .credentials
        .as_ref()
        .map(|(u, p)| authorization(u, p))
        .transpose()?;
    Ok(Client {
        agent,
        base,
        authorization,
    })
}
fn status_error(status: u16, message: &str) -> crate::Error {
    let kind = match status {
        401 | 403 => crate::ErrorKind::Auth,
        409 | 412 => crate::ErrorKind::RemoteExists,
        _ => crate::ErrorKind::Network,
    };
    crate::Error::new(kind, format!("{message} (HTTP {status})"))
}
fn absent(client: &Client, files: &[SnapshotFile]) -> Result<()> {
    for f in files {
        crate::events::artifact(&f.path, "head", 0, None)?;
        match client.request("HEAD", &f.path, None, 0)?.status().as_u16() {
            404 => crate::events::complete(&f.path, "head", None, false)?,
            200..=299 => {
                return Err(crate::Error::new(
                    crate::ErrorKind::RemoteExists,
                    "destination is not absent; no files were uploaded",
                )
                .into())
            }
            status => {
                return Err(status_error(
                    status,
                    "destination preflight refused; no files were uploaded",
                )
                .into())
            }
        }
    }
    crate::events::check()?;
    Ok(())
}
/// Read-only local closure and remote-absence evidence; not a reservation or PUT permission.
#[derive(Serialize)]
pub struct Preflight {
    /// Inventory schema checked locally.
    pub schema: u32,
    /// Number of locally validated paths including the inventory marker.
    pub files: usize,
    /// Logical byte lengths of those files.
    pub local_bytes: u64,
    /// Frozen inventory SHA-256.
    pub inventory_sha256: String,
    /// Every destination returned HEAD 404; this does not authorize later overwrites.
    pub absent_paths: Vec<String>,
}
/// Verify local closure, TLS/auth responses and absence of every destination without PUT/DELETE.
/// Publish repeats this check; no concurrent-writer reservation is established.
/// # Errors
/// Refuses invalid inputs, unsafe URL/CA/credentials, existing destinations or transport failures.
pub fn preflight(root: &Path, options: &Options) -> Result<Preflight> {
    crate::events::stage("publish preflight")?;
    let client = client(options)?;
    preflight_client(root, &client)
}
fn preflight_client(root: &Path, client: &Client) -> Result<Preflight> {
    let (schema, files, inventory_sha256) = files(root, &client.base)?;
    absent(client, &files)?;
    Ok(Preflight {
        schema,
        files: files.len(),
        local_bytes: files.iter().try_fold(0u64, |n, f| {
            n.checked_add(f.bytes).ok_or("publication size overflow")
        })?,
        inventory_sha256,
        absent_paths: files.into_iter().map(|f| f.path).collect(),
    })
}
/// Controlled read-only preflight with progress, independent heartbeats and cancellation.
/// # Errors
/// Returns typed preflight/cancellation errors; no remote writes occur.
pub fn preflight_with_control(
    root: &Path,
    options: &Options,
    control: &crate::events::Control,
) -> Result<Preflight> {
    control.run("publish preflight", || preflight(root, options))
}
/// Controlled publication; cancellation may leave partial remote data, never a rollback.
/// # Errors
/// Returns typed publication/cancellation errors. Retain local inputs and inspect partial remote data.
pub fn publish_with_control(
    root: &Path,
    options: &Options,
    control: &crate::events::Control,
) -> Result<Report> {
    control.run("publish", || publish(root, options))
}

fn configured_client(
    options: &Options,
    network: &crate::network::NetworkOptions,
) -> Result<Client> {
    let mut client = client(options)?;
    let target: ureq::http::Uri = client.base.parse()?;
    client.agent = crate::network::agent_with_base_ca(
        network,
        target.host().ok_or("missing publication host")?,
        crate::network::uri_port(&target)?.unwrap_or(if target.scheme_str() == Some("https") {
            443
        } else {
            80
        }),
        options.ca_file.as_deref(),
    )?;
    Ok(client)
}
/// Explicit publisher network settings; never inherited from upstream config.
/// Performs only validated local reads and remote absence checks, no writes.
pub fn preflight_with_network(
    root: &Path,
    options: &Options,
    network: &crate::NetworkOptions,
    control: &crate::events::Control,
) -> Result<Preflight> {
    control.run("publish preflight", || {
        preflight_client(root, &configured_client(options, network)?)
    })
}
/// Explicit publisher network settings and cancellation; remote partial effects remain possible.
pub fn publish_with_network(
    root: &Path,
    options: &Options,
    network: &crate::NetworkOptions,
    control: &crate::events::Control,
) -> Result<Report> {
    control.run("publish", || {
        publish_client(root, &configured_client(options, network)?)
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    // A scaled local upload/readback: progress lasts several idle windows.
    // No 180-second wall-clock wait is needed to exercise the production builder.
    #[test]
    fn publishing_progress_outlives_idle_window_on_both_client_paths() {
        use std::{
            io::{BufRead, Write},
            net::TcpListener,
            thread,
        };
        for explicit in [false, true] {
            let listener = TcpListener::bind("127.0.0.1:0").unwrap();
            let options = Options {
                base_url: format!("http://{}/mirror", listener.local_addr().unwrap()),
                ca_file: None,
                credentials: None,
                allow_loopback_http: true,
            };
            let server = thread::spawn(move || {
                let (mut stream, _) = listener.accept().unwrap();
                stream
                    .set_read_timeout(Some(Duration::from_secs(3)))
                    .unwrap();
                let mut reader = std::io::BufReader::new(stream.try_clone().unwrap());
                loop {
                    let mut line = String::new();
                    if reader.read_line(&mut line).unwrap_or(0) == 0 {
                        return false;
                    }
                    if line == "\r\n" {
                        break;
                    }
                }
                let mut body = vec![0; 8 * 4096];
                if reader.read_exact(&mut body).is_err() {
                    return false;
                }
                assert!(body.iter().all(|b| *b == 42));
                if write!(
                    stream,
                    "HTTP/1.1 200 OK\r\nContent-Length: 4096\r\nConnection: close\r\n\r\n"
                )
                .is_err()
                {
                    return false;
                }
                for _ in 0..8 {
                    thread::sleep(Duration::from_millis(80));
                    if stream.write_all(&[42; 512]).is_err() {
                        return false;
                    }
                }
                true
            });
            struct Slow {
                chunks: usize,
            }
            impl Read for Slow {
                fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
                    if self.chunks == 0 {
                        return Ok(0);
                    }
                    thread::sleep(Duration::from_millis(80));
                    let n = buf.len().min(4096);
                    buf[..n].fill(42);
                    self.chunks -= 1;
                    Ok(n)
                }
            }
            let idle = Duration::from_millis(300);
            let client = if explicit {
                configured_client(
                    &options,
                    &crate::NetworkOptions {
                        read_timeout: idle,
                        connect_timeout: Duration::from_secs(2),
                        ..Default::default()
                    },
                )
                .unwrap()
            } else {
                client_with_timeouts(&options, idle).unwrap()
            };
            let result = client
                .agent
                .put(&format!("{}/file", client.base))
                .header("Content-Length", "32768")
                .send(ureq::SendBody::from_reader(&mut Slow { chunks: 8 }))
                .map(|response| {
                    let mut body = Vec::new();
                    response
                        .into_body()
                        .into_reader()
                        .read_to_end(&mut body)
                        .unwrap();
                    assert_eq!(body, vec![42; 4096]);
                });
            let stored = server.join().unwrap();
            assert!(result.is_ok(), "explicit={explicit}: {result:?}");
            assert!(stored);
        }
    }

    #[test]
    fn basic_auth_known_vectors() {
        assert_eq!(
            authorization("Aladdin", "open sesame").unwrap(),
            "Basic QWxhZGRpbjpvcGVuIHNlc2FtZQ=="
        );
        assert_eq!(authorization("u", "p").unwrap(), "Basic dTpw");
        assert_eq!(authorization("u", "pa").unwrap(), "Basic dTpwYQ==");
    }
    #[test]
    fn endpoints_refuse_credentials_and_nonliteral_http() {
        for base in [
            "http://localhost/x",
            "http://127.0.0.1.example/x",
            "https://u:p@example.test/x",
            "https://example.test/../x",
            "https://example.test/x?token=secret",
        ] {
            assert!(base_url(&Options {
                base_url: base.into(),
                ca_file: None,
                credentials: None,
                allow_loopback_http: true
            })
            .is_err());
        }
    }
}
