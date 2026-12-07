#!/usr/bin/env python3
"""Tracked crate regression suite. Python stdlib only; Cargo is a CI oracle only."""
import argparse
from collections import Counter
import datetime
import difflib
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import tomllib
import urllib.request
import urllib.error

import corpus_archives
from corpus_transport import CONTACT, IndexCache, MetadataFixture, NoRedirect, shard
from check_crates_phase0 import cargo_environment, project, lock_ids
from crates_phase0_fixtures import cases as synthetic_cases, dep, record

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "tests/corpus"
IDENTITY = ("name", "vers", "cksum", "deps", "features", "features2", "links", "v")
EXPLANATORY_VERSION_FIELDS = {"reasons", "primary_reason", "sources", "root_aliases"}



def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def load(path):
    return json.loads(Path(path).read_text())


def bundle(path):
    with gzip.open(path, "rb") as stream:
        raw = stream.read(512 * 1024 * 1024 + 1)
    if len(raw) > 512 * 1024 * 1024:
        raise ValueError("frozen metadata bundle exceeds budget")
    obj = json.loads(raw)
    if obj["schema"] != 1:
        raise ValueError("unsupported index bundle")
    return {p: data.encode() for p, data in obj["files"].items()}


def save_bundle(path, files):
    data = {"schema": 1, "created_at": datetime.date.today().isoformat(),
            "source": {"url":"https://index.crates.io/", "policy":"one coherent conditional-request snapshot per run"},
            "files": {p: b.decode() for p, b in sorted(files.items())}}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0))


def corpus(path):
    obj = load(path)
    if obj.get("schema") != 1 or not obj.get("created_at") or not obj.get("source"):
        raise ValueError("corpus needs schema 1, creation date and source")
    return obj


def semantic_rows(data):
    result = {}
    for line in data.splitlines():
        row = json.loads(line)
        identity = (row["name"], row["vers"])
        if identity in result and result[identity] != row:
            raise ValueError("duplicate exact index identity")
        result[identity] = row
    return result


def upstream_delta(old, new):
    """Only new versions, yank changes and nonidentity field drift are soft changes.

    Mutation/removal of an existing checksum/dependency/feature identity never earns
    an upstream exemption. Byte-only formatting changes are explicit metadata drift.
    """
    details = []
    for path in sorted(set(old) | set(new)):
        if path not in old:
            details.append(dict(path=path, kind="new_index"))
            continue
        if path not in new:
            return False, [dict(path=path, kind="missing_index")]
        if old[path] == new[path]:
            continue
        before, after = semantic_rows(old[path]), semantic_rows(new[path])
        for identity, row in before.items():
            if identity not in after:
                return False, [dict(path=path, identity=list(identity), kind="removed_identity")]
            if any(row.get(k) != after[identity].get(k) for k in IDENTITY):
                return False, [dict(path=path, identity=list(identity), kind="identity_mutation")]
        added = sorted(set(after) - set(before))
        yanks = sorted(i for i in before if before[i].get("yanked", False) != after[i].get("yanked", False))
        backfills = sorted(i for i in before if before[i] != after[i] and i not in yanks)
        details.append(dict(path=path, kind="upstream_metadata", added=[list(i) for i in added],
                            yanks=[list(i) for i in yanks], backfills=[list(i) for i in backfills],
                            formatting_only=not added and not yanks and not backfills))
    return True, details


def selection_view(value):
    """Exclude only known explanations, preserving selection and served-byte evidence."""
    if value is None:
        return None
    result = dict(value)
    result["version_details"] = {}
    for identity, detail in value.get("version_details", {}).items():
        selected = {k:v for k,v in detail.items() if k not in EXPLANATORY_VERSION_FIELDS}
        if selected:
            result["version_details"][identity] = selected
    return result


def explanatory_changes(expected, observed, phase):
    if expected is None or observed is None:
        return []
    before, after = expected.get("version_details", {}), observed.get("version_details", {})
    changed = {identity:sorted(k for k in EXPLANATORY_VERSION_FIELDS
                              if before.get(identity, {}).get(k) != after.get(identity, {}).get(k))
               for identity in sorted(before.keys() | after.keys())}
    changed = {identity:fields for identity,fields in changed.items() if fields}
    return [dict(kind="informational", phase=phase, field="version_details", versions=changed)] if changed else []


def selection_changes(before, after):
    """Track selection identity/state; explanations cannot excuse or cause drift.

    Root membership is compared within each root, not attributed to every root
    sharing a dependency. Served-line provenance is checked separately below.
    """
    before, after = selection_view(before), selection_view(after)
    def states(value):
        result = {}
        identities = set(value.get("version_union", [])) | set(value.get("selected_rows", {})) | set(value.get("version_details", {}))
        identities.update(i for root in value.get("roots", []) for i in root["resolved_versions"])
        for identity in identities:
            row = value.get("selected_rows", {}).get(identity, {})
            result[identity] = dict(selected=identity in value.get("version_union", []), identity={k: row.get(k) for k in (*IDENTITY, "yanked")},
                detail=value.get("version_details", {}).get(identity))
        return result
    old, new = states(before), states(after)
    return {i for i in old.keys() | new.keys() if old.get(i) != new.get(i)}


def meaningful_crates(old, new):
    names = set()
    for path in old.keys() | new.keys():
        before, after = semantic_rows(old.get(path, b"")), semantic_rows(new.get(path, b""))
        for identity in before.keys() | after.keys():
            a, b = before.get(identity), after.get(identity)
            if a is None or b is None or any(a.get(k) != b.get(k) for k in (*IDENTITY, "yanked")):
                names.add(identity[0])
    return names


def selected_identities_match(value):
    """Version/checksum summaries must describe the records actually served."""
    if "selected_rows" not in value:
        return True
    rows = value["selected_rows"]
    if set(rows) != set(value.get("version_union", [])):
        return False
    if "index_line_sha256" in value and set(value["index_line_sha256"]) != set(rows):
        return False
    for identity, row in rows.items():
        if identity != row.get("name", "") + "@" + row.get("vers", ""):
            return False
        detail = value.get("version_details", {}).get(identity, {})
        for field, index_field in (("name","name"), ("version","vers"), ("cksum","cksum"), ("yanked","yanked")):
            if field in detail and detail[field] != row.get(index_field, False if index_field == "yanked" else None):
                return False
    return True


def provenance_matches(value, inputs):
    """Changed line bytes must be exact upstream provenance, never invented output."""
    for identity, row in value.get("selected_rows", {}).items():
        lines = inputs.get(shard(row["name"]), b"").splitlines(keepends=True)
        matching = [line for line in lines if json.loads(line).get("vers") == row["vers"]]
        if not any(json.loads(line) == row and digest(line) == value.get("index_line_sha256", {}).get(identity) for line in matching):
            return False
    return True


