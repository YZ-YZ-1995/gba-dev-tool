"""Reuse the native party icon creator for tagged Squawkabilly and Tauros."""

from hashlib import sha256
import struct

from . import compressed_static_icons as static, gen9_assets, native_oinkologne_visuals as visuals
from . import native_squawkabilly_plumage as squawk, native_tauros_form as tauros
from .dragonize import _allocate_best
from .resources import decode_indexed_png, encode_4bpp_tiles, encode_bgr555_palette
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _jump, hook


CALLER = 0x1B5A00
BEFORE = bytes.fromhex('011c0096201c3a1c0123')
MAGIC = b'TAGPCN1\0'
GROUPS_MAGIC = b'TAGPCN2\0'
TAUROS_CONTRAST_MAGIC = b'TAGPCN3\0'
DIRECTORY = struct.Struct('<2I')
ROW = struct.Struct('<2I')
ASSETS = (
    ('ue56-upstream', 'squawkabilly/blue', 0, 'a58d0028f3a6d4d14bbe7e6b70b942483bafa495661c04b209797d41cd292449'),
    ('ue56-upstream', 'squawkabilly/yellow', 1, '9465eb98f517bfa72172717e23b384b5931167abd06a77700519ceef262b0f54'),
    ('ue56-upstream', 'squawkabilly/white', 0, 'e516afad199119470cfaadfb5eff29a5c84f9e269df44d9b7f5bb95f0675b19b'),
    ('ue56-extra-icons', 'tauros/paldea_combat', 0, '541493f87337b801b2d8af794aa592802ddd34a349d82cc2a11a268551ca7f0b'),
    ('ue56-extra-icons', 'tauros/paldea_blaze', 0, 'be2c78b8ec9d67d483e940b7375fc2132ce76c4ab21ef8cd12e9d5dd60e418f3'),
    ('ue56-extra-icons', 'tauros/paldea_aqua', 0, 'b936727268b6c647459bad6f0d07fa496b8396a61401dc375e3bd5c15cd3fa88'),
)


def _tauros_contrast(pixels, breed):
    # Lighten the Combat breed and emphasize the existing flame and water accents.
    if breed == 'tauros/paldea_aqua':
        pixels = [list(row) for row in pixels]
        for y, x in ((21, 18), (22, 16), (23, 14)):
            if pixels[y][x] != 12 or not all((pixels[y - 1][x], pixels[y][x - 1], pixels[y][x + 1])):
                raise RomError('The pinned Aqua Breed accent geometry differs')
            pixels[y - 1][x] = pixels[y][x - 1] = 8
            pixels[y][x + 1] = 12
        return pixels
    old, new = (1, 2) if breed == 'tauros/paldea_combat' else (6, 7)
    return [[new if ink == old else ink for ink in row] for row in pixels]


def assets(rom, definitions=ASSETS, *, tauros_contrast=False):
    result = []
    for folder, species, index, digest in definitions:
        source = gen9_assets.ROOT / 'references' / folder / 'graphics/pokemon' / species / 'icon.png'
        raw = source.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise RomError(f'The pinned {species} icon differs')
        pixels, colors = decode_indexed_png(raw)
        if len(pixels) != 64 or any(len(line) != 32 for line in pixels):
            raise RomError(f'The native {species} icon geometry differs')
        native = rom.read(rom.pointer(visuals.PALETTES + 8 * index), 32)
        palette = encode_bgr555_palette(colors)
        frame_pixels = pixels[:32]
        if tauros_contrast and species.startswith('tauros/paldea_'):
            frame_pixels = _tauros_contrast(frame_pixels, species)
        used = {value for line in frame_pixels for value in line} - {0}
        if any(palette[2*x:2*x + 2] != native[2*x:2*x + 2] for x in used):
            raise RomError(f'The native {species} icon palette differs')
        frame = encode_4bpp_tiles(frame_pixels)
        result.append((frame, index, static.compress_frame(frame)))
    return tuple(result)


def _caller():
    # Pending icon flags still begin with the original Deoxys bit. r5 is the actual party record.
    return _assemble([
        ('h', 0x0001, 0x0032), ('ldr', 3, squawk.SPECIES), ('h', 0x429C), ('b', 0, 'squawk'),
        ('h', 0x2C00 | tauros.SPECIES), ('b', 1, 'native'),
        ('h', 0x8D68), ('ldr', 3, tauros.TAG_PREFIX + 1), ('h', 0x1AC0, 0x2802), ('b', 8, 'native'),
        ('h', 0x3004), ('b', 14, 'tag'),
        ('label', 'squawk'), ('h', 0x8D68), ('ldr', 3, squawk.TAG + 1),
        ('h', 0x1AC0, 0x2802), ('b', 8, 'native'), ('h', 0x3001),
        ('label', 'tag'), ('h', 0x0040, 0x4302),
        ('label', 'native'), ('h', 0x9200, 0x0020, 0x003A, 0x2301),
        *_jump(GBA_BASE + CALLER + len(BEFORE)),
    ])


