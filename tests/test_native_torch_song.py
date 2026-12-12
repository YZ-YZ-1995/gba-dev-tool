"""Pinned Torch Song fields and native damage/self-Sp. Atk path, excluding sound."""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import gen9, torch_song_evidence as song
from gba_tool.move_addition import ANIMATIONS, STATS
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn


@unittest.skipUnless(unicorn is not None and verified_rom_path(), "Unicorn and verified ROM required")
class TorchSongTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST ONLY: native battle fixture")
            report = gen9.apply(project, {"moves": ["torch_song"]})
            cls.move = report["entries"][0]["target_id"]
            cls.original = project.rom.source
            assert cls.original[STATS + 552 * 12:STATS + 553 * 12] == song.TEMPLATE_ROW
            cls.stats = project.move_addition.offset("stats")
            cls.data = project.rom.data

    def test_pinned_upstream_defines_sound_and_certain_special_attack(self):
        raw = Path("references/scarlet-violet/src_data_moves_info.h").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f")
        text = raw.decode("utf8")
        start = text.index("[MOVE_TORCH_SONG]")
        entry = text[start:text.index("\n    [MOVE_", start + 1)]
        for token in (".power = 80", ".type = TYPE_FIRE", ".accuracy = 100", ".pp = 10",
                      ".category = DAMAGE_CATEGORY_SPECIAL", ".soundMove = TRUE",
                      ".ignoresSubstitute = B_UPDATED_MOVE_FLAGS >= GEN_6", ".spAtk = 1",
                      ".self = TRUE", ".chance = 100"):
            self.assertIn(token, entry)
        self.assertNotIn(".makesContact = TRUE", entry)

    def test_native_damage_and_certain_boost_after_damage(self):
        result = run_damage_script(self.data, self.move)
        self.assertEqual(result["initial_script"], 0x09D0600F)
        self.assertEqual(result["hp"], [200, 164])
        self.assertEqual(result["stages_user"], [6, 6, 6, 6, 7, 6, 6, 6])
        damage = next(i for i, x in enumerate(result["steps"]) if x["hp_before"] != x["hp_after"])
        stat = result["stage_events"][0]["step"]
        self.assertLess(damage, stat)
        self.assertEqual(result["steps"][damage]["opcode"], 0x0C)
        self.assertEqual(result["steps"][stat]["opcode"], 0x15)
        self.assertEqual(run_damage_script(self.data, 552), run_damage_script(self.original, 552))

    def test_probability_byte_controls_secondary_and_is_not_original_50(self):
        self.assertEqual(self.original[STATS + 552 * 12 + 5], 50)
        self.assertEqual(self.data[self.stats + self.move * 12 + 5], 100)
        results = []
        for chance in (1, 25, 50, 100):
            variant = bytearray(self.data)
            variant[self.stats + self.move * 12 + 5] = chance
            result = run_damage_script(variant, self.move)
            results.append(result["stages_user"][4])
            self.assertEqual(result["hp"], [200, 164])
        self.assertEqual(results, [6, 6, 7, 7])

    def test_original_50_and_new_100_diverge_at_high_native_random_draws(self):
        original_cpu = unicorn.Uc
        for draw in (0, 49, 50, 75, 99):
            def seeded_cpu(*args):
                cpu = original_cpu(*args)
                write = cpu.mem_write

                def set_draw(address, data):
                    if 0x0203F03E <= address < 0x0203F0BE and data == b"\xff\xff":
                        data = draw.to_bytes(2, "little")
                    write(address, data)

                cpu.mem_write = set_draw
                return cpu

            with self.subTest(draw=draw), patch.object(unicorn, "Uc", seeded_cpu):
                stages = []
                for chance in (50, 100):
                    variant = bytearray(self.data)
                    variant[self.stats + self.move * 12 + 5] = chance
                    stages.append(run_damage_script(variant, self.move)["stages_user"][4])
                self.assertEqual(stages, [7 if draw < 50 else 6, 7])

    def test_native_effect_interactions(self):
        for ability, stage, hp in ((0, 7, 164), (86, 8, 164), (126, 5, 164), (125, 6, 154)):
            result = run_damage_script(self.data, self.move, ability=ability)
            self.assertEqual(result["stages_user"][4], stage)
            self.assertEqual(result["hp"][1], hp)
            self.assertEqual(result["sheer_force"], ability == 125)
        capped = run_damage_script(self.data, self.move, user_stages=[6, 6, 6, 6, 12, 6, 6, 6])
        self.assertEqual(capped["stages_user"][4], 12)
        for option in ("protected", "missed"):
            result = run_damage_script(self.data, self.move, **{option: True})
            self.assertEqual(result["hp"], [200, 200])
            self.assertEqual(result["stages_user"][4], 6)
        self.assertEqual(run_damage_script(self.data, self.move, ability=181)["hp"], [200, 164])

    def test_soundproof_blocks_old_and_new_sound_moves(self):
        self.assertEqual(run_damage_script(self.data, 304, defender_ability=43)["hp"], [200, 200])
        self.assertEqual(run_damage_script(self.data, self.move, defender_ability=43)["hp"], [200, 200])


if __name__ == "__main__":
    unittest.main()
