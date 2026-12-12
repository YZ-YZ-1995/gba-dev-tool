"""Rocky Payload reuses the complete native damage modifier and undo journal."""
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import capacity, rocky_payload
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn
import test_native_gen9_moves
if unicorn is not None:
    from unicorn import arm_const as ac


@unittest.skipUnless(verified_rom_path() is not None, 'Verified local source ROM required')
class RockyPayloadTests(unittest.TestCase):
    def test_fire_mane_install_undo_and_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY free-space fixture')
            capacity.apply(project, {'abilities': 46})
            project.adapter.update_record('abilities', 351, {'name': '搬岩'})
            project.adapter.update_record('abilities', 386, {'name': '火焰鬃毛'})
            rocky_payload.authorize(project.rom)
            rocky_payload.install(project)
            before, allocations = project.rom.data, project.rom.allocations.copy()
            with patch.object(rocky_payload, 'validate', side_effect=[[], [{'message': 'late failure'}]]):
                with self.assertRaisesRegex(RomError, 'late failure'):
                    rocky_payload.install_fire_mane(project)
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            rocky_payload.install_fire_mane(project)
            after = project.rom.data
            self.assertEqual(rocky_payload.validate(project), [])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)
            with self.assertRaises(RomError):
                rocky_payload.install_fire_mane(project)
            project.save()
            reopened = Project.open(directory)
            self.assertEqual(reopened.rom.data, after)
            self.assertEqual(rocky_payload.validate(reopened), [])

    @unittest.skipUnless(unicorn is not None, 'Optional Unicorn required')
    def test_fire_mane_native_power_types_and_existing_abilities(self):
        source = verified_rom_path().read_bytes()
        changed = bytearray(source)
        thunk, extension = 0x1F00000, 0x1F00100
        changed[rocky_payload.HOOK:rocky_payload.HOOK + 4] = rocky_payload._bl(rocky_payload.HOOK, thunk)
        changed[thunk:thunk + rocky_payload.SIZE] = rocky_payload.code()
        changed[thunk:thunk + 4] = rocky_payload._bl(thunk, extension)
        changed[extension:extension + rocky_payload.FIRE_SIZE] = rocky_payload.fire_code()
        runner = test_native_gen9_moves.NativeFlowerTrickTests()
        runner.source, runner.modified = source, bytes(changed)

        def power(ability, move_type, *, modified=True, suppressed=False):
            cpu, write = runner.cpu(not modified)
            write(0x0203F000, ability, '<H')
            write(0x03007D00, 100)
            if suppressed:
                write(0x02030002, 0x40, '<B')
            for reg, value in ((ac.UC_ARM_REG_R0, 1), (ac.UC_ARM_REG_R1, move_type),
                               (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_R3, 1)):
                cpu.reg_write(reg, value)
            runner.execute(cpu, 0x1D5F09C)
            return cpu.reg_read(ac.UC_ARM_REG_R0)

        for move_type in (0, 5, 10, 16, 23):
            self.assertEqual(power(386, move_type), 150 if move_type == 10 else 100)
            self.assertEqual(power(386, move_type, suppressed=True), 100)
            self.assertEqual(power(351, move_type), 150 if move_type == 5 else 100)
        for ability in (0, 66, 194, 342):
            for move_type in (5, 10):
                self.assertEqual(power(ability, move_type), power(ability, move_type, modified=False), (ability, move_type))

    @unittest.skipUnless(unicorn is not None, 'Optional Unicorn required')
    def test_fire_mane_real_damage_script(self):
        patched = bytearray(verified_rom_path().read_bytes())
        thunk, extension = 0x1F00000, 0x1F00100
        patched[rocky_payload.HOOK:rocky_payload.HOOK + 4] = rocky_payload._bl(rocky_payload.HOOK, thunk)
        patched[thunk:thunk + rocky_payload.SIZE] = rocky_payload.code()
        patched[thunk:thunk + 4] = rocky_payload._bl(thunk, extension)
        patched[extension:extension + rocky_payload.FIRE_SIZE] = rocky_payload.fire_code()
        self.assertLess(run_damage_script(patched, 52, ability=386)['hp'][1],
                        run_damage_script(patched, 52, ability=0)['hp'][1])
        self.assertEqual(run_damage_script(patched, 1, ability=386)['hp'][1],
                         run_damage_script(patched, 1, ability=0)['hp'][1])

    def test_install_undo_redo_and_failure_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY free-space fixture')
            capacity.apply(project, {'abilities': 46})
            project.adapter.update_record('abilities', 351, {'name': '搬岩'})
            rocky_payload.authorize(project.rom)
            before, allocations = project.rom.data, project.rom.allocations.copy()
            with patch.object(rocky_payload, 'validate', return_value=[{'message': 'late failure'}]):
                with self.assertRaisesRegex(RomError, 'late failure'):
                    rocky_payload.install(project)
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            at = rocky_payload.install(project)
            self.assertEqual(project.rom.read(at, rocky_payload.SIZE), rocky_payload.code())
            self.assertEqual(rocky_payload.validate(project), [])
            after = project.rom.data
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)
            self.assertEqual(rocky_payload.validate(project), [])
            with self.assertRaises(RomError):
                rocky_payload.install(project)
            project.save()
            reopened = Project.open(directory)
            self.assertEqual(reopened.rom.data, after)
            self.assertEqual(rocky_payload.validate(reopened), [])

    @unittest.skipUnless(unicorn is not None, 'Optional Unicorn required')
    def test_real_damage_script_rock_move_and_normal_control(self):
        source = verified_rom_path().read_bytes()
        patched = bytearray(source)
        scratch = 0x1F00000  # Simulation only; not an allocation for a real ROM.
        patched[rocky_payload.HOOK:rocky_payload.HOOK + 4] = rocky_payload._bl(rocky_payload.HOOK, scratch)
        patched[scratch:scratch + rocky_payload.SIZE] = rocky_payload.code()
        for move, without, with_ability in ((1, 173, 173), (88, 177, 166)):
            self.assertEqual(run_damage_script(patched, move, ability=0)['hp'][1], without)
            self.assertEqual(run_damage_script(patched, move, ability=351)['hp'][1], with_ability)


if __name__ == '__main__':
    unittest.main()
