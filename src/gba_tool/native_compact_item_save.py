"""Migrate each selected native save sector into the compact item layout."""

from hashlib import sha256
import struct

from . import item_numbering, native_item_scope
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


DATA_END, LOGICAL, CHECKSUM, COUNTER = 0xFF0, 0xFF4, 0xFF6, 0xFFC
LOCATIONS, EXTRA, CURSOR = 0x03006220, 0x0203CF64, 0x02024064
SB1, SB2, STORAGE = 0x03005D8C, 0x03005D90, 0x03005D94
STOCK_CRC, GET_BOX, SET_BOX = 0x0806F929, 0x0806A675, 0x0806AD9D
WRITE_NORMAL, WRITE_REPLACEMENT = 0x1258438, 0x14A3904
VERIFY = (0x152F0C, 0x152FA8)
COPY_GATE, COPY_INIT, COPY_COLLECT, COPY_FINISH = (0x152E14, 0x1258464, 0x12584DC, 0x12584CC)
FINISH_MIGRATE_LITERAL = 24
SAVED_POSITION = 0x12584B4
HOOKS = {
    WRITE_NORMAL: '65311508', WRITE_REPLACEMENT: '65311508',
    VERIFY[0]: '00f02af90004020c', VERIFY[1]: '00f0dcf80004020c', COPY_GATE: '45842509',
    COPY_INIT: '364c83b06370a370', COPY_COLLECT: 'dd001f4b5b199846',
    COPY_FINISH: '012003b03cbc9046', SAVED_POSITION: '8088',
}
BEFORE = {offset: bytes.fromhex(raw) for offset, raw in HOOKS.items()}

FIRST, LAST = 800, native_item_scope.LAST_ITEM
MAP = struct.pack('<388H', *(item_numbering.MOVED.get(item, item) if item in native_item_scope.KEPT else 0
                            for item in range(FIRST, LAST + 1)), 0)
# This tag identifies the exact legacy-to-compact map. Payload CRC plus the
# section number and counter distinguish interrupted or damaged modern saves.
VERSION = 0x8000 | (int.from_bytes(sha256(MAP).digest()[:2], 'little') & 0x7FFF)
SIZES = (3884, 3968, 3968, 3968, 3848, 3968, 3968, 3968, 3968, 3968, 3968, 3968, 3968, 2000)
SIZE_AT = 0x5CDC00

PLAIN, PC, BAG, BOX = range(4)
# Low bit distinguishes pointer globals from fixed expanded save addresses.
RANGES = (
    (SB1 | 1, 0x496, 1, 2, PLAIN), (SB2 | 1, 0xE12, 3, 2, PLAIN),
    (SB1 | 1, 0x498, 50, 4, PC),
    (0x0203D030, 0, 100, 4, BAG), (0x0203D1C0, 0, 50, 4, BAG),
    (0x0203D288, 0, 32, 4, BAG), (0x0203D308, 0, 130, 4, BAG),
    (0x0203D510, 0, 50, 4, BAG),
    (SB1 | 1, 0x238, 6, 100, BOX), (SB1 | 1, 0x3030, 2, 0x8C, BOX),
    (STORAGE | 1, 4, 14 * 30, 80, BOX),
    (0x0203D5E0, 0, 1, 100, BOX), (0x0203D644, 0, 1, 100, BOX), (0x0203D800, 0, 1, 100, BOX),
)
FACILITIES = ((0x64C, 4, 58, 0x08164F71),
              *((0x738 + i * 0xEC, 4, 58, 0x08164F71) for i in range(5)),
              (0xBEC, 3, 46, 0x08165329))
GIFT_SCRIPT, GIFT_CRC = 0x3730, 0x3728


def _jump(reg, address):
    return [('ldr', reg, address | 1), ('h', 0x4700 | reg << 3)]


def _continue(reg, address):
    return struct.pack('<HHI', 0x4800 | reg << 8, 0x4700 | reg << 3, address | 1)


