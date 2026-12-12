"""Thumb boot renderer for the losslessly packed original notice."""

from .rom import GBA_BASE
from .wind_abilities import _assemble, _call


ALLOC, FREE, LZ_WRAM = 0x08000B39, 0x08000B61, 0x082E7091
LOAD_PALETTE, PALETTE = 0x080A1939, 0x08DC3D54
CONTINUE = 0x0816CD6D
MASK_BYTES, WIDTH, PIXELS = 4800, 240, 38400


def load(first, packed_size, recipe_size, paint, tiles):
    # The native allocator gives one aligned arena for the packed stream,
    # its decoded recipe, and the temporary byte-per-pixel raster.
    return _assemble([
        ('h', 0xB5F0), ('ldr', 0, packed_size+recipe_size+PIXELS), *_call(ALLOC),
        ('h', 0x2800), ('b', 0, 'continue'), ('h', 0x0007, 0x0005),
        ('ldr', 6, first),
        ('label', 'fragment'), ('h', 0x0E71, 0x01F4, 0x09E4),
        ('ldr', 0, GBA_BASE), ('h', 0x1824, 0xCC40),
        ('label', 'copy'), ('h', 0xCC01, 0xC501, 0x3901), ('b', 1, 'copy'),
        ('h', 0x2E00), ('b', 1, 'fragment'),
        ('h', 0x0038, 0x0029, 0x002C), *_call(LZ_WRAM),
        ('ldr', 5, recipe_size), ('h', 0x1965, 0x0020, 0x0029), *_call(paint),
        ('h', 0x0028), *_call(tiles), ('h', 0x0038), *_call(FREE),
        ('ldr', 0, PALETTE), ('h', 0x2100, 0x2220), *_call(LOAD_PALETTE),
        ('label', 'continue'), ('h', 0xBCF0, 0xBC01, 0x4686),
        ('ldr', 3, CONTINUE), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ])


def paint():
    # r4 = white mask, r5 = row/phase cursor, r6 = output, r7 = corrections.
    # Stack words hold x, raster index, end of current flip list, palette pair.
    return _assemble([
        ('h', 0xB5F0, 0xB084, 0x0004, 0x000E),
        ('ldr', 0, MASK_BYTES), ('h', 0x1825, 0x8828, 0x1827, 0x3502, 0x2000, 0x9001),
        ('label', 'row'), ('h', 0x2000, 0x9000, 0x7828, 0x9003, 0x7868, 0x3502, 0x1828, 0x9002),
        ('label', 'pixel'), ('h', 0x9800, 0x9B02, 0x429D), ('b', 2, 'correction'),
        ('h', 0x7829, 0x4288), ('b', 1, 'correction'),
        ('h', 0x3501, 0x9903, 0x090A, 0x0709, 0x0E09, 0x4311, 0x9103),
        ('label', 'correction'), ('h', 0x9801, 0x8839, 0x4288), ('b', 1, 'white'),
        ('h', 0x8879, 0x3704), ('b', 14, 'store'),
        ('label', 'white'), ('h', 0x08C2, 0x5CA1, 0x0742, 0x0F52, 0x40D1, 0x07C9), ('b', 4, 'ink'),
        # The shadow is the white mask displaced one pixel down and right.
        ('h', 0x9A00, 0x2A00), ('b', 0, 'background'), ('h', 0x28F0), ('b', 3, 'background'),
        ('h', 0x38F1, 0x08C2, 0x5CA1, 0x0742, 0x0F52, 0x40D1, 0x07C9),
        ('b', 5, 'background'), ('h', 0x210B), ('b', 14, 'store'),
        ('label', 'ink'), ('h', 0x210C), ('b', 14, 'store'),
        ('label', 'background'), ('h', 0x9903, 0x9A00, 0x07D2), ('b', 5, 'even'),
        ('h', 0x0909), ('label', 'even'), ('h', 0x220F, 0x4011),
        ('label', 'store'), ('h', 0x7031, 0x3601, 0x9801, 0x3001, 0x9001, 0x9800, 0x3001, 0x9000,
                              0x2800 | WIDTH), ('b', 1, 'pixel'),
        ('h', 0x9801), ('ldr', 1, PIXELS), ('h', 0x4288), ('b', 1, 'row'),
        ('h', 0xB004, 0xBDF0),
    ])


def tiles():
    # Pack eight raster bytes into a native 4bpp tile row using word stores.
    # The native boot callback has already cleared the whole VRAM.
    return _assemble([
        ('h', 0xB5F0, 0xB081, 0x0004), ('ldr', 5, 0x06000000), ('ldr', 6, 0x00FF00FF),
        ('h', 0x27A0),
        ('label', 'row'), ('h', 0x002B, 0x221E, 0x9200),
        ('label', 'tile'), ('h', 0xCC03, 0x0902, 0x4310, 0x4030, 0x0A02, 0x4310, 0x0400, 0x0C00,
                             0x090A, 0x4311, 0x4031, 0x0A0A, 0x4311, 0x0409, 0x4308, 0x6018,
                             0x3320, 0x9A00, 0x3A01, 0x9200), ('b', 1, 'tile'),
        ('h', 0x3504, 0x3F01), ('b', 0, 'map'),
        ('h', 0x2007, 0x4207), ('b', 1, 'row'),
        ('ldr', 0, 928), ('h', 0x182D), ('b', 14, 'row'),
        # Each visible map row has 30 successive indices and two zero cells.
        ('label', 'map'), ('ldr', 0, 0x06005800), ('h', 0x2100, 0x2214),
        ('label', 'map_row'), ('h', 0x231E),
        ('label', 'cell'), ('h', 0x8001, 0x3101, 0x3002, 0x3B01), ('b', 1, 'cell'),
        ('h', 0x3004, 0x3A01), ('b', 1, 'map_row'),
        ('h', 0xB001, 0xBDF0),
    ])
