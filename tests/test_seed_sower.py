"""Check the native hit path and unchanged legacy ability dispatch."""
import struct
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import ability_addition, capacity, lingering_aroma, seed_sower, seed_sower_terrain, thermal_exchange
from gba_tool.project import Project
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, 'Unicorn and source ROM required')
class SeedSowerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from support import research_lingering_aroma_cpu as native
        cls.native = native
        data = bytearray(verified_rom_path().read_bytes())
        near, far = 0x1F00700, 0x1001000
        program = seed_sower.entry(0x08000000 + far)
        data[far:far + len(program)] = program
        terrain = 0x1002000
        program = seed_sower_terrain.code(0x08000000 + far + 4)
        data[terrain:terrain + len(program)] = program
        data[far + 4:far + 8] = seed_sower._bl(far + 4, terrain)
        data[near:near + seed_sower.VENEER_SIZE] = seed_sower.veneer(0x08000000 + far)
        data[seed_sower.HOOK:seed_sower.HOOK + 4] = seed_sower._bl(seed_sower.HOOK, near)
        at = 0x1F00800
        program = ability_addition.record_ability_stub()
        data[at:at + len(program)] = program
        data[ability_addition.RECORD_HOOK:ability_addition.RECORD_HOOK + 8] = bytes.fromhex('004b1847') + struct.pack('<I', 0x08000001 + at)
        for index, hook in enumerate(thermal_exchange.HOOKS):
            near, far = 0x1F01000 + index * 0x100, 0x1000000 + index * 0x100
            program = thermal_exchange.entry(0x08000000 + far, index)
            data[far:far + len(program)] = program
            data[near:near + thermal_exchange.VENEER_SIZE] = thermal_exchange.veneer(0x08000000 + far)
            data[hook:hook + 4] = thermal_exchange._bl(hook, near)
        at = 0x1F02000
        program = lingering_aroma.code(0x08000000 + at)
        data[at:at + len(program)] = program
        data[lingering_aroma.HOOK:lingering_aroma.HOOK + 4] = seed_sower._bl(lingering_aroma.HOOK, at)
        data[lingering_aroma.FILTER_HOOK:lingering_aroma.FILTER_HOOK + 4] = seed_sower._bl(lingering_aroma.FILTER_HOOK, at + lingering_aroma.THUNK_SIZE)
        cls.modified = data

    def hit(self, ability, *, move=1, missed=False, suppressed=False, existing=0, extra_flags=0, patched=True):
        native = self.native
        factory = native.Uc
        state = []
        def cpu(*args):
            result = factory(*args)
            def setup(uc, address, _size, _context):
                if address == 0x09D45F5C:
                    uc.mem_write(0x0203100C, struct.pack('<I', 0x02038000))
                    uc.mem_write(0x020300D5, bytes([(existing << 1) | extra_flags]))
                    uc.mem_write(0x020300DA, b'\x02')
                    uc.mem_write(0x020241EA, struct.pack('<H', move))
                    uc.mem_write(0x020240F5, b'\x06')
                elif address == 0x03007FF0:
                    state.append((uc.mem_read(0x020300D5, 1)[0], uc.mem_read(0x020300DA, 1)[0]))
            result.hook_add(unicorn.UC_HOOK_CODE, setup)
            return result
        with patch.object(native, 'Uc', cpu), patch.object(native, 'CHANGED', self.modified):
            result = native.run(ability, move, full=True, missed=missed, suppressed=suppressed, patched=patched)
        return result, state[0]

    def test_hit_sets_five_turn_grass_and_preserves_existing(self):
        result, state = self.hit(344)
        self.assertEqual((result[0], result[3], state), (1, 344, (10, 5)))
        for existing in (1, 2, 3, 4):
            result, state = self.hit(344, existing=existing)
            self.assertEqual((result[0], result[3], state), (1, 344, (10, 5)))
        self.assertEqual(self.hit(344, existing=5)[1], (10, 2))
        self.assertEqual(self.hit(344, existing=5)[0][0], 0)
        self.assertEqual(self.hit(344, existing=2, extra_flags=0x21)[1],
                         self.hit(344, extra_flags=0x21)[1])
        for args in ({'missed': True}, {'suppressed': True}):
            result, state = self.hit(344, **args)
            self.assertEqual((result[0], state), (0, (0, 2)))

    def test_original_hit_abilities_remain_identical(self):
        for ability in (0, 9, 24, 81, 154, 192, 238, 241, 243, 245, 246, 255):
            for existing in (0, 2):
                self.assertEqual(self.hit(ability, existing=existing), self.hit(ability, existing=existing, patched=False), ability)

    def test_previous_ability_hooks_still_work(self):
        self.assertEqual(self.hit(345, move=52)[0][0], 1)
        self.assertEqual(self.hit(345, move=1)[0][0], 0)
        self.assertEqual(self.hit(343)[0][1][0], 343)

    def test_install_rolls_back_and_can_be_undone(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY free-space fixture')
            capacity.apply(project, {'abilities': 46})
            project.adapter.update_record('abilities', 344, {'name': '掉出种子'})
            before, allocations = project.rom.data, project.rom.allocations.copy()
            with patch.object(seed_sower, 'validate', return_value=[{'message': 'late failure'}]):
                with self.assertRaisesRegex(RomError, 'late failure'):
                    seed_sower.install(project)
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)
            seed_sower.install(project)
            after = project.rom.data
            self.assertEqual(seed_sower.validate(project), [])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)
            seed_sower_terrain.install(project)
            extended = project.rom.data
            self.assertEqual(seed_sower.validate(project), [])
            project.rom.undo()
            self.assertEqual(project.rom.data, after)
            project.rom.redo()
            self.assertEqual(project.rom.data, extended)


if __name__ == '__main__':
    unittest.main()
