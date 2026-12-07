"""Bounded live CDN sampling, separate from the metadata-only corpus oracle."""
import hashlib
import json
from pathlib import Path
import re
import ssl
import time
import urllib.error
import urllib.request

from corpus_transport import IndexCache, MetadataFixture, NoRedirect, shard

SAMPLE_ROOTS = 8
MIN_ROOTS = 5
TRANSFER_BUDGET = 32 * 1024 * 1024
FILE_BUDGET = 8 * 1024 * 1024
MAX_HEADS = 24
RETRY_PAUSE_SECONDS = 0.25


def enabled(fast, event, ci):
    return not fast and ci == "true" and event in ("schedule", "workflow_dispatch")


def candidates(top, week):
    """Rotate only complete singleton closures; never trim dependencies from a plan."""
    native = top.get("native", {})
    sources = [native] if native.get("status") == "ok" else [p["native"] for p in top.get("refusal_roots", [])]
    result = {}
    for source in sources:
        if source.get("status") != "ok":
            continue
        for root in source["roots"]:
            profile = root["profile"]
            identity = profile["name"] + "@" + profile["version"]
            if root["resolved_versions"] != [identity]:
                continue
            shard(profile["name"])
            if not re.fullmatch(r"[0-9A-Za-z.+-]{1,128}", profile["version"]):
                raise ValueError("unsafe sampled version")
            row = source["selected_rows"][identity]
            if row["name"] != profile["name"] or row["vers"] != profile["version"] or row.get("yanked", False):
                raise ValueError("sample identity disagrees with live selection")
            result[identity] = dict(profile=profile, index_row=row,
                                    index_line_sha256=source["index_line_sha256"][identity])
    return sorted(result.values(), key=lambda c: hashlib.sha256(
        (week + ":" + c["profile"]["name"] + "@" + c["profile"]["version"]).encode()).hexdigest())


def archive_url(profile):
    return f"https://static.crates.io/crates/{profile['name']}/{profile['name']}-{profile['version']}.crate"


def head_once(profile, user_agent):
    url = archive_url(profile)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": user_agent, "Accept-Encoding": "identity"})
    try:
        with opener.open(request, timeout=60) as response:
            lengths = response.headers.get_all("Content-Length", [])
            length = int(lengths[0]) if lengths and all(v == lengths[0] and v.isascii() and v.isdecimal() for v in lengths) else None
            return dict(url=url, status=response.status, bytes=length)
    except urllib.error.HTTPError as error:
        try:
            return dict(url=url, status=error.code, bytes=None, retry_after=error.headers.get("Retry-After"))
        finally:
            error.close()


def head(profile, user_agent):
    for attempt in (1, 2):
        try:
            result = head_once(profile, user_agent)
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
            if attempt == 2 or isinstance(getattr(error, "reason", error), ssl.SSLError):
                raise
        else:
            if attempt == 2 or not 500 <= result["status"] <= 599 or result.get("retry_after"):
                return dict(result, attempts=attempt)
        time.sleep(RETRY_PAUSE_SECONDS)


def transient_fetch(error):
    if error.get("kind") != "network":
        return False
    context = (error.get("report") or {})
    if context.get("wait_seconds"):
        return False  # Respect upstream backoff rather than retrying early.
    status = context.get("status")
    return (isinstance(status, int) and 500 <= status <= 599
            or status is None and context.get("retry_kind") in (None, "unavailable"))


def failure_verdict(before, error, evidence):
    """A 404/410 must be independently confirmed for this exact CDN object."""
    if error.get("kind") != "network" or (error.get("report") or {}).get("status") not in (404, 410):
        return "regression"
    if evidence.get("cdn", {}).get("status") not in (404, 410):
        return "regression"
    if evidence.get("index_status") in (404, 410):
        return "upstream"
    if evidence.get("index_status") != 200:
        return "regression"
    after = evidence.get("index_row")
    if after is None:
        return "upstream"
    fields = ("name", "vers", "cksum", "deps", "features", "features2", "links", "v")
    return "upstream" if after.get("yanked") is True and all(before.get(k) == after.get(k) for k in fields) else "regression"


