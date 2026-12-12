import struct
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import ability_addition, capacity, lingering_aroma
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path

native = None
if verified_rom_path() is not None:
    try:
        from support import research_lingering_aroma_cpu as native
    except ImportError:
        pass


@unittest.skipUnless(verified_rom_path() is not None, 'Verified local source ROM required')
class LingeringAromaTests(unittest.TestCase):
    def test_install_undo_reopen_and_failure_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1f80000, 0x2000000, 'TEST-ONLY free-space fixture')
            capacity.apply(project, {'abilities': 46})
            project.adapter.update_record('abilities', 343, {'name': '甩不掉的气味'})
            before, allocations = project.rom.data, project.rom.allocations.copy()
            with patch.object(lingering_aroma, 'validate', return_value=[{'message': 'late failure'}]):
                with self.assertRaisesRegex(RomError, 'late failure'):
                    lingering_aroma.install(project)
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            lingering_aroma.install(project)
            after = project.rom.data
            self.assertEqual(lingering_aroma.validate(project), [])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)
            with self.assertRaises(RomError):
                lingering_aroma.install(project)
            project.save()
            reopened = Project.open(directory)
            self.assertEqual(reopened.rom.data, after)
            self.assertEqual(lingering_aroma.validate(reopened), [])

    @unittest.skipUnless(native is not None, 'Optional Unicorn required')
    def test_contact_suppression_protected_and_native_regression(self):
        at = native.SCRATCH
        native.CHANGED = bytearray(native.SOURCE)
        code = lingering_aroma.code(0x08000000 + at)
        native.CHANGED[at:at + len(code)] = code
        native.CHANGED[lingering_aroma.HOOK:lingering_aroma.HOOK + 4] = lingering_aroma._bl(lingering_aroma.HOOK, at)
        native.CHANGED[lingering_aroma.FILTER_HOOK:lingering_aroma.FILTER_HOOK + 4] = lingering_aroma._bl(lingering_aroma.FILTER_HOOK, at + lingering_aroma.THUNK_SIZE)
        self.assertEqual(native.run(343, 1, full=True)[1][0], 343)
        self.assertEqual(native.run(343, 58, full=True)[1][0], 0)
        self.assertEqual(native.run(343, 1, suppressed=True, full=True)[1][0], 0)
        self.assertEqual(native.run(343, 1, missed=True, full=True)[1][0], 0)
        self.assertEqual(native.run(343, 1, attacker=203, full=True)[1][0], 203)
        for ability in lingering_aroma.BLOCKED + (343,):
            self.assertEqual(native.run(343, 1, attacker=ability, full=True)[1][0], ability, ability)
        for ability in (0, 54):
            self.assertEqual(native.run(343, 1, attacker=ability, full=True)[1][0], 343, ability)
        for ability in (0, 9, 152, 154, 160, 195, 201, 238):
            for move in (1, 58):
                self.assertEqual(native.run(ability, move, full=True), native.run(ability, move, full=True, patched=False))
        self.assertEqual(native.run(152, 1, attacker=343, full=True)[1][0], 343)
        record_at = at + 0x200
        record = ability_addition.record_ability_stub()
        native.CHANGED[record_at:record_at + len(record)] = record
        native.CHANGED[ability_addition.RECORD_HOOK:ability_addition.RECORD_HOOK + 8] = (
            bytes.fromhex('004b1847') + struct.pack('<I', 0x08000000 + record_at + 1))
        self.assertEqual(native.run(343, 1, full=True)[3], 343)


if __name__ == '__main__':
    unittest.main()
