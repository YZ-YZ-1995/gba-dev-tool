"""Use the two distinct Mega Z weights in battle and Transform."""

import struct

from . import native_champions_mega as mega, native_ivy_cudgel_transform as ivy
from . import native_weight_modifiers as modifiers
from .dragonize import _allocate_best
from .item_numbering import MOVED, is_compact
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


GARCHOMP_STONE, LUCARIO_STONE = 1182, 1183
GARCHOMP, LUCARIO = (mega.FORMS[item][1] for item in (GARCHOMP_STONE, LUCARIO_STONE))
GARCHOMP_WEIGHT, LUCARIO_WEIGHT = 990, 494
MAGIC = b'MZWEIGHT'
DIRECTORY = struct.Struct('<8sII')
WOOPER_MAGIC = b'MZWOOPER'
WOOPER_DIRECTORY = struct.Struct('<8sIII')


def _variant(previous, *, compact=False, wooper=0):
    garchomp_stone, lucario_stone = (MOVED[item] if compact else item for item in (GARCHOMP_STONE, LUCARIO_STONE))
    # Return one bit for these species so the existing Transform writer can copy it.
    paldean = []
    if wooper:
        from .native_paldean_wooper import SPECIES
        paldean = [('h', 0x2900 | SPECIES), ('b', 1, 'mega'), ('h', 0x2100),
                   ('ldr', 3, wooper | 1), ('h', 0x4718), ('label', 'mega')]
    return _assemble([
        ('h', 0x2803), ('b', 8, 'native'), ('h', 0x2258, 0x4342), ('ldr', 1, mega.MONS),
        ('h', 0x1852, 0x8811), *paldean, ('ldr', 3, GARCHOMP), ('h', 0x4299), ('b', 0, 'garchomp'),
        ('ldr', 3, LUCARIO), ('h', 0x4299), ('b', 1, 'native'), ('ldr', 3, lucario_stone),
        ('b', 14, 'check'), ('label', 'garchomp'), ('ldr', 3, garchomp_stone),
        ('label', 'check'), ('h', 0xB408, 0x6D11), ('ldr', 3, ivy.TRANSFORMED),
        ('h', 0x4219, 0xBC08), ('b', 1, 'copied'), ('h', 0x8DD0, 0x4298), ('b', 0, 'yes'),
        ('b', 14, 'no'), ('label', 'copied'), ('ldr', 2, ivy.HEAP), ('h', 0x6812, 0x2A00),
        ('b', 0, 'no'), ('ldr', 3, ivy.CACHE), ('h', 0x18D2, 0x6812, 0x40C2),
        ('ldr', 3, ivy.LOW), ('h', 0x421A), ('b', 0, 'no'),
        ('label', 'yes'), ('h', 0x2001, 0x4770), ('label', 'no'), ('h', 0x2000, 0x4770),
        ('label', 'native'), ('ldr', 3, previous | 1), ('h', 0x4718),
    ])


