"""Constant folding preserves native registers, flags and sprite-frame writes."""

import hashlib
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

import gba_tool.frame_compaction as module
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.frame_compaction import FrameCompaction
from gba_tool.rom import GBA_BASE, RomError, RomImage

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "artifacts" / "research_lib"))
try:
    import unicorn
    from unicorn import arm_const
except ImportError:
    unicorn = None


class FrameCompactionTests(unittest.TestCase):
    def fixture(self):
        data = bytearray(b"\xff" * 0x2000000)
        for at, raw in module.EVIDENCE.items():
            value = bytes.fromhex(raw)
            data[at:at + len(value)] = value
        for at in module.REFERENCES:
            struct.pack_into("<I", data, at, GBA_BASE + module.SOURCE_TABLE)
        data[module.SOURCE_TABLE:module.FREED_SPAN[1]] = struct.pack("<I", module.FRAME_POINTER) * 1200
        rom = RomImage(data)
        with patch.object(module, "SOURCE_SHA256", hashlib.sha256(data).hexdigest()):
            manager = FrameCompaction(rom)
        return rom, manager

    def test_only_reviewed_instructions_change_and_undo_restores(self):
        rom, manager = self.fixture()
        self.assertFalse(manager.active)
        self.assertEqual(manager.validate(), [])
        self.assertEqual(manager.apply(), module.FREED_SPAN)
        self.assertTrue(manager.active)
        self.assertEqual(manager.validate(), [])
        self.assertEqual(rom.read(module.SOURCE_TABLE, 1200 * 4),
                         rom.source[module.SOURCE_TABLE:module.FREED_SPAN[1]])
        self.assertEqual({change.offset for change in rom.history[0].changes}, set(module.PATCHES))
        self.assertEqual(rom.free_ranges, [])
        self.assertEqual(manager.apply(), module.FREED_SPAN)
        self.assertEqual(len(rom.history), 1)
        rom.undo()
        self.assertEqual(rom.data, rom.source)
        self.assertFalse(manager.active)
        rom.redo()
        self.assertEqual(manager.validate(), [])

    def test_partial_code_or_inconsistent_frame_references_are_rejected(self):
        rom, manager = self.fixture()
        at = next(iter(module.PATCHES))
        rom.write(at, module.PATCHES[at][1])
        self.assertTrue(manager.validate())
        with self.assertRaises(RomError):
            manager.apply()
        rom.undo()
        at = module.REFERENCES[0]
        rom.authorize(at, at + 4, "test frame reference")
        rom.write_pointer(at, 0x1000)
        self.assertTrue(manager.validate())

    def test_relocated_constant_table_remains_valid(self):
        rom, manager = self.fixture()
        manager.apply()
        rom.authorize(0x1000, 0x1004, "test relocated frame entry")
        rom.write(0x1000, struct.pack("<I", module.FRAME_POINTER))
        for at in module.REFERENCES:
            rom.authorize(at, at + 4, "test frame reference")
            rom.write_pointer(at, 0x1000)
        self.assertEqual(manager.validate(), [])
        rom.write(0x1000, b"\0" * 4)
        self.assertTrue(manager.validate())

    def test_source_fingerprint_and_native_evidence_are_required(self):
        with self.assertRaisesRegex(RomError, "exact verified"):
            FrameCompaction(RomImage(b"\0" * 0x2000000))
        rom, _ = self.fixture()
        broken = bytearray(rom.source)
        broken[next(iter(module.PATCHES))] ^= 1
        with patch.object(module, "SOURCE_SHA256", hashlib.sha256(broken).hexdigest()):
            with self.assertRaisesRegex(RomError, "native evidence"):
                FrameCompaction(RomImage(broken))


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None,
                     "Optional Unicorn and the verified local original ROM required")
class NativeFrameCompactionTests(unittest.TestCase):
    def test_all_species_preserve_registers_flags_and_frame_writes(self):
        rom = RomImage(verified_rom_path().read_bytes())
        manager = FrameCompaction(rom)
        manager.apply()
        machines = []
        for payload in (rom.source, rom.data):
            cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
            cpu.mem_map(GBA_BASE, 0x2000000)
            cpu.mem_write(GBA_BASE, payload)
            cpu.mem_map(0x02000000, 0x40000)
            machines.append(cpu)
        # Extend only the comparison CPU's template table through the reviewed
        # upper ID 1319. The patched CPU gets exactly one relocated constant;
        # poisoning every original row proves no old index remains in use.
        relocated = 0x1000
        machines[0].mem_write(GBA_BASE + relocated, struct.pack("<I", module.FRAME_POINTER) * 1320)
        machines[1].mem_write(GBA_BASE + relocated, struct.pack("<I", module.FRAME_POINTER))
        for cpu in machines:
            for at in module.REFERENCES:
                cpu.mem_write(GBA_BASE + at, struct.pack("<I", GBA_BASE + relocated))
            cpu.mem_write(GBA_BASE + module.SOURCE_TABLE, b"\xa5" * (1200 * 4))
        registers = [getattr(arm_const, f"UC_ARM_REG_R{i}") for i in range(13)]
        registers += [arm_const.UC_ARM_REG_SP, arm_const.UC_ARM_REG_LR]
        destination = 0x02001000
        # The second segment follows the original <=500 / >500 branches and
        # therefore executes both patched loads with their actual valid indices.
        segments = ((0x5E6D6, 0x5E6E2), (0x6A0F8, 0x6A122),
                    (0xA9A66, 0xA9A70), (0x18D4D2, 0x18D4DA))
        visited = set()
        machines[1].hook_add(unicorn.UC_HOOK_CODE,
                             lambda cpu, at, size, data: visited.add(at - GBA_BASE)
                             if at - GBA_BASE in module.PATCHES else None)
        for species in range(1320):
            for start, end in segments:
                snapshots = []
                for cpu in machines:
                    for index, register in enumerate(registers):
                        cpu.reg_write(register, 0x01000000 + index * 0x1234 + species)
                    cpu.reg_write(arm_const.UC_ARM_REG_CPSR, 0x3F | (species % 16) << 28)
                    cpu.reg_write(arm_const.UC_ARM_REG_R0, destination)
                    cpu.reg_write(arm_const.UC_ARM_REG_R1, destination)
                    cpu.reg_write(arm_const.UC_ARM_REG_R2, destination)
                    cpu.reg_write(arm_const.UC_ARM_REG_R3, destination)
                    cpu.reg_write(arm_const.UC_ARM_REG_R4, destination)
                    cpu.reg_write(arm_const.UC_ARM_REG_R5, species)
                    cpu.reg_write(arm_const.UC_ARM_REG_R8, species)
                    cpu.reg_write(arm_const.UC_ARM_REG_R12, species * 4)
                    cpu.mem_write(destination, b"\0" * 16)
                    cpu.emu_start(GBA_BASE + start | 1, GBA_BASE + end, count=20)
                    snapshots.append(([cpu.reg_read(register) for register in registers],
                                      cpu.reg_read(arm_const.UC_ARM_REG_CPSR),
                                      bytes(cpu.mem_read(destination, 16))))
                self.assertEqual(snapshots[0], snapshots[1], (species, hex(start)))
                self.assertIn(struct.pack("<I", module.FRAME_POINTER), snapshots[1][2])
        self.assertEqual(visited, set(module.PATCHES))


if __name__ == "__main__":
    unittest.main()
