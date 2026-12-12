"""Select saved Paldean Wooper and Tauros types in the native Pokémon summary."""

import struct

from . import native_paldean_wooper as wooper
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, hook


ENTRY = 0x1C43CC
BEFORE = bytes.fromhex('0f4c2988c800401a')
RENDERER = (0x1C43A0, 0x1C441E)
STATS_LITERAL = 0x1C440C
STATS_TABLE = 0x1BC
STAT_ROW_BYTES = 28
JOHTO_TYPES = b'\x0b\x04'
PALDEA_TYPES = b'\x03\x04'
TAUROS_MAGIC = b'TRSSUM1\0'


def _program(tag, target):
    def code(paldean_base):
        return _assemble([
            # r5 is the summary context + 0x70. Its saved record starts at +0x0C.
            ('h', 0x0028, 0x3864), *_call(tag), ('h', 0x2800),
            ('b', 0, 'ordinary'), ('ldr', 4, paldean_base), ('b', 14, 'resume'),
            ('label', 'ordinary'), ('ldr', 4, GBA_BASE + STATS_LITERAL), ('h', 0x6824),
            # Replay the overwritten row offset calculation before the native type reads.
            ('label', 'resume'), ('h', 0x8829, 0x00C8, 0x1A40),
            ('ldr', 3, GBA_BASE + ENTRY + len(BEFORE) + 1), ('h', 0x4718),
            ('label', 'call'), ('h', 0x4718),
        ])

    # Both native reads add 28 * species, then access type bytes 6 and 7.
    row = target + len(code(0))
    return code(row - STAT_ROW_BYTES * wooper.SPECIES) + bytes(6) + PALDEA_TYPES


def _tauros_program(at, wooper_at, tag):
    from . import native_tauros_form as tauros

    def code(tauros_base):
        return _assemble([
            ('h', 0x0028, 0x3864), *_call(tag), ('h', 0x2800), ('b', 0, 'ordinary'),
            ('h', 0x0040), ('ldr', 4, tauros_base), ('h', 0x1824, 0x8829, 0x00C8, 0x1A40),
            ('ldr', 3, GBA_BASE + ENTRY + len(BEFORE) + 1), ('h', 0x4718),
            ('label', 'ordinary'), ('ldr', 3, GBA_BASE + wooper_at + 1), ('h', 0x4718),
            ('label', 'call'), ('h', 0x4718),
        ])

    types = bytes(kind for breed in tauros.TYPES[1:] for kind in (1, breed))
    row = GBA_BASE + at + len(code(0))
    # Breed numbers start at one, and the stock reader indexes type fields at 6 and 7.
    return code(row - STAT_ROW_BYTES * tauros.SPECIES - 8) + types + TAUROS_MAGIC + struct.pack('<I', wooper_at)


def _source(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[ENTRY:ENTRY + len(BEFORE)] != BEFORE
            or rom.source[STATS_LITERAL:STATS_LITERAL + 4] != rom.source[STATS_TABLE:STATS_TABLE + 4]):
        raise RomError('Paldean Wooper summary requires the verified native type renderer')


def _renderer(rom):
    _source(rom)
    unchanged = ((RENDERER[0], ENTRY), (ENTRY + len(BEFORE), STATS_LITERAL),
                 (STATS_LITERAL + 4, RENDERER[1]))
    stats = rom.pointer(STATS_LITERAL)
    if (stats != rom.pointer(STATS_TABLE)
            or any(rom.read(start, end - start) != rom.source[start:end] for start, end in unchanged)):
        raise RomError('Paldean Wooper summary native renderer differs')
    return GBA_BASE + stats


def _tag(rom, stats):
    tag = wooper.routes(rom).get('tag')
    stock_row = stats - GBA_BASE + STAT_ROW_BYTES * wooper.SPECIES
    if tag is None or rom.read(stock_row + 6, 2) != JOHTO_TYPES:
        raise RomError('Paldean Wooper summary requires the saved form and the ordinary Wooper row')
    return tag


def authorize(rom):
    _source(rom)
    if not rom._writable(ENTRY, ENTRY + len(BEFORE)):
        rom.authorize(ENTRY, ENTRY + len(BEFORE), 'Select saved Paldean Wooper summary types')


def _owner(rom):
    from . import native_tauros_form as tauros
    from .native_ogerpon_summary_profile import previous_type_hook

    stats = _renderer(rom)
    native = previous_type_hook(rom)
    at = struct.unpack_from('<I', native, 4)[0] - GBA_BASE - 1
    if not 0 < at < len(rom.data):
        raise RomError('Paldean Wooper summary hook pointer differs')
    wrapper_size = len(_tauros_program(0, 0, 0))
    marker = at + wrapper_size - len(TAUROS_MAGIC) - 4
    if (at, at + wrapper_size) in rom.allocations and rom.read(marker, len(TAUROS_MAGIC)) == TAUROS_MAGIC:
        original, = struct.unpack('<I', rom.read(marker + len(TAUROS_MAGIC), 4))
        tauros_tag = tauros.routes(rom).get('tag')
        if (tauros_tag is None or not 0 < original < len(rom.source) or original % 4 or original == at
                or native != hook(at) or rom.read(at, wrapper_size) != _tauros_program(at, original, tauros_tag)):
            raise RomError('Paldean Tauros summary type hook ownership differs')
        at, native = original, hook(original)
    program = _program(_tag(rom, stats), GBA_BASE + at)
    if ((at, at + len(program)) not in rom.allocations
            or native != hook(at)
            or rom.read(at, len(program)) != program):
        raise RomError('Paldean Wooper summary type hook ownership differs')


def validate(project):
    rom = project.rom
    try:
        if rom.read(ENTRY, len(BEFORE)) != BEFORE:
            _owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    stats = _renderer(rom)
    if rom.read(ENTRY, len(BEFORE)) != BEFORE:
        raise RomError('Paldean Wooper summary requires the untouched type entry')
    tag = _tag(rom, stats)
    authorize(rom)
    with rom.transaction('Show the saved Paldean Wooper typing in the native summary'):
        at = _allocate_best(rom, len(_program(tag, GBA_BASE)), 0, len(rom.data))
        program = _program(tag, GBA_BASE + at)
        rom.write(at, program)
        rom.write(ENTRY, hook(at))
        _owner(rom)
    return {'hook': ENTRY, 'program': at, 'bytes': len(program)}


def install_tauros(project):
    from . import native_ogerpon_summary_profile as summary, native_tauros_form as tauros

    rom = project.rom
    ogerpon_at, _ = summary._owner(rom)
    lookup, rows, _ = summary._sources(rom)
    wooper_hook = summary.previous_type_hook(rom)
    wooper_at = struct.unpack_from('<I', wooper_hook, 4)[0] - GBA_BASE - 1
    tag = tauros.routes(rom).get('tag')
    length = len(_program(_tag(rom, _renderer(rom)), GBA_BASE + wooper_at))
    if tag is None or (wooper_at, wooper_at + length) not in rom.allocations:
        raise RomError('Paldean Tauros summary requires the installed breeds and original Wooper fallback')
    with rom.transaction('Show the three saved Paldean Tauros breed types in the native summary'):
        size = len(_tauros_program(0, wooper_at, tag))
        at = _allocate_best(rom, size, 0, len(rom.source))
        rom.write(at, _tauros_program(at, wooper_at, tag))
        rom.write(ogerpon_at, summary._type_program(ogerpon_at, at, lookup, rows))
        summary._owner(rom)
    return {'species': tauros.SPECIES, 'breeds': 3, 'program': at, 'bytes': size}
