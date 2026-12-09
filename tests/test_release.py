import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

try:
    from scripts import check_release
except ImportError:
    check_release = None


class ReleaseVersionTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(check_release, 'release version validation is missing')
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.manifest = Path(self.temporary.name) / 'manifest'
        self.manifest.write_text('appname=cn.timandes.fnos.rclone\nversion=0.1.0\n')

    def test_matching_stable_tag_accepts_manifest_version(self):
        self.assertEqual(check_release.validate_release_tag('v0.1.0', self.manifest), '0.1.0')

    def test_wrong_version_missing_prefix_and_prerelease_are_rejected(self):
        for tag in ('v0.1.1', '0.1.0', 'v0.1', 'v0.1.0-rc.1', 'v0.1.0\n', 'v0.1.0; echo invalid'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                check_release.validate_release_tag(tag, self.manifest)

    def test_missing_or_ambiguous_manifest_version_is_rejected(self):
        for text in ('appname=cn.timandes.fnos.rclone\n', 'version=0.1.0\nversion=0.1.1\n'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.manifest.write_text(text)
                check_release.validate_release_tag('v0.1.0', self.manifest)

    def test_cli_stops_on_version_mismatch(self):
        result = subprocess.run([sys.executable, '-m', 'scripts.check_release', '--tag', 'v0.2.0',
                                 '--manifest', str(self.manifest)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('v0.2.0', result.stderr)
        self.assertIn('0.1.0', result.stderr)


if __name__ == '__main__':
    unittest.main()
