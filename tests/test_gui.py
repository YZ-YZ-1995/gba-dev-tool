"""Parser checks plus Tk actions against a small, transactional ROM fixture."""

from pathlib import Path
from concurrent.futures import CancelledError
from threading import Event
from types import SimpleNamespace
import base64
import hashlib
import json
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from gba_tool.rom_profiles import verified_rom_path
from gba_tool.gui import Editor, format_value, parse_value
from gba_tool.rom import RomImage


PREVIEW_PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAgAAAAQCAYAAAArij59AAAAG0lEQVR4nGP4zwAE/xn+A2msmAGXxKiC4agAAP5Z/gIPmnlXAAAAAElFTkSuQmCC")


def descendants(widget, winfo_class=None):
    """Every nested child of a Tk widget, optionally filtered by widget class."""
    found = []
    for child in widget.winfo_children():
        if winfo_class is None or child.winfo_class() == winfo_class:
            found.append(child)
        found.extend(descendants(child, winfo_class))
    return found


class ParserTests(unittest.TestCase):
    def test_integers_and_text(self):
        self.assertEqual(parse_value("009", 0), 9)
        self.assertEqual(parse_value("0xFF", 0), 255)
        self.assertEqual(parse_value("-3", 0), -3)
        self.assertEqual(parse_value(" 皮卡丘\n", ""), " 皮卡丘\n")
        with self.assertRaises(ValueError):
            parse_value("1.5", 0)

    def test_json_preserves_field_types(self):
        self.assertEqual(parse_value('[{"move": 1, "level": 5}]', []), [{"move": 1, "level": 5}])
        self.assertIs(parse_value("false", True), False)
        self.assertEqual(parse_value('{"target": 25}', {}), {"target": 25})
        for text, original in (("{}", []), ("true", 0), ("1", False), ("[1,", []), ("NaN", 0.0)):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_value(text, original)

    def test_display_round_trip(self):
        for value in ("妙蛙种子", 10, True, [1, 2], {"target": 25}, None):
            self.assertEqual(parse_value(format_value(value), value), value)


class FixtureAdapter:
    name = "已确认的测试数据"
    species_count = 3
    tables = {"species": {"fields": ["hp", "attack"]}}

    def __init__(self, rom):
        self.rom = rom

    def records(self, table):
        return [self.get_record(table, index) for index in range(2)]

    def get_record(self, table, index):
        hp, attack = self.rom.read(192 + index * 2, 2)
        return {"id": index, "hp": hp, "attack": attack}

    def update_record(self, table, index, fields):
        record = self.get_record(table, index)
        record.update(fields)
        self.rom.write(192 + index * 2, bytes([record["hp"], record["attack"]]))


class CatalogFixtureAdapter:
    name = "带名称目录的测试数据"
    species_count = 2
    tables = {"species": {}, "moves": {}, "abilities": {}, "items": {}}
    catalogs = {
        "abilities": [
            {"id": 0, "name": "无特性", "description": "没有特性效果。"},
            {"id": 1, "name": "茂盛", "description": "危急时提高草属性招式的威力。"},
            {"id": 2, "name": "茂盛", "description": "另一个经过确认的同名特性。"},
            {"id": 3, "name": "叶绿素", "description": "晴天下速度提高。"},
        ],
        "items": [{"id": 0, "name": "无道具"}, {"id": 1, "name": "伤药", "description": "回复体力。"},
                  {"id": 2, "name": "精灵球"}],
        "moves": [{"id": 0, "name": "无技能"}, {"id": 1, "name": "拍击", "description": "使用手掌拍击。"}],
    }

    def __init__(self, rom):
        self.rom = rom
        self.catalogs = {table: [dict(record) for record in records] for table, records in type(self).catalogs.items()}
        self.new_species = {}

    def records(self, table):
        return ([self.get_record(table, index) for index in range(2)] + list(self.new_species.values())
                if table == "species" else self.catalogs[table])

    def get_record(self, table, index):
        if table != "species":
            return next(record for record in self.catalogs[table] if record["id"] == index)
        if index in self.new_species:
            return self.new_species[index]
        values = list(self.rom.read(192 + index * 5, 5))
        return {"id": index, "abilities": values[:3], "items": values[3:]}

    def update_record(self, table, index, fields):
        record = self.get_record(table, index)
        record.update(fields)
        self.rom.write(192 + index * 5, bytes(record["abilities"] + record["items"]))


class WorkbenchFixtureAdapter(CatalogFixtureAdapter):
    tables = {name: {} for name in ("species", "moves", "level_up", "egg", "tm", "tutor",
                                    "tm_moves", "tutor_moves", "dex")}
    compatibility_offsets = {"tm": 202, "tutor": 203}
    catalogs = {
        "moves": [
            {"id": 0, "name": "无招式"},
            {"id": 1, "name": "拍击", "type": 0, "category": 0, "power": 40, "accuracy": 100},
            {"id": 2, "name": "叫声", "type": 0, "category": 2, "accuracy": 100},
        ],
        "tm_moves": [{"id": 0, "move": 1}, {"id": 1, "move": 2}],
        "tutor_moves": [{"id": 0, "move": 2}],
    }

    def record_index(self, table):
        if table == "species":
            return [{**self.get_record(table, 1), "national_dex": 906}]
        return self.records(table)

    def records(self, table):
        if table in ("species", "level_up", "egg", "tm", "tutor"):
            return [self.get_record(table, 1)]
        if table == "dex":
            return [self.get_record(table, 906)]
        return super().records(table)

    def get_record(self, table, index):
        if table == "species":
            return {"id": index, "name": "新叶喵", "stats": list(self.rom.read(192, 6)),
                    "types": list(self.rom.read(198, 2))}
        if table == "level_up":
            move, level = self.rom.read(200, 2)
            return {"id": index, "moves": [{"move": move, "level": level}] if move else []}
        if table == "egg":
            move = self.rom.read(204, 1)[0]
            return {"id": index, "moves": [move] if move else []}
        if table in self.compatibility_offsets:
            bits = self.rom.read(self.compatibility_offsets[table], 1)[0]
            return {"id": index, "compatible": [bool(bits & (1 << slot)) for slot in range(len(self.catalogs[f"{table}_moves"]))]}
        if table == "dex":
            return {"id": index, "category": "草猫", "height": 4}
        return super().get_record(table, index)

    def update_record(self, table, index, fields):
        if table == "species":
            before = self.get_record(table, index)
            self.rom.write(192, bytes(fields.get("stats", before["stats"]) + fields.get("types", before["types"])))
        elif table == "level_up":
            move, = fields["moves"]
            if move["level"] > 100:
                raise ValueError("等级超出范围")
            self.rom.write(200, bytes((move["move"], move["level"])))
        elif table == "egg":
            self.rom.write(204, bytes((next(iter(fields["moves"]), 0),)))
        elif table in self.compatibility_offsets:
            bits = sum(1 << slot for slot, allowed in enumerate(fields["compatible"]) if allowed)
            self.rom.write(self.compatibility_offsets[table], bytes((bits,)))