def _palette(fallback, rows):
    original_tail = GBA_BASE + visuals.PALETTE + len(visuals.BEFORE[visuals.PALETTE])
    return _assemble([
        ('h', 0x0868, 0x3801, 0x2805), ('b', 8, 'native'),
        ('h', 0x2802), ('b', 8, 'tauros'), ('ldr', 3, squawk.SPECIES), ('b', 14, 'match'),
        ('label', 'tauros'), ('h', 0x2300 | tauros.SPECIES),
        ('label', 'match'), ('h', 0x429C), ('b', 1, 'native'),
        ('ldr', 1, rows), ('h', 0x00C0, 0x1809, 0x6808, 0x9007, 0x6848),
        ('ldr', 5, 0xDAC0), ('h', 0x1829, 0xA80B, 0x8001), *_jump(original_tail),
        ('label', 'native'), ('ldr', 3, fallback | 1), ('h', 0x4718),
    ])


def _palette_entry(fallback, rows, *, magic=MAGIC):
    return _palette(fallback, rows) + magic + DIRECTORY.pack(fallback, rows)


def _own(rom, at, code):
    return at % 4 == 0 and (at, at + len(code)) in rom.allocations and rom.read(at, len(code)) == code


def _green_icon_row(rom):
    cell = rom.pointer(0xD3048) + 4 * squawk.SPECIES
    pointer, = struct.unpack('<I', rom.read(cell, 4))
    static.asset(rom, squawk.SPECIES, pointer, cell)
    palette = rom.read(rom.pointer(0x13C) + squawk.SPECIES, 1)[0]
    if palette > 5:
        raise RomError('Native Squawkabilly icon palette index differs')
    return ROW.pack(pointer, palette)


def _owner(rom):
    if rom.read(CALLER, len(BEFORE)) == BEFORE:
        return None
    if squawk.STORAGE != tauros.TAG_AT or tauros.TAG_AT != 42 or static.runtime(rom) is None:
        raise RomError('The saved party icon record field or static decoder differs')
    from .native_tatsugiri_party_icons import native_fallbacks

    previous = native_fallbacks(rom)
    caller = previous[0] if previous else rom.pointer(CALLER + 4) - 1
    palette = previous[1] if previous else rom.pointer(visuals.PALETTE + 4) - 1
    directory = palette + len(_palette(0, 0))
    magic = rom.read(directory, len(MAGIC))
    if magic not in (MAGIC, GROUPS_MAGIC, TAUROS_CONTRAST_MAGIC):
        raise RomError('The tagged party icon directory differs')
    fallback, rows = DIRECTORY.unpack(rom.read(directory + len(MAGIC), DIRECTORY.size))
    if (not _own(rom, caller, _caller())
            or not previous and rom.read(CALLER, len(BEFORE)) != hook(caller) + b'\xc0\x46'
            or not _own(rom, palette, _palette_entry(fallback, rows, magic=magic))
            or not previous and rom.read(visuals.PALETTE, len(visuals.BEFORE[visuals.PALETTE])) != visuals._entry_hook(visuals.PALETTE, palette)
            or (rows - GBA_BASE, rows - GBA_BASE + ROW.size * len(ASSETS)) not in rom.allocations):
        raise RomError('The tagged party icon readers differ')
    canonical = {0: _green_icon_row(rom), 2: rom.read(rows - GBA_BASE + ROW.size, ROW.size)} if magic != MAGIC else {}
    for i, (_, index, code) in enumerate(assets(rom, tauros_contrast=magic == TAUROS_CONTRAST_MAGIC)):
        row = rom.read(rows - GBA_BASE + ROW.size * i, ROW.size)
        if i in canonical:
            if row != canonical[i]:
                raise RomError('Squawkabilly legacy tag selects the wrong canonical icon')
            continue
        pointer, current_index = ROW.unpack(row)
        if current_index != index or not _own(rom, pointer - static.MIRROR_BASE, code):
            raise RomError('The tagged party icons or palettes differ')
    return fallback - GBA_BASE, rows


def active_palette_fallback(rom):
    owned = _owner(rom)
    return owned[0] if owned else None


