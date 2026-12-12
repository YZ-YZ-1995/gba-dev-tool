import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/releases'))
import edition_release


class EditionReleaseTests(unittest.TestCase):
    def test_verified_stage_checks_each_edition_and_the_standard_build(self):
        with TemporaryDirectory() as directory, patch.object(edition_release, 'ARTIFACTS', Path(directory)):
            root = edition_release.release_directory(108)
            root.mkdir()
            reports = {edition: {'status': 'pass', 'rom_sha256': edition}
                       for edition in edition_release.EDITIONS}
            proof = root / 'proof.json'
            proof.write_text(json.dumps({'status': 'pass', 'editions': reports}), encoding='utf-8')
            build = root / f'{edition_release.ROM_NAME}.build.json'
            build.write_text(json.dumps({'output_sha256': 'standard', 'validation': []}), encoding='utf-8')

            with patch.object(edition_release, 'checked', side_effect=lambda path, digest: digest.encode()) as checked:
                images = edition_release.verified_stage(108, proof.name)
                self.assertEqual(images, {edition: edition.encode() for edition in reports})
                self.assertEqual(checked.call_count, len(reports))
                for edition, (_, filename) in edition_release.EDITIONS.items():
                    checked.assert_any_call(root / filename.replace('（next103）', '（next108）'), edition)

            reports['modifier']['status'] = 'fail'
            proof.write_text(json.dumps({'status': 'pass', 'editions': reports}), encoding='utf-8')
            with patch.object(edition_release, 'checked') as checked:
                with self.assertRaisesRegex(ValueError, 'modifier'):
                    edition_release.verified_stage(108, proof.name)
                checked.assert_not_called()
