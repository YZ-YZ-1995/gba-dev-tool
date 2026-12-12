"""Keep Tandemaus level evolution on the native battle-exp route."""

import hashlib
from pathlib import Path
import struct

from .adapters import encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


SPECIES, TARGET, LEVEL = 1218, 1219, 25
RARE_CANDY = 68
FIELD_HOOK = 0x1B7824
FIELD_BEFORE = bytes.fromhex('381c00210022b5f635fc0004')
FIELD_RESUME = GBA_BASE + FIELD_HOOK + len(FIELD_BEFORE) + 1
GET_MON_DATA, GET_EVOLUTION_TARGET = 0x0806A519, 0x0806D099
ROW = struct.pack('<BBHHH', 4, 0, LEVEL, TARGET, 0) + bytes(32)
SOURCE = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src/data/pokemon/species_info/gen_9_families.h'
SOURCE_SHA256 = '652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1'
DEPENDENCIES = (
    (0x1B7808, 0x1B7864, '29cada144970d1b83697cad5eb1ef385d220ec561326a116d2bea4857ec8dddb'),
    (0x3DEC8, 0x3DF28, '77d402cf586a81953dc8abca91112a992a8e24f517b8204b5c2c91787e905281'),
    (0x6D098, 0x6D0B4, '8b54b0f808c4f0da8822400f8195b40ebedca11c696ebaabfc213d04d6771322'),
    (0x6A518, 0x6A530, '93cee0c4a246be6e5edd824a5f6067e5041d5e293213e8b66a4adaab5fdbe067'),
)


def _runtime():
    return _assemble([
        # r7 is the same party record that the original field callback checks.
        ('h', 0x0038, 0x210B, 0x2200), *_call(GET_MON_DATA),
        ('ldr', 1, SPECIES), ('h', 0x4288), ('b', 0, 'blocked'),
        ('h', 0x0038, 0x2100, 0x2200), *_call(GET_EVOLUTION_TARGET),
        ('b', 14, 'resume'), ('label', 'blocked'), ('h', 0x2000),
        ('label', 'resume'), ('h', 0x0400), ('ldr', 3, FIELD_RESUME), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _hook(target):
    return struct.pack('<HHIHH', 0x4B00, 0x4718, GBA_BASE + target + 1, 0x46C0, 0x46C0)


def _native(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[FIELD_HOOK:FIELD_HOOK + len(FIELD_BEFORE)] != FIELD_BEFORE:
        raise RomError('Tandemaus requires the verified field level-up evolution path')


def _dependencies(rom, installed):
    from .native_paldean_wooper import EVOLUTION, effective_hook

    _native(rom)
    for start, end, expected in DEPENDENCIES:
        source = rom.source[start:end]
        current = bytearray(rom.read(start, end - start))
        if start == EVOLUTION:
            current[:8] = effective_hook(rom, EVOLUTION, current[:8])
        if installed and start <= FIELD_HOOK < end:
            at = FIELD_HOOK - start
            current[at:at + len(FIELD_BEFORE)] = FIELD_BEFORE
        if hashlib.sha256(source).hexdigest() != expected or current != source:
            raise RomError(f'Tandemaus native evolution dependency differs at {start:#x}')
    names, table = rom.pointer(0x144), rom.pointer(0x6D140)
    if (not any(a == names and b >= names + 11 * (TARGET + 1) for a, b in rom.allocations)
            or not any(a == table and b >= table + 40 * (TARGET + 1) for a, b in rom.allocations)
            or rom.read(names + SPECIES * 11, 11) != encode_text('一对鼠', 11)
            or rom.read(names + TARGET * 11, 11) != encode_text('一家鼠', 11)
            or rom.read(table + SPECIES * 40, 40) != ROW):
        raise RomError('Tandemaus or its existing level-25 evolution row differs')


def _reference():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise RomError('The pinned Scarlet and Violet evolution references differ')
    start = raw.index(b'[SPECIES_TANDEMAUS]')
    end = raw.index(b'[SPECIES_MAUSHOLD', start)
    if (b'EVO_LEVEL_BATTLE_ONLY, 25, SPECIES_MAUSHOLD_FOUR' not in raw[start:end]
            or b'EVO_LEVEL_BATTLE_ONLY, 25, SPECIES_MAUSHOLD_THREE' not in raw[start:end]):
        raise RomError('The pinned Tandemaus battle-only branches differ')


def authorize(rom):
    _native(rom)
    if not rom._writable(FIELD_HOOK, FIELD_HOOK + len(FIELD_BEFORE)):
        rom.authorize(FIELD_HOOK, FIELD_HOOK + len(FIELD_BEFORE), 'Verified Tandemaus field evolution entry')


def _owner(rom):
    _dependencies(rom, True)
    at = rom.pointer(FIELD_HOOK + 4) - 1
    data = _runtime()
    if ((at, at + len(data)) not in rom.allocations or rom.read(at, len(data)) != data
            or rom.read(FIELD_HOOK, len(FIELD_BEFORE)) != _hook(at)):
        raise RomError('The Tandemaus field evolution owner differs')
    return at


def validate(project):
    try:
        rom = project.rom
        if rom.read(FIELD_HOOK, len(FIELD_BEFORE)) != FIELD_BEFORE:
            _owner(rom)
        return []
    except (RomError, OSError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Tandemaus battle evolution: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom, False)
    _reference()
    data = _runtime()
    with rom.transaction('Require battle experience to evolve Tandemaus'):
        at = _allocate_best(rom, len(data), 0, len(rom.data))
        rom.write(at, data)
        rom.write(FIELD_HOOK, _hook(at))
        _owner(rom)
    return {'species': SPECIES, 'target': TARGET, 'level': LEVEL, 'candy': RARE_CANDY,
            'field_hook': FIELD_HOOK, 'runtime': at, 'bytes': len(data)}
