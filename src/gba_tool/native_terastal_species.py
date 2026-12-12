"""Apply the battle-only forms of Ogerpon and Terapagos after Terastallization."""

from struct import unpack

from . import native_ogerpon_masks as masks, native_tera_shift as shift
from .dragonize import _allocate_best
from .icon_space_compaction import _references
from .native_mega_sol import b, call_return, h, label, literal
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


EMBODY_ASPECT, TERAFORM_ZERO = 376, 379
STELLAR = 25
STELLAR_STATS = bytes((160, 105, 110, 85, 130, 110, 0, 0))
WEATHER, FIELD = 0x020243CC, 0x02024218
TERRAIN_MASK = 0x01FFFE00  # Four packed terrain turn counters in the native field word.
EFFECTIVE_ABILITY = 0x09D497B9
DESCRIPTIONS = {
    EMBODY_ASPECT: '太晶化或再登场时{换行}按面具提高能力。',
    TERAFORM_ZERO: '变为星晶形态时{换行}清除天气和场地。',
}

# Encoded Tera types or base native stage index per mask.
MASK_TYPES = {None: (13, 3), 845: (6, 2), 846: (12, 5), 847: (11, 1)}


def _mask_type():
    """Convert a held item in r0 to Ogerpon's (encoded type, stage index)."""
    tests = []
    for item, (type_id, stat) in MASK_TYPES.items():
        if item is not None:
            tests.extend((literal(1, item), h(0x4288), b(1, f'not_{item}'),
                          h(0x2000 | type_id, 0x2100 | stat, 0x4770), label(f'not_{item}')))
    type_id, stat = MASK_TYPES[None]
    return _assemble([*tests, h(0x2000 | type_id, 0x2100 | stat, 0x4770)])


def _resolve(mask_type):
    """Check an assigned type without deriving a type for unassigned Pokémon."""
    return _assemble([
        h(0xB530, 0x0004, 0x000D, 0x2803), b(8, 'reject'),
        h(0x2900), b(0, 'reject'),
        *_call(shift.GET_RECORD), h(0x210B, 0x2200), *_call(shift.forms.GET_DATA),
        literal(1, shift.SPECIES), h(0x4288), b(1, 'ogerpon'),
        h(0x2D00 | STELLAR), b(1, 'reject'), b(14, 'assigned'),
        label('ogerpon'), literal(1, masks.SPECIES), h(0x4288), b(1, 'assigned'),
        h(0x2158, 0x4361), literal(0, shift.MONS), h(0x1840, 0x8DC0),
        *_call(mask_type), h(0x42A8), b(1, 'reject'),
        label('assigned'), h(0x0028, 0xBD30),
        label('reject'), h(0x2000, 0xBD30), *call_return(),
    ])


def _apply(projected, stats, mask_type):
    """Apply the species form. r2 is zero for activation and one for re-entry."""
    return _assemble([
        h(0xB5F0, 0x0004, 0x000E, 0x0017, 0x2803), b(8, 'done'),
        h(0x2900), b(0, 'done'),
        h(0x2258, 0x4342), literal(5, shift.MONS), h(0x18AD, 0x8D28, 0x2800), b(0, 'done'),
        h(0x6D28), literal(1, shift.forms.TRANSFORMED), h(0x4208), b(1, 'done'),
        h(0x8828), literal(1, masks.SPECIES), h(0x4288), b(0, 'ogerpon'),
        literal(1, shift.SPECIES), h(0x4288), b(1, 'done'),
        h(0x2E00 | STELLAR), b(1, 'done'),
        h(0x0020), *_call(shift.GET_RECORD), h(0xB401, 0x210B, 0x2200),
        *_call(shift.forms.GET_DATA), literal(1, shift.SPECIES), h(0x4288, 0xBC01),
        b(1, 'done'),
        h(0xB401), literal(1, stats), literal(2, shift.SPECIES),
        *_call(projected), h(0xBC01),
        h(0x3056, 0x8801, 0x8529, 0x8841, 0x85A9, 0x8881, 0x8069,
          0x88C1, 0x80A9, 0x8901, 0x80E9, 0x8941, 0x8129, 0x8981, 0x8169),
        literal(1, TERAFORM_ZERO), h(0x0020, 0x0062), literal(3, shift.ABILITIES), h(0x5299),
        h(0x002A, 0x3220, 0x7011, 0x2F00), b(1, 'done'),
        *_call(EFFECTIVE_ABILITY), h(0x2800), b(0, 'done'),
        literal(1, WEATHER), h(0x2000, 0x8008),
        literal(1, FIELD), h(0x6809, 0x2900), b(0, 'done'),
        h(0x31D4, 0x6808), literal(2, TERRAIN_MASK), h(0x4390, 0x6008),
        b(14, 'done'),
        label('ogerpon'),
        h(0x0020), *_call(shift.GET_RECORD), h(0x210B, 0x2200),
        *_call(shift.forms.GET_DATA), literal(1, masks.SPECIES), h(0x4288), b(1, 'done'),
        h(0x8DE8), *_call(mask_type), h(0x42B0), b(1, 'done'),
        h(0x000F, 0x0062), literal(3, shift.ABILITIES), h(0x5A99),
        literal(0, EMBODY_ASPECT), h(0x4281), b(0, 'done'),
        h(0x5298, 0x002A, 0x3220, 0x7010, 0x0001, 0x0020),
        *_call(EFFECTIVE_ABILITY), h(0x2800), b(0, 'done'),
        h(0x3518, 0x5DE8, 0x280C), b(2, 'done'), h(0x3001, 0x55E8),
        label('done'), h(0xBDF0), *call_return(),
    ])


