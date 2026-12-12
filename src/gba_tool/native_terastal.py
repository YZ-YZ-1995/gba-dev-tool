"""Battle-only Terastal state keyed by side and party position."""

import struct

from .battle_party_tail import BATTLE_POINTER
from .dragonize import _allocate_best
from .native_cud_chew import TERA_STORAGE_START, TERA_STORAGE_SIZE, storage_size
from .native_mega_feraligatr import ABILITIES, ACTIVE, INDEXES, MONS
from .native_terastal_species import TERAFORM_ZERO
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


STELLAR, MYSTERY = 24, 9
POSITIONS, COUNT, RECORD = 0x02024076, 0x0202406C, 0x09D66BE9
SWITCH, BEFORE = 0x4CA2C, bytes.fromhex('0068802189020840')
MAGIC = b'TERA90S1'
ENTRIES = ('slot', 'used', 'active_type', 'original_types', 'candidate', 'form', 'activate',
           'stellar_available', 'stellar_consume', 'stellar_clear_latch', 'switch')
DIRECTORY = struct.Struct(f'<{len(ENTRIES) + 3}I')


def _slot():
    # r0 battler -> side record (or null), r1 party position plus one.
    return _assemble([
        ('ldr', 2, COUNT), ('h', 0x7812, 0x4290), ('b', 2, 'none'), ('h', 0x2803), ('b', 8, 'none'),
        ('ldr', 2, BATTLE_POINTER), ('h', 0x6812, 0x2A00), ('b', 0, 'none'),
        ('ldr', 3, POSITIONS), ('h', 0x5C1B, 0x07DB, 0x0EDB, 0x18D2),
        ('ldr', 3, INDEXES), ('h', 0x0040, 0x5A19, 0x2905), ('b', 8, 'none'),
        ('ldr', 0, TERA_STORAGE_START), ('h', 0x1810, 0x3101, 0x4770),
        ('label', 'none'), ('h', 0x2000, 0x4770),
    ])


def _lookup(slot, kind):
    code = [('h', 0xB500), *_call(slot), ('h', 0x2800), ('b', 0, 'none'), ('h', 0x7802)]
    if kind == 'used':
        code += [('h', 0x2000, 0x1E51, 0x4140, 0xBD00)]
    else:
        code += [('h', 0x428A), ('b', 1, 'none')]
        if kind == 'active_type':
            code += [('h', 0x7840, 0xBD00)]
        else:
            code += [('h', 0x7882, 0x78C1, 0x0209, 0x4311, 0x7900, 0x0400, 0x4308, 0xBD00)]
    return _assemble([*code, ('label', 'none'), ('h', 0x2000, 0xBD00), ('label', 'call'), ('h', 0x4718)])


