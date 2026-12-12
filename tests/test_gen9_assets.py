"""Pinned indexed art, palette fidelity and whole-batch rollback."""

import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import gen9_assets
from gba_tool.capacity import apply as grow_capacity
from gba_tool.project import Project
from gba_tool.resources import (ResourceError, decode_4bpp_tiles,
                                decode_indexed_png, encode_bgr555_palette)
from gba_tool.rom_profiles import verified_rom_path


HAS_SOURCES = (gen9_assets.MANIFEST_PATH.exists()
               and (gen9_assets.SOURCE_ROOT / "provenance.json").exists())


@unittest.skipUnless(HAS_SOURCES, "pinned upstream asset snapshot is unavailable")
class SourceAssetsTests(unittest.TestCase):
    def test_all_species_resolve_with_exact_native_icon_palette_indices(self):
        manifest = json.loads(gen9_assets.MANIFEST_PATH.read_text(encoding="utf-8"))
        accepted = []
        for row in manifest["species"]:
            loaded = gen9_assets.load_assets(row["source_symbol"])
            self.assertEqual({key: len(value) for key, value in loaded["assets"].items()},
                             {"front_sprite": 4096, "back_sprite": 2048,
                              "normal_palette": 32, "shiny_palette": 32, "icon": 1024})
            self.assertEqual(loaded["icon_palette_index"], int(row["icon_palette_index"]))
            accepted.append(loaded)
        self.assertEqual(len(accepted), 120)

    def test_pixel_indices_and_registered_palettes_survive_conversion(self):
        loaded = gen9_assets.load_assets("SPECIES_SPRIGATITO")
        base = gen9_assets.SOURCE_ROOT / "graphics/pokemon/sprigatito"
        pixels, _ = decode_indexed_png((base / "front.png").read_bytes())
        self.assertEqual(decode_4bpp_tiles(loaded["assets"]["front_sprite"], 64, 128),
                         pixels + pixels)
        self.assertTrue(loaded["front_frame_duplicated"])
        back, embedded = decode_indexed_png((base / "back.png").read_bytes())
        self.assertEqual(decode_4bpp_tiles(loaded["assets"]["back_sprite"], 64, 64), back)
        lines = (base / "normal.pal").read_text().splitlines()
        expected = encode_bgr555_palette([tuple(map(int, line.split())) for line in lines[3:]])
        self.assertEqual(loaded["assets"]["normal_palette"], expected.ljust(32, b"\0"))
        self.assertNotEqual(expected, encode_bgr555_palette(embedded))

    def test_changed_source_bytes_and_wrong_commit_are_rejected(self):
        original = json.loads(gen9_assets.MANIFEST_PATH.read_text(encoding="utf-8"))
        row = next(row for row in original["species"]
                   if row["source_symbol"] == "SPECIES_SPRIGATITO")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(gen9_assets.SOURCE_ROOT / "provenance.json", root / "provenance.json")
            for resource in row["resources"].values():
                relative = resource["variants"][0]["path"]
                destination = root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(gen9_assets.SOURCE_ROOT / relative, destination)
            manifest = root / "assets.json"
            manifest.write_text(json.dumps({**original, "species": [row]}), encoding="utf-8")
            palette = root / row["resources"]["palette"]["variants"][0]["path"]
            palette.write_bytes(palette.read_bytes() + b"\n")
            with self.assertRaisesRegex(ResourceError, "SHA-256"):
                gen9_assets.load_assets("SPECIES_SPRIGATITO", source_root=root, manifest_path=manifest)
            manifest.write_text(json.dumps({**original, "commit": "wrong"}), encoding="utf-8")
            with self.assertRaisesRegex(ResourceError, "pinned upstream commit"):
                gen9_assets.load_assets("SPECIES_SPRIGATITO", source_root=root, manifest_path=manifest)

    def test_transparency_outside_index_zero_is_rejected(self):
        # The shared PNG codec validates tRNS before indexed pixels reach the importer.
        from gba_tool.resources import encode_indexed_png
        data = encode_indexed_png([[0] * 8 for _ in range(8)], [(0, 0, 0), (8, 8, 8)],
                                  transparent_index=1)
        with self.assertRaisesRegex(ResourceError, "index 0"):
            decode_indexed_png(data)