def failure_evidence(candidate, work, user_agent):
    profile = candidate["profile"]
    evidence = dict(cdn=head(profile, user_agent))
    fresh = IndexCache(work / "fresh-index", user_agent)
    try:
        data = fresh.get(shard(profile["name"]))
        matches = [json.loads(line) for line in data.splitlines() if json.loads(line).get("vers") == profile["version"]]
        if len(matches) > 1:
            raise ValueError("ambiguous fresh index version")
        evidence.update(index_status=200, index_sha256=hashlib.sha256(data).hexdigest(),
                        index_row=matches[0] if matches else None)
    except urllib.error.HTTPError as error:
        evidence["index_status"] = error.code
    return evidence


def verify_archive(mirror, candidate):
    files = list(Path(mirror).rglob("*.crate"))
    if len(files) != 1 or files[0].is_symlink() or files[0].stat().st_size > FILE_BUDGET:
        raise ValueError("sample must contain exactly one bounded regular archive")
    profile = candidate["profile"]
    expected_path = f"cargo/crates/{profile['name']}/{profile['name']}-{profile['version']}.crate"
    if files[0].relative_to(mirror).as_posix() != expected_path:
        raise ValueError("sample archive path disagrees with selected version")
    data = files[0].read_bytes()
    checksum = hashlib.sha256(data).hexdigest()
    if checksum != candidate["index_row"]["cksum"]:
        raise ValueError("sample archive checksum disagrees with live index")
    return len(data), checksum


