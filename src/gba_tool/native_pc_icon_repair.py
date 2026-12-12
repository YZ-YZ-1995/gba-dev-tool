"""Distinguish saved Tauros, Squawkabilly, Dudunsparce and tea forms in the PC."""

import struct

from . import compressed_static_icons as codec, native_artisan_tea as tea
from . import native_pc_type_icons as types
from . import native_rare_evolution_forms as rare, native_saved_form_box_icons as pc
from . import native_saved_form_party_icons as party, native_squawkabilly_plumage as squawk
from . import native_tatsugiri_pose as pose, native_tauros_form as tauros
from .resource_manager import ICON_PALETTE_TABLE
from .resources import _decode_lz77, decode_4bpp_tiles, encode_4bpp_tiles
from .rom import GBA_BASE, RomError
from .table_compaction import _holes, _pack
from .wind_abilities import _assemble


ROW = party.ROW
TAGGED = ((rare.DUDUNSPARCE, 16, rare.DUDUNSPARCE_THREE),
          (tea.POLTCHAGEIST, 17, tea.TAG), (tea.SINISTCHA, 18, tea.TAG))
ORDINAL_COUNT = 18
SPECIES_TABLE = struct.Struct(f'<{ORDINAL_COUNT}H')
DIRECTORY = struct.Struct(f'<{1 + len(types.PARTS)}I')
SEGMENTS = (
    '........', '.555555.', '5ffffff5', '5f5f5f55',
    '5f5f5f55', '5ffffff5', '.555555.', '........',
)
SEAL = (
    '........', '...ff...', '..f39f..', '.f3939f.',
    '.f9393f.', '..f39f..', '...ff...', '........',
)


def _native_row(rom, species):
    pointer, = struct.unpack('<I', rom.read(rom.pointer(0xD3048) + species * 4, 4))
    index = rom.read(rom.pointer(0xD2D6C) + species, 1)[0]
    return pointer, index


def _frame(rom, pointer):
    at = (pointer - GBA_BASE) & 0x1ffffff
    if pointer >> 25 == 6:
        return _decode_lz77(rom.read(at, 1024), 512)[0]
    return rom.read(at, 512)


def _palette(rom, index):
    return rom.read(rom.pointer(ICON_PALETTE_TABLE + 8 * index), 32)


def _marked(frame, marker, top):
    pixels = [list(row) for row in decode_4bpp_tiles(frame, 32, 32)]
    for y, row in enumerate(marker, top):
        for x, color in enumerate(row, 24):
            if color != '.':
                if pixels[y][x] != 0:
                    raise RomError('The saved form marker would cover the species artwork')
                pixels[y][x] = int(color, 16)
    return encode_4bpp_tiles(pixels)


def _art(rom):
    birds = party.assets(rom)[:3]
    changed = {1: birds[0], 3: birds[2]}
    for species, ordinal, _ in TAGGED:
        pointer, index = _native_row(rom, species)
        segment = species == rare.DUDUNSPARCE
        frame = _marked(_frame(rom, pointer), SEGMENTS if segment else SEAL, 24 if segment else 0)
        changed[ordinal] = frame, index, codec.compress_frame(frame)
    return changed


def expected_frames(rom):
    """Return the expected first PC frame and OBJ palette for each affected saved form."""
    art = _art(rom)
    frames = {}
    for species in (tauros.SPECIES, squawk.SPECIES, *(species for species, _, _ in TAGGED)):
        pointer, index = _native_row(rom, species)
        frames[species, 0] = _frame(rom, pointer), _palette(rom, index)
    for ordinal, (frame, index, _) in enumerate(party.assets(rom)[:3], 1):
        frames[squawk.SPECIES, squawk.TAG + ordinal] = frame, _palette(rom, index)
    for breed, (frame, index, _) in enumerate(party.assets(rom, tauros_contrast=True)[3:], 1):
        frames[tauros.SPECIES, tauros.TAG_PREFIX + breed] = frame, _palette(rom, index)
    for species, ordinal, tag in TAGGED:
        frame, index, _ = art[ordinal]
        frames[species, tag] = frame, _palette(rom, index)
    badges = rom.read(types.MULTI_SITE, len(types.MULTI_BEFORE)) != types.MULTI_BEFORE
    return frames | types.expected_frames(rom, badges=badges)


