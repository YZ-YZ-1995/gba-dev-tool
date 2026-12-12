"""Give tagged Wooper the pinned Paldean machine and Egg Move profiles."""

from functools import lru_cache
from hashlib import sha256
import json
import struct

from . import gen9_assets, gen9_learnsets
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call, hook


SPECIES, STORAGE, TAG = 194, 0x2A, 0xB194
EGG_ENTRY = 0x703C8
EGG_BEFORE = bytes.fromhex('f0b5474680b48846')
SV_SOURCE = 'tools/learnset_helpers/porymoves_files/sv.json'
SV_SHA256 = '4ec94eb25adc33a07f070b310e00c4bf961756c53f48a869968017d26991e2a7'
LEVEL_MOVES = ((39, 1), (341, 1), (33, 4), (342, 8), (390, 12), (21, 16), (281, 21),
               (398, 24), (482, 28), (133, 32), (92, 36), (89, 40))
TM_MOVES = (36, 189, 182, 352, 67, 491, 972, 973, 263, 342, 523, 341, 317, 474, 203,
            240, 201, 91, 34, 214, 127, 398, 661, 156, 157, 759, 191, 390, 441, 164,
            664, 446, 57, 133, 270, 414, 56, 188, 89, 444, 938, 114, 92, 38, 482, 174)
EGG_MOVES = (491, 495, 246, 68, 174, 24, 114, 54, 105, 255, 254, 256)


@lru_cache(maxsize=1)
def _profile():
    source = (gen9_assets.SOURCE_ROOT / SV_SOURCE).read_bytes()
    if sha256(source).hexdigest() != SV_SHA256:
        raise RomError('Paldean Wooper SV move reference differs')
    return json.loads(source)['WOOPER_PALDEA']


def check_moves(project):
    profile = _profile()
    moves = dict(zip(profile['TMMoves'], TM_MOVES, strict=True))
    levels = [(row['Move'], row['Level']) for row in profile['LevelMoves']]
    if tuple(level for _, level in levels) != tuple(level for _, level in LEVEL_MOVES) or profile['TutorMoves']:
        raise RomError('Paldean Wooper SV level or tutor routes differ')
    for symbol, move in (*zip(profile['EggMoves'], EGG_MOVES, strict=True),
                         *zip((symbol for symbol, _ in levels), (move for move, _ in LEVEL_MOVES), strict=True)):
        if moves.setdefault(symbol, move) != move:
            raise RomError('Paldean Wooper move ID conflicts across routes')
    if gen9_learnsets.resolve_moves(project, set(moves), moves)['resolved'] != moves:
        raise RomError('Paldean Wooper move identities differ in the current ROM')


def tag_code():
    return _assemble([
        ('h', 0x8C01), ('ldr', 2, SPECIES), ('h', 0x4291), ('b', 1, 'ordinary'),
        ('h', 0x8D41), ('ldr', 2, TAG), ('h', 0x4291), ('b', 1, 'ordinary'),
        ('h', 0x2001, 0x4770), ('label', 'ordinary'), ('h', 0x2000, 0x4770),
    ])


def _egg_program(start):
    # shortcut: the reader uses a saved form tag, add parent-form inheritance when the native hatch route gains form selection.
    marker = tag_code()
    entry = [('h', 0xB530, 0x0004, 0x000D), *_call(start), ('h', 0x2800), ('b', 0, 'stock')]
    body = [
        ('h', 0x2000 | len(EGG_MOVES), 0x0002),
        ('label', 'copy'), ('h', 0x880B, 0x802B, 0x3102, 0x3502, 0x3A01), ('b', 1, 'copy'),
        ('h', 0xBD30), ('label', 'stock'), ('h', 0x0020, 0x0029, 0xBC30, 0xBC08, 0x469E),
        ('h', *struct.unpack('<4H', EGG_BEFORE)), ('ldr', 3, GBA_BASE + EGG_ENTRY + 9), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ]
    size = len(_assemble([*entry, ('ldr', 1, 0), *body]))
    return (marker + _assemble([*entry, ('ldr', 1, start + len(marker) + size), *body])
            + struct.pack(f'<{len(EGG_MOVES)}H', *EGG_MOVES))


def authorize(rom):
    if rom.source[EGG_ENTRY:EGG_ENTRY + 8] != EGG_BEFORE:
        raise RomError('Paldean Wooper requires the verified native Egg Move entry')
    if not rom._writable(EGG_ENTRY, EGG_ENTRY + 8):
        rom.authorize(EGG_ENTRY, EGG_ENTRY + 8, 'Read Paldean Wooper Egg Moves from its saved form')


def egg_owner(rom):
    entry = rom.read(EGG_ENTRY, 8)
    if entry == EGG_BEFORE:
        return None
    reader = rom.pointer(EGG_ENTRY + 4) - 1
    start = reader - len(tag_code())
    payload = _egg_program(GBA_BASE + start) if start >= 0 else b''
    if (start < 0 or start % 4 or entry != hook(reader) or (start, start + len(payload)) not in rom.allocations
            or rom.read(start, len(payload)) != payload):
        raise RomError('Paldean Wooper Egg Move owner differs')
    return start


def install(project):
    from . import champions_md_learnsets as champions, native_tauros_teaching as teaching

    rom = project.rom
    teaching.authorize(rom)
    check_moves(project)
    if egg_owner(rom) is not None:
        raise RomError('Paldean Wooper teaching is already installed')
    layout = champions._old_layout(rom)
    champions._owner(project, *layout)
    menu = rom.pointer(layout[0] + layout[1]) - 1
    legal = rom.pointer(champions.LEGAL_FIELD) - 1
    prior_menu, prior_legal, regions = teaching.unwrap(project, menu, legal)
    if len(regions) != 1 or regions[0][1][-teaching.TRAILER.size:-8] != teaching.BLOODMOON_MAGIC:
        raise RomError('Paldean Wooper teaching needs the verified Tauros and Bloodmoon owner')
    with rom.transaction('Add the native teaching profile for Paldean Wooper'):
        start = _allocate_best(rom, len(_egg_program(GBA_BASE)), 0, len(rom.data))
        rom.write(start, _egg_program(GBA_BASE + start))
        rom.write(EGG_ENTRY, hook(start + len(tag_code())))
        previous, data = regions[0]
        rom.release(previous, previous + len(data))
        result = teaching._write(project, layout, GBA_BASE + prior_menu, GBA_BASE + prior_legal,
                                 bloodmoon=True, wooper=True)
    return result | {'egg_reader': GBA_BASE + start + len(tag_code()) + 1,
                     'net_bytes': result['runtime_bytes'] + len(_egg_program(GBA_BASE)) - len(data)}