def over_selection_growth(expected, observed):
    if expected is None:
        return ["missing reviewed per-root Cargo over-selection baseline"]
    key = lambda p: json.dumps(p, sort_keys=True)
    allowed = {key(r["profile"]): set(r["native_only"]) for r in expected}
    failures = []
    for row in observed:
        profile = key(row["profile"])
        if profile not in allowed:
            failures.append("missing Cargo baseline for " + profile)
        elif set(row["native_only"]) - allowed[profile]:
            failures.append(dict(profile=row["profile"], new_native_only=sorted(set(row["native_only"]) - allowed[profile])))
    return failures


def proposal_oracle(document, current):
    result = []
    for baseline in document.get("oracle_native_only", []) if document else []:
        row = dict(baseline)
        match = matching_oracle(current, baseline["profile"])
        if match is not None:
            for key in ("cargo_versions", "filtered_versions"):
                row[key] = match[key]
        result.append(row)
    return result


def root_selections(value):
    if value.get("roots"):
        return value["roots"]
    # Refused plans have profiles but no selected roots. Single-profile minimal
    # summaries use their union; multi-profile successful plans must have roots.
    return [dict(profile=p, resolved_versions=value.get("version_union", []) if value["status"] == "ok" else [])
            for p in value.get("profiles", [])]


def matching_oracle(rows, profile):
    matches = [r for r in rows or [] if all(r["profile"].get(k) == profile.get(k)
               for k in r["profile"])]
    return matches[0] if len(matches) == 1 else None


def affected_versions(before, after, changed):
    old, new = set(before["resolved_versions"]), set(after["resolved_versions"])
    return (changed & (old | new)) | (old ^ new)


def fast_oracle_roots(expected, observed, limit=8):
    """Sample representative roots plus every root needing causal Cargo evidence."""
    if expected is None:
        return None
    before, after = root_selections(expected), root_selections(observed)
    if [r["profile"] for r in before] != [r["profile"] for r in after]:
        return None
    changed = selection_changes(expected, observed)
    return {n for n,(a,b) in enumerate(zip(before,after,strict=True))
            if n < limit or affected_versions(a,b,changed) or expected["status"] != observed["status"]}


def root_upstream_evidence(expected, observed, changed, meaningful, before_oracle, after_oracle):
    before, after = root_selections(expected), root_selections(observed)
    if [r["profile"] for r in before] != [r["profile"] for r in after]:
        return "regression", ["root profiles changed"]
    missing = []
    covered = set()
    for a, b in zip(before, after, strict=True):
        old, new = set(a["resolved_versions"]), set(b["resolved_versions"])
        closure = old | new
        affected = affected_versions(a,b,changed)
        if not affected and expected["status"] == observed["status"]:
            continue
        covered |= affected
        if not {v.split("@", 1)[0] for v in closure} & meaningful:
            return "regression", [dict(profile=a["profile"], reason="no real index change in this root's resolved closure")]
        prior = matching_oracle(before_oracle, a["profile"])
        current = matching_oracle(after_oracle, b["profile"])
        for row, ids in ((prior, old), (current, new)):
            if row is not None and "cargo_versions" in row:
                if (row.get("ok") is False or set(row["cargo_versions"]) != ids or
                        ("filtered_versions" in row and set(row["filtered_versions"]) != ids)):
                    return "regression", [dict(profile=a["profile"], reason="Cargo selection does not equal native selection before/after")]
        if any(row is None or "cargo_versions" not in row for row in (prior, current)):
            missing.append(a["profile"])
    if changed - covered:
        return "regression", ["changed selection is outside all resolved root closures"]
    if missing:
        return "upstream_needs_review", ["likely upstream; confirm with a full run", dict(profiles=missing)]
    return "upstream", []


def cargo_yank_refusal(stderr, profile):
    """Recognize only Cargo's exact pinned-root yank diagnostic, never any error."""
    name, version = re.escape(profile["name"]), re.escape(profile["version"])
    requirement = rf'error: failed to select a version for the requirement `{name} = "={version}"`'
    yank = rf'  version {version} is yanked'
    lines = stderr.splitlines()
    return (any(re.fullmatch(requirement, line) for line in lines)
            and any(re.fullmatch(yank, line) for line in lines))


def yanked_root_agreement(profile, before, after, error, cargo, old_inputs, new_inputs):
    """All evidence is mandatory, including exact root identity and a pure yank flip."""
    if before.get("status") != "ok" or after.get("status") != "refused":
        return False
    if (after.get("version_union") != [] or after.get("roots") != [] or after.get("selected_rows") != {}
            or before.get("profiles") != [profile] or after.get("profiles") != [profile]):
        return False
    if not cargo or not cargo.get("ok") or not cargo.get("yanked_upstream"):
        return False
    if cargo.get("profile") != profile or cargo.get("cargo_versions") or cargo.get("filtered_versions"):
        return False
    if (error or {}).get("kind") != "invalid":
        return False
    if after != summarize(None, {"ok":False, "error":error}, [profile]):
        return False
    context = (error or {}).get("report", {})
    if ((error or {}).get("kind") != "invalid" or context.get("kind") != "no_matching_version"
            or context.get("package") != profile["name"] or context.get("requirement") != "=" + profile["version"]):
        return False
    identity = (profile["name"], profile["version"])
    path = shard(profile["name"])
    old = semantic_rows(old_inputs.get(path, b"")).get(identity)
    new = semantic_rows(new_inputs.get(path, b"")).get(identity)
    return (old is not None and new is not None and old.get("yanked", False) is False
            and new.get("yanked") is True
            and {k:v for k,v in old.items() if k != "yanked"} == {k:v for k,v in new.items() if k != "yanked"})


def root_identity(value, identities):
    """Project reviewed selection identity, including exact bytes and line order."""
    value = selection_view(value)
    result = {key:{i:value.get(key, {}).get(i) for i in identities}
              for key in ("selected_rows", "index_line_sha256", "version_details")}
    # lock_only is relative to the set of roots: another cohort root can make a
    # witness-only dependency active. Keep it in every same-context comparison.
    result["version_details"] = {i:{k:v for k,v in detail.items() if k != "lock_only"}
                                 if detail is not None else None
                                 for i,detail in result["version_details"].items()}
    return result


