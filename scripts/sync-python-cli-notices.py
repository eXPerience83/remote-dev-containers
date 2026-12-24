#!/usr/bin/env python3
"""Preserve license closure from the exact Linux wheels in the three CLI graphs."""
import argparse
import email
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
import tomllib
import urllib.request
import urllib.parse
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RELATIVE = Path('third_party/components/python-clis')
NOTICE = 'NOTICES.txt'
NOTICE_NAMES = ('license', 'copying', 'notice', 'authors')
LIMIT = 64 * 1024 * 1024


def require(condition, message="invalid Python CLI notice evidence"):
    if not condition:
        raise ValueError(message)


def validate_wheel_url(url):
    parsed = urllib.parse.urlsplit(url)
    require(parsed.scheme == 'https' and parsed.netloc == 'files.pythonhosted.org'
            and parsed.path.startswith('/packages/') and parsed.path.endswith('.whl')
            and not parsed.query and not parsed.fragment and url == parsed.geturl()
            and re.fullmatch(r'/packages/[a-zA-Z0-9._+/-]+\.whl', parsed.path)
            and '..' not in parsed.path.split('/'), 'unapproved wheel URL')


class WheelRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        validate_wheel_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def download(wheel):
    url = wheel['url']
    validate_wheel_url(url)
    opener = urllib.request.build_opener(WheelRedirects())
    with opener.open(url, timeout=60) as response:
        validate_wheel_url(response.geturl())
        data = response.read(LIMIT + 1)
    require(len(data) <= LIMIT)
    require('sha256:' + digest(data) == wheel['hash'], 'wheel SHA-256 mismatch: ' + filename(wheel))
    return data


def declared_files(wheel):
    # A vendored package can carry its own nested dist-info directory.
    paths = [name for name in wheel.namelist()
             if name.count('/') == 1 and name.endswith('.dist-info/METADATA')]
    require(len(paths) <= 1, 'ambiguous METADATA')
    if not paths:
        return None, set()
    msg = email.message_from_bytes(wheel.read(paths[0]))
    directory = paths[0].removesuffix('METADATA')
    declared = set()
    for name in msg.get_all('License-File', []):
        path = PurePosixPath(name)
        require(name and not path.is_absolute() and '..' not in path.parts and str(path) == name,
                'unsafe License-File')
        candidates = [directory + 'licenses/' + name, directory + name]
        found = [n for n in candidates if n in wheel.namelist()]
        require(len(found) == 1, 'missing or ambiguous declared license file: ' + name)
        declared.add(found[0])
    return msg, declared


def wheel_contents(data, prefix='', depth=0):
    require(depth <= 1)
    result = {}
    with zipfile.ZipFile(io.BytesIO(data)) as wheel:
        entries = wheel.infolist()
        require(len(entries) <= 4096)
        require(sum(e.file_size for e in entries) <= 128 * 1024 * 1024)
        require(len(entries) == len(set(wheel.namelist())), 'duplicate ZIP entry')
        for entry in entries:
            path = PurePosixPath(entry.filename)
            require(not path.is_absolute() and '..' not in path.parts and '\\' not in entry.filename
                    and not any(ord(ch) < 32 for ch in entry.filename)
                    and str(path) == entry.filename.rstrip('/'), 'unsafe ZIP entry')
            require(entry.file_size <= LIMIT)
        msg, declared = declared_files(wheel)
        for entry in entries:
            if entry.is_dir():
                continue
            name = entry.filename
            basename = PurePosixPath(name).name.lower()
            if name in declared or basename.startswith(NOTICE_NAMES):
                content = wheel.read(entry)
                require(content.strip(), 'empty notice')
                require(prefix + name not in result, 'duplicate notice')
                result[prefix + name] = content
            # virtualenv redistributes seed wheels; preserve their notices too.
            if name.endswith('.whl'):
                nested, _ = wheel_contents(wheel.read(entry), prefix + name + '/', depth + 1)
                require(nested, 'missing embedded wheel notices')
                require(result.keys().isdisjoint(nested), 'duplicate embedded notice')
                result.update(nested)
    return result, msg


