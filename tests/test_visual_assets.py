"""Native visual-workspace integration, always against a disposable fork."""

import base64
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gba_tool import visual_assets, web_assets
from gba_tool.project import Project
from gba_tool.rom import RomError, RomImage
from gba_tool.rom_profiles import NEXT108_SHA256
from gba_tool.web_editor import Workbench


class VisualGuardTests(unittest.TestCase):
    def test_permission_only_applies_to_exact_writes_of_one_transaction(self):
        rom = RomImage(bytes(512))
        with patch.object(visual_assets.scene_maps, "regions", return_value=[(180, 200)]):
            with rom.transaction("visual"):
                visual_assets._authorize(rom, "scene", b"", [(180, b"ok")])
                with self.assertRaises(RomError):
                    rom.write(180, b"no")
                rom.write(180, b"ok")
            self.assertFalse([i for i in rom.validate() if i["severity"] == "error"])
            self.assertEqual(rom.regions, [])
            with self.assertRaises(RomError):
                rom.write(180, b"no")
            rom.undo()
            with self.assertRaises(RomError):
                rom.write(180, b"ok")
            rom.redo()
            self.assertEqual(rom.read(180, 2), b"ok")

    def test_unknown_revision_or_missing_checkpoint_cannot_edit(self):
        fake = SimpleNamespace(project=None, map_checkpoint=None)
        with self.assertRaises(RomError):
            web_assets.read(fake, "scene")
        with self.assertRaises(RomError):
            web_assets.apply(fake, {"kind": "character"})

    def test_untrusted_label_does_not_grant_permissions(self):
        rom = RomImage(bytes(512))
        entry = dict(label="可视编辑 · scene · 0/9", allocations_before=[], allocations_after=[],
                     changes=[dict(offset=1, after=base64.b64encode(b"changed"))])
        with self.assertRaises(RomError):
            visual_assets.authorize_replay(SimpleNamespace(rom=rom), entry)
        self.assertEqual(rom.regions, [])

    def test_conflict_is_atomic_and_existing_region_is_not_extended(self):
        rom = RomImage(bytes(512))
        rom.authorize(200, 210, "other table")
        with patch.object(visual_assets.scene_maps, "regions", return_value=[(180, 230)]):
            with self.assertRaises(RomError), rom.transaction("rejected"):
                visual_assets._authorize(rom, "scene", b"", [(180, b"ok"), (199, b"bad")])
            self.assertEqual(rom.regions, [(200, 210, "other table")])
            with self.assertRaises(RomError):
                visual_assets._authorize(rom, "scene", b"", [(230, b"bad")])

    def test_encounters_reject_removing_an_original_species_and_rollback(self):
        rom = RomImage(bytes(512))
        rom.authorize(200, 248, "encounter")
        project = SimpleNamespace(rom=rom, wild_encounters=SimpleNamespace(_native_maximum=lambda: 1250),
                                  validate=lambda: [dict(severity="error", message="reserved")])
        item = dict(editable=True, slots=[dict(original=s) for s in [1, 2] * 6], offset=200)
        with patch.object(web_assets, "_check", return_value=(project, b"")), patch.object(web_assets, "_encounter", return_value=item):
            for values, reason in (([1] * 12, "至少"), ([True, 2] * 6, "有效"), ([1, 2] * 6, "reserved")):
                with self.assertRaisesRegex(RomError, reason):
                    web_assets.apply(None, dict(kind="encounter", key="0/16", payload=dict(species=values)))
                self.assertEqual(rom.data, rom.source)
                self.assertFalse(rom.history)


class DeliveryTests(unittest.TestCase):
    def test_apply_undo_save_replay_and_build(self):
        base = Path(__file__).resolve().parents[1] / "artifacts/ue56-next108-development/project"
        if not (base / "project.json").exists():
            self.skipTest("需要公开的 next108 标准工程")
        with TemporaryDirectory() as tmp:
            project = Project.open(base, use_cache=True)
            if sha256(project.rom.data).hexdigest() != NEXT108_SHA256:
                self.skipTest("标准交付工程已有用户修改")
            fork = project.fork(Path(tmp) / "fork")
            work = Workbench()
            work.load(Project.open(fork))
            work.loading = False

            def action(operation, **params):
                return work.action(dict(action=operation, revision=work.revision, **params))

            for kind, key in (("character", "front:0"), ("scene", "0/9"), ("team", "trainer:38")):
                row = web_assets.read(work, kind, key)
                if kind == "character":
                    row["pixels"][2080] ^= 1
                    payload = dict(pixels=row["pixels"])
                elif kind == "scene":
                    row["cells"][42] ^= 1024
                    event = next(e for e in row["events"] if e["movable"])
                    event["x"] = (event["x"] + 1) % row["width"]
                    payload = dict(cells=row["cells"], moves=[event])
                else:
                    row["members"][0].update(level=3, moves=[1, 2, 3, 4])
                    payload = dict(members=row["members"])
                previous = work.project.rom.data
                action("visual", kind=kind, key=key, payload=payload)
                edited = work.project.rom.data
                self.assertNotEqual(previous, edited)
                action("undo")
                self.assertEqual(previous, work.project.rom.data)
                action("redo")
                self.assertEqual(edited, work.project.rom.data)
                self.assertIsNotNone(work.map_checkpoint)
            encounters = web_assets.read(work, "encounter")["rows"]
            self.assertEqual(len(encounters), len({r["key"] for r in encounters}))
            encounter = next(r for r in encounters if r["editable"] and r["key"] == "24/16")
            row = web_assets.read(work, "encounter", encounter["key"])
            ids = [s["species"] for s in row["slots"]]
            self.assertTrue(row["slots"][5]["locked"])
            self.assertTrue(row["slots"][6]["locked"])
            forbidden = ids.copy()
            forbidden[5], forbidden[0] = forbidden[0], forbidden[5]
            with self.assertRaisesRegex(RomError, "占用"):
                action("visual", kind="encounter", key=row["key"], payload={"species": forbidden})
            other = next(i for i, value in enumerate(ids) if value != ids[0])
            ids[0], ids[other] = ids[other], ids[0]
            action("visual", kind="encounter", key=row["key"], payload={"species": ids})
            action("save")
            self.assertEqual(Project.open(fork).rom.data, work.project.rom.data)
            output = Path(tmp) / "build.gba"
            action("build", path=str(output))
            self.assertEqual(output.read_bytes(), Project.open(fork).rom.data)
            self.assertEqual(sha256(project.rom.data).hexdigest(), NEXT108_SHA256)
