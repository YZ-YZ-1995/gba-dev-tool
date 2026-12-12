"""Exercise Poison Touch and Toxic Chain through the original hit dispatcher."""
import struct
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import ability_addition, capacity, toxic_chain
from gba_tool.project import Project
from gba_tool.rocky_payload import _bl
from gba_tool.rom import RomError
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, 'Unicorn and source ROM required')
class ToxicChainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from support import research_lingering_aroma_cpu as native
        cls.native = native
        data = bytearray(native.SOURCE)
        near, far = 0x1F00000, 0x1F00200
        program = toxic_chain.program()
        data[far:far + len(program)] = program
        data[near:near + 8] = toxic_chain.veneer(0x08000000 + far)
        for hook in toxic_chain.HOOKS:
            data[hook:hook + 4] = _bl(hook, near)
        at = 0x1F00400
        program = ability_addition.record_ability_stub()
        data[at:at + len(program)] = program
        data[ability_addition.RECORD_HOOK:ability_addition.RECORD_HOOK + 8] = (
            bytes.fromhex('004b1847') + struct.pack('<I', 0x08000001 + at))
        cls.modified = data

    def hit(self, ability, move=1, *, draw=0, missed=False, damage=True,
            target_types=(0, 0), target_status=0, target_ability=0, target_substitute=False,
            patched=True, apply_status=False):
        native, captured = self.native, []
        factory = native.Uc

        def cpu(*args):
            uc = factory(*args)
            captured.append(uc)

            def setup(uc, address, _size, _context):
                if address == 0x09D45F5C:
                    uc.reg_write(unicorn.arm_const.UC_ARM_REG_R0, 10)
                    uc.reg_write(unicorn.arm_const.UC_ARM_REG_R1, 0)
                    uc.mem_write(0x02024394, struct.pack('<I', int(damage)))
                    uc.mem_write(0x020240FD, bytes(target_types))
                    uc.mem_write(0x02024128, struct.pack('<I', target_status))
                    if target_substitute:
                        uc.mem_write(0x0202412C, struct.pack('<I', 0x01000000))
                elif address == 0x09D475A8:
                    uc.reg_write(unicorn.arm_const.UC_ARM_REG_R0, draw)
            uc.hook_add(unicorn.UC_HOOK_CODE, setup)
            return uc

        with patch.object(native, 'Uc', cpu), patch.object(native, 'CHANGED', self.modified):
            result = native.run(target_ability, move, attacker=ability, full=True, missed=missed, patched=patched)
        uc = captured[0]
        flag = struct.unpack('<H', uc.mem_read(0x020300DC, 2))[0]
        if apply_status and result[0]:
            for _ in range(20):
                script = struct.unpack('<I', uc.mem_read(0x02024214, 4))[0]
                opcode = uc.mem_read(script, 1)[0]
                status = struct.unpack('<I', uc.mem_read(0x02024128, 4))[0]
                if status != target_status:
                    break
                if opcode == 0x12:  # Skip the text display delay, keeping battle commands native.
                    uc.mem_write(0x02024214, struct.pack('<I', script + 3))
                    continue
                uc.mem_write(0x02024068, bytes(4))
                uc.reg_write(unicorn.arm_const.UC_ARM_REG_SP, 0x03007D00)
                uc.reg_write(unicorn.arm_const.UC_ARM_REG_R4, 0x02024214)
                uc.emu_start(0x0803DE19, 0x0803DE2A, count=100000)
                self.assertEqual(uc.reg_read(unicorn.arm_const.UC_ARM_REG_PC), 0x0803DE2A)
            else:
                self.fail('Native status script did not apply a status')
            return result, flag, status
        return result, flag

    def test_native_status_script_and_probability(self):
        for move in (1, 58):
            for draw in (0, 29):
                result, flag, status = self.hit(375, move, draw=draw, apply_status=True)
                self.assertEqual((result[0], flag, status), (1, 0x80, 0x80))
            self.assertEqual(self.hit(375, move, draw=30)[0][0], 0)
        result, flag, status = self.hit(143, 1, apply_status=True)
        self.assertEqual((result[0], flag, status), (1, 8, 8))
        self.assertEqual(self.hit(143, 58)[0][0], 0)

    def test_failed_hit_and_status_immunities(self):
        for args in ({'missed': True}, {'damage': False}, {'target_types': (3, 0)},
                     {'target_types': (8, 0)}, {'target_status': 8}, {'target_ability': 17},
                     {'target_substitute': True}):
            self.assertEqual(self.hit(375, 1, **args)[0][0], 0, args)
        self.assertEqual(self.hit(143, 1, target_substitute=True)[0][0], 1)

    def test_original_dispatch_unchanged(self):
        for ability in (0, 1, 9, 143, 170):
            for move in (1, 58):
                self.assertEqual(self.hit(ability, move, patched=True),
                                 self.hit(ability, move, patched=False), (ability, move))

    def test_install_rolls_back_and_can_be_undone(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, 'TEST-ONLY free-space fixture')
            capacity.apply(project, {'abilities': 46})
            project.adapter.update_record('abilities', 375, {'name': '毒锁链'})
            before, allocations = project.rom.data, project.rom.allocations.copy()
            with patch.object(toxic_chain, 'validate', return_value=[{'message': 'late failure'}]):
                with self.assertRaisesRegex(RomError, 'late failure'):
                    toxic_chain.install(project)
            self.assertEqual((project.rom.data, project.rom.allocations), (before, allocations))
            toxic_chain.install(project)
            after = project.rom.data
            self.assertEqual(toxic_chain.validate(project), [])
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            project.rom.redo()
            self.assertEqual(project.rom.data, after)


if __name__ == '__main__':
    unittest.main()
