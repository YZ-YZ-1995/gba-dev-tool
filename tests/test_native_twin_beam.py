"""Execute both hits through the verified ROM's actual battle-script commands."""

import hashlib
from pathlib import Path
import struct
import tempfile
import unittest

from gba_tool import gen9, native_gen9_moves, twin_beam_evidence as beam
from gba_tool.move_addition import STATS
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import ac, unicorn


def run(data, move, *, protected=False, missed=False, ability=0, target_type=0,
        attack=100, special_attack=100, target_hp=200):
    cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
    cpu.mem_map(0x08000000, 0x2000000)
    cpu.mem_write(0x08000000, bytes(data))
    cpu.mem_map(0x02000000, 0x40000)
    cpu.mem_map(0x03000000, 0x8000)

    def put(at, value, fmt="<I"):
        cpu.mem_write(at, struct.pack(fmt, value))

    def get(at, fmt="<I"):
        return struct.unpack(fmt, cpu.mem_read(at, struct.calcsize(fmt)))[0]

    for at, value in ((0x02024218, 0x02030000), (0x020244A8, 0x02031000),
                      (0x02031018, 0x02032000), (0x03005D8C, 0x02033000),
                      (0x0202449C, 0x02034000), (0x0203F014, 0x02035000),
                      (0x020244A0, 0x02036000), (0x02031008, 0x02037000)):
        put(at, value)
    for at, value, fmt in ((0x0202406C, 2, "<B"), (0x02024077, 1, "<B"),
                           (0x0202420C, 1, "<B"), (0x020241EA, move, "<H"),
                           (0x02022FEC, 2, "<I"), (0x0203F000, ability, "<H")):
        put(at, value, fmt)
    for battler in (0, 1):
        base = 0x02024084 + battler * 88
        put(base, 25, "<H")
        for offset in (2, 4, 6, 8, 10):
            put(base + offset, 100, "<H")
        cpu.mem_write(base + 0x18, b"\x06" * 8)
        cpu.mem_write(base + 0x21, bytes((target_type, target_type)) if battler else b"\0\0")
        put(base + 0x28, 200, "<H")
        put(base + 0x2A, 50, "<B")
        put(base + 0x2C, 200, "<H")
        put(base + 0x0C, move, "<H")
        put(base + 0x24, 20, "<B")
    put(0x02024086, attack, "<H")
    put(0x0202408C, special_attack, "<H")
    put(0x02024104, target_hp, "<H")
    put(0x0202433C + 16, int(protected), "<B")
    if missed:
        put(0x020240A2, 0, "<B")
        put(0x020240FB, 12, "<B")
    for offset in range(2, 130, 2):
        put(0x0203F03C + offset, 65535, "<H")
    cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007D00)
    cpu.reg_write(ac.UC_ARM_REG_R0, 0x020241EA)
    cpu.reg_write(ac.UC_ARM_REG_R4, 0x02024214)
    cpu.emu_start(0x0804E9C3, 0x0804E9DA, count=100)
    if cpu.reg_read(ac.UC_ARM_REG_PC) != 0x0804E9DA:
        raise AssertionError("Native effect dispatch did not return")
    script = get(0x02024214)
    hits, accuracy_checks = [], 0
    for _ in range(2000):
        pointer = get(0x02024214)
        opcode = get(pointer, "<B")
        if opcode in (0x3D, 0x3E, 0x3F) or (opcode == 0x49 and len(hits) >= 2):
            break
        before = get(0x02024104, "<H")
        put(0x02024068, 0)
        cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007D00)
        cpu.emu_start(0x0803DE19, 0x0803DE2A, count=100000)
        if cpu.reg_read(ac.UC_ARM_REG_PC) != 0x0803DE2A:
            raise AssertionError(f"Native opcode {opcode:02X} did not return")
        after = get(0x02024104, "<H")
        if opcode == 1:
            accuracy_checks += 1
        if before != after:
            hits.append((before, after, opcode))
            if after == 0:
                break
    else:
        raise AssertionError("Native battle script exceeded its instruction limit")
    return {"script": script, "hits": hits, "checks": accuracy_checks,
            "hp": get(0x02024104, "<H"), "flags": get(0x0202427C, "<B")}


