"""Native hit and status checks for Thermal Exchange and old abilities."""
import struct
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import ability_addition, capacity, lingering_aroma, thermal_exchange as thermal
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn
import test_native_gen9_moves as native_moves

if unicorn is not None:
    from unicorn import arm_const as ac


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, 'Unicorn and source ROM required')
class ThermalExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from support import research_lingering_aroma_cpu as native
        cls.native = native
        cls.source = verified_rom_path().read_bytes()
        data = bytearray(cls.source)
        for index, hook in enumerate(thermal.HOOKS):
            near, far = 0x1F00000 + index * 0x100, 0x1000000 + index * 0x100
            program = thermal.entry(0x08000000 + far, index)
            data[far:far + len(program)] = program
            data[near:near + thermal.VENEER_SIZE] = thermal.veneer(0x08000000 + far)
            data[hook:hook + 4] = thermal._bl(hook, near)
        at = 0x1F00500
        program = lingering_aroma.code(0x08000000 + at)
        data[at:at + len(program)] = program
        data[lingering_aroma.HOOK:lingering_aroma.HOOK + 4] = thermal._bl(lingering_aroma.HOOK, at)
        data[lingering_aroma.FILTER_HOOK:lingering_aroma.FILTER_HOOK + 4] = thermal._bl(lingering_aroma.FILTER_HOOK, at + lingering_aroma.THUNK_SIZE)
        at = 0x1F00600
        program = ability_addition.record_ability_stub()
        data[at:at + len(program)] = program
        data[ability_addition.RECORD_HOOK:ability_addition.RECORD_HOOK + 8] = bytes.fromhex('004b1847') + struct.pack('<I', 0x08000000 + at + 1)
        cls.patched = bytes(data)

    def hit(self, ability, move, *, suppressed=False, missed=False, attack_stage=6):
        native = self.native
        factory = native.Uc
        def cpu(*args):
            c = factory(*args)
            def initialize(uc, address, _size, _context):
                if address == 0x09D45F5C:
                    uc.mem_write(0x020241EA, struct.pack('<H', move))
                    uc.mem_write(0x020240F5, bytes([attack_stage]))
            c.hook_add(unicorn.UC_HOOK_CODE, initialize)
            return c
        with patch.object(native, 'Uc', cpu), patch.object(native, 'CHANGED', bytearray(self.patched)):
            return native.run(ability, move, full=True, suppressed=suppressed, missed=missed)

    def burn(self, ability, *, original=False, occupied=False):
        runner = native_moves.NativeFlowerTrickTests()
        runner.source, runner.modified = self.source, self.patched
        cpu, write = runner.cpu(original=original)
        write(0x0203F014, 0x02035000)
        write(0x0203F000, ability, '<H')
        if occupied:
            write(0x020240D0, 8)
        cpu.reg_write(ac.UC_ARM_REG_R0, 0)
        cpu.reg_write(ac.UC_ARM_REG_R1, 0)
        runner.execute(cpu, 0x1D4BBD4)
        return cpu.reg_read(ac.UC_ARM_REG_R0)

    def test_real_hit_dispatch_and_original_chain(self):
        result = self.hit(345, 52)  # Ember, Fire.
        self.assertEqual((result[0], result[3]), (1, 345))
        self.assertEqual(result[2], self.hit(154, 44)[2])  # Bite uses the same native Attack-up script.
        for move in (1, 44, 58):
            self.assertEqual(self.hit(345, move)[0], 0)
        self.assertEqual(self.hit(345, 52, missed=True)[0], 0)
        self.assertEqual(self.hit(345, 52, suppressed=True)[0], 0)
        self.assertEqual(self.hit(345, 52, attack_stage=12)[0], 0)
        self.assertEqual(self.hit(343, 1)[1][0], 343)
        self.assertEqual(self.hit(154, 44)[0], 1)
        self.assertEqual(self.hit(154, 52)[0], 0)

    def test_real_burn_immunity_and_legacy(self):
        self.assertEqual(self.burn(345), 4)
        self.assertEqual(self.burn(0), 0)
        self.assertEqual(self.burn(41), 4)
        self.assertNotEqual(self.burn(345, occupied=True), 0)
        for ability in (0, 7, 41, 63, 154, 199, 213, 238):
            self.assertEqual(self.burn(ability), self.burn(ability, original=True), ability)

    def test_burn_cleanup_dispatch_reuses_water_veil(self):
        at = 0x09F00300
        for ability, expected in ((345, 0x09D472F2), (20, 0x09D47346),
                                  (41, 0x09D47276), (199, 0x09D47276)):
            cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
            cpu.mem_map(0x08000000, 0x2000000)
            cpu.mem_map(0x03000000, 0x8000)
            cpu.mem_write(at, thermal.code(at, 3))
            cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007D00)
            cpu.reg_write(ac.UC_ARM_REG_R0, 0x12345678)
            cpu.reg_write(ac.UC_ARM_REG_R3, ability)
            reached = []
            def stop(uc, address, _size, _context):
                if address in (0x09D472F2, 0x09D47346, 0x09D47276):
                    reached.append(address)
                    uc.emu_stop()
            cpu.hook_add(unicorn.UC_HOOK_CODE, stop)
            cpu.emu_start(at | 1, 0, count=100)
            self.assertEqual(reached, [expected])
            self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_R0), 0x12345678)

    def test_atomic_install_undo_and_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY free-space fixture')
            capacity.apply(project, {'abilities': 46})
            project.adapter.update_record('abilities', 345, {'name': '热交换'})
            before, allocations = project.rom.data, project.rom.allocations.copy()
            with patch.object(thermal, 'validate', return_value=[{'message': 'late failure'}]):
                with self.assertRaisesRegex(RomError, 'late failure'):
                    thermal.install(project)
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            thermal.install(project)
            after = project.rom.data
            self.assertEqual(thermal.validate(project), [])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)
            with self.assertRaises(RomError):
                thermal.install(project)


if __name__ == '__main__':
    unittest.main()
