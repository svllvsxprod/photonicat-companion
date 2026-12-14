"""Build a small, offline update from the current and two published payloads."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = 'mobile/assets/setup/payload.tar.gz'


def load(payload):
    with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
        spec = json.load(archive.extractfile('manifest.json'))
        files = {k: archive.extractfile('payload/' + k).read() for k in spec['files']}
    if {k: hashlib.sha256(v).hexdigest() for k, v in files.items()} != spec['files']:
        raise ValueError('Invalid payload')
    return spec, files


def build():
    spec, files = load((ROOT / PAYLOAD).read_bytes())
    old = {}
    changed = set()
    for tag in ('v0.7.6-beta.1', 'v0.7.7-beta.1'):
        data = subprocess.check_output(['git', 'show', tag + ':' + PAYLOAD], cwd=ROOT)
        before, _ = load(data)
        old[tag[1:]] = before['files']
        changed.update(k for k, v in spec['files'].items() if before['files'].get(k) != v)
    if any(not (k.endswith(('.py', '.nft')) or k == 'etc/init.d/photonicat-extra-wifi') for k in changed):
        raise ValueError('Unexpected upgrade, review changes')
    dest = ROOT / 'releases/private' / spec['version']
    dest.mkdir(exist_ok=True, parents=True)
    path = dest / ('Photonicat-' + spec['version'].split('-')[0] + '-Router.pyz')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr('__main__.py', (ROOT / 'tools/router_update.py').read_bytes())
        bundle.writestr('update.json', json.dumps(dict(target=spec, old=old), sort_keys=True))
        for k in sorted(changed):
            bundle.writestr('code/' + k, files[k])
    print(path)


if __name__ == '__main__':
    build()
