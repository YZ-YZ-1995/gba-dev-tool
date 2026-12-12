import hashlib
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool.rom_profiles import verified_rom_path
from gba_tool.adapters import decode_text, encode_text
import gba_tool.ability_addition as module
from gba_tool.ability_addition import AbilityAddition, earth_eater_stub
from gba_tool.rom import GBA_BASE, RomError, RomImage

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "artifacts" / "research_lib"))
try:
    import unicorn
    from unicorn import arm_const
except ImportError:
    unicorn = None


class AbilityAdditionTests(unittest.TestCase):
    def manager(self):
        data = bytearray(b"\xff" * 0x2000000)
        for at, expected in module.EVIDENCE:
            raw = bytes.fromhex(expected)
            data[at:at + len(raw)] = raw
        for references, table in [(module.NAME_REFERENCES, module.NAME_TABLE),
                                  (module.DESCRIPTION_REFERENCES, module.DESCRIPTION_TABLE)]:
            for at in references:
                struct.pack_into("<I", data, at, GBA_BASE + table)
        for index in range(342):
            data[module.NAME_TABLE + index * 13:module.NAME_TABLE + (index + 1) * 13] = encode_text("特性", 13)
            struct.pack_into("<I", data, module.DESCRIPTION_TABLE + index * 4, GBA_BASE + 0x500)
        data[0x500:0x502] = b"\x00\xff"
        rom = RomImage(bytes(data))
        with patch.object(module, "VERIFIED_SHA256", hashlib.sha256(data).hexdigest()):
            manager = AbilityAddition(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        return rom, manager

    def test_add_relocates_all_references_and_undo_redo(self):
        rom, manager = self.manager()
        self.assertTrue(manager.can_add)
        rom.add_free_range(0x1F80000, 0x1F84000)
        self.assertEqual(manager.add_ability({}), 342)
        self.assertEqual(manager.layout["count"], 343)
        self.assertFalse(manager.can_add)
        self.assertEqual(manager.validate(), [])
        self.assertEqual(rom.read(manager.layout["names"] + 342 * 13, 13), encode_text("土食", 13))
        for at in module.NAME_REFERENCES:
            self.assertEqual(rom.pointer(at), manager.layout["names"])
        for at in module.DESCRIPTION_REFERENCES:
            self.assertEqual(rom.pointer(at), manager.layout["descriptions"])
        self.assertEqual(len(rom.history), 1)
        with self.assertRaises(RomError):
            manager.add_ability({})
        rom.undo()
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(manager.layout["count"], 342)
        rom.redo()
        self.assertEqual(manager.validate(), [])

    def test_failure_rolls_back_and_rejects_other_effects(self):
        rom, manager = self.manager()
        for fields in [{"effect": "invented"}, {"name": ""}, {"id": 700}, {"description": "a" * 4096}]:
            with self.subTest(fields=fields), self.assertRaises(RomError):
                manager.add_ability(fields)
        with self.assertRaisesRegex(RomError, "approved free space"):
            manager.add_ability({})
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.allocations, [])
        self.assertEqual(rom.history, [])

    def test_validate_rejects_partial_table_and_code_corruption(self):
        rom, manager = self.manager()
        rom.write_pointer(module.NAME_REFERENCES[0], 0x500)
        self.assertTrue(manager.validate())
        rom.undo()
        rom.add_free_range(0x1F80000, 0x1F84000)
        manager.add_ability({})
        code = struct.unpack("<I", rom.read(module.HOOK + 4, 4))[0] - GBA_BASE - 1
        rom.write(code, b"\0\0")
        self.assertTrue(manager.validate())
        rom.undo()
        self.assertEqual(manager.validate(), [])


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, "Optional Unicorn and local original ROM required")
class NativeEarthEaterTests(unittest.TestCase):
    """Execute the real ROM's complete absorb-case entry, helpers and return path."""

    @classmethod
    def setUpClass(cls):
        rom = RomImage(verified_rom_path().read_bytes())
        cls.source = rom.source
        manager = AbilityAddition(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        # Explicit test-only scratch arena in an in-memory ROM; no user file is written.
        rom.add_free_range(0x1FA0000, 0x1FB0000)
        manager.add_ability({})
        cls.modified = rom.data

    def run_native(self, ability=342, move_type=4, hp=50, maximum=100,
                   heal_block=False, move=100, self_hit=False,
                   attacker_ability=0, first_strike=True, original=False,
                   footer_case=None):
        cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        cpu.mem_map(GBA_BASE, 0x2000000)
        cpu.mem_write(GBA_BASE, self.source if original else self.modified)
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)

        def write(at, value, fmt="<I"):
            cpu.mem_write(at, struct.pack(fmt, value))

        write(0x02024218, 0x02030000)
        write(0x020244A8, 0x02031000)
        write(0x02031000 + 0x18, 0x02032000)
        write(0x0203F008, ability, "<H")
        write(0x0203F000, attacker_ability, "<H")
        write(0x0203F002, ability, "<H")
        write(0x0202420B, 1 if self_hit else 0, "<B")
        write(0x0202406C, 2, "<B")
        write(0x02024084 + 40, 100, "<H")
        write(0x02024084 + 44, 100, "<H")
        write(0x02024084 + 88 + 40, hp, "<H")
        write(0x02024084 + 88 + 44, maximum, "<H")
        if heal_block:
            write(0x02030000 + 0x30 + 1, 1 << 5, "<B")
        if not first_strike:
            write(0x0202433C + 2, 1 << 3, "<B")
        stack = 0x03007D00
        write(stack + 12, move_type)
        write(stack + 16, move)
        write(stack + 28, 3 if footer_case is None else footer_case)
        for index, value in enumerate([0, 0, 0, 0, 0x03007FF1]):
            write(stack + 44 + index * 4, value)
        cpu.reg_write(arm_const.UC_ARM_REG_SP, stack)
        cpu.reg_write(arm_const.UC_ARM_REG_R7, 1)
        cpu.reg_write(arm_const.UC_ARM_REG_R5, 0x0202420B)
        if footer_case is not None:
            cpu.reg_write(arm_const.UC_ARM_REG_R1, ability)
            cpu.reg_write(arm_const.UC_ARM_REG_R4, 1)
        reached = []

        def stop_at_return(uc, address, size, context):
            if address == 0x03007FF0:
                reached.append(address)
                uc.emu_stop()

        cpu.hook_add(unicorn.UC_HOOK_CODE, stop_at_return)
        cpu.emu_start(GBA_BASE + (0x1D466FB if footer_case is None else module.RECORD_HOOK + 1), 0, count=20000)
        self.assertEqual(reached, [0x03007FF0], "Native absorb case failed to return")
        return {"effect": cpu.reg_read(arm_const.UC_ARM_REG_R0),
                "damage": struct.unpack("<i", cpu.mem_read(0x020241F0, 4))[0],
                "script": struct.unpack("<I", cpu.mem_read(0x02024214, 4))[0],
                "ability": struct.unpack("<H", cpu.mem_read(0x0203F008, 2))[0],
                "recorded_ability": struct.unpack("<H", cpu.mem_read(0x0203F00C, 2))[0],
                "hp": struct.unpack("<H", cpu.mem_read(0x02024084 + 88 + 40, 2))[0]}

    def test_earth_eater_native_heal_full_hp_block_and_minimum(self):
        injured = self.run_native()
        self.assertEqual((injured["effect"], injured["damage"], injured["ability"], injured["recorded_ability"]), (1, -25, 342, 342))
        self.assertEqual(injured["hp"], 50, "Native battle script applies healing later")
        self.assertNotEqual(injured["script"], 0)
        for options in [{"hp": 100}, {"heal_block": True}]:
            result = self.run_native(**options)
            self.assertEqual((result["effect"], result["damage"], result["ability"]), (1, 0, 342))
            self.assertNotEqual(result["script"], injured["script"])
        self.assertEqual(self.run_native(hp=1, maximum=3)["damage"], -1)
        self.assertNotEqual(self.run_native(first_strike=False)["script"], injured["script"])

    def test_non_ground_no_move_self_hit_and_mold_breaker_do_not_absorb(self):
        for options in [{"move_type": 11}, {"move_type": 13}, {"move": 0},
                        {"self_hit": True}, {"attacker_ability": 104},
                        {"attacker_ability": 335}, {"attacker_ability": 341}]:
            with self.subTest(options=options):
                result = self.run_native(**options)
                self.assertEqual((result["effect"], result["damage"], result["script"]), (0, 0, 0))

    def test_configured_absorb_type_changes_the_real_native_branch(self):
        """A non-default trigger type must execute in the native absorb case."""
        rom = RomImage(self.source)
        manager = AbilityAddition(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        rom.add_free_range(0x1FA0000, 0x1FB0000)
        manager.add_ability({"name": "水免测试", "absorb_type": 11,
                             "description": "受到水属性招式时免疫并回复。"})
        self.assertEqual(manager.active_absorb_type, 11)
        baseline = self.modified
        self.modified = bytes(rom.data)
        try:
            water = self.run_native(move_type=11)
            self.assertEqual((water["effect"], water["damage"], water["ability"]), (1, -25, 342))
            ground = self.run_native(move_type=4)
            self.assertEqual((ground["effect"], ground["damage"], ground["script"]), (0, 0, 0))
            self.assertEqual(self.run_native(ability=26, move_type=11, original=False),
                             self.run_native(ability=26, move_type=11, original=True))
        finally:
            self.modified = baseline

    def test_existing_abilities_follow_complete_original_native_return_path(self):
        for ability in [0, 3, 10, 11, 18, 26, 31, 87, 114, 153, 157, 274, 341]:
            for move_type in [4, 11, 13]:
                with self.subTest(ability=ability, move_type=move_type):
                    before = self.run_native(ability=ability, move_type=move_type, original=True)
                    after = self.run_native(ability=ability, move_type=move_type)
                    self.assertEqual(before, after)

    def test_local_record_hook_preserves_case_nine_skip_and_other_ability_ids(self):
        skipped = self.run_native(footer_case=9)
        self.assertEqual((skipped["effect"], skipped["recorded_ability"]), (1, 0))
        self.assertEqual(self.run_native(footer_case=3)["recorded_ability"], 342)
        for ability in [86, 255, 256, 341]:
            with self.subTest(ability=ability):
                self.assertEqual(self.run_native(ability=ability, footer_case=3),
                                 self.run_native(ability=ability, footer_case=3, original=True))

    def test_native_species_and_name_getters_preserve_new_identity_and_text(self):
        cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        cpu.mem_map(GBA_BASE, 0x2000000)
        cpu.mem_write(GBA_BASE, self.modified)
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)
        cpu.mem_write(GBA_BASE + 0x17A0000 + 25 * 6, struct.pack("<H", 342))

        def stop(uc, address, size, context):
            if address == 0x03007FF0:
                uc.emu_stop()

        cpu.hook_add(unicorn.UC_HOOK_CODE, stop)
        cpu.reg_write(arm_const.UC_ARM_REG_SP, 0x03007D00)
        cpu.reg_write(arm_const.UC_ARM_REG_LR, 0x03007FF1)
        cpu.reg_write(arm_const.UC_ARM_REG_R0, 25)
        cpu.reg_write(arm_const.UC_ARM_REG_R1, 0)
        cpu.emu_start(GBA_BASE + 0x6B695, 0, count=100)
        self.assertEqual(cpu.reg_read(arm_const.UC_ARM_REG_R0), 342)
        self.assertEqual(struct.unpack("<H", cpu.mem_read(0x0203F008, 2))[0], 342)
        cpu.emu_start(GBA_BASE + 0x1D4A0F9, 0, count=100)
        name = cpu.reg_read(arm_const.UC_ARM_REG_R0)
        self.assertEqual(decode_text(cpu.mem_read(name, 13)), "土食")


if __name__ == "__main__":
    unittest.main()
