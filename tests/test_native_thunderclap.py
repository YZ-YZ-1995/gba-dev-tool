"""Test Thunderclap's two native Sucker Punch failure conditions."""

import struct
import unittest
from unittest.mock import patch

from gba_tool import gen9, native_gen9_moves as native, native_thunderclap as thunderclap
from gba_tool.move_addition import STATS
from gba_tool.rom_profiles import verified_rom_path
import native_battle_harness as battle


@unittest.skipUnless(battle.unicorn is not None and verified_rom_path() is not None,
                     "Verified local source ROM and Unicorn required")
class ThunderclapTests(unittest.TestCase):
    def test_target_status_or_already_acted_fails(self):
        row = next(row for row in gen9.load_pack()["moves"] if row["key"] == thunderclap.KEY)
        self.assertIsNotNone(native.specification(row))
        data = bytearray(verified_rom_path().read_bytes())
        template, source, fields, _, _ = thunderclap.MAPPING
        self.assertEqual(data[STATS + template * 12:STATS + (template + 1) * 12], source)
        move = 33  # Only this in-memory fixture uses an old ID; no project is modified.
        encoded = bytearray(source)
        for field, offset in (("power", 1), ("type", 2), ("accuracy", 3), ("pp", 4),
                              ("priority", 7), ("flags", 8), ("category", 10)):
            encoded[offset] = fields[field]
        data[STATS + move * 12:STATS + (move + 1) * 12] = encoded
        original = battle.unicorn.Uc

        def execute(target_move, order):
            def cpu(*args):
                instance = original(*args)
                def state(uc, address, size, unused):
                    if (address == 0x0803DE18
                            and struct.unpack("<I", uc.mem_read(0x02024214, 4))[0] == 0x09D05AA2):
                        uc.mem_write(0x020240E8, struct.pack("<H", target_move))
                        uc.mem_write(0x0202407E, bytes(order))
                instance.hook_add(battle.unicorn.UC_HOOK_CODE, state)
                return instance
            with patch.object(battle.unicorn, "Uc", cpu):
                return battle.run_damage_script(data, move)

        self.assertLess(execute(move, [0, 1])["hp"][1], 200)
        self.assertEqual(execute(45, [0, 1])["hp"], [200, 200])  # Growl is status.
        self.assertEqual(execute(move, [1, 0])["hp"], [200, 200])


if __name__ == "__main__":
    unittest.main()