class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
            cls.root.withdraw()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk display unavailable: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        self.editor = Editor(self.root)
        rom = RomImage(bytes(512))
        rom.authorize(192, 196, "fixture")
        self.project = SimpleNamespace(
            rom=rom, adapter=FixtureAdapter(rom),
            resources=SimpleNamespace(list_resources=lambda index: []),
        )
        self.editor.load_project(self.project, Path("fixture-project"))
        self.editor.entries.selection_set("0")
        self.editor.select_record()

    def tearDown(self):
        self.editor.destroy()
        self.root.update_idletasks()

    def replace(self, key, value):
        widget = self.editor.fields[key]
        widget.delete("1.0", "end")
        widget.insert("1.0", value)

    def load_workbench_fixture(self):
        source = bytearray(512)
        source[192:200] = bytes((40, 61, 54, 65, 45, 45, 12, 9))
        rom = RomImage(bytes(source))
        rom.authorize(192, 205, "workbench fixture")
        self.project = SimpleNamespace(rom=rom, adapter=WorkbenchFixtureAdapter(rom),
                                       resources=SimpleNamespace(list_resources=lambda index: []))
        self.editor.load_project(self.project, Path("fixture-project"))

    def test_workbench_named_types_stats_and_learnsets_apply_atomically(self):
        self.load_workbench_fixture()
        self.assertEqual(self.editor.record_label.get(), "新叶喵")
        types = self.editor.choice_fields["types"]
        self.assertEqual(types[0]["variable"].get(), "草 [ID 12]")
        self.assertEqual(types[1]["variable"].get(), "未识别 [ID 9]")
        types[0]["variable"].set("妖精 [ID 23]")
        editor = self.editor.structured_fields["stats"]
        editor._variables[3].set("80")
        self.editor.learnsets.show()
        self.editor.learnsets.stage_move("level_up", 1, 101)
        self.assertTrue(self.editor.form_changed())
        with self.assertRaisesRegex(ValueError, "等级超出范围"):
            self.editor.save_record()
        self.assertEqual(self.project.rom.data, self.project.rom.source)
        self.editor.learnsets.draft["level_up"][0]["level"] = 16
        self.editor.save_record()
        self.assertEqual(self.project.rom.read(192, 10), bytes((40, 61, 54, 80, 45, 45, 23, 9, 1, 16)))
        self.assertEqual(len(self.project.rom.history), 1)
        self.editor.undo()
        self.assertEqual(self.project.rom.data, self.project.rom.source)

    def test_workbench_searches_internal_and_national_numbers_and_jumps_to_details(self):
        self.load_workbench_fixture()
        self.editor.search.set("图鉴906")
        self.assertEqual(self.editor.entries.get_children(), ("1",))
        self.editor.search.set("#906")
        self.assertEqual(self.editor.entries.get_children(), ())
        self.editor.search.set("#1")
        self.assertEqual(self.editor.entries.get_children(), ("1",))
        self.editor.type_filter.set("妖精")
        self.editor.refresh_entries()
        self.assertEqual(self.editor.entries.get_children(), ())
        self.editor.jump_to_record("dex", 906)
        self.assertEqual(self.editor.record_label.get(), "新叶喵")
        self.assertEqual(self.editor.record_id, 906)

    def test_standalone_learning_tables_use_the_same_visual_editor(self):
        self.load_workbench_fixture()
        for table, name in (("level_up", "升级招式"), ("egg", "蛋招式"),
                            ("tm", "学习器招式"), ("tutor", "教学招式")):
            with self.subTest(table=table):
                self.editor.table_name.set(name)
                self.editor.select_table()
                self.assertEqual(self.editor.active_table, table)
                self.assertEqual(self.editor.record_id, 1)
                self.assertEqual(self.editor.learnsets.locked_source, table)
                self.assertEqual(self.editor.notebook.select(), str(self.editor.learnsets))
                self.assertEqual(self.editor.notebook.tab(self.editor.edit_tab, "state"), "hidden")
                self.assertFalse(self.editor.fields)
                self.assertEqual(self.editor.learnsets.query.get(), "")
                self.assertIn("全国图鉴 0906", self.editor.record_meta.get())
                self.editor.search.set("图鉴906")
                self.assertEqual(self.editor.entries.get_children(), ("1",))
                self.editor.learnsets.query.set("找不到的招式")
        self.editor.table_name.set("宝可梦")
        self.editor.select_table()
        self.assertEqual(self.editor.record_id, 1)
        self.assertEqual(self.editor.notebook.select(), str(self.editor.edit_tab))

    def test_standalone_learning_status_applies_and_undoes_one_native_slot(self):
        self.load_workbench_fixture()
        self.editor.table_name.set("学习器招式")
        self.editor.select_table()
        panel = self.editor.learnsets
        self.assertEqual(panel.tree.set("tm:1", "name"), "叫声")
        self.assertEqual(panel.tree.set("tm:1", "status"), "未开放")
        panel.query.set("叫声")
        panel.tree.selection_set("tm:1")
        panel.toggle_selected()
        self.assertEqual(panel.tree.set("tm:1", "status"), "可学")
        self.assertEqual(self.project.rom.read(202, 1), b"\x00")
        self.editor.save_record()
        self.assertEqual(self.project.rom.read(202, 2), b"\x02\x00")
        self.assertEqual(len(self.project.rom.history), 1)
        self.assertEqual(panel.query.get(), "叫声")
        self.assertEqual(panel.tree.selection(), ("tm:1",))
        self.editor.undo()
        self.assertEqual(panel.tree.set("tm:1", "status"), "未开放")
        self.editor.redo()
        self.assertEqual(panel.tree.set("tm:1", "status"), "可学")
        panel.compatibility.set("可学")
        panel.refresh("tm:1")
        self.editor.open_learned_move(2)
        self.editor.return_to_learnsets()
        self.assertEqual(panel.query.get(), "叫声")
        self.assertEqual(panel.compatibility.get(), "可学")
        self.assertEqual(panel.tree.selection(), ("tm:1",))

    def test_move_details_preserve_the_learning_origin_and_respect_cancel(self):
        self.load_workbench_fixture()
        self.editor.table_name.set("升级招式")
        self.editor.select_table()
        panel = self.editor.learnsets
        panel.stage_move("level_up", 1, 10)
        with patch("gba_tool.gui.messagebox.askyesnocancel", return_value=None):
            self.editor.open_learned_move(1)
        self.assertEqual(self.editor.active_table, "level_up")
        self.assertTrue(panel.has_changes())
        with patch("gba_tool.gui.messagebox.askyesnocancel", return_value=True):
            self.editor.open_learned_move(1)
        self.assertEqual(self.editor.record_label.get(), "拍击")
        self.assertEqual(self.editor.move_origin[:2], ("level_up", 1))
        self.editor.return_to_learnsets()
        self.assertEqual(self.editor.active_table, "level_up")
        self.assertEqual(self.editor.record_id, 1)
        self.assertEqual(panel.tree.set("level_up:0", "name"), "拍击")

    def test_open_rom_button_routes_built_rom_to_project_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "built.gba"
            source.write_bytes(b"built ROM")
            project_directory = source.parent / "project"
            project_directory.mkdir()
            fingerprint = hashlib.sha256(source.read_bytes()).hexdigest()
            (project_directory / "project.json").write_text(
                json.dumps({"working_sha256": fingerprint}), encoding="utf-8")
            with patch.object(self.editor, "_leave_project", return_value=True), \
                    patch("gba_tool.gui.filedialog.askopenfilename", return_value=str(source)), \
                    patch.object(self.editor, "load_built_rom") as load, \
                    patch("gba_tool.gui.messagebox.showerror") as error:
                self.assertEqual(self.editor.buttons["new"].cget("text"), "打开 ROM")
                self.editor.buttons["new"].invoke()
            load.assert_called_once_with(source, fingerprint)
            error.assert_not_called()

    def test_load_built_rom_opens_matching_replayed_project(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "built.gba"
            data = bytes([7]) * 512
            source.write_bytes(data)
            fingerprint = hashlib.sha256(data).hexdigest()
            project_directory = source.parent / "project"
            project_directory.mkdir()
            (project_directory / "project.json").write_text(
                json.dumps({"working_sha256": fingerprint}), encoding="utf-8")
            rom = RomImage(data)
            rom.authorize(192, 196, "fixture")
            loaded = SimpleNamespace(rom=rom, adapter=FixtureAdapter(rom),
                                     resources=SimpleNamespace(list_resources=lambda index: []))
            with patch.object(self.editor, "_open_project", return_value=loaded) as open_project:
                self.editor.load_built_rom(source, fingerprint)
            open_project.assert_called_once_with(project_directory)
            self.assertIs(self.editor.project, loaded)
            self.assertEqual(self.editor.directory, project_directory)

    def test_exported_rom_opens_by_build_report_sha_without_sibling_project(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            data = bytes([7]) * 512
            rom = RomImage(data)
            fingerprint = hashlib.sha256(data).hexdigest()
            name = "究极绿宝石V5.5.1.gba"
            published = root / "artifacts" / "ue56-next101-development" / name
            project_directory = published.parent / "project"
            project_directory.mkdir(parents=True)
            (project_directory / "project.json").touch()
            published.write_bytes(data)
            published.with_suffix(".gba.build.json").write_text(json.dumps({
                "output_sha256": fingerprint, "source_sha256": rom.sha256,
            }), encoding="utf-8")
            output = root / "outputs" / name
            output.parent.mkdir()
            output.write_bytes(data)
            independent = output.with_name("含游戏内修改器.gba")
            independent.write_bytes(data + b"overlay")
            loaded = SimpleNamespace(rom=rom, adapter=FixtureAdapter(rom),
                                     resources=SimpleNamespace(list_resources=lambda index: []))
            with patch("gba_tool.rom_profiles.ROOT", root), \
                    patch.object(self.editor, "_open_project", return_value=loaded) as open_project:
                self.editor.open_rom(output)
                with self.assertRaisesRegex(ValueError, "匹配的发布工程"):
                    self.editor.open_rom(independent)
            open_project.assert_called_once_with(project_directory)
            self.assertIs(self.editor.project, loaded)

    def test_open_latest_cancellation_keeps_pending_fields(self):
        self.replace("hp", "25")
        with patch("gba_tool.gui.messagebox.askyesnocancel", return_value=None) as ask, \
                patch("gba_tool.rom_profiles.discover_latest_delivery") as discover:
            self.editor.buttons["latest"].invoke()
        ask.assert_called_once()
        discover.assert_not_called()
        self.assertIs(self.editor.project, self.project)
        self.assertTrue(self.editor.form_changed())

    def test_load_built_rom_rejects_replay_mismatch_without_switching(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "built.gba"
            source.write_bytes(b"built ROM")
            fingerprint = hashlib.sha256(source.read_bytes()).hexdigest()
            project_directory = source.parent / "project"
            project_directory.mkdir()
            (project_directory / "project.json").write_text(
                json.dumps({"working_sha256": fingerprint}), encoding="utf-8")
            previous_directory = self.editor.directory
            previous_data = bytes(self.project.rom.data)
            wrong_project = SimpleNamespace(rom=RomImage(bytes([8]) * 512))
            with patch.object(self.editor, "_open_project", return_value=wrong_project) as open_project, \
                    patch("gba_tool.gui.messagebox.showerror") as error:
                self.editor._run(lambda: self.editor.load_built_rom(source, fingerprint))
            open_project.assert_called_once_with(project_directory)
            error.assert_called_once()
            self.assertIs(self.editor.project, self.project)
            self.assertEqual(self.editor.directory, previous_directory)
            self.assertEqual(bytes(self.project.rom.data), previous_data)

    def test_project_load_can_be_cancelled(self):
        resume = Event()
        stopped = Event()

        def delayed_open(directory, *, progress, use_cache):
            self.assertTrue(use_cache)
            if resume.wait(3):
                try:
                    progress("正在校验")
                except CancelledError:
                    stopped.set()
                    raise

        def cancel():
            button = next(widget for widget in descendants(self.root, "TButton")
                          if widget.cget("text") == "取消")
            button.invoke()

        try:
            with patch("gba_tool.project.Project.open", side_effect=delayed_open):
                self.root.after(20, cancel)
                self.assertIsNone(self.editor._open_project(Path("fixture-project")))
        finally:
            resume.set()
        self.assertTrue(stopped.wait(3))
        self.assertIs(self.editor.project, self.project)

    def load_catalog_fixture(self):
        rom = RomImage(bytes(512))
        rom.authorize(192, 202, "catalog fixture")
        self.project = SimpleNamespace(rom=rom, adapter=CatalogFixtureAdapter(rom),
                                       resources=SimpleNamespace(list_resources=lambda index: []))
        self.editor.load_project(self.project, Path("catalog-project"))
        self.editor.entries.selection_set("0")
        self.editor.select_record()

    def load_reference_fixture(self):
        self.load_catalog_fixture()
        self.project.adapter.id = "ultimate-emerald-55"
        self.project.adapter.catalogs["abilities"] = [
            {"id": 0, "name": "无特性", "description": ""},
            {"id": 65, "name": "茂盛", "description": "草属性招式威力提高。"},
            {"id": 80, "name": "变幻自如", "description": "改变自身属性。"},
            {"id": 79, "name": "锋锐", "description": "切割类招式威力提高。"},
        ]
        records = self.project.adapter.records
        self.project.adapter.records = lambda table: [dict(row, name=row.get("name", f"测试物种{row['id']}"))
                                                       for row in records(table)] if table == "species" else records(table)
        for manager in ("species_addition", "move_addition", "ability_addition"):
            setattr(self.project, manager, SimpleNamespace(active=False, can_add=True))
        fingerprint = patch("gba_tool.reference_data.ULTIMATE_SHA256", self.project.rom.sha256)
        fingerprint.start()
        self.addCleanup(fingerprint.stop)
        self.project.save = Mock()
        self.project.validate = Mock(return_value=[])
        self.project.adapter.update_record = Mock()
        self.editor.refresh_data()

    def reference_controls(self, window):
        selector = next(widget for widget in window.winfo_children() if widget.winfo_class() == "TCombobox")
        details = next(widget for widget in window.winfo_children() if isinstance(widget, tk.Text))
        button = next(widget for frame in window.winfo_children() for widget in frame.winfo_children()
                      if widget.winfo_class() == "TButton" and widget.cget("text") == "导入参考数据")
        return selector, details, button

    def test_reference_species_import_uses_mapped_fields_and_discloses_placeholder_assets(self):
        self.load_reference_fixture()

        def create(fields):
            record = {"id": 1200, **fields}
            self.project.adapter.new_species[1200] = record
            return record

        self.project.add_species = Mock(side_effect=create)
        window = self.editor.show_reference_import()
        selector, details, button = self.reference_controls(window)
        self.assertEqual(selector.get(), "新叶喵")
        self.assertIn("图鉴使用模板占位", details.get("1.0", "end"))
        self.assertIn("本包不含官方素材", details.get("1.0", "end"))
        self.assertFalse(button.instate(["disabled"]))
        with patch("gba_tool.gui.messagebox.showerror") as error:
            button.invoke()
        error.assert_not_called()
        fields = self.project.add_species.call_args.args[0]
        self.assertEqual(fields["name"], "新叶喵")
        self.assertEqual(fields["types"], [12, 12])
        self.assertEqual(fields["abilities"], [65, 65, 80])
        self.project.adapter.update_record.assert_any_call("evolutions", 1200, {"evolutions": []})
        self.project.adapter.update_record.assert_any_call("level_up", 1200, {"moves": []})
        self.assertEqual(self.editor.entries.selection(), ("1200",))
        self.project.save.assert_not_called()

    def test_reference_aqua_cutter_import_uses_reviewed_template_163(self):
        self.load_reference_fixture()

        def create(template, fields):
            record = {"id": 938, **fields}
            self.project.adapter.catalogs["moves"].append(record)
            return record

        self.project.add_move = Mock(side_effect=create)
        self.editor.table_name.set("招式")
        self.editor.select_table()
        selector, details, button = self.reference_controls(self.editor.show_reference_import())
        self.assertEqual(selector.get(), "水波刀")
        self.assertIn("高要害、非接触和锋锐 1.5 倍", details.get("1.0", "end"))
        self.assertIn("劈开占位", details.get("1.0", "end"))
        with patch("gba_tool.gui.messagebox.showerror") as error:
            button.invoke()
        error.assert_not_called()
        template, fields = self.project.add_move.call_args.args
        self.assertEqual(template, 163)
        self.assertEqual((fields["name"], fields["power"], fields["flags"]), ("水波刀", 70, 0x72))
        self.assertEqual(self.editor.entries.selection(), ("938",))

    def test_reference_unverified_ability_is_disabled_and_sharpness_reuses_79(self):
        self.load_reference_fixture()
        self.project.add_ability = Mock()
        self.editor.table_name.set("特性")
        self.editor.select_table()
        window = self.editor.show_reference_import()
        selector, details, button = self.reference_controls(window)
        selector.set("不存在")
        self.assertTrue(button.instate(["disabled"]))
        self.assertIn("当前项目暂不支持", details.get("1.0", "end"))
        selector.set("洁净之盐")
        self.assertTrue(button.instate(["disabled"]))
        self.assertIn("暂不支持导入", details.get("1.0", "end"))
        self.project.add_ability.assert_not_called()
        selector.set("锋锐")
        self.assertFalse(button.instate(["disabled"]))
        self.assertIn("锋锐（编号 79）", details.get("1.0", "end"))
        before = bytes(self.project.rom.data)
        with patch("gba_tool.gui.messagebox.showerror") as error:
            button.invoke()
        error.assert_not_called()
        self.project.add_ability.assert_not_called()
        self.project.save.assert_not_called()
        self.assertEqual(bytes(self.project.rom.data), before)
        self.assertFalse(self.project.rom.history)
        self.assertEqual(self.editor.entries.selection(), ("79",))

    def test_reference_earth_eater_calls_existing_native_importer(self):
        self.load_reference_fixture()

        def create(fields):
            record = {"id": 342, "name": fields["name"], "description": fields["description"]}
            self.project.adapter.catalogs["abilities"].append(record)
            return record

        self.project.add_ability = Mock(side_effect=create)
        self.editor.table_name.set("特性")
        self.editor.select_table()
        selector, details, button = self.reference_controls(self.editor.show_reference_import())
        self.assertEqual(selector.get(), "土食")
        self.assertIn("真实原生效果", details.get("1.0", "end"))
        self.assertFalse(button.instate(["disabled"]))
        with patch("gba_tool.gui.messagebox.showerror") as error:
            button.invoke()
        error.assert_not_called()
        self.assertEqual(self.project.add_ability.call_args.args[0]["effect"], "earth_eater")
        self.assertEqual(self.editor.entries.selection(), ("342",))

    def test_reference_item_import_requires_explicit_placeholder_opt_in(self):
        self.load_reference_fixture()
        self.project.item_addition = SimpleNamespace(active=False, can_add=True)
        self.editor.table_name.set("道具")
        self.editor.select_table()
        window = self.editor.show_reference_import()
        selector, details, button = self.reference_controls(window)
        self.assertEqual(selector.get(), "特性护盾")
        self.assertIn("请先勾选占位导入确认", details.get("1.0", "end"))
        self.assertTrue(button.instate(["disabled"]))
        checkbox = next(widget for widget in window.winfo_children() if widget.winfo_class() == "TCheckbutton")
        checkbox.invoke()
        self.assertIn("携带效果清零", details.get("1.0", "end"))
        self.assertFalse(button.instate(["disabled"]))
        def create(template, fields):
            record = {"id": 800, "name": fields["name"]}
            self.project.adapter.catalogs["items"].append(record)
            return record

        self.project.add_item = Mock(side_effect=create)
        with patch("gba_tool.gui.messagebox.showerror") as error:
            button.invoke()
        error.assert_not_called()
        template, fields = self.project.add_item.call_args.args
        self.assertEqual((template, fields["name"], fields["price"]), (181, "特性护盾", 20000))
        self.assertEqual(self.editor.entries.selection(), ("800",))

    def test_named_abilities_and_held_items_save_and_undo(self):
        self.load_catalog_fixture()
        abilities = self.editor.choice_fields["abilities"]
        items = self.editor.choice_fields["items"]
        self.assertEqual(len(abilities), 3)
        self.assertEqual(len(items), 2)
        self.assertNotIn("abilities", self.editor.fields)
        abilities[0]["variable"].set("茂盛 [ID 1]")
        abilities[1]["variable"].set("茂盛 [ID 2]")
        abilities[2]["variable"].set("叶绿素 [ID 3]")
        items[0]["variable"].set("伤药 [ID 1]")
        items[1]["variable"].set("精灵球 [ID 2]")
        self.assertIn("草属性", abilities[0]["description"].get())
        self.assertIn("另一个", abilities[1]["description"].get())
        self.assertEqual(items[0]["description"].get(), "回复体力。")
        self.assertTrue(self.editor.form_changed())
        self.editor.save_record()
        self.assertEqual(self.project.adapter.get_record("species", 0), {"id": 0, "abilities": [1, 2, 3], "items": [1, 2]})
        self.assertEqual(len(self.project.rom.history), 1)
        self.assertFalse(self.editor.form_changed())
        self.editor.undo()
        self.assertEqual(self.project.adapter.get_record("species", 0)["abilities"], [0, 0, 0])
        self.assertEqual(self.editor.choice_fields["abilities"][0]["variable"].get(), "无特性 [ID 0]")
        self.editor.redo()
        self.assertEqual(self.project.adapter.get_record("species", 0)["items"], [1, 2])

    def test_name_search_and_duplicate_names_preserve_ids(self):
        self.load_catalog_fixture()
        choice = self.editor.choice_fields["abilities"][0]
        choice["variable"].set("茂盛")
        self.editor.filter_choices(choice["widget"], choice["labels"])
        self.assertEqual(tuple(choice["widget"]["values"]), ("茂盛 [ID 1]", "茂盛 [ID 2]"))
        self.assertTrue(choice["widget"].bind("<KeyRelease>"))
        choice["variable"].set("ID 3")
        self.editor.filter_choices(choice["widget"], choice["labels"])
        self.assertEqual(tuple(choice["widget"]["values"]), ("叶绿素 [ID 3]",))
        choice["widget"].tk.call(choice["widget"]["postcommand"])
        self.assertEqual(tuple(choice["widget"]["values"]), ("叶绿素 [ID 3]",))
        choice["variable"].set("")
        choice["widget"].tk.call(choice["widget"]["postcommand"])
        self.assertEqual(len(choice["widget"]["values"]), 4)

    def test_unselected_name_or_id_rejects_without_writes(self):
        self.load_catalog_fixture()
        choices = self.editor.choice_fields["abilities"]
        choices[1]["variable"].set("茂盛 [ID 2]")
        for text in ("不存在", "茂盛", "2", "不存在 [ID 2]"):
            with self.subTest(text=text):
                choices[0]["variable"].set(text)
                with self.assertRaisesRegex(ValueError, "请选择列表"):
                    self.editor.save_record()
                self.assertFalse(self.project.rom.history)
                self.assertEqual(self.project.rom.read(192, 5), bytes(5))

    def test_catalog_tables_have_chinese_labels_and_descriptions(self):
        self.load_catalog_fixture()
        self.assertIn("特性", self.editor.table_choices)
        self.assertIn("道具", self.editor.table_choices)
        self.editor.table_name.set("特性")
        self.editor.select_table()
        self.editor.entries.selection_set("1")
        self.editor.select_record()
        self.assertEqual(self.editor.record["name"], "茂盛")
        self.assertIn("草属性", self.editor.fields["description"].get("1.0", "end-1c"))
        self.assertFalse(self.editor.choice_fields)

    def test_retired_item_slots_hidden_only_when_their_rom_rows_are_retired(self):
        from struct import pack_into

        from gba_tool import native_next102_items as retirement
        from gba_tool.adapters import UltimateEmerald55Adapter

        literal, items_at, stride = 240, 256, retirement.ITEM_STRIDE
        data = bytearray(items_at + 864 * stride)
        data[:stride] = retirement.EMPTY_ROW
        data[literal:literal + 4] = retirement.ENTRY_BYTES[4:]
        rom = RomImage(bytes(data))
        rom.authorize(literal, literal + 4, "fixture sanitizer")
        rom.authorize(items_at, len(data), "fixture items")
        adapter = CatalogFixtureAdapter(rom)
        adapter.id = UltimateEmerald55Adapter.id
        adapter.tables = adapter.tables | {"items": {"offset": items_at, "stride": stride}}
        adapter.catalogs["items"] += [{"id": ident, "name": "旧商店道具"} for ident in retirement.SHOP_ALIASES]
        adapter.catalogs["items"] += [{"id": 768, "name": "相邻道具"}, {"id": 863, "name": "最后一项"}]
        project = SimpleNamespace(rom=rom, adapter=adapter,
                                  resources=SimpleNamespace(list_resources=lambda index: []),
                                  copy_record=Mock())
        with patch.multiple(retirement, LITERAL=literal, ITEM_TABLE=0, EMPTY_ROW_ID=0):
            self.editor.load_project(project, Path("fixture-project"))
            self.assertTrue(self.editor.jump_to_record("species", 0))
            self.assertIn("旧商店道具 [ID 754]", self.editor.choice_fields["items"][0]["labels"])
            self.assertTrue(self.editor.jump_to_record("items", 754))
            self.editor.search.set("#754")
            self.assertEqual(self.editor.entries.get_children(), ("754",))
            with rom.transaction("Retire fixture item rows"):
                rom.write(literal, bytes(4))
                for ident in retirement.SHOP_ALIASES:
                    row = bytearray(retirement.EMPTY_ROW)
                    pack_into("<H", row, 14, ident)
                    rom.write(items_at + ident * stride, row)
            self.editor.refresh_data()
            self.assertFalse(self.editor.entries.get_children())
            self.assertIsNone(self.editor.record_id)
            self.assertFalse(self.editor.jump_to_record("items", 754))
            self.assertEqual(adapter.get_record("items", 754)["id"], 754)
            self.assertTrue(self.editor.jump_to_record("items", 768))
            with patch("gba_tool.gui.RecordPicker", return_value=SimpleNamespace(result=754)) as dialog:
                with self.assertRaisesRegex(ValueError, "不在当前数据表"):
                    self.editor.copy_record()
                self.assertNotIn(754, dialog.call_args.args[3].values())
                self.assertIn(863, dialog.call_args.args[3].values())
            project.copy_record.assert_not_called()
            self.assertTrue(self.editor.jump_to_record("species", 0))
            names = self.editor.choice_fields["items"][0]["labels"]
            self.assertTrue(set(names.values()).isdisjoint(retirement.SHOP_ALIASES))
            self.assertIn("相邻道具 [ID 768]", names)
            self.editor.undo()
            self.assertIn("旧商店道具 [ID 754]", self.editor.choice_fields["items"][0]["labels"])

    def test_empty_ability_names_have_a_label_without_changing_the_rom_name(self):
        self.load_catalog_fixture()
        self.project.adapter.catalogs["abilities"].append({"id": 4, "name": "", "description": ""})
        self.editor.refresh_data()
        self.assertEqual(self.editor.choice_fields["abilities"][0]["labels"]["暂无可读名称 [ID 4]"], 4)
        self.assertTrue(self.editor.jump_to_record("abilities", 4))
        self.assertEqual(self.editor.entries.set("4", "name"), "暂无可读名称")
        self.assertEqual(self.editor.fields["name"].get("1.0", "end-1c"), "")

    def test_item_addition_dialog_calls_verified_template_and_selects_new_id(self):
        self.load_catalog_fixture()
        self.project.item_addition = SimpleNamespace(active=False, can_add=True)

        def add_item(template, fields):
            record = {"id": 800, **fields}
            self.project.adapter.catalogs["items"].append(record)
            self.project.item_addition.active = True
            self.project.item_addition.can_add = False
            return record

        self.project.add_item = Mock(side_effect=add_item)
        self.editor.table_name.set("道具")
        self.editor.select_table()
        self.assertFalse(self.editor.buttons["add"].instate(["disabled"]))
        self.assertEqual(self.editor.buttons["add"].cget("text"), "新增道具")
        self.assertEqual(self.editor.buttons["add"].winfo_manager(), "grid")
        before_ranges = list(self.project.rom.free_ranges)
        window = self.editor.new_entry("items")
        labels = "\n".join(str(widget.cget("text")) for widget in window.winfo_children() if widget.winfo_class() == "TLabel")
        self.assertIn("6,408", labels)
        self.assertIn("181", labels)
        self.assertIn("approve-free", labels)
        name_entry = next(widget for widget in window.winfo_children() if widget.winfo_class() == "TEntry")
        description = next(widget for widget in window.winfo_children() if isinstance(widget, tk.Text))
        name_entry.insert(0, "新训练器")
        description.insert("1.0", "用于训练的新增道具。")
        button = next(widget for frame in window.winfo_children() for widget in frame.winfo_children()
                      if widget.winfo_class() == "TButton" and widget.cget("text") == "新增 ID 800")
        button.invoke()
        self.project.add_item.assert_called_once_with(181, {"name": "新训练器", "description": "用于训练的新增道具。"})
        self.assertEqual(self.editor.active_table, "items")
        self.assertEqual(self.editor.record_id, 800)
        self.assertEqual(self.editor.entries.selection(), ("800",))
        self.assertEqual(self.editor.fields["name"].get("1.0", "end-1c"), "新训练器")
        self.assertTrue(self.editor.buttons["add"].instate(["disabled"]))
        self.assertEqual(self.editor.buttons["add"].winfo_manager(), "")
        self.assertEqual(self.project.rom.free_ranges, before_ranges)
        self.assertFalse(window.winfo_exists())

    def test_item_addition_rejects_empty_name_or_unavailable_slot_and_reports_space(self):
        self.load_catalog_fixture()
        self.project.item_addition = SimpleNamespace(active=False, can_add=True)
        self.project.add_item = Mock(side_effect=ValueError("No approved free space fits"))
        with self.assertRaisesRegex(ValueError, "请填写"):
            self.editor.add_entry("items", " ", "")
        self.project.add_item.assert_not_called()
        with self.assertRaisesRegex(ValueError, "6,408"):
            self.editor.add_entry("items", "新训练器", "")
        self.project.add_item.assert_called_once_with(181, {"name": "新训练器"})
        self.assertFalse(self.project.rom.history)
        self.assertFalse(self.project.rom.free_ranges)
        self.project.item_addition.can_add = False
        with self.assertRaisesRegex(ValueError, "不可用"):
            self.editor.add_entry("items", "新训练器", "")

    def test_item_addition_cancel_and_unadapted_project_do_not_write(self):
        self.assertTrue(self.editor.buttons["add"].instate(["disabled"]))
        self.load_catalog_fixture()
        self.project.item_addition = SimpleNamespace(active=False, can_add=True)
        self.project.add_item = Mock()
        window = self.editor.new_entry("items")
        cancel = next(widget for frame in window.winfo_children() for widget in frame.winfo_children()
                      if widget.winfo_class() == "TButton" and widget.cget("text") == "取消")
        cancel.invoke()
        self.project.add_item.assert_not_called()
        self.assertFalse(window.winfo_exists())
        self.assertFalse(self.project.rom.history)

    def test_refresh_after_item_undo_clears_removed_new_record(self):
        self.load_catalog_fixture()
        self.project.adapter.catalogs["items"].append({"id": 800, "name": "新训练器"})
        self.editor.table_name.set("道具")
        self.editor.select_table()
        self.editor.entries.selection_set("800")
        self.editor.select_record()
        self.project.adapter.catalogs["items"].pop()
        self.editor.refresh_data()
        self.assertIsNone(self.editor.record_id)
        self.assertIsNone(self.editor.record)
        self.assertFalse(self.editor.fields)
        self.assertFalse(self.editor.entries.exists("800"))

    def test_species_and_move_addition_dialogs_use_confirmed_templates(self):
        for table, label, identifier, manager_name in (
            ("moves", "招式", 938, "move_addition"),
            ("species", "宝可梦", 1200, "species_addition"),
        ):
            with self.subTest(table=table):
                self.load_catalog_fixture()
                manager = SimpleNamespace(active=False, can_add=True)
                setattr(self.project, manager_name, manager)

                def create(fields):
                    record = {"id": identifier, **fields}
                    if table == "species":
                        self.project.adapter.new_species[identifier] = record
                    else:
                        self.project.adapter.catalogs[table].append(record)
                    manager.active = True
                    manager.can_add = False
                    return record

                self.project.add_move = Mock(side_effect=lambda template, fields: create(fields))
                self.project.add_species = Mock(side_effect=create)
                self.editor.table_name.set(label)
                self.editor.select_table()
                self.assertFalse(self.editor.buttons["add"].instate(["disabled"]))
                window = self.editor.new_entry(table)
                text = "\n".join(str(widget.cget("text")) for widget in window.winfo_children() if widget.winfo_class() == "TLabel")
                self.assertIn(str(identifier), text)
                self.assertIn("拍击模板（招式编号 1）" if table == "moves" else "妙蛙种子模板（内部编号 1）", text)
                self.assertIn("approve-free", text)
                name_entry = next(widget for widget in window.winfo_children() if widget.winfo_class() == "TEntry")
                name_entry.insert(0, "新测试条目")
                descriptions = [widget for widget in window.winfo_children() if isinstance(widget, tk.Text)]
                self.assertEqual(bool(descriptions), table == "moves")
                if descriptions:
                    descriptions[0].insert("1.0", "新技能说明。")
                button = next(widget for frame in window.winfo_children() for widget in frame.winfo_children()
                              if widget.winfo_class() == "TButton" and widget.cget("text") == f"新增 ID {identifier}")
                with patch("gba_tool.gui.messagebox.showerror") as error:
                    button.invoke()
                error.assert_not_called()
                if table == "moves":
                    self.project.add_move.assert_called_once_with(1, {"name": "新测试条目", "description": "新技能说明。"})
                    self.project.add_species.assert_not_called()
                else:
                    self.project.add_species.assert_called_once_with({"name": "新测试条目"})
                    self.project.add_move.assert_not_called()
                self.assertEqual(self.editor.record_id, identifier)
                self.assertEqual(self.editor.entries.selection(), (str(identifier),))
                self.assertTrue(self.editor.buttons["add"].instate(["disabled"]))
                self.assertFalse(self.project.rom.free_ranges)

    def test_eartheater_addition_defaults_show_real_effect_and_refresh_named_choices(self):
        self.load_catalog_fixture()
        self.project.ability_addition = SimpleNamespace(active=False, can_add=True)

        def create(fields):
            record = {"id": 342, **fields}
            self.project.adapter.catalogs["abilities"].append(record)
            self.project.ability_addition.active = True
            self.project.ability_addition.can_add = False
            return record

        self.project.add_ability = Mock(side_effect=create)
        self.editor.table_name.set("特性")
        self.editor.select_table()
        self.assertFalse(self.editor.buttons["add"].instate(["disabled"]))
        window = self.editor.new_entry("abilities")
        text = "\n".join(str(widget.cget("text")) for widget in window.winfo_children() if widget.winfo_class() == "TLabel")
        self.assertIn("342", text)
        self.assertIn("地面属性招式无效", text)
        self.assertIn("1/4", text)
        self.assertIn("不能使用任意效果脚本", text)
        self.assertIn("已核实", text)
        name = next(widget for widget in window.winfo_children() if widget.winfo_class() == "TEntry")
        description = next(widget for widget in window.winfo_children() if isinstance(widget, tk.Text))
        self.assertEqual(name.get(), "土食")
        self.assertIn("四分之一", description.get("1.0", "end-1c"))
        expected = {"name": name.get(), "description": description.get("1.0", "end-1c")}
        button = next(widget for frame in window.winfo_children() for widget in frame.winfo_children()
                      if widget.winfo_class() == "TButton" and widget.cget("text") == "新增 ID 342")
        with patch("gba_tool.gui.messagebox.showerror") as error:
            button.invoke()
        error.assert_not_called()
        self.project.add_ability.assert_called_once_with(expected)
        self.assertEqual(self.editor.entries.selection(), ("342",))
        self.assertTrue(self.editor.buttons["add"].instate(["disabled"]))
        self.editor.table_name.set("宝可梦")
        self.editor.select_table()
        self.editor.entries.selection_set("0")
        self.editor.select_record()
        hidden = self.editor.choice_fields["abilities"][2]
        self.assertEqual(hidden["labels"]["土食 [ID 342]"], 342)
        hidden["variable"].set("土食 [ID 342]")
        self.assertEqual(hidden["description"].get(), expected["description"])
        self.assertFalse(self.project.rom.free_ranges)

    def test_form_save_and_undo_redo_are_one_transaction(self):
        self.replace("hp", "25")
        self.replace("attack", "0x40")
        self.assertTrue(self.editor.form_changed())
        self.editor.save_record()
        self.assertEqual(self.project.rom.read(192, 2), bytes([25, 64]))
        self.assertEqual(len(self.project.rom.history), 1)
        self.assertFalse(self.editor.form_changed())
        self.assertIn("*", self.root.title())
        self.editor.undo()
        self.assertEqual(self.project.rom.read(192, 2), bytes(2))
        self.assertNotIn("*", self.root.title())
        self.editor.redo()
        self.assertEqual(self.project.rom.read(192, 2), bytes([25, 64]))
        self.assertEqual(self.project.rom.source, bytes(512))

    def test_bad_field_prevents_every_write(self):
        self.replace("hp", "20")
        self.replace("attack", "invalid")
        with self.assertRaisesRegex(ValueError, "攻击"):
            self.editor.save_record()
        self.assertEqual(self.project.rom.read(192, 2), bytes(2))
        self.assertFalse(self.project.rom.history)

    def test_discard_or_cancel_pending_form(self):
        self.replace("hp", "25")
        with patch("gba_tool.gui.messagebox.askyesnocancel", return_value=None):
            self.assertFalse(self.editor._finish_form())
        self.assertTrue(self.editor.form_changed())
        with patch("gba_tool.gui.messagebox.askyesnocancel", return_value=False):
            self.assertTrue(self.editor._finish_form())
        self.assertFalse(self.editor.form_changed())
        self.assertFalse(self.project.rom.history)

    def test_search_and_reported_errors(self):
        self.editor.search.set("no match")
        self.assertEqual(self.editor.entries.get_children(), ())
        self.editor.search.set("0")
        self.assertEqual(self.editor.entries.get_children(), ("0",))
        with patch("gba_tool.gui.messagebox.showerror") as error:
            self.editor._run(lambda: (_ for _ in ()).throw(ValueError("blocked")))
        self.assertEqual(error.call_args.args[1], "blocked")
        self.assertIn("blocked", self.editor.status.get())

    def test_selecting_another_record_keeps_new_selection_after_saving(self):
        self.replace("hp", "25")
        self.editor.entries.selection_set("1")
        with patch("gba_tool.gui.messagebox.askyesnocancel", return_value=True):
            self.editor.select_record()
            self.root.update()
        self.assertEqual(self.editor.record_id, 1)
        self.assertEqual(self.editor.entries.selection(), ("1",))
        self.assertEqual(self.project.rom.read(192, 2), bytes([25, 0]))

    def test_copy_action_selects_existing_target_and_supports_undo(self):
        self.replace("hp", "25")
        self.editor.save_record()

        def copy_record(table, source, target):
            record = self.project.adapter.get_record(table, source)
            with self.project.rom.transaction("Copy fixture"):
                self.project.adapter.update_record(table, target, {key: value for key, value in record.items() if key != "id"})
            return self.project.adapter.get_record(table, target)

        self.project.copy_record = Mock(side_effect=copy_record)
        with patch("gba_tool.gui.RecordPicker", return_value=SimpleNamespace(result=1)) as dialog:
            self.editor.copy_record()
        self.project.copy_record.assert_called_once_with("species", 0, 1)
        self.assertIn("可撤销", dialog.call_args.args[2])
        self.assertEqual(set(dialog.call_args.args[3].values()), {0, 1})
        self.assertEqual(self.editor.record_id, 1)
        self.assertEqual(self.editor.entries.selection(), ("1",))
        self.assertEqual(self.project.rom.read(192, 4), bytes([25, 0, 25, 0]))
        self.editor.undo()
        self.assertEqual(self.project.rom.read(192, 4), bytes([25, 0, 0, 0]))
        self.assertEqual(self.editor.record["hp"], 0)

    def test_copy_cancel_and_missing_selection_do_not_write(self):
        self.project.copy_record = Mock()
        with patch.object(self.editor, "choose_record", return_value=None):
            self.editor.copy_record()
        self.editor.record = None
        self.editor.copy_record()
        self.project.copy_record.assert_not_called()
        self.assertFalse(self.project.rom.history)

    def set_resources(self, kind="front_sprite"):
        self.project.resources = SimpleNamespace(
            list_resources=lambda index: [{"kind": kind, "width": 8, "height": 16}],
            preview_image=Mock(return_value=PREVIEW_PNG), export_resource=Mock(), import_resource=Mock(),
        )
        self.editor.refresh_resources()

    def test_sprite_preview_pixels_zoom_and_shiny(self):
        self.set_resources()
        self.assertEqual(self.editor.notebook.tab(self.editor.resource_tab, "state"), "normal")
        self.assertEqual(self.editor.notebook.tab(self.editor.cry_tab, "state"), "hidden")
        preview = self.project.resources.preview_image
        preview.assert_called_once_with(0, "front_sprite", shiny=False)
        self.assertEqual(self.editor.resource_kind.get(), "正面精灵图")
        image = self.editor.resource_image
        self.assertEqual((image.width(), image.height()), (16, 32))
        self.assertTrue(image.transparency_get(0, 0))
        self.assertEqual(image.get(2, 0), (0, 255, 0))
        self.assertIn("全部帧", self.editor.resource_preview_hint.get())
        self.editor.resource_zoom.set("4")
        self.editor.resource_shiny.set(True)
        self.editor.show_resource()
        preview.assert_called_with(0, "front_sprite", shiny=True)
        self.assertEqual((self.editor.resource_image.width(), self.editor.resource_image.height()), (32, 64))
        self.assertFalse(self.project.rom.history)

    def test_icon_ignores_shiny_and_nonimage_clears_preview(self):
        self.editor.resource_shiny.set(True)
        self.set_resources("icon")
        self.project.resources.preview_image.assert_called_once_with(0, "icon", shiny=False)
        self.assertTrue(self.editor.resource_shiny_box.instate(["disabled"]))
        self.set_resources("normal_palette")
        self.project.resources.preview_image.assert_not_called()
        self.assertIsNone(self.editor.resource_image)
        self.assertTrue(self.editor.resource_zoom_box.instate(["disabled"]))

    def test_bad_preview_reports_error_without_blocking_resource_details(self):
        self.set_resources()
        self.project.resources.preview_image.side_effect = ValueError("invalid palette")
        self.editor.show_resource()
        self.assertIsNone(self.editor.resource_image)
        text = self.editor.resource_preview.itemcget(self.editor.resource_preview.find_all()[0], "text")
        self.assertIn("invalid palette", text)
        self.assertIn("正面精灵图", self.editor.resource_info.get("1.0", "end"))

    def test_resource_dialogs_default_to_png_and_keep_binary_formats(self):
        self.set_resources()
        with patch("gba_tool.gui.filedialog.asksaveasfilename", return_value="sprite.png") as dialog:
            self.editor.export_resource()
        self.assertEqual(dialog.call_args.kwargs["defaultextension"], ".png")
        self.assertEqual(dialog.call_args.kwargs["initialfile"], "0_front_sprite.png")
        self.project.resources.export_resource.assert_called_once_with(0, "front_sprite", "sprite.png")
        with patch("gba_tool.gui.filedialog.askopenfilename", return_value="sprite.png") as dialog:
            self.editor.import_resource()
        self.assertIn("*.png *.bmp *.bin *.lz", dialog.call_args.kwargs["filetypes"][0])
        self.project.resources.import_resource.assert_called_once_with(0, "front_sprite", "sprite.png")

    def test_cry_export_copy_and_shared_protection_controls(self):
        manager = SimpleNamespace(read=Mock(return_value={"species": 1, "cry_id": 24, "editable": True}),
                                  export_wav=Mock(), copy_cry=Mock())
        self.project.cries = manager
        self.editor.entries.selection_set("1")
        self.editor.select_record()
        self.assertEqual(self.editor.notebook.tab(self.editor.cry_tab, "state"), "normal")
        self.assertFalse(self.editor.buttons["cry_export"].instate(["disabled"]))
        self.assertFalse(self.editor.buttons["cry_copy"].instate(["disabled"]))
        self.editor.cry_reverse.set(True)
        self.editor.refresh_cry()
        manager.read.assert_called_with(1, True)
        with patch("gba_tool.gui.filedialog.asksaveasfilename", return_value="cry.wav"):
            self.editor.export_cry()
        manager.export_wav.assert_called_once_with(1, "cry.wav", True)
        with patch.object(self.editor, "choose_record", return_value=1):
            self.editor.copy_cry()
        manager.copy_cry.assert_called_once_with(1, 1)
        manager.read.return_value = {"species": 1, "editable": False, "shared_species": [2]}
        self.editor.refresh_cry()
        self.assertTrue(self.editor.buttons["cry_copy"].instate(["disabled"]))
        self.assertFalse(self.editor.buttons["cry_export"].instate(["disabled"]))
        self.assertFalse(self.project.rom.history)

    def test_resource_copy_and_cancel(self):
        self.editor.entries.selection_set("1")
        self.editor.select_record()
        self.set_resources()
        self.project.resources.copy_resource = Mock()
        with patch.object(self.editor, "choose_record", return_value=None):
            self.editor.copy_resource()
        self.project.resources.copy_resource.assert_not_called()
        with patch.object(self.editor, "choose_record", return_value=1):
            self.editor.copy_resource()
        self.project.resources.copy_resource.assert_called_once_with(1, 1, "front_sprite")
        self.assertFalse(self.project.rom.history)

    def test_developer_analysis_is_readonly(self):
        before = bytes(self.project.rom.data)
        regions = list(self.project.rom.regions)
        self.project.free_candidates = Mock(return_value=[{"approved": False, "start": 256, "end": 512}])
        with patch("gba_tool.analysis.analyze_expansion", return_value={"tables": []}):
            self.editor.show_analysis()
        self.project.free_candidates.assert_called_once_with()
        self.assertEqual(bytes(self.project.rom.data), before)
        self.assertEqual(self.project.rom.regions, regions)
        self.assertEqual(self.project.rom.history, [])
        for widget in self.root.winfo_children():
            if isinstance(widget, tk.Toplevel):
                details = "\n".join(text.get("1.0", "end") for text in descendants(widget, "Text"))
                self.assertIn("起始文件偏移", details)
                self.assertIn("已授权", details)
                widget.destroy()

    def test_capacity_keeps_full_or_zero_slots_out_of_upgrade_plan(self):
        from gba_tool import capacity

        counts = {"species": 120, "moves": 69, "abilities": 46, "items": 64}
        report = {
            "new_id_counts": counts,
            "max_new_ids": capacity.MAX_NEW_IDS,
            "source_counts": capacity.SOURCE_COUNTS,
            "total_counts": {name: capacity.SOURCE_COUNTS[name] + count for name, count in counts.items()},
            "first_ids": capacity.FIRST_IDS,
            "max_reasons": capacity.MAX_REASONS,
        }
        self.project.save = Mock()
        with patch.object(capacity, "report", return_value=report), \
                patch.object(capacity, "apply", return_value={"after": {**counts, "moves": 70}}) as grow, \
                patch("gba_tool.gui.messagebox.showerror") as error:
            self.editor.show_capacity()
            window = next(widget for widget in self.root.winfo_children() if isinstance(widget, tk.Toplevel))
            inputs = descendants(window, "TSpinbox")
            self.assertEqual(len(inputs), 3)
            apply = next(widget for widget in descendants(window, "TButton") if widget.cget("text") == "应用扩容")
            self.assertTrue(apply.instate(["disabled"]))
            inputs[1].set("0")
            inputs[2].set("")
            self.assertTrue(apply.instate(["disabled"]))
            inputs[0].set("70")
            apply.invoke()
            grow.assert_called_once_with(self.project, {"moves": 70})
            self.project.save.assert_called_once()
            error.assert_not_called()

    def test_gen9_browser_lists_pack_without_writes(self):
        from gba_tool.project import Project

        source = verified_rom_path()
        if source is None:
            self.skipTest("Verified local ROM not available")
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(source, Path(directory) / "project")
            self.editor.load_project(project, project.directory)
            before = bytes(project.rom.data)
            self.editor.show_gen9()
            windows = [widget for widget in self.root.winfo_children() if isinstance(widget, tk.Toplevel)]
            self.assertTrue(windows)
            window = windows[-1]
            trees = descendants(window, "Treeview")
            self.assertEqual(len(trees), 4)
            self.assertEqual(sum(len(tree.get_children()) for tree in trees), 624)
            window.destroy()
            self.assertEqual(bytes(project.rom.data), before)
            self.assertEqual(project.rom.history, [])

    def test_gen9_dialog_imports_the_selected_species(self):
        from gba_tool.project import Project

        source = verified_rom_path()
        if source is None:
            self.skipTest("Verified local ROM not available")
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(source, Path(directory) / "project")
            self.editor.load_project(project, project.directory)
            self.editor.show_gen9()
            window = [widget for widget in self.root.winfo_children() if isinstance(widget, tk.Toplevel)][-1]
            species_tree = descendants(window, "Treeview")[0]
            species_tree.selection_set("tandemaus")
            buttons = {button.cget("text"): button for button in descendants(window, "TButton")}
            # Tk swallows callback exceptions, so an error surfaces only through
            # the modal dialog; assert it is never raised instead of hanging.
            with patch("gba_tool.gui.messagebox.showerror") as showerror:
                buttons["预检"].invoke()
                buttons["导入所选"].invoke()
                self.root.update_idletasks()
            self.assertEqual(showerror.call_args_list, [])
            names = [record["name"] for record in project.adapter.records("species")]
            self.assertIn("一对鼠", names)
            self.assertIn("已导入 1 项", self.editor.status.get())
            self.assertEqual(window.winfo_exists(), 0)

    def test_actual_rom_project_smoke(self):
        from gba_tool.adapters import ULTIMATE_SHA256
        from gba_tool.project import Project

        source = verified_rom_path()
        if source is None:
            self.skipTest("Verified local ROM not available")
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(source, Path(directory) / "project")
            self.editor.load_project(project, project.directory)
            self.editor.entries.selection_set("1")
            self.editor.select_record()
            self.assertTrue(self.editor.resources)
            self.assertIsNone(self.editor.resource_image)
            self.editor.notebook.select(self.editor.resource_tab)
            self.editor.show_current_tab()
            self.assertIsNotNone(self.editor.resource_image)
            self.assertEqual(self.editor.resource_image.width(), 128)
            self.assertIsNotNone(self.editor.cry_info)
            self.assertEqual(self.editor.table_name.get(), "宝可梦")
            stats = list(self.editor.record["stats"])
            stats[0] = stats[0] % 254 + 1
            self.editor.notebook.select(self.editor.edit_tab)
            self.editor.structured_fields["stats"]._variables[0].set(str(stats[0]))
            self.editor.save_record()
            self.editor._save_project()
            reopened = Project.open(project.directory)
            self.assertEqual(reopened.adapter.get_record("species", 1)["stats"], stats)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), ULTIMATE_SHA256)


if __name__ == "__main__":
    unittest.main()