@unittest.skipUnless(unicorn is not None and verified_rom_path(), "Unicorn and verified ROM required")
class TwinBeamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST ONLY: native battle fixture")
            report = gen9.apply(project, {"moves": ["twin_beam"]})
            cls.move = report["entries"][0]["target_id"]
            cls.original = project.rom.source
            assert cls.original[STATS + 24 * 12:STATS + 25 * 12] == beam.TEMPLATE_ROW
            assert report["entries"][0]["native_execution_verified"]
            assert native_gen9_moves.verify(project, cls.move, "twin_beam")["ok"]
            assert gen9.verify(project, report)["status"] == "pass"
            cls.data = project.rom.data

    def test_pinned_source_accurately_specifies_two_noncontact_special_hits(self):
        raw = Path("references/scarlet-violet/src_data_moves_info.h").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f")
        text = raw.decode("utf8")
        start = text.index("[MOVE_TWIN_BEAM]")
        definition = text[start:text.index("\n    [MOVE_", start + 1)]
        for token in (".power = 40", ".type = TYPE_PSYCHIC", ".accuracy = 100", ".pp = 10",
                      ".category = DAMAGE_CATEGORY_SPECIAL", ".strikeCount = 2", ".metronomeBanned = TRUE"):
            self.assertIn(token, definition)
        self.assertNotIn(".makesContact = TRUE", definition)

    def test_two_hits_one_accuracy_check_and_original_template(self):
        result = run(self.data, self.move)
        original = run(self.original, 24)
        self.assertEqual(result["script"], original["script"])
        self.assertEqual(result["hits"], [(200, 182, 12), (182, 166, 12)])
        self.assertEqual(result["checks"], 1)
        self.assertEqual(len(original["hits"]), 2)
        self.assertEqual(run(self.data, 24), original)
        self.assertEqual(len(run(self.data, self.move, target_hp=1)["hits"]), 1)

    def test_accuracy_protect_and_noncontact(self):
        for option in ("protected", "missed"):
            result = run(self.data, self.move, **{option: True})
            self.assertEqual(result["hits"], [])
            self.assertEqual(result["flags"] & 1, 1)
        self.assertEqual(run(self.data, self.move, ability=181)["hits"], run(self.data, self.move)["hits"])
        self.assertNotEqual(run(self.original, 24, ability=181)["hits"], run(self.original, 24)["hits"])

    def test_psychic_type_and_special_attack(self):
        normal = run(self.data, self.move)
        self.assertEqual(run(self.data, self.move, target_type=17)["hits"], [])
        self.assertLess(run(self.data, self.move, target_type=3)["hp"], normal["hp"])
        self.assertEqual(run(self.data, self.move, attack=30)["hits"], normal["hits"])
        self.assertLess(run(self.data, self.move, special_attack=200)["hp"], normal["hp"])

    def test_exact_numeric_import_can_upgrade_and_undo(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST ONLY: numeric upgrade fixture")
            pack = gen9.load_pack()
            next(row for row in pack["moves"] if row["key"] == "twin_beam")["reference_effect"] = "test_numeric"
            report = gen9.apply(project, {"moves": ["twin_beam"]}, pack=pack)
            entry = report["entries"][0]
            before = project.rom.data
            native_gen9_moves.upgrade_numeric(project, entry["target_id"], "twin_beam", entry["name"])
            self.assertEqual(len(run(project.rom.data, entry["target_id"])["hits"]), 2)
            project.rom.undo()
            self.assertEqual(project.rom.data, before)


if __name__ == "__main__":
    unittest.main()


