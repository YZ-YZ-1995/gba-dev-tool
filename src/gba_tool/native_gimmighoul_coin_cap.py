"""Limit new Gimmighoul coin deposits through the original bag paths."""

import struct

from .adapters import decode_text
from .dragonize import _allocate_best
from .gimmighoul_evolution import COIN, COUNT
from .item_addition import ITEM_STRIDE, item_layout
from .item_numbering import current_id, is_compact
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


HAS, CHECK_SPACE, ADD = 0xD6724, 0xD6800, 0xD6928
HOOKS = (CHECK_SPACE, ADD)
BEFORE = bytes.fromhex('f0b557464e464546')
DEPENDENCIES = ((HAS, CHECK_SPACE), (CHECK_SPACE + 8, ADD), (ADD + 8, 0xD6AA4))


def gate(site, retired=0, discard=(), *, coin=None):
    coin = COIN if coin is None else coin
    # Both original entries accept a u16 item and quantity. The native count
    # sums all stacks and uses the active bag's original quantity decoder.
    scope = [*_call(retired), ('h', 0x2800), ('b', 1, 'discard' if discard else 'reject'),
             ('h', 0x9800, 0x9901, 0x0400, 0x0C00)] if retired else []
    legacy = []
    if discard:
        # A stock Take or swap caller still clears an obsolete held item.
        legacy = [('label', 'discard'), ('h', 0x9A03)]
        for return_address in discard:
            legacy.extend((('ldr', 1, return_address), ('h', 0x428A), ('b', 0, 'cleared')))
        legacy.extend((('b', 14, 'reject'), ('label', 'cleared'), ('h', 0xB003, 0x2001, 0xBD00)))
    return _assemble([
        ('h', 0xB507, 0x0400, 0x0C00), *scope, ('ldr', 2, coin), ('h', 0x4290), ('b', 1, 'allow'),
        ('h', 0x0409, 0x0C09, 0x2900), ('b', 0, 'allow'),
        ('ldr', 2, COUNT), ('h', 0x4291), ('b', 8, 'reject'),
        ('h', 0x3201, 0x1A51), *_call(GBA_BASE + HAS), ('h', 0x2800), ('b', 1, 'reject'),
        ('label', 'allow'), ('h', 0xBC07, 0xBC08, 0x469E),
        ('h', *struct.unpack('<4H', BEFORE)), ('ldr', 3, GBA_BASE + site + 9), ('h', 0x4718),
        ('label', 'reject'), ('h', 0xB003, 0x2000, 0xBD00),
        *legacy,
        ('label', 'call'), ('h', 0x4718),
    ])


BRANCHES = tuple(gate(site) for site in HOOKS)
PROGRAM = b''.join(BRANCHES)


def _hook(at):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + at + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[site:site + 8] != BEFORE for site in HOOKS):
        raise RomError('Gimmighoul coin cap requires the verified native bag routines')
    for site in HOOKS:
        if not rom._writable(site, site + 8):
            rom.authorize(site, site + 8, 'Gimmighoul coin limit in the native bag')


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Gimmighoul coin cap source fingerprint differs')
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Gimmighoul coin cap bag dependency differs at {start:#x}')
    table, count = item_layout(rom)
    coin = current_id(rom, COIN)
    if count <= coin - 800:
        raise RomError('Gimmighoul coin item is absent')
    row = rom.read(table + coin * ITEM_STRIDE, ITEM_STRIDE)
    if (decode_text(row[:14]) != '索财灵的硬币' or struct.unpack_from('<H', row, 14)[0] != coin
            or row[26] != 1):
        raise RomError('Gimmighoul coin identity or ordinary item pocket differs')


def _runtime(rom):
    _dependencies(rom)
    at = rom.pointer(CHECK_SPACE + 4) - 1
    size, second, scoped = len(PROGRAM), len(BRANCHES[0]), False
    if is_compact(rom) or (at, at + size) not in rom.allocations or rom.read(at, size) != PROGRAM:
        from .native_item_scope import bag_program

        program, second = bag_program(GBA_BASE + at, rom=rom)
        size, scoped = len(program), True
        if (at, at + size) not in rom.allocations or rom.read(at, size) != program:
            raise RomError('Gimmighoul coin cap runtime or bag dispatch differs')
    if (at % 4 or rom.read(CHECK_SPACE, 8) != _hook(at) or rom.read(ADD, 8) != _hook(at + second)):
        raise RomError('Gimmighoul coin cap runtime or bag dispatch differs')
    return at, size, second, scoped


def _owner(rom):
    return _runtime(rom)[0]


def approved_references(rom):
    try:
        at, _, second, _ = _runtime(rom)
        return {CHECK_SPACE + 4: GBA_BASE + at + 1, ADD + 4: GBA_BASE + at + second + 1}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    if all(rom.read(site, 8) == BEFORE for site in HOOKS):
        return []
    try:
        _owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if any(rom.read(site, 8) != BEFORE for site in HOOKS):
        raise RomError('Gimmighoul coin cap requires the original bag entries')
    with rom.transaction('Limit new Gimmighoul coins to 999 per bag'):
        at = _allocate_best(rom, len(PROGRAM), 0, len(rom.data))
        rom.write(at, PROGRAM)
        rom.write(CHECK_SPACE, _hook(at))
        rom.write(ADD, _hook(at + len(BRANCHES[0])))
        _owner(rom)
    return {'item': COIN, 'limit': COUNT, 'runtime': at, 'bytes': len(PROGRAM)}
