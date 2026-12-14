"""In-place update for stock Companion installs. Run the release pyz on the router."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

META = 'etc/photonicat-companion/installation.json'
KEEP = 'etc/sysupgrade.conf'
SERVICE = '/etc/init.d/photonicat-companion'
EXTRA = 'etc/init.d/photonicat-extra-wifi'


def verify(root, bundle):
    if (root / 'tmp/sysinfo/board_name').read_text().strip() != 'ariaboard,photonicat2':
        raise ValueError('Unsupported board')
    doc = json.loads(bundle.read('update.json'))
    new = doc['target']
    record = json.loads((root / META).read_bytes())
    if record['version'] == new['version']:
        print('Already installed')
        return {}
    old = doc['old'].get(record['version'])
    if not old or not (root / 'etc/photonicat-companion/key').is_file():
        raise ValueError('Requires a standard Companion 0.7.6 or 0.7.7 installation')
    # 0.7.7 shipped with 0.7.6 in installation.json. Match a complete
    # published manifest, never a mix of individual accepted hashes.
    candidates = list(doc['old'].values())
    changes = {}
    for name, sha in new['files'].items():
        dest = root / name
        if dest.resolve() != dest or dest.is_symlink():
            raise ValueError('Unexpected link ' + name)
        if any(name in manifest for manifest in candidates):
            digest = hashlib.sha256(dest.read_bytes()).hexdigest() if dest.is_file() else None
            candidates = [manifest for manifest in candidates if manifest.get(name) == digest]
            if not candidates:
                raise ValueError('Missing or customized file ' + name)
            if digest == sha:
                continue
        elif dest.exists():
            raise ValueError('Already in use ' + name)
        data = bundle.read('code/' + name)
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError('Invalid file ' + name)
        if name.endswith('.py'):
            compile(data, name, 'exec')
        changes[name] = (data, 0o755 if name in new['executables'] else 0o644)
    for name in (META, KEEP):
        if (root / name).resolve() != root / name or not (root / name).is_file():
            raise ValueError('Unexpected metadata ' + name)
    saved = (root / KEEP).read_text().splitlines()
    for item in ('/' + EXTRA, '/etc/rc.d/S19photonicat-extra-wifi', '/etc/rc.d/K88photonicat-extra-wifi'):
        if item not in saved:
            saved.append(item)
    record['version'] = new['version']
    changes[KEEP] = (('\n'.join(saved) + '\n').encode(), stat.S_IMODE((root / KEEP).stat().st_mode))
    changes[META] = (json.dumps(record).encode(), 0o600)
    print('Verified for', new['version'])
    return changes


def replace(path, data, mode):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def restart():
    subprocess.run([SERVICE, 'restart'], check=True, timeout=30)
    for _ in range(20):
        time.sleep(1)
        try:
            with socket.create_connection(('127.0.0.1', 24862), timeout=1):
                return
        except OSError:
            pass
    raise RuntimeError('Companion listener did not start')


def apply(root, changes, reload_service):
    if not changes:
        return
    backup = Path(tempfile.mkdtemp(prefix='photonicat-update-', dir=root / 'root'))
    print('Backup:', backup, flush=True)
    original = {}
    for name in changes:
        path = root / name
        if path.exists():
            copy = backup / name
            copy.parent.mkdir(parents=True, exist_ok=True)
            original[name] = (path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
            replace(copy, *original[name])
    (backup / 'added.json').write_text(json.dumps(sorted(changes.keys() - original.keys())))
    written = []
    try:
        for name, content in changes.items():
            replace(root / name, *content)
            written.append(name)
        reload_service()
    except BaseException:
        for name in reversed(written):
            if name in original:
                replace(root / name, *original[name])
            else:
                (root / name).unlink(missing_ok=True)
        if written:
            reload_service()
        raise
    print('Companion updated')


def main():
    if sys.argv[1:] not in (['--check'], ['--apply']) or os.geteuid() != 0:
        raise SystemExit('Use python3 Router.pyz --check or --apply as root on Photonicat 2')
    os.umask(0o077)
    with open('/var/run/photonicat-update.lock', 'a') as lock, zipfile.ZipFile(sys.argv[0]) as bundle:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        changes = verify(Path('/'), bundle)
        if sys.argv[1] == '--apply':
            apply(Path('/'), changes, restart)


if __name__ == '__main__':
    main()
