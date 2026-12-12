"""Exercise the native Sheer Force call wrapper and representative old moves."""

import unittest
import struct

from gba_tool import malignant_chain_hook as hook, native_malignant_chain as chain
from gba_tool.move_addition import STATS
from gba_tool.native_move_traits import TABLES
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.rocky_payload import _bl
import native_battle_harness as battle
import test_native_gen9_moves as existing_tests
from unicorn import arm_const as ac


@unittest.skipUnless(battle.unicorn is not None and verified_rom_path() is not None,
                     "Verified local source ROM and Unicorn required")
class MalignantChainHookTests(unittest.TestCase):
    def test_all_existing_move_membership_outcomes_remain_unchanged(self):
        original = verified_rom_path().read_bytes()
        location, move = 0x1F80000, 1006
        data = bytearray(original)
        data[location:location + hook.SIZE] = hook.code(location, move)
        cpu = battle.unicorn.Uc(battle.unicorn.UC_ARCH_ARM, battle.unicorn.UC_MODE_THUMB)
        cpu.mem_map(0x08000000, 0x2000000)
        cpu.mem_write(0x08000000, bytes(data))
        cpu.mem_map(0x03000000, 0x8000)
        table, _, count = TABLES["sheer_force"]
        original_members = set(struct.unpack_from(f"<{count}H", original, table))
        for ident in range(1030):
            cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007D00)
            cpu.reg_write(ac.UC_ARM_REG_LR, 0x03007FF1)
            cpu.reg_write(ac.UC_ARM_REG_R0, ident)
            cpu.reg_write(ac.UC_ARM_REG_R1, 0x08000000 + table)
            cpu.emu_start(0x08000000 + location + 1, 0x03007FF0, count=5000)
            self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_PC), 0x03007FF0)
            self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_R0), int(ident == move or ident in original_members), ident)

    def test_new_id_boost_and_existing_lookup_results(self):
        original = verified_rom_path().read_bytes()
        data = bytearray(original)
        move, location = 1006, 0x1F80000  # Test-only memory, never an authorization for ROM space.
        expected_before = bytes.fromhex("fff741ff")
        self.assertEqual(data[hook.HOOK:hook.HOOK + 4], expected_before)
        data[hook.HOOK:hook.HOOK + 4] = _bl(hook.HOOK, location)
        data[location:location + hook.SIZE] = hook.code(location, move)
        row = bytearray(chain.MAPPING[1])
        for field, offset in (("power", 1), ("type", 2), ("accuracy", 3), ("pp", 4),
                              ("priority", 7), ("flags", 8), ("category", 10)):
            row[offset] = chain.MAPPING[2][field]
        data[STATS + move * 12:STATS + (move + 1) * 12] = row
        harness = existing_tests.NativeAquaCutterTests()
        harness.source, harness.modified = original, bytes(data)
        self.assertEqual(harness.ability_power(move, ability=125, power=100), 130)
        self.assertEqual(harness.ability_power(move, ability=125, power=100, suppressed=True), 100)
        normal = battle.run_damage_script(data, move)
        forced = battle.run_damage_script(data, move, ability=125)
        self.assertFalse(normal["sheer_force"])
        self.assertTrue(forced["sheer_force"])
        self.assertLess(forced["hp"][1], normal["hp"][1])
        for old in (1, 33, 53, 305, 503):
            for ability in (0, 125):
                with self.subTest(old=old, ability=ability):
                    self.assertEqual(harness.ability_power(old, ability=ability, original=True),
                                     harness.ability_power(old, ability=ability))


if __name__ == "__main__":
    unittest.main()
