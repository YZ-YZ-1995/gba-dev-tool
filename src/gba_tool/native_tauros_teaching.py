"""Apply separate Champions teaching profiles to the three saved Tauros tags."""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import struct

from . import native_tauros_form as tauros
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


TM, TUTOR = 0xFD7D18, 0xFD7CD4
GET_MON_DATA, READ_BITS = 0x0806A519, 0x08FD7C70
BEFORE = {TM: bytes.fromhex('10b500220c00064b'), TUTOR: bytes.fromhex('10b500220c00074b')}
PLAN = Path(__file__).with_name('data') / 'champions_tauros_teaching.json'
DIGEST = 'fcef3905bb857b7cf546cce0e2fc46a85b423e34ee11c8d484f651fcda4620a9'
TRAILER = struct.Struct('<8sII')
MAGIC = b'TAUROST1'
BLOODMOON_MAGIC = b'TAUROST2'
WOOPER_MAGIC = b'TAUROST3'
RECALL = 0x84
ROUTES = {'tutor': 2, 'tm': 4, 'reminder': RECALL}
STOCK_COMPATIBILITY = {
    'tm': int.from_bytes(bytes.fromhex('a045f0c74b930003004801800200082c'), 'little'),
    'tutor': int.from_bytes(bytes.fromhex('6687309d0a002000200c60c000000000'), 'little'),
}


@lru_cache(maxsize=1)
def profiles():
    raw = PLAN.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise RomError('Paldean Tauros teaching profile differs from the review')
    return json.loads(raw)['forms']


def _tables(adapter, *, bloodmoon=False, wooper=False):
    catalog = {kind: [row['move'] for row in adapter.records(kind + '_moves')] for kind in ('tm', 'tutor')}
    flags, gaps = {}, {}
    for kind, moves in catalog.items():
        if len(moves) != (128 if kind == 'tm' else 127):
            raise RomError(f'Paldean Tauros {kind} catalog size differs')
        rows = []
        for profile in profiles():
            stock = sum(1 << slot for slot, move in enumerate(moves)
                        if move in profile['moves'] and STOCK_COMPATIBILITY[kind] >> slot & 1)
            added = sum(1 << slot for _, route, slot in profile['missing'] if route == kind)
            rows.append((stock | added).to_bytes(16, 'little'))
        flags[kind] = b''.join(rows)
    for profile in profiles():
        for move, route, slot in profile['missing']:
            if route != 'reminder' and catalog[route][slot] != move:
                raise RomError('Paldean Tauros catalog slot differs from the review')
            gaps[move, ROUTES[route]] = gaps.get((move, ROUTES[route]), 0) | 1 << (profile['breed'] - 1)
    def add_form(tm_moves, levels, mask):
        for kind, moves in catalog.items():
            bits = sum(1 << slot for slot, move in enumerate(moves) if move in tm_moves)
            flags[kind] += bits.to_bytes(16, 'little')
        in_catalog = set(catalog['tm']) | set(catalog['tutor'])
        for move in set(tm_moves) - in_catalog - levels:
            gaps[move, RECALL] = gaps.get((move, RECALL), 0) | mask

    if bloodmoon:
        from .native_bloodmoon_ursaluna import MOVES, TM_MOVES

        add_form(TM_MOVES, {move for _, _, move in MOVES}, 8)
    if wooper:
        from . import native_paldean_wooper_teaching as paldea

        add_form(paldea.TM_MOVES, {move for move, _ in paldea.LEVEL_MOVES}, 16)
    rows = b''.join(struct.pack('<HBB', move, mask, route) for (move, route), mask in sorted(gaps.items()))
    return flags, rows + bytes(4)


def _bloodmoon_legality_data(adapter):
    from .native_bloodmoon_ursaluna import EGG_MOVES, MOVES, TM_MOVES

    return _form_legality_data(adapter, TM_MOVES, EGG_MOVES, {move: level for _, level, move in MOVES})


def _form_legality_data(adapter, tm_moves, egg_moves, levels):
    machines = {row['move'] for row in adapter.records('tm_moves')}
    tutors = {row['move'] for row in adapter.records('tutor_moves')}
    rows = bytearray()
    for move in sorted(set(tm_moves) | set(egg_moves) | set(levels)):
        route = int(move in levels) | (8 if move in egg_moves else 0)
        if move in tm_moves:
            if move in tutors:
                route |= 2
            if move in machines or move not in tutors and move not in levels:
                route |= 4
        rows.extend(struct.pack('<HBB', move, route, levels.get(move, 0)))
    return bytes(rows) + bytes(4)


