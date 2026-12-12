"""Apply Terapagos's Tera Shell through the stock effectiveness multiplier."""

import struct

from . import ability_shield, covert_cloak, native_supreme_overlord
from .adapters import decode_text, encode_text
from .battle_party_tail import BATTLE_POINTER
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


ABILITY, SPECIES = 378, 1318
TYPE_SITE, RESET_SITE = 0x1D4B6FC, 0x1D5D4B4
TYPE_BEFORE, RESET_BEFORE = bytes.fromhex('029b040001000a2b'), bytes.fromhex('6b490a706b494a71')
SITES = ((TYPE_SITE, TYPE_BEFORE), (RESET_SITE, RESET_BEFORE))
MONS, MOVE_STATS, COUNTER = 0x02024084, 0x0804E9F0, 0x02024212
ABILITY_PREDICATE = 0x09D61905
LATCH_MASK = 0x8888
DESCRIPTION = '满体力时，能造成伤害的招式对其效果不佳，属性免疫仍有效。'


def _mon():
    return [('h', 0x2058, 0x4368), ('ldr', 1, MONS), ('h', 0x1840)]


def effectiveness():
    # r0 is native effectiveness, r5 defender, r6 move, SP+12 attacker,
    # SP+16 live calculation. Immunity goes directly to the stock flag writer.
    return _assemble([
        ('h', 0x0004, 0x2800), ('b', 0, 'native'), ('h', 0x2D03), ('b', 8, 'native'),
        *_mon(), ('h', 0x8801), ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'native'),
        ('h', 0x8D01, 0x2900), ('b', 0, 'native'),
        ('ldr', 1, MOVE_STATS), ('h', 0x6809, 0x200C, 0x4370, 0x1840, 0x7A80, 0x2802),
        ('b', 0, 'native'), ('h', 0x0028, 0x9903, 0x4288), ('b', 0, 'native'),
        ('ldr', 2, ABILITY), *_call(ABILITY_PREDICATE), ('h', 0x2800), ('b', 0, 'native'),
        *_mon(), ('h', 0x8D01, 0x8D80, 0x2200, 0x4281), ('b', 1, 'multihit'),
        ('h', 0x2420, 0x2201),
        ('label', 'multihit'), ('h', 0x9B04, 0x2B00), ('b', 0, 'native'),
        ('ldr', 3, COUNTER), ('h', 0x781B, 0x2B00), ('b', 0, 'native'),
        ('ldr', 1, BATTLE_POINTER), ('h', 0x6809, 0x2900), ('b', 0, 'native'),
        ('ldr', 3, native_supreme_overlord.CACHE), ('h', 0x18C9, 0x00A8, 0x2308, 0x4083, 0x8808, 0x2A00),
        ('b', 0, 'latched'), ('h', 0x4318, 0x8008), ('b', 14, 'native'),
        ('label', 'latched'), ('h', 0x4218), ('b', 0, 'native'), ('h', 0x2420),
        ('label', 'native'), ('h', 0x0020, 0x9B02, 0x0001), ('ldr', 2, GBA_BASE + TYPE_SITE + 9),
        ('h', 0x2B0A, 0x4710), ('label', 'call'), ('h', 0x4718),
    ])


def reset():
    # Each selected move resets the native hit counter. Clear only the high
    # bit of each Supreme Overlord nibble, beyond its recorded count 0..5.
    return _assemble([
        ('ldr', 1, BATTLE_POINTER), ('h', 0x6809, 0x2900), ('b', 0, 'stock'),
        ('ldr', 0, native_supreme_overlord.CACHE), ('h', 0x1809, 0x8808, 0xB404),
        ('ldr', 2, LATCH_MASK), ('h', 0x4390, 0x8008, 0xBC04),
        ('label', 'stock'), ('ldr', 1, COUNTER), ('h', 0x700A), ('ldr', 1, 0x02024332),
        ('h', 0x714A), ('ldr', 0, GBA_BASE + RESET_SITE + 9), ('h', 0x4700),
    ])


def hook(at):
    return struct.pack('<HHI', 0x4900, 0x4708, GBA_BASE + at + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[at:at + 8] != old for at, old in SITES):
        raise RomError('Tera Shell requires the verified native type and action routines')
    for at, _ in SITES:
        if not rom._writable(at, at + 8):
            rom.authorize(at, at + 8, 'Tera Shell type effectiveness and move reset')


def _dependencies(rom):
    for start, end in ((0x1D4B6A4, TYPE_SITE), (TYPE_SITE + 8, 0x1D4B7CC),
                       (0x1D4B7D0, 0x1D4B7E4), (0x1D5D4A0, RESET_SITE),
                       (RESET_SITE + 8, 0x1D5D4C8), (0x1D5D660, 0x1D5D670),
                       (0x1D6190C, 0x1D61938)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Tera Shell native dependency differs at {start:#x}')
    if rom.pointer(0x1D4B7CC) != rom.pointer(0x1CC) or rom.pointer(MOVE_STATS - GBA_BASE) != rom.pointer(0x1CC):
        raise RomError('Tera Shell native move category table differs')
    if not covert_cloak.recognized(rom, covert_cloak.ITEM) or not ability_shield.approved_native_dependency(rom):
        raise RomError('Tera Shell requires the complete effective ability check')
    native_supreme_overlord._owner(rom)


def _description_cell(rom):
    if decode_text(rom.read(rom.pointer(0x1C0) + ABILITY * 13, 13)) != '太晶甲壳':
        raise RomError('Tera Shell full-width ability identity differs')
    return rom.pointer(0x1C4) + ABILITY * 4


def _owned(rom):
    from .ability_summary_text import matches_text
    _dependencies(rom)
    at = rom.pointer(TYPE_SITE + 4) - 1
    main, clear = effectiveness(), reset()
    text = encode_text(DESCRIPTION)
    description_at = rom.pointer(_description_cell(rom))
    if (at < 0 or at % 4 or rom.read(TYPE_SITE, 8) != hook(at)
            or rom.read(RESET_SITE, 8) != hook(at + len(main))
            or (at, at + len(main) + len(clear)) not in rom.allocations
            or rom.read(at, len(main) + len(clear)) != main + clear
            or (description_at, description_at + len(text)) not in rom.allocations
            or not matches_text(rom, description_at, text)):
        raise RomError('Tera Shell hooks, runtime or description differ')
    return at


def validate(project):
    try:
        rom = project.rom
        if any(rom.read(at, 8) != old for at, old in SITES):
            _owned(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Tera Shell: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if any(rom.read(at, 8) != old for at, old in SITES):
        raise RomError('Tera Shell requires both untouched native hook sites')
    cell = _description_cell(rom)
    if not rom._writable(cell, cell + 4):
        raise RomError('Tera Shell requires the registered ability description table')
    main, clear, text = effectiveness(), reset(), encode_text(DESCRIPTION)
    with rom.transaction('Apply Terapagos Tera Shell in the native type calculation'):
        at = _allocate_best(rom, len(main) + len(clear), 0, len(rom.data))
        description = _allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(at, main + clear)
        rom.write(description, text)
        rom.write_pointer(cell, description)
        rom.write(TYPE_SITE, hook(at))
        rom.write(RESET_SITE, hook(at + len(main)))
        _owned(rom)
    return {'ability': ABILITY, 'type_hook': TYPE_SITE, 'reset_hook': RESET_SITE,
            'runtime': at, 'runtime_bytes': len(main) + len(clear), 'description': description}
