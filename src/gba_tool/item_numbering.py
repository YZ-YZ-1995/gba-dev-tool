"""Identify the compact appended-item layout and its legacy item identities."""

from .item_addition import SANITIZER


FIRST, LAST = 801, 863
MOVED = {
    1000: 801, 1069: 802, 1106: 803,
    1174: 805, 1175: 806, 1176: 844, 1177: 848, 1178: 849, 1179: 857, 1180: 860,
    1181: 807, 1182: 808, 1183: 809, 1184: 861, 1185: 862,
}
_LEGACY = {current: old for old, current in MOVED.items()}
_CEILING = LAST.to_bytes(4, 'little')
ICON_GUARD_SITE = 0x1B0018
ICON_GUARD = bytes.fromhex('1b204001834200d30023')


def is_compact(rom):
    # A legacy project can have 64 appended slots without using compact numbering.
    return (rom.read(SANITIZER + 20, 4) == _CEILING
            and rom.read(ICON_GUARD_SITE, len(ICON_GUARD)) == ICON_GUARD)


def current_id(rom, old):
    return MOVED[old] if old in MOVED and is_compact(rom) else old


def legacy_id(rom, current):
    return _LEGACY.get(current, current) if current in _LEGACY and is_compact(rom) else current