def classify_refused_cohort(expected, observed, replay, old_inputs, new_inputs, expected_oracle, proofs, aggregate_refusal):
    """A refused aggregate never implies every root refused; qualify each separately."""
    if (expected is None or expected.get("status") != "ok" or observed.get("status") != "refused"
            or selection_view(replay) != selection_view(expected)
            or expected.get("profiles") != observed.get("profiles")):
        return "regression", ["refused cohort differs on frozen inputs or declared profiles"]
    permitted, details = upstream_delta(old_inputs, new_inputs)
    if not permitted:
        return "regression", details
    roots = expected.get("roots", [])
    if len(roots) != len(proofs) or [r["profile"] for r in roots] != [p["profile"] for p in proofs]:
        return "regression", ["missing or changed per-root refusal evidence"]
    notes, labels, agreed = [], [], []
    for root, proof in zip(roots, proofs, strict=True):
        profile, before, after = proof["profile"], proof["baseline"], proof["native"]
        ids = root["resolved_versions"]
        prior = matching_oracle(expected_oracle, profile)
        cargo = proof["oracle"]
        if (before.get("status") != "ok" or before.get("profiles") != [profile]
                or before.get("roots") != [root] or before.get("version_union") != ids or root_identity(before, ids) != root_identity(expected, ids)
                or not prior or set(prior.get("cargo_versions", [])) != set(ids)
                or set(prior.get("filtered_versions", [])) != set(ids)):
            return "regression", [dict(profile=profile, reason="independent frozen root differs from reviewed selection/Cargo")]
        if after["status"] == "refused":
            if not yanked_root_agreement(profile, before, after, proof["refusal"], cargo, old_inputs, new_inputs):
                return "regression", [dict(profile=profile, reason="refusal lacks exact pinned-root yank agreement")]
            labels.append("upstream")
            agreed.append(proof["refusal"])
            proof["classification"] = "upstream"
            notes.append(dict(profile=profile, kind="yanked_upstream", note="yanked upstream; rust-mirror and Cargo refuse this exact pinned version"))
        else:
            # Global identity mutations were checked above. Scope causal evidence
            # to this root's old/new closure, also avoiding repeated whole-index parsing.
            paths = {shard(i.split("@", 1)[0]) for i in set(ids) | set(after.get("version_union", []))}
            paths.add(shard(profile["name"]))
            label, difference = classify(before, after, before,
                {p:old_inputs[p] for p in paths if p in old_inputs},
                {p:new_inputs[p] for p in paths if p in new_inputs}, cargo["ok"], [prior], [cargo])
            if label == "regression":
                return label, [dict(profile=profile, differences=difference)]
            labels.append(label)
            proof["classification"] = label
            notes.extend(dict(profile=profile, difference=d) for d in difference)
    def refusal_identity(error):
        context = (error or {}).get("report", {})
        return ((error or {}).get("kind"), context.get("kind"), context.get("package"), context.get("requirement"))
    if not agreed or refusal_identity(aggregate_refusal) not in [refusal_identity(e) for e in agreed]:
        return "regression", ["aggregate refusal does not name an agreed yanked root"]
    if "upstream_needs_review" in labels:
        return "upstream_needs_review", notes
    return "upstream", [*notes, *details]


def refused_cohort_proofs(case, binary, work, fixture, baseline_inputs, override):
    proofs = []
    for n, profile in enumerate(case["roots"]):
        single = dict(case, roots=[profile])
        fixture.override = override if override is not None else baseline_inputs
        before, _, _, _, _ = native_case(binary, single, work / f"refusal-root-{n}-baseline", fixture)
        fixture.override = override
        after, plan, _, _, error = native_case(binary, single, work / f"refusal-root-{n}-live", fixture)
        _, rows = oracle(single, plan, work / f"refusal-root-{n}-live", fixture, binary)
        proofs.append(dict(profile=profile, baseline=before, native=after, refusal=error, oracle=rows[0]))
    return proofs


def classify(expected, observed, replay, old_inputs, new_inputs, oracle_ok=True, expected_oracle=None, observed_oracle=None):
    information = (explanatory_changes(expected, observed, "live") +
                   explanatory_changes(expected, replay, "frozen_replay"))
    label, differences = classify_selection(selection_view(expected), selection_view(observed), selection_view(replay),
        old_inputs, new_inputs, oracle_ok, expected_oracle, observed_oracle)
    return label, [*differences, *information]


def classify_selection(expected, observed, replay, old_inputs, new_inputs, oracle_ok, expected_oracle, observed_oracle):
    if not oracle_ok:
        return "regression", ["Cargo/native coverage, refusal or filtered-index check differs"]
    if observed_oracle is not None:
        growth = over_selection_growth(expected_oracle, observed_oracle)
        if growth:
            return "regression", ["per-root Cargo over-selection grew", *growth]
    if expected is None:
        return "regression", ["missing reviewed expected result"]
    if not selected_identities_match(observed) or not selected_identities_match(replay):
        return "regression", ["selected versions/checksums disagree with served index records"]
    if replay != expected:
        return "regression", ["current binary differs on the exact frozen baseline inputs"]
    if observed == expected and old_inputs == new_inputs:
        return "clean", []
    permitted, details = upstream_delta(old_inputs, new_inputs)
    if not permitted:
        return "regression", details
    if not details:
        return "regression", ["output changed without an upstream input change"]
    ids = observed.get("version_union", [])
    if len(ids) != len(set(ids)) or any(not set(r["resolved_versions"]) <= set(ids) for r in observed.get("roots", [])):
        return "regression", ["invalid selected-version union or root membership"]
    if expected["status"] == "ok" and observed["status"] != "ok":
        return "regression", ["new refusal requires explicit pinned-root yank agreement"]
    changed = selection_changes(expected, observed)
    meaningful = meaningful_crates(old_inputs, new_inputs)
    upstream_label, evidence = root_upstream_evidence(expected, observed, changed, meaningful, expected_oracle, observed_oracle)
    if upstream_label == "regression":
        return upstream_label, [*evidence, *details]
    if observed.get("profiles") != expected.get("profiles"):
        return "regression", ["declared profiles changed"]
    if (observed.get("selected_rows") != expected.get("selected_rows") or
            observed.get("index_line_sha256") != expected.get("index_line_sha256")) and not provenance_matches(observed, new_inputs):
        return "regression", ["selected index provenance does not match upstream bytes"]
    # Account for non-selection output too. Explanations were projected out;
    # exact provenance and named upstream metadata warnings remain checked.
    handled = {"version_union", "roots", "version_details", "selected_rows", "index_line_sha256"}
    if changed:
        handled |= {"known_archive_bytes", "unknown_archives"}
    if [r["profile"] for r in expected.get("roots", [])] != [r["profile"] for r in observed.get("roots", [])]:
        return "regression", ["root profiles changed"]
    semantic_names = set()
    for path in old_inputs.keys() | new_inputs.keys():
        before, after = semantic_rows(old_inputs.get(path, b"")), semantic_rows(new_inputs.get(path, b""))
        semantic_names.update(i[0] for i in before.keys() | after.keys() if before.get(i) != after.get(i))
    for key in ("warnings", "index_warnings", "metadata_warnings"):
        a = {json.dumps(w, sort_keys=True) for w in expected.get(key, [])}
        b = {json.dumps(w, sort_keys=True) for w in observed.get(key, [])}
        if any(not isinstance(json.loads(w), dict) or json.loads(w).get("name") not in semantic_names for w in a ^ b):
            return "regression", ["warning change is not tied to semantic upstream metadata"]
        handled.add(key)
    if {k:v for k,v in expected.items() if k not in handled} != {k:v for k,v in observed.items() if k not in handled}:
        return "regression", ["output change is not explained by selected versions or exact metadata provenance"]
    return upstream_label, [*evidence, *details]


