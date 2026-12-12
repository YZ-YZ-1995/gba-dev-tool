from pathlib import Path
from types import SimpleNamespace
import hashlib
import struct
import tempfile
import unittest
from unittest.mock import patch
import wave

import gba_tool.cries as cry_module
from gba_tool.cries import CryManager, bdpcm_size, decode_bdpcm
from gba_tool.resources import ResourceError
from gba_tool.rom import GBA_BASE, RomError, RomImage


def fixture(reverse_dispatch_valid=True):
    data = bytearray(b"\xff" * 0x20000)
    tables = (0x200, 0x3B00)
    for index in range(1200):
        pointer = 0xA000 + (index % 388) * 64
        # Two independent blocks; the second resets its predictor.
        value = (index % 388) % 256
        payload = bytes((value, 1)) + bytes(31) + bytes(((value + 1) % 256,))
        struct.pack_into("<HHIII", data, pointer, 1, 0, 10764288, 0, 64)
        data[pointer + 16:pointer + 50] = payload
        for reverse, table in enumerate(tables):
            struct.pack_into("<BBBBIBBBB", data, table + index * 12,
                             0x30 if reverse else 0x20, 60, 0, 0,
                             GBA_BASE + pointer, 255, 0, 255, 0)
    for index in range(25):
        struct.pack_into("<H", data, 0x7400 + index * 2, 274)
    for index in range(923):
        struct.pack_into("<H", data, 0x7500 + index * 2, 274)
    struct.pack_into("<H", data, 0x7400, 251)
    struct.pack_into("<H", data, 0x7402, 252)
    struct.pack_into("<H", data, 0x7500, 1)
    struct.pack_into("<H", data, 0x7500 + (412 - 277) * 2, 0)
    struct.pack_into("<I", data, 0x7D00,
                     cry_module.REVERSE_DISPATCH_TARGET if reverse_dispatch_valid else 0x0869EF24)
    return bytes(data)


class BdpcmTests(unittest.TestCase):
    def test_absolute_first_sample_low_second_then_high_low_and_wrap(self):
        self.assertEqual(decode_bdpcm(bytes((126, 1, 0x21, 0x8F)), 6),
                         bytes((126, 127, 131, 132, 68, 67)))
        self.assertEqual(decode_bdpcm(bytes((10, 0xF1)), 2), bytes((10, 11)))
        self.assertEqual(decode_bdpcm(bytes((255, 1)), 2), bytes((255, 0)))

    def test_exact_blocks_partial_tail_and_predictor_reset(self):
        encoded = b"\x80\0" + bytes(31) + b"\x05\x01"
        self.assertEqual(decode_bdpcm(encoded, 66), b"\x80" * 64 + b"\x05\x06")
        self.assertEqual([bdpcm_size(n) for n in (1, 2, 3, 4, 63, 64, 65, 66)],
                         [1, 2, 3, 3, 33, 33, 34, 35])

    def test_reject_invalid_size_type_truncation_and_trailing_payload(self):
        for size in (0, -1, True, 0x100001):
            with self.assertRaises(ResourceError):
                bdpcm_size(size)
        for payload in (b"", b"\0\0"):
            with self.assertRaises(ResourceError):
                decode_bdpcm(payload, 1)
        with self.assertRaises(ResourceError):
            decode_bdpcm("\0", 1)

    def test_signed_and_typed_memoryviews_are_normalized(self):
        self.assertEqual(decode_bdpcm(memoryview(b"\xff\x01").cast("b"), 2), b"\xff\x00")
        with self.assertRaises(ResourceError):
            decode_bdpcm(memoryview(b"\x00\x00").cast("H"), 1)


