from base64 import b64decode
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
import struct
import unittest
from unittest.mock import patch
import zlib

from gba_tool import scene_maps
from gba_tool.rom import GBA_BASE


class AtlasTests(unittest.TestCase):
    def test_unverified_input_cannot_authorize_writes(self):
        with self.assertRaises(ValueError):
            scene_maps.regions(bytes(4096))

    def test_4bpp_order_layers_flips_and_secondary_palette(self):
        rom = bytearray(0x9000)
        struct.pack_into("<II", rom, 4, GBA_BASE + 0x1000, GBA_BASE + 0x100)
        struct.pack_into("<II", rom, 28, GBA_BASE + 0x5000, GBA_BASE + 0x300)
        rom[0x1020:0x1022] = b"\x21\x43"
        rom[0x5000] = 0x70
        rom[0x300 + (6 * 16 + 7) * 2] = 31
        scene = scene_maps._Scene("0/0", "", "", 1, 1, 0, False, (0, 24), (), (), "")
        tiles = {33: (1, 0x401, 0x801, 0xC01, 0x6200, 0, 0, 0)}
        png = b64decode(scene_maps._atlas(rom, scene, tiles).split(",")[1])
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack_from(">II", png, 16), (512, 512))
        palette = png.index(b"PLTE") + 4 + (6 * 16 + 7) * 3
        self.assertEqual(png[palette:palette + 3], b"\xff\0\0")
        raw = zlib.decompress(png[png.index(b"IDAT") + 4:])
        pos = 513 * 16 + 17
        self.assertEqual(raw[pos:pos + 4], bytes([1, 103, 3, 4]))
        self.assertEqual(raw[pos + 12:pos + 16], bytes([4, 3, 2, 1]))
        self.assertEqual(raw[pos + 15 * 513:pos + 15 * 513 + 4], bytes([1, 2, 3, 4]))
        self.assertEqual(raw[pos + 15 * 513 + 12:pos + 15 * 513 + 16], bytes([4, 3, 2, 1]))


class SyntheticSceneTests(unittest.TestCase):
    """Run grid and event checks even in source-only test environments."""

    def setUp(self):
        data = bytearray(0x9000)

        def ptr(at, dest):
            struct.pack_into("<I", data, at, GBA_BASE + dest)

        ptr(4, 16)
        ptr(16, 0x40)
        ptr(0x40, 0x80)
        ptr(0x44, 0xB0)
        struct.pack_into("<II", data, 0x80, 3, 2)
        ptr(0x8C, 0x400)
        data[0xB0] = 1
        ptr(0xB4, 0xD0)
        struct.pack_into("<hh", data, 0xD4, 1, 0)
        ptr(0x204, 0x220)
        data[0x220] = 255
        for i in (0, 1):
            bank = 0x300 + i * 24
            ptr(0x90 + i * 4, bank)
            ptr(bank + 4, 0x1000 + 0x4000 * i)
            ptr(bank + 8, 0x500)
            ptr(bank + 12, 0x900)
            ptr(bank + 16, 0x920)
        data[0x910] = 1
        self.ref = bytes(data)
        self.enterContext(patch.multiple(scene_maps.pickups, MAP_GROUPS=4, GROUP_LENGTHS=(1,)))
        self.enterContext(patch.multiple(scene_maps, NEXT108_SHA256=sha256(self.ref).hexdigest(),
                                         _REGION_NAMES=0x200, _protected=lambda ref: (set(), set(), [0x404, 0x406], set())))
        self.addCleanup(scene_maps._directory.cache_clear)

    def test_only_authorized_grid_subranges_and_event_xy_change(self):
        cells = [1, 0, 0, 0, 0, 0xDC01]
        moves = [{"kind": "npc", "index": 0, "x": 2, "y": 1}]
        item = scene_maps.detail(self.ref, "0/0")
        self.assertEqual(item["locked"], [2])
        writes = scene_maps.edits(self.ref, "0/0", dict(cells=cells, moves=moves))
        self.assertEqual(scene_maps.regions(self.ref), [(0xD4, 0xD8), (0x400, 0x404), (0x406, 0x40C)])
        changed = bytearray(self.ref)
        for offset, raw in writes:
            self.assertIn((offset, offset + len(raw)), scene_maps.regions(self.ref))
            changed[offset:offset + len(raw)] = raw
        result = scene_maps.detail(changed, "0/0", reference=self.ref)
        self.assertEqual(result["cells"], cells)
        self.assertEqual(result["events"][0], {**item["events"][0], **moves[0]})

    def test_invalid_or_protected_tile_and_bad_event_rejected(self):
        cells = [0] * 6
        for i, value in ((0, 3), (2, 1), (3, True), (4, 65536)):
            with self.subTest(i=i), self.assertRaises(ValueError):
                scene_maps.edits(self.ref, "0/0", {"cells": cells[:i] + [value] + cells[i + 1:]})
        move = dict(kind="npc", index=0, x=3, y=0)
        with self.assertRaises(ValueError):
            scene_maps.edits(self.ref, "0/0", dict(cells=cells, moves=[move]))

    def test_warp_zero_resolves_but_invalid_or_dynamic_destinations_do_not(self):
        data = bytearray(self.ref)
        data[0xB1] = 4
        struct.pack_into("<I", data, 0xB8, GBA_BASE + 0x100)
        for i, (warp, number, group) in enumerate(((0, 0, 0), (127, 127, 127), (8, 0, 0), (0, 2, 0))):
            struct.pack_into("<hh4B", data, 0x100 + 8 * i, i % 3, 0, 0, warp, number, group)
        source = bytes(data)
        with patch.object(scene_maps, "NEXT108_SHA256", sha256(source).hexdigest()):
            events = scene_maps.detail(source, "0/0")["events"]
            self.assertEqual(events[1]["destination"], {"key": "0/0", "name": "区域 0", "warp": 0})
            self.assertIn("动态目的地", events[2]["label"])
            self.assertTrue(all("destination" not in e for e in events[2:]))


class SceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "artifacts/ue56-next108-development/究极绿宝石V5.5.1.gba"
        if not path.is_file():
            raise unittest.SkipTest("需要 next108 标准版 ROM")
        cls.rom = path.read_bytes()
        cls.catalog = scene_maps.catalog(cls.rom)
        cls.key = "0/9"
        cls.scene = scene_maps.detail(cls.rom, cls.key)

    def test_verified_directory_and_nonoverlapping_regions(self):
        self.assertGreater(len(self.catalog), 700)
        self.assertEqual(self.scene["name"], "未白镇")
        self.assertTrue(self.scene["editable"])
        self.assertEqual(len(self.scene["cells"]), self.scene["width"] * self.scene["height"])
        self.assertTrue(self.scene["atlas"].startswith("data:image/png;base64,"))
        self.assertGreater(len(self.scene["tiles"]), 100)
        extents = scene_maps.regions(self.rom)
        self.assertTrue(all(b <= c for (_, b), (c, _) in pairwise(extents)))
        self.assertTrue(all(0 <= a < b <= len(self.rom) for a, b in extents))

    def test_warps_reference_native_indices_and_only_visible_landings(self):
        scenes, _, movable = scene_maps._directory(self.rom)
        links = 0
        for scene in scenes.values():
            for event in scene_maps._events(self.rom, scene, movable, self.rom):
                if "destination" not in event:
                    continue
                dest = event["destination"]
                self.assertEqual(event["kind"], "warp")
                target = scenes[dest["key"]]
                self.assertEqual(dest["name"], target.name)
                site = next(at for kind, i, at in target.events if kind == "warp" and i == dest["warp"])
                x, y = struct.unpack_from("<hh", self.rom, site)
                self.assertTrue(0 <= x < target.width and 0 <= y < target.height)
                links += 1
        self.assertEqual(links, 2960)

    def test_warp_target_rechecked_against_live_layout_and_coordinates(self):
        source = next(e for e in self.scene["events"] if e["kind"] == "warp")
        self.assertEqual(source["destination"], {"name": "未白镇", "key": "1/2", "warp": 1})
        scenes, _, movable = scene_maps._directory(self.rom)
        target = scenes["1/2"]
        at = next(at for kind, i, at in target.events if kind == "warp" and i == 1)
        changed = bytearray(self.rom)
        for offset, value in ((at, target.width), (target.roots[1][0], 0)):
            with self.subTest(offset=offset):
                struct.pack_into("<H", changed, offset, value)
                events = scene_maps._events(changed, scenes[self.key], movable, self.rom)
                warp = next(e for e in events if e["kind"] == "warp")
                self.assertNotIn("destination", warp)
                changed[offset:offset + 2] = self.rom[offset:offset + 2]

    def test_audio_and_footprint_intersections_are_protected(self):
        # NPC 0 on these three maps aliases a PCM instrument, a BDPCM cry
        # and a species footprint respectively. Other events remain independent.
        for key in ("34/5", "17/1", "36/15"):
            scene = scene_maps.detail(self.rom, key)
            npc = next(e for e in scene["events"] if e["kind"] == "npc" and e["index"] == 0)
            self.assertFalse(npc["movable"], key)
            with self.assertRaisesRegex(ValueError, "不可移动|数量"):
                scene_maps.edits(self.rom, key, dict(cells=scene["cells"], moves=[dict(npc, x=1)]))

        # A footprint owns 16 neighboring grid words, not the whole island.
        key = "35/62"
        scene = scene_maps.detail(self.rom, key)
        first = (0xD02684 - scene["offset"]) // 2
        self.assertTrue(set(range(first, first + 16)) <= set(scene["locked"]))
        changed = scene["cells"].copy()
        changed[first] ^= 0x400
        with self.assertRaisesRegex(ValueError, "保护"):
            scene_maps.edits(self.rom, key, dict(cells=changed))
        changed[first] ^= 0x400
        changed[0] ^= 0x400
        edits = scene_maps.edits(self.rom, key, dict(cells=changed))
        self.assertTrue(edits)
        self.assertTrue(all(at + len(data) <= 0xD02684 for at, data in edits))

    def test_edit_grid_and_event_coordinates_then_read_back(self):
        cells = self.scene["cells"].copy()
        self.assertEqual(scene_maps.edits(self.rom, self.key, {"cells": cells}), [])
        cells[0] = 0x3400 | next(t for t in self.scene["tiles"] if t != cells[0] & 1023)
        event = next(e for e in self.scene["events"] if e["movable"] and e["kind"] == "npc")
        move = dict(kind=event["kind"], index=event["index"], x=(event["x"] + 1) % self.scene["width"], y=event["y"])
        writes = scene_maps.edits(self.rom, self.key, {"cells": cells, "moves": [move]})
        self.assertEqual(len(writes), 2)
        self.assertEqual(len(writes[1][1]), 4)
        updated = bytearray(self.rom)
        regions = scene_maps.regions(self.rom)
        for at, raw in writes:
            self.assertIn((at, at + len(raw)), regions)
            updated[at:at + len(raw)] = raw
        result = scene_maps.detail(updated, self.key, reference=self.rom)
        self.assertEqual(result["cells"], cells)
        self.assertIn({**event, **move}, result["events"])
        self.assertEqual(len(updated), len(self.rom))

    def test_read_only_compressed_grid(self):
        row = next(item for item in self.catalog if item["compressed"])
        scene = scene_maps.detail(self.rom, row["key"])
        self.assertFalse(scene["gridEditable"])
        self.assertEqual(len(scene["cells"]), scene["width"] * scene["height"])
        self.assertEqual(scene["editable"], any(e["movable"] for e in scene["events"]))
        with self.assertRaises(ValueError):
            scene_maps.edits(self.rom, row["key"], {"cells": scene["cells"]})

    def test_event_only_move_preserves_compressed_data(self):
        row = next(item for item in self.catalog if item["compressed"] and item["editable"])
        key = row["key"]
        scene = scene_maps.detail(self.rom, key)
        event = next(e for e in scene["events"] if e["movable"])
        move = dict(event, x=(event["x"] + 1) % scene["width"])
        writes = scene_maps.edits(self.rom, key, dict(cells=scene["cells"], moves=[move]))
        self.assertEqual(len(writes), 1)
        at, raw = writes[0]
        self.assertEqual(len(raw), 4)
        self.assertIn((at, at + 4), scene_maps.regions(self.rom))
        changed = bytearray(self.rom)
        changed[at:at + 4] = raw
        current = scene_maps.detail(changed, key, reference=self.rom)
        self.assertIn(move, current["events"])
        self.assertEqual(scene["cells"], current["cells"])
        bad = scene["cells"].copy()
        bad[0] ^= 0x400
        with self.assertRaises(ValueError):
            scene_maps.edits(self.rom, key, dict(cells=bad, moves=[move]))

    def test_preview_only_secondary_stream_is_never_painted(self):
        for i in (2, 17, 18, 24, 25, 34, 37, 93):
            item = scene_maps.detail(self.rom, f"36/{i}")
            self.assertIn("预览", item["notice"])
            self.assertTrue(item["atlas"].startswith("data:image/png;base64,"))
        scene = scene_maps.detail(self.rom, "36/2")
        cells = scene["cells"].copy()
        allowed = set(scene["tiles"])
        locked = next(i for i, cell in enumerate(cells) if (cell & 1023) not in allowed)
        normal = next(i for i, cell in enumerate(cells) if (cell & 1023) in allowed)
        for first, second in ((locked, normal), (normal, locked)):
            copy = cells.copy()
            copy[first] = cells[second]
            with self.assertRaises(ValueError):
                scene_maps.edits(self.rom, "36/2", dict(cells=copy))
        cells[normal] ^= 0x400
        self.assertTrue(scene_maps.edits(self.rom, "36/2", dict(cells=cells)))
        modified = bytearray(self.rom)
        modified[0x1555638] ^= 1
        with self.assertRaises(ValueError):
            scene_maps.detail(modified, "36/2", reference=self.rom)

    def test_reject_invalid_keys_cells_events_and_redirected_pointers(self):
        cells = self.scene["cells"]
        with self.assertRaises(ValueError):
            scene_maps.detail(self.rom, "0/999")
        for value in (True, -1, 65536, 1.2, 1023):
            with self.subTest(value=value), self.assertRaises(ValueError):
                scene_maps.edits(self.rom, self.key, {"cells": [value] + cells[1:]})
        with self.assertRaises(ValueError):
            scene_maps.edits(self.rom, self.key, {"cells": cells[:-1]})
        good = next(e for e in self.scene["events"] if e["movable"])
        for moves in ([good, good], [dict(good, index=-1)], [dict(good, x=self.scene["width"])],
                      [dict(good, y=True)], [dict(good, kind="unknown")]):
            with self.subTest(moves=moves), self.assertRaises(ValueError):
                scene_maps.edits(self.rom, self.key, {"cells": cells, "moves": moves})
        rom = bytearray(self.rom)
        rom[scene_maps.pickups.MAP_GROUPS] ^= 4
        with self.assertRaises(ValueError):
            scene_maps.edits(rom, self.key, {"cells": cells}, reference=self.rom)
