"""Focused execution checks for the native two-stage Speed reduction."""

from pathlib import Path
import unittest

from gba_tool import gen9, native_gen9_moves, native_spin_out
from gba_tool.move_addition import STATS
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path(), "Verified ROM and Unicorn required")
class NativeSpinOutTests(unittest.TestCase):
    def test_pinned_source_and_actual_stat_change(self):
        source = (Path(__file__).resolve().parents[1] / "references/scarlet-violet/src_data_moves_info.h").read_text(encoding="utf8")
        definition = source.split("[MOVE_SPIN_OUT]", 1)[1].split("\n    [MOVE_", 1)[0]
        for value in (".speed = 2", ".self = TRUE", ".makesContact = TRUE"):
            self.assertIn(value, definition)
        pack = next(row for row in gen9.load_pack()["moves"] if row["key"] == "spin_out")
        self.assertEqual(native_gen9_moves.specification(pack)["effect_template"], 359)
        rom = bytearray(verified_rom_path().read_bytes())
        self.assertEqual(rom[STATS + 359 * 12:STATS + 360 * 12], native_spin_out.MAPPING[1])
        rom[STATS + 359 * 12 + 9] = native_spin_out.STAT_PARAMETER
        for options, stage in (({}, 4), ({"protected": True}, 6), ({"missed": True}, 6),
                               ({"ability": 126}, 8), ({"ability": 86}, 2)):
            with self.subTest(options=options):
                result = run_damage_script(bytes(rom), 359, **options)
                self.assertEqual(result["stages_user"][3], stage)
                if options.get("protected") or options.get("missed"):
                    self.assertEqual(result["hp"], [200, 200])
                else:
                    self.assertLess(result["hp"][1], 200)
