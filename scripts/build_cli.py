"""Build the offline fnOS CLI package using pinned official release inputs."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import struct
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
APP_ID = 'cn.timandes.fnos.rclone'
LOCK = ROOT / 'upstream/rclone-linux-amd64.lock.json'
TOOL_LOCK = ROOT / 'upstream/fnpack.lock.json'


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked_input(inputs: Path, artifact: dict) -> Path:
    name = artifact['filename']
    if Path(name).name != name or name in ('', '.', '..'):
        raise ValueError('invalid input filename')
    path = inputs / name
    if path.is_symlink() or not path.is_file() or sha256(path.read_bytes()) != artifact['sha256']:
        raise ValueError(f'SHA-256 mismatch: {name}')
    return path


def safe_name(name: str) -> str:
    # fnpack prefixes its inner app paths with ./.
    while name.startswith('./'):
        name = name[2:]
    name = name.rstrip('/')
    if name in ('', '.'):
        return ''
    if '\\' in name or name.startswith('/') or any(p in ('', '.', '..') for p in name.split('/')):
        raise ValueError(f'unsafe archive path: {name}')
    return name


def read_tar(data: bytes, strict_directories: bool = False) -> dict:
    result = {}
    seen = set()
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
        for member in archive:
            name = safe_name(member.name)
            if name in seen or not (member.isfile() or member.isdir()):
                raise ValueError(f'duplicate or special archive member: {name}')
            seen.add(name)
            if member.isdir() and strict_directories and (member.mode & 0o7777) != 0o755:
                raise ValueError(f'unsafe FPK directory mode: {name}')
            if member.isfile():
                if not name:
                    raise ValueError('empty archive filename')
                result[name] = (archive.extractfile(member).read(), member.mode & 0o7777)
    return result


def check_elf(data: bytes) -> None:
    if len(data) < 64 or data[:7] != b'\x7fELF\x02\x01\x01':
        raise ValueError('expected 64-bit little-endian ELF')
    kind, machine, version = struct.unpack_from('<HHI', data, 16)
    if machine != 62 or kind not in (2, 3) or version != 1:
        raise ValueError('expected Linux x86-64 ELF executable')
    offset = struct.unpack_from('<Q', data, 32)[0]
    ehsize, entsize, count = struct.unpack_from('<HHH', data, 52)
    if ehsize != 64 or (count and (entsize != 56 or offset < 64 or offset + count * entsize > len(data))):
        raise ValueError('invalid ELF program headers')
    for i in range(count):
        if struct.unpack_from('<I', data, offset + i * entsize)[0] in (2, 3):
            raise ValueError('ELF requires dynamic loading; static release required')


def prepare(inputs: Path, destination: Path, lock: dict) -> Path:
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    artifacts = lock['artifacts']
    paths = {kind: checked_input(inputs, item) for kind, item in artifacts.items()}
    sums = paths['checksums'].read_text()
    for kind in ('binary', 'vendor'):
        entry = artifacts[kind]
        matches = re.findall(r'^([0-9a-f]{64}) [ *]' + re.escape(entry['filename']) + r'$', sums, re.M)
        if matches != [entry['sha256']]:
            raise ValueError(f'upstream checksum missing or inconsistent: {kind}')
    prefix = f"rclone-v{lock['version']}-linux-amd64/"
    files = {}
    seen = set()
    with zipfile.ZipFile(paths['binary']) as archive:
        for member in archive.infolist():
            name = safe_name(member.filename)
            mode = member.external_attr >> 16
            if name in seen or stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise ValueError(f'duplicate or special ZIP member: {name}')
            seen.add(name)
            if not (name + '/').startswith(prefix):
                raise ValueError('ZIP release directory differs from locked version')
            if member.is_dir():
                continue
            relative = name[len(prefix):]
            if '/' in relative:
                raise ValueError('unexpected nested ZIP member')
            data = archive.read(member)
            if relative == 'rclone':
                check_elf(data)
                files['bin/rclone'] = (data, 0o755)
            else:
                files['share/doc/rclone/' + relative] = (data, 0o644)
    if 'bin/rclone' not in files:
        raise ValueError('ZIP lacks rclone ELF')
    vendor = read_tar(paths['vendor'].read_bytes())
    notices = {name: value for name, value in vendor.items()
               if PurePosixPath(name).name.lower().startswith(('license', 'licence', 'copying', 'notice', 'copyright'))}
    if not notices:
        raise ValueError('vendor archive lacks license notices')
    for name, (data, _) in notices.items():
        if not name.startswith('vendor/'):
            raise ValueError('unexpected vendor license path')
        files['licenses/' + name] = (data, 0o644)
    files['licenses/rclone-COPYING'] = (paths['license'].read_bytes(), 0o644)
    files['licenses/Go-LICENSE'] = (paths['go_license'].read_bytes(), 0o644)
    provenance = {'version': lock['version'], 'artifacts': artifacts,
                  'binary_sha256': sha256(files['bin/rclone'][0])}
    files['third-party/upstream.json'] = ((json.dumps(provenance, indent=2) + '\n').encode(), 0o644)
    # All archive parsing completes before creating any persistent output.
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='rclone-stage-', dir=destination.parent) as temporary:
        stage = Path(temporary) / 'stage'
        shutil.copytree(ROOT / 'packages/cli', stage)
        for name, (data, mode) in files.items():
            target = stage / 'app' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(mode)
        for script in (stage / 'cmd').iterdir():
            script.chmod(0o755)
        # Signing callers protect private material with umask 077. Payload
        # directories must remain traversable by the users invoking the CLI.
        for directory in [stage] + [p for p in stage.rglob('*') if p.is_dir()]:
            directory.chmod(0o755)
        stage.rename(destination)
    return destination


def tree_files(directory: Path) -> dict:
    result = {}
    for path in directory.rglob('*'):
        if path.is_symlink():
            raise ValueError(f'unexpected stage symlink: {path}')
        if path.is_file():
            result[path.relative_to(directory).as_posix()] = (path.read_bytes(), path.stat().st_mode & 0o7777)
    return result


def manifest_values(data: bytes) -> dict:
    result = {}
    for line in data.decode().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        if key in result:
            raise ValueError('duplicate manifest field')
        result[key] = value.strip()
    return result


def verify_fpk(fpk: Path, stage: Path, signed: bool = False) -> None:
    outer = read_tar(fpk.read_bytes(), strict_directories=True)
    signature_names = {'META-INF/' + name for name in ('signature.json', 'checksums.json', 'developer.crt')}
    if signed:
        if not all(name in outer and outer[name][0] for name in signature_names):
            raise ValueError('signed output lacks native fnpack signature records')
        for name in signature_names:
            del outer[name]
    expected = tree_files(stage)
    app = {name[4:]: value for name, value in expected.items() if name.startswith('app/')}
    app.update({name: value for name, value in expected.items() if name.startswith('config/')})
    expected = {name: value for name, value in expected.items() if not name.startswith('app/')}
    if set(outer) != set(expected) | {'app.tgz'}:
        raise ValueError('FPK outer file set differs from stage')
    app_data, _ = outer.pop('app.tgz')
    if read_tar(app_data, strict_directories=True) != app:
        raise ValueError('FPK app contents or modes differ from stage')
    actual_manifest, mode = outer.pop('manifest')
    wanted_manifest, wanted_mode = expected.pop('manifest')
    actual = manifest_values(actual_manifest)
    wanted = manifest_values(wanted_manifest)
    if actual.pop('checksum', '') != hashlib.md5(app_data).hexdigest():
        raise ValueError('FPK manifest checksum differs from app.tgz')
    for key in ('desktop_uidir', 'desktop_applaunchname'):
        if key not in wanted and actual.get(key) == '':
            actual.pop(key)
    if actual != wanted or mode != wanted_mode or outer != expected:
        raise ValueError('FPK manifest or lifecycle/configuration differs from stage')


def fetch(inputs: Path, artifacts: list) -> None:
    inputs.mkdir(parents=True, exist_ok=True)
    for artifact in artifacts:
        target = inputs / artifact['filename']
        if target.exists() or target.is_symlink():
            checked_input(inputs, artifact)
            continue
        if not artifact['url'].startswith('https://'):
            raise ValueError('only HTTPS download URLs are allowed')
        print(f"Downloading {artifact['filename']} from {artifact['url']}", flush=True)
        with tempfile.TemporaryDirectory(dir=inputs) as temporary:
            path = Path(temporary) / artifact['filename']
            # The upstream CDN rejects the generic Python-urllib User-Agent.
            request = urllib.request.Request(artifact['url'], headers={
                'User-Agent': 'fnos-rclone/0.1.0 (+https://github.com/Timandes/fnos-rclone)',
            })
            with urllib.request.urlopen(request, timeout=120) as response, path.open('wb') as output:
                shutil.copyfileobj(response, output)
            checked_input(Path(temporary), artifact)
            path.rename(target)
        print(f"Verified {artifact['filename']}")


def tool_artifact() -> dict:
    system = platform.system().lower()
    machine = {'x86_64': 'amd64', 'arm64': 'arm64', 'aarch64': 'arm64'}.get(platform.machine())
    target = f'{system}-{machine}'
    lock = json.loads(TOOL_LOCK.read_text())
    for artifact in lock['artifacts']:
        if artifact['target'] == target:
            return artifact
    raise ValueError(f'unsupported build host: {target}')


def build_fpk(inputs: Path, output: Path, lock: dict, key: Path = None, cert: Path = None) -> Path:
    if bool(key) != bool(cert):
        raise ValueError('--key and --cert must be supplied together')
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    tool = checked_input(inputs, tool_artifact())
    tool.chmod(0o755)
    # Keep intermediate and final output on the same filesystem; only publish verified files.
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='rclone-build-', dir=output.parent) as temporary:
        stage = prepare(inputs, Path(temporary) / 'stage', lock)
        command = [str(tool.resolve()), 'build']
        if key:
            command += ['--key', str(key.resolve()), '--cert', str(cert.resolve())]
        else:
            command += ['--nosign']
        # Do not print raw fnpack logs: signing failures may contain sensitive material.
        # fnpack creates its own outer-package staging directories. Set only
        # the child's umask; existing private key files retain their 0600 mode.
        result = subprocess.run(command, cwd=stage, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, umask=0o022)
        fpk = stage / f'{APP_ID}.fpk'
        if result.returncode or not fpk.is_file() or not fpk.stat().st_size:
            raise ValueError('fnpack did not produce FPK; raw tool output withheld')
        fpk_data = fpk.read_bytes()
        fpk.unlink()  # It is output, not an expected input in the stage tree.
        package = Path(temporary) / fpk.name
        package.write_bytes(fpk_data)
        verify_fpk(package, stage, signed=bool(key))
        ready = Path(temporary) / 'ready'
        ready.mkdir()
        shutil.copy2(package, ready / package.name)
        (ready / (package.name + '.sha256')).write_text(f'{sha256(fpk_data)}  {package.name}\n')
        ready.rename(output)
    return output / f'{APP_ID}.fpk'


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('fetch', 'prepare', 'build', 'verify'):
        command = sub.add_parser(action)
        command.add_argument('--inputs', type=Path, default=ROOT / 'inputs')
        if action == 'prepare':
            command.add_argument('--destination', type=Path, required=True)
        elif action == 'build':
            command.add_argument('--output', type=Path, required=True)
            command.add_argument('--key', type=Path)
            command.add_argument('--cert', type=Path)
        elif action == 'verify':
            command.add_argument('fpk', type=Path)
            command.add_argument('--signed', action='store_true')
    args = parser.parse_args()
    lock = json.loads(LOCK.read_text())
    try:
        if args.action == 'fetch':
            fetch(args.inputs, list(lock['artifacts'].values()) + [tool_artifact()])
        elif args.action == 'prepare':
            print(prepare(args.inputs, args.destination, lock))
        elif args.action == 'build':
            print(build_fpk(args.inputs, args.output, lock, args.key, args.cert))
        else:
            with tempfile.TemporaryDirectory() as temporary:
                stage = prepare(args.inputs, Path(temporary) / 'stage', lock)
                verify_fpk(args.fpk, stage, args.signed)
            print('FPK contents verified' + ('; signature records present (not cryptographic verification)' if args.signed else ''))
    except (ValueError, OSError, zipfile.BadZipFile, tarfile.TarError) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