def _weight(previous, variant, *, wooper=False):
    # r4 is the unmodified weight; the previous body applies all effects afterward.
    paldean = []
    if wooper:
        from .native_paldean_wooper import SPECIES, WEIGHT
        paldean = [('h', 0x2A00 | SPECIES), ('b', 1, 'mega'), ('h', 0x2100 | WEIGHT),
                   ('b', 14, 'check'), ('label', 'mega')]
    return _assemble([
        ('h', 0xB501, 0x2D03), ('b', 8, 'native'), ('h', 0x2258, 0x436A),
        ('ldr', 3, mega.MONS), ('h', 0x189B, 0x881A), *paldean, ('ldr', 3, GARCHOMP),
        ('h', 0x429A), ('b', 0, 'garchomp'), ('ldr', 3, LUCARIO), ('h', 0x429A),
        ('b', 1, 'native'), ('ldr', 1, LUCARIO_WEIGHT), ('b', 14, 'check'),
        ('label', 'garchomp'), ('ldr', 1, GARCHOMP_WEIGHT),
        ('label', 'check'), ('h', 0x0028, 0xB402), *_call(variant), ('h', 0xBC02, 0x2800),
        ('b', 0, 'native'), ('h', 0x000C),
        ('label', 'native'), ('h', 0xBC01, 0xBC08, 0x469E), ('ldr', 3, previous | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _program(address, weight, variant, *, compact=False, wooper=0):
    copy = address + len(_weight(0, 0, wooper=bool(wooper)))
    directory = WOOPER_DIRECTORY.pack(WOOPER_MAGIC, weight, variant, wooper) if wooper else DIRECTORY.pack(MAGIC, weight, variant)
    return _weight(weight, copy, wooper=bool(wooper)) + _variant(variant, compact=compact, wooper=wooper) + directory


def _owner(rom, at, *, include_wooper=False):
    end = dict(rom.allocations).get(at, at)
    wooper = 0
    if end - at == len(_program(GBA_BASE, GBA_BASE, GBA_BASE, wooper=GBA_BASE)):
        magic, weight, variant, wooper = WOOPER_DIRECTORY.unpack(rom.read(end - WOOPER_DIRECTORY.size, WOOPER_DIRECTORY.size))
        if magic != WOOPER_MAGIC:
            return None
        from . import native_paldean_wooper
        if not wooper or wooper != native_paldean_wooper.routes(rom).get('active'):
            raise RomError('Paldean Wooper battle weight needs its saved form reader')
    elif end - at == len(_program(GBA_BASE, GBA_BASE, GBA_BASE)):
        magic, weight, variant = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
        if magic != MAGIC:
            return None
    else:
        return None
    if (at & 3 or weight == GBA_BASE + at
            or rom.read(at, end - at) != _program(GBA_BASE + at, weight, variant, compact=is_compact(rom), wooper=wooper)):
        raise RomError('Mega Z weight selector or copied-variant dispatch differs')
    return (weight, variant, wooper) if include_wooper else (weight, variant)


def modifier_fallback(rom, at):
    owner = _owner(rom, at)
    return owner[0] - GBA_BASE if owner else at


def transform_variant(rom, original):
    from .native_next103_mega_routes import previous_weight

    if rom.read(modifiers.ENTRY, 8) == modifiers.ENTRY_BEFORE:
        return original
    at = previous_weight(rom, rom.pointer(modifiers.ENTRY + 4) - 1)
    owner = _owner(rom, at, include_wooper=True)
    if owner is None:
        return original
    if owner[1] != original:
        raise RomError('Mega Z Transform dispatch no longer reaches the prior variant reader')
    return GBA_BASE + at + len(_weight(0, 0, wooper=bool(owner[2])))


def _profiles(rom):
    owners, _ = mega._owner(rom)
    if mega.TEXT_PARTS[LUCARIO_STONE] not in owners:
        raise RomError('Mega Z battle weights need both exact stock-backed stone profiles')
    source = (mega.SOURCE / 'src/data/pokemon/species_info/gen_4_families.h').read_bytes()
    for species, weight in ((b'GARCHOMP', GARCHOMP_WEIGHT), (b'LUCARIO', LUCARIO_WEIGHT)):
        record = source.split(b'[SPECIES_' + species + b'_MEGA_Z]', 1)[1].split(b'\n    [SPECIES_', 1)[0]
        if f'.weight = {weight},'.encode() not in record:
            raise RomError(f'Mega {species.decode()} Z weight differs from the pinned profile')


def verify(rom):
    from . import native_rare_evolution_battle as forms, native_tauros_form as tauros
    from .native_next103_mega_routes import previous_weight

    at = previous_weight(rom, rom.pointer(modifiers.ENTRY + 4) - 1)
    if _owner(rom, at):
        _profiles(rom)
        previous, old = tauros._owner(rom)
        if not forms.shared_dispatch(rom, previous, old):
            raise RomError('Mega Z battle weights need the installed shared Transform owner')


def install(project):
    from . import native_rare_evolution_battle as forms, native_tauros_form as tauros

    rom = project.rom
    if not modifiers.native_dependencies(rom):
        raise RomError('Mega Z battle weights need the native modifier path')
    fallback = rom.pointer(modifiers.ENTRY + 4) - 1
    if _owner(rom, fallback):
        raise RomError('Mega Z battle weights are already installed')
    _profiles(rom)
    previous, old = tauros._owner(rom)
    variant = forms.shared_dispatch(rom, previous, old)['variant']
    size = len(_program(GBA_BASE, GBA_BASE + fallback, variant))
    with rom.transaction('Use the native Mega Garchomp Z and Mega Lucario Z battle weights'):
        at = _allocate_best(rom, size, 0, len(rom.data))
        rom.write(at, _program(GBA_BASE + at, GBA_BASE + fallback, variant, compact=is_compact(rom)))
        rom.write(modifiers.ENTRY, modifiers._hook(at))
        copied = transform_variant(rom, variant)
        rom.write(previous['transform'] - GBA_BASE, ivy._transform(copied, old['write']))
        verify(rom)
    return {'weights': {GARCHOMP: GARCHOMP_WEIGHT, LUCARIO: LUCARIO_WEIGHT},
            'runtime_bytes': size, 'transform_uses_existing_bits': True}


def add_wooper(project, active):
    from . import native_tauros_form as tauros

    rom = project.rom
    previous, old = tauros._owner(rom)
    start = rom.pointer(modifiers.ENTRY + 4) - 1
    installed = _owner(rom, start, include_wooper=True)
    if installed is None or installed[2]:
        raise RomError('Paldean Wooper requires the existing Mega Z weight and copy wrapper')
    weight, variant, _ = installed
    old_size = dict(rom.allocations)[start] - start
    size = len(_program(GBA_BASE, weight, variant, wooper=active))
    with rom.transaction('Use Paldean Wooper’s weight in battle and after Transform'):
        rom.release(start, start + old_size)
        at = _allocate_best(rom, size, 0, len(rom.data))
        rom.write(at, _program(GBA_BASE + at, weight, variant, compact=is_compact(rom), wooper=active))
        rom.write(modifiers.ENTRY, modifiers._hook(at))
        rom.write(previous['transform'] - GBA_BASE, ivy._transform(transform_variant(rom, variant), old['write']))
        verify(rom)
    return size - old_size