class CryManagerTests(unittest.TestCase):
    def make_manager(self, **options):
        data = fixture(**options)
        patches = patch.multiple(cry_module, VERIFIED_SHA256=hashlib.sha256(data).hexdigest(),
                                 TONE_TABLES=(0x200, 0x3B00), SPECIAL_MAPPING=0x7400,
                                 LATER_MAPPING=0x7500, REVERSE_DISPATCH_LITERAL=0x7D00)
        patches.start()
        self.addCleanup(patches.stop)
        rom = RomImage(data)
        return rom, CryManager(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))

    def test_fingerprint_species_and_reverse_validation(self):
        rom = RomImage(fixture())
        with self.assertRaises(ResourceError):
            CryManager(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        rom, manager = self.make_manager()
        for species in (0, 1200, True, -1):
            with self.assertRaises(ResourceError):
                manager.read(species)
        with self.assertRaises(ResourceError):
            manager.read(1, reverse=1)

    def test_new_species_mapping_is_dynamic_but_existing_reserved_cries_stay_protected(self):
        rom, manager = self.make_manager()
        at = cry_module.LATER_MAPPING + 923 * 2
        self.assertFalse(rom._writable(at, at + 2))
        with self.assertRaises(ResourceError):
            manager.read(1200)
        rom.authorize(at, at + 2, "Synthetic verified species manager cry slot")
        rom.write(at, b"\x00\x00")
        manager.adapter.species_count = 1201
        self.assertEqual(manager.read(1200)["cry_id"], 0)
        self.assertIn(1200, manager.read(1)["shared_species"])
        self.assertEqual(manager.validate(), [])
        original = manager.read(277)["cry_id"]
        self.assertTrue(manager.copy_cry(2, 1200)["changed"])
        self.assertEqual(manager.read(1200)["cry_id"], 1)
        self.assertEqual(manager.read(277)["cry_id"], original)
        self.assertEqual(manager.validate(), [])
        with self.assertRaisesRegex(ResourceError, "Reserved"):
            manager.copy_cry(2, 1199)
        rom.write(at, struct.pack("<H", 1198))
        self.assertTrue(any("Species 1200" in issue["message"] for issue in manager.validate()))
        rom.undo()
        rom.undo()
        rom.undo()
        manager.adapter.species_count = 1200
        self.assertEqual(rom.data, rom.source)
        with self.assertRaises(ResourceError):
            manager.read(1200)
        manager.adapter.species_count = 1202
        with self.assertRaisesRegex(ResourceError, "count"):
            manager.read(1200)

    def test_native_mapping_boundaries_and_metadata(self):
        rom, manager = self.make_manager()
        for species, index in ((1, 0), (251, 250), (252, 251), (253, 252),
                               (276, 274), (277, 1), (278, 274), (1199, 274)):
            info = manager.read(species)
            self.assertEqual(info["cry_id"], index)
            self.assertEqual((info["sample_count"], info["sample_rate"]), (65, 10512))
        self.assertIn(277, manager.read(2)["shared_species"])
        self.assertFalse(manager.read(2)["editable"])
        self.assertTrue(manager.read(900)["editable"])
        self.assertEqual(manager.validate(), [])
        self.assertEqual(rom.history, [])

    def test_export_real_bdpcm_to_wav_reverse_and_no_overwrite(self):
        rom, manager = self.make_manager()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cry.wav"
            result = manager.export_wav(3, path)
            with wave.open(str(path), "rb") as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 1, 10512))
                pcm = wav.readframes(65)
                self.assertEqual(pcm, bytes((130,)) + bytes((131,)) * 64)
            self.assertEqual(result["sample_count"], 65)
            reverse_path = path.with_name("reverse.wav")
            manager.export_wav(3, reverse_path, reverse=True)
            with wave.open(str(reverse_path), "rb") as wav:
                self.assertEqual(wav.readframes(65), pcm[::-1])
            with self.assertRaises(ResourceError):
                manager.export_wav(3, path)
            with self.assertRaises(ResourceError):
                manager.export_wav(3, path.with_suffix(".gba"))
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.history, [])

    def test_mapping_copy_changes_only_target_and_supports_undo_redo(self):
        rom, manager = self.make_manager()
        other = manager.read(901)
        before = manager.read(900)
        self.assertTrue(manager.copy_cry(3, 900)["changed"])
        self.assertEqual(manager.read(900)["cry_id"], 2)
        self.assertEqual(manager.read(901)["cry_id"], other["cry_id"])
        self.assertEqual(len(rom.history), 1)
        self.assertEqual(len(rom.history[0].changes), 1)
        self.assertEqual(manager.validate(), [])
        rom.undo()
        self.assertEqual(manager.read(900)["cry_id"], before["cry_id"])
        rom.redo()
        self.assertEqual(manager.read(900)["cry_id"], 2)

    def test_direct_unique_tones_copy_both_directions_and_noop(self):
        rom, manager = self.make_manager()
        self.assertTrue(manager.copy_cry(4, 3)["changed"])
        self.assertEqual(manager.read(3)["wave_offset"], manager.read(4)["wave_offset"])
        self.assertEqual(manager.read(3, True)["wave_offset"], manager.read(4, True)["wave_offset"])
        self.assertEqual(len(rom.history[0].changes), 2)
        self.assertFalse(manager.copy_cry(4, 3)["changed"])
        self.assertEqual(len(rom.history), 1)
        self.assertEqual(manager.validate(), [])
        rom.undo()
        self.assertNotEqual(manager.read(3)["wave_offset"], manager.read(4)["wave_offset"])

    def test_shared_direct_and_reserved_targets_fail_without_writes(self):
        rom, manager = self.make_manager()
        for target in (1, 2, 412, 1199):
            with self.assertRaises(ResourceError):
                manager.copy_cry(3, target)
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.history, [])

    def test_validation_rejects_unverified_mapping_and_descriptor(self):
        rom, manager = self.make_manager()
        rom.write(0x7502, struct.pack("<H", 1199))
        self.assertTrue(any("unverified source cry index" in issue["message"] for issue in manager.validate()))
        rom.undo()
        rom.write(0x7502, struct.pack("<H", 1200))
        self.assertTrue(any("exceeds" in issue["message"] for issue in manager.validate()))
        rom.undo()
        rom.write(0x200 + 2 * 12, b"\x21")
        self.assertTrue(any("unsupported tone descriptor" in issue["message"] for issue in manager.validate()))
        with self.assertRaises(ResourceError):
            manager.export_wav(3, Path("unused.wav"))

    def test_samples_have_no_write_authorization(self):
        rom, manager = self.make_manager()
        info = manager.read(3)
        with self.assertRaises(RomError):
            rom.write(info["wave_offset"] + 16, b"\0")
        # A caller granting its own permission still cannot pass the manager validator.
        rom.authorize(info["wave_offset"], info["wave_offset"] + 50, "test forged sample")
        rom.write(info["wave_offset"] + 16, b"\0")
        self.assertTrue(any("read-only" in issue["message"] for issue in manager.validate()))

    def test_reserved_mapping_change_is_reported(self):
        rom, manager = self.make_manager()
        rom.write(0x7500 + (412 - 277) * 2, struct.pack("<H", 2))
        self.assertTrue(any("reserved species" in issue["message"] for issue in manager.validate()))

    def test_reserved_tone_change_is_reported(self):
        rom, manager = self.make_manager()
        rom.write(0x200, rom.read(0x200 + 2 * 12, 12))
        self.assertTrue(any("reserved species tone" in issue["message"] for issue in manager.validate()))

    def test_source_broken_reverse_dispatch_is_visible_without_mutation(self):
        rom, manager = self.make_manager(reverse_dispatch_valid=False)
        self.assertFalse(manager.read(3)["reverse_dispatch_valid"])
        issues = manager.validate()
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["severity"], "warning")
        self.assertIn("offline", issues[0]["message"])
        self.assertEqual(rom.history, [])


if __name__ == "__main__":
    unittest.main()
