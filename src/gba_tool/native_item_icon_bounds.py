"""Keep both native item icon readers within the compact icon table."""

import struct

from .dragonize import _allocate_best
from .item_addition import ICON_REFERENCES, ITEM_STRIDE, NEW_ITEM_ID, SANITIZER, SANITIZER_PREFIX, item_layout
from .item_numbering import ICON_GUARD as FIRST_AFTER, ICON_GUARD_SITE as FIRST_GUARD, LAST
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


FIRST_BEFORE = bytes.fromhex('bc204000834200d90000')
BAG_GUARD = 0x1F00026
BAG_BEFORE = bytes.fromhex('c000284d2d1828682849')
BAG_RESUME = BAG_GUARD + len(BAG_BEFORE)
BAG_POINTER = BAG_GUARD + 6
BAG_DESTINATION = 0x1F000D0
HOOKS = ((FIRST_GUARD, FIRST_BEFORE), (BAG_GUARD, BAG_BEFORE))
PRESERVED = (
    (0x1AFFFC, bytes.fromhex('00b50004030c0906090e0248834205d1014b08e0ffff000079010000')),
    (0x1B0022, bytes.fromhex('044a8800d90040188018006802bc08470000')),
    (0x1F0001E, bytes.fromhex('2a4800880c283ad0')),
    (BAG_RESUME, bytes.fromhex('12df0a1c6868204912df')),
    (0x1F000C8, bytes.fromhex('e0750302')),
    (BAG_DESTINATION, bytes.fromhex('20800006')),
)


def _source(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(
            rom.source[at:at + len(code)] != code for at, code in (*HOOKS, *PRESERVED)):
        raise RomError('Item icon bounds require the original icon readers')


def authorize(rom):
    """Register only the two source-verified write windows before replay."""
    _source(rom)
    for at, expected in HOOKS:
        end = at + len(expected)
        if not rom._writable(at, end):
            rom.authorize(at, end, 'Keep native item icon reads inside the compact bank')


def program():
    # r0 holds the raw item ID. Form 864 as 27 << 5 and select item 0 on overflow.
    # The stock lookup sets flags and uses r5 as scratch. Preserve the original
    # r2, r3, and LR across the far return to the unmodified decompression call.
    return _assemble([
        ('h', 0x251B, 0x016D, 0x42A8), ('b', 3, 'lookup'), ('h', 0x2000),
        ('label', 'lookup'), ('h', 0x00C0), ('ldr', 5, GBA_BASE + ICON_REFERENCES[1]),
        ('h', 0x682D, 0x182D, 0x6828), ('ldr', 1, GBA_BASE + BAG_DESTINATION), ('h', 0x6809),
        ('h', 0xB40C), ('ldr', 2, GBA_BASE + BAG_RESUME + 1), ('h', 0x9201, 0xBD04),
    ])


def _hook(at):
    return bytes.fromhex('014d2847c046') + struct.pack('<I', GBA_BASE + at + 1)


def _compact_banks(rom):
    items, count = item_layout(rom)
    icons = rom.pointer(ICON_REFERENCES[0])
    if (count != LAST - NEW_ITEM_ID + 1
            or rom.read(SANITIZER, 24) != SANITIZER_PREFIX + struct.pack('<I', LAST)
            or rom.pointer(ICON_REFERENCES[1]) != icons
            or (items, items + (LAST + 1) * ITEM_STRIDE) not in rom.allocations
            or (icons, icons + (LAST + 1) * 8) not in rom.allocations):
        raise RomError('Item icon bounds need both exact compact table allocations')


def owner(rom):
    """Recognize historical readers or both complete compact reader guards."""
    _source(rom)
    if any(rom.read(at, len(code)) != code for at, code in PRESERVED):
        raise RomError('Preserved native item icon readers differ')
    first, bag = (rom.read(at, len(expected)) for at, expected in HOOKS)
    if (first, bag) == (FIRST_BEFORE, BAG_BEFORE):
        return None

    _compact_banks(rom)
    at = rom.pointer(BAG_POINTER) - 1
    payload = program()
    if (first != FIRST_AFTER or at < 0 or at % 4 or bag != _hook(at)
            or (at, at + len(payload)) not in rom.allocations or rom.read(at, len(payload)) != payload):
        raise RomError('Compact item icon reader guards differ from the complete owner')
    return at


def approved_references(rom):
    """Return the exact executable reference separately from icon asset slots."""
    at = owner(rom)
    return {} if at is None else {BAG_POINTER: GBA_BASE + at + 1}


def install(project):
    rom = project.rom
    authorize(rom)
    if owner(rom) is not None:
        raise RomError('Compact item icon reader guards are already installed')
    _compact_banks(rom)
    payload = program()
    with rom.transaction('Bound both native readers of the compact item icon table'):
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(FIRST_GUARD, FIRST_AFTER)
        rom.write(BAG_GUARD, _hook(at))
        if owner(rom) != at:
            raise RomError('Compact item icon reader guards did not resolve')
    return {'helper': at, 'runtime_bytes': len(payload), 'readers': 2}
