#!/usr/bin/env python3
"""Offline wheel/license closure regressions, including embedded seed licenses."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import subprocess
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('cli_notices', ROOT / 'scripts/sync-python-cli-notices.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def archive(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as wheel:
        for name, content in files.items():
            wheel.writestr(name, content)
    return output.getvalue()


class Notices(unittest.TestCase):
    def test_wheel_and_redirect_origins_fail_closed(self):
        module.validate_wheel_url('https://files.pythonhosted.org/packages/a/test.whl')
        for url in ('http://files.pythonhosted.org/packages/a/test.whl',
                    'https://files.pythonhosted.org.evil.test/packages/a/test.whl',
                    'https://files.pythonhosted.org@evil.test/packages/a/test.whl',
                    'https://files.pythonhosted.org/packages/a/test.whl?token=x',
                    'https://example.org/test.whl'):
            with self.assertRaises(ValueError):
                module.validate_wheel_url(url)
            with self.assertRaises(ValueError):
                module.WheelRedirects().redirect_request(None, None, 302, '', {}, url)

    def test_embedded_seed_license_exact_bytes(self):
        data = archive({'pkg.dist-info/licenses/': b'', 'pkg.dist-info/licenses/LICENSE': b'own\r\n',
                        'embed/seed.whl': archive({'seed.dist-info/LICENSE': b'seed\n'})})
        self.assertEqual(module.licenses(data), {'pkg.dist-info/licenses/LICENSE': b'own\r\n',
                         'embed/seed.whl/seed.dist-info/LICENSE': b'seed\n'})

    def test_declared_license_files_including_seeds(self):
        meta = b'License-File: legal/MIT.txt\n'
        files = {'pkg.dist-info/METADATA': meta, 'pkg.dist-info/licenses/legal/MIT.txt': b'terms\r\n'}
        data = archive({**files, 'seed.whl': archive(files)})
        self.assertEqual(module.licenses(data), {
            'pkg.dist-info/licenses/legal/MIT.txt': b'terms\r\n',
            'seed.whl/pkg.dist-info/licenses/legal/MIT.txt': b'terms\r\n'})
        for name in ('../LICENSE', '/LICENSE', 'missing.txt'):
            with self.assertRaises(ValueError):
                module.licenses(archive({'pkg.dist-info/METADATA': ('License-File: ' + name).encode(),
                                         'LICENSE': b'other'}))

    def test_vendored_seed_metadata_does_not_compete_with_owner(self):
        seed = {'seed.dist-info/METADATA': b'License-File: terms.txt',
                'seed.dist-info/licenses/terms.txt': b'own',
                'vendor/sub.dist-info/METADATA': b'License-Expression: BSD',
                'vendor/sub.dist-info/licenses/LICENSE': b'vendored'}
        self.assertEqual(module.licenses(archive({'seed.whl': archive(seed)})), {
            'seed.whl/seed.dist-info/licenses/terms.txt': b'own',
            'seed.whl/vendor/sub.dist-info/licenses/LICENSE': b'vendored'})
        seed['other.dist-info/METADATA'] = b'License-Expression: MIT'
        with self.assertRaisesRegex(ValueError, 'ambiguous METADATA'):
            module.licenses(archive({'seed.whl': archive(seed)}))

    def test_zip_traversal_and_recursive_nesting_rejected(self):
        with self.assertRaises(ValueError):
            module.licenses(archive({'../LICENSE': b'bad'}))
        with self.assertRaises(ValueError):
            module.licenses(archive({'seed.whl': archive({'nested.whl': archive({'LICENSE': b'bad'})})}))

    def fixture(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        shutil.copy2(ROOT / 'mise.lock', root / 'mise.lock')
        shutil.copytree(ROOT / '.mise', root / '.mise')
        target = root / 'third_party/components/python-clis'
        shutil.copytree(ROOT / 'third_party/components/python-clis', target)
        return root, target

    def check(self, root):
        with patch.object(module, 'ROOT', root), patch.object(sys, 'argv', ['sync-python-cli-notices']), \
                patch.object(module.urllib.request, 'build_opener', side_effect=AssertionError('passive network')):
            module.main()

    def test_explicit_empty_base_is_not_an_offline_check(self):
        with patch.object(sys, 'argv', ['sync-python-cli-notices', '--verify-against', '']), \
                self.assertRaisesRegex(ValueError, 'invalid baseline'):
            module.main()

    def test_real_evidence_check_is_offline(self):
        root, _ = self.fixture()
        self.check(root)

    def test_real_noop_does_not_download_or_rewrite(self):
        root, target = self.fixture()
        # Model the checked-in inventory as the reviewed base, independently
        # of the caller's current branch and uncommitted changes.
        def git(*args):
            subprocess.run(['git', *args], cwd=root, check=True, env=module.git_environment())

        git('init', '-q')
        git('add', 'third_party')
        git('-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid',
            'commit', '-qm', 'reviewed')
        before = {p: p.stat().st_mtime_ns for p in target.rglob('*')}
        with patch.object(module, 'ROOT', root), \
                patch.object(module.urllib.request, 'build_opener', side_effect=AssertionError('network')), \
                patch.object(module, 'download', side_effect=AssertionError('download')):
            module.sync(write=True)
            module.sync(write=True)
        self.assertEqual({p: p.stat().st_mtime_ns for p in target.rglob('*')}, before)

    def test_multiple_versions_fail_before_predecessor_selection(self):
        root, _ = self.fixture()
        graph = next((root / '.mise/locks').rglob('uv.lock'))
        text = graph.read_text()
        package = next(part for part in text.split('[[package]]')
                       if 'wheels = [' in part and 'mise-pypi-tool-environment' not in part)
        graph.write_text(text + '\n[[package]]' + package.replace(
            next(line for line in package.splitlines() if line.startswith('version = ')),
            'version = "99.0.0"'))
        with patch.object(module, 'ROOT', root), self.assertRaisesRegex(ValueError, 'multiple versions'):
            module.expected_packages()

    def test_tampered_missing_and_symlinked_notices_rejected(self):
        for kind in ('tampered', 'missing', 'symlink'):
            root, target = self.fixture()
            manifest = json.loads((target / 'manifest.json').read_text())
            key, record = next(iter(manifest['packages'].items()))
            name = next(iter(record['notices']))
            path = target / key / name
            if kind == 'tampered':
                path.write_bytes(b'tampered')
            elif kind == 'missing':
                path.unlink()
            else:
                original = root / 'notice'
                path.rename(original)
                path.symlink_to(original)
            with self.assertRaises(ValueError):
                self.check(root)

    def test_graph_origin_fails_offline(self):
        for old, new in (('https://pypi.org/simple/', 'https://other.invalid/simple/'),
                         ('https://files.pythonhosted.org/', 'https://other.invalid/')):
            root, _ = self.fixture()
            graph = next((root / '.mise/locks').glob('pypi-ruff/*/uv.lock'))
            graph.write_text(graph.read_text().replace(old, new))
            with self.assertRaises(ValueError):
                self.check(root)

    def test_wheel_record_mismatch_rejected(self):
        root, target = self.fixture()
        path = target / 'manifest.json'
        manifest = json.loads(path.read_text())
        next(iter(manifest['packages'].values()))['wheels'][0]['hash'] = 'sha256:' + '0' * 64
        path.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            self.check(root)


class Incremental(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.target = self.root / module.RELATIVE
        self.target.mkdir(parents=True)
        self.manifest = self.target / 'manifest.json'
        self.enterContext(patch.object(module, 'ROOT', self.root))
        self.wheels = {}
        self.calls = []
        self.enterContext(patch.object(module.urllib.request, 'build_opener', self.opener))
        self.packages = {}
        self.enterContext(patch.object(module, 'expected_packages', return_value=self.packages))
        self.a = self.wheel('a', 'arm')
        self.b = self.wheel('a', 'x86')
        self.c = self.wheel('b', 'any')
        self.packages.update({'a-1': ({'name': 'a', 'version': '1'}, [self.a, self.b]),
                              'b-1': ({'name': 'b', 'version': '1'}, [self.c])})
        self.git('init', '-q')
        self.manifest.write_text('{"schema_version":1,"packages":{}}')
        self.commit()
        module.sync(write=True)
        self.commit()
        self.calls.clear()

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.root, text=True, env=module.git_environment()).strip()

    def commit(self):
        self.git('add', '.')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid',
                 'commit', '-qm', 'reviewed')
        self.base = self.git('rev-parse', 'HEAD')

    def wheel(self, name, tag, *, version='1', meta='License-Expression: MIT', **files):
        tag = {'arm': 'cp314-cp314-manylinux_2_17_aarch64',
               'x86': 'cp314-cp314-manylinux_2_17_x86_64'}.get(tag, tag)
        data = archive({f'{name}-{version}.dist-info/METADATA': meta.encode(),
                        'LICENSE': b'original\r\n', **files})
        url = f'https://files.pythonhosted.org/packages/x/{name}-{version}-{tag}.whl'
        self.wheels[url] = data
        return {'url': url, 'hash': 'sha256:' + hashlib.sha256(data).hexdigest()}

    def opener(self, *args):
        def open_wheel(url, timeout):
            self.calls.append(url)
            response = io.BytesIO(self.wheels[url])
            response.geturl = lambda: url
            return response
        return SimpleNamespace(open=open_wheel)

    def notice(self, key='a-1'):
        return self.target / key / 'NOTICES.txt'

    def snapshot(self):
        return {p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino)
                for p in self.target.rglob('*') if p.is_file()}

    def test_git_overrides_cannot_redirect_reviewed_base(self):
        before = self.snapshot()
        with patch.dict(os.environ, GIT_DIR=str(self.root / 'other.git'),
                        GIT_WORK_TREE=str(self.root / 'other')):
            module.sync(write=True)
            module.sync(verify_against=self.base)
        self.assertEqual(self.calls, [])
        self.assertEqual(before, self.snapshot())

    def test_missing_managed_directory_is_rebuilt(self):
        expected = {p: p.read_bytes() for p in self.snapshot()}
        shutil.rmtree(self.target)
        module.sync(write=True)
        self.assertEqual(expected, {p: p.read_bytes() for p in self.snapshot()})
        module.sync()

    def test_removed_wheel_requires_review(self):
        before = self.snapshot()
        self.packages['a-1'][1].pop()
        with self.assertRaisesRegex(ValueError, 'removed wheel requires review'):
            module.sync(write=True)
        self.assertEqual(self.calls, [])
        self.assertEqual(before, self.snapshot())

    def test_isolated_version_and_retirement(self):
        before = self.snapshot()
        unrelated = self.notice('b-1').with_name('keep.txt')
        unrelated.write_bytes(b'other')
        updated = self.wheel('b', 'any', version='2', NOTICE=b'new author')
        del self.packages['b-1']
        self.packages['b-2'] = ({'name': 'b', 'version': '2'}, [updated])
        module.sync(write=True)
        self.assertEqual(self.calls, [updated['url']])
        self.assertFalse(self.notice('b-1').exists())
        self.assertEqual(unrelated.read_bytes(), b'other')
        self.assertIn(b'new author', self.notice('b-2').read_bytes())
        self.assertEqual(self.snapshot()[self.notice()], before[self.notice()])
        module.sync()
        self.commit()
        before = self.snapshot()
        module.sync(write=True)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.calls, [updated['url']])

    def test_single_wheel_delta_and_exact_reuse(self):
        before = self.notice().read_bytes()
        new = self.wheel('a', 'arm', NOTICE=b'added\r\n')
        self.packages['a-1'][1][0] = new
        module.sync(write=True)
        self.assertEqual(self.calls, [new['url']])
        self.assertIn(b'added\r\n', self.notice().read_bytes())
        second = b'\n===== ' + module.filename(self.b).encode()
        self.assertTrue(self.notice().read_bytes().endswith(before[before.index(second):]))
        self.calls.clear()
        module.sync(verify_against=self.base)
        self.assertEqual(self.calls, [new['url']])

    def test_same_notice_changed_url_and_hash(self):
        old = self.snapshot()
        moved = dict(self.b, url=self.b['url'].replace('/x/', '/y/'))
        self.wheels[moved['url']] = self.wheels[self.b['url']]
        self.packages['a-1'][1][1] = moved
        module.sync(write=True)
        self.assertEqual(self.calls, [moved['url']])
        self.assertEqual(self.snapshot()[self.notice()], old[self.notice()])
        self.packages['a-1'][1][1] = dict(moved, hash='sha256:' + '0' * 64)
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            module.sync(write=True)
        self.assertEqual(self.calls, [moved['url']] * 2)

    def test_metadata_and_notice_loss_fail_before_publication(self):
        before = self.snapshot()
        for meta in ('License-Expression: GPL-3.0-only', 'License: MIT',
                     'License-Expression: MIT\nClassifier: License :: Another',
                     'License-Expression: MIT\nLicense: GPL', 'License-File: NOTICE', ''):
            with self.subTest(meta=meta):
                self.packages['a-1'][1][1] = self.wheel('a', 'x86', meta=meta)
                with self.assertRaises(ValueError):
                    module.sync(write=True)
                self.assertEqual(self.snapshot(), before)
        self.packages['a-1'][1][1] = self.b
        self.packages['b-1'][1][0] = self.wheel('b', 'any', NOTICE=b'attribution')
        module.sync(write=True)
        self.commit()
        self.packages['b-1'][1][0] = self.wheel('b', 'any', other=b'changed')
        with self.assertRaisesRegex(ValueError, 'lost notice'):
            module.sync(write=True)

    def test_corruption_and_missing(self):
        original = self.notice().read_bytes()
        self.notice().write_bytes(original.replace(b'original', b'badbytes', 1))
        module.sync(write=True)
        self.assertEqual(self.calls, [self.a['url']])
        self.assertEqual(self.notice().read_bytes(), original)
        self.notice().unlink()
        self.calls.clear()
        module.sync(write=True)
        self.assertEqual(self.calls, [self.a['url'], self.b['url']])
        self.assertEqual(self.notice().read_bytes(), original)

    def test_forged_hashes_and_metadata_do_not_authorize_reuse(self):
        original = self.notice().read_bytes()
        forged = original.replace(b'original', b'badbytes', 1)
        self.notice().write_bytes(forged)
        manifest = json.loads(self.manifest.read_text())
        record = manifest['packages']['a-1']
        record['notices']['NOTICES.txt'] = module.digest(forged)
        block = record['wheel_evidence'][0]
        block['sha256'] = module.digest(forged[:block['size']])
        self.manifest.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, 'committed record'):
            module.sync()
        with self.assertRaisesRegex(ValueError, 'reviewed base'):
            module.sync(verify_against=self.base)
        self.assertEqual(self.notice().read_bytes(), forged)
        self.calls.clear()
        module.sync(write=True)
        self.assertEqual(self.calls, [self.a['url']])
        self.assertEqual(self.notice().read_bytes(), original)
        self.assertEqual(json.loads(self.manifest.read_text())['packages']['a-1']['license'], 'MIT')

    def test_unreviewed_new_identity_requires_verified_bytes(self):
        self.packages['b-1'][1][0] = self.wheel('b', 'any', NOTICE=b'new author')
        module.sync(write=True)
        candidate = json.loads(self.manifest.read_text())
        record = candidate['packages']['b-1']
        record['license'] = 'GPL'
        record['wheel_evidence'][0]['metadata']['License-Expression'] = 'GPL'
        self.manifest.write_text(json.dumps(candidate))
        self.commit()
        self.calls.clear()
        with self.assertRaisesRegex(ValueError, 'reviewed base'):
            module.sync(verify_against=self.git('rev-parse', 'HEAD^'))
        self.assertEqual(self.calls, [self.c['url']])

    def test_legacy_multi_requires_each_wheel_once(self):
        manifest = json.loads(self.manifest.read_text())
        for record in manifest['packages'].values():
            del record['wheel_evidence']
        self.manifest.write_text(json.dumps(manifest))
        self.commit()
        before = self.snapshot()
        module.sync(write=True)
        self.assertEqual(self.calls, [self.a['url'], self.b['url']])
        for path in (self.notice(), self.notice('b-1')):
            self.assertEqual(self.snapshot()[path], before[path])
        self.commit()
        module.sync(write=True)
        self.assertEqual(len(self.calls), 2)

    def test_legacy_recovery_adds_declared_file_without_losing_reviewed_bytes(self):
        wheel = self.wheel('b', 'any', meta='License-Expression: MIT\nLicense-File: terms.txt',
                           **{'b-1.dist-info/licenses/terms.txt': b'additional'})
        self.packages['b-1'][1][0] = wheel
        manifest = json.loads(self.manifest.read_text())
        old = manifest['packages']['b-1']
        old['wheels'] = [wheel]
        del old['wheel_evidence']
        legacy = module.header(wheel, 'LICENSE') + b'original\r\n'
        old['notices'] = {module.NOTICE: module.digest(legacy)}
        self.notice('b-1').write_bytes(legacy)
        self.manifest.write_text(json.dumps(manifest))
        self.commit()
        self.calls.clear()
        module.sync(write=True)
        self.assertEqual(self.calls, [])
        self.notice('b-1').unlink()
        module.sync(write=True)
        self.assertEqual(self.calls, [wheel['url']])
        self.assertIn(b'additional', self.notice('b-1').read_bytes())
        module.sync(verify_against=self.base)
        self.commit()
        self.calls.clear()
        module.sync(write=True)
        self.assertEqual(self.calls, [])

    def test_changed_legacy_seed_requires_continuity(self):
        original = self.wheel('b', 'any', **{'embed/seed.whl': archive(
            {'seed.dist-info/NOTICE': b'author', 'seed.dist-info/LICENSE': b'original'})})
        self.packages['b-1'][1][0] = original
        module.sync(write=True)
        manifest = json.loads(self.manifest.read_text())
        del manifest['packages']['b-1']['wheel_evidence']
        self.manifest.write_text(json.dumps(manifest))
        self.commit()
        self.calls.clear()
        before = self.snapshot()
        changed = self.wheel('b', 'any', version='2', **{'embed/seed.whl': archive(
            {'seed.dist-info/LICENSE': b'original'})})
        del self.packages['b-1']
        self.packages['b-2'] = ({'name': 'b', 'version': '2'}, [changed])
        with self.assertRaisesRegex(ValueError, 'lost notice'):
            module.sync(write=True)
        self.assertEqual(self.calls, [changed['url'], original['url']])
        self.assertEqual(self.snapshot(), before)

    def test_nested_notice_delta(self):
        for text in (b'seed\r\n', b'new seed\n'):
            nested = archive({'seed.dist-info/NOTICE': text})
            self.packages['b-1'][1][0] = self.wheel('b', 'any', **{'embed/seed.whl': nested})
            module.sync(write=True)
            self.assertIn(b'embed/seed.whl/seed.dist-info/NOTICE =====\n' + text,
                          self.notice('b-1').read_bytes())
            self.commit()
            module.sync(write=True)
        self.assertEqual(self.calls, [self.c['url']] * 2)

    def test_nested_notice_cannot_be_substituted_by_same_basename(self):
        def seed(package, version):
            return {f'embed/{package}-{version}-py3-none-any.whl':
                    archive({f'{package}-{version}.dist-info/LICENSE': b'original'})}
        for version in ('1', '2'):
            self.packages['b-1'][1][0] = self.wheel('b', 'any', **seed('pip', version))
            module.sync(write=True)
            self.commit()
        self.packages['b-1'][1][0] = self.wheel('b', 'any', **seed('other', '2'))
        with self.assertRaisesRegex(ValueError, 'lost notice'):
            module.sync(write=True)

    def test_aggregate_limit_rejects_candidate_before_publication(self):
        before = self.snapshot()
        self.packages['a-1'][1][0] = self.wheel('a', 'arm', NOTICE=b'x' * 4000)
        self.packages['a-1'][1][1] = self.wheel('a', 'x86', NOTICE=b'y' * 4000)
        with patch.object(module, 'LIMIT', 6000):
            with self.assertRaisesRegex(ValueError, 'aggregate notice size'):
                module.sync(write=True)
            self.assertEqual(self.snapshot(), before)
            self.packages['a-1'][1][:] = [self.a, self.b]
            module.sync()

    def test_platform_change_preserves_per_architecture_review(self):
        second = 'cp314-cp314-manylinux_2_28_x86_64'
        self.packages['a-1'][1][:] = [self.wheel('a', 'arm', **{'other/NOTICE': b'two'}),
                                      self.wheel('a', 'x86', NOTICE=b'one')]
        module.sync(write=True)
        self.commit()
        before = self.snapshot()
        self.packages['a-1'][1][1] = self.wheel('a', second)
        with self.assertRaisesRegex(ValueError, 'lost notice'):
            module.sync(write=True)
        self.assertEqual(self.snapshot(), before)
        for index, tag in enumerate(('arm', second)):
            self.packages['a-1'][1][index] = self.wheel(
                'a', tag, meta='License: MIT', **{'other/NOTICE' if index == 0 else 'NOTICE': b'changed'})
        with self.assertRaisesRegex(ValueError, 'license metadata change'):
            module.sync(write=True)
        self.packages['a-1'][1][0] = self.wheel('a', 'arm', **{'other/NOTICE': b'two'})
        self.packages['a-1'][1][1] = self.wheel('a', second, NOTICE=b'one')
        module.sync(write=True)
        module.sync(verify_against=self.base)
        self.packages['a-1'][1][1] = self.wheel('a', 'cp314-cp314-manylinux_2_28_ppc64le')
        with self.assertRaisesRegex(ValueError, 'predecessor requires review'):
            module.sync(write=True)

    def test_stages_locally_and_rejects_interrupted_scratch(self):
        self.packages['a-1'][1][0] = self.wheel('a', 'arm', NOTICE=b'new')
        with patch.object(module.tempfile, 'tempdir', str(self.root / 'absent')):
            module.sync(write=True)
        self.assertFalse(list(self.target.glob('.notice-stage-*')))
        (self.target / '.notice-stage-interrupted').mkdir()
        for write in (False, True):
            with self.assertRaisesRegex(ValueError, 'interrupted'):
                module.sync(write=write)

    def test_interrupted_cleanup_preserves_committed_set_and_recovery(self):
        self.packages['a-1'][1][0] = self.wheel('a', 'arm', NOTICE=b'new')
        with patch.object(module.shutil, 'rmtree', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt) as raised:
                module.sync(write=True)
        self.assertIn('committed', raised.exception.__notes__[0])
        self.assertIn(b'new', self.notice().read_bytes())
        stage, = self.target.glob('.notice-stage-*')
        self.assertTrue((stage / 'old-0').is_file())
        with self.assertRaisesRegex(ValueError, 'interrupted'):
            module.sync()
        stage.rename(self.root / 'saved-backups')
        module.sync(verify_against=self.base)
        self.assertTrue((self.root / 'saved-backups/old-0').is_file())

    def test_interruption_after_backup_preserves_original(self):
        before = self.snapshot()
        self.packages['a-1'][1][0] = self.wheel('a', 'arm', NOTICE=b'new')
        replace = module.os.replace

        def interrupt(source, destination):
            replace(source, destination)
            if source == self.notice():
                self.assertEqual(destination.parent.parent, self.target)
                raise KeyboardInterrupt

        with patch.object(module.os, 'replace', side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                module.sync(write=True)
        self.assertEqual(before, self.snapshot())

    def test_failure_after_first_extraction_or_during_publication(self):
        before = self.snapshot()
        self.packages['a-1'][1][0] = self.wheel('a', 'arm', NOTICE=b'new')
        self.packages['b-1'][1][0] = self.wheel('b', 'any', **{'../LICENSE': b'bad'})
        with self.assertRaisesRegex(ValueError, 'unsafe ZIP'):
            module.sync(write=True)
        self.assertEqual(self.snapshot(), before)
        self.packages['b-1'][1][0] = self.c
        self.wheels[self.c['url']] = b'wrong artifact'
        self.notice('b-1').unlink()
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            module.sync(write=True)
        self.assertEqual(self.snapshot()[self.notice()], before[self.notice()])
        self.notice('b-1').write_bytes(before[self.notice('b-1')][0])
        before = self.snapshot()
        replace = module.os.replace

        def fail_manifest(source, destination):
            if destination == self.manifest and not source.name.startswith('old-'):
                raise OSError('disk error')
            replace(source, destination)

        with patch.object(module.os, 'replace', side_effect=fail_manifest):
            with self.assertRaisesRegex(OSError, 'disk error'):
                module.sync(write=True)
        self.assertEqual(self.snapshot(), before)

    def test_failed_restore_preserves_backups_and_continues(self):
        before = self.snapshot()
        self.packages['a-1'][1][0] = self.wheel('a', 'arm', NOTICE=b'new')
        self.packages['b-1'][1][0] = self.wheel('b', 'any', NOTICE=b'new')
        replace = module.os.replace

        def fail_twice(source, destination):
            if destination == self.manifest and not source.name.startswith('old-'):
                raise OSError('publication failed')
            if destination == self.notice('b-1') and source.name.startswith('old-'):
                raise OSError('restore failed')
            replace(source, destination)

        with patch.object(module.os, 'replace', side_effect=fail_twice):
            with self.assertRaisesRegex(OSError, 'publication failed') as raised:
                module.sync(write=True)
        stage, = self.target.glob('.notice-stage-*')
        self.assertIn(str(stage), raised.exception.__notes__[-1])
        self.assertEqual((stage / 'old-1').read_bytes(), before[self.notice('b-1')][0])
        self.assertEqual(self.notice().read_bytes(), before[self.notice()][0])
        self.assertEqual(self.manifest.read_bytes(), before[self.manifest][0])

    def test_symlink_parent_and_manifest_are_rejected(self):
        for path in (self.notice().parent, self.manifest):
            original = self.root / 'original'
            path.rename(original)
            path.symlink_to(original)
            with self.assertRaisesRegex(ValueError, 'symlink'):
                module.sync(write=True)
            path.unlink()
            original.rename(path)


if __name__ == '__main__':
    unittest.main()
