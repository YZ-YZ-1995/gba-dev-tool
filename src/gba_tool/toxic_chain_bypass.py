"""Extend Toxic Chain's guard with the native substitute bypass check."""
import struct
from . import toxic_chain
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError

OFFSET = 0x30


def legacy_code():
    # Older installations conservatively block bypass when substitute HP reaches zero.
    words = [0xb507, 0x7870, 0x221c, 0x4342, 0, 0x189b, 0x7a9b, 0x2b00,
             0xd004, 0, 0, 0, 0x2800, 0xe000, 0x2001, 0xbc07, 0xbc08,
             0x4718, 0x4718, 0x46c0]
    words[10:12] = struct.unpack('<HH', _bl(20, 36))
    data = bytearray(struct.pack('<20H2I', *words, 0x020242bc, 0x09d6a2d5))
    for index, target in ((4, 40), (9, 44)):
        off = target - ((index * 2 + 4) & ~3)
        struct.pack_into('<H', data, index * 2, 0x4b00 | off // 4)
    return bytes(data)


def code():
    # The native bypass check rejects a broken substitute; temporarily restore its HP.
    words = [0xb537, 0x7870, 0x221c, 0x4342, 0, 0x18a4, 0x7aa5,
             0x2301, 0x72a3, 0, 0, 0, 0x72a5, 0x2800,
             0xbc37, 0xbc08, 0x4718, 0x4718, 0x46c0, 0x46c0]
    words[10:12] = struct.unpack('<HH', _bl(20, 34))
    data = bytearray(struct.pack('<20H2I', *words, 0x020242bc, 0x09d6a2d5))
    for index, target in ((4, 40), (9, 44)):
        off = target - ((index * 2 + 4) & ~3)
        struct.pack_into('<H', data, index * 2, (0x4c00 if index == 4 else 0x4b00) | off // 4)
    return bytes(data)


def payload(project):
    rom = project.rom
    near = _bl_target(GBA_BASE + toxic_chain.HOOKS[0], rom.read(toxic_chain.HOOKS[0], 4)) - GBA_BASE
    return struct.unpack('<I', rom.read(near + 4, 4))[0] - GBA_BASE - 1


def patched(original, target, ext):
    out = bytearray(original)
    out[OFFSET:OFFSET + 10] = (_bl(GBA_BASE + target + OFFSET, GBA_BASE + ext)
                              + struct.pack('<3H', 0xd10f, 0xe000, 0x46c0))
    out[0x54:0x5e] = struct.pack('<5H', 0xe7f2, 0x4b04, 0x4718, 0x46c0, 0x46c0)
    return bytes(out)


def valid_payload(rom, target, original):
    try:
        ext = _bl_target(GBA_BASE + target + OFFSET, rom.read(target + OFFSET, 4)) - GBA_BASE
        return (any((ext, ext + len(candidate)) in rom.allocations and rom.read(ext, len(candidate)) == candidate
                    for candidate in (code(), legacy_code()))
                and rom.read(target, len(original)) == patched(original, target, ext))
    except (RomError, struct.error):
        return False


def install(project):
    rom = project.rom
    if toxic_chain.validate(project):
        raise RomError('Toxic Chain must be valid before installing bypass support')
    target = payload(project)
    original = toxic_chain.program()
    if rom.read(target, len(original)) != original:
        raise RomError('Toxic Chain bypass support is already installed or incompatible')
    with rom.transaction('Use native substitute bypass checks for Toxic Chain'):
        ext = rom.allocate(len(code()), 4)
        modified = patched(original, target, ext)
        rom.write(ext, code())
        rom.write(target, modified)
        if not valid_payload(rom, target, original):
            raise RomError('Toxic Chain bypass verification failed')
    return {'extension': ext, 'bytes': len(code())}


def upgrade(project):
    rom = project.rom
    if toxic_chain.validate(project):
        raise RomError('Toxic Chain must be valid before upgrading bypass support')
    target = payload(project)
    ext = _bl_target(GBA_BASE + target + OFFSET, rom.read(target + OFFSET, 4)) - GBA_BASE
    original = toxic_chain.program()
    if ((ext, ext + len(legacy_code())) not in rom.allocations
            or rom.read(ext, len(legacy_code())) != legacy_code()
            or rom.read(target, len(original)) != patched(original, target, ext)):
        raise RomError('Expected the original Toxic Chain bypass extension')
    with rom.transaction('Correct Toxic Chain bypass after a substitute breaks'):
        rom.write(ext, code())
        if toxic_chain.validate(project):
            raise RomError('Toxic Chain bypass upgrade verification failed')
    return {'extension': ext, 'bytes': len(code())}
