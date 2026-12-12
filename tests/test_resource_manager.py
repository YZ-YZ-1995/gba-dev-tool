from pathlib import Path
import hashlib
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import gba_tool.resource_manager as manager_module
from gba_tool.rom_profiles import verified_rom_path
from gba_tool.resource_manager import ResourceManager
from gba_tool.resources import (
    ResourceError, decode_indexed_bmp, encode_indexed_bmp,
    decode_indexed_png, encode_indexed_png,
    encode_bgr555_palette, lz77_compress,
    _decode_lz77,
)
from gba_tool.rom import GBA_BASE, RomError, RomImage


TABLES = {
    "front_sprite": {"offset": 0x200, "stride": 8, "compressed": True, "width": 64},
    "back_sprite": {"offset": 0x220, "stride": 8, "compressed": True, "width": 64},
    "normal_palette": {"offset": 0x240, "stride": 8, "compressed": True},
    "shiny_palette": {"offset": 0x260, "stride": 8, "compressed": True},
    "icon": {"offset": 0x280, "stride": 4, "compressed": False, "width": 32, "size": 1024},
}


def fixture(shared_front=False, shared_palette=False, overlapping_icon=False, overrun_front=False,
            palette_groups=False, short_front=False, legacy_icon_palette=False):
    data = bytearray(b"\xff" * 0x20000)
    palette = encode_bgr555_palette([(index * 17,) * 3 for index in range(16)])
    for species_id in range(4):
        for kind, table in TABLES.items():
            if kind == "front_sprite":
                offset = 0x1000 + species_id * 0x2000
                raw = bytes([species_id]) * (2048 if short_front and species_id == 2 else 4096)
                encoded = b"\x10" + len(raw).to_bytes(3, "little") + b"".join(b"\0" + raw[at:at + 8] for at in range(0, len(raw), 8))
                if overrun_front and species_id == 1:
                    encoded = lz77_compress(raw)
                    consumed = _decode_lz77(encoded, 4096)[1]
                    encoded = bytearray(encoded[:consumed])
                    encoded[-2] |= 0xF0
                    encoded = bytes(encoded)
            elif kind == "back_sprite":
                offset = 0x9000 + species_id * 0x1000
                encoded = lz77_compress(bytes([species_id]) * 2048)
            elif kind == "icon":
                offset = 0xF000 + species_id * (1000 if overlapping_icon else 0x800)
                encoded = bytes([species_id]) * 1024
            else:
                offset = (0xD000 if kind == "normal_palette" else 0xE000) + species_id * 0x80
                encoded = lz77_compress(palette + (b"\x1f\0" * 48 if palette_groups else b""))
            data[offset:offset + len(encoded)] = encoded
            struct.pack_into("<I", data, table["offset"] + species_id * table["stride"], offset + GBA_BASE)
        data[0x300 + species_id] = 0
    struct.pack_into("<I", data, 0x320, GBA_BASE + 0x12000)
    data[0x12000:0x12020] = palette
    for kind, enabled in (("front_sprite", shared_front), ("normal_palette", shared_palette)):
        if enabled:
            table = TABLES[kind]
            data[table["offset"] + 2 * table["stride"]:table["offset"] + 2 * table["stride"] + 4] = data[table["offset"] + table["stride"]:table["offset"] + table["stride"] + 4]
    if legacy_icon_palette:
        data[0x303] = 0x80
    return bytes(data)