def licenses(data):
    return wheel_contents(data)[0]


def expected_packages():
    lock = tomllib.loads((ROOT / 'mise.lock').read_text())
    packages = {}
    versions = {}
    for tool in ('ruff', 'pytest', 'pre-commit'):
        ref = lock['tools']['pypi:' + tool][0]['uv']['path']
        graph = tomllib.loads((ROOT / ref / 'uv.lock').read_text())
        for package in graph['package']:
            if package['name'] == 'mise-pypi-tool-environment':
                continue
            key = package['name'] + '-' + package['version']
            require(re.fullmatch(r'[a-z0-9][a-z0-9._+-]*', key)
                    and package['source'] == {'registry': 'https://pypi.org/simple/'}, key)
            name = package['name']
            require(versions.setdefault(name, package['version']) == package['version'],
                    'multiple versions of one package: ' + name)
            wheels = package['wheels']
            selected = [w for w in wheels if w['url'].endswith('none-any.whl') or
                        ('manylinux' in w['url'] and ('x86_64' in w['url'] or 'aarch64' in w['url'])
                         and (package['name'] == 'ruff' or '-cp314-cp314-' in w['url']))]
            require(selected, key)
            for wheel in selected:
                validate_wheel_url(wheel['url'])
                require(re.fullmatch(r'sha256:[a-f0-9]{64}', wheel['hash']), key)
            require(len({filename(w) for w in selected}) == len(selected), key)
            require(key not in packages or packages[key][1] == selected, 'conflicting graphs: ' + key)
            packages[key] = (package, selected)
    return packages


