"""Use the Scarlet/Violet Fling power of the installed battle and evolution items."""

from hashlib import sha256
from pathlib import Path
import re
import struct

from .adapters import encode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, item_layout
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


SITE, BEFORE = 0x1D5E93C, bytes.fromhex('3000edf789fa0028')
POWER_READY, BATTLE = 0x09D5EF9F, 0x02024218
MOVE_TABLE_LITERAL = 0x1D5E8D8
SOURCE = Path(__file__).resolve().parents[2] / 'references/scarlet-violet/src_data_items.h'
SOURCE_SHA = '107f1b78a457f3a9c48749f325d674b62fe559b0ebfc365db13e82b00b19ecd3'
ITEMS = (
    (812, '庆祝之铠', 'AUSPICIOUS_ARMOR', 30),
    (814, '咒术之铠', 'MALICIOUS_ARMOR', 30),
    (833, '驱劲能量', 'BOOSTER_ENERGY', 30),
    (834, '特性护具', 'ABILITY_SHIELD', 30),
    (835, '清净坠饰', 'CLEAR_AMULET', 30),
    (836, '模仿香草', 'MIRROR_HERB', 30),
    (837, '拳击手套', 'PUNCHING_GLOVE', 30),
    (838, '密探斗篷', 'COVERT_CLOAK', 30),
    (839, '机变骰子', 'LOADED_DICE', 30),
    (840, '妖精之羽', 'FAIRY_FEATHER', 10),
    (841, '蜜汁苹果', 'SYRUPY_APPLE', 30),
    (842, '凡作茶碗', 'UNREMARKABLE_TEACUP', 80),
)
FIRST, LAST = ITEMS[0][0], ITEMS[-1][0]
POWERS = {item: power for item, _, _, power in ITEMS}
TABLE = bytes(POWERS.get(item, 0) for item in range(FIRST, LAST + 1))
MASTERPIECE_POWER = 80


def _code(table, teacup=False):
    # r6 is the live held item. Keep all of the native throw and consume gates.
    return _assemble([
        ('ldr', 0, FIRST), ('h', 0x1A30, 0x2800 | (LAST + teacup - FIRST)), ('b', 8, 'stock'),
        ('ldr', 1, table), ('h', 0x5C09, 0x2900), ('b', 0, 'stock'),
        ('h', 0x000C), ('ldr', 2, BATTLE), ('h', 0x6812, 0x32DC, 0x2300, 0x8013),
        ('ldr', 3, POWER_READY), ('h', 0x4718),
        ('label', 'stock'), ('h', 0x0030), *_call(0x09D4BE55), ('h', 0x2800),
        ('ldr', 3, GBA_BASE + SITE + len(BEFORE) + 1), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _payload(at, teacup=False):
    code = _code(GBA_BASE + at + len(_code(0, teacup)), teacup)
    return code + TABLE + (bytes((MASTERPIECE_POWER,)) if teacup else b'')


def _hook(at):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + at + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[SITE:SITE + len(BEFORE)] != BEFORE:
        raise RomError('Fling power needs the verified native damage calculation')
    if not rom._writable(SITE, SITE + len(BEFORE)):
        rom.authorize(SITE, SITE + len(BEFORE), 'Use the correct power of existing held items for Fling')


def _dependencies(rom):
    table, count = item_layout(rom)
    if LAST >= 800 + count:
        raise RomError('Fling item slots are absent')
    for item, name, _, _ in ITEMS:
        if rom.read(table + item * ITEM_STRIDE, 16) != encode_text(name, 14) + struct.pack('<H', item):
            raise RomError(f'Fling held item identity differs for {item}')
    if rom.read(MOVE_TABLE_LITERAL, 4) != rom.read(0x1CC, 4):
        raise RomError('Fling native move table reference differs')
    for start, end in ((0x1D5E8A8, MOVE_TABLE_LITERAL), (MOVE_TABLE_LITERAL + 4, SITE),
                       (SITE + len(BEFORE), 0x1D5E97A),
                       (POWER_READY - GBA_BASE - 1, 0x1D5EFAC), (0x1D5EC80, 0x1D5EC8C)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Fling native power dependency differs at {start:#x}')


def _owner(rom):
    _dependencies(rom)
    at = rom.pointer(SITE + 4) - 1
    if rom.read(SITE, len(BEFORE)) != _hook(at):
        raise RomError('Fling native power hook differs')
    from .native_artisan_tea import owns_dispatch
    variants = (False, True) if owns_dispatch(rom) else (False,)
    for teacup in variants:
        payload = _payload(at, teacup)
        if (at, at + len(payload)) in rom.allocations and rom.read(at, len(payload)) == payload:
            return at
    raise RomError('Fling item powers or allocation differ')


def validate(project):
    rom = project.rom
    try:
        if rom.read(SITE, len(BEFORE)) != BEFORE:
            _owner(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    source = SOURCE.read_bytes()
    if sha256(source).hexdigest() != SOURCE_SHA or rom.read(SITE, len(BEFORE)) != BEFORE:
        raise RomError('Fling requires verified item data and the untouched damage branch')
    for _, _, symbol, power in ITEMS:
        row = re.search(rb'\[ITEM_' + symbol.encode() + rb'\]\s*=\s*\{(.*?)\n    \},', source, re.S)
        if row is None or f'.flingPower = {power},'.encode() not in row[1]:
            raise RomError(f'Fling source power differs for {symbol}')
    size = len(_payload(0))
    with rom.transaction('Apply native Fling power for twelve Scarlet and Violet items'):
        at = _allocate_best(rom, size, 0, len(rom.data))
        rom.write(at, _payload(at))
        rom.write(SITE, _hook(at))
        _owner(rom)
    return {'powers': POWERS, 'runtime': at, 'runtime_bytes': size}


def upgrade_teacup(project):
    from .native_artisan_tea import ITEM, owns_dispatch

    rom = project.rom
    old = _owner(rom)
    current = _payload(old)
    source = SOURCE.read_bytes()
    row = re.search(rb'\[ITEM_MASTERPIECE_TEACUP\]\s*=\s*\{(.*?)\n    \},', source, re.S)
    if (ITEM != LAST + 1 or not owns_dispatch(rom) or (old, old + len(current)) not in rom.allocations
            or sha256(source).hexdigest() != SOURCE_SHA
            or row is None or f'.flingPower = {MASTERPIECE_POWER},'.encode() not in row[1]):
        raise RomError('Fling requires the installed Artisan route and pinned Masterpiece Teacup power')
    size = len(_payload(0, True))
    with rom.transaction('Use the native Fling power for Masterpiece Teacup'):
        rom.release(old, old + len(current))
        at = _allocate_best(rom, size, 0, len(rom.data))
        rom.write(at, _payload(at, True))
        rom.write(SITE, _hook(at))
        _owner(rom)
    return {ITEM: MASTERPIECE_POWER}
