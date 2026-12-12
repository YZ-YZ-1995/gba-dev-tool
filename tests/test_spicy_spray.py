"""Exercise Spicy Spray through the original hit dispatcher."""
import struct
import unittest
from unittest.mock import patch

from gba_tool import ability_addition, spicy_spray, toxic_chain_bypass
from gba_tool.rocky_payload import _bl
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, 'Unicorn and source ROM required')
class SpicySprayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from support import research_lingering_aroma_cpu as native
        cls.native = native
        data = bytearray(native.SOURCE)
        first, second, bypass = 0x1F00000, 0x1F00100, 0x1F00200
        for at, payload in ((first, spicy_spray.code(False, 0x08000000 + bypass)),
                            (second, spicy_spray.code(True)),
                            (bypass, toxic_chain_bypass.code())):
            data[at:at + len(payload)] = payload
        for at, payload in zip(spicy_spray.HOOKS, spicy_spray.hooks(first, second)):
            data[at:at + len(payload)] = payload
        record = ability_addition.record_ability_stub()
        data[0x1F00400:0x1F00400 + len(record)] = record
        data[ability_addition.RECORD_HOOK:ability_addition.RECORD_HOOK + 8] = bytes.fromhex('004b1847') + struct.pack('<I', 0x09F00401)
        cls.data = data

    def hit(self, ability=384, move=1, *, damage=1, missed=False, substitute=False,
            substitute_hp=1, attacker_type=0, attacker_status=0, draw=0, patched=True):
        native, factory = self.native, self.native.Uc
        def cpu(*args):
            uc = factory(*args)
            def setup(c, address, _size, _context):
                if address == 0x09D45F5C:
                    c.mem_write(0x02024394, struct.pack('<I', damage))
                    c.mem_write(0x0202412C, struct.pack('<I', 0x01000000 if substitute else 0))
                    c.mem_write(0x020242E2, bytes([substitute_hp]))
                    c.mem_write(0x020241EA, struct.pack('<H', move))
                    c.mem_write(0x020240A5, bytes([attacker_type, attacker_type]))
                    c.mem_write(0x020240D0, struct.pack('<I', attacker_status))
                elif address == 0x09D45F2E:
                    c.reg_write(unicorn.arm_const.UC_ARM_REG_R0, draw)
            uc.hook_add(unicorn.UC_HOOK_CODE, setup)
            return uc
        with patch.object(native, 'Uc', cpu), patch.object(native, 'CHANGED', self.data):
            return native.run(ability, move, full=True, missed=missed, patched=patched)

    def test_hit_and_status_immunity(self):
        for move in (1, 58):
            self.assertEqual(self.hit(move=move, draw=99)[0], 1)
            for options in ({'missed': True}, {'damage': 0}, {'attacker_type': 10}, {'attacker_status': 8}):
                self.assertEqual(self.hit(move=move, **options)[0], 0, options)
        self.assertEqual(self.hit(move=1)[3], 384)

    def test_substitute_and_sound_bypass(self):
        for hp in (0, 1):
            for move in (1, 58):
                self.assertEqual(self.hit(move=move, substitute=True, substitute_hp=hp)[0], 0)
            self.assertEqual(self.hit(move=304, substitute=True, substitute_hp=hp)[0], 1)

    def test_original_abilities_remain_unchanged(self):
        for ability in (0, 9, 27, 49, 81, 160, 253, 254, 337):
            for move in (1, 58):
                for draw in (0, 99):
                    self.assertEqual(self.hit(ability, move, draw=draw),
                                     self.hit(ability, move, draw=draw, patched=False), (ability, move, draw))


if __name__ == '__main__':
    unittest.main()