@unittest.skipUnless(HAS_SOURCES and verified_rom_path(), "verified ROM or pinned art is unavailable")
class AssetImportTests(unittest.TestCase):
    def test_batch_round_trip_failure_rollback_and_saved_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), Path(directory) / "project")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY art import arena; FF bytes do not prove gameplay safety")
            grow_capacity(project, {"species": 2})
            mapping = {"SPECIES_SPRIGATITO": 1200, "SPECIES_FLORAGATO": 1201}
            before = project.rom.data
            allocations = project.rom.allocations.copy()
            history = len(project.rom.history)
            replace = project.resources._replace
            calls = 0

            def fail_second_species(*args, **kwargs):
                nonlocal calls
                calls += 1
                if calls == 6:
                    raise ResourceError("injected second-species allocation failure")
                return replace(*args, **kwargs)

            with project.rom.transaction("Outer operation catches failed batch"):
                with patch.object(project.resources, "_replace", side_effect=fail_second_species):
                    with self.assertRaisesRegex(ResourceError, "second-species"):
                        gen9_assets.import_assets(project, mapping)
                self.assertEqual(project.rom.data, before)
                self.assertEqual(project.rom.allocations, allocations)
            self.assertEqual(len(project.rom.history), history)
            plan = gen9_assets.plan_assets(project, {"SPECIES_UNKNOWN": 1200})
            self.assertEqual(len(plan["refused"]), 1)
            with self.assertRaisesRegex(ResourceError, "without writes"):
                gen9_assets.import_assets(project, {"SPECIES_UNKNOWN": 1200})
            self.assertEqual(project.rom.data, before)
            report = gen9_assets.import_assets(project, mapping)
            self.assertTrue(report["applied"])
            self.assertEqual(len(project.rom.history), history + 1)
            expected = project.rom.data
            for symbol, target in mapping.items():
                loaded = gen9_assets.load_assets(symbol)
                for kind, raw in loaded["assets"].items():
                    self.assertEqual(project.resources._asset(target, kind)["decoded"], raw)
                png = project.resources.preview_image(target, "front_sprite")
                pixels, _ = decode_indexed_png(png)
                self.assertEqual(pixels, decode_4bpp_tiles(loaded["assets"]["front_sprite"], 64, 128))
            self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, expected)
            project.rom.undo()
            self.assertEqual(project.rom.data, before)
            self.assertEqual(project.rom.allocations, allocations)

    def test_five_icons_install_unused_palettes_preserve_users_and_native_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), Path(directory) / "project")
            project.approve_free(0x1F80000, 0x2000000,
                                 "TEST-ONLY icon palette arena; FF bytes do not prove gameplay safety")
            grow_capacity(project, {"species": 5})
            symbols = ("SPECIES_IRON_MOTH", "SPECIES_IRON_CROWN", "SPECIES_HYDRAPPLE",
                       "SPECIES_GOUGING_FIRE", "SPECIES_IRON_BOULDER")
            mapping = {symbol: 1200 + index for index, symbol in enumerate(symbols)}
            resources, rom = project.resources, project.rom
            palette_ids = resources._layout_offset("icon_palette", gen9_assets.ICON_PALETTE_IDS)
            with rom.transaction("Existing user icon uses palette 3"):
                rom.write(palette_ids + 1200, b"\x03")
            conflict = rom.data
            report = gen9_assets.plan_assets(project, mapping)
            self.assertTrue(any("existing user icons" in row["reason"] for row in report["refused"]))
            with self.assertRaisesRegex(ResourceError, "existing user icons"):
                gen9_assets.import_assets(project, mapping)
            self.assertEqual(rom.data, conflict)
            rom.undo()
            before, allocations = rom.data, rom.allocations.copy()
            replace = resources._replace
            calls = 0

            def fail_after_palette_install(*args, **kwargs):
                nonlocal calls
                calls += 1
                if calls == 6:
                    raise ResourceError("injected failure after new palette installation")
                return replace(*args, **kwargs)

            with patch.object(resources, "_replace", side_effect=fail_after_palette_install):
                with self.assertRaisesRegex(ResourceError, "new palette installation"):
                    gen9_assets.import_assets(project, mapping)
            self.assertEqual(rom.data, before)
            self.assertEqual(rom.allocations, allocations)
            self.assertTrue(gen9_assets.import_assets(project, mapping)["applied"])
            for index in (0, 1, 2, 4):
                at = gen9_assets.ICON_PALETTE_TABLE + index * 8
                self.assertEqual(rom.read(at, 8), rom.source[at:at + 8])
            self.assertEqual(rom.read(0xDDE1F8, 6 * 32), rom.source[0xDDE1F8:0xDDE1F8 + 6 * 32])
            for symbol, target in mapping.items():
                source = gen9_assets.load_assets(symbol)
                png = resources.preview_image(target, "icon")
                pixels, colors = decode_indexed_png(png)
                self.assertEqual(pixels, decode_4bpp_tiles(source["assets"]["icon"], 32, 64))
                self.assertEqual(encode_bgr555_palette(colors), source["icon_palette"])
            self.assertEqual([issue for issue in project.validate() if issue["severity"] == "error"], [])
            self.check_native_icon_dispatch(project)
            installed = rom.data
            project.save()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.rom.data, installed)
            self.assertEqual([issue for issue in reopened.validate() if issue["severity"] == "error"], [])
            rom.undo()
            self.assertEqual(rom.data, before)
            self.assertEqual(rom.allocations, allocations)

    def check_native_icon_dispatch(self, project):
        research = gen9_assets.ROOT / "artifacts/research_lib"
        if not (research / "unicorn").exists():
            return
        sys.path.insert(0, str(research))
        try:
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
            from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP
        finally:
            sys.path.remove(str(research))
        for entry, callee in ((0xD2F04, 0x8744), (0xD2F9C, 0x884C)):
            emulator = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
            emulator.mem_map(0x08000000, 0x2000000)
            emulator.mem_write(0x08000000, project.rom.data)
            emulator.mem_map(0x03000000, 0x8000)
            emulator.reg_write(UC_ARM_REG_SP, 0x03007F00)
            emulator.reg_write(UC_ARM_REG_LR, 0x03000001)
            observed = []

            def code(uc, address, size, user_data):
                if address == 0x03000000:
                    uc.emu_stop()
                elif address == 0x08000000 + callee:
                    argument = uc.reg_read(UC_ARM_REG_R0)
                    if callee == 0x8744:
                        pointer, tag, _ = struct.unpack("<IHH", uc.mem_read(argument, 8))
                        index = len(observed)
                        self.assertEqual(bytes(uc.mem_read(pointer, 32)),
                                         project.rom.read(project.rom.pointer(
                                             gen9_assets.ICON_PALETTE_TABLE + index * 8), 32))
                        observed.append(tag)
                    else:
                        observed.append(argument)
                    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

            emulator.hook_add(UC_HOOK_CODE, code)
            emulator.emu_start(0x08000001 + entry, 0, count=300)
            self.assertEqual(observed, list(range(0xDAC0, 0xDAC6)))


if __name__ == "__main__":
    unittest.main()
