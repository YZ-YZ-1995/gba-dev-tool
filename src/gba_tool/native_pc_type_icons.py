"""Add distinct type badges to the PC icons of legacy type forms sharing art."""

from hashlib import sha256
from pathlib import Path
import struct

from . import compressed_static_icons as codec
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


ARCEUS = (546, *range(875, 891))
SILVALLY = (826, 1044, 1045, 1046, 1049, 1054)
LEGACY_SPECIES = (*ARCEUS, *SILVALLY)
TYPE_IDS = (*range(9), *range(10, 18), 23)
BADGE_MAP = {546: 0, 826: 0, **{species: species - 873 for species in ARCEUS[1:]},
             **{species: species - 1039 for species in SILVALLY[1:]}}
PARTS = ('type_badges', 'type_lookup', 'type_paint', 'type_tiles', 'type_multi')
MULTI_SITE = 0xD081C
MULTI_BEFORE = bytes.fromhex('181c211c00220023')
NATIVE_BLIT = 0x08004435
BADGE_TILE = 3 * 32
BASIS = Path(__file__).with_name('data') / 'next87_pc_type_badges.bin'
SHA256 = '436f4840a2c2f0b8cbcee81210028cd562777d9684eacabd2e088a15eb7cd694'


def _badges():
    raw = BASIS.read_bytes()
    if len(raw) != 24 * 8 or sha256(raw).hexdigest() != SHA256:
        raise RomError('The original PC type badge artwork differs')
    return tuple(raw[index * 8:index * 8 + 8] for index in TYPE_IDS)


def _tile(bitmap):
    return b''.join(struct.pack('<I', sum((3 if row & (0x80 >> x) else 15) << (4 * x)
                                        for x in range(8))) for row in bitmap)


def expected_frames(rom, *, badges=True):
    from .native_pc_icon_repair import _frame, _native_row, _palette

    bitmaps = _badges() if badges else None
    stats = rom.pointer(0x1BC)
    ans = {}
    for species, badge in BADGE_MAP.items():
        kind = TYPE_IDS[badge]
        if rom.read(stats + 28 * species + 6, 2) != bytes((kind, kind)):
            raise RomError('A legacy PC icon has an unexpected native type')
        pointer, index = _native_row(rom, species)
        frame, palette = _frame(rom, pointer), _palette(rom, index)
        if any(frame[BADGE_TILE:BADGE_TILE + 32]) or palette[6:8] != b'\xff\x7f' or palette[30:32] != b'\x08\x21':
            raise RomError('A legacy PC icon lacks the exact transparent corner and badge colors')
        if bitmaps is not None:
            frame = frame[:BADGE_TILE] + _tile(bitmaps[badge]) + frame[BADGE_TILE + 32:]
        ans[species, 0] = frame, palette
    return ans


def _lookup(badges):
    # The existing cache key is the true legacy species. Unlisted forms use native pixels.
    return _assemble([
        ('ldr', 1, 546), ('h', 0x4288), ('b', 0, 'normal'),
        ('ldr', 1, 826), ('h', 0x4288), ('b', 0, 'normal'),
        ('ldr', 1, 875), ('h', 0x1A42, 0x2A0F), ('b', 8, 'silvally'),
        ('h', 0x1C90), ('b', 14, 'found'),
        ('label', 'silvally'), ('ldr', 1, 1044), ('h', 0x1A42, 0x2A0A), ('b', 8, 'stock'),
        ('ldr', 1, 0x427), ('h', 0x40D1, 0x07C9), ('b', 0, 'stock'),
        ('h', 0x1D50), ('b', 14, 'found'),
        ('label', 'normal'), ('h', 0x2000),
        ('label', 'found'), ('h', 0x00C0), ('ldr', 1, badges), ('h', 0x1840, 0x4770),
        ('label', 'stock'), ('h', 0x2000, 0x4770),
    ])


def _paint():
    # r0 is the 4bpp tile destination in OBJ VRAM or the blitter's aligned frame.
    return _assemble([
        ('h', 0xB530, 0x2408),
        ('label', 'row'), ('h', 0x780A, 0x3101, 0x2300, 0x2508),
        ('label', 'pixel'), ('h', 0x011B, 0x0852), ('b', 2, 'light'),
        ('h', 0x330F), ('b', 14, 'ink'), ('label', 'light'), ('h', 0x3303),
        ('label', 'ink'), ('h', 0x3D01), ('b', 1, 'pixel'),
        ('h', 0x6003, 0x3004, 0x3C01), ('b', 1, 'row'), ('h', 0xBD30),
    ])


def _tiles(lookup, paint, copy, fallback):
    # Only after the stock icon copy has written the whole 32x32 frame, draw its spare tile.
    return _assemble([
        ('h', 0xB563), *_call(lookup), ('h', 0x2800), ('b', 0, 'stock'),
        ('h', 0x0005, 0x9800, 0x9901), *_call(0x080D3020), ('h', 0x0161),
        ('ldr', 2, 0x06010000), ('h', 0x188E, 0x0031), ('ldr', 2, 0x04000080), *_call(copy),
        ('h', 0x0030, 0x3000 | BADGE_TILE, 0x0029), *_call(paint),
        ('h', 0xB002, 0xBC60, 0xB001), *_jump(0x080CC1C8),
        ('label', 'stock'), ('h', 0xBC63, 0xB001), ('ldr', 3, fallback | 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _multi(lookup, paint):
    # The native call has 7 stack arguments. Give the marked case one aligned
    # 32x32 frame, call the same low-level blitter, and release it before returning.
    return _assemble([
        ('h', 0xB578, 0x0028), *_call(lookup), ('h', 0x2800), ('b', 0, 'stock'),
        ('h', 0x0005, 0xB0FF, 0xB088, 0xAE07, 0x0020, 0x0031, 0x0E42, 0x2A06),
        ('b', 1, 'raw'), ('h', 0xDF11), ('b', 14, 'badge'),
        ('label', 'raw'), ('h', 0x2280, 0xDF0C),
        ('label', 'badge'), ('h', 0x0030, 0x3000 | BADGE_TILE, 0x0029), *_call(paint),
        ('h', 0xAC8C, 0x466D, 0xCC07, 0xC507, 0xCC07, 0xC507, 0xCC01, 0xC501,
         0x9887, 0x0031, 0x2200, 0x2300),
        ('ldr', 4, NATIVE_BLIT), ('bl', 'blit'),
        ('h', 0xB07F, 0xB008, 0xBC78, 0xB001), *_jump(0x080D0828),
        ('label', 'stock'), ('h', 0xBC78, 0xB001, 0x1C18, 0x1C21, 0x2200, 0x2300), *_jump(0x080D0824),
        ('label', 'call'), ('h', 0x4718), ('label', 'blit'), ('h', 0x4720),
    ])


def programs(at, copy, fallback):
    badges, lookup, paint, _, _ = (at[name] for name in PARTS)
    return dict(zip(PARTS, (b''.join(_badges()), _lookup(badges), _paint(),
                           _tiles(lookup, paint, copy, fallback), _multi(lookup, paint)), strict=True))


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[MULTI_SITE:MULTI_SITE + 8] != MULTI_BEFORE:
        raise RomError('PC type badges need the verified native multi-select caller')
    if not rom._writable(MULTI_SITE, MULTI_SITE + 8):
        rom.authorize(MULTI_SITE, MULTI_SITE + 8, 'Draw type marks in the native PC multi-select preview')


def hook(at):
    return codec._jump(at - GBA_BASE)