def _species(groups):
    species = (squawk.SPECIES,) * 3 + (tauros.SPECIES,) * 3 + (pose.SPECIES,) * 2
    return species + tuple(s for s, _, _, _, count in groups for _ in range(count)) + tuple(s for s, _, _ in TAGGED)


def _render(species_table):
    # The personality value of an unrelated species must never select a private row.
    return _assemble([
        ('h', 0x3901, 0x2900 | (ORDINAL_COUNT - 1)), ('b', 8, 'base'),
        ('h', 0x004A), ('ldr', 3, species_table), ('h', 0x5A9A, 0x4290),
        ('b', 1, 'base'), ('h', 0x1C48, 0x4770),
        ('label', 'base'), ('h', 0x2000, 0x4770),
    ])


def _programs(at, fallback, rows, extra, groups, copy):
    profile, render = at[pc.PROFILE], at[pc.RENDER]
    badges = copy is not None
    magic = pc.MAGIC_REPAIR if badges else pc.MAGIC_PLAIN
    parts = tuple(at[part] for part in types.PARTS) if badges else (0,) * len(types.PARTS)
    return {
        pc.PROFILE: pc._profile(extra[0], groups, TAGGED),
        pc.RENDER: _render(rows + ROW.size * ORDINAL_COUNT),
        pc.GET_BOX: pc._get_box(profile) + magic + pc.DIRECTORY.pack(profile, render, *fallback.values())
        + DIRECTORY.pack(rows, *parts),
        **pc._party_reads(profile),
        pc.box.KEY: pc._key(render, rows, fallback[pc.box.KEY], None, (), packed=True),
        pc.box.TILES: pc._tiles(rows, at['type_tiles'] if badges else fallback[pc.box.TILES],
                               None, (), packed_count=ORDINAL_COUNT),
        pc.box.MULTI: pc._multi(render, rows, fallback[pc.box.MULTI], None, (), packed=True),
        **(types.programs(at, copy, fallback[pc.box.TILES]) if badges else {}),
    }


def _shared_rows(rom, extra, groups):
    rows = list(ROW.iter_unpack(rom.read(party.icon_rows(rom) - GBA_BASE, ROW.size * 6)))
    rows.extend(ROW.iter_unpack(rom.read(extra[1] - GBA_BASE, ROW.size * 2)))
    for _, _, _, rows_at, count in groups:
        rows.extend(ROW.iter_unpack(rom.read(rows_at - GBA_BASE, ROW.size * count)))
    return rows


def owned_programs(rom, at, fallback, rows, extra, groups, *, badges):
    multi = types.hook(at['type_multi']) if badges else types.MULTI_BEFORE
    if rom.read(types.MULTI_SITE, len(multi)) != multi:
        raise RomError('The legacy form icon multi-select hook differs')
    if badges:
        types.expected_frames(rom)
    offset = rows - GBA_BASE
    length = ORDINAL_COUNT * ROW.size + SPECIES_TABLE.size
    if offset % 4 or (offset, offset + length) not in rom.allocations:
        raise RomError('The revised PC icon table lacks a complete allocation')
    species = _species(groups)
    if rom.read(offset + ORDINAL_COUNT * ROW.size, SPECIES_TABLE.size) != SPECIES_TABLE.pack(*species):
        raise RomError('The revised PC icon species order differs')
    shared = _shared_rows(rom, extra, groups)
    art = _art(rom)
    for ordinal, s in enumerate(species, 1):
        cell = offset + (ordinal - 1) * ROW.size
        pointer, index = ROW.unpack(rom.read(cell, ROW.size))
        if ordinal in art:
            frame, expected_index, packed = art[ordinal]
            asset = codec.asset(rom, s, pointer, cell)
            if index != expected_index or asset['decoded'] != frame or asset['data'] != packed:
                raise RomError('The revised saved form icon differs')
        elif (pointer, index) != shared[ordinal - 1]:
            raise RomError('A previously installed PC form icon changed')
    return _programs(at, fallback, rows, extra, groups, _copy_entry(rom) if badges else None)


def _copy_entry(rom):
    runtime = codec.runtime(rom)
    if runtime is None:
        raise RomError('PC icon repair requires the verified compressed icon decoder')
    return GBA_BASE + runtime['code_offset'] + codec.OFFSETS['copy']