def _combined_tag(tauros_tag, bloodmoon_tag, wooper_tag=None):
    paldea = [*_call(wooper_tag), ('h', 0x2800), ('b', 0, 'bloodmoon'), ('h', 0x2005, 0xBD10),
              ('label', 'bloodmoon'), ('h', 0x0020)] if wooper_tag is not None else []
    return _assemble([
        ('h', 0xB510, 0x0004), *paldea, *_call(bloodmoon_tag), ('h', 0x2800), ('b', 0, 'tauros'),
        ('h', 0x2004, 0xBD10), ('label', 'tauros'),
        ('h', 0x0020, 0xBC10, 0xBC08, 0x469E), ('ldr', 3, tauros_tag | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _compatibility(tag, bits, prior):
    # The original wrappers share a record/slot ABI and a 128-bit row reader.
    return _assemble([
        ('h', 0xB530, 0x0004, 0x000D), *_call(tag), ('h', 0x2800), ('b', 0, 'stock'),
        ('h', 0x2D7F), ('b', 8, 'deny'), ('h', 0x3801, 0x0100),
        ('ldr', 2, bits), ('h', 0x1812, 0x2000, 0x0029, 0x2304), ('ldr', 4, READ_BITS | 1),
        ('bl', 'reader'), ('h', 0xBD30), ('label', 'deny'), ('h', 0x2000, 0xBD30),
        ('label', 'stock'), ('h', 0x0020, 0x0029, 0xBC30, 0xBC08, 0x469E),
        ('h', 0xB510, 0x2200, 0x000C), ('ldr', 3, GET_MON_DATA), ('ldr', 1, prior | 1), ('h', 0x4708),
        ('label', 'call'), ('h', 0x4718), ('label', 'reader'), ('h', 0x4720),
    ])


def _breed_mask(tag):
    return [*_call(tag), ('h', 0x2800), ('b', 0, 'done'), ('h', 0x3801, 0x2101, 0x4081)]


def _menu(tag, rows, prior, *, bloodmoon=False, wooper=False):
    duplicates = []
    for offset in (44, 46, 48, 50):
        duplicates.extend((('h', 0x882B | (offset // 2 << 6), 0x4293), ('b', 0, 'next')))
    own_rows = [
        *_call(tag), ('h', 0x2804), ('b', 1, 'prior'), ('h', 0x2400, 0x2108), ('b', 14, 'rows'),
        ('label', 'prior'), ('h', 0x0028, 0x0031),
    ] if bloodmoon else []
    if wooper:
        own_rows = [*_call(tag), ('h', 0x2804), ('b', 3, 'prior'),
                    ('h', 0x2400, 0x3801, 0x2101, 0x4081), ('b', 14, 'rows'),
                    ('label', 'prior'), ('h', 0x0028, 0x0031)]
    return _assemble([
        ('h', 0xB5F0, 0xB081, 0x0005, 0x000E), *own_rows, *_call(prior), ('h', 0x0004, 0x2E00),
        ('b', 1, 'breed'), ('h', 0x2C00), ('b', 1, 'done'), ('label', 'breed'), ('h', 0x0028),
        *_breed_mask(tag), ('label', 'rows'), ('h', 0x9100), ('ldr', 7, rows),
        ('label', 'loop'), ('h', 0x883A, 0x2A00), ('b', 0, 'done'),
        ('h', 0x78FB, 0x2B00 | RECALL), ('b', 1, 'next'),
        ('h', 0x78BB, 0x9900, 0x420B), ('b', 0, 'next'), *duplicates,
        ('h', 0x2E00), ('b', 0, 'presence'), ('h', 0x2C18), ('b', 2, 'done'),
        ('h', 0x0063, 0x52F2, 0x3401), ('label', 'next'), ('h', 0x3704), ('b', 14, 'loop'),
        ('label', 'presence'), ('h', 0x2401), ('label', 'done'), ('h', 0x0020, 0xB001, 0xBDF0),
        ('label', 'call'), ('h', 0x4718),
    ])


def _legality(tag, rows, prior, *, bloodmoon_rows=None, wooper_rows=None):
    # Previously saved moves remain legal. Add the exact native mode for new moves.
    select_form = [('b', 1, 'prior'), ('ldr', 7, bloodmoon_rows)]
    if wooper_rows is not None:
        select_form = [('b', 1, 'wooper'), ('ldr', 7, bloodmoon_rows), ('b', 14, 'check_bloodmoon'),
                       ('label', 'wooper'), ('h', 0x2805), ('b', 1, 'prior'), ('ldr', 7, wooper_rows)]
    bloodmoon = [
        *_call(tag), ('h', 0x2804), *select_form,
        ('label', 'check_bloodmoon'), ('h', 0x8839, 0x2900), ('b', 0, 'done'),
        ('h', 0x42A9), ('b', 0, 'found'), ('h', 0x3704), ('b', 14, 'check_bloodmoon'),
        ('label', 'found'), ('h', 0x78B8, 0x4030, 0x07C1), ('b', 5, 'first_mode'),
        # Level 50 is the native normalization level. Other levels must meet the move's requirement.
        ('h', 0x2154, 0x5C61, 0x2932), ('b', 0, 'first_mode'),
        ('h', 0x78FA, 0x4291), ('b', 2, 'first_mode'), ('h', 0x3801),
        ('label', 'first_mode'), ('h', 0x4241, 0x4008), ('b', 14, 'return'),
        ('label', 'prior'), ('h', 0x0020, 0x0029, 0x0032),
    ] if bloodmoon_rows is not None else []
    return _assemble([
        ('h', 0xB5F0, 0x0004, 0x000D, 0x0016), *bloodmoon,
        *_call(prior), ('h', 0x2800), ('b', 1, 'return'),
        ('h', 0x0020), *_breed_mask(tag), ('ldr', 7, rows),
        ('label', 'loop'), ('h', 0x883A, 0x2A00), ('b', 0, 'done'), ('h', 0x42AA), ('b', 1, 'next'),
        ('h', 0x78BA, 0x4211), ('b', 0, 'next'),
        ('h', 0x78F8, 0x0640, 0x0E40, 0x4030), ('b', 14, 'return'),
        ('label', 'next'), ('h', 0x3704), ('b', 14, 'loop'),
        ('label', 'done'), ('h', 0x2000), ('label', 'return'), ('h', 0xBDF0),
        ('label', 'call'), ('h', 0x4718),
    ])


def _hook(at):
    return struct.pack('<HHI', 0x4A00, 0x4710, at | 1)


def authorize(rom):
    for site, raw in BEFORE.items():
        if rom.source[site:site + len(raw)] != raw:
            raise RomError('Paldean Tauros teaching requires the reviewed party checks')
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), 'Read Paldean Tauros teaching eligibility from its saved breed')
    from .native_paldean_wooper_teaching import authorize as authorize_wooper

    authorize_wooper(rom)


def _payload(project, start, prior_menu, prior_legal, *, bloodmoon=False, wooper=False):
    tag = tauros.routes(project.rom)['tag']
    flags, rows = _tables(project.adapter, bloodmoon=bloodmoon, wooper=wooper)
    parts = {}
    if bloodmoon:
        from .native_bloodmoon_ursaluna import routes

        bloodmoon_tag = routes(project.rom)['tag']
        bloodmoon_rows = _bloodmoon_legality_data(project.adapter)
        wooper_tag = None
        if wooper:
            from . import native_paldean_wooper_teaching as paldea

            egg = paldea.egg_owner(project.rom)
            if egg is None:
                raise RomError('Paldean Wooper teaching lacks its native Egg Move owner')
            wooper_tag = GBA_BASE + egg + 1
            wooper_rows = _form_legality_data(project.adapter, paldea.TM_MOVES, paldea.EGG_MOVES,
                                              dict(paldea.LEVEL_MOVES))
            parts['wooper_legal'] = lambda _: wooper_rows
        parts['tag'] = lambda _: _combined_tag(tag, bloodmoon_tag, wooper_tag)
        parts['bloodmoon_legal'] = lambda _: bloodmoon_rows

    def read_tag(at):
        return at.get('tag', tag)

    # Start with TM so its hook still identifies the full owned allocation.
    parts = {
        'tm': lambda at: _compatibility(read_tag(at), at['tm_rows'], GBA_BASE + TM + 8),
        'tutor': lambda at: _compatibility(read_tag(at), at['tutor_rows'], GBA_BASE + TUTOR + 8),
        'menu': lambda at: _menu(read_tag(at), at['gaps'], prior_menu, bloodmoon=bloodmoon, wooper=wooper),
        'legal': lambda at: _legality(read_tag(at), at['gaps'], prior_legal,
                                      bloodmoon_rows=at.get('bloodmoon_legal'), wooper_rows=at.get('wooper_legal')),
        'tm_rows': lambda _: flags['tm'], 'tutor_rows': lambda _: flags['tutor'],
        'gaps': lambda _: rows, **parts,
        'footer': lambda _: TRAILER.pack(WOOPER_MAGIC if wooper else BLOODMOON_MAGIC if bloodmoon else MAGIC,
                                         prior_menu, prior_legal),
    }
    offsets = {}
    offset = start
    dummy = dict.fromkeys(parts, start)
    for name, produce in parts.items():
        offsets[name] = offset
        size = len(produce(dummy))
        if size % 4:
            raise RomError('Paldean Tauros teaching component is misaligned')
        offset += size
    return offsets, b''.join(produce(offsets) for produce in parts.values())


def unwrap(project, menu, legal):
    from .native_paldean_wooper_teaching import egg_owner

    rom = project.rom
    egg = egg_owner(rom)
    if all(rom.read(site, len(raw)) == raw for site, raw in BEFORE.items()):
        if egg is not None:
            raise RomError('Paldean Wooper Egg Moves have no teaching owner')
        return menu, legal, []
    start = rom.pointer(TM + 4) - 1
    end = dict(rom.allocations).get(start, start)
    if end - start < TRAILER.size:
        raise RomError('Paldean Tauros teaching allocation is missing')
    signature, prior_menu, prior_legal = TRAILER.unpack(rom.read(end - TRAILER.size, TRAILER.size))
    if signature not in (MAGIC, BLOODMOON_MAGIC, WOOPER_MAGIC) or (egg is not None) != (signature == WOOPER_MAGIC):
        raise RomError('Saved form teaching signature differs')
    at, payload = _payload(project, GBA_BASE + start, prior_menu, prior_legal,
                           bloodmoon=signature != MAGIC, wooper=signature == WOOPER_MAGIC)
    if (end - start != len(payload) or rom.read(start, len(payload)) != payload
            or rom.read(TM, 8) != _hook(at['tm']) or rom.read(TUTOR, 8) != _hook(at['tutor'])
            or (menu, legal) != (at['menu'] - GBA_BASE, at['legal'] - GBA_BASE)):
        raise RomError('Paldean Tauros teaching dispatch differs')
    regions = [(start, payload)]
    if egg is not None:
        regions.append((egg, rom.read(egg, dict(rom.allocations)[egg] - egg)))
    return prior_menu - GBA_BASE, prior_legal - GBA_BASE, regions


def _write(project, layout, prior_menu, prior_legal, *, bloodmoon=False, wooper=False):
    from . import champions_md_learnsets as champions

    rom = project.rom
    size = len(_payload(project, GBA_BASE, prior_menu, prior_legal, bloodmoon=bloodmoon, wooper=wooper)[1])
    start = _allocate_best(rom, size, 0, len(rom.data))
    at, payload = _payload(project, GBA_BASE + start, prior_menu, prior_legal, bloodmoon=bloodmoon, wooper=wooper)
    rom.write(start, payload)
    rom.write(TM, _hook(at['tm']))
    rom.write(TUTOR, _hook(at['tutor']))
    rom.write_pointer(layout[0] + layout[1], at['menu'] - GBA_BASE + 1)
    rom.write_pointer(champions.LEGAL_FIELD, at['legal'] - GBA_BASE + 1)
    champions._owner(project, *layout)
    return {'runtime_bytes': size, 'addresses': at}


def install(project):
    from . import champions_md_learnsets as champions

    rom = project.rom
    authorize(rom)
    layout = champions._old_layout(rom)
    owner = champions._owner(project, *layout)
    if not owner.get('mapped') or any(rom.read(site, len(raw)) != raw for site, raw in BEFORE.items()):
        raise RomError('Paldean Tauros teaching needs the current unmodified M-A reminder')
    prior_menu, prior_legal = (GBA_BASE + owner[key] for key in ('menu', 'legal'))
    with rom.transaction('Give each saved Paldean Tauros breed its Champions teaching profile'):
        result = _write(project, layout, prior_menu, prior_legal)
    return result | {'new_pairs': sum(len(row['missing']) for row in profiles())}


def install_bloodmoon(project):
    from . import champions_md_learnsets as champions, native_bloodmoon_ursaluna as form

    rom = project.rom
    if not form.routes(rom):
        raise RomError('Bloodmoon teaching requires the saved form')
    form.check_teaching_moves(project)
    layout = champions._old_layout(rom)
    champions._owner(project, *layout)
    menu = rom.pointer(layout[0] + layout[1]) - 1
    legal = rom.pointer(champions.LEGAL_FIELD) - 1
    prior_menu, prior_legal, regions = unwrap(project, menu, legal)
    if not regions or regions[0][1][-TRAILER.size:-8] != MAGIC:
        raise RomError('Bloodmoon teaching needs the verified Paldean Tauros profiles')
    with rom.transaction('Teach Bloodmoon Ursaluna its Scarlet and Violet TM moves'):
        start, data = regions[0]
        rom.release(start, start + len(data))
        return _write(project, layout, GBA_BASE + prior_menu, GBA_BASE + prior_legal, bloodmoon=True)