def filename(wheel):
    return wheel['url'].rsplit('/', 1)[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def license_value(metadata):
    return (metadata.get('License-Expression') or metadata.get('License')
            or '; '.join(metadata.get('Classifier', [])))


def header(wheel, member):
    return f'\n===== {filename(wheel)}/{member} =====\n'.encode()


def extract(key, wheel, legacy_blocks=None):
    data = download(wheel)
    members, msg = wheel_contents(data)
    require(msg is not None, 'missing METADATA: ' + key)
    require(any('.whl/' not in name for name in members), 'missing wheel notices: ' + key)
    metadata = {}
    for field in ('License-Expression', 'License'):
        values = msg.get_all(field, [])
        require(len(values) <= 1, 'ambiguous ' + field + ': ' + key)
        if values:
            metadata[field] = values[0]
    classifiers = [c for c in msg.get_all('Classifier', []) if c.startswith('License ::')]
    if classifiers:
        metadata['Classifier'] = classifiers
    if msg.get_all('License-File'):
        metadata['License-File'] = msg.get_all('License-File')
    require(license_value(metadata).strip() and not (
        'License-Expression' in metadata and 'License' in metadata), 'missing or conflicting license: ' + key)
    if legacy_blocks is not None:
        # The old extractor selected by basename, before License-File support.
        legacy_blocks.append(b'\n'.join(header(wheel, name) + members[name]
                                       for name in sorted(members)
                                       if PurePosixPath(name).name.lower().startswith(NOTICE_NAMES)))
    block = b'\n'.join(header(wheel, name) + members[name] for name in sorted(members))
    return {'metadata': metadata, 'members': sorted(members), 'size': len(block), 'sha256': digest(block)}, block


def read_file(path):
    # Only the managed directory, package directory and fixed filenames are writable.
    for parent in (path, *path.parents):
        if parent == ROOT:
            break
        require(not parent.is_symlink(), 'symlink in evidence path: ' + str(parent))
    if not path.exists():
        return None
    require(path.is_file() and path.stat().st_size <= LIMIT, 'invalid evidence file: ' + str(path))
    return path.read_bytes()


def git_environment():
    # Git repository overrides take precedence over cwd, including in hooks.
    return {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}


def check_revision(revision):
    require(revision == 'HEAD' or re.fullmatch(r'[0-9a-f]{40}', revision), 'invalid baseline')


def reviewed_manifest(revision):
    # A working-tree hash is not an independent reference for its own bytes.
    check_revision(revision)
    data = subprocess.check_output(['git', 'show', f'{revision}:{RELATIVE}/manifest.json'],
                                   cwd=ROOT, env=git_environment())
    manifest = json.loads(data)
    require(manifest['schema_version'] == 1, 'unsupported reviewed format')
    return manifest['packages']


def blocks(record, data):
    """Use reviewed offsets, never split on text that can also occur inside a notice."""
    offset = 0
    evidence = record['wheel_evidence']
    require(len(evidence) == len(record['wheels']))
    for wheel, entry in zip(record['wheels'], evidence):
        size = entry['size']
        require(type(size) is int and 0 < size <= LIMIT)
        block = data[offset:offset + size]
        offset += size + 1
        if digest(block) == entry['sha256']:
            members = entry['members']
            require(members and members == sorted(set(members)))
            require(block.startswith(header(wheel, members[0])))
            require(all(header(wheel, member) in block for member in members))
            require(license_value(entry['metadata']) == record['license'])
            yield wheel, entry, block


def validate(manifest, packages, files):
    records = manifest['packages']
    require(manifest['schema_version'] == 1 and set(records) == set(packages))
    for key, (package, wheels) in packages.items():
        record = records[key]
        data = files[key]
        require(data and len(data) <= LIMIT, 'invalid aggregate notice size: ' + key)
        require(record['name'] == package['name'] and record['version'] == package['version']
                and record['wheels'] == wheels and record['license']
                and record['notices'] == {NOTICE: digest(data)}, key)
        if 'wheel_evidence' in record:
            parts = list(blocks(record, data))
            require(len(parts) == len(wheels) and b'\n'.join(p[2] for p in parts) == data, key)
            require(all(p[1]['metadata'] == parts[0][1]['metadata'] for p in parts), key)
        else:
            require(all(b'\n===== ' + filename(w).encode() + b'/' in data for w in wheels), key)


def notice_identity(name):
    # Preserve the embedded distribution and its member paths across version bumps.
    # Only normalize the version in standard wheel and dist-info names.
    def stable(part):
        if part.endswith('.whl') and len(part.split('-')) >= 5:
            return part.split('-', 1)[0] + '.whl'
        if part.endswith('.dist-info') and '-' in part.removesuffix('.dist-info'):
            return part.removesuffix('.dist-info').rsplit('-', 1)[0] + '.dist-info'
        return part
    return tuple(stable(part) for part in PurePosixPath(name).parts)


def platform_identity(wheel):
    # A wheel may advertise several manylinux baselines for one architecture.
    platforms = filename(wheel).removesuffix('.whl').rsplit('-', 1)[-1].split('.')
    if platforms == ['any']:
        return 'any'
    arches = set()
    for platform in platforms:
        match = re.fullmatch(r'manylinux(?:[0-9]+|_[0-9]+_[0-9]+)_(x86_64|aarch64)', platform)
        if not match:
            return None
        arches.add(match[1])
    return arches.pop() if len(arches) == 1 else None


def verify_legacy(key, old, entries, chunks, legacy_blocks):
    # A migration can add declared files, but must reproduce the reviewed
    # aggregate and terms from the very same verified wheels.
    hashes = (digest(b'\n'.join(chunks)), digest(b'\n'.join(legacy_blocks)))
    require(old['notices'] in ({NOTICE: value} for value in hashes)
            and all(license_value(e['metadata']) == old['license'] for e in entries),
            'legacy evidence requires review: ' + key)


def check_delta(key, record, previous):
    # A new attribution is reviewable in the diff. Lost notices and changed
    # license terms require an explicit decision before refreshing the baseline.
    for old in previous.values():
        if old['name'] != record['name']:
            continue
        require(old['license'] == record['license'], 'license change requires review: ' + key)
        prior_entries = old.get('wheel_evidence')
        if prior_entries is None:
            # Only a changed legacy package needs its reviewed predecessor
            # extracted. Bind the recovered member list to the old notice bytes.
            legacy_blocks = []
            extracted = [extract(key, wheel, legacy_blocks) for wheel in old['wheels']]
            prior_entries = [entry for entry, _ in extracted]
            verify_legacy(key, old, prior_entries, [block for _, block in extracted], legacy_blocks)
        matched = set()
        for wheel, entry in zip(record['wheels'], record['wheel_evidence']):
            # Match full tags first. A changed tag needs a unique predecessor
            # on the same architecture, never the union of other wheels.
            tag = filename(wheel).rsplit('-', 3)[-3:]
            candidates = [i for i, w in enumerate(old['wheels'])
                          if filename(w).rsplit('-', 3)[-3:] == tag]
            if not candidates:
                platform = platform_identity(wheel)
                candidates = [i for i, w in enumerate(old['wheels'])
                              if platform and platform_identity(w) == platform]
            require(len(candidates) == 1, 'wheel predecessor requires review: ' + filename(wheel))
            index = candidates[0]
            require(index not in matched, 'ambiguous wheel predecessor: ' + filename(wheel))
            matched.add(index)
            prior = prior_entries[index]
            require(prior['metadata'] == entry['metadata'], 'license metadata change requires review: ' + key)
            members = {notice_identity(n) for n in entry['members']}
            require(all(notice_identity(n) in members for n in prior['members']),
                    'lost notice requires review: ' + key)
        require(len(matched) == len(prior_entries), 'removed wheel requires review: ' + key)


def refresh(key, package, wheels, previous, data, candidate=None):
    old = previous.get(key)
    reusable = {}
    if old:
        require(old['name'] == package['name'] and old['version'] == package['version'], key)
        if 'wheel_evidence' in old:
            # In a PR a changed block can shift the following offsets. Use the
            # validated layout only to locate blocks, then match the base entry.
            reviewed = {filename(w): (w, entry) for w, entry in zip(old['wheels'], old['wheel_evidence'])}
            for w, entry, block in blocks(candidate or old, data or b''):
                if reviewed.get(filename(w)) == (w, entry):
                    reusable[filename(w)] = (w, entry, block)
        elif (not candidate and len(wheels) == 1 and old['wheels'] == wheels
              and data and old['notices'] == {NOTICE: digest(data)}):
            # One reviewed wheel owns the entire legacy file. Multi-wheel records
            # lost earlier metadata and need a one-time extraction of each wheel.
            return old, data

    entries, chunks = [], []
    legacy_blocks = [] if old and 'wheel_evidence' not in old and old['wheels'] == wheels else None
    for wheel in wheels:
        cached = reusable.get(filename(wheel))
        entry, block = cached[1:] if cached and cached[0] == wheel else extract(key, wheel, legacy_blocks)
        entries.append(entry)
        chunks.append(block)
    metadata = entries[0]['metadata']
    require(all(e['metadata'] == metadata for e in entries), 'license metadata differs across wheels: ' + key)
    license_text = license_value(metadata)
    combined = b'\n'.join(chunks)
    record = dict(name=package['name'], version=package['version'], license=license_text,
                  wheels=wheels, notices={NOTICE: digest(combined)}, wheel_evidence=entries)
    if old and old['wheels'] == wheels:
        if 'wheel_evidence' in old:
            require(record == old, 'reviewed metadata contradicts exact wheel: ' + key)
        else:
            verify_legacy(key, old, entries, chunks, legacy_blocks)
            if len(wheels) == 1 and old['notices'] == record['notices']:
                return old, combined
    else:
        check_delta(key, record, previous)
    return record, combined


def publish(target, changes):
    """Stage every replacement before touching the live set. Publish the manifest last."""
    if not changes:
        return
    # A checkout can itself be a mount. Stage next to the files it replaces
    # and reject interrupted staging directories before any later validation.
    # read_file already checked all ancestors, including a missing target.
    target.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(dir=target, prefix='.notice-stage-'))
    applied = []
    created = []
    try:
        for index, content in enumerate(changes.values()):
            if content is not None:
                (staged / str(index)).write_bytes(content)
        for index, (path, content) in enumerate(changes.items()):
            if not path.parent.exists():
                path.parent.mkdir()
                created.append(path.parent)
            backup = staged / f'old-{index}'
            existed = path.exists()
            applied.append((path, backup, existed))
            if existed:
                os.replace(path, backup)
            if content is not None:
                os.replace(staged / str(index), path)
    except BaseException as error:
        # Keep the original error and all remaining backups if rollback fails.
        failed = False
        for path, backup, existed in reversed(applied):
            try:
                if backup.exists():
                    os.replace(backup, path)
                elif not existed:
                    path.unlink(missing_ok=True)
            except OSError as restore_error:
                failed = True
                error.add_note(f'Cannot restore {path}: {restore_error}')
        if failed:
            error.add_note(f'Preserve {staged} and see docs/runtime-locks.md')
        else:
            try:
                for directory in reversed(created):
                    directory.rmdir()
                shutil.rmtree(staged)
            except OSError as cleanup_error:
                error.add_note(f'Cleanup failed: {cleanup_error}. See docs/runtime-locks.md')
        raise

    # All replacements are committed. A cleanup error must never undo them.
    try:
        shutil.rmtree(staged)
    except BaseException as error:
        error.add_note('Python CLI notices committed; preserve staging and see docs/runtime-locks.md')
        raise