def install(project):
    rom = project.rom
    installed = pc._installed(rom)
    if installed is None or installed[3] != pc.MAGIC_WOOPER:
        raise RomError('PC icon repair requires the preceding verified saved form readers')
    old, fallback, programs, _ = installed
    extra = pc._pose_sources(rom)
    groups = pc._group_sources(rom, len(pc.FORM_GROUPS))
    shared = _shared_rows(rom, extra, groups)
    art = _art(rom)
    species = _species(groups)
    expected_types = types.expected_frames(rom)
    if len(species) != ORDINAL_COUNT or len(shared) != ORDINAL_COUNT - len(TAGGED):
        raise RomError('The native PC form layout differs')
    copy = _copy_entry(rom)
    new = _programs(old | dict.fromkeys(types.PARTS, GBA_BASE), fallback, GBA_BASE, extra, groups, copy)
    lengths = {**{name: len(code) for name, code in new.items()}, 'rows': ORDINAL_COUNT * ROW.size + SPECIES_TABLE.size,
               **{f'icon_{ordinal}': len(packed) for ordinal, (_, _, packed) in art.items()}}
    with rom.transaction('Distinguish saved species forms in the PC'):
        tauros_contrast = party.install_tauros_contrast(rom)
        for name, code in programs.items():
            offset = old[name] - GBA_BASE
            rom.release(offset, offset + len(code))
        pools = [(start, end) for start, end, _ in rom.free_ranges] + rom.recycled_ranges
        owners = [{'start': index, 'end': index + length, 'key': name}
                  for index, (name, length) in enumerate(lengths.items())]
        placement = _pack(sorted(owners, key=lambda entry: entry['start'] - entry['end']),
                          _holes(sorted(pools), rom.allocations))
        if placement is None:
            raise RomError(f'No approved space fits the revised PC forms: {lengths}')
        locations = {owner['key']: rom.allocate(owner['end'] - owner['start'], at=offset)
                     for owner, offset in placement}
        rows = shared + [None] * len(TAGGED)
        for ordinal, (_, index, packed) in art.items():
            offset = locations[f'icon_{ordinal}']
            rom.write(offset, packed)
            rows[ordinal - 1] = codec.MIRROR_BASE + offset, index
        rom.write(locations['rows'], b''.join(ROW.pack(*row) for row in rows) + SPECIES_TABLE.pack(*species))
        at = {name: GBA_BASE + locations[name] for name in new}
        for name, code in _programs(at, fallback, GBA_BASE + locations['rows'], extra, groups, copy).items():
            rom.write(locations[name], code)
            if name in (*pc.BEFORE, *pc.box.BEFORE):
                rom.write(name, pc._entry_hook(name, locations[name]))
        rom.write(types.MULTI_SITE, types.hook(at['type_multi']))
        if pc._installed(rom)[3] != pc.MAGIC_REPAIR:
            raise RomError('The repaired PC form icons did not read back')
    return {'species': [tauros.SPECIES, squawk.SPECIES, *(species for species, _, _ in TAGGED)],
            'icon_bytes': sum(len(packed) for _, _, packed in art.values()),
            'tauros_contrast': tauros_contrast,
            'legacy_type_icons': len(expected_types),
            'net_runtime_bytes': sum(map(len, new.values())) + lengths['rows'] - sum(map(len, programs.values()))}


def remove_type_badges(project):
    rom = project.rom
    installed = pc._installed(rom)
    if installed is None or installed[3] != pc.MAGIC_REPAIR:
        raise RomError('English PC type badges require their verified original installation')
    at, fallback, old, _ = installed
    extra = pc._pose_sources(rom)
    groups = pc._group_sources(rom, len(pc.FORM_GROUPS))
    plain = _programs(at, fallback, at['rows'], extra, groups, None)
    assert all(len(code) == len(old[name]) for name, code in plain.items())
    with rom.transaction('Remove English type labels from the PC icons'):
        for name in (pc.GET_BOX, pc.box.TILES):
            rom.write(at[name] - GBA_BASE, plain[name])
        rom.write(types.MULTI_SITE, types.MULTI_BEFORE)
        for name in types.PARTS:
            offset = at[name] - GBA_BASE
            rom.release(offset, offset + len(old[name]))
        if pc._installed(rom)[3] != pc.MAGIC_PLAIN:
            raise RomError('Plain PC icon ownership did not read back')
    return {'icons_with_labels_removed': len(types.LEGACY_SPECIES),
            'released_bytes': sum(len(old[name]) for name in types.PARTS)}