def install(project):
    rom = project.rom
    shift.owner(rom)
    projected = shift.forms._owner(rom)['projected']
    if (project.adapter.get_record('abilities', EMBODY_ASPECT)['name'].strip() != '面影辉映'
            or project.adapter.get_record('abilities', TERAFORM_ZERO)['name'].strip() != '归零化境'
            or set(masks.MASKS) != set(MASK_TYPES) - {None}):
        raise RomError('Terastallization requires the known species, masks, and form abilities')
    programs = {'stats': STELLAR_STATS, 'mask_type': _mask_type(),
                'resolve': _resolve(0), 'apply': _apply(0, 0, 0)}
    with rom.transaction('Install the special Terastallization battle form mechanics'):
        at = {part: GBA_BASE + _allocate_best(rom, len(payload), 0, len(rom.data))
              for part, payload in programs.items()}
        programs['resolve'] = _resolve(at['mask_type'])
        programs['apply'] = _apply(projected, at['stats'], at['mask_type'])
        for part, payload in programs.items():
            rom.write(at[part] - GBA_BASE, payload)
        for ability, description in DESCRIPTIONS.items():
            project.adapter.update_record('abilities', ability, {'description': description})
    return dict(at, bytes=sum(map(len, programs.values())))


def _retire(rom, start, end):
    if not tuple(_references(rom.data, [(start, end)])):
        rom.release(start, end)


def _install_level(project, stellar_stats):
    rom = project.rom
    terastal_stats = shift.owner(rom)['stats']
    projected = shift.forms._owner(rom)['projected']
    previous = shift._level_owner(rom, projected, terastal_stats)
    old = shift._level(projected, terastal_stats)
    if previous is None or rom.read(previous, len(old)) != old:
        raise RomError('Stellar level calculations require the original Tera Shift EXP owner')
    site = shift.EXPERIENCE_CALCULATORS[0]
    near = shift._bl_target(GBA_BASE + site, rom.read(site, 4)) - GBA_BASE
    code = shift._level(projected, terastal_stats, stellar_stats)
    at = _allocate_best(rom, len(code), 0, len(rom.data))
    rom.write(at, code)
    rom.write(near, shift._level_veneer(at))
    if shift._level_owner(rom, projected, terastal_stats) != at:
        raise RomError('Stellar level calculator verification failed')
    _retire(rom, previous, previous + len(old))
    return GBA_BASE + at


def _install_weight(project):
    from . import native_mega_z_weights as mega, native_weight_modifiers as weights
    from .item_numbering import is_compact

    rom = project.rom
    if not weights.native_dependencies(rom):
        raise RomError('Stellar weight requires the native weight modifier chain')
    entry = rom.pointer(weights.ENTRY + 4) - 1
    owner = mega._owner(rom, entry, include_wooper=True)
    previous = owner[0] - GBA_BASE if owner else entry
    size = len(weights._tera_weight(0, 0))
    fallback, state = unpack('<II', rom.read(previous + size - 8, 8))
    if rom.read(previous, size) != weights._tera_weight(fallback, state):
        raise RomError('Stellar weight requires the existing Terastal weight owner')
    code = weights._tera_weight(fallback, state, stellar=True)
    at = _allocate_best(rom, len(code), 0, len(rom.data))
    rom.write(at, code)
    if owner:
        rom.write(entry, mega._program(GBA_BASE + entry, GBA_BASE + at, owner[1],
                                      compact=is_compact(rom), wooper=owner[2]))
    else:
        rom.write(weights.ENTRY, weights._hook(at))
    issues = weights.validate(project)
    if issues:
        raise RomError(issues[0]['message'])
    _retire(rom, previous, previous + size)
    return GBA_BASE + at


def install_compatibility(project, species):
    """Keep the form through leveling and use its weight in native moves."""
    with project.rom.transaction('Preserve Stellar Terapagos stats and weight in native battle paths'):
        return {'level': _install_level(project, species['stats']), 'weight': _install_weight(project)}