def zero_transfer(workspace, plan_id):
    """Only a matching zero-byte receipt and empty payload files permit continuation."""
    try:
        private = workspace / ".download"
        state = json.loads((private / "state.json").read_text())
        return (state.get("plan_id") == state.get("approved_id") == plan_id
                and state.get("phase") == "fetching"
                and type(state.get("transferred_bytes")) is int and state["transferred_bytes"] == 0
                and all(type(n) is int and n == 0 for n in state.get("offsets", {}).values())
                and all(not p.is_symlink() and p.is_file() and p.stat().st_size == 0
                        for p in (private / "files").rglob("*")))
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def run_sample(binary, top, cache, work, week, user_agent, invoke, catalog):
    started = time.monotonic()
    report = dict(week=week, classification="clean", budget_bytes=TRANSFER_BUDGET,
                  per_file_budget_bytes=FILE_BUDGET, target_roots=SAMPLE_ROOTS,
                  verified_bytes=0, verified_archives=0, samples=[], skipped=[], heads=0)
    work.mkdir(parents=True)
    try:
        pool = candidates(top, week)
        report["eligible_roots"] = len(pool)
        with MetadataFixture(cache).serve() as fixture:
            fixture.override = dict(cache.files)  # Exact live observations, no new metadata fallback.
            for index, candidate in enumerate(pool[:MAX_HEADS]):
                if report["verified_archives"] == SAMPLE_ROOTS:
                    break
                profile = candidate["profile"]
                item = dict(candidate, url=archive_url(profile), verified_bytes=0, classification="regression")
                directory = work / str(index)
                directory.mkdir()
                begun = time.monotonic()
                fetching = False
                try:
                    report["heads"] += 1
                    estimate = head(profile, user_agent)
                    item["head"] = estimate
                    if estimate["status"] != 200:
                        error = dict(kind="network", report=dict(status=estimate["status"]))
                    else:
                        remaining = TRANSFER_BUDGET - report["verified_bytes"]
                        if estimate["bytes"] is None or not 0 < estimate["bytes"] <= min(FILE_BUDGET, remaining):
                            report["skipped"].append(dict(profile=profile, head=estimate, reason="unknown size or byte budget"))
                            continue
                        config, plan_file = directory / "catalog.toml", directory / "plan.json"
                        policy = (f"max-versions=1\nmax-file-bytes={min(FILE_BUDGET, remaining)}\n"
                                  f"max-transfer-bytes={remaining}\nmax-final-bytes={TRANSFER_BUDGET * 2}\n")
                        config.write_text(catalog([profile]).replace("[crate-policy]\n", "[crate-policy]\n" + policy))
                        result, elapsed = invoke(binary, ["plan", "--config", config, "--output", plan_file], directory, "plan", fixture.network)
                        item["plan_seconds"] = elapsed
                        if not result["ok"]:
                            raise ValueError("native sample plan refused the frozen live selection")
                        plan = json.loads(plan_file.read_text())
                        rows = plan["versions"]
                        if (len(rows) != 1 or rows[0]["name"] != profile["name"] or rows[0]["version"] != profile["version"]
                                or rows[0]["cksum"] != candidate["index_row"]["cksum"]
                                or hashlib.sha256(rows[0]["index_line"].encode()).hexdigest() != candidate["index_line_sha256"]):
                            raise ValueError("sample plan changed the selected version or its live index bytes")
                        item["plan_id"] = plan["plan_id"]
                        fetching = True
                        item["transfer_bytes_upper_bound"] = remaining
                        fetch_args = ["fetch", "--plan", plan_file, "--output", directory / "run", "--approve-plan", plan["plan_id"]]
                        result, elapsed = invoke(binary, fetch_args, directory, "fetch", archive_fetch=True)
                        item.update(fetch_seconds=elapsed, fetch_attempts=1)
                        if (not result["ok"] and transient_fetch(result["error"])
                                and zero_transfer(directory / "run", plan["plan_id"])):
                            item["first_fetch_error"] = result["error"]
                            time.sleep(RETRY_PAUSE_SECONDS)
                            result, elapsed = invoke(binary, fetch_args + ["--resume"], directory, "fetch-retry", archive_fetch=True)
                            item["fetch_seconds"] += elapsed
                            item["fetch_attempts"] = 2
                        if result["ok"]:
                            verified, checksum = verify_archive(directory / "run/mirror", candidate)
                            receipt = result["report"]
                            if (receipt["files_completed"] != 1 or receipt["files_total"] != 1 or receipt["reused_bytes"] != 0
                                    or receipt["transferred_bytes"] != verified or verified > remaining):
                                raise ValueError("native fetch receipt disagrees with independently verified bytes")
                            item.update(classification="clean", verified_bytes=verified, sha256=checksum, transfer_bytes_upper_bound=verified)
                            report["verified_bytes"] += verified
                            report["verified_archives"] += 1
                            error = None
                        else:
                            error = result["error"]
                    if error:
                        item["error"] = error
                        # Never turn integrity, TLS, budget or generic network failures into upstream changes.
                        retried_failure = (item.get("fetch_attempts", 1) > 1 if fetching else item["head"].get("attempts", 1) > 1)
                        if not retried_failure and error.get("kind") == "network" and (error.get("report") or {}).get("status") in (404, 410):
                            item["evidence"] = failure_evidence(candidate, directory, user_agent)
                            item["classification"] = failure_verdict(candidate["index_row"], error, item["evidence"])
                            if item["classification"] == "upstream":
                                if fetching:
                                    if not zero_transfer(directory / "run", plan["plan_id"]):
                                        raise ValueError("cannot continue after an unavailable archive with uncertain transferred bytes")
                                    item["transfer_bytes_upper_bound"] = 0
                                item["note"] = "yanked upstream" if (item["evidence"].get("index_row") or {}).get("yanked") else "removed upstream"
                except Exception as error:
                    item.update(classification="regression", error=dict(kind="sample_failure", message=str(error)))
                finally:
                    item["seconds"] = time.monotonic() - begun
                report["samples"].append(item)
                # A failed stream may have used its entire allowance. Never spend that allowance again.
                if fetching and item["classification"] not in ("clean", "upstream"):
                    report["stopped_after_failed_fetch"] = True
                    break
            if fixture.archive_requests or fixture.errors:
                raise ValueError("archive sample planning escaped its metadata-only fixture")
        labels = [i["classification"] for i in report["samples"]]
        report["classification"] = ("regression" if "regression" in labels else "upstream" if "upstream" in labels else "clean")
        if report["verified_archives"] < MIN_ROOTS:
            raise ValueError("fewer than five archives were verified within the bounded live sample")
    except Exception as error:
        report.update(classification="regression", error=str(error))
    report["transfer_bytes_upper_bound"] = sum(i.get("transfer_bytes_upper_bound", 0) for i in report["samples"])
    report["seconds"] = time.monotonic() - started
    return report
