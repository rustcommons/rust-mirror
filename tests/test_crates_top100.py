import contextlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import check_crates_phase0 as oracle
import prove_crates_top100 as proof
from corpus_transport import MetadataFixture


class FrozenTop100(unittest.TestCase):
    def test_committed_snapshot_keeps_original_yank_observation(self):
        source, files = proof.frozen_inputs()
        rows = [json.loads(line) for line in files['pi/n-/pin-project-lite'].splitlines()]
        row = next(r for r in rows if r['vers'] == '0.2.17')
        self.assertFalse(row.get('yanked', False))
        self.assertEqual(source['cargo_roots'], 100)
        self.assertEqual(source['native_versions'], 186)

    def test_frozen_metadata_cache_miss_never_calls_live_index(self):
        with tempfile.TemporaryDirectory() as directory:
            opener = Mock()
            opener.open.return_value = io.BytesIO(b'{}\n')
            with self.assertRaises(FileNotFoundError):
                oracle.full_index(Path(directory), '1/x', opener, offline=True)
            opener.open.assert_not_called()
            self.assertFalse((Path(directory) / '1/x').exists())

    def test_frozen_cache_serves_exact_original_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / '1').mkdir()
            data = b'{"name":"x","yanked":false}\n'
            (cache / '1/x').write_bytes(data)
            opener = Mock()
            self.assertEqual(oracle.full_index(cache, '1/x', opener, offline=True), data)
            opener.open.assert_not_called()

    def test_cache_refuses_noncanonical_and_absolute_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            secret = root / 'secret'
            secret.write_bytes(b'outside cache')
            cache = root / 'cache'
            cache.mkdir()
            opener = Mock()
            for path in [str(secret.resolve()), '../secret', '1/../secret', '1\\x', '3/X/X']:
                with self.subTest(path=path), self.assertRaises(ValueError):
                    oracle.full_index(cache, path, opener, offline=True)
            opener.open.assert_not_called()

    def test_cache_refuses_symlink_to_sibling_with_same_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache, sibling = root / 'cache', root / 'cache-other'
            cache.mkdir()
            sibling.mkdir()
            (sibling / 'x').write_bytes(b'outside cache')
            try:
                (cache / '1').symlink_to(sibling, target_is_directory=True)
            except OSError as error:
                self.skipTest('directory symlinks unavailable: ' + str(error))
            opener = Mock()
            with self.assertRaisesRegex(ValueError, 'leaves cache'):
                oracle.full_index(cache, '1/x', opener, offline=True)
            opener.open.assert_not_called()

    def test_live_mode_still_fetches_and_caches_missing_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            opener = Mock()
            opener.open.return_value = io.BytesIO(b'{}\n')
            self.assertEqual(oracle.full_index(Path(directory), '1/x', opener), b'{}\n')
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, 'https://index.crates.io/1/x')
            self.assertEqual((Path(directory) / '1/x').read_bytes(), b'{}\n')

    def test_offline_oracle_requires_a_frozen_plan_and_explicit_cache(self):
        with patch.object(sys, 'argv', ['oracle', '--driver', 'unused', '--work', 'unused', '--offline-index']), \
             contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as result:
                oracle.main()
            self.assertEqual(result.exception.code, 2)

    def test_native_frozen_fixture_miss_cannot_fall_back_upstream(self):
        fixture = MetadataFixture(proof.FrozenOnly())
        fixture.override = {'1/x': b'{}\n'}
        with self.assertRaises(FileNotFoundError):
            fixture.full('1/y')

    def test_tampered_frozen_inputs_fail_before_planning(self):
        for changed in ['tests/fixtures/crates-top100-20261113.json',
                        'tests/corpus/inputs/frozen-top100-20261113.json.gz']:
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                for name in ['tests/corpus/frozen-top100.json',
                             'tests/fixtures/crates-top100-20261113.json',
                             'tests/corpus/inputs/frozen-top100-20261113.json.gz']:
                    dest = root / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(proof.REPO / name, dest)
                with (root / changed).open('ab') as stream:
                    stream.write(b' ')
                with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                    proof.frozen_inputs(root)

    def test_cargo_and_archive_qualification_remains_ci_only(self):
        with patch.dict('os.environ', {'GITHUB_ACTIONS':'false'}), \
             patch.object(sys, 'argv', ['proof', '--driver', 'unused', '--oracle-driver', 'unused', '--work', 'unused']), \
             patch.object(proof, 'invoke') as invoke, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as result:
                proof.main()
            self.assertEqual(result.exception.code, 2)
            invoke.assert_not_called()


if __name__ == '__main__':
    unittest.main()
