"""Targeted native tests for Malignant Chain's poison and Sheer Force interactions."""

import struct
import tempfile
import unittest
from unittest.mock import patch

from gba_tool import gen9, native_gen9_moves as native, native_malignant_chain as chain
from gba_tool.project import Project
from gba_tool.rom_profiles import verified_rom_path
import native_battle_harness as battle


@unittest.skipUnless(battle.unicorn is not None and verified_rom_path() is not None,
                     "Verified local source ROM and Unicorn required")
class MalignantChainTests(unittest.TestCase):
    def test_new_id_toxic_type_immunities_and_sheer_force(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Project.create(verified_rom_path(), directory)
            project.approve_free(0x1F80000, 0x2000000, "TEST-ONLY fixture, not production free space")
            with patch.object(native, "specification", return_value=None):
                entry = gen9.apply(project, {"moves": [chain.KEY]})["entries"][0]
            self.assertEqual(entry["effect_status"], "numeric_only")
            with self.subTest("native mapping"):
                native.upgrade_numeric(project, entry["target_id"], chain.KEY, entry["name"])
                self.assertTrue(native.verify(project, entry["target_id"], chain.KEY)["ok"])
                move = entry["target_id"]
                original = battle.unicorn.Uc

                def execute(target_type, ability=0):
                    holders = []
                    def cpu(*args):
                        instance = original(*args)
                        holders.append(instance)
                        def state(uc, address, size, unused):
                            if address == 0x0803DE18:
                                uc.mem_write(0x020240FD, bytes([target_type, target_type]))
                        instance.hook_add(battle.unicorn.UC_HOOK_CODE, state)
                        return instance
                    with patch.object(battle.unicorn, "Uc", cpu):
                        result = battle.run_damage_script(project.rom.data, move, ability=ability)
                    result["status"] = struct.unpack("<I", holders[0].mem_read(0x02024128, 4))[0]
                    return result

                normal = execute(0)
                self.assertLess(normal["hp"][1], 200)
                self.assertTrue(normal["status"] & 0x80)
                self.assertEqual(execute(3)["status"] & 0x80, 0)
                self.assertEqual(execute(8)["status"] & 0x80, 0)
                forced = execute(0, ability=125)
                self.assertTrue(forced["sheer_force"])
                self.assertLess(forced["hp"][1], normal["hp"][1])
                self.assertEqual(forced["status"] & 0x80, 0)


if __name__ == "__main__":
    unittest.main()
