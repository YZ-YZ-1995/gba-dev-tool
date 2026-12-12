from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import native_move_traits as module
from gba_tool.native_move_traits import NativeMoveTraits
from gba_tool.rom import GBA_BASE, RomError, RomImage
from gba_tool.rom_profiles import verified_rom_path


class NativeMoveTraitsTests(unittest.TestCase):
    def manager(self):
        data = bytearray(b"\xff" * 0x2000000)
        for at, raw in module.EVIDENCE:
            data[at:at + len(bytes.fromhex(raw))] = bytes.fromhex(raw)
        for kind, (table, reference, count) in module.TABLES.items():
            # Existing duplicates, as present in UE55's Sheer Force list, must survive.
            members = list(range(1, count + 1))
            if count == 200:
                members[-1] = members[-2]
                members[171] = members[186] = 906
                members[109], members[110] = 552, 573
            data[table:table + (count + 1) * 2] = struct.pack(f"<{count + 1}H", *members, 65535)
            for at in module._references(reference):
                struct.pack_into("<I", data, at, GBA_BASE + table)
            if kind == "sound":
                struct.pack_into("<I", data, 0x1D36C95, GBA_BASE + table)
        rom = RomImage(bytes(data))
        with patch.object(module, "VERIFIED_SHA256", rom.sha256):
            manager = NativeMoveTraits(rom)
        return rom, manager

    def test_all_lists_relocate_preserve_entries_and_restore_through_undo(self):
        rom, manager = self.manager()
        original = manager.layout
        rom.add_free_range(0x1F80000, 0x1F81000)
        result = manager.extend({kind: [938, 939, 938] for kind in module.TABLES})
        self.assertTrue(manager.active)
        for kind, row in result.items():
            self.assertEqual(row["members"], original[kind]["members"] + [938, 939])
            self.assertEqual(rom.read(row["offset"] + len(row["members"]) * 2, 2), b"\xff\xff")
        self.assertEqual(len(rom.history), 1)
        self.assertEqual(manager.validate(), [])
        rom.undo()
        self.assertFalse(manager.active)
        self.assertEqual(manager.layout, original)
        rom.redo()
        self.assertEqual(manager.layout, result)

    def test_repeated_extension_reclaims_old_list_and_is_idempotent(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F81000)
        manager.extend({"critical": [938]})
        count = len(rom.history)
        manager.extend({"critical": [938, 524]})
        # 524 is a new ID in this synthetic list.
        self.assertEqual(len(rom.allocations), 1)
        manager.extend({"critical": [938, 524]})
        self.assertEqual(len(rom.history), count + 1)
        self.assertEqual(manager.layout["critical"]["members"], list(range(1, 7)) + [938, 524])
        self.assertEqual(manager.validate(), [])

    def test_failed_later_allocation_rolls_back_bytes_and_allocations(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F80014)
        with self.assertRaisesRegex(RomError, "approved free space"):
            manager.extend({"critical": [938], "sheer_force": [938]})
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.allocations, [])
        self.assertEqual(rom.history, [])

    def test_nested_transaction_failure_rolls_back_trait_writes(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F81000)
        with self.assertRaisesRegex(RomError, "outer failure"):
            with rom.transaction("Outer content import"):
                manager.extend({"critical": [938]})
                raise RomError("outer failure")
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.allocations, [])
        self.assertEqual(rom.history, [])

    def test_failed_update_restores_released_list_bytes_and_allocation(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F80014)
        manager.extend({"critical": [938]})
        before, allocations, layout = rom.data, rom.allocations.copy(), manager.layout
        with self.assertRaisesRegex(RomError, "approved free space"):
            manager.extend({"critical": [939], "punching": [938]})
        self.assertEqual(rom.data, before)
        self.assertEqual(rom.allocations, allocations)
        self.assertEqual(manager.layout, layout)
        self.assertEqual(len(rom.history), 1)

    def test_duplicate_source_reference_is_rejected_before_authorization(self):
        rom, _ = self.manager()
        data = bytearray(rom.source)
        struct.pack_into("<I", data, 0x1000, GBA_BASE + module.TABLES["critical"][0])
        changed = RomImage(bytes(data))
        with patch.object(module, "VERIFIED_SHA256", changed.sha256):
            with self.assertRaisesRegex(RomError, "sole verified reference"):
                NativeMoveTraits(changed)
        self.assertEqual(changed.regions, [])

    def test_relocated_list_rejects_a_second_live_reference(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F81000)
        manager.extend({"critical": [938]})
        target = manager.layout["critical"]["offset"]
        extra = rom.allocate(4)
        rom.write_pointer(extra, target)
        self.assertIn("sole verified reference", manager.validate()[0]["message"])
        with self.assertRaisesRegex(RomError, "sole verified reference"):
            manager.extend({"critical": [939]})

    def test_allocator_skips_addresses_already_encoded_elsewhere(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F81000)
        rom.authorize(0x1000, 0x1004, "TEST-ONLY ambiguous data word fixture")
        rom.write_pointer(0x1000, 0x1F80000)
        manager.extend({"critical": [938]})
        self.assertEqual(manager.layout["critical"]["offset"], 0x1F80004)
        self.assertEqual(manager.validate(), [])

    def test_inputs_and_damaged_lists_are_rejected(self):
        rom, manager = self.manager()
        for value in (None, {"nonexistent": [938]}, {"critical": [True]}, {"critical": [65535]},
                      {"critical": [0]}, {"critical": [1030]}, {"critical": "938"}):
            with self.subTest(value=value), self.assertRaises(RomError):
                manager.extend(value)
        self.assertEqual(rom.data, rom.source)
        rom.add_free_range(0x1F80000, 0x1F81000)
        manager.extend({"critical": [938]})
        row = manager.layout["critical"]
        rom.write(row["offset"], b"\x00\x00")
        self.assertTrue(manager.validate())
        rom.undo()
        rom.write(row["offset"] + len(row["members"]) * 2, b"\x01\x00")
        self.assertTrue(manager.validate())

    def test_mortal_spin_reuses_only_one_redundant_sheer_force_entry(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F81000)
        manager.extend({'sheer_force': [938]})
        offset = manager.layout['sheer_force']['offset']
        rom.write(offset + 186 * 2, struct.pack('<H', 953))
        members = manager.layout['sheer_force']['members']
        self.assertEqual((members[171], members[186]), (906, 953))
        self.assertEqual(manager.validate(), [])
        rom.write(offset + 171 * 2, struct.pack('<H', 952))
        self.assertTrue(manager.validate())

    def test_freeze_dry_and_mortal_spin_replacements_coexist(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F81000)
        manager.extend({'sheer_force': [938]})
        offset = manager.layout['sheer_force']['offset']
        rom.write(offset + 186 * 2, struct.pack('<H', 953))
        rom.write(offset + 110 * 2, struct.pack('<H', 552))
        members = manager.layout['sheer_force']['members']
        self.assertNotIn(573, members)
        self.assertIn(953, members)
        self.assertEqual(manager.validate(), [])
        rom.write(offset + 109 * 2, struct.pack('<H', 551))
        self.assertTrue(manager.validate())

    def test_upper_hand_reuses_duplicate_without_removing_original(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F81000)
        manager.extend({'sheer_force': [938]})
        offset = manager.layout['sheer_force']['offset']
        original = list(manager.original['sheer_force'])
        original[172] = original[187] = 907
        manager.original['sheer_force'] = tuple(original)
        rom.write(offset + 172 * 2, struct.pack('<H', 907))
        rom.write(offset + 187 * 2, struct.pack('<H', 1005))
        members = manager.layout['sheer_force']['members']
        self.assertEqual((members[172], members[187]), (907, 1005))
        self.assertEqual(manager.validate(), [])
        rom.write(offset + 172 * 2, struct.pack('<H', 908))
        self.assertTrue(manager.validate())

    def test_short_relocated_sheer_force_list_reports_error(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F81000)
        offset = rom.allocate(2)
        rom.write(offset, b'\xff\xff')
        rom.write_pointer(module.TABLES['sheer_force'][1], offset)
        self.assertTrue(manager.validate())

    def test_reconstruction_uses_only_pointer_bytes_and_registered_allocations(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F81000)
        manager.extend({"slicing": [938, 939], "critical": [940]})
        with patch.object(module, "VERIFIED_SHA256", rom.sha256):
            reopened = NativeMoveTraits(rom)
        self.assertEqual(reopened.layout, manager.layout)
        self.assertEqual(reopened.validate(), [])

    def test_unaligned_registered_list_is_rejected(self):
        rom, manager = self.manager()
        rom.add_free_range(0x1F80000, 0x1F81000)
        table, reference, count = module.TABLES["critical"]
        new = rom.allocate((count + 1) * 2, alignment=1, at=0x1F80001)
        rom.write(new, rom.read(table, (count + 1) * 2))
        rom.write_pointer(reference, new)
        self.assertIn("halfword aligned", manager.validate()[0]["message"])

    def test_unknown_source_cannot_authorize_writes(self):
        rom = RomImage(bytes(192))
        with self.assertRaises(RomError):
            NativeMoveTraits(rom)
        self.assertEqual(rom.regions, [])

    @unittest.skipUnless(verified_rom_path() is not None, "verified local UE55 ROM unavailable")
    def test_project_replays_traits_and_independent_template_validation(self):
        from gba_tool import capacity
        from gba_tool.project import Project
        with tempfile.TemporaryDirectory(prefix="gba-traits-") as temporary:
            project = Project.create(verified_rom_path(), Path(temporary) / "project")
            project.approve_free(0x1F80000, 0x2000000, "TEST ONLY allocation fixture; not gameplay evidence")
            capacity.apply(project, {"moves": 2})
            project.native_move_traits.extend({"critical": [939], "slicing": [939]})
            expected = project.native_move_traits.layout
            working = project.rom.data
            self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, working)
            self.assertEqual(reopened.native_move_traits.layout, expected)
            reopened.rom.undo()
            self.assertFalse(reopened.native_move_traits.active)
            reopened.rom.redo()
            self.assertEqual(reopened.native_move_traits.layout, expected)

    @unittest.skipUnless(verified_rom_path() is not None, "verified local UE55 ROM unavailable")
    def test_real_native_helper_accepts_new_and_old_ids_and_rejects_missing(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "artifacts" / "research_lib"))
        try:
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
            from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR, UC_ARM_REG_SP
        except ImportError:
            self.skipTest("optional Unicorn research dependency unavailable")
        rom = RomImage.from_file(verified_rom_path())
        manager = NativeMoveTraits(rom)
        rom.add_free_range(0x1F80000, 0x1F81000)
        manager.extend({kind: [938, 939] for kind in module.TABLES})
        machine = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        machine.mem_map(GBA_BASE, len(rom.data))
        machine.mem_write(GBA_BASE, rom.data)
        machine.mem_map(0x02000000, 0x40000)
        for kind, row in manager.layout.items():
            for ident in set(row["members"]) | {940, 65535}:
                machine.reg_write(UC_ARM_REG_R0, ident)
                machine.reg_write(UC_ARM_REG_R1, GBA_BASE + row["offset"])
                machine.reg_write(UC_ARM_REG_LR, 0x02000001)
                machine.reg_write(UC_ARM_REG_SP, 0x0203FFF0)
                machine.emu_start(GBA_BASE + module.MEMBERSHIP_HELPER + 1, 0x02000000, count=2000)
                self.assertEqual(machine.reg_read(UC_ARM_REG_R0), int(ident in row["members"]), (kind, ident))
        self.assertEqual(manager.validate(), [])


if __name__ == "__main__":
    unittest.main()