def icon_rows(rom):
    owned = _owner(rom)
    if owned is None:
        raise RomError('The tagged party icon rows are absent')
    return owned[1]


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[CALLER:CALLER + len(BEFORE)] != BEFORE:
        raise RomError('The tagged party icons need the verified native party caller')
    if not rom._writable(CALLER, CALLER + len(BEFORE)):
        rom.authorize(CALLER, CALLER + len(BEFORE), 'Native saved form party icons')


def install_groups(project):
    from .native_squawkabilly_art import _release_unused
    from .native_tatsugiri_party_icons import native_fallbacks

    rom = project.rom
    row_at = icon_rows(rom) - GBA_BASE
    previous = native_fallbacks(rom)
    palette = previous[1] if previous else rom.pointer(visuals.PALETTE + 4) - 1
    directory = palette + len(_palette(0, 0))
    if rom.read(directory, len(MAGIC)) != MAGIC:
        raise RomError('Canonical Squawkabilly icons require the original plumage rows')
    yellow = rom.read(row_at + ROW.size, ROW.size)
    release = [ROW.unpack(rom.read(row_at + index * ROW.size, ROW.size))[0] for index in (0, 2)]
    with rom.transaction('Reuse canonical Squawkabilly icons in party and PC menus'):
        rom.write(row_at, _green_icon_row(rom))
        rom.write(row_at + 2 * ROW.size, yellow)
        rom.write(directory, GROUPS_MAGIC)
        _owner(rom)
        recovery = _release_unused(rom, release)
    return {'rows': row_at, **recovery}


def install_tauros_contrast(rom):
    from .native_tatsugiri_party_icons import native_fallbacks

    rows = icon_rows(rom) - GBA_BASE
    previous = native_fallbacks(rom)
    palette = previous[1] if previous else rom.pointer(visuals.PALETTE + 4) - 1
    directory = palette + len(_palette(0, 0))
    if rom.read(directory, len(GROUPS_MAGIC)) != GROUPS_MAGIC:
        raise RomError('Tauros contrast requires the verified canonical party icon rows')
    original = assets(rom)[3:]
    revised = assets(rom, tauros_contrast=True)[3:]
    with rom.transaction('Improve contrast on the three Paldean Tauros icons'):
        for i, ((_, index, before), (_, new_index, after)) in enumerate(zip(original, revised, strict=True), 3):
            pointer, row_index = ROW.unpack(rom.read(rows + i * ROW.size, ROW.size))
            at = pointer - static.MIRROR_BASE
            if index != row_index or index != new_index or len(before) != len(after) or not _own(rom, at, before):
                raise RomError('The revised Tauros icon must fit its exact existing allocation')
            rom.write(at, after)
        rom.write(directory, TAUROS_CONTRAST_MAGIC)
        if icon_rows(rom) != GBA_BASE + rows:
            raise RomError('The revised Tauros icons did not read back')
    return {'icons': len(revised), 'allocated_bytes': 0}


def install(project):
    from . import native_ogerpon_mask_art as battle

    rom = project.rom
    authorize(rom)
    visuals.authorize(rom)
    if active_palette_fallback(rom) is not None or not visuals._owner(rom, battle._owner(rom)['lookup']):
        raise RomError('The tagged party icons need the existing female Oinkologne icon owner')
    fallback = GBA_BASE + rom.pointer(visuals.PALETTE + 4) - 1
    pinned = assets(rom)
    payloads = sum(len(code) for _, _, code in pinned)
    caller = _caller()
    with rom.transaction('Show tagged Squawkabilly and Tauros in the native party menus'):
        cache = {}
        records = []
        for _, index, code in sorted(pinned, key=lambda entry: len(entry[2]), reverse=True):
            if code not in cache:
                at = _allocate_best(rom, len(code), 0, len(rom.data))
                rom.write(at, code)
                cache[code] = static.MIRROR_BASE + at
        for _, index, code in pinned:
            records.append(ROW.pack(cache[code], index))
        rows = b''.join(records)
        row_at = _allocate_best(rom, len(rows), 0, len(rom.data))
        rom.write(row_at, rows)
        palette = _palette_entry(fallback, GBA_BASE + row_at)
        palette_at = _allocate_best(rom, len(palette), 0, len(rom.data))
        rom.write(palette_at, palette)
        caller_at = _allocate_best(rom, len(caller), 0, len(rom.data))
        rom.write(caller_at, caller)
        rom.write(visuals.PALETTE, visuals._entry_hook(visuals.PALETTE, palette_at))
        rom.write(CALLER, hook(caller_at) + b'\xc0\x46')
        assert active_palette_fallback(rom) == fallback - GBA_BASE
    return {'forms': len(pinned), 'icon_payload_bytes': payloads,
            'runtime_bytes': len(caller) + len(rows) + len(palette)}
