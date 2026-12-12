"""Native item storage migration, using disposable projects and a test arena."""

from pathlib import Path
import struct
import sys
import tempfile
import unittest

from gba_tool import capacity
from gba_tool.item_addition import (ICON_REFERENCES, ITEM_STRIDE, ITEM_TABLE,
                                   MAX_NEW_ITEMS, NEW_ITEM_ID, SANITIZER,
                                   SANITIZER_BEFORE, SANITIZER_PREFIX)
from gba_tool.project import Project
from gba_tool.rom import GBA_BASE, RomError
from gba_tool.rom_profiles import verified_rom_path


class ItemExpansionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom_path()
        if cls.source is None:
            raise unittest.SkipTest("Verified UE55 source is unavailable")

    def project(self, arena_end=0x2000000):
        temporary = tempfile.TemporaryDirectory(prefix="gba-item-expansion-")
        self.addCleanup(temporary.cleanup)
        project = Project.create(self.source, Path(temporary.name) / "project")
        if arena_end is not None:
            project.approve_free(0x1F80000, arena_end,
                                 "TEST ONLY allocation and replay fixture; not gameplay free-space evidence")
        return project

    def test_direct_growth_avoids_original_base_without_arena_and_replays(self):
        project = self.project(None)
        before = project.rom.data
        capacity.apply(project, {"items": 100})
        self.assertNotEqual(project.item_addition.offset, ITEM_TABLE)
        self.assertIn((ITEM_TABLE, ITEM_TABLE + 4), project.rom.allocations)
        self.assertEqual(project.item_addition.new_id_count, 100)
        self.assertEqual(project.rom.free_ranges, [])
        after = project.rom.data
        project.save()
        reopened = Project.open(project.directory)
        self.assertEqual(reopened.rom.data, after)
        reopened.rom.undo()
        self.assertEqual(reopened.rom.data, before)
        reopened.rom.redo()
        self.assertEqual(reopened.rom.data, after)
        self.assertEqual(reopened.item_addition.validate(), [])

    def test_388_rows_preserve_edits_native_references_reopen_and_undo(self):
        project = self.project()
        project.adapter.update_record("items", 1, {"price": 77})
        project.add_item(181, {"name": "首个测试", "description": "独立说明"})
        before = project.rom.read(ITEM_TABLE, 801 * ITEM_STRIDE)
        capacity.apply(project, {"items": MAX_NEW_ITEMS})
        manager = project.item_addition
        self.assertNotEqual(manager.offset, ITEM_TABLE)
        self.assertEqual(project.rom.read(manager.offset, len(before)), before)
        self.assertEqual(manager.new_id_count, 388)
        self.assertEqual(len(manager.references), 57)
        for at, addend in manager.references.items():
            self.assertEqual(project.rom.pointer(at), manager.offset + addend)
        self.assertEqual(manager.validate(), [])
        self.assertEqual(capacity.verify(project)["status"], "pass")
        project.adapter.update_record("items", 1187, {"name": "末尾测试", "description": "新说明"})
        expected = project.rom.data
        project.save()
        reopened = Project.open(project.directory)
        self.assertEqual(reopened.rom.data, expected)
        self.assertEqual(reopened.adapter.get_record("items", 1187)["name"], "末尾测试")
        self.assertEqual(reopened.adapter.get_record("items", 1)["price"], 77)
        self.assertEqual(reopened.item_addition.validate(), [])
        reopened.rom.undo()
        reopened.rom.undo()
        self.assertEqual(reopened.item_addition.new_id_count, 1)
        self.assertEqual(reopened.item_addition.offset, ITEM_TABLE)
        self.assertEqual(reopened.rom.read(ITEM_TABLE, len(before)), before)
        self.assertEqual(reopened.item_addition.validate(), [])
        reopened.rom.redo()
        reopened.rom.redo()
        self.assertEqual(reopened.rom.data, expected)

    def test_second_growth_preserves_prior_rows_and_releases_both_old_allocations(self):
        project = self.project()
        capacity.apply(project, {"items": 100})
        manager = project.item_addition
        project.adapter.update_record("items", 899, {"name": "保留测试"})
        old_table = (manager.offset, manager.offset + 900 * ITEM_STRIDE)
        old_icons = project.rom.pointer(ICON_REFERENCES[0])
        old_icon_span = (old_icons, old_icons + 900 * 8)
        before = project.rom.read(manager.offset, 900 * ITEM_STRIDE)
        capacity.apply(project, {"items": 388})
        self.assertEqual(project.rom.read(manager.offset, len(before)), before)
        self.assertNotIn(old_table, project.rom.allocations)
        self.assertNotIn(old_icon_span, project.rom.allocations)
        self.assertEqual(project.adapter.get_record("items", 899)["name"], "保留测试")
        self.assertEqual(manager.validate(), [])

    def test_failed_growth_restores_table_references_code_and_allocations(self):
        project = self.project(0x1F80000 + 6408 + 1188 * ITEM_STRIDE)
        project.add_item(181, {"name": "测试"})
        before, allocations = project.rom.data, project.rom.allocations.copy()
        with self.assertRaisesRegex(RomError, "approved free space"):
            project.item_addition.grow(388)
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, allocations)
        self.assertEqual(project.item_addition.validate(), [])

    def test_reference_and_sanitizer_corruption_are_rejected(self):
        project = self.project()
        capacity.apply(project, {"items": 388})
        project.rom.write_pointer(0x181A070, ITEM_TABLE)
        self.assertTrue(project.item_addition.validate())
        project.rom.undo()
        project.rom.write(SANITIZER + 20, struct.pack("<I", 65535))
        self.assertTrue(project.item_addition.validate())

    def test_native_sanitizer_accessors_and_held_item_codec_preserve_full_ids(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "artifacts" / "research_lib"))
        try:
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
            from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                                            UC_ARM_REG_SP, UC_ARM_REG_LR)
        except ImportError:
            self.skipTest("Unicorn is unavailable")
        project = self.project()
        capacity.apply(project, {"items": 388})
        project.adapter.update_record("items", 1187, {"price": 1234})
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(GBA_BASE, 0x2000000)
        uc.mem_write(GBA_BASE, project.rom.data)
        uc.mem_map(0x02000000, 0x40000)
        uc.mem_map(0x03000000, 0x8000)

        def run(entry, ident, r1=0, r2=0):
            uc.reg_write(UC_ARM_REG_R0, ident)
            uc.reg_write(UC_ARM_REG_R1, r1)
            uc.reg_write(UC_ARM_REG_R2, r2)
            uc.reg_write(UC_ARM_REG_SP, 0x03007000)
            uc.reg_write(UC_ARM_REG_LR, GBA_BASE + 0x1001)
            uc.emu_start(GBA_BASE + entry + 1, GBA_BASE + 0x1000, count=10000)
            return uc.reg_read(UC_ARM_REG_R0)

        self.assertEqual(project.rom.read(SANITIZER, 24), SANITIZER_PREFIX + struct.pack("<I", 1187))
        for ident in (0, 1, 376, 377, 378, 799, 800, 801, 857, 858, 1187, 1188, 65535):
            expected = ident if ident <= 1187 and ident != 377 else 0
            self.assertEqual(run(SANITIZER, ident), expected)
            self.assertEqual(run(0xD7474, ident), GBA_BASE + project.item_addition.offset + expected * ITEM_STRIDE)
        self.assertEqual(run(0xD74B8, 1187), 1234)
        self.assertEqual(run(0xD74DC, 1187), 24)
        self.assertEqual(run(0xD7590, 1187), 1)
        mon = bytearray(100)
        struct.pack_into("<HH", mon, 32, 25, 1187)
        struct.pack_into("<H", mon, 28, 25 + 1187)
        uc.mem_write(0x02001000, bytes(mon))
        self.assertEqual(run(0x6A518, 0x02001000, 12), 1187)
        uc.mem_write(GBA_BASE + SANITIZER, SANITIZER_BEFORE)
        uc.ctl_remove_cache(GBA_BASE + SANITIZER, GBA_BASE + SANITIZER + 24)
        self.assertEqual(run(SANITIZER, 800), 800)
        self.assertEqual(run(SANITIZER, 801), 0)


if __name__ == "__main__":
    unittest.main()