def invoke(binary, args, work, label, network=(), archive_fetch=False):
    if archive_fetch and args[0] != "fetch":
        raise ValueError("only explicit archive fetches may enable payload events")
    started = time.monotonic()
    result = subprocess.run([str(binary), "--events", "jsonl", "crates", *map(str, args), *network],
                            text=True, capture_output=True, timeout=600)
    (work / (label + ".jsonl")).write_text(result.stdout)
    (work / (label + ".stderr")).write_text(result.stderr)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    if not events or events[0].get("type") != "hello" or events[0].get("protocol") != 1:
        raise ValueError("missing CLI protocol hello")
    if events[-1].get("type") != "result" or sum(e.get("type") == "result" for e in events) != 1:
        raise ValueError("missing or duplicate CLI result")
    if bool(result.returncode == 0) != events[-1]["ok"]:
        raise ValueError("CLI exit status disagrees with typed result")
    if not archive_fetch and any(e.get("type") == "artifact" and e.get("path", "").endswith(".crate") for e in events):
        raise ValueError("planning attempted an archive operation")
    return events[-1], time.monotonic() - started


def catalog(roots):
    text = "[crates]\n"
    for n, root in enumerate(roots):
        value = {"package": root["name"], "version": "=" + root["version"],
                 "features": root["features"], "default-features": root["default_features"]}
        text += f'"r{n:04d}" = {{' + ", ".join(k + "=" + json.dumps(v) for k, v in value.items()) + "}\n"
    return text + ('\n[crate-policy]\nhosts=["x86_64-unknown-linux-gnu","x86_64-pc-windows-msvc"]\n'
                   'targets=["x86_64-unknown-linux-gnu","x86_64-pc-windows-msvc"]\n'
                   '[crate-output]\nbase-url="https://mirror.example/corpus"\n'
                   '[crate-network]\ncontact=' + json.dumps(CONTACT) + '\nconcurrency=1\nattempts=1\n')


