"""Reject a release tag that does not match the fnOS application version."""
import argparse
from pathlib import Path
import re

from .build_cli import ROOT, manifest_values


def validate_release_tag(tag: str, manifest: Path) -> str:
    version = manifest_values(manifest.read_bytes()).get('version', '')
    if not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', version):
        raise ValueError('manifest must contain one stable application version')
    if tag != f'v{version}':
        raise ValueError(f'release tag {tag!r} does not match manifest version {version}')
    return version


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--manifest', type=Path, default=ROOT / 'packages/cli/manifest')
    args = parser.parse_args()
    try:
        version = validate_release_tag(args.tag, args.manifest)
    except (ValueError, OSError) as error:
        parser.exit(1, f'error: {error}\n')
    print(f'Release tag matches application version {version}')


if __name__ == '__main__':
    main()
