import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
import router_update as update


class UpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / 'root').mkdir()
        self.script = 'opt/photonicat-companion/companion.py'
        files = {'tmp/sysinfo/board_name': b'ariaboard,photonicat2',
                 'etc/photonicat-companion/key': b'demo-key',
                 update.META: b'{"version":"0.7.7-beta.1"}',
                 update.KEEP: b'/etc/demo\n', self.script: b'old=True'}
        for name, data in files.items():
            p = self.root / name
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(data)
        (self.root / update.EXTRA).parent.mkdir(exist_ok=True)
        def digest(data):
            return hashlib.sha256(data).hexdigest()
        changed = {self.script: b'new=True', update.EXTRA: b'# init'}
        manifest = {'old': {'0.7.7-beta.1': {self.script: digest(files[self.script])}},
                    'target': {'files': {k: digest(v) for k, v in changed.items()},
                               'executables': [update.EXTRA], 'version': '0.8.0-beta.1'}}
        self.bundle = zipfile.ZipFile(io.BytesIO(), 'w')
        self.addCleanup(self.bundle.close)
        for name, data in changed.items():
            self.bundle.writestr('code/' + name, data)
        self.bundle.writestr('update.json', json.dumps(manifest))

    def test_key_and_repeat(self):
        calls = []
        for _ in range(2):
            update.apply(self.root, update.verify(self.root, self.bundle), lambda: calls.append(1))
        self.assertEqual(calls, [1])
        self.assertEqual((self.root / 'etc/photonicat-companion/key').read_bytes(), b'demo-key')
        self.assertEqual((self.root / self.script).read_bytes(), b'new=True')
        self.assertTrue((self.root / update.KEEP).read_text().startswith('/etc/demo\n'))

    def test_modified(self):
        (self.root / self.script).write_bytes(b'custom=True')
        with self.assertRaises(ValueError):
            update.verify(self.root, self.bundle)

    def test_failed_start(self):
        attempts = []
        def start():
            attempts.append(1)
            if len(attempts) == 1:
                raise RuntimeError('offline')
        with self.assertRaises(RuntimeError):
            update.apply(self.root, update.verify(self.root, self.bundle), start)
        self.assertEqual(attempts, [1, 1])
        self.assertEqual((self.root / self.script).read_bytes(), b'old=True')
        self.assertFalse((self.root / update.EXTRA).exists())
        self.assertEqual((self.root / update.KEEP).read_text(), '/etc/demo\n')