def _candidate(slot, item, resolve):
    return _assemble([
        ('h', 0xB510, 0x0004), *_call(slot), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x7800, 0x2800), ('b', 1, 'none'),
        ('ldr', 1, MONS), ('h', 0x2058, 0x4360, 0x1840, 0x8D00, 0x2800), ('b', 0, 'none'),
        ('h', 0x0020), *_call(RECORD), *_call(item), ('h', 0x2800), ('b', 0, 'none'),
        ('h', 0x0001, 0x0020), *_call(resolve), ('h', 0xBD10),
        ('label', 'none'), ('h', 0x2000, 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def _form():
    # r0 battler, r1 side record. Added third types end on Terastallization.
    return _assemble([
        ('h', 0xB530, 0x2458, 0x4344), ('ldr', 2, MONS), ('h', 0x18A4, 0x3421),
        ('h', 0x7823, 0x708B, 0x7863, 0x70CB),
        ('ldr', 2, BATTLE_POINTER), ('h', 0x6812, 0x2330, 0x4343, 0x18D2, 0x79D3),
        ('h', 0x251F, 0x43AB, 0x2500 | MYSTERY, 0x432B, 0x71D3, 0x710D),
        ('h', 0x7848, 0x2800 | (STELLAR + 1)), ('b', 0, 'done'),
        ('h', 0x3801, 0x7020, 0x7060), ('label', 'done'), ('h', 0xBD30),
    ])


def _activate(slot, candidate, form, special):
    return _assemble([
        ('h', 0xB570, 0x0004), *_call(candidate), ('h', 0x2800), ('b', 0, 'done'), ('h', 0x0005, 0x0020),
        *_call(slot), ('h', 0x0006, 0x7001, 0x7045, 0x0031, 0x0020), *_call(form),
        ('h', 0x0020, 0x0029, 0x2200), *_call(special), ('h', 0x2001),
        ('label', 'done'), ('h', 0xBD70), ('label', 'call'), ('h', 0x4718),
    ])


def _stellar(slot, *, consume):
    code = [
        ('h', 0xB570, 0x2900 | STELLAR), ('b', 8, 'none'), ('h', 0x0004, 0x2501, 0x408D, 0x0016),
        *_call(slot), ('h', 0x2800), ('b', 0, 'none'), ('h', 0x7802, 0x428A), ('b', 1, 'none'),
        ('h', 0x7842, 0x2A00 | (STELLAR + 1)), ('b', 1, 'none'),
        ('h', 0x6882, 0x422A), ('b', 0, 'fresh'),
    ]
    if consume:
        code += [('b', 14, 'none'), ('label', 'fresh'), ('h', 0x432A, 0x6082, 0x60C5)]
    else:
        code += [
            ('h', 0x2E00), ('b', 0, 'species'), ('h', 0x68C2, 0x422A), ('b', 1, 'fresh'),
            ('label', 'species'), ('ldr', 2, ABILITIES), ('h', 0x0060, 0x5A10),
            ('ldr', 1, TERAFORM_ZERO), ('h', 0x4288), ('b', 1, 'none'), ('label', 'fresh'),
        ]
    return _assemble([*code, ('h', 0x2001, 0xBD70), ('label', 'none'), ('h', 0x2000, 0xBD70),
                      ('label', 'call'), ('h', 0x4718)])


def _clear():
    return _assemble([
        ('ldr', 2, BATTLE_POINTER), ('h', 0x6812, 0x2A00), ('b', 0, 'done'),
        ('ldr', 1, TERA_STORAGE_START), ('h', 0x1852, 0x2000, 0x60D0, 0x61D0),
        ('label', 'done'), ('h', 0x4770),
    ])


def _switch(slot, form, special):
    return _assemble([
        ('h', 0xB507), ('ldr', 0, ACTIVE), ('h', 0x7800), *_call(slot), ('h', 0x2800), ('b', 0, 'native'),
        ('h', 0x7802, 0x428A), ('b', 1, 'native'), ('h', 0x0001), ('ldr', 0, ACTIVE), ('h', 0x7800),
        *_call(form), ('ldr', 0, ACTIVE), ('h', 0x7800), *_call(slot), ('h', 0x7841, 0x2201),
        ('ldr', 0, ACTIVE), ('h', 0x7800), *_call(special),
        ('label', 'native'), ('h', 0xBC07, 0xBC08, 0x469E, 0x6800, 0x2180, 0x0289, 0x4008),
        ('ldr', 3, GBA_BASE + SWITCH + 9), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ])


def _programs(at, get_item, resolve, special):
    slot = at['slot']
    return {
        'slot': _slot(), **{name: _lookup(slot, name) for name in ENTRIES[1:4]},
        'candidate': _candidate(slot, get_item, resolve), 'form': _form(),
        'activate': _activate(slot, at['candidate'], at['form'], special),
        'stellar_available': _stellar(slot, consume=False), 'stellar_consume': _stellar(slot, consume=True),
        'stellar_clear_latch': _clear(),
        'switch': _switch(slot, at['form'], special) + MAGIC + DIRECTORY.pack(
            *(at[name] for name in ENTRIES), get_item, resolve, special),
    }


def _hook(address):
    return struct.pack('<HHI', 0x4B00, 0x4718, address | 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[SWITCH:SWITCH + 8] != BEFORE:
        raise RomError('Terastal battle state requires the verified switch-in path')
    if not rom._writable(SWITCH, SWITCH + 8):
        rom.authorize(SWITCH, SWITCH + 8, 'Restore a Terastallized party member on switch-in')


def routes(rom):
    raw = rom.read(SWITCH, 8)
    if raw == BEFORE:
        return {}
    start = rom.pointer(SWITCH + 4) - 1
    directory = start + len(_switch(0, 0, 0))
    if rom.read(directory, len(MAGIC)) != MAGIC or storage_size(rom) != TERA_STORAGE_SIZE:
        raise RomError('Terastal battle state or allocation differs')
    *entries, get_item, resolve, special = DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))
    at = dict(zip(ENTRIES, entries, strict=True))
    if raw != _hook(at['switch']) or len(set(entries)) != len(entries):
        raise RomError('Terastal switch hook differs')
    for name, payload in _programs(at, get_item, resolve, special).items():
        offset = at[name] - GBA_BASE
        if (offset & 3 or (offset, offset + len(payload)) not in rom.allocations
                or rom.read(offset, len(payload)) != payload):
            raise RomError(f'Terastal {name} payload differs')
    return at


def install(project, get_item, resolve, special):
    rom = project.rom
    authorize(rom)
    if routes(rom) or storage_size(rom) != TERA_STORAGE_SIZE:
        raise RomError('Terastal state requires an unmodified switch path and the enlarged battle allocation')
    programs = _programs(dict.fromkeys(ENTRIES, GBA_BASE), get_item, resolve, special)
    with rom.transaction('Track Terastallization and Stellar boosts through each battle'):
        at = {name: GBA_BASE + _allocate_best(rom, len(code), 0, len(rom.data))
              for name, code in sorted(programs.items(), key=lambda row: -len(row[1]))}
        for name, code in _programs(at, get_item, resolve, special).items():
            rom.write(at[name] - GBA_BASE, code)
        rom.write(SWITCH, _hook(at['switch']))
        return routes(rom)


def authorize_bundle(rom):
    from . import (native_terastal_damage, native_terastal_moves,
                   native_terastal_selection, native_terastal_type_lock)

    authorize(rom)
    for component in (native_terastal_moves, native_terastal_damage,
                      native_terastal_selection, native_terastal_type_lock):
        component.authorize(rom)


def validate(project):
    from . import (native_terastal_damage, native_terastal_items, native_terastal_moves,
                   native_terastal_selection, native_terastal_type_lock)

    issues = []
    try:
        routes(project.rom)
    except (RomError, ValueError, struct.error) as error:
        issues.append({'severity': 'error', 'message': str(error)})
    for component in (native_terastal_items, native_terastal_moves, native_terastal_damage,
                      native_terastal_selection, native_terastal_type_lock):
        issues += component.validate(project)
    return issues
