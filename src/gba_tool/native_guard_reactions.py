"""Silk Trap and Burning Bulwark share Baneful Bunker's native shield path."""
import struct

from .adapters import encode_text
from .gimmighoul_evolution import _assemble
from .native_partial_protect import MOVES, row_for
from .move_addition import ANIMATIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

HEAP_SIZE, SUCCESS, REACTION = 0x1D49200, 0x1D538A4, 0x1D588C4
TYPE_OFFSET = 0x118
TEMPLATE = 624
DESCRIPTIONS = ('保护自己，接触攻击者速度降低。', '保护自己，接触攻击者灼伤。')


def success_code():
    # The four new bytes belong to the same zeroed native battle allocation.
    # Every successful Bunker-family shield overwrites its own type, including Bunker itself.
    return _assemble([
        ('ldr', 3, 0x02024218), ('h', 0x6819, 0x7822),
        ('ldr', 3, TYPE_OFFSET), ('h', 0x185B, 0x189B, 0x2000),
        ('ldr', 2, 0x020241EA), ('h', 0x8812), ('ldr', 1, 939),
        ('h', 0x428A), ('b', 1, 'burn'), ('h', 0x2001),
        ('label', 'burn'), ('ldr', 1, 995), ('h', 0x428A),
        ('b', 1, 'save'), ('h', 0x2002), ('label', 'save'), ('h', 0x7018),
        ('ldr', 3, 0x02024218), ('h', 0x6819, 0x2330, 0x7822, 0x4353, 0x185B,
                                              0x78DA, 0x2102, 0x430A, 0x70DA),
        ('ldr', 0, 0x09D53921), ('h', 0x4700),
    ])


def reaction_code():
    return _assemble([
        # Native entry has the attacker index in r1, reaction structure in r0.
        ('ldr', 4, 0x0202420B), ('h', 0x7862),
        ('ldr', 3, 0x02024218), ('h', 0x681B),
        ('ldr', 5, TYPE_OFFSET), ('h', 0x18ED, 0x5CAA, 0x2A00),
        ('b', 0, 'old'),
        # Clear the native one-shot retaliation bit before either new reaction.
        ('h', 0x2330, 0x434B, 0x18C0, 0x7903, 0x2510, 0x43AB, 0x7103,
              0x2A01), ('b', 0, 'silk'),
        ('h', 0x7820, 0x2100), ('ldr', 3, 0x09D4BBD5), ('bl', 'call'),
        ('h', 0x2800), ('b', 1, 'failed'),
        # Reuse the native status/controller helpers and burn presentation script.
        ('h', 0x2500, 0x7827, 0x2358, 0x0039, 0x4359),
        ('ldr', 2, 0x02024084), ('h', 0x1851, 0x314C, 0x2610, 0x600E),
        ('ldr', 6, 0x02024064), ('h', 0x7037, 0x9100, 0x2000, 0x2128,
                                             0x2200, 0x2304),
        ('ldr', 7, 0x08033901), ('bl', 'call7'),
        ('h', 0x7830), ('ldr', 3, 0x0803F801), ('bl', 'call'),
        ('ldr', 0, 0x082DB395), ('ldr', 3, 0x09D4B03D), ('bl', 'call'),
        ('ldr', 3, 0x09D58925), ('h', 0x4718),
        ('label', 'silk'), ('h', 0x2293), ('ldr', 3, 0x02024474),
        ('ldr', 0, 0x09D5889F), ('h', 0x4700),
        ('label', 'failed'), ('ldr', 3, 0x09D59C1D), ('h', 0x4718),
        ('label', 'old'), ('h', 0x2200, 0x7860),
        ('ldr', 3, 0x09D4B921), ('bl', 'call'),
        ('ldr', 3, 0x09D588CF), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
        ('label', 'call7'), ('h', 0x4738),
    ])


