"""Bounded paired icons, preserving old IDs and the native two-table readers."""
import hashlib
import json
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool.adapters import encode_text
from gba_tool.item_addition import ItemAddition, ICON_REFERENCES, ICON_TABLE, ITEM_TABLE
from gba_tool import item_icons as icons
from gba_tool.resources import _decode_lz77, lz77_decompress
from gba_tool.rom import GBA_BASE, RomError, RomImage


SOURCE = Path(__file__).resolve().parents[1] / 'workspace/default/base.gba'
LEGACY = SOURCE.parents[2] / 'references/ue56-item-icons/item_icons-v1-51.json'


@unittest.skipUnless(SOURCE.is_file(), 'Verified source ROM required')
class ItemIconTests(unittest.TestCase):
    def project(self, count=388):
        rom = RomImage(SOURCE.read_bytes())
        self.assertEqual(rom.sha256, icons.VERIFIED_SHA256)
        rom.add_free_range(0x1F80000, 0x1FA0000)
        manager = ItemAddition(rom, SimpleNamespace(id='ultimate-emerald-55', rom=rom))
        manager.add_item(181, {'name': '测试', 'hold_effect': 0})
        manager.grow(count)
        document, _ = icons._manifest()
        for row in document['items']:
            if row['item'] < 800 + count:
                rom.write(manager.offset + row['item'] * 44, encode_text(row['name'], 14))
        return SimpleNamespace(rom=rom, item_addition=manager)

    def test_all_pairs_fit_and_survive_undo_redo_without_old_item_changes(self):
        p = self.project()
        table = p.rom.pointer(ICON_REFERENCES[0])
        before = p.rom.data
        legacy = json.loads(LEGACY.read_bytes())
        result = icons.install(p, [row['item'] for row in legacy['items']])
        self.assertEqual(len(result['items']), 51)
        self.assertEqual(result['allocation_bytes'], 7360)
        _, assets = icons._manifest()
        self.assertTrue(all(len(assets[key]) <= 1024 for key in result['allocations']))
        self.assertEqual(icons.validate(p), [])
        self.assertEqual(p.item_addition.validate(), [])
        self.assertEqual(p.rom.read(table, 800 * 8), p.rom.source[ICON_TABLE:ICON_TABLE + 800 * 8])
        self.assertEqual(p.rom.read(ITEM_TABLE, 800 * 44), p.rom.source[ITEM_TABLE:ITEM_TABLE + 800 * 44])
        self.assertEqual(icons.install(p, result['items'])['allocation_bytes'], 0)
        p.rom.undo()
        self.assertEqual(p.rom.data, before)
        p.rom.redo()
        self.assertEqual(icons.validate(p), [])

    def test_thirteen_mega_pairs_extend_legacy_without_reallocating_old_streams(self):
        raw = LEGACY.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         'f5ad016a46dc5cdc2f871b73da39a8fa465cede33d8be692f1a894d3918583ac')
        legacy = json.loads(raw)
        document, assets = icons._manifest()
        self.assertEqual(document['items'][:51], legacy['items'])
        for key, row in legacy['assets'].items():
            self.assertEqual(document['assets'][key], row)
        new = document['items'][51:64]
        new_ids = list(range(1174, 1187))
        self.assertEqual([row['item'] for row in new], new_ids)
        for row in new:
            for field, digest in zip(('pic', 'palette'), row['source_hashes']):
                self.assertEqual(hashlib.sha256((LEGACY.parent / row[field]).read_bytes()).hexdigest(), digest)
        p = self.project()
        icons.install(p, [row['item'] for row in legacy['items']])
        self.assertEqual(len(icons.approved_references(p.rom)), 102)
        table = p.rom.pointer(ICON_REFERENCES[0])
        old_pairs = {row['item']: p.rom.read(table + row['item'] * 8, 8) for row in legacy['items']}
        result = icons.install(p, new_ids)
        self.assertEqual(result['items'], new_ids)
        self.assertEqual((len(result['allocations']), result['allocation_bytes']), (18, 1172))
        self.assertEqual(len(icons.approved_references(p.rom)), 128)
        for ident, pair in old_pairs.items():
            self.assertEqual(p.rom.read(table + ident * 8, 8), pair)
        self.assertEqual(icons.install(p, new_ids)['allocation_bytes'], 0)
        for target, other in ((1174, 1175), (1181, 1182)):
            p.rom.write(table + target * 8 + 4, p.rom.read(table + other * 8 + 4, 4))
            self.assertTrue(icons.validate(p))
            with self.assertRaises(RomError):
                icons.approved_references(p.rom)
            p.rom.undo()
        stream = p.rom.pointer(table + 1186 * 8)
        allocation = next(pair for pair in p.rom.allocations if pair[0] == stream)
        p.rom.allocations.remove(allocation)
        self.assertTrue(icons.validate(p))
        p.rom.allocations.append(allocation)
        self.assertEqual(icons.validate(p), [])

    def test_wrong_palette_old_row_and_unknown_new_row_fail_closed(self):
        p = self.project()
        icons.install(p)
        table = p.rom.pointer(ICON_REFERENCES[0])
        for target, source in ((835, 836), (2, 835), (801, 835)):
            with self.subTest(target=target):
                p.rom.write(table + target * 8 + 4, p.rom.read(table + source * 8 + 4, 4))
                self.assertTrue(icons.validate(p))
                self.assertTrue(p.item_addition.validate())
                p.rom.undo()
        pointer = p.rom.pointer(table + 835 * 8)
        p.rom.write(pointer + 5, bytes([p.rom.read(pointer + 5, 1)[0] ^ 1]))
        self.assertTrue(icons.validate(p))
        p.rom.undo()
        self.assertEqual(icons.validate(p), [])

    def test_allocation_failure_is_atomic_and_growth_preserves_owned_pair(self):
        p = self.project(64)
        before, allocations = p.rom.data, p.rom.allocations.copy()
        real_allocate = icons._allocate_best
        calls = 0

        def fail_second(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RomError('Injected allocation failure')
            return real_allocate(*args)

        with patch.object(icons, '_allocate_best', fail_second), self.assertRaisesRegex(RomError, 'Injected'):
            icons.install(p, [804])
        self.assertEqual(p.rom.data, before)
        self.assertEqual(p.rom.allocations, allocations)
        icons.install(p, [804])
        table = p.rom.pointer(ICON_REFERENCES[0])
        pair = p.rom.read(table + 804 * 8, 8)
        p.item_addition.grow(388)
        self.assertEqual(p.rom.read(p.rom.pointer(ICON_REFERENCES[0]) + 804 * 8, 8), pair)
        self.assertEqual(p.item_addition.validate(), [])
        self.assertEqual(icons.validate(p), [])

    def test_approved_references_include_only_fully_verified_new_native_cells(self):
        self.assertEqual(icons.approved_references(RomImage(SOURCE.read_bytes())), {})
        p = self.project()
        self.assertEqual(icons.approved_references(p.rom), {})
        icons.install(p)
        table = p.rom.pointer(ICON_REFERENCES[0])
        document, _ = icons._manifest()
        expected = {table + row['item'] * 8 + part * 4:
                    GBA_BASE + p.rom.pointer(table + row['item'] * 8 + part * 4)
                    for row in document['items'] for part in (0, 1)}
        self.assertEqual(len(expected), 2 * len(document['items']))
        self.assertEqual(icons.approved_references(p.rom), expected)
        p.rom.write(table + 835 * 8 + 4, p.rom.read(table + 836 * 8 + 4, 4))
        with self.assertRaisesRegex(RomError, 'complete owned upstream pair'):
            icons.approved_references(p.rom)
        p.rom.undo()
        self.assertEqual(icons.approved_references(p.rom), expected)

    def test_native_getters_and_both_bios_lz_streams_for_every_new_pair(self):
        import unicorn as uc
        import unicorn.arm_const as ac
        p = self.project()
        icons.install(p)
        document, assets = icons._manifest()
        cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        cpu.mem_map(GBA_BASE, 0x2000000)
        cpu.mem_map(0x02000000, 0x40000)
        cpu.mem_map(0x03000000, 0x8000)
        cpu.mem_map(0x06000000, 0x20000)
        cpu.mem_write(GBA_BASE, p.rom.data)
        stop = 0x02000000
        bios_calls = []

        def interrupt(machine, number, _):
            self.assertEqual(number, 2)
            at = machine.reg_read(ac.UC_ARM_REG_R0)
            dest = machine.reg_read(ac.UC_ARM_REG_R1)
            decoded, _ = _decode_lz77(bytes(machine.mem_read(at, 1024)), 288)
            machine.mem_write(dest, decoded)
            bios_calls.append((at, dest, decoded))

        cpu.hook_add(uc.UC_HOOK_INTR, interrupt)
        for row in document['items']:
            expected = [p.rom.pointer(p.rom.pointer(ICON_REFERENCES[0]) + row['item'] * 8 + i * 4)
                        + GBA_BASE for i in range(2)]
            for index in range(2):
                cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007000)
                cpu.reg_write(ac.UC_ARM_REG_LR, stop | 1)
                cpu.reg_write(ac.UC_ARM_REG_R0, row['item'])
                cpu.reg_write(ac.UC_ARM_REG_R1, index)
                cpu.emu_start(0x081AFFFD, stop, count=100)
                self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_PC), stop)
                self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_R0), expected[index])
            bios_calls.clear()
            cpu.reg_write(ac.UC_ARM_REG_R0, row['item'])
            cpu.emu_start(0x09F00027, 0x09F0003A, count=100)
            self.assertEqual(len(bios_calls), 2)
            for index, (at, dest, decoded) in enumerate(bios_calls):
                self.assertEqual(at, expected[index])
                self.assertEqual(decoded, lz77_decompress(assets[row['assets'][index]]))
                self.assertEqual(bytes(cpu.mem_read(dest, len(decoded))), decoded)
        self.assertEqual(hashlib.sha256(icons.MANIFEST.read_bytes()).hexdigest(), icons.MANIFEST_SHA256)


if __name__ == '__main__':
    unittest.main()
