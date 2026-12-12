"""Store the Maushold family and Dudunsparce segment count on evolution."""

from hashlib import sha256
from pathlib import Path
import struct

from . import native_tandemaus_evolution as tandemaus
from .adapters import encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


DUNSPARCE, DUDUNSPARCE, HYPER_DRILL = 206, 1276, 974
TANDEMAUS, MAUSHOLD = tandemaus.SPECIES, tandemaus.TARGET
MAUSHOLD_FOUR, DUDUNSPARCE_THREE = 0x4D31, 0xDD31
STORAGE = 0x2A
SITE = 0x6B02C
BEFORE = bytes.fromhex('2178607800020918')
REMAINDER = 0x082E7BE1
SOURCES = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src/data/pokemon/species_info'
RULES = (
    ('gen_2_families.h', '96a6ca09868a7e63f581fc85582af44b4cdf4e1dbbfc96f911f2f0ba8aa0fc9c',
     'SPECIES_DUNSPARCE', 'DUDUNSPARCE_TWO_SEGMENT', 'DUDUNSPARCE_THREE_SEGMENT',
     'EVO_LEVEL, 0', '{IF_KNOWS_MOVE, MOVE_HYPER_DRILL}, '),
    ('gen_9_families.h', tandemaus.SOURCE_SHA256,
     'SPECIES_TANDEMAUS', 'MAUSHOLD_FOUR', 'MAUSHOLD_THREE',
     'EVO_LEVEL_BATTLE_ONLY, 25', ''),
)


def tag_code():
    # r0 is the saved party or box record. Zero keeps the legacy art.
    return _assemble([
        ('h', 0x8C01, 0x8D40), ('ldr', 2, MAUSHOLD), ('h', 0x4291), ('b', 1, 'dudunsparce'),
        ('ldr', 2, MAUSHOLD_FOUR), ('b', 14, 'match'),
        ('label', 'dudunsparce'), ('ldr', 2, DUDUNSPARCE), ('h', 0x4291), ('b', 1, 'default'),
        ('ldr', 2, DUDUNSPARCE_THREE),
        ('label', 'match'), ('h', 0x4290), ('b', 1, 'default'), ('h', 0x2001, 0x4770),
        ('label', 'default'), ('h', 0x2000, 0x4770),
    ])


def _commit():
    # Reconstruct the original incoming species as r1 before reading the old
    # one at r8. Native SetBoxMonData recalculates the complete checksum.
    return _assemble([
        ('h', 0x7821, 0x7860, 0x0200, 0x1809, 0xB572, 0x4644, 0x8820),
        ('h', 0x2800 | DUNSPARCE), ('b', 1, 'tandemaus'),
        ('ldr', 2, DUDUNSPARCE), ('h', 0x4291), ('b', 1, 'restore'),
        ('ldr', 5, DUDUNSPARCE_THREE), ('h', 0x2600), ('b', 14, 'remainder'),
        ('label', 'tandemaus'), ('ldr', 2, TANDEMAUS), ('h', 0x4290), ('b', 1, 'restore'),
        ('ldr', 2, MAUSHOLD), ('h', 0x4291), ('b', 1, 'restore'),
        ('ldr', 5, MAUSHOLD_FOUR), ('h', 0x2601),
        ('label', 'remainder'), ('h', 0x6838, 0x2164), *_call(REMAINDER),
        ('h', 0x2800), ('b', 0, 'compare'), ('h', 0x2001),
        ('label', 'compare'), ('h', 0x42B0), ('b', 0, 'store'), ('h', 0x2500),
        ('label', 'store'), ('h', 0x8165),
        ('label', 'restore'), ('h', 0xBC72, 0xBC01, 0x469E), *_jump(GBA_BASE+SITE+8),
        ('label', 'call'), ('h', 0x4718),
    ])


def _references():
    for file, expected, base, common, rare, method, conditions in RULES:
        payload = (SOURCES/file).read_bytes()
        if sha256(payload).hexdigest() != expected:
            raise RomError(f'Pinned evolution form source differs for {base}')
        source = payload.decode('utf-8')
        block = source[source.index(f'[{base}]'):source.index(f'[SPECIES_{rare}]')]
        for form, relation in ((common, 'GT'), (rare, 'EQ')):
            rule = f'{{{method}, SPECIES_{form}, CONDITIONS({conditions}{{IF_PID_MODULO_100_{relation}, 0}})}}'
            if rule not in block:
                raise RomError(f'Pinned evolution form branch differs for {form}')


def _dependencies(rom):
    for start, end in ((0x6AE60, 0x6AE64), (SITE+8, SITE+0x18),
                       (0x6B3D8, 0x6B3EC), (REMAINDER-GBA_BASE-1, 0x2E7C98)):
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Native evolution storage differs at {start:#x}')
    names, table = rom.pointer(0x144), rom.pointer(0x6D140)
    for species, name in ((DUNSPARCE, '土龙弟弟'), (DUDUNSPARCE, '土龙节节'),
                          (TANDEMAUS, '一对鼠'), (MAUSHOLD, '一家鼠')):
        if rom.read(names+11*species, 11) != encode_text(name, 11):
            raise RomError(f'Native evolution species identity differs for {species}')
    evolution = struct.pack('<BBHHH', 16, 0, HYPER_DRILL, DUDUNSPARCE, 0) + bytes(32)
    if rom.read(table+40*DUNSPARCE, 40) != evolution or rom.read(table+40*TANDEMAUS, 40) != tandemaus.ROW:
        raise RomError('Native Hyper Drill or Tandemaus evolution row differs')
    tandemaus._owner(rom)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[SITE:SITE+len(BEFORE)] != BEFORE:
        raise RomError('Rare evolution forms require the verified native species setter')
    if not rom._writable(SITE, SITE+len(BEFORE)):
        rom.authorize(SITE, SITE+len(BEFORE), 'Persist the two evolution forms with the native checksum')


def routes(rom):
    from .native_paldean_wooper import effective_hook

    native = effective_hook(rom, SITE, rom.read(SITE, len(BEFORE)))
    if native == BEFORE:
        return {}
    _dependencies(rom)
    commit = _commit()
    at = struct.unpack_from('<I', native, 4)[0] - GBA_BASE - 1
    payload = commit+tag_code()
    if (at % 4 or (at, at+len(payload)) not in rom.allocations or rom.read(at, len(payload)) != payload
            or native != hook(at)):
        raise RomError('Rare evolution form runtime differs')
    return {'commit': GBA_BASE+at, 'tag': GBA_BASE+at+len(commit)}


def original_species_setter(rom):
    # Other native owners may fingerprint the whole Get/SetBoxMonData range.
    # Restore these eight source bytes only after full exact owner validation.
    if rom.read(SITE, len(BEFORE)) != BEFORE:
        routes(rom)
    return BEFORE


def validate(project):
    try:
        routes(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if routes(rom):
        raise RomError('Rare evolution forms are already installed')
    _references()
    _dependencies(rom)
    payload = _commit()+tag_code()
    with rom.transaction('Preserve Maushold families and Dudunsparce segment counts on evolution'):
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(SITE, hook(at))
        addresses = routes(rom)
    return {'addresses': addresses, 'runtime_bytes': len(payload)}
