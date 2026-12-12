"""Read-only native contact-ability feasibility experiment."""
import struct

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn import arm_const as ac
from gba_tool.rocky_payload import _bl
from gba_tool.lingering_aroma import BLOCKED
from gba_tool.rom_profiles import verified_rom_path

SOURCE = verified_rom_path().read_bytes()
HOOK, SCRATCH = 0x1D46900, 0x1F00000
FILTER_HOOK, FILTER = 0x1D46C76, 0x1F00100
THUNK = struct.pack('<18H4I', 0xB401, 0x4808, 0x4284, 0xD103,
                    0x4807, 0x4686, 0xBC01, 0x4770, 0x2CA0, 0xD103,
                    0x4805, 0x4686, 0xBC01, 0x4770,
                    0x4804, 0x4686, 0xBC01, 0x4770,
                    343, 0x09D46C63, 0x09D46905, 0x09D46907)
CHANGED = bytearray(SOURCE)
CHANGED[HOOK:HOOK + 4] = _bl(HOOK, SCRATCH)
CHANGED[SCRATCH:SCRATCH + len(THUNK)] = THUNK
FILTER_CODE = (struct.pack('<7H', 0xB500, 0x4A05, 0x4290, 0xD005, 0x4294, 0xD100, 0x4903)
               + _bl(FILTER + 14, 0x1D66E84)
               + struct.pack('<3HII', 0xBD00, 0x2001, 0xBD00, 343, 0x08000000 + FILTER + 32)
               + struct.pack('<17H', *BLOCKED, 0xFFFF))
CHANGED[FILTER_HOOK:FILTER_HOOK + 4] = _bl(FILTER_HOOK, FILTER)
CHANGED[FILTER:FILTER + len(FILTER_CODE)] = FILTER_CODE


def run(ability, move, attacker=0, *, patched=True, missed=False, suppressed=False, full=False):
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x08000000, 0x2000000)
    cpu.mem_write(0x08000000, bytes(CHANGED if patched else SOURCE))
    cpu.mem_map(0x02000000, 0x40000)
    cpu.mem_map(0x03000000, 0x8000)
    def w(at, value, fmt='<I'):
        cpu.mem_write(at, struct.pack(fmt, value))
    for at, value in ((0x02024218, 0x02030000), (0x020244a8, 0x02031000),
                      (0x02031008, 0x02037000), (0x02031018, 0x02032000),
                      (0x02024394, 1), (0x0203f014, 0x02033000),
                      (0x0202449c, 0x02034000), (0x020244a0, 0x02036000)):
        w(at, value)
    for at, value in ((0x0203f008, 0 if suppressed else ability),
                      (0x0203f000, attacker), (0x0203f002, ability),
                      (0x020240ac, 100), (0x02024104, 100)):
        w(at, value, '<H')
    for at, value in ((0x0202406c, 2), (0x0202420b, 0), (0x0202420c, 1),
                      (0x0202427c, int(missed))):
        w(at, value, '<B')
    if suppressed and full:
        w(0x02030032, 0x40, '<B')
    stack = 0x03007d00
    w(stack + 16, move)
    w(stack + 28, 4)
    for index, value in enumerate([0, 0, 0, 0, 0x03007ff1]):
        w(stack + 44 + index * 4, value)
    cpu.reg_write(ac.UC_ARM_REG_SP, stack)
    cpu.reg_write(ac.UC_ARM_REG_R7, 1)
    cpu.hook_add(UC_HOOK_CODE, lambda c, address, size, ctx: c.emu_stop() if address == 0x03007ff0 else None)
    if full:
        w(stack, move)
        for reg, value in ((ac.UC_ARM_REG_R0, 4), (ac.UC_ARM_REG_R1, 1),
                           (ac.UC_ARM_REG_R2, 0), (ac.UC_ARM_REG_R3, 0),
                           (ac.UC_ARM_REG_LR, 0x03007ff1)):
            cpu.reg_write(reg, value)
    try:
        cpu.emu_start(0x09d45f5d if full else 0x09d46899, 0, count=200000)
    except Exception as error:
        raise RuntimeError(f'fixture PC {cpu.reg_read(ac.UC_ARM_REG_PC):08x}: {error}') from error
    assert cpu.reg_read(ac.UC_ARM_REG_PC) == 0x03007ff0
    return (cpu.reg_read(ac.UC_ARM_REG_R0),
            struct.unpack('<HH', cpu.mem_read(0x0203f000, 4)),
            struct.unpack('<I', cpu.mem_read(0x02024214, 4))[0],
            struct.unpack('<H', cpu.mem_read(0x0203f00c, 2))[0])


if __name__ == '__main__':
    for ability in (0, 152, 343):
        for move in (1, 58):
            print(ability, move, run(ability, move))
    for target in BLOCKED + (343,):
        assert run(343, 1, attacker=target, full=True)[1][0] == target, target
    for target in (0, 54):
        assert run(343, 1, attacker=target, full=True)[1][0] == 343, target
    assert run(152, 1, attacker=343, full=True)[1][0] == 343
    assert run(343, 1, suppressed=True, full=True)[1][0] == 0