def sync(write=False, verify_against=None):
    if verify_against is not None:
        check_revision(verify_against)
    target = ROOT / RELATIVE
    manifest_path = target / 'manifest.json'
    require(not any(target.glob('.notice-stage-*')),
            'interrupted Python CLI notice publication; preserve staging and see docs/runtime-locks.md')
    packages = expected_packages()
    raw = read_file(manifest_path)
    files = {key: read_file(target / key / NOTICE) for key in packages}
    if not write:
        require(raw, 'missing Python CLI manifest')
        manifest = json.loads(raw)
        validate(manifest, packages, files)
        if verify_against is None:
            # Source archives and Docker contexts can check internal integrity
            # offline. In a checkout, also reject changes to reviewed identities.
            if (ROOT / '.git').exists():
                previous = reviewed_manifest('HEAD')
                for key, record in manifest['packages'].items():
                    old = previous.get(key)
                    if old and old['wheels'] == record['wheels']:
                        require(old['license'] == record['license'] and old['notices'] == record['notices']
                                and ('wheel_evidence' not in old or record == old),
                                'evidence differs from committed record: ' + key)
            return

    previous = reviewed_manifest(verify_against or 'HEAD')
    records = {}
    refreshed = {}
    for key, (package, wheels) in sorted(packages.items()):
        candidate = manifest['packages'][key] if verify_against is not None else None
        if candidate and 'wheel_evidence' not in candidate:
            candidate = None
        records[key], refreshed[key] = refresh(key, package, wheels, previous, files[key], candidate)
    result = {'schema_version': 1, 'packages': records}
    validate(result, packages, refreshed)
    changes = {target / key / NOTICE: data for key, data in refreshed.items() if data != files[key]}
    for key in previous.keys() - records.keys():
        require(re.fullmatch(r'[a-z0-9][a-z0-9._+-]*', key), 'invalid retired package')
        path = target / key / NOTICE
        data = read_file(path)
        if data is not None:
            require(previous[key]['notices'] == {NOTICE: digest(data)}, 'unrecognized retired notice: ' + key)
            changes[path] = None
    if not raw or json.loads(raw) != result:
        changes[manifest_path] = (json.dumps(result, indent=2) + '\n').encode()
        require(len(changes[manifest_path]) <= LIMIT, 'oversized Python CLI manifest')
    if verify_against is not None:
        require(not changes, 'Python CLI evidence differs from reviewed base or verified wheels')
    else:
        publish(target, changes)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write', action='store_true')
    mode.add_argument('--verify-against', metavar='BASE_SHA')
    args = parser.parse_args()
    sync(args.write, args.verify_against)
    print('Python CLI wheel/license closure: OK')


if __name__ == '__main__':
    main()
