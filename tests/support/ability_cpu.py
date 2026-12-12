"""Initialize native ability fixtures and step their battle scripts."""
import struct

from native_battle_harness import unicorn
import test_native_gen9_moves as native_moves

if unicorn is not None:
    from unicorn import arm_const as ac


def ability_cpu(self, ability, *, battler=0, original=False, suppressed=False):
    runner = native_moves.NativeFlowerTrickTests()
    runner.source, runner.modified = self.source, self.patched
    cpu, write = runner.cpu(original)
    for at, pointer in ((0x0203F014, 0x02035000), (0x020244A0, 0x02036000),
                        (0x02031008, 0x02037000), (0x02031004, 0x02037800),
                        (0x0203100C, 0x02038000)):
        write(at, pointer)
    write(0x0203F000 + battler * 2, ability, '<H')
    write(0x02024076, 0x03020100)
    for i in range(4):
        write(0x02024084 + i * 88 + 0x28, 100, '<H')
        write(0x02024084 + i * 88 + 0x2C, 200, '<H')
        cpu.mem_write(0x02024084 + i * 88 + 0x18, b'\x06' * 8)
    if suppressed:
        write(0x02030002 + 48 * battler, 0x40, '<B')
    return runner, cpu, write


def run_script(self, cpu):
    reached = []
    def stop(uc, address, _size, _context):
        if address == 0x0803DE2A:
            reached.append(address)
            uc.emu_stop()
    hook = cpu.hook_add(unicorn.UC_HOOK_CODE, stop)
    try:
        for _ in range(1500):
            script = struct.unpack('<I', cpu.mem_read(0x02024214, 4))[0]
            if cpu.mem_read(script, 1)[0] == 0x3F:
                return
            cpu.mem_write(0x02024068, b'\0' * 4)
            reached.clear()
            cpu.reg_write(ac.UC_ARM_REG_SP, 0x03007D00)
            cpu.emu_start(0x0803DE19, 0, count=200000)
            self.assertEqual(reached, [0x0803DE2A])
        self.fail('Native ability script failed to finish')
    finally:
        cpu.hook_del(hook)
