"""Real native end-turn dispatch with healthy, poisoned, and burned battlers."""
import os
from pathlib import Path
import struct
import unittest

from gba_tool import native_salt_cure as salt
from gba_tool.rom_profiles import discover_latest_delivery
import test_native_gen9_moves as native
import native_battle_harness as battle

if battle.unicorn:
    from unicorn import UC_HOOK_CODE
    from unicorn import arm_const as ac

supplied_rom = os.environ.get('UE56_SALT_REPAIR_ROM')
ROM = Path(supplied_rom) if supplied_rom else discover_latest_delivery()


@unittest.skipUnless(battle.unicorn and ROM is not None and ROM.is_file(), 'ROM and Unicorn required')
class SaltDispatchRepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = ROM.read_bytes()
        data = bytearray(cls.original)
        previous = bytes(data[salt.DISPATCH:salt.DISPATCH+6])
        if previous == bytes.fromhex('014b1847c046'):
            data[salt.DISPATCH:salt.DISPATCH+6] = bytes.fromhex('01480047c046')
        elif previous != bytes.fromhex('01480047c046'):
            raise AssertionError('Unrecognized Salt Cure dispatch hook')
        cls.fixed = bytes(data)

    def execute(self, battler, status):
        q = native.NativeFlowerTrickTests()
        q.source = q.modified = self.fixed
        cpu, write = q.cpu()
        for at,value in ((0x020244A0,0x02036000),(0x0203F014,0x02035000),
                         (0x02031004,0x02038000),(0x02031008,0x02037000),
                         (0x0203100C,0x02037800)):
            write(at,value)
        write(0x0202406C,4,'<B')
        cpu.mem_write(0x02024076,bytes((0,1,2,3)))
        cpu.mem_write(0x0202407E,bytes((0,1,2,3)))
        for n in range(4):
            base=0x02024084+88*n
            for off,value in ((0,25),(0x28,200),(0x2C,200)):
                write(base+off,value,'<H')
            cpu.mem_write(base+0x18,b'\x06'*8)
        write(0x02024084+88*battler+0x4c,status)
        write(0x02034000,8,'<B')
        write(0x02034001,battler,'<B')
        seen = []
        def trace(machine,address,size,context):
            if address == 0x09D4C19A:
                seen.append(machine.reg_read(ac.UC_ARM_REG_R3))
            if address == 0x09D4C4A8:
                machine.emu_stop()
        cpu.hook_add(UC_HOOK_CODE,trace)
        cpu.reg_write(ac.UC_ARM_REG_SP,0x03007D00)
        cpu.reg_write(ac.UC_ARM_REG_LR,0x03007FF1)
        cpu.emu_start(0x09D4C131,0x03007FF0,count=100000)
        self.assertTrue(seen)
        self.assertEqual(set(seen),{88})
        script=struct.unpack('<I',cpu.mem_read(0x02024214,4))[0]
        damage=struct.unpack('<I',cpu.mem_read(0x020241F0,4))[0]
        if script:
            for _ in range(250):
                cursor=struct.unpack('<I',cpu.mem_read(0x02024214,4))[0]
                if cpu.mem_read(cursor,1)[0] in (0x3D,0x3E,0x3F):
                    break
                write(0x02024068,0)
                cpu.reg_write(ac.UC_ARM_REG_SP,0x03007D00)
                cpu.emu_start(0x0803DE19,0x0803DE2A,count=100000)
                self.assertEqual(cpu.reg_read(ac.UC_ARM_REG_PC),0x0803DE2A)
            else:
                self.fail('Native residual script exceeded its command budget')
        hp=struct.unpack('<H',cpu.mem_read(0x02024084+88*battler+0x28,2))[0]
        return script,damage,hp

    def test_healthy_and_legitimate_status_all_battlers(self):
        for battler in range(4):
            for status,expected_script,expected_damage,hp in ((0,0,0,200),(8,0x082DB23D,25,175),
                                                             (16,0x082DB25F,12,188)):
                with self.subTest(battler=battler,status=status):
                    self.assertEqual(self.execute(battler,status),(expected_script,expected_damage,hp))


if __name__ == '__main__':
    unittest.main()
