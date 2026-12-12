import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool.adapters import UltimateEmerald55Adapter
from gba_tool.rom import RomImage
from gba_tool.web_rom_map import RomMap, load_rom_map


class RomMapTests(unittest.TestCase):
    def test_record_locations_use_the_correct_native_row_and_version(self):
        mapping = RomMap({
            "rom": {"sha256": "published"},
            "editor": {
                "sha256": "published", "projectPath": "artifacts/demo/project",
                "tables": {"moves": [
                    {"start": 100, "end": 124, "label": "招式数据", "stride": 12, "firstId": 0},
                    {"start": 200, "end": 204, "label": "说明指针", "stride": 4, "firstId": 1},
                    {"start": 300, "end": 350, "label": "共享数据"},
                ]},
                "references": [{"table": "moves", "id": 1, "start": 500, "end": 505, "label": "说明文本"}],
            },
        })
        first = mapping.record("moves", 1, True)
        self.assertEqual([(row["start"], row["end"]) for row in first["locations"]], [(112, 124), (200, 204), (500, 505)])
        self.assertEqual(first["locations"][0]["href"], "./?view=rom&table=moves&id=1&offset=0x00000070")
        self.assertEqual([row["label"] for row in mapping.record("moves", 0, True)["locations"]], ["招式数据"])
        changed = mapping.record("moves", 1, False)
        self.assertEqual(changed["locations"], first["locations"])
        self.assertEqual(changed["currentLocations"], [])
        self.assertEqual(mapping.record("moves", 10, True)["href"], "./?view=rom&table=moves")
        self.assertEqual(mapping.state(True)["href"], "./?view=rom")

    def test_shipped_map_uses_the_verified_direct_addresses(self):
        mapping = load_rom_map()
        self.assertIsNotNone(mapping)
        for table, identifier, offset in (("species", 25, 0x1FBC8AC), ("moves", 1, 0x1D3023C),
                                          ("items", 1, 0xF387EC)):
            with self.subTest(table=table):
                self.assertIn(offset, [row["start"] for row in mapping.record(table, identifier, True)["locations"]])

        self.assertEqual(mapping.sha256, "eb08d184c73b67a568feebb811a436e7add79ca42610e4dd44e3e41be222523e")
        self.assertNotIn("port", mapping.report["editor"])

    def test_enriched_map_preserves_free_space_and_accounts_for_the_whole_rom(self):
        report = load_rom_map().report
        stats = report["stats"]
        ranges = report["ranges"]
        usable = report["usable"]
        self.assertEqual((usable["bytes"], usable["largest"], usable["aligned4Bytes"]), (16595, 12856, 14754))
        self.assertEqual(sum(row["end"] - row["start"] for row in ranges if row["kind"] == "unknown"),
                         stats["unknownBytes"])
        self.assertEqual(stats["classifiedBytes"] + stats["unknownBytes"] + usable["bytes"]
                         + report["candidates"]["bytes"], report["rom"]["bytes"])
        self.assertGreater(stats["knownBytes"], 17_900_000)
        self.assertLess(stats["unknownBytes"], 2_350_000)
        self.assertEqual(len(ranges), len({(r["start"], r["end"], r.get("label")) for r in ranges}))
        self.assertEqual(sum(r["end"] - r["start"] for r in ranges
                             if r.get("audit") in ("压缩格式", "压缩流扫描") or r.get("confidence") == "layout"),
                         stats["encodedBytes"])
        landmarks = (
            (0x100, "data", "Game Freak ROM 数据索引头"),
            (0x204, "code", "GBA 启动例程"),
            (0x248, "code", "GBA 硬件中断分派例程"),
            (0xA54698, "data", "地图组指针目录"),
            (0xACF3F8, "data", "旧地图布局指针目录"),
            (0x367BA0, "data", "共用副图集压缩块指针表"),
            (0xAB8E00, "assets", "旧版宝可梦小图标 · 泥巴鱼"),
            (0x14EC, "data", "Thumb 条件跳转表"),
            (0x53EE38, "data", "招式动画精灵模板"),
            (0x54014C, "data", "调色板颜色转换表"),
            (0x54C150, "data", "地图天气效果回调表"),
            (0x54C2D0, "assets", "天气图块 · 斜雾"),
            (0x48F0CC, "assets", "地图门开合动画图块"),
            (0x510644, "assets", "图集动画图块帧"),
            (0x597E9C, "data", "快捷聊天词组 · 宝可梦"),
            (0x5880A4, "data", "华丽大赛对手资料"),
            (0x101BE90, "data", "训练家对战图像描述符 · 0"),
            (0xD66480, "assets", "训练家背面图 · 编号 0 · 第 1 帧"),
            (0xFC2C80, "data", "旧版进化条件表"),
            (0x4E9F18, "assets", "树果树图像帧"),
            (0x9AA524, "data", "Pokémon Colosseum 联机客户端压缩镜像"),
            (0x1110C00, "data", "旧版宝可梦基础资料副本"),
            (0x1D85F8A, "data", "宝可梦升级招式数据"),
            (0x5D5ACC, "data", "对战开拓区训练家资料"),
            (0x5F5494, "data", "宝可梦词组发音表"),
            (0xE17D50, "data", "野外遇敌地图目录"),
            (0x1001A20, "data", "训练家对战资料 · 1"),
            (0x30B62C, "data", "训练家队伍成员"),
            (0x5D97BC, "data", "对战开拓区候选成员"),
            (0x5CDD00, "data", "华丽大赛 AI 命令分发表"),
            (0x1D37CB0, "data", "战斗 AI 命令分发表"),
            (0x1D3353C, "data", "招式动画精灵图指针表"),
            (0x1F09AA4, "data", "战斗精灵球图像指针表"),
            (0xC0173C, "assets", "战斗精灵球压缩图像"),
            (0x6B49F0, "data", "M4A 歌曲与音效索引"),
            (0x75EE00, "assets", "宝可梦 BDPCM 叫声采样"),
            (0x1A00000, "padding", "连续 00 字节"),
        )
        for address, kind, label in landmarks:
            with self.subTest(address=hex(address)):
                self.assertTrue(any(row["start"] <= address < row["end"] and row["kind"] == kind
                                    and row["label"] == label for row in ranges))
        self.assertTrue(all(not (row["start"] <= 0xC4C7CC < row["end"])
                            for row in report["candidates"]["segments"]))

    def test_named_areas_and_graphics_have_exact_release_addresses(self):
        mapping = load_rom_map()
        ranges = mapping.report["ranges"]
        self.assertTrue(any(row.get("family") == "maps" and row["start"] == 0x4825B4
                            and {"group": 0, "id": 9, "name": "未白镇"} in row.get("maps", ()) for row in ranges))
        image = next(row for row in ranges if row["start"] == 0x11B041C and row.get("owners"))
        self.assertEqual((image["codec"], image["decodedBytes"]), ("LZ10", 4096))
        self.assertTrue(any(owner["table"] == "species" and owner["id"] == 25
                            and owner["pointerOffset"] == 0x1FB5110 for owner in image["owners"]))
        pikachu = mapping.record("species", 25, True)["locations"]
        self.assertEqual((pikachu[0]["start"], pikachu[1]["start"]), (0x1FBC8AC, 0x11B041C))
        self.assertEqual(mapping.record("species", 25, False)["locations"], pikachu)
        master_ball = mapping.record("items", 1, True)["locations"]
        self.assertEqual(sum(location["start"] == 0xDAB184 for location in master_ball), 1)
        effect = mapping.record("engine_move_effects", 124, True)["locations"]
        self.assertTrue(any(location["start"] == 0x1D04738 and "0x011B9B94" in location["label"] for location in effect))

    def test_long_routes_without_headers_and_copied_images_keep_their_evidence(self):
        ranges = load_rom_map().report["ranges"]
        def at(start):
            return next(r for r in ranges if r["start"] == start and r["kind"] != "patched")

        route = at(0x3F5764)
        self.assertEqual(route["end"] - route["start"], 40 * 140 * 2)
        self.assertIn({"group": 0, "id": 26, "name": "111号公路"}, route["maps"])
        self.assertNotIn("maps", at(0x46E018))
        self.assertIn("布局 392", at(0x46E018)["note"])
        for start in (0x65C4E4, 0x113EC00, 0x155DDF4):
            self.assertEqual(at(start)["confidence"], "layout")
            self.assertNotIn("owners", at(start))
        self.assertIn("多出 6 B", at(0x155DDF4)["note"])
        self.assertIn("背面精灵图数据副本", at(0x155E604)["label"])
        self.assertNotIn("owners", at(0x155E604))
        self.assertIn("颜色索引有差异", at(0xBEE4E0)["note"])
        for start, stop in ((0x138FE00, 0x13901B0), (0x1398800, 0x1398A4C)):
            self.assertEqual(at(start)["end"], stop)
            self.assertNotIn("codec", at(start))
            self.assertEqual(at(stop)["codec"], "LZ10")

    def test_animation_and_unresolved_ranges_show_rom_evidence(self):
        mapping = load_rom_map()
        ranges = mapping.report["ranges"]
        pound = mapping.record("moves", 1, True)["locations"]
        self.assertTrue(any(location["start"] == 0x2C9398 and location["label"] == "招式动画脚本入口"
                            for location in pound))
        self.assertTrue(any(row["start"] == 0x525E98 and row["end"] == 0x525F58
                            and row["label"] == "招式动画命令分发表" for row in ranges))
        self.assertTrue(any(row["start"] <= 0x1DCA7D < row["end"] and row["label"] == "连续 00 字节"
                            for row in ranges if row["kind"] == "padding"))
        inferred = next(row for row in ranges if row["start"] <= 0xA908D4 < row["end"])
        self.assertEqual((inferred["start"], inferred["end"], inferred["confidence"], inferred["frameCount"]),
                         (0xA90600, 0xA90A00, "layout", 2))
        self.assertNotIn("owners", inferred)
        self.assertTrue(any(r["kind"] == "unknown" and r["start"] <= 0xA7FE00 < r["end"] for r in ranges))
        unresolved = next(row for row in ranges if row["start"] == 0x53FF6F and row["kind"] == "unknown")
        self.assertEqual(unresolved["preview"], "00 10 00 10 01 10 02 10 03 10 04 10")
        self.assertEqual(unresolved["end"], 0x54014C)
        self.assertIn([0x16F16C, 0x0853FF70], unresolved["literalClues"])
        self.assertIn(0x1D85F8A, [r["start"] for r in mapping.record("level_up", 2, True)["locations"]])

    def test_map_event_objects_scripts_and_native_literals_have_readback_extents(self):
        ranges = load_rom_map().report["ranges"]
        sprite = next(row for row in ranges if row["start"] == 0x4A56B8 and row["label"] == "地图对象图像帧")
        self.assertEqual((sprite["end"], sprite["width"], sprite["height"]), (0x4A58B8, 32, 32))
        script = next(row for row in ranges if row["start"] == 0x1E7DDB and row["label"] == "地图事件脚本入口")
        self.assertEqual(script["end"], 0x1E7DDE)
        self.assertIn({"group": 0, "id": 9, "name": "未白镇"}, script["maps"])
        for start, end, label in ((0x99314, 0x99318, "Thumb 字面量"),
                                  (0x9934C, 0x993DA, "原生 Thumb 指令"),
                                  (0x1DBA64, 0x1DC2AC, "地图脚本特殊函数指针表"),
                                  (0x1E9A3D, 0x1E9A68, "地图事件对话文本")):
            with self.subTest(start=hex(start)):
                self.assertTrue(any(row["start"] == start and row["end"] == end and row.get("label") == label
                                    for row in ranges))

    def test_modified_rom_requires_a_verified_journal_and_a_stable_slot(self):
        rom = RomImage(bytes(512))
        rom.authorize(100, 124, "test moves")
        rom.write(100, b"\x01")
        published = rom.data
        digest = sha256(published).hexdigest()
        span = {"start": 100, "end": 124, "label": "招式战斗数值", "stride": 12, "firstId": 0}
        mapping = RomMap({"editor": {"sha256": digest, "projectPath": "demo", "tables": {"moves": [span]}}})
        adapter = SimpleNamespace(id=UltimateEmerald55Adapter.id, _table=lambda _table, ident: ({"stride": 12}, 100 + ident * 12))
        project = SimpleNamespace(rom=rom, adapter=adapter)
        unrelated = mapping.record("moves", 1, False, project=project)
        self.assertEqual(unrelated["href"], "./?view=rom&table=moves")
        self.assertEqual(unrelated["locations"], [])
        with patch.dict("gba_tool.web_rom_map._CHECKPOINTS", {digest: 1}), patch("gba_tool.web_rom_map.VERIFIED_SHA256", rom.sha256):
            rom.write(113, b"\x02")
            checkpoint = mapping.checkpoint(project, False)
            self.assertEqual(checkpoint, published)
            self.assertTrue(mapping.stable_reference(project, checkpoint, "moves", 1))
            self.assertFalse(mapping.stable_reference(project, checkpoint, "moves", 2))
            adapter._table = lambda _table, ident: ({"stride": 12}, 120 + ident * 12)
            self.assertFalse(mapping.stable_reference(project, checkpoint, "moves", 1))
            locations = mapping.record("moves", 1, False, project=project, checkpoint=checkpoint)
            self.assertEqual(locations["locations"][0]["start"], 112)
            self.assertEqual(locations["currentLocations"], [
                {"label": "招式战斗数值", "start": 132, "end": 144, "scope": "current"}])
            rom.history[-1].changes[-1].after = b"\x03"
            self.assertIsNone(mapping.checkpoint(project, False))

    def test_json_with_different_rom_and_editor_fingerprints_is_rejected(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "map.json"
            file.write_text(json.dumps({
                "rom": {"sha256": "rom"},
                "editor": {"sha256": "links", "projectPath": "project", "tables": {}},
            }), encoding="utf-8")
            self.assertIsNone(load_rom_map(file))
