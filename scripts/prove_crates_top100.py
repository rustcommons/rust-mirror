#!/usr/bin/env python3
"""Historical MVP qualification: frozen metadata, real Cargo, verified CDN archives."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from corpus import bundle, corpus, digest
from corpus_transport import MetadataFixture, shard, valid_path

REPO = Path(__file__).resolve().parents[1]


class FrozenOnly:
    def get(self, path):
        raise AssertionError("historical qualification must not query the live index: " + path)


def frozen_inputs(root=REPO):
    document = corpus(root / "tests/corpus/frozen-top100.json")
    source = document["source"]
    fixture = root / "tests/fixtures/crates-top100-20261113.json"
    snapshot = root / "tests/corpus/inputs/frozen-top100-20261113.json.gz"
    if digest(fixture.read_bytes()) != source["fixture_sha256"]:
        raise ValueError("frozen root fixture hash mismatch")
    if digest(snapshot.read_bytes()) != source["index_bundle_sha256"]:
        raise ValueError("frozen index bundle hash mismatch")
    files = bundle(snapshot)
    if not all(valid_path(path) for path in files):
        raise ValueError("invalid frozen sparse path")
    return source, files


def invoke(command, output):
    result = subprocess.run(list(map(str, command)), cwd=REPO, text=True,
                            stdout=subprocess.PIPE, timeout=1200)
    output.write_text(result.stdout)
    result.check_returncode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", type=Path, required=True)
    parser.add_argument("--oracle-driver", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--plan-only", action="store_true", help="Local historical planning smoke check; no Cargo or archives")
    args = parser.parse_args()
    if not args.plan_only and os.environ.get("GITHUB_ACTIONS") != "true":
        parser.error("real Cargo qualification is CI-only; use --plan-only locally")
    source, files = frozen_inputs()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    catalog, plan_file = work / "top100.toml", work / "top100-plan.json"
    invoke([sys.executable, REPO / "scripts/prepare_crates_top100.py", "--output", catalog], work / "top100-catalog.stdout")
    with MetadataFixture(FrozenOnly()).serve() as fixture:
        fixture.override = files
        with catalog.open("a") as stream:
            stream.write('\n[network]\nproxy_mode="manual"\nproxy_url=' + json.dumps(fixture.base)
                         + '\nextra_ca_file=' + json.dumps(str(fixture.ca)) + '\n')
        invoke([args.driver.resolve(), "plan", catalog, plan_file], work / "top100-preview.json")
        plan = json.loads(plan_file.read_text())
        assert len(plan["roots"]) == source["cargo_roots"] == 100
        assert len(plan["versions"]) == source["native_versions"] == 186
        assert len(fixture.observed) == len(plan["observations"])
        for observation in plan["observations"]:
            path = shard(observation["name"])
            assert fixture.observed[path] == observation["sha256"] == digest(files[path])
            assert observation["bytes"] == len(files[path])
        assert not fixture.archive_requests and not fixture.errors
        evidence = dict(index_mode="frozen", fixture_sha256=source["fixture_sha256"],
                        index_bundle_sha256=source["index_bundle_sha256"], roots=100, versions=186,
                        planning_archive_requests=fixture.archive_requests, plan_only=args.plan_only)
        if not args.plan_only:
            cache, oracle = work / "top100-frozen-index", work / "crates-top100"
            for path, data in files.items():
                file = cache / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(data)
            invoke([sys.executable, REPO / "scripts/check_crates_phase0.py", "--driver", args.oracle_driver.resolve(),
                    "--work", oracle, "--cache", cache, "--offline-index", "--roots",
                    REPO / "tests/fixtures/crates-top100-20261113.json", "--frozen-plan", plan_file],
                   work / "top100-cargo.stdout")
            report = json.loads((oracle / "conformance.json").read_text())
            assert report["index_mode"] == "frozen" and len(report["roots"]) == 100
            assert report["native_versions"] == report["cargo_union_versions"] == 186
            assert not report["native_only"] and not report["cargo_only"] and not report["archive_requests"]
            invoke([args.driver.resolve(), "fetch", plan_file, work / "top100-run", plan["plan_id"]], work / "top100-fetch.json")
            output = work / "top100-archive-overfetch.json"
            invoke([sys.executable, REPO / "scripts/check_crates_archive_overfetch.py", "--mirror", work / "top100-run/mirror",
                    "--conformance", oracle, "--output", output], work / "top100-archive.stdout")
            measured = json.loads(output.read_text())
            assert measured["native_archive_bytes"] == measured["cargo_union_archive_bytes"] == source["measured_archive_bytes"]
            assert measured["extra_archive_bytes"] == 0
            evidence["verified_archive_bytes"] = measured["native_archive_bytes"]
        assert not fixture.archive_requests and not fixture.errors
    (work / "top100-frozen-replay.json").write_text(json.dumps(evidence, indent=2) + '\n')
    print(json.dumps(evidence))


if __name__ == "__main__":
    main()
