"""Populate the native battle weights and project Palafin Hero before modifiers."""

import hashlib
from pathlib import Path
import struct

from . import native_dex_entries as dex, native_zero_to_hero as hero
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


TABLE, FIRST, STOP = 0x349010, 1200, 1320
START, END = TABLE + 2 * FIRST, TABLE + 2 * STOP
EMPTY = b'\xff' * (END - START)
MODE = 0x1D4B100
SITE = MODE + 8
STOCK = bytes.fromhex('0bd1074b4000c05a')
BATTLE_WEIGHT, LOOKUP_RETURN = 0x1D5E318, 0x09D5E32B
HERO_WEIGHT = 974
RULES = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src/data/pokemon/species_info/gen_9_families.h'
RULES_SHA256 = '652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1'


def _weights(rom):
    if not dex.recognize(rom):
        raise RomError('Battle weights require the independent Gen 9 Pokédex identity table')
    rows = dex.entries()
    payload = struct.pack('<120H', *(row['weight'] for row in rows))
    actual = b''.join(rom.read(dex.guard.DEX_TABLE + 28 * row['number'] + 14, 2)
                      for row in rows)
    if actual != payload:
        raise RomError('Battle weights disagree with the verified Pokédex rows')
    return payload


def _payload(member):
    # The generic lookup can also read Dex dimensions. Only the battle weight
    # caller has r5 set to the active battler and may project the Hero weight.
    return _assemble([
        ('b', 1, 'other_mode'),
        ('ldr', 3, hero.SPECIES), ('h', 0x4298), ('b', 1, 'ordinary'),
        ('h', 0x9B01), ('ldr', 2, LOOKUP_RETURN), ('h', 0x4293), ('b', 1, 'ordinary'),
        ('h', 0x0028), *_call(member), ('h', 0x2800), ('b', 0, 'ordinary_palafin'),
        ('ldr', 3, hero.BATTLE), ('h', 0x681B, 0x2B00), ('b', 0, 'ordinary_palafin'),
        ('ldr', 2, hero.STATE), ('h', 0x5A9B, 0x4203), ('b', 0, 'ordinary_palafin'),
        ('ldr', 0, HERO_WEIGHT), ('ldr', 3, 0x09D4B125), ('h', 0x4718),
        ('label', 'ordinary_palafin'), ('ldr', 0, hero.SPECIES),
        ('label', 'ordinary'), ('ldr', 3, GBA_BASE + TABLE), ('h', 0x0040, 0x5AC0),
        ('ldr', 3, 0x09D4B111), ('h', 0x4718),
        ('label', 'other_mode'), ('ldr', 3, 0x09D4B123), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _hook(at):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + at + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[START:END] != EMPTY
            or rom.source[SITE:SITE + 8] != STOCK):
        raise RomError('Battle weights require the original table tail and native lookup')
    for start, end in ((START, END), (SITE, SITE + 8)):
        if not rom._writable(start, end):
            rom.authorize(start, end, 'Gen 9 battle weights')


def _dependencies(rom):
    for start, end in ((MODE, SITE), (SITE + 8, 0x1D4B134), (BATTLE_WEIGHT, 0x1D5E32A)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError('Original battle and species weight routines differ')
    if any(start < END and end > START for start, end in rom.allocations):
        raise RomError('The native species weight tail overlaps another allocation')
    return hero._owner(rom)['member']


def _owner(rom):
    from .native_tauros_form import saved_hook

    member = _dependencies(rom)
    if rom.read(START, END - START) != _weights(rom):
        raise RomError('Installed Gen 9 battle weights differ')
    original = saved_hook(rom, SITE)
    at = struct.unpack_from('<I', original, 4)[0]-GBA_BASE-1
    payload = _payload(member)
    if (original != _hook(at) or (at, at + len(payload)) not in rom.allocations
            or rom.read(at, len(payload)) != payload):
        raise RomError('Palafin Hero weight owner differs')
    return at


def validate(project):
    rom = project.rom
    try:
        if rom.read(SITE, 8) != STOCK or rom.read(START, END - START) != EMPTY:
            _owner(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    member = _dependencies(rom)
    source = RULES.read_bytes()
    if (hashlib.sha256(source).hexdigest() != RULES_SHA256
            or b'.weight = 974,' not in source.split(b'[SPECIES_PALAFIN_HERO]', 1)[1].split(b'\n    [SPECIES_', 1)[0]):
        raise RomError('The verified Palafin Hero weight differs')
    if rom.read(SITE, 8) != STOCK or rom.read(START, END - START) != EMPTY:
        raise RomError('The original weight extension and lookup are already occupied')
    data, payload = _weights(rom), _payload(member)
    with rom.transaction('Install 120 Gen 9 battle weights and the real Palafin Hero weight'):
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(START, data)
        rom.write(SITE, _hook(at))
        _owner(rom)
    return {'species_rows': STOP - FIRST, 'first': FIRST, 'last': STOP - 1,
            'native_table': START, 'palafin_hero_weight': HERO_WEIGHT,
            'runtime_bytes': len(payload), 'extra_ram': 0}
