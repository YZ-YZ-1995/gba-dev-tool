"""Create wild Paldean Wooper through the shared native land generator."""

import struct

from . import native_cave_encounters as cave, native_gourgeist_sizes as sizes
from . import native_squawkabilly_plumage as shared
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, hook


SITE = cave.WOOPER_SLOT
SAVE_BLOCK_ONE = 0x03005D8C
WILD_MAGIC = b'PWOPWLD1'
WILD_DIRECTORY = struct.Struct('<8s5I')


def _stamp(rom):
    from . import native_paldean_wooper

    target = native_paldean_wooper.routes(rom).get('stamp')
    if not target:
        raise RomError('Paldean Wooper habitat requires the verified saved form')
    return target


def _wild(stamp):
    # Map identity and species restrict stamping to newly generated wild Wooper here.
    group, area = SITE.area
    return _assemble([
        ('h', 0x8C01, 0x2900 | SITE.species), ('b', 1, 'done'),
        ('ldr', 1, SAVE_BLOCK_ONE), ('h', 0x6809, 0x2900), ('b', 0, 'done'),
        ('h', 0x8889), ('ldr', 2, group | area << 8), ('h', 0x4291), ('b', 1, 'done'),
        ('ldr', 3, stamp | 1), ('h', 0x4718), ('label', 'done'), ('h', 0x4770),
    ])


def recognize_wild(rom, address):
    code = _wild(_stamp(rom))
    start = address - GBA_BASE
    if (start < 0 or start % 4 or (start, start + len(code)) not in rom.allocations
            or rom.read(start, len(code)) != code
            or rom.read(SITE.field - 2, 4) != struct.pack('<BBH', 8, 23, SITE.species)
            or rom.read(SITE.table + 4, 4) != struct.pack('<BBH', 8, 23, SITE.stock)):
        raise RomError('Paldean Wooper native wild program or its original retained slot differs')
    return address


def install(project):
    rom = project.rom
    stamp = _stamp(rom)
    tauros, _ = shared._tauros(rom)
    previous, forms = shared._wild_owner(rom, tauros)
    end = dict(rom.allocations)[previous]
    if ('wooper' in forms or 'gourgeist' not in forms
            or rom.read(end - sizes.WILD_DIRECTORY.size, len(sizes.FAMILY_WILD_MAGIC)) != sizes.FAMILY_WILD_MAGIC):
        raise RomError('Paldean Wooper requires the native wild dispatch with existing size forms')
    code = _wild(stamp)
    with rom.transaction('Create wild Paldean Wooper in Granite Cave B2F'):
        encounter, = cave._install(project, (SITE,), 'Use a duplicate native Granite Cave slot')
        rom.release(previous, end)
        wild_at = _allocate_best(rom, len(code), 0, len(rom.data))
        wild = GBA_BASE + wild_at
        rom.write(wild_at, code)
        roaming, gourgeist = forms['roaming'], forms['gourgeist']
        program = shared._stamp(tauros, forms['wild'], forms['tea'], roaming['wild'], gourgeist['wild'], wild)
        program += WILD_DIRECTORY.pack(WILD_MAGIC, forms['tag'], forms['tea'], roaming['tag'], gourgeist['tag'], wild)
        dispatch = _allocate_best(rom, len(program), 0, len(rom.data))
        rom.write(dispatch, program)
        rom.write(shared.WILD_RETURN, hook(dispatch))
        if shared._wild_owner(rom, tauros)[1].get('wooper') != wild:
            raise RomError('Paldean Wooper wild path did not install')
    return {**encounter, 'wild_route': wild, 'net_runtime_bytes': len(program) + len(code) - (end - previous)}
