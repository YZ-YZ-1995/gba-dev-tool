"""Aura Guard reuses native contact checks and does not add Fluffy's Fire weakness."""
import unittest

from gba_tool import aura_guard
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import run_damage_script, unicorn


@unittest.skipUnless(verified_rom_path() and unicorn is not None, 'Verified ROM and Unicorn required')
class AuraGuardTests(unittest.TestCase):
    def test_native_damage_and_existing_abilities(self):
        source = verified_rom_path().read_bytes()
        patched = bytearray(source)
        target = 0x1F80000  # Test-only synthetic allocation.
        patched[target:target + len(aura_guard.code())] = aura_guard.code()
        patched[aura_guard.HOOK:aura_guard.HOOK + 8] = aura_guard.hook(target)
        def damage(data, move, ability):
            return 200 - run_damage_script(data, move, defender_ability=ability)['hp'][1]
        for move in (1, 7, 52, 53):
            for old in (0, 85, 87, 199, 218, 244, 246):
                self.assertEqual(damage(patched, move, old), damage(source, move, old), (move, old))
        self.assertLess(damage(patched, 1, 387), damage(source, 1, 0))
        self.assertLess(damage(patched, 7, 387), damage(source, 7, 0))
        self.assertEqual(damage(patched, 52, 387), damage(source, 52, 0))
        self.assertEqual(damage(patched, 53, 387), damage(source, 53, 0))
        self.assertEqual(damage(patched, 7, 218), damage(source, 7, 218))
        self.assertEqual(
            run_damage_script(patched, 1, ability=104, defender_ability=387)['hp'][1],
            run_damage_script(source, 1, ability=104, defender_ability=0)['hp'][1],
        )
