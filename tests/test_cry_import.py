import hashlib
from pathlib import Path
import re
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

from gba_tool import capacity
from gba_tool.cry_import import FIRST_CRY, IMPORT_COUNT, SAMPLE_RATE
from gba_tool.cries import REVERSE_DISPATCH_LITERAL, TONE_TABLES
from gba_tool.project import Project
from gba_tool.resources import ResourceError
from gba_tool.rom import GBA_BASE
from gba_tool.rom_profiles import verified_rom_path


ROOT = Path(__file__).resolve().parents[1]
WAV = ROOT / "references/ue56-upstream/sound/direct_sound_samples/cries/annihilape.wav"
WAV_SHA256 = "55c2f50ce57650cd897679fb891bb0ea0b238edf64904dae169bd3f959fe7ab6"
ROM = verified_rom_path()


@unittest.skipUnless(ROM is not None and WAV.is_file(), "verified ROM and pinned cry WAV unavailable")
class CryImportTests(unittest.TestCase):
    def project(self, count=2):
        temporary = tempfile.TemporaryDirectory(prefix="gba-cry-import-")
        self.addCleanup(temporary.cleanup)
        project = Project.create(ROM, Path(temporary.name) / "project")
        project.approve_free(0x1F80000, 0x2000000,
                             "TEST ONLY sample allocation fixture; FF bytes are not gameplay space evidence")
        if count:
            capacity.apply(project, {"species": count})
        return project

    def import_real(self, project, species=1200):
        return project.cries.import_wav(species, WAV, WAV_SHA256)

    def test_real_wav_import_keeps_original_audio_and_survives_save_reopen_undo(self):
        project = self.project()
        original_ids = [project.cries._cry_id(i) for i in range(1, 1200)]
        old_tones = [project.rom.read(table, FIRST_CRY * 12) for table in TONE_TABLES]
        samples = [(a, project.rom.read(a, b - a)) for a, b in project.cries.sample_ranges]
        before = project.rom.data
        result = self.import_real(project)
        self.assertEqual((result["cry_id"], result["sample_count"], result["compressed_size"]),
                         (388, 23118, 11921))
        self.assertEqual(result["source_wav_sha256"], WAV_SHA256)
        self.assertEqual(hashlib.sha256(WAV.read_bytes()).hexdigest(), WAV_SHA256)
        for reverse in (False, True):
            info = project.cries.read(1200, reverse)
            self.assertEqual((info["cry_id"], info["sample_rate"]), (388, SAMPLE_RATE))
            self.assertTrue(info["imported"])
            self.assertTrue(info["reverse_dispatch_valid"])
            self.assertEqual(info["source_wav_sha256"], WAV_SHA256)
        self.assertEqual([project.cries._cry_id(i) for i in range(1, 1200)], original_ids)
        for table, raw in zip(TONE_TABLES, old_tones):
            self.assertEqual(project.rom.read(table, len(raw)), raw)
        for at, raw in samples:
            self.assertEqual(project.rom.read(at, len(raw)), raw)
        self.assertEqual([i for i in project.validate() if i["severity"] == "error"], [])
        applied = project.rom.data
        project.save()
        reopened = Project.open(project.directory)
        self.assertEqual(reopened.rom.data, applied)
        self.assertEqual(reopened.cries.read(1200)["source_wav_sha256"], WAV_SHA256)
        reopened.rom.undo()
        self.assertEqual(reopened.rom.data, before)
        reopened.rom.redo()
        self.assertEqual(reopened.rom.data, applied)
        wav_out = project.directory / "imported.wav"
        reopened.cries.export_wav(1200, wav_out)
        with wave.open(str(wav_out), "rb") as audio:
            self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getnframes()),
                             (1, 1, SAMPLE_RATE, 23118))

    def test_native_mapping_and_normal_reverse_tone_lookup_select_allocated_sample(self):
        sys.path.insert(0, str(ROOT / "artifacts/research_lib"))
        try:
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
            from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_ARM_REG_LR
        except ImportError:
            self.skipTest("optional Unicorn research runtime unavailable")
        project = self.project()
        result = self.import_real(project)
        machine = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        machine.mem_map(GBA_BASE, len(project.rom.data))
        machine.mem_write(GBA_BASE, project.rom.data)
        machine.mem_map(0x02000000, 0x40000)

        def execute(at, r0, r1=0):
            machine.reg_write(UC_ARM_REG_R0, r0)
            machine.reg_write(UC_ARM_REG_R1, r1)
            machine.reg_write(UC_ARM_REG_SP, 0x0203FFF0)
            machine.reg_write(UC_ARM_REG_LR, 0x02000001)
            machine.emu_start(GBA_BASE + at + 1, 0x02000000, count=1000)
            return machine.reg_read(UC_ARM_REG_R0)

        for species in (1, 251, 252, 276, 277, 900, 1199, 1200, 1201):
            self.assertEqual(execute(0x6D510, species - 1), project.cries._cry_id(species), species)
        for reverse, table in enumerate(TONE_TABLES):
            pointer = execute(0x1258298, 388, reverse)
            self.assertEqual(pointer, GBA_BASE + table + 388 * 12)
            wave_pointer = struct.unpack("<I", machine.mem_read(pointer + 4, 4))[0]
            self.assertEqual(wave_pointer, GBA_BASE + result["wave_offset"])

    def test_old_mapping_edit_survives_capacity_growth_and_new_cry_relocation(self):
        project = self.project(count=0)
        project.cries.copy_cry(25, 900)
        self.assertEqual(project.cries.read(900)["cry_id"], 24)
        capacity.apply(project, {"species": 2})
        self.assertEqual(project.cries.read(900)["cry_id"], 24)
        self.import_real(project)
        capacity.apply(project, {"species": 3})
        self.assertEqual(project.cries.read(900)["cry_id"], 24)
        self.assertEqual(project.cries.read(1200)["cry_id"], 388)
        project.cries.copy_cry(2, 1201)
        self.assertEqual(project.cries.read(1201)["cry_id"], 1)
        project.save()
        reopened = Project.open(project.directory)
        self.assertEqual(reopened.cries.read(900)["cry_id"], 24)
        self.assertEqual(reopened.cries.read(1200)["cry_id"], 388)
        self.assertEqual(reopened.cries.read(1201)["cry_id"], 1)
        self.assertEqual([i for i in reopened.validate() if i["severity"] == "error"], [])

    def test_import_failure_rolls_back_allocations_tones_mapping_and_dispatch(self):
        project = self.project()
        before, allocations = project.rom.data, project.rom.allocations.copy()
        write = project.rom.write

        def fail_after_dispatch(at, raw, label="Edit ROM"):
            write(at, raw, label)
            if at == REVERSE_DISPATCH_LITERAL:
                raise ResourceError("forced import dispatch failure")

        with patch.object(project.rom, "write", side_effect=fail_after_dispatch):
            with self.assertRaisesRegex(ResourceError, "forced import"):
                self.import_real(project)
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, allocations)

    def test_replacing_sample_reclaims_allocation_and_failed_replacement_restores_it(self):
        project = self.project()
        self.import_real(project)
        before, allocations = project.rom.data, project.rom.allocations.copy()
        replacement = project.directory / "replacement.wav"
        with wave.open(str(replacement), "wb") as audio:
            audio.setparams((1, 1, SAMPLE_RATE, 65, "NONE", "not compressed"))
            audio.writeframes(b"\x80" * 65)
        write = project.rom.write

        def fail_after_sample_replaced(at, raw, label="Edit ROM"):
            write(at, raw, label)
            if at == REVERSE_DISPATCH_LITERAL:
                raise ResourceError("forced replacement failure")

        with patch.object(project.rom, "write", side_effect=fail_after_sample_replaced):
            with self.assertRaisesRegex(ResourceError, "forced replacement"):
                project.cries.import_wav(1200, replacement)
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, allocations)
        result = project.cries.import_wav(1200, replacement)
        self.assertEqual((result["sample_count"], result["compressed_size"]), (65, 34))
        self.assertEqual(len(project.rom.allocations), len(allocations))
        self.assertEqual([i for i in project.cries.validate() if i["severity"] == "error"], [])

    def test_source_hash_and_original_species_refuse_without_writing(self):
        project = self.project()
        before = project.rom.data
        with self.assertRaisesRegex(ResourceError, "SHA-256"):
            project.cries.import_wav(1200, WAV, "0" * 64)
        with self.assertRaisesRegex(ResourceError, "new species"):
            project.cries.import_wav(25, WAV, WAV_SHA256)
        self.assertEqual(project.rom.data, before)

    def test_repeat_import_is_idempotent_and_sample_tampering_is_detected(self):
        project = self.project()
        result = self.import_real(project)
        before, allocations = project.rom.data, project.rom.allocations.copy()
        self.assertFalse(self.import_real(project)["changed"])
        self.assertEqual(project.rom.data, before)
        self.assertEqual(project.rom.allocations, allocations)
        at = result["wave_offset"] + 16
        project.rom.write(at, bytes([project.rom.read(at, 1)[0] ^ 1]))
        self.assertTrue(any(i["severity"] == "error" for i in project.cries.validate()))
        project.rom.undo()
        self.assertEqual([i for i in project.cries.validate() if i["severity"] == "error"], [])

    def test_native_source_reference_inventory_and_unused_slot_ownership(self):
        project = self.project(count=0)
        source = project.rom.source
        calls = {0x1258298: [], 0x6D510: []}
        for match in re.finditer(b"[\x00-\xff][\xf0-\xf7][\x00-\xff][\xf8-\xff]", source):
            at = match.start()
            if at % 2:
                continue
            high, low = struct.unpack("<HH", match.group())
            displacement = (high & 2047) << 12 | (low & 2047) << 1
            if displacement & 0x400000:
                displacement -= 0x800000
            target = at + 4 + displacement
            if target in calls:
                calls[target].append(at)
        self.assertEqual(calls, {0x1258298: [0x12578FC], 0x6D510: [0xA359C]})
        self.assertFalse(project.cries._original_ids.intersection(range(FIRST_CRY, FIRST_CRY + IMPORT_COUNT)))


if __name__ == "__main__":
    unittest.main()
