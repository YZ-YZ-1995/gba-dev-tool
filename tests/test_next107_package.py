import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/releases'))
import build_next107


class ReleasePackageTests(unittest.TestCase):
    def test_all_local_note_links_must_resolve_inside_package(self):
        with TemporaryDirectory() as directory:
            stage = Path(directory)
            workbook = '资料 表.xlsx'
            (stage / workbook).touch()
            notes = stage / '更新说明.md'
            links = '[资料](./资料%20表.xlsx#图鉴) [段落](#A) [官网](https://example.org)'
            notes.write_text(links, encoding='utf-8')
            build_next107._check_note_links(stage, workbook)
            for broken in ('[遗漏](missing.xlsx)', '[遗漏][表]\n[表]: missing.xlsx', '[越界](../other.xlsx)'):
                with self.subTest(broken=broken):
                    notes.write_text(f'{links}\n{broken}', encoding='utf-8')
                    with self.assertRaisesRegex(ValueError, 'missing file'):
                        build_next107._check_note_links(stage, workbook)

    @unittest.skipUnless(os.name == 'nt', 'Windows directory junctions')
    def test_empty_junction_and_its_children_cannot_be_publish_targets(self):
        from _winapi import CreateJunction

        with TemporaryDirectory() as directory:
            target = Path(directory) / 'real'
            target.mkdir()
            junction = target.with_name('link')
            try:
                CreateJunction(str(target), str(junction))
            except PermissionError:
                self.skipTest('The Windows account cannot create directory junctions')
            for destination in (junction, junction / 'child'):
                with self.assertRaises(FileExistsError):
                    build_next107.package(destination)
            self.assertTrue(junction.samefile(target))
            self.assertEqual(list(target.iterdir()), [])

    def test_an_existing_player_save_prevents_publication(self):
        with TemporaryDirectory() as directory:
            save = Path(directory) / '究极绿宝石V5.5.1-标准版.sav'
            save.write_bytes(b'personal progress')
            with patch.object(build_next107, 'checked_layout') as verify_archive:
                with self.assertRaises(FileExistsError):
                    build_next107.package(directory)
                verify_archive.assert_not_called()
            self.assertEqual(list(save.parent.iterdir()), [save])
            self.assertEqual(save.read_bytes(), b'personal progress')