def _tag():
    return _assemble([
        ('h', 0xB510, 0x0004), ('ldr', 1, DATA_END), *_call(STOCK_CRC),
        ('ldr', 1, LOGICAL), ('h', 0x5A61, 0x4048), ('ldr', 1, COUNTER),
        ('h', 0x5861, 0x4048, 0x0C09, 0x4048, 0x0400, 0x0C00),
        ('ldr', 1, VERSION << 16), ('h', 0x4308, 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def _writer(tag):
    # Preserve the stock checksum field. Both owners call here after filling
    # the payload and counter, before any Flash erase or signature write.
    return _assemble([
        ('h', 0xB510, 0x0004), *_call(tag), ('ldr', 1, DATA_END),
        ('h', 0x5060, 0x2001, 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def _verifier(tag):
    return _assemble([
        ('h', 0xB530, 0x0004), ('ldr', 1, DATA_END), ('h', 0x5865, 0x2D00), ('b', 0, 'okay'),
        *_call(tag), ('h', 0x42A8), ('b', 0, 'okay'),
        ('ldr', 1, CHECKSUM), ('h', 0x5A60, 0x2101, 0x4048, 0xBD30),
        ('label', 'okay'), ('h', 0x2001, 0xBD30), ('label', 'call'), ('h', 0x4718),
    ])


def _legacy_sector():
    # r0 item field address, r1 selected legacy bits. Locate the exact field
    # in the primary pointer table or the existing disjoint extra stream.
    return _assemble([
        ('h', 0xB5F0, 0x0005, 0x000C), ('ldr', 6, LOCATIONS), ('ldr', 7, EXTRA),
        ('label', 'section'), ('h', 0x2C00), ('b', 0, 'none'),
        ('h', 0x6830, 0x6871, 0x1A2A, 0x428A), ('b', 3, 'matched'),
        ('ldr', 0, DATA_END), ('h', 0x1A41, 0x1BEA, 0x428A), ('b', 3, 'matched'),
        ('h', 0x187F, 0x3608, 0x0864), ('b', 14, 'section'),
        ('label', 'none'), ('h', 0x2000, 0xBDF0),
        ('label', 'matched'), ('h', 0x2001, 0x4020, 0xBDF0),
    ])


def _translate(table):
    return _assemble([
        ('ldr', 1, FIRST), ('h', 0x1A42), ('ldr', 1, LAST - FIRST), ('h', 0x428A), ('b', 8, 'done'),
        ('ldr', 1, table), ('h', 0x0052, 0x5A88), ('label', 'done'), ('h', 0x4770),
    ])


def _ranges(directory, sector, translate):
    # r4 selected mask, r5 row, r6 remaining count, r7 descriptor. For BoxMon
    # determine the sector by the real held field, then use the native API.
    return _assemble([
        ('h', 0xB5F0, 0xB082, 0x0004), ('ldr', 7, directory),
        ('label', 'range'), ('h', 0x683D, 0x2D00), ('b', 0, 'done'),
        ('h', 0x0868), ('b', 2, 'pointer'), ('b', 14, 'base'),
        ('label', 'pointer'), ('h', 0x3D01, 0x682D),
        ('label', 'base'), ('h', 0x88B8, 0x182D, 0x88FE),
        ('label', 'slot'), ('h', 0x8978, 0x2803), ('b', 0, 'box'),
        ('h', 0x0028, 0x0021), *_call(sector), ('h', 0x2800), ('b', 0, 'advance'),
        ('h', 0x8828, 0x9000), *_call(translate), ('h', 0x9900, 0x4288), ('b', 0, 'advance'),
        ('h', 0x8028, 0x2800), ('b', 1, 'advance'),
        ('h', 0x8979, 0x2900), ('b', 0, 'advance'), ('h', 0x2902), ('b', 1, 'quantity'),
        ('ldr', 0, SB2), ('h', 0x6800, 0x30AC, 0x8800),
        ('label', 'quantity'), ('h', 0x8068), ('b', 14, 'advance'),
        ('label', 'box'), ('h', 0x7CE8, 0x2103, 0x4008, 0x2802), ('b', 1, 'advance'),
        ('h', 0x0028, 0x3022, 0x0021), *_call(sector), ('h', 0x2800), ('b', 0, 'advance'),
        ('h', 0x0028, 0x210C, 0x2200), *_call(GET_BOX), ('h', 0x9000), *_call(translate),
        ('h', 0x9900, 0x4288), ('b', 0, 'advance'), ('h', 0xAA01, 0x8010, 0x0028, 0x210C), *_call(SET_BOX),
        ('label', 'advance'), ('h', 0x8938, 0x182D, 0x3E01), ('b', 1, 'slot'),
        ('h', 0x370C), ('b', 14, 'range'),
        ('label', 'done'), ('h', 0xB002, 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def _checked_sum():
    # Check the original nested Frontier record before changing any operand.
    return _assemble([
        ('h', 0x2200), ('label', 'sum'), ('h', 0xC808, 0x18D2, 0x3901), ('b', 1, 'sum'),
        ('h', 0x6800, 0x4290), ('b', 1, 'bad'), ('h', 0x2001, 0x4770),
        ('label', 'bad'), ('h', 0x2000, 0x4770),
    ])


def _facilities(directory, check, translate):
    return _assemble([
        ('h', 0xB5F0, 0xB081), ('ldr', 7, directory), ('ldr', 6, SB2), ('h', 0x6836),
        ('label', 'record'), ('h', 0x883C, 0x2C00), ('b', 0, 'done'),
        ('h', 0x1934, 0x0020, 0x78F9), *_call(check), ('h', 0x2800), ('b', 0, 'next'),
        ('h', 0x0025, 0x3536, 0x78B8, 0x9000),
        ('label', 'held'), ('h', 0x8828), *_call(translate), ('h', 0x8028, 0x352C, 0x9800, 0x3801, 0x9000),
        ('b', 1, 'held'), ('h', 0x0020, 0x687B), ('bl', 'call'),
        ('label', 'next'), ('h', 0x3708), ('b', 14, 'record'),
        ('label', 'done'), ('h', 0xB001, 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def _gift(translate):
    # Native getter authenticates the saved Wonder Card / script linkage.
    # Only the reviewed single Givemon/End packet has a typed item operand.
    return _assemble([
        ('h', 0xB530), *_call(0x08099245), ('h', 0x0004), ('ldr', 5, SB1),
        ('h', 0x682D), ('ldr', 1, GIFT_SCRIPT), ('h', 0x1869, 0x4288), ('b', 1, 'done'),
        ('h', 0x7820, 0x2879), ('b', 1, 'done'), ('h', 0x7BE0, 0x2802), ('b', 1, 'done'),
        ('h', 0x88A0), *_call(translate), ('h', 0x88A1, 0x4288), ('b', 0, 'done'),
        ('h', 0x80A0), *_call(0x080990AD), ('ldr', 1, GIFT_CRC), ('h', 0x5068),
        ('label', 'done'), ('h', 0xBD30), ('label', 'call'), ('h', 0x4718),
    ])


def _migrate(ranges, facilities, gift):
    # No item projection runs on all-compact saves. Frontier data all lives
    # in logical sector 0 and the reviewed gift packet all in sector 4.
    return _assemble([
        ('h', 0xB510, 0x0004, 0x2800), ('b', 0, 'done'), *_call(ranges),
        ('h', 0x2001, 0x4220), ('b', 0, 'gift'), *_call(facilities),
        ('label', 'gift'), ('h', 0x2010, 0x4220), ('b', 0, 'done'), *_call(gift),
        ('label', 'done'), ('h', 0xBD10), ('label', 'call'), ('h', 0x4718),
    ])


def program(address, orb_callback=0):
    payload, writes = bytearray(), {}

    def add(data):
        at = address + len(payload)
        payload.extend(data)
        return at

    def code(commands):
        return add(_assemble(commands))

    tag = add(_tag())
    writer = add(_writer(tag))
    writes[WRITE_NORMAL] = writes[WRITE_REPLACEMENT] = struct.pack('<I', writer | 1)
    verifier = add(_verifier(tag))
    for offset in VERIFY:
        shim = code([*_call(verifier), ('h', 0x0002), *_jump(3, GBA_BASE + offset + 8),
                     ('label', 'call'), ('h', 0x4718)])
        writes[offset] = _continue(3, shim)

    # The validator can report an intact older generation with status 255.
    # The stock copy otherwise copies even on status 0 or 2.
    guard = code([('h', 0x2D01), ('b', 0, 'copy'), ('h', 0x2DFF), ('b', 0, 'copy'),
                  ('h', 0x4770), ('label', 'copy'), *_jump(3, 0x09258444)])
    writes[COPY_GATE] = struct.pack('<I', guard | 1)
    init = code([('ldr', 4, CURSOR), ('h', 0xB083, 0x9300, 0x7063, 0x70A3),
                 *_jump(0, GBA_BASE + COPY_INIT + 8)])
    writes[COPY_INIT] = _continue(0, init)
    collect = code([
        ('ldr', 0, DATA_END), ('h', 0x5808, 0x2800), ('b', 1, 'copy'),
        ('h', 0x2001, 0x4098, 0x9A00, 0x4310, 0x9000),
        ('label', 'copy'), ('h', 0x00DD), ('ldr', 3, LOCATIONS), ('h', 0x195B, 0x4698),
        *_jump(0, GBA_BASE + COPY_COLLECT + 8),
    ])
    writes[COPY_COLLECT] = _continue(0, collect)
    # The original custom copy tracked the logical loop index (always zero
    # here). The physical scan index is r5 minus its just-applied increment.
    writes[SAVED_POSITION] = struct.pack('<H', 0x1E68)

    translate = add(_translate(add(MAP)))
    directory = add(b''.join(struct.pack('<I4H', *row) for row in RANGES) + bytes(12))
    ranges = add(_ranges(directory, add(_legacy_sector()), translate))
    directory = add(b''.join(struct.pack('<HBBI', *row) for row in FACILITIES) + bytes(8))
    facilities = add(_facilities(directory, add(_checked_sum()), translate))
    migrate = add(_migrate(ranges, facilities, add(_gift(translate))))
    finish = code([('h', 0x9800), *_call(orb_callback or migrate), ('h', 0x2001, 0xB003, 0xBC3C, 0x4690),
                   *_jump(1, GBA_BASE + COPY_FINISH + 8), ('label', 'call'), ('h', 0x4718)])
    writes[COPY_FINISH] = _continue(1, finish)
    return bytes(payload), writes


def finish_migration_literal(writes):
    return (struct.unpack_from('<I', writes[COPY_FINISH], 4)[0] & ~1) - GBA_BASE + FINISH_MIGRATE_LITERAL


def orb_callback(rom, start, code, writes):
    cell = finish_migration_literal(writes)
    previous, = struct.unpack_from('<I', code, cell - start)
    callback, = struct.unpack('<I', rom.read(cell, 4))
    if callback == previous:
        return 0
    from .native_terastal_items import owns_orb_key_pocket

    if not owns_orb_key_pocket(rom, callback, previous):
        raise RomError('Flash migration finish callback differs')
    return callback


def _source(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[site:site + len(raw)] != raw for site, raw in BEFORE.items()):
        raise RomError('Compact item save hooks require the verified Flash reader and both writers')
    if struct.unpack('<28H', rom.read(SIZE_AT, 56))[1::2] != SIZES:
        raise RomError('Native save layout differs')


def authorize(rom):
    _source(rom)
    for offset, raw in BEFORE.items():
        if not rom._writable(offset, offset + len(raw)):
            rom.authorize(offset, offset + len(raw), 'Preserve compact item identities during native Flash save')


def owns(rom):
    if all(rom.read(site, len(raw)) == raw for site, raw in BEFORE.items()):
        return False
    _source(rom)
    entry = rom.pointer(WRITE_NORMAL) - 1
    owner = next(((start, end) for start, end in rom.allocations if start <= entry < end), None)
    if owner is None or owner[0] % 4:
        raise RomError('Flash migration owner is unallocated')
    start, end = owner
    code, writes = program(GBA_BASE + start)
    if (callback := orb_callback(rom, start, code, writes)):
        code, writes = program(GBA_BASE + start, callback)
    if end != start + len(code) or rom.read(start, len(code)) != code:
        raise RomError('Flash migration program differs')
    if any(rom.read(site, len(raw)) != raw for site, raw in writes.items()):
        raise RomError('Flash migration hook differs')
    return True


def install(project):
    rom = project.rom
    authorize(rom)
    if not item_numbering.is_compact(rom) or owns(rom):
        raise RomError('Flash migration needs the compact item layout and untouched save hooks')
    with rom.transaction('Preserve compact item identities during native Flash save'):
        size = len(program(GBA_BASE)[0])
        at = _allocate_best(rom, size, 0, len(rom.data))
        code, writes = program(GBA_BASE + at)
        rom.write(at, code)
        for site, raw in writes.items():
            rom.write(site, raw)
        if not owns(rom):
            raise RomError('Compact item Flash migration did not resolve')
    return {'runtime': at, 'runtime_bytes': size, 'version': VERSION, 'footer': DATA_END,
            'legacy_ranges': len(RANGES), 'frontier_records': len(FACILITIES)}


def validate(project):
    try:
        rom = project.rom
        if owns(rom) != item_numbering.is_compact(rom):
            raise RomError('Save migration and compact item layout must both be installed')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Compact item Flash: {error}'}]