def hook(at, target):
    if at & 2:
        return struct.pack('<HHHI', 0x4B01, 0x4718, 0x46C0, GBA_BASE + target + 1)
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + target + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[HEAP_SIZE:HEAP_SIZE+4] != bytes.fromhex('8c204000')
            or rom.source[SUCCESS:SUCCESS+8] != bytes.fromhex('3e4b196830232278')
            or rom.source[REACTION:REACTION+8] != bytes.fromhex('414c00226078f3f7')):
        raise RomError('Guard reactions require the reviewed native allocation and shield paths')
    for at, size in ((HEAP_SIZE, 2), (SUCCESS, 8), (REACTION, 8)):
        rom.authorize(at, at+size, 'UE55 Gen 9 native shield reactions')


def approved_references(rom):
    """Expose incoming pointers only for the complete, exact installed feature."""
    try:
        if rom.sha256 != VERIFIED_SHA256:
            return {}
        refs = {}
        if rom.read(HEAP_SIZE,8) != bytes.fromhex('8e20400000f0d5fa'):
            from . import battle_party_tail
            if not battle_party_tail.approved_extension(rom):
                return {}
            refs.update(battle_party_tail.approved_references(rom))
        for at, program in ((SUCCESS,success_code()),(REACTION,reaction_code())):
            where = rom.pointer(at+4)-1
            if (rom.read(at,8) != hook(at,where)
                    or (where,where+len(program)) not in rom.allocations
                    or rom.read(where,len(program)) != program):
                return {}
            refs[at+4] = GBA_BASE+where+1
        stats, descriptions = rom.pointer(0x4E9F0), rom.pointer(0x1C3EFC)
        for (move,_,_,typ), description in zip(MOVES,DESCRIPTIONS):
            row = bytearray(row_for(typ));row[11] = 9
            cell = descriptions+(move-1)*4
            where, text = rom.pointer(cell), encode_text(description)
            if (rom.read(stats+move*12,12) != row
                    or rom.read(ANIMATIONS+move*4,4) != rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4]
                    or (where,where+len(text)) not in rom.allocations
                    or rom.read(where,len(text)) != text):
                return {}
            refs[cell] = GBA_BASE+where
        return refs
    except (RomError,ValueError,struct.error):
        return {}


def validate(project):
    rom = project.rom
    if (rom.read(HEAP_SIZE, 2) == rom.source[HEAP_SIZE:HEAP_SIZE+2]
            and rom.read(SUCCESS, 8) == rom.source[SUCCESS:SUCCESS+8]
            and rom.read(REACTION, 8) == rom.source[REACTION:REACTION+8]):
        return []
    try:
        authorize(rom)
        if not approved_references(rom):
            raise RomError('allocation extension, native hooks, move rows or descriptions differ')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Guard reactions: '+str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    for at, size in ((HEAP_SIZE, 2), (SUCCESS, 8), (REACTION, 8)):
        if rom.read(at, size) != rom.source[at:at+size]:
            raise RomError('Guard reaction hooks have already changed')
    stats = project.move_addition.offset('stats')
    for move, _, name, typ in MOVES:
        if (project.adapter.get_record('moves', move)['name'].strip() != name
                or rom.read(stats+move*12, 12) != row_for(typ)):
            raise RomError('Guard reactions require the installed Protect adaptations')
    with rom.transaction('Add native Silk Trap and Burning Bulwark contact reactions'):
        addresses = []
        for at, program in ((SUCCESS, success_code()), (REACTION, reaction_code())):
            where = rom.allocate(len(program), 4)
            addresses.append(where)
            rom.write(where, program)
            rom.write(at, hook(at, where))
        rom.write(HEAP_SIZE, bytes.fromhex('8e20'))
        for (move, _, _, typ), description in zip(MOVES, DESCRIPTIONS):
            row = bytearray(row_for(typ)); row[11] = 9
            rom.write(stats+move*12, row)
            rom.write(ANIMATIONS+move*4, rom.source[ANIMATIONS+TEMPLATE*4:ANIMATIONS+(TEMPLATE+1)*4])
            text = encode_text(description)
            where = rom.allocate(len(text))
            rom.write(where, text)
            rom.write_pointer(project.move_addition.offset('descriptions')+(move-1)*4, where)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'moves': [939, 995], 'code': addresses, 'heap_bytes': 4,
            'code_bytes': len(success_code())+len(reaction_code())}
