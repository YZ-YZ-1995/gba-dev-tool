"""Native hit dispatcher and Charge-power regression for Electromorphosis."""
import struct
import unittest
from unittest.mock import patch
from gba_tool import electromorphosis as effect, toxic_chain_bypass
from gba_tool.rom_profiles import verified_rom_path
from native_battle_harness import unicorn
import test_native_gen9_moves

if unicorn is not None:
    from unicorn import arm_const as ac


@unittest.skipUnless(unicorn is not None and verified_rom_path() is not None, 'Native ROM and Unicorn required')
class ElectromorphosisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from support import research_lingering_aroma_cpu as native
        cls.native = native
        source = verified_rom_path().read_bytes()
        data = bytearray(source)
        near, far, bypass = 0x1f00700, 0x1001000, 0x1002000
        data[bypass:bypass+len(toxic_chain_bypass.code())] = toxic_chain_bypass.code()
        payload = effect.entry(0x08000000 + bypass)
        data[far:far+len(payload)] = payload
        data[near:near+12] = effect.veneer(0x08000000+far)
        data[effect.HOOK:effect.HOOK+4] = effect._bl(effect.HOOK, near)
        cls.source, cls.modified = source, bytes(data)

    def hit(self, ability, *, missed=False, suppressed=False, original=False, damage=1, substitute=False, move=1):
        factory, states = self.native.Uc, []
        def cpu(*args):
            result = factory(*args)
            def state(uc, address, _size, _context):
                if address == 0x09d45f5c:
                    uc.mem_write(0x02024394, struct.pack('<I', damage))
                    uc.mem_write(0x020241ea, struct.pack('<H', move))
                    uc.mem_write(0x0202412c, struct.pack('<I', 0x01000000 if substitute else 0))
                    uc.mem_write(0x020242e2, b'\x01')
                elif address == 0x03007ff0:
                    states.append((struct.unpack('<I', uc.mem_read(0x020242b0,4))[0],
                                   uc.mem_read(0x020242ea,1)[0]))
            result.hook_add(unicorn.UC_HOOK_CODE, state)
            return result
        with patch.object(self.native, 'Uc', cpu), patch.object(self.native, 'CHANGED', self.modified):
            result = self.native.run(ability, move, full=True, missed=missed,
                                     suppressed=suppressed, patched=not original)
        return result, states[0]

    def test_hit_charge_and_immunity(self):
        self.assertEqual(self.hit(effect.ABILITY)[1], (0x200, 0x22))
        self.assertEqual(self.hit(effect.ABILITY, missed=True)[1], (0, 0))
        self.assertEqual(self.hit(effect.ABILITY, suppressed=True)[1], (0, 0))
        self.assertEqual(self.hit(0)[1], (0, 0))
        self.assertEqual(self.hit(effect.ABILITY, damage=0)[1], (0, 0))
        self.assertEqual(self.hit(effect.ABILITY, substitute=True)[1], (0, 0))
        self.assertEqual(self.hit(effect.ABILITY, substitute=True, move=304)[1], (0x200, 0x22))

    def test_original_hit_abilities_remain_identical(self):
        for ability in (0, 9, 24, 81, 154, 192, 201, 238, 241, 243, 246, 255):
            self.assertEqual(self.hit(ability), self.hit(ability, original=True), ability)

    def test_existing_charge_power_applies_only_to_electric(self):
        runner = test_native_gen9_moves.NativeFlowerTrickTests()
        runner.source, runner.modified = self.source, self.modified
        for flag, typ, expected in ((0, 13, 70), (0x200, 13, 140), (0x200, 10, 70)):
            cpu, write = runner.cpu()
            write(0x020242ac, flag)
            write(0x03007d00, 70)
            for reg, val in ((ac.UC_ARM_REG_R0, 85), (ac.UC_ARM_REG_R1, typ),
                             (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_R3, 1)):
                cpu.reg_write(reg, val)
            runner.execute(cpu, 0x1d5f09c)
            self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_R0), expected)


    def test_native_damage_script_observes_charged_state(self):
        import native_battle_harness as harness
        factory = harness.unicorn.Uc
        def damage(move, charged):
            def cpu(*args):
                result = factory(*args)
                def setup(uc, address, _size, _context):
                    if address == 0x0804e9c2:
                        uc.mem_write(0x020242ac, struct.pack('<I', 0x200 if charged else 0))
                        uc.mem_write(0x020242ce, bytes([0x22 if charged else 0]))
                result.hook_add(unicorn.UC_HOOK_CODE, setup)
                return result
            with patch.object(harness.unicorn, 'Uc', cpu):
                outcome = harness.run_damage_script(self.modified, move, stop_after_secondary=False, follow_move_end=True)
            return 200 - outcome['hp'][1]
        self.assertEqual(damage(85, True), 2 * damage(85, False))
        self.assertEqual(damage(1, True), damage(1, False))


if __name__ == '__main__': unittest.main()
