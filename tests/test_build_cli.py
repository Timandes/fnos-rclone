"""Exercise packaging boundaries with synthetic, non-executable upstream fixtures."""
import copy
import hashlib
import io
import json
import os
import shlex
from pathlib import Path
import struct
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

try:
    from scripts import build_cli as build
except ImportError:
    build = None


def elf(machine=62, dynamic=False):
    header = bytearray(64 + (56 if dynamic else 0))
    header[:7] = b'\x7fELF\x02\x01\x01'
    struct.pack_into('<HHI', header, 16, 2, machine, 1)
    struct.pack_into('<Q', header, 32, 64 if dynamic else 0)
    struct.pack_into('<HHH', header, 52, 64, 56, int(dynamic))
    if dynamic:
        struct.pack_into('<I', header, 64, 3)  # PT_INTERP
    return bytes(header)


def tar_bytes(entries):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w:gz') as archive:
        for name, data, mode in entries:
            info = tarfile.TarInfo(name)
            info.mode = mode
            if data is None:
                info.type = tarfile.SYMTYPE
                info.linkname = '/tmp/outside'
                archive.addfile(info)
            else:
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
    return out.getvalue()


class PackagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.inputs = self.root / 'inputs'
        self.inputs.mkdir()
        self.stage = self.root / 'stage'
        self.binary = elf()
        self.prefix = 'rclone-v1.76.0-linux-amd64/'
        self.lock = {'version': '1.76.0', 'artifacts': {}}
        self.write_zip()
        self.write_vendor([('vendor/example.org/lib/LICENSE', b'dependency notice', 0o644)])
        self.add_input('license', 'rclone-COPYING', b'MIT license\nCopyright test\n')
        self.add_input('go_license', 'go-LICENSE', b'Go BSD license')
        self.write_sums()

    def add_input(self, kind, filename, data):
        (self.inputs / filename).write_bytes(data)
        self.lock['artifacts'][kind] = {
            'filename': filename, 'url': 'https://example.invalid/' + filename,
            'sha256': hashlib.sha256(data).hexdigest(),
        }

    def write_zip(self, extra=(), binary=None):
        out = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(out, 'w') as archive:
                archive.writestr(self.prefix + 'rclone', self.binary if binary is None else binary)
                archive.writestr(self.prefix + 'rclone.1', b'manual')
                archive.writestr(self.prefix + 'README.txt', b'upstream documentation')
                for name, data in extra:
                    archive.writestr(name, data)
        self.add_input('binary', 'rclone-v1.76.0-linux-amd64.zip', out.getvalue())

    def write_vendor(self, entries):
        self.add_input('vendor', 'rclone-v1.76.0-vendor.tar.gz', tar_bytes(entries))

    def write_sums(self):
        lines = [f"{self.lock['artifacts'][k]['sha256']}  {self.lock['artifacts'][k]['filename']}"
                 for k in ('binary', 'vendor')]
        self.add_input('checksums', 'SHA256SUMS', ('\n'.join(lines) + '\n').encode())

    def prepare(self):
        self.assertIsNotNone(build, 'packaging implementation is missing')
        return build.prepare(self.inputs, self.stage, self.lock)

    def test_prepares_original_binary_not_wrapper_and_preserves_notices(self):
        self.prepare()
        self.assertEqual((self.stage / 'app/bin/rclone').read_bytes(), self.binary)
        self.assertEqual((self.stage / 'app/bin/rclone').stat().st_mode & 0o777, 0o755)
        self.assertEqual((self.stage / 'app/licenses/vendor/example.org/lib/LICENSE').read_bytes(), b'dependency notice')
        self.assertEqual((self.stage / 'app/licenses/rclone-COPYING').read_bytes(), b'MIT license\nCopyright test\n')
        self.assertEqual((self.stage / 'app/licenses/Go-LICENSE').read_bytes(), b'Go BSD license')
        resource = json.loads((self.stage / 'config/resource').read_text())
        self.assertEqual(resource, {'usr-local-linker': {'bin': ['bin/rclone']}})
        self.assertEqual(json.loads((self.stage / 'config/privilege').read_text()), {'defaults': {'run-as': 'package'}})
        for action, code in [('start', 0), ('stop', 0), ('status', 3), ('invalid', 1)]:
            self.assertEqual(subprocess.run([str(self.stage / 'cmd/main'), action]).returncode, code)

    def test_corrupted_input_fails_without_stage(self):
        (self.inputs / 'rclone-v1.76.0-linux-amd64.zip').write_bytes(b'corrupted')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            self.prepare()
        self.assertFalse(self.stage.exists())

    def test_refuses_existing_destination_without_touching_it(self):
        self.stage.mkdir()
        marker = self.stage / 'keep'
        marker.write_text('keep')
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual(marker.read_text(), 'keep')

    def test_rejects_non_x86_64_and_dynamic_elf(self):
        for binary in (elf(machine=183), elf(dynamic=True), b'#!/bin/sh\n', elf()[:30]):
            with self.subTest(binary=binary[:20]):
                self.write_zip(binary=binary)
                self.write_sums()
                with self.assertRaisesRegex(ValueError, 'ELF'):
                    self.prepare()
                self.assertFalse(self.stage.exists())

    def test_zip_traversal_duplicate_and_symlink_rejected(self):
        link = zipfile.ZipInfo(self.prefix + 'link')
        link.create_system = 3
        link.external_attr = 0o120777 << 16
        for extra in ([('../escaped', b'evil')], [(self.prefix + 'rclone', b'evil')], [(link, b'/tmp/outside')]):
            with self.subTest(extra=extra):
                self.write_zip(extra)
                self.write_sums()
                with self.assertRaises(ValueError):
                    self.prepare()
                self.assertFalse(self.stage.exists())
                self.assertFalse((self.root / 'escaped').exists())

    def test_vendor_traversal_duplicate_and_symlink_rejected(self):
        for entries in ([('../escaped', b'evil', 0o644)], [('vendor/a/LICENSE', b'a', 0o644)] * 2,
                        [('vendor/a/LICENSE', None, 0o777)]):
            with self.subTest(entries=entries):
                self.write_vendor(entries)
                self.write_sums()
                with self.assertRaises(ValueError):
                    self.prepare()
                self.assertFalse(self.stage.exists())

    def test_checksums_must_name_the_locked_artifacts(self):
        self.add_input('checksums', 'SHA256SUMS', b'0' * 64 + b'  wrong.zip\n')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            self.prepare()

    def test_missing_vendor_license_refused(self):
        self.write_vendor([('vendor/a/main.go', b'package a', 0o644)])
        self.write_sums()
        with self.assertRaisesRegex(ValueError, 'license'):
            self.prepare()

    def make_fpk(self, change=None, signed=False):
        self.prepare()
        app = [(str(p.relative_to(self.stage / 'app')), p.read_bytes(), p.stat().st_mode & 0o777)
               for p in (self.stage / 'app').rglob('*') if p.is_file()]
        # Official fnpack includes config in app.tgz as well as the outer FPK.
        app += [('config/' + p.name, p.read_bytes(), p.stat().st_mode & 0o777)
                for p in (self.stage / 'config').iterdir()]
        outer = [(str(p.relative_to(self.stage)), p.read_bytes(), p.stat().st_mode & 0o777)
                 for p in self.stage.rglob('*') if p.is_file() and 'app' not in p.relative_to(self.stage).parts[:1]]
        if change:
            change(app, outer)
        app_data = tar_bytes(app)
        outer = [(name, data + ('checksum=' + hashlib.md5(app_data).hexdigest() + '\n').encode(), mode)
                 if name == 'manifest' else (name, data, mode) for name, data, mode in outer]
        if signed:
            outer += [('META-INF/' + name, b'fixture signing record', 0o644)
                      for name in ('signature.json', 'checksums.json', 'developer.crt')]
        path = self.root / 'test.fpk'
        path.write_bytes(tar_bytes(outer + [('app.tgz', app_data, 0o644)]))
        return path

    def test_fpk_roundtrip(self):
        fpk = self.make_fpk()
        build.verify_fpk(fpk, self.stage)

    def test_fpk_rejects_replaced_binary_extra_file_and_manifest_change(self):
        changes = [
            lambda app, outer: app.append(('extra', b'extra', 0o644)),
            lambda app, outer: app.__setitem__(next(i for i, e in enumerate(app) if e[0] == 'bin/rclone'), ('bin/rclone', b'changed', 0o755)),
            lambda app, outer: outer.__setitem__(next(i for i, e in enumerate(outer) if e[0] == 'manifest'), ('manifest', b'appname=wrong\n', 0o644)),
            lambda app, outer: outer.append(('unexpected', b'extra', 0o644)),
        ]
        for change in changes:
            with self.subTest(change=change):
                if self.stage.exists():
                    import shutil
                    shutil.rmtree(self.stage)
                fpk = self.make_fpk(change)
                with self.assertRaises(ValueError):
                    build.verify_fpk(fpk, self.stage)

    def test_fpk_refuses_missing_or_empty_signature_records(self):
        fpk = self.make_fpk()
        with self.assertRaisesRegex(ValueError, 'signature'):
            build.verify_fpk(fpk, self.stage, signed=True)
        import shutil
        shutil.rmtree(self.stage)
        fpk = self.make_fpk(signed=True)
        build.verify_fpk(fpk, self.stage, signed=True)
        with self.assertRaises(ValueError):
            build.verify_fpk(fpk, self.stage, signed=False)

    def test_tar_cannot_hide_files_by_path_normalization(self):
        self.assertIsNotNone(build)
        for entries in ([('x', b'a', 0o644), ('./x', b'b', 0o644)], [('a/../x', b'a', 0o644)], [('/x', b'a', 0o644)]):
            with self.subTest(entries=entries):
                with self.assertRaises(ValueError):
                    build.read_tar(tar_bytes(entries))

    def test_success_exit_without_output_is_rejected(self):
        self.assertIsNotNone(build)
        self.add_input('fake_tool', 'fake-fnpack', b'#!/bin/sh\nexit 0\n')
        tool = self.lock['artifacts'].pop('fake_tool')
        with patch.object(build, 'tool_artifact', return_value=tool):
            with self.assertRaisesRegex(ValueError, 'fnpack did not produce FPK'):
                build.build_fpk(self.inputs, self.root / 'output', self.lock)
        self.assertFalse((self.root / 'output').exists())

    def test_private_signing_umask_does_not_make_payload_inaccessible(self):
        previous = os.umask(0o077)
        try:
            self.prepare()
        finally:
            os.umask(previous)
        for directory in [self.stage] + [p for p in self.stage.rglob('*') if p.is_dir()]:
            self.assertEqual(directory.stat().st_mode & 0o777, 0o755, str(directory))

    def test_fpk_rejects_inaccessible_directory_modes(self):
        fpk = self.make_fpk()
        outer = build.read_tar(fpk.read_bytes())
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode='w:gz') as archive:
            for name, (content, mode) in outer.items():
                info = tarfile.TarInfo(name)
                info.mode, info.size = mode, len(content)
                archive.addfile(info, io.BytesIO(content))
            directory = tarfile.TarInfo('cmd')
            directory.type, directory.mode = tarfile.DIRTYPE, 0o700
            archive.addfile(directory)
        fpk.write_bytes(data.getvalue())
        with self.assertRaisesRegex(ValueError, 'directory mode'):
            build.verify_fpk(fpk, self.stage)

    def test_fnpack_gets_public_package_umask_without_changing_parent(self):
        probe = self.root / 'fnpack-created-file'
        script = '#!/bin/sh\nprintf public > ' + shlex.quote(str(probe)) + '\n'
        self.add_input('fake_tool', 'fake-fnpack', script.encode())
        tool = self.lock['artifacts'].pop('fake_tool')
        previous = os.umask(0o077)
        try:
            with patch.object(build, 'tool_artifact', return_value=tool):
                with self.assertRaisesRegex(ValueError, 'fnpack did not produce FPK'):
                    build.build_fpk(self.inputs, self.root / 'output', self.lock)
            self.assertEqual(os.umask(0o077), 0o077)
        finally:
            os.umask(previous)
        self.assertEqual(probe.stat().st_mode & 0o777, 0o644)


if __name__ == '__main__':
    unittest.main()