def protocol_value(value):
    # The events adapter passes through TOML, where optional None table fields are
    # omitted. Compare that documented wire representation, preserving all values.
    if isinstance(value, dict):
        return {k: protocol_value(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [protocol_value(v) for v in value]
    return value


def summarize(plan, result, profiles):
    if not result["ok"]:
        return dict(status="refused", profiles=profiles, refusal_kind=result["error"]["kind"],
                    version_union=[], roots=[], selected_rows={}, index_warnings=[], metadata_warnings=[])
    versions = plan["versions"]
    ids = sorted(v["name"] + "@" + v["version"] for v in versions)
    rows = {}
    for v in versions:
        rows[v["name"] + "@" + v["version"]] = json.loads(v["index_line"])
    roots = []
    if plan["roots"]:
        for n, r in enumerate(plan["roots"]):
            coverage = sorted(v["name"] + "@" + v["version"] for v in versions
                              if any(reason["root"] == n for reason in v["reasons"]))
            roots.append(dict(profile=r["profile"], resolved_versions=coverage))
    else:
        roots = [dict(profile=p, resolved_versions=ids) for p in profiles]
    # Timestamps, plan_id, wall time and raw metadata hashes are recorded elsewhere;
    # they are never mistaken for deterministic resolver-output regressions.
    return dict(status="ok", profiles=profiles, roots=roots, version_union=ids, selected_rows=rows,
                known_archive_bytes=sum(v["expected_bytes"] or 0 for v in versions),
                unknown_archives=sum(v["expected_bytes"] is None for v in versions),
                version_details={v["name"]+"@"+v["version"]:{k:value for k,value in v.items() if k != "index_line"} for v in versions},
                index_line_sha256={v["name"]+"@"+v["version"]:digest(v["index_line"].encode()) for v in versions},
                warnings=plan["warnings"], index_warnings=plan.get("index_warnings", []),
                metadata_warnings=result.get("report", {}).get("metadata_warnings", []))


def native_case(binary, case, work, fixture):
    work.mkdir(parents=True)
    config = work / "catalog.toml"
    config.write_text(catalog(case["roots"]))
    if case.get("lock"):
        entry = case["lock"]
        lock = CORPUS / entry["lock_file"]
        if digest(lock.read_bytes()) != entry["lock_sha256"]:
            raise ValueError("pinned project lock checksum changed")
        result, _ = invoke(binary, ["import-lock", "--config", config, "--lock", entry["name"] + "=" + str(lock), "--write"], work, "import")
        if not result["ok"]:
            raise ValueError("pinned project lock import refused")
    fixture.observed = {}
    plan_path = work / "plan.json"
    result, elapsed = invoke(binary, ["plan", "--config", config, "--output", plan_path], work, "plan", fixture.network)
    plan = load(plan_path) if result["ok"] else None
    profiles = case["roots"]
    if case.get("lock"):
        profiles = [dict(name=case["id"], version=case["lock"]["commit"], features=[], default_features=False)]
    semantic = summarize(plan, result, profiles)
    if plan:
        shown, _ = invoke(binary, ["show", "--plan", plan_path], work, "show")
        if not shown["ok"] or protocol_value(shown["report"]) != protocol_value(plan):
            raise ValueError("frozen output did not replay byte-identical plan data")
    return semantic, plan, dict(fixture.observed), elapsed, result.get("error")


def oracle(case, plan, work, fixture, binary, root_indices=None):
    """Real Cargo lock resolution; no compile, fetch or archive API is available."""
    fixture.filtered = {}
    if plan:
        for v in plan["versions"]:
            p = shard(v["name"])
            fixture.filtered[p] = fixture.filtered.get(p, b"") + v["index_line"].encode()
    if case.get("lock"):
        return lock_oracle(case, plan, work, fixture)
    roots = [r["profile"] for r in plan["roots"]] if plan else case["roots"]
    reports = []
    all_ok = True
    for n, root in enumerate(roots):
        if root_indices is not None and n not in root_indices:
            continue
        choices = {}
        yanked_upstream = False
        timings = {}
        per_root_ok = True
        if plan and len(case["roots"]) > 1:
            independent, _, _, seconds, _ = native_case(binary, dict(case, roots=[root]), work / f"native-root-{n}", fixture)
            timings["native_seconds"] = seconds
            original_coverage = sorted(v["name"]+"@"+v["version"] for v in plan["versions"] if any(r["root"] == n for r in v["reasons"]))
            per_root_ok = independent["status"] == "ok" and independent["version_union"] == original_coverage
        for mode in ("full", "filtered") if plan else ("full",):
            p = work / f"cargo-{n}-{mode}"
            project(p, root, fixture.base + "/cargo", mode)
            started = time.monotonic()
            result = subprocess.run(["cargo", "generate-lockfile", "--manifest-path", str(p / "Cargo.toml")],
                                    cwd=p, env=cargo_environment(work / f"home-{n}-{mode}"),
                                    text=True, capture_output=True, timeout=180)
            timings[mode+"_seconds"] = time.monotonic()-started
            (work / f"cargo-{n}-{mode}.log").write_text(result.stdout + result.stderr)
            choices[mode] = lock_ids(p) if result.returncode == 0 else None
            if mode == "full" and result.returncode != 0:
                yanked_upstream = cargo_yank_refusal(result.stderr, root)
        coverage = {v["name"] + "@" + v["version"] for v in plan["versions"]
                    if any(r["root"] == n for r in v["reasons"])} if plan else set()
        if plan:
            ok = (per_root_ok and choices["full"] is not None and choices["filtered"] is not None
                  and choices["full"] <= coverage and choices["filtered"] <= coverage)
        else:
            ok = choices["full"] is None
        all_ok &= ok
        cargo_ids = choices["full"] or set()
        reports.append(dict(profile=root, ok=ok, timings=timings, yanked_upstream=yanked_upstream, cargo_versions=sorted(cargo_ids),
                            filtered_versions=sorted(choices.get("filtered") or []),
                            witness_versions=plan["witnesses"][n]["versions"] if plan else [],
                            native_only=sorted(coverage - cargo_ids), cargo_only=sorted(cargo_ids - coverage),
                            known_archive_bytes=sum(v["expected_bytes"] or 0 for v in plan["versions"] if v["name"]+"@"+v["version"] in coverage) if plan else 0,
                            unknown_archives=sum(v["expected_bytes"] is None for v in plan["versions"] if v["name"]+"@"+v["version"] in coverage) if plan else 0,
                            version_overfetch_percent=100 * len(coverage - cargo_ids) / len(cargo_ids) if cargo_ids else None,
                            archive_byte_overfetch=None))
    return all_ok, reports


def lock_oracle(case, plan, work, fixture):
    """Cargo checks the registry-only projection, preserving original locked yanks.

    Exact aliases keep every imported registry pin as a root. update --workspace
    retains lock preferences instead of treating yanked pins as new unlocked roots.
    Git/path/workspace packages and project compilation are outside this projection.
    """
    expected = {v["name"] + "@" + v["version"]: v["cksum"] for v in plan["versions"]}
    choices = {}
    timings = {}
    for mode in ("full", "filtered"):
        path = work / ("cargo-lock-" + mode)
        project(path, dict(name="itoa", version="1.0.15"), fixture.base + "/cargo", mode)
        text = '[package]\nname="corpus-lock-projection"\nversion="0.0.0"\nedition="2021"\nresolver="2"\n[dependencies]\n'
        for n, v in enumerate(plan["versions"]):
            text += f'p{n:04d}={{package={json.dumps(v["name"])},version={json.dumps("="+v["version"])},default-features=false}}\n'
        (path / "Cargo.toml").write_text(text)
        (path / "Cargo.lock").write_bytes((CORPUS / case["lock"]["lock_file"]).read_bytes())
        started = time.monotonic()
        result = subprocess.run(["cargo", "update", "--workspace", "--manifest-path", str(path / "Cargo.toml")],
                                cwd=path, env=cargo_environment(work / ("home-lock-"+mode)),
                                text=True,capture_output=True,timeout=300)
        timings[mode+"_seconds"]=time.monotonic()-started
        (work/("cargo-lock-"+mode+".log")).write_text(result.stdout+result.stderr)
        choices[mode] = None
        if result.returncode == 0:
            lock = tomllib.loads((path / "Cargo.lock").read_text())
            choices[mode] = {p["name"]+"@"+p["version"]:p.get("checksum") for p in lock["package"] if "source" in p}
    ok = all(value == expected for value in choices.values())
    return ok, [dict(profile=dict(name=case["id"],version=case["lock"]["commit"]),ok=ok,
                     cargo_versions=sorted(choices["full"] or {}),filtered_versions=sorted(choices["filtered"] or {}),
                     native_only=sorted(set(expected)-set(choices["full"] or {})),
                     cargo_only=sorted(set(choices["full"] or {})-set(expected)),
                     version_overfetch_percent=0 if ok else None, archive_byte_overfetch=None, timings=timings,
                     scope="registry pin/checksum projection with original lock preferences, not a project build")]


def definitions(fast):
    top = corpus(CORPUS / "top-crates.json")["roots"]
    frozen = corpus(CORPUS / "frozen-top100.json")
    if digest((REPO / frozen["source"]["fixture"]).read_bytes()) != frozen["source"]["fixture_sha256"]:
        raise ValueError("frozen 2026-11-13 roots were modified")
    result = [dict(id="frozen-top100", corpus="frozen-top100", roots=frozen["roots"], frozen=True),
              dict(id="top-crates", corpus="top-crates", roots=top)]
    tricky = corpus(CORPUS / "tricky.json")
    synthetic = {name: (entries, profile, success) for name, entries, profile, success in synthetic_cases()}
    for case in tricky["cases"]:
        c = dict(case, corpus="tricky")
        if c.get("synthetic"):
            entries, profile, success = synthetic[c["synthetic"]]
            c["roots"] = [dict(name="root", version="1.0.0", features=[], default_features=True) | profile]
            c["expected_status"] = "ok" if success else "refused"
            files = {}
            for r in entries:
                p = shard(r["name"])
                files[p] = files.get(p, b"") + (json.dumps(r) + "\n").encode()
            c["input_override"] = files
        result.append(c)
    for entry in corpus(CORPUS / "locks.json")["projects"]:
        result.append(dict(id="lock-" + re.sub(r"[^a-z0-9-]", "-", entry["name"]), corpus="locks", roots=[], lock=entry, fast=entry["name"] == "ripgrep-12.1.1"))
    if fast:
        # Whole top-100 plans are cheap and retain the frozen 100/100 union guard;
        # only Cargo per-root oracles are sampled for PR speed.
        result = [c for c in result if c["corpus"] in ("top-crates", "frozen-top100") or c.get("fast", False)]
    for c in result:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,90}", c["id"]):
            raise ValueError("unsafe corpus case identifier")
    return result


def run_suite(args):
    if args.oracle and os.environ.get("GITHUB_ACTIONS") != "true":
        raise ValueError("real Cargo is a CI oracle only; omit --oracle for local planning")
    work = args.output.resolve()
    work.mkdir(parents=True, exist_ok=False)
    binary = args.binary.resolve()
    version = tomllib.loads((REPO / "Cargo.toml").read_text())["package"]["version"]
    cache = IndexCache(args.cache or work / "cache", f"rust-mirror/{version} (+https://github.com/rustcommons/rust-mirror; {CONTACT})")
    historical_path = CORPUS / "inputs/frozen-top100-20261113.json.gz"
    frozen_source = corpus(CORPUS / "frozen-top100.json")["source"]
    if digest(historical_path.read_bytes()) != frozen_source["index_bundle_sha256"]:
        raise ValueError("frozen historical sparse bundle changed")
    historical = bundle(historical_path)
    baseline_inputs_path = CORPUS / "inputs/baseline.json.gz"
    baseline_inputs = bundle(baseline_inputs_path) if baseline_inputs_path.exists() else {}
    rows = []
    observed_live = {}
    with MetadataFixture(cache).serve() as fixture:
        for case in definitions(args.fast):
            print("Corpus:", case["id"], flush=True)
            expected_file = CORPUS / "expected" / (case["id"] + ".json")
            expected_document = load(expected_file) if expected_file.exists() else None
            expected = expected_document["expected"] if expected_document else None
            override = historical if case.get("frozen") else case.get("input_override")
            try:
                fixture.override = override if override is not None else (baseline_inputs if expected else None)
                replay, _, replay_inputs, _, _ = native_case(binary, case, work / case["id"] / "replay", fixture)
                fixture.override = override
                observed, plan, inputs, elapsed, error = native_case(binary, case, work / case["id"] / "live", fixture)
                # A changed graph may stop consulting an old dependency index.
                # Revalidate those observations too: an unused path is not an
                # upstream deletion and must not become a false regression.
                current_inputs = {p: fixture.full(p) for p in set(inputs) | set(replay_inputs)}
                prior_inputs = {p: (override if override is not None else baseline_inputs)[p] for p in replay_inputs} if expected else current_inputs
                ok, cargo, refusal_proofs = True, [], []
                if args.oracle:
                    # Keep original root indices: shared-version reasons refer to
                    # them, including changed roots outside the representative eight.
                    indices = fast_oracle_roots(expected, observed) if args.fast and plan and len(plan["roots"]) > 8 else None
                    if not plan and expected and expected["status"] == "ok" and not case.get("lock"):
                        refusal_proofs = refused_cohort_proofs(case, binary, work / case["id"], fixture, baseline_inputs, override)
                        cargo = [p["oracle"] for p in refusal_proofs]
                        ok = all(row["ok"] for row in cargo)
                        # Independent roots can consult new dependencies after the aggregate stopped.
                        current_inputs = {p:fixture.full(p) for p in set(current_inputs) | set(cache.files)}
                    else:
                        ok, cargo = oracle(case, plan, work / case["id"] / "live", fixture, binary, indices)
                if fixture.archive_requests or fixture.errors:
                    raise ValueError("metadata-only transport violation: " + repr(fixture.archive_requests + fixture.errors))
                if args.record:
                    expected = observed
                    dump(work / "proposed-baseline" / "expected" / expected_file.name, dict(schema=1, created_at=datetime.date.today().isoformat(), source={"product_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO,text=True).strip(), "case":case["id"]}, expected=observed, oracle_native_only=proposal_oracle(expected_document, cargo if args.oracle else None)))
                    label, difference = "recorded", []
                elif refusal_proofs:
                    label, difference = classify_refused_cohort(expected, observed, replay, prior_inputs, current_inputs,
                        expected_document.get("oracle_native_only"), refusal_proofs, error)
                else:
                    label, difference = classify(expected, observed, replay, prior_inputs, current_inputs, ok,
                        expected_document.get("oracle_native_only") if expected_document else None, cargo if args.oracle else None)
                if args.oracle:
                    growth = over_selection_growth(expected_document.get("oracle_native_only") if expected_document else None, cargo)
                    if growth:
                        label, difference = "regression", ["per-root Cargo over-selection grew", *growth]
                if not ok:
                    label, difference = "regression", ["Cargo oracle differs from native output"]
                if case.get("expected_status") and observed["status"] != case["expected_status"]:
                    label, difference = "regression", ["declared edge-case success/refusal expectation changed"]
                if case.get("frozen"):
                    if observed["status"] != "ok" or len(observed["profiles"]) != 100 or len(observed["version_union"]) != 186:
                        label, difference = "regression", ["frozen qualification did not reproduce 100 roots / 186 versions"]
                if case.get("lock") and plan:
                    lock_ids_expected = {(v["name"], v["version"], v["checksum"]) for s in plan["catalog"]["crate-locks"].values() for v in s["pins"]}
                    if {(v["name"], v["version"], v["cksum"]) for v in plan["versions"]} != lock_ids_expected:
                        label, difference = "regression", ["native lock union differs from original imported pins/checksums"]
                rows.append(dict(id=case["id"], corpus=case["corpus"], classification=label,
                                 differences=difference, native=observed, oracle=cargo, oracle_ok=ok, refusal_roots=refusal_proofs,
                                 timings={"plan_seconds":elapsed}, refusal=error, input_sha256=inputs))
                if override is None:
                    observed_live.update(cache.files)
                if label == "upstream" and plan:
                    dump(work / "proposed-baseline" / "expected" / expected_file.name, dict(schema=1, created_at=datetime.date.today().isoformat(), source={"product_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO,text=True).strip(), "case":case["id"]}, expected=observed, oracle_native_only=proposal_oracle(expected_document, cargo if args.oracle else None)))
            except Exception as error:
                rows.append(dict(id=case["id"], corpus=case["corpus"], classification="infrastructure_failure", error=str(error)))
    archive_sample = dict(classification="not_run", reason="schedule/full dispatch only; PR and local runs stay archive-free")
    if corpus_archives.enabled(args.fast, os.environ.get("GITHUB_EVENT_NAME"), os.environ.get("GITHUB_ACTIONS")):
        top = next((r for r in rows if r["id"] == "top-crates"), {})
        archive_sample = corpus_archives.run_sample(binary, top, cache, work / "live-archives",
            datetime.datetime.now(datetime.timezone.utc).strftime("%G-W%V"), cache.user_agent, invoke, catalog)
    guards = []
    if args.oracle:
        for guard in corpus(CORPUS / "tricky.json")["ci_guards"]:
            test = guard["test"]
            if not re.fullmatch(r"[a-z][a-z0-9_]+", test):
                raise ValueError("invalid CI test guard")
            p = subprocess.run(["cargo", "test", "--locked", "--offline", "--test", "crates_mirror", test, "--", "--exact"],
                               cwd=REPO, text=True, capture_output=True, timeout=180)
            (work / (test + ".log")).write_text(p.stdout + p.stderr)
            guards.append(dict(test=test, reason=guard["reason"], ok=p.returncode == 0 and "1 passed" in p.stdout))
    failed = any(r["classification"] not in ("clean", "upstream", "recorded") for r in rows) or any(not g["ok"] for g in guards)
    metadata_changed = any(r["classification"] == "upstream" for r in rows)
    failed = failed or archive_sample["classification"] == "regression"
    changed = metadata_changed or archive_sample["classification"] == "upstream"
    needs_review = any(r["classification"] == "upstream_needs_review" for r in rows)
    if observed_live and (metadata_changed or args.record):
        save_bundle(work / "proposed-baseline/inputs/baseline.json.gz", baseline_inputs | observed_live)
    report = dict(schema=1, created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  commit=subprocess.check_output(["git","rev-parse","HEAD"], cwd=REPO, text=True).strip(),
                  run_id=os.environ.get("GITHUB_RUN_ID"), event=os.environ.get("GITHUB_EVENT_NAME"),
                  corpus_sha256={str(p.relative_to(CORPUS)):digest(p.read_bytes()) for p in sorted(CORPUS.rglob("*")) if p.is_file()},
                  binary_sha256=digest(binary.read_bytes()), fast=args.fast, cargo_oracle=args.oracle,
                  failed=failed, changed=changed, upstream_needs_review=needs_review, cases=rows, guards=guards,
                  registry_requests=cache.requests, archive_requests=fixture.archive_requests, live_archives=archive_sample,
                  frozen_historical_measured_archive_bytes=45125358,
                  limits="Planning/oracles stay archive-free. Live archive bytes/timing cover only the bounded weekly/dispatch sample; unsampled sizes and byte overfetch remain unknown.")
    dump(work / "report.json", report)
    text = ["# Crate corpus report", "", f"Commit: `{report['commit']}`", "",
            f"Result: {'FAIL' if failed else 'upstream differences' if changed else 'clean'}; Cargo oracle: {args.oracle}.", "",
            "| Case | Classification | Versions | Explanatory changes (informational) |", "| --- | --- | --- | --- |"]
    for r in rows:
        information = sum(len(d.get("versions", {})) for d in r.get("differences", []) if isinstance(d, dict) and d.get("kind") == "informational")
        note = " (yanked upstream)" if any(d.get("kind") == "yanked_upstream" for d in r.get("differences", []) if isinstance(d, dict)) else ""
        text.append(f"| {r['id']} | {r['classification']}{note} | {len(r.get('native',{}).get('version_union',[]))} | {information} |")
    for row in rows:
        for note in row.get("differences", []):
            if isinstance(note, dict) and note.get("kind") == "yanked_upstream":
                profile = note["profile"]
                text.append(f"\nYanked upstream: `{profile['name']} ={profile['version']}`; rust-mirror and Cargo both refuse this exact pin after its recorded yank flip.")
    text += ["", "## Live archive sample", "", f"Classification: {archive_sample['classification']}."]
    if archive_sample["classification"] != "not_run":
        text += [f"ISO week {archive_sample['week']}; {archive_sample['verified_archives']} verified archives; "
                 f"{archive_sample['verified_bytes']} payload bytes in {archive_sample['seconds']:.3f}s; "
                 f"budget {archive_sample['budget_bytes']} bytes; {archive_sample['heads']} admission candidates.", "",
                 "| Crate | Classification | Verified bytes | Seconds |", "| --- | --- | --- | --- |"]
        for item in archive_sample["samples"]:
            text.append(f"| {item['profile']['name']}@{item['profile']['version']} | {item['classification']} | {item['verified_bytes']} | {item['seconds']:.3f} |")
            if item.get("note"):
                text.append(f"\n{item['note']}: {item['url']}; confirmed CDN HTTP {item['evidence']['cdn']['status']}, "
                            f"index HTTP {item['evidence']['index_status']}; exact index evidence is in report.json.\n")
            if item.get("error"):
                text.append(f"\nArchive failure for {item['profile']['name']}@{item['profile']['version']}: {item['error'].get('kind')}; inspect report.json and fetch.jsonl.\n")
        if archive_sample.get("error"):
            text += ["", "Archive sample failure: " + archive_sample["error"]]
    text += ["", report["limits"], "", "Frozen 2026-11-13 control requires 100 roots and 186 versions.",
             "", "upstream_needs_review: likely upstream; confirm with a full run. This label fails qualification.",
             "", "Metadata upstream differences have a proposed-baseline artifact; archive-only unavailability has evidence instead. Refreshes require a reviewed PR, never auto-merge."]
    (work / "summary.md").write_text("\n".join(text) + "\n")
    (work / "baseline-update.md").write_text("# Proposed baseline-update PR\n\n" +
        ("Do not update baselines: resolve regressions or unconfirmed upstream differences first; likely upstream changes need a full run.\n" if failed else
         "Archive-only upstream unavailability: inspect exact CDN/index evidence; no resolver baseline update is proposed.\n" if changed and not metadata_changed and not args.record else
         "No baseline update is needed.\n" if not changed and not args.record else
         "Review every metadata delta in report.json. Require a FULL CI validation (without --record) before copying proposed-baseline into tests/corpus and opening a reviewed PR. Fast proposals are incomplete. Never auto-merge.\n"))
    patches=[]
    for p in sorted((work/"proposed-baseline/expected").glob("*.json")):
        original=CORPUS/"expected"/p.name
        patches.extend(difflib.unified_diff(original.read_text().splitlines(True) if original.exists() else [],
                         p.read_text().splitlines(True),fromfile="a/tests/corpus/expected/"+p.name,
                         tofile="b/tests/corpus/expected/"+p.name))
    (work/"baseline.patch").write_text("".join(patches))
    print(json.dumps({"failed":failed,"changed":changed,"cases":len(rows)}), flush=True)
    return int(failed)


def refresh(args):
    old = corpus(args.file)
    url = "https://crates.io/api/v1/crates?page=1&per_page=100&sort=downloads"
    version=tomllib.loads((REPO/"Cargo.toml").read_text())["package"]["version"]
    request = urllib.request.Request(url, headers={"User-Agent":f"rust-mirror/{version} (+https://github.com/rustcommons/rust-mirror; {CONTACT})"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=60) as response:
        data = response.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("ranking API response too large")
    previous = {r["name"]:r for r in old["roots"]}
    roots = []
    for c in json.loads(data)["crates"]:
        root = dict(name=c["id"], version=c.get("max_stable_version") or c["max_version"],
                    features=previous.get(c["id"],{}).get("features",[]),
                    default_features=previous.get(c["id"],{}).get("default_features",True))
        shard(root["name"])
        roots.append(root)
    names = {r["name"] for r in roots}
    if len(roots) != 100 or len(names) != 100:
        raise ValueError("ranking response must have 100 distinct roots")
    new = dict(schema=1, created_at=datetime.date.today().isoformat(),
               source=dict(url=url,response_sha256=digest(data)), roots=roots)
    diff = dict(schema=1, added_roots=sorted(names-set(previous)), removed_roots=sorted(set(previous)-names),
                changed_profiles=[dict(before=previous[r['name']],after=r) for r in roots if r['name'] in previous and r != previous[r['name']]])
    dump(args.report, diff)
    if args.write:
        dump(args.file, new)
    else:
        dump(Path(args.report).with_suffix('.proposal.json'), new)
    print(json.dumps(diff,indent=2))


ISSUE_TITLE = "Crate corpus report"
ISSUE_MARKER = "<!-- rust-mirror-crate-corpus -->"


def github_api(method, repository, endpoint, body=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("invalid GitHub repository")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise ValueError("GitHub token required for workflow API")
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request("https://api.github.com/repos/"+repository+"/"+endpoint,
        data=data,method=method,headers={"Authorization":"Bearer "+token,
        "Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28",
        "User-Agent":"rust-mirror-corpus (+"+CONTACT+")"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request,timeout=60) as response:
        raw = response.read(8*1024*1024+1)
    if len(raw)>8*1024*1024:
        raise ValueError("GitHub response budget exceeded")
    return json.loads(raw) if raw else None


ISSUE_LABEL = "rust-mirror-corpus"
ISSUE_CREATOR = "github-actions[bot]"


def ensure_issue_label(repository, api):
    try:
        api("GET", repository, "labels/" + ISSUE_LABEL)
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        try:
            api("POST", repository, "labels", dict(name=ISSUE_LABEL, color="1d76db", description="Managed crate corpus reports"))
        except urllib.error.HTTPError as race:
            if race.code != 422:
                raise
            # Concurrent creation is safe only if the exact label now exists.
            api("GET", repository, "labels/" + ISSUE_LABEL)


def owned_issue(issue):
    labels = [v["name"] if isinstance(v, dict) else v for v in issue.get("labels", [])]
    return ("pull_request" not in issue and issue.get("user", {}).get("login") == ISSUE_CREATOR
            and ISSUE_MARKER in (issue.get("body") or "") and ISSUE_LABEL in labels)


def track_report(repository, report, summary, api=github_api):
    ensure_issue_label(repository, api)
    matches = []
    page = 1
    while True:
        items = api("GET", repository, f"issues?state=all&labels={ISSUE_LABEL}&creator=github-actions%5Bbot%5D&per_page=100&page={page}")
        matches.extend(i for i in items if owned_issue(i))
        if len(items) < 100:
            break
        page += 1
    if len(matches) > 1:
        raise ValueError("multiple owned corpus tracking issues exist; owner must reconcile them")
    issue = matches[0] if matches else None
    changed = bool(report.get("failed") or report.get("changed"))
    if not changed:
        if issue and issue["state"] == "open":
            api("PATCH", repository, "issues/" + str(issue["number"]), {"state": "closed"})
            return "closed"
        return "clean"
    review = "likely upstream; confirm with a full run. Unconfirmed roots fail qualification.\n\n" if report.get("upstream_needs_review") else ""
    body = ISSUE_MARKER + "\n" + review + summary[:55000] + "\n\nFull JSON, Cargo logs and baseline-update proposal are in the workflow artifacts. upstream_needs_review means likely upstream; confirm with a full run, and remains a failing result. No automatic baseline merge."
    if issue:
        prefix = (issue.get("body") or "").split(ISSUE_MARKER, 1)[0]
        api("PATCH", repository, "issues/" + str(issue["number"]), {"state": "open", "body": prefix + body})
        return "updated"
    api("POST", repository, "issues", {"title": ISSUE_TITLE, "body": body, "labels": [ISSUE_LABEL]})
    return "opened"


def watched_paths():
    # Read the actual workflow filter rather than maintaining a second path list.
    # Refuse an unsupported YAML spelling instead of silently missing new paths.
    workflow = (REPO / ".github/workflows/corpus.yml").read_text()
    match = re.search(r"  pull_request:\n    paths:\n((?:      - '[^'\n]+'\n)+)(?=\S)", workflow)
    if not match:
        raise ValueError("unsupported corpus watched-path declaration")
    return re.findall(r"      - '([^']+)'", match[1])


def weekly_unchanged(previous, sha):
    if not re.fullmatch(r"[0-9a-f]{40}", previous or ""):
        return False
    if previous == sha:
        return True
    ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", previous, sha], cwd=REPO, capture_output=True)
    if ancestor.returncode != 0:
        return False
    try:
        paths = watched_paths()
    except ValueError:
        return False
    result = subprocess.run(["git", "diff", "--quiet", previous, sha, "--", *[":(glob)" + p for p in paths]],
                            cwd=REPO, capture_output=True)
    return result.returncode == 0


def release_check(repository, sha, api=github_api, unchanged=weekly_unchanged):
    if not re.fullmatch(r"[0-9a-f]{40}",sha):
        raise ValueError("release corpus gate requires an exact commit")
    endpoint="actions/workflows/corpus.yml/runs?"
    weekly=api("GET",repository,endpoint+"event=schedule&branch=main&per_page=1")["workflow_runs"]
    if (weekly and weekly[0]["status"]=="completed" and weekly[0]["conclusion"]=="success"
            and unchanged(weekly[0].get("head_sha"), sha)):
        return weekly[0]["id"]
    dispatch=api("GET",repository,endpoint+"event=workflow_dispatch&head_sha="+sha+"&per_page=100")["workflow_runs"]
    for run in dispatch:
        if run["head_sha"]==sha and run["status"]=="completed" and run["conclusion"]=="success":
            return run["id"]
    raise ValueError("corpus gate refused: latest weekly must cover this commit with no watched-path changes and pass, or dispatch the full corpus on this release commit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--binary", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--cache", type=Path)
    run.add_argument("--fast", action="store_true")
    run.add_argument("--oracle", action="store_true")
    run.add_argument("--record", action="store_true", help="Propose expected results in output only; never modify committed baselines")
    update = sub.add_parser("refresh")
    update.add_argument("--file", type=Path, default=CORPUS/'top-crates.json')
    update.add_argument("--report", type=Path, required=True)
    update.add_argument("--write", action="store_true")
    tracking = sub.add_parser("track")
    tracking.add_argument("--report",type=Path,required=True)
    tracking.add_argument("--summary",type=Path,required=True)
    tracking.add_argument("--repository",required=True)
    gate = sub.add_parser("release-check")
    gate.add_argument("--repository",required=True)
    gate.add_argument("--sha",required=True)
    args = parser.parse_args()
    if args.command == "run":
        return run_suite(args)
    if args.command == "refresh":
        return refresh(args)
    if args.command == "track":
        report=load(args.report) if args.report.exists() else {"failed":True}
        summary=args.summary.read_text() if args.summary.exists() else "Corpus job produced no report; inspect the failed workflow."
        print(track_report(args.repository,report,summary))
    else:
        print("Corpus release gate passed with run",release_check(args.repository,args.sha))
    return 0


if __name__ == "__main__":
    sys.exit(main())
