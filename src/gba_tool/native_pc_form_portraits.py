"""Display installed saved-form artwork in the PC's 64×64 preview."""

import struct

from . import native_ogerpon_mask_art as art
from . import native_squawkabilly_art as feathers, native_squawkabilly_plumage as squawk
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook
from .validation import rom_proof


COLLECT, DRAW = 0xCEC00, 0xCA480
BEFORE = {COLLECT: bytes.fromhex('f0b557464e464546'),
          DRAW: bytes.fromhex('144a88180068144c')}
FRONT_TABLE = 0xCA4CC
DEPENDENCIES = ((0xCEC08, 0xCEE26), (0xCA44C, DRAW), (DRAW + 8, FRONT_TABLE), (FRONT_TABLE + 4, 0xCA4FA))
STATE = 0x02039D08
PALETTE, SPECIES = 0xCDC, 0xCE4
PALETTE_BUFFER, PICTURE_BUFFER = 0x2244, 0x22C4
ROW_FLAG = 0x80000000
LEGACY = 'feather_colors'
RECOLOR = (4, 5, 7)


def _collect(select):
    # Wrap the complete original collector. Its known mode 0/1 inputs hold a
    # real party/box record, while mode 2 clears the display and has no record.
    return _assemble([
        ('h', 0xB530, 0x0004, 0x000D), ('bl', 'native'),
        ('h', 0x2D01), ('b', 8, 'done'),
        ('ldr', 5, STATE), ('h', 0x682D), ('ldr', 1, SPECIES), ('h', 0x5A69, 0x2900),
        ('b', 0, 'done'), ('h', 0x0020), *_call(select), ('h', 0x2800), ('b', 0, 'done'),
        # Match the native PID/OT shiny rule. The owned artwork rows are aligned,
        # so the low bit carries the palette choice and the top bit marks a row.
        ('h', 0x6821, 0x6862, 0x4051, 0x0C0A, 0x4051, 0x0409, 0x0C09, 0x2907),
        ('b', 8, 'normal'), ('h', 0x3001),
        ('label', 'normal'), ('ldr', 2, ROW_FLAG), ('h', 0x4310, 0x8D61),
        # Reserve two top bits for the exact blue/white legacy tags. Yellow
        # and all other forms continue to use their selected palette verbatim.
        ('ldr', 3, squawk.TAG + 1), ('h', 0x1AC9, 0x2902), ('b', 8, 'cache'),
        ('h', 0x07CB), ('b', 4, 'cache'), ('h', 0x8C23), ('ldr', 2, squawk.SPECIES),
        ('h', 0x4293), ('b', 1, 'cache'), ('h', 0x3102, 0x0709, 0x4308),
        ('label', 'cache'), ('ldr', 1, PALETTE), ('h', 0x5068),
        ('label', 'done'), ('h', 0xBD30),
        ('label', 'native'), ('h', 0xB5F0, 0x4657, 0x464E, 0x4645),
        ('ldr', 3, GBA_BASE + COLLECT + 9), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _draw(decompress, legacy):
    # The original loader has filled the native picture buffer. A palette-only
    # variant leaves those pixels in place. An alternate front descriptor fills
    # those same slots, using the installed chunk decoder without a second frame.
    return _assemble([
        ('ldr', 2, PALETTE), ('h', 0x1888, 0x6800, 0x2800), ('b', 5, 'load'),
        ('h', 0x0042, 0x0F92, 0x2A00), ('b', 1, 'feathers'),
        ('h', 0x07C2, 0x0040, 0x0880, 0x0040, 0x2A00), ('b', 1, 'shiny'),
        ('h', 0x6884), ('b', 14, 'picture'),
        ('label', 'shiny'), ('h', 0x68C4),
        ('label', 'picture'), ('h', 0x6800, 0x2800), ('b', 0, 'palette'),
        ('h', 0x1949, 0x2200), *_call(decompress),
        ('label', 'palette'), ('h', 0x0020, 0x6831),
        ('label', 'load'), ('ldr', 4, PALETTE_BUFFER), *_jump(GBA_BASE + DRAW + 8),
        ('label', 'feathers'), ('ldr', 3, legacy | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _recolor(blue, white):
    # Both old feather tags share their fallback picture. Decompress the
    # selected normal or shiny palette, then change only the three feather inks.
    blue_inks, white_inks = ((colors[0] | colors[1] << 16, colors[2]) for colors in (blue, white))
    return _assemble([
        ('h', 0x07C3, 0x00C0, 0x0900, 0x0040, 0x2B00), ('b', 1, 'shiny'),
        ('h', 0x6880), ('b', 14, 'load'),
        ('label', 'shiny'), ('h', 0x68C0),
        ('label', 'load'), ('ldr', 4, PALETTE_BUFFER), ('h', 0x1909, 0xB406),
        *_call(art.LZ_WORK_RAM), ('h', 0xBC05, 0x2A01), ('b', 1, 'white'),
        ('ldr', 1, blue_inks[0]), ('h', 0x6081), ('ldr', 1, blue_inks[1]), ('b', 14, 'finish'),
        ('label', 'white'), ('ldr', 1, white_inks[0]), ('h', 0x6081), ('ldr', 1, white_inks[1]),
        ('label', 'finish'), ('h', 0x81C1), *_jump(GBA_BASE + DRAW + 14),
        ('label', 'call'), ('h', 0x4718),
    ])


def _feather_colors(rom, installed):
    allocations = dict(rom.allocations)
    expected = feathers.palettes()
    rows = installed.get('squawk_rows')
    if rows is None:
        raise RomError('PC form portraits require the verified legacy Squawkabilly palette rows')
    rows -= GBA_BASE
    colors = []
    for index in (0, 1, 4, 5):
        front, _, normal, shiny = art.ROW.unpack(rom.read(rows + index * art.ROW.size, art.ROW.size))
        if front or normal != shiny:
            raise RomError('A legacy Squawkabilly portrait is not palette-only')
        original = art._allocated_stream(rom, allocations, normal, 32)
        old, new = (struct.unpack('<16H', palette) for palette in (original, expected[index]))
        if tuple(i for i, (a, b) in enumerate(zip(old, new)) if a != b) != RECOLOR:
            raise RomError('The pinned legacy feather colors do not match their saved base palette')
        colors.append(tuple(new[i] for i in RECOLOR))
    if colors[0] != colors[1] or colors[2] != colors[3]:
        raise RomError('Legacy feather recolor differs by shininess')
    return colors[0], colors[2]


def _programs(rom, legacy=0):
    if (rom.read(FRONT_TABLE, 4) != rom.read(0x128, 4)
            or any(rom.read(a, b - a) != rom.source[a:b] for a, b in DEPENDENCIES)):
        raise RomError('The native PC portrait collector or upload path differs')
    installed = art._owner(rom)
    return {COLLECT: _collect(installed.get('selection', installed['lookup'])),
            DRAW: _draw(installed['decompress'], legacy) + struct.pack('<I', legacy),
            LEGACY: _recolor(*_feather_colors(rom, installed))}


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[site:site + len(raw)] != raw for site, raw in BEFORE.items())):
        raise RomError('PC form portraits require the verified native storage screen')
    for site, raw in BEFORE.items():
        if not rom._writable(site, site + len(raw)):
            rom.authorize(site, site + len(raw), 'Native PC selected form portrait')


@rom_proof
def _owner(rom):
    if all(rom.read(site, len(raw)) == raw for site, raw in BEFORE.items()):
        return None
    legacy = rom.pointer(rom.pointer(DRAW + 4) - 1 + len(_draw(0, 0)))
    result = {}
    for site, code in _programs(rom, GBA_BASE + legacy).items():
        at = legacy if site == LEGACY else rom.pointer(site + 4) - 1
        if (at % 4 or (at, at + len(code)) not in rom.allocations
                or rom.read(at, len(code)) != code or site in BEFORE and rom.read(site, 8) != hook(at)):
            raise RomError('The installed PC form portrait reader differs')
        result[site] = at
    return result


def validate(project):
    try:
        _owner(project.rom)
    except (RomError, ValueError, IndexError) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if _owner(rom) is not None:
        raise RomError('PC form portrait readers are already installed')
    prototypes = _programs(rom)
    with rom.transaction('Show selected saved Pokémon forms in the large PC portrait'):
        locations = {site: _allocate_best(rom, len(code), 0, len(rom.source))
                     for site, code in sorted(prototypes.items(), key=lambda entry: len(entry[1]), reverse=True)}
        programs = _programs(rom, GBA_BASE + locations[LEGACY])
        for site, code in programs.items():
            at = locations[site]
            rom.write(at, code)
            if site in BEFORE:
                rom.write(site, hook(at))
        if _owner(rom) is None:
            raise RomError('The PC form portrait reader did not read back')
    return {'code_bytes': sum(map(len, programs.values())), 'sites': list(BEFORE),
            'art_bytes': 0}
