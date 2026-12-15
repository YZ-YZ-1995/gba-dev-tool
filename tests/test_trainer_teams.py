from itertools import pairwise
from pathlib import Path
from struct import pack
import unittest
from unittest.mock import patch

from gba_tool import trainer_teams as teams
from gba_tool.native_next102_items import ITEM_REFERENCES
from gba_tool.native_trainer_integrity import TRAINER_ROOT


class TeamValidationTests(unittest.TestCase):
    def setUp(self):
        self.rom = pack("<8H", 80, 40, 12, 65, 15, 55, 75, 88)
        self.team = teams._Team(9, 0, 16, 3, (9,), False)
        self.enterContext(patch.object(teams, "_lookup", return_value=(self.team, {377, 754})))
        self.enterContext(patch.object(teams, "_limits", return_value=dict(species=1367, moves=1007, items=864)))

    def test_member_edits_are_bounded_and_ignore_client_offsets(self):
        row = self.team.member(self.rom, 0)
        payload = {"members": [row], "offset": 0xFF}
        self.assertEqual(teams.edits(self.rom, "trainer:9", payload), [])
        row.update(level=100, species=12, item=0, moves=[1, 2, 3, 0])
        changes = teams.edits(self.rom, "trainer:9", payload)
        self.assertEqual(changes, [(2, pack("<HH", 100, 12)), (6, b"\0\0"), (8, pack("<4H", 1, 2, 3, 0))])

    def test_invalid_fields_are_rejected(self):
        for field, bad_values in (
            ("level", (0, 101, "3", True, 1.5)), ("species", (0, 412, 1199, 1367)),
            ("item", (377, 754, -1, 864)), ("moves", ([0] * 4, [1], [1007, 2, 3, 4], [True, 1, 2, 3])),
        ):
            for bad in bad_values:
                with self.subTest(field=field, value=bad), self.assertRaises(ValueError):
                    row = self.team.member(self.rom, 0)
                    row[field] = bad
                    teams.edits(self.rom, "trainer:9", {"members": [row]})
        for members in ([], [{}, {}], [None], "空"):
            with self.assertRaises(ValueError):
                teams.edits(self.rom, "trainer:9", {"members": members})

    def test_unrecognized_rom_has_no_editable_regions(self):
        with self.assertRaisesRegex(ValueError, "next108"):
            teams.regions(bytes(4096))


class TrainerTeamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        path = next((root / "artifacts" / "ue56-next108-development").glob("*.gba"), None)
        if path is None:
            path = next((root / "outputs").glob("*next108*/*-标准版.gba"), None)
        if path is None:
            raise unittest.SkipTest("需要 next108 标准版 ROM")
        cls.rom = path.read_bytes()
        cls.rows = teams.catalog(cls.rom)

    def test_catalog_and_exact_slot_ownership(self):
        self.assertEqual(len(self.rows), 1314)
        self.assertEqual(sum(row["editable"] for row in self.rows), 1309)
        regions = teams.regions(self.rom)
        self.assertTrue(all(a[1] <= b[0] for a, b in pairwise(regions)))
        self.assertFalse(any(a <= ptr < b for a, b in regions for ptr in ITEM_REFERENCES))
        for row in self.rows:
            info = teams.detail(self.rom, row["key"])
            if row["editable"]:
                self.assertEqual(teams.edits(self.rom, row["key"], info), [])
            else:
                with self.assertRaisesRegex(ValueError, "重叠"):
                    teams.edits(self.rom, row["key"], info)

    def test_an_ordinary_party_has_no_extra_fields(self):
        info = teams.detail(self.rom, "trainer:5")
        self.assertEqual(info["offset"], 0x30B654)
        self.assertFalse(info["hasItems"] or info["hasMoves"])
        for field, value in (("item", 1), ("moves", [1, 2, 3, 4])):
            row = dict(info["members"][0], **{field: value})
            with self.assertRaises(ValueError):
                teams.edits(self.rom, "trainer:5", {"members": [row]})

    def test_custom_moves_and_exact_shared_party(self):
        info = teams.detail(self.rom, "trainer:38")
        self.assertEqual(info["members"][0]["moves"], [252, 182, 136, 428])
        # The live reader skips +6 even in 16-byte rows without the held-item flag.
        no_item = teams.detail(self.rom, "trainer:44")
        self.assertFalse(no_item["hasItems"])
        self.assertEqual(no_item["members"][0]["moves"], [306, 28, 40, 205])
        no_item["members"][0]["moves"][0] = 44
        self.assertEqual(teams.edits(self.rom, "trainer:44", no_item),
                         [(no_item["offset"] + 8, pack("<4H", 44, 28, 40, 205))])
        first = teams.detail(self.rom, "trainer:662")
        self.assertIn("665", first["notice"])
        first["members"][0].update(level=1, moves=[1, 2, 3, 4])
        updated = bytearray(self.rom)
        for at, data in teams.edits(self.rom, "trainer:662", first):
            updated[at:at + len(data)] = data
        second = teams.detail(updated, "trainer:665", reference=self.rom)
        self.assertEqual(second["members"], first["members"])

    def test_locked_items_and_changed_directories(self):
        changed = bytearray(self.rom)
        changed[TRAINER_ROOT] ^= 1
        with self.assertRaises(ValueError):
            teams.catalog(changed, reference=self.rom)
        locked = 0
        for row in self.rows:
            info = teams.detail(self.rom, row["key"])
            for member in info["members"]:
                if member["itemLocked"]:
                    locked += 1
                    member.update(item=0, itemLocked=False)
                    with self.assertRaisesRegex(ValueError, "已锁定"):
                        teams.edits(self.rom, row["key"], info)
        self.assertEqual(locked, 33)
