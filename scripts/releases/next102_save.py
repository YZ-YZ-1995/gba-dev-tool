"""Migrate next101's duplicate item IDs in a copy of a compact Flash save."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct

if __name__ == '__main__':
    from release_tools import atomic_write

from gba_tool import native_compact_item_save as compact
from gba_tool.item_icons import SHOP_ALIASES as ITEM_MAP


FLASH_SIZE, SECTOR_SIZE, SIGNATURE = 0x20000, 0x1000, 0x08012025
SECTORS_PER_GENERATION = len(compact.SIZES)
GENERATION_SIZE = SECTORS_PER_GENERATION * SECTOR_SIZE
FOOTER = struct.Struct('<IHHII')
SLOT = struct.Struct('<HH')
EWRAM, EWRAM_SIZE = 0x02000000, 0x40000
# The native loader stores its section addresses in RAM. The verified next101
# layout uses these disjoint ranges and packs the extra stream in their tails.
BLOCKS = {compact.SB1: 0x02025A00, compact.SB2: 0x02024A64, compact.STORAGE: 0x02029808}
ADDRESSES = (
    BLOCKS[compact.SB2], BLOCKS[compact.SB1], 0x02026980, 0x02027900, 0x02028880,
    BLOCKS[compact.STORAGE], 0x0202A788, 0x0202B708, 0x0202C688, 0x0202D608,
    0x0202E588, 0x0202F508, 0x02030488, 0x02031408,
)
GIFT_BYTES = 1000
MERGED_STACK_LIMIT = 999


def _crc_table():
    for value in range(256):
        for _ in range(8):
            value = (value >> 1) ^ (0x8408 if value & 1 else 0)
        yield value


CRC_TABLE = tuple(_crc_table())


def _crc(payload):
    # Native CRC at 0x0806F928 uses a reflected table and initial value 0x1121.
    state = 0x1121
    for byte in payload:
        state = (state >> 8) ^ CRC_TABLE[(state ^ byte) & 255]
    return state ^ 0xFFFF


def _tag(data, logical, counter):
    checksum = (_crc(data) ^ logical ^ counter ^ (counter >> 16)) & 0xFFFF
    return (compact.VERSION << 16) | checksum


def _read_generation(contents, slot):
    if contents == b'\xff' * GENERATION_SIZE:
        return None
    sectors = {}
    counters = set()
    for physical in range(SECTORS_PER_GENERATION):
        start = physical * SECTOR_SIZE
        raw = contents[start:start + SECTOR_SIZE]
        tag, logical, verifier, signature, counter = FOOTER.unpack_from(raw, compact.DATA_END)
        if (signature != SIGNATURE or verifier != 1 or logical >= SECTORS_PER_GENERATION
                or logical in sectors or tag != _tag(raw[:compact.DATA_END], logical, counter)):
            raise ValueError(f'Flash slot {slot}, physical sector {physical}: invalid next101 compact save')
        counters.add(counter)
        sectors[logical] = (start, raw)
    if len(counters) != 1:
        raise ValueError(f'Flash slot {slot}: sectors have different generation counters')
    return counters.pop(), sectors


def _section_layout():
    extra = compact.EXTRA - EWRAM
    for address, size in zip(ADDRESSES, compact.SIZES, strict=True):
        primary = slice(address - EWRAM, address - EWRAM + size)
        end = extra + compact.DATA_END - size
        yield primary, slice(extra, end), size
        extra = end


SECTIONS = tuple(_section_layout())


def _location(base, offset):
    return (BLOCKS[base & ~1] if base & 1 else base) + offset - EWRAM


def _inventory(data, start, count, key):
    rows = [SLOT.unpack_from(data, start + index * SLOT.size) for index in range(count)]
    aliases = Counter()
    canonical = set()
    for item, encoded in rows:
        if item in ITEM_MAP:
            aliases[item] += encoded ^ key
            canonical.add(ITEM_MAP[item])
    first = {}
    for index, (item, encoded) in enumerate(rows):
        replacement = ITEM_MAP.get(item, item)
        if replacement not in canonical:
            continue
        if replacement not in first:
            first[replacement] = index
            rows[index] = replacement, encoded
            continue
        keep = first[replacement]
        combined = (rows[keep][1] ^ key) + (encoded ^ key)
        if combined > MERGED_STACK_LIMIT:
            raise ValueError(f'Item {replacement} would exceed {MERGED_STACK_LIMIT} in one slot')
        rows[keep] = replacement, combined ^ key
        rows[index] = 0, key
    for index, row in enumerate(rows):
        SLOT.pack_into(data, start + index * SLOT.size, *row)
    return aliases


def _replace(data, address):
    item, = struct.unpack_from('<H', data, address)
    if item in ITEM_MAP:
        struct.pack_into('<H', data, address, ITEM_MAP[item])
        return item
    return None


def _pokemon(data, at):
    if data[at + 19] & 3 != 2:
        return None
    item, = struct.unpack_from('<H', data, at + 34)
    if item not in ITEM_MAP:
        return None
    stored, = struct.unpack_from('<H', data, at + 28)
    check = sum(struct.unpack_from('<24H', data, at + 32)) & 0xFFFF
    if stored != check:
        raise ValueError(f'Invalid Pokémon checksum for an affected held item at {EWRAM + at:#x}')
    replacement = ITEM_MAP[item]
    struct.pack_into('<H', data, at + 34, replacement)
    struct.pack_into('<H', data, at + 28, (check - item + replacement) & 0xFFFF)
    return item


def _nested(data, sb1, sb2):
    changes = Counter()
    for offset, count, words, _ in compact.FACILITIES:
        at = sb2 + offset
        values = struct.Struct(f'<{words}I')
        stored, = struct.unpack_from('<I', data, at + values.size)
        if stored != sum(values.unpack_from(data, at)) & 0xFFFFFFFF:
            continue
        found = [_replace(data, at + 0x36 + slot * 0x2C) for slot in range(count)]
        if any(found):
            changes.update(item for item in found if item is not None)
            struct.pack_into('<I', data, at + values.size, sum(values.unpack_from(data, at)) & 0xFFFFFFFF)

    gift = sb1 + compact.GIFT_SCRIPT
    if data[gift] == 0x79 and data[gift + 15] == 2:
        checksum = sb1 + compact.GIFT_CRC
        stored, = struct.unpack_from('<I', data, checksum)
        if stored == _crc(data[gift:gift + GIFT_BYTES]):
            item = _replace(data, gift + 4)
            if item is not None:
                changes[item] += 1
                struct.pack_into('<I', data, checksum, _crc(data[gift:gift + GIFT_BYTES]))
    return changes


def _migrate_generation(contents, counter, sectors):
    data = bytearray(EWRAM_SIZE)
    for logical, (_, raw) in sectors.items():
        primary, extra, size = SECTIONS[logical]
        data[primary], data[extra] = raw[:size], raw[size:compact.DATA_END]
    sb1 = BLOCKS[compact.SB1] - EWRAM
    sb2 = BLOCKS[compact.SB2] - EWRAM
    key, = struct.unpack_from('<H', data, sb2 + 0xAC)
    report = {name: Counter() for name in ('bag', 'pc', 'held', 'item_fields', 'stored_records')}
    for base, offset, count, stride, kind in compact.RANGES:
        start = _location(base, offset)
        if kind in (compact.BAG, compact.PC):
            name = 'bag' if kind == compact.BAG else 'pc'
            report[name].update(_inventory(data, start, count, key if kind == compact.BAG else 0))
            continue
        for index in range(count):
            if kind == compact.BOX:
                item, name = _pokemon(data, start + index * stride), 'held'
            else:
                item, name = _replace(data, start + index * stride), 'item_fields'
            if item is not None:
                report[name][item] += 1
    report['stored_records'].update(_nested(data, sb1, sb2))

    revised = bytearray(contents)
    changed_sectors = []
    for logical, (physical, raw) in sectors.items():
        primary, extra, _ = SECTIONS[logical]
        sector_data = data[primary] + data[extra]
        if raw[:compact.DATA_END] != sector_data:
            revised[physical:physical + compact.DATA_END] = sector_data
            struct.pack_into('<I', revised, physical + compact.DATA_END, _tag(sector_data, logical, counter))
            changed_sectors.append(logical)
    return revised, {**report, 'counter': counter, 'changed_sections': sorted(changed_sectors)}


def migrate(payload):
    """Return the migrated save bytes and report, preserving both Flash generations."""
    if len(payload) not in (FLASH_SIZE, FLASH_SIZE + 16):
        raise ValueError('Expected a 128 KiB next101 Flash save with optional 16-byte RTC data')
    revised = bytearray(payload)
    reports = []
    for slot in range(2):
        start = slot * GENERATION_SIZE
        end = start + GENERATION_SIZE
        contents = payload[start:end]
        parsed = _read_generation(contents, slot)
        if parsed is not None:
            updated, report = _migrate_generation(contents, *parsed)
            _read_generation(updated, slot)
            reports.append({'slot': slot, **report})
            revised[start:end] = updated
    if not reports:
        raise ValueError('No completed next101 Flash generation is present')
    result = bytes(revised)
    return result, {'status': 'pass', 'source_save_sha256': sha256(payload).hexdigest(),
                    'save_sha256': sha256(result).hexdigest(), 'generations': reports,
                    'rtc_bytes': len(payload) - FLASH_SIZE}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink() or args.source.resolve() == args.output.resolve():
        parser.error('Choose an unused output path')
    try:
        migrated, report = migrate(args.source.read_bytes())
        atomic_write(args.output, migrated)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=False, indent=2))