class ResourceManagerTests(unittest.TestCase):
    def make_manager(self, **options):
        data = fixture(**options)
        patches = patch.multiple(manager_module, TABLES=TABLES, SPECIES_COUNT=4,
                                 ICON_PALETTE_IDS=0x300, ICON_PALETTE_TABLE=0x320,
                                 VERIFIED_SHA256=hashlib.sha256(data).hexdigest())
        patches.start()
        self.addCleanup(patches.stop)
        rom = RomImage(data)
        return rom, ResourceManager(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))

    def test_reject_unverified_source_and_reserved_species(self):
        rom = RomImage(fixture())
        with self.assertRaises(ResourceError):
            ResourceManager(rom, SimpleNamespace(id="ultimate-emerald-55", rom=rom))
        rom, manager = self.make_manager()
        for species_id in (0, 3, -1, True):
            with self.assertRaises(ResourceError):
                manager.list_resources(species_id)

    def test_relocated_species_resources_use_original_source_and_new_template(self):
        rom, manager = self.make_manager()
        adapter = manager.adapter
        original_layout = {manager_module.LAYOUT_KEYS[kind]: table["offset"] for kind, table in TABLES.items()}
        original_layout["icon_palette"] = 0x300
        layout = original_layout.copy()
        adapter.species_count = 4
        adapter.species_offset = lambda key: layout[key]
        rom.add_free_range(0x18000, 0x1F000)
        with rom.transaction("Synthetic verified species layout extension"):
            for kind, table in TABLES.items():
                offset, stride = table["offset"], table["stride"]
                rows = rom.source[offset:offset + 4 * stride]
                new = bytearray(rom.source[offset + stride:offset + 2 * stride])
                if stride == 8:
                    struct.pack_into("<H", new, 6 if kind in ("front_sprite", "back_sprite") else 4, 4)
                target = rom.allocate(5 * stride)
                rom.write(target, rows + new)
                layout[manager_module.LAYOUT_KEYS[kind]] = target
            target = rom.allocate(5)
            rom.write(target, rom.source[0x300:0x304] + rom.source[0x301:0x302])
            layout["icon_palette"] = target
        adapter.species_count = 5
        self.assertEqual([issue for issue in manager.validate() if issue["severity"] == "error"], [])
        self.assertEqual(manager.preview_image(4, "front_sprite"), manager.preview_image(1, "front_sprite"))
        self.assertEqual(manager._asset(4, "front_sprite", source=True)["offset"], manager._asset(1, "front_sprite", source=True)["offset"])
        self.assertEqual(manager._asset(2, "front_sprite", source=True)["pointer_offset"], TABLES["front_sprite"]["offset"] + 16)
        with self.assertRaises(ResourceError):
            manager.list_resources(3)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "new.bin"
            pixels = bytearray(manager._asset(4, "front_sprite")["decoded"])
            pixels[0] ^= 1
            path.write_bytes(pixels)
            self.assertTrue(manager.import_resource(4, "front_sprite", path)["changed"])
        self.assertNotEqual(manager._asset(4, "front_sprite")["offset"], manager._asset(1, "front_sprite")["offset"])
        self.assertEqual(manager._asset(1, "front_sprite")["decoded"], b"\x01" * 4096)
        self.assertEqual([issue for issue in manager.validate() if issue["severity"] == "error"], [])
        self.assertTrue(manager.copy_resource(2, 4, "front_sprite")["changed"])
        self.assertEqual([issue for issue in manager.validate() if issue["severity"] == "error"], [])
        rom.write(layout["front"] + 4 * 8 + 6, b"\x05\x00")
        self.assertTrue(any("metadata" in issue["message"] for issue in manager.validate()))
        rom.undo()
        rom.write(layout["icon_palette"] + 4, b"\xff")
        self.assertTrue(any("palette index" in issue["message"] for issue in manager.validate()))
        rom.undo()
        original_icon = manager._asset(1, "icon")["offset"]
        rom.write(layout["icon_palette"] + 1, b"\xff")
        self.assertEqual(manager._asset(1, "icon")["offset"], original_icon)
        self.assertTrue(any(issue["severity"] == "error" and "Species 1 icon" in issue["message"]
                            and "palette index" in issue["message"] for issue in manager.validate()))
        rom.undo()
        rom.write(layout["icon_palette"], b"\x01")
        self.assertTrue(any("reserved palette" in issue["message"] for issue in manager.validate()))
        rom.undo()
        rom.undo()
        rom.undo()
        rom.undo()
        adapter.species_count = 4
        layout.update(original_layout)
        self.assertEqual(rom.data, rom.source)
        with self.assertRaises(ResourceError):
            manager.list_resources(4)

    def test_extra_species_requires_relocated_layout_and_verified_count(self):
        rom, manager = self.make_manager()
        manager.adapter.species_count = 5
        with self.assertRaisesRegex(ResourceError, "relocated"):
            manager.list_resources(4)
        manager.adapter.species_count = 6
        with self.assertRaisesRegex(ResourceError, "count"):
            manager.list_resources(4)

    def test_unchanged_source_icon_palette_flags_are_preserved_as_warnings(self):
        rom, manager = self.make_manager(legacy_icon_palette=True)
        before = rom.data
        issues = manager.validate()
        self.assertEqual([issue for issue in issues if issue["severity"] == "error"], [])
        self.assertTrue(any(issue["severity"] == "warning" and "Species 3 icon" in issue["message"] for issue in issues))
        self.assertEqual(rom.data, before)
        rom.authorize(0x303, 0x304, "Synthetic existing unknown flag validation")
        rom.write(0x303, b"\x81")
        self.assertTrue(any(issue["severity"] == "error" and "palette index" in issue["message"] for issue in manager.validate()))
        rom.undo()
        self.assertEqual(rom.data, rom.source)

    def test_export_bmp_preserves_full_frames_and_noop_import_is_exact(self):
        rom, manager = self.make_manager()
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "front.bmp"
            manager.export_resource(1, "front_sprite", image)
            pixels, palette = decode_indexed_bmp(image.read_bytes())
            self.assertEqual((len(pixels[0]), len(pixels), len(palette)), (64, 128, 16))
            self.assertFalse(manager.import_resource(1, "front_sprite", image)["changed"])
            self.assertEqual(bytes(rom.data), rom.source)
            self.assertEqual(rom.history, [])
            with self.assertRaises(ResourceError):
                manager.export_resource(1, "front_sprite", image)

    def test_export_png_preserves_all_frames_and_noop_import_is_exact(self):
        rom, manager = self.make_manager(palette_groups=True)
        with tempfile.TemporaryDirectory() as directory:
            for kind, dimensions in (("front_sprite", (64, 128)), ("back_sprite", (64, 64)), ("icon", (32, 64))):
                with self.subTest(kind=kind):
                    path = Path(directory) / f"{kind}.png"
                    manager.export_resource(1, kind, path)
                    pixels, palette = decode_indexed_png(path.read_bytes())
                    self.assertEqual((len(pixels[0]), len(pixels), len(palette)), (*dimensions, 16))
                    self.assertFalse(manager.import_resource(1, kind, path)["changed"])
            self.assertEqual(bytes(rom.data), rom.source)
            self.assertEqual(rom.history, [])
            self.assertEqual(manager.write_regions, [])

    def test_preview_png_shiny_palette_full_frames_and_metadata_are_read_only(self):
        rom, manager = self.make_manager(palette_groups=True)
        shiny = manager._asset(1, "shiny_palette")
        updated = b"\xff\x7f" + shiny["decoded"][2:]
        with rom.transaction("Test shiny preview palette"):
            manager._replace(1, "shiny_palette", updated)
        before = bytes(rom.data), list(rom.regions), list(rom.allocations), len(rom.history)
        for kind, frame_width, frame_height, count in (("front_sprite", 64, 64, 2),
                                                      ("back_sprite", 64, 64, 1), ("icon", 32, 32, 2)):
            preview = manager.preview_image(1, kind)
            pixels, palette = decode_indexed_png(preview)
            self.assertEqual((len(pixels[0]), len(pixels)), (frame_width, frame_height * count))
            self.assertIn(b"tRNS\0", preview)
            metadata = next(asset for asset in manager.list_resources(1) if asset["kind"] == kind)
            self.assertEqual((metadata["frame_width"], metadata["frame_height"], metadata["frame_count"]),
                             (frame_width, frame_height, count))
            references = metadata["palette_references"]
            if kind == "icon":
                self.assertEqual((references[0]["offset"], references[0]["pointer_offset"],
                                  references[0]["palette_id_offset"], references[0]["index"]),
                                 (0x12000, 0x320, 0x301, 0))
            else:
                self.assertEqual([ref["kind"] for ref in references], ["normal_palette", "shiny_palette"])
                self.assertEqual(references[0]["offset"], 0xD080)
                self.assertEqual(references[0]["palette_count"], 4)
                self.assertNotEqual(palette, decode_indexed_png(manager.preview_image(1, kind, shiny=True))[1])
        self.assertEqual((bytes(rom.data), list(rom.regions), list(rom.allocations), len(rom.history)), before)
        with self.assertRaises(ResourceError):
            manager.preview_image(1, "normal_palette")

    def test_png_import_changes_pixels_and_first_palette_only_with_undo(self):
        rom, manager = self.make_manager(palette_groups=True)
        original_palette = manager._asset(1, "normal_palette")["decoded"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "front.png"
            manager.export_resource(1, "front_sprite", path)
            pixels, palette = decode_indexed_png(path.read_bytes())
            pixels[0][0] = 3
            palette[0] = (255, 0, 0)
            path.write_bytes(encode_indexed_png(pixels, palette, transparent_index=0))
            self.assertTrue(manager.import_resource(1, "front_sprite", path)["changed"])
            self.assertEqual(decode_indexed_png(manager.preview_image(1, "front_sprite"))[0], pixels)
            current_palette = manager._asset(1, "normal_palette")["decoded"]
            self.assertEqual(current_palette[:32], encode_bgr555_palette(palette))
            self.assertEqual(current_palette[32:], original_palette[32:])
            self.assertEqual(len(rom.history), 1)
            rom.undo()
            self.assertEqual(bytes(rom.data), rom.source)

    def test_png_import_rejects_frame_loss_shared_icon_palette_and_malformed_crc(self):
        rom, manager = self.make_manager()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "icon.png"
            manager.export_resource(1, "icon", path)
            pixels, palette = decode_indexed_png(path.read_bytes())
            palette[0] = (255, 0, 0)
            path.write_bytes(encode_indexed_png(pixels, palette))
            with self.assertRaises(ResourceError):
                manager.import_resource(1, "icon", path)
            path = Path(directory) / "front.png"
            manager.export_resource(1, "front_sprite", path)
            pixels, palette = decode_indexed_png(path.read_bytes())
            path.write_bytes(encode_indexed_png(pixels[:64], palette))
            with self.assertRaises(ResourceError):
                manager.import_resource(1, "front_sprite", path)
            corrupt = bytearray(encode_indexed_png(pixels, palette))
            corrupt[-1] ^= 1
            path.write_bytes(corrupt)
            with self.assertRaises(ResourceError):
                manager.import_resource(1, "front_sprite", path)
        self.assertEqual(bytes(rom.data), rom.source)
        self.assertEqual(rom.history, [])

    def test_copy_resource_changes_only_target_pointer_and_undo_restores_exact_bytes(self):
        rom, manager = self.make_manager()
        source = manager._asset(1, "front_sprite")
        target = manager._asset(2, "front_sprite")
        source_data = rom.read(source["offset"], source["size"])
        expected = bytearray(rom.source)
        struct.pack_into("<I", expected, target["pointer_offset"], source["offset"] + GBA_BASE)
        result = manager.copy_resource(1, 2, "front_sprite")
        self.assertTrue(result["changed"])
        self.assertEqual(bytes(rom.data), bytes(expected))
        self.assertEqual(manager._asset(2, "front_sprite")["decoded"], source["decoded"])
        self.assertEqual(rom.read(source["offset"], source["size"]), source_data)
        self.assertEqual(manager.validate(), [])
        self.assertEqual(len(rom.history), 1)
        self.assertEqual(rom.allocations, [])
        self.assertEqual(manager.write_regions, [])
        self.assertFalse(manager.copy_resource(1, 2, "front_sprite")["changed"])
        self.assertFalse(manager.copy_resource(1, 1, "front_sprite")["changed"])
        self.assertEqual(len(rom.history), 1)
        rom.undo()
        self.assertEqual(bytes(rom.data), rom.source)
        rom.redo()
        self.assertEqual(bytes(rom.data), bytes(expected))

    def test_pinned_encoded_import_uses_only_its_approved_planned_slot(self):
        rom, manager = self.make_manager(shared_front=True)
        rom.add_free_range(0x18000, 0x19000)
        decoded = b'\x35' * 4096
        encoded = lz77_compress(decoded)
        with rom.transaction('Place pinned encoded art'):
            manager._replace(1, 'front_sprite', decoded, encoded, at=0x18800)
        self.assertEqual(manager._asset(1, 'front_sprite')['offset'], 0x18800)
        self.assertEqual(manager._asset(1, 'front_sprite')['decoded'], decoded)
        self.assertEqual(manager._asset(2, 'front_sprite')['decoded'], b'\x01'*4096)
        rom.undo()
        self.assertEqual(rom.data, rom.source)
        with self.assertRaisesRegex(RomError, 'outside approved'):
            with rom.transaction('Reject unapproved planned slot'):
                manager._replace(1, 'front_sprite', decoded, encoded, at=0x17000)
        self.assertEqual(rom.data, rom.source)
        self.assertEqual(rom.allocations, [])

    def test_copy_resource_reused_data_requires_copy_on_write(self):
        rom, manager = self.make_manager()
        manager.copy_resource(1, 2, "front_sprite")
        before = bytes(rom.data)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "front.bin"
            original = manager._asset(2, "front_sprite")["decoded"]
            path.write_bytes(b"\x21" + original[1:])
            with self.assertRaises(RomError):
                manager.import_resource(2, "front_sprite", path)
        self.assertEqual(bytes(rom.data), before)
        self.assertEqual(manager._asset(1, "front_sprite")["decoded"], original)
        self.assertEqual(len(rom.history), 1)

    def test_copy_resource_rejects_mismatched_frames_reserved_ids_and_corrupt_metadata(self):
        rom, manager = self.make_manager(short_front=True)
        with self.assertRaises(ResourceError):
            manager.copy_resource(1, 2, "front_sprite")
        for source, target in ((0, 1), (1, 3), (True, 1)):
            with self.subTest(source=source, target=target), self.assertRaises(ResourceError):
                manager.copy_resource(source, target, "icon")
        self.assertEqual(bytes(rom.data), rom.source)
        at = manager._pointer_at(1, "normal_palette")
        rom.write(at + 4, b"\0" * 4)
        before = bytes(rom.data)
        with self.assertRaises(ResourceError):
            manager.copy_resource(1, 2, "normal_palette")
        self.assertEqual(bytes(rom.data), before)

    def test_copy_resource_does_not_introduce_legacy_lz_overruns(self):
        rom, manager = self.make_manager(overrun_front=True)
        with self.assertRaises(ResourceError):
            manager.copy_resource(1, 2, "front_sprite")
        self.assertEqual(bytes(rom.data), rom.source)
        self.assertEqual(rom.history, [])

    def test_local_png_roundtrip_is_byte_exact_and_castform_keeps_full_sheet(self):
        from gba_tool.adapters import detect_adapter

        source = verified_rom_path()
        if source is None:
            self.skipTest("Verified local Ultimate Emerald 5.5 ROM is unavailable")
        initial_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        rom = RomImage.from_file(source)
        manager = ResourceManager(rom, detect_adapter(rom))
        with tempfile.TemporaryDirectory() as directory:
            for species_id in (1, 201, 308, 385):
                for kind in ("front_sprite", "back_sprite", "icon"):
                    path = Path(directory) / f"{species_id}-{kind}.png"
                    manager.export_resource(species_id, kind, path)
                    self.assertFalse(manager.import_resource(species_id, kind, path)["changed"])
                    self.assertTrue(manager.preview_image(species_id, kind, shiny=True).startswith(b"\x89PNG"))
            castform = next(asset for asset in manager.list_resources(385) if asset["kind"] == "front_sprite")
            self.assertEqual((castform["height"], castform["frame_count"]), (256, 4))
            self.assertEqual(castform["palette_references"][0]["palette_count"], 4)
        self.assertEqual(bytes(rom.data), rom.source)
        self.assertEqual(rom.history, [])
        self.assertEqual(manager.write_regions, [])
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), initial_hash)

    def test_unique_inplace_import_and_undo_redo(self):
        rom, manager = self.make_manager()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "front.bin"
            original = manager._asset(1, "front_sprite")
            replacement = b"\x21" + original["decoded"][1:]
            path.write_bytes(replacement)
            self.assertTrue(manager.import_resource(1, "front_sprite", path)["changed"])
            self.assertEqual(manager._asset(1, "front_sprite")["offset"], original["offset"])
            self.assertEqual(manager._asset(1, "front_sprite")["decoded"], replacement)
            regions = manager.write_regions
            fresh_rom = RomImage(rom.source)
            fresh = ResourceManager(fresh_rom, SimpleNamespace(id="ultimate-emerald-55", rom=fresh_rom))
            fresh.restore_write_regions(regions)
            self.assertEqual(fresh.write_regions, regions)
            with self.assertRaises(ResourceError):
                fresh.restore_write_regions([[0x10, 0x20]])
            with self.assertRaises(ResourceError):
                fresh.restore_write_regions([[regions[0][0], regions[0][1] - 1]])
            self.assertEqual(len(rom.history), 1)
            rom.undo()
            self.assertEqual(bytes(rom.data), rom.source)
            rom.redo()
            self.assertEqual(manager._asset(1, "front_sprite")["decoded"], replacement)

    def test_shared_asset_needs_approved_space_then_copies_without_side_effect(self):
        rom, manager = self.make_manager(shared_front=True)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "front.bin"
            original = manager._asset(2, "front_sprite")
            replacement = b"\x21" + original["decoded"][1:]
            path.write_bytes(replacement)
            with self.assertRaises(RomError):
                manager.import_resource(1, "front_sprite", path)
            self.assertEqual(bytes(rom.data), rom.source)
            rom.add_free_range(0x18000, 0x1F000)
            manager.import_resource(1, "front_sprite", path)
            self.assertNotEqual(manager._asset(1, "front_sprite")["offset"], original["offset"])
            self.assertEqual(manager._asset(2, "front_sprite")["decoded"], original["decoded"])
            rom.undo()
            self.assertEqual(bytes(rom.data), rom.source)
            self.assertEqual(rom.allocations, [])

    def test_overlapping_icon_requires_relocation(self):
        rom, manager = self.make_manager(overlapping_icon=True)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "icon.bin"
            original = manager._asset(1, "icon")
            path.write_bytes(b"\x21" + original["decoded"][1:])
            with self.assertRaises(RomError):
                manager.import_resource(1, "icon", path)
            self.assertEqual(bytes(rom.data), rom.source)

    def test_sprite_palette_failure_rolls_back_pixels(self):
        rom, manager = self.make_manager(shared_palette=True)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "front.bmp"
            manager.export_resource(1, "front_sprite", path)
            pixels, palette = decode_indexed_bmp(path.read_bytes())
            pixels[0][0] = 3
            palette[0] = (255, 0, 0)
            path.write_bytes(encode_indexed_bmp(pixels, palette))
            with self.assertRaises(RomError):
                manager.import_resource(1, "front_sprite", path)
            self.assertEqual(bytes(rom.data), rom.source)
            self.assertEqual(rom.history, [])

    def test_reject_frame_loss_and_icon_palette_changes(self):
        rom, manager = self.make_manager()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "icon.bmp"
            manager.export_resource(1, "icon", path)
            pixels, palette = decode_indexed_bmp(path.read_bytes())
            palette[0] = (255, 0, 0)
            path.write_bytes(encode_indexed_bmp(pixels, palette))
            with self.assertRaises(ResourceError):
                manager.import_resource(1, "icon", path)
            path = Path(directory) / "front.bin"
            path.write_bytes(b"\0" * 2048)
            with self.assertRaises(ResourceError):
                manager.import_resource(1, "front_sprite", path)
            self.assertEqual(bytes(rom.data), rom.source)

    def test_legacy_source_overrun_is_previewed_but_never_introduced_by_import(self):
        rom, manager = self.make_manager(overrun_front=True)
        self.assertEqual(manager._asset(1, "front_sprite")["decoded_size"], 4096)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "front.lz"
            manager.export_resource(1, "front_sprite", path)
            self.assertFalse(manager.import_resource(1, "front_sprite", path)["changed"])
            changed = bytearray(path.read_bytes())
            changed[5] ^= 1
            path.write_bytes(changed)
            with self.assertRaises(ResourceError):
                manager.import_resource(1, "front_sprite", path)
            self.assertEqual(bytes(rom.data), rom.source)

    def test_validate_rejects_corrupt_pointer_short_frames_and_changed_metadata(self):
        rom, manager = self.make_manager()
        self.assertEqual(manager.validate(), [])
        pointer_at = manager._pointer_at(1, "front_sprite")
        rom.write(pointer_at, b"\0" * 4)
        self.assertTrue(any(issue["severity"] == "error" for issue in manager.validate()))
        rom.undo()
        original = manager._asset(1, "front_sprite")
        rom.authorize(original["offset"], original["offset"] + original["size"], "test resource")
        rom.write(original["offset"], lz77_compress(bytes(2048)))
        self.assertTrue(any("frame count" in issue["message"] for issue in manager.validate()))
        rom.undo()
        rom.write(pointer_at + 4, b"\0" * 4)
        self.assertTrue(any("metadata" in issue["message"] for issue in manager.validate()))

    def test_patch_can_authorize_only_a_unique_verified_asset(self):
        rom, manager = self.make_manager()
        asset = manager._asset(1, "front_sprite")
        manager.authorize_patch_region(asset["offset"] + 3, asset["offset"] + 10)
        self.assertEqual(manager.write_regions, [[asset["offset"], asset["offset"] + asset["size"]]])
        for start, end in ((0x10, 0x20), (asset["offset"] - 1, asset["offset"] + 1),
                           (asset["offset"], asset["offset"] + asset["size"] + 1), (1, 1), (True, 2)):
            with self.subTest(start=start, end=end), self.assertRaises(ResourceError):
                manager.authorize_patch_region(start, end)

    def test_patch_cannot_authorize_shared_or_overlapping_assets(self):
        rom, manager = self.make_manager(shared_front=True, overlapping_icon=True)
        for kind in ("front_sprite", "icon"):
            asset = manager._asset(1, kind)
            with self.subTest(kind=kind), self.assertRaises(ResourceError):
                manager.authorize_patch_region(asset["offset"], asset["offset"] + 1)
        self.assertEqual(manager.write_regions, [])


if __name__ == "__main__":
    unittest.main()
