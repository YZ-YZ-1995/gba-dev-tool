"""Reuse Clanging Scales' once-per-move self drop for Make It Rain."""
import hashlib
import struct

from . import gen9
from .champions_move_balance import SOURCE, SOURCE_SHA256
from .move_addition import ANIMATIONS, DESCRIPTIONS, STATS
from .rocky_payload import _bl
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE, TEMPLATE = 961, 315
SOURCE_ROW = bytes.fromhex('04820a5a0564000032a40109')
NUMERIC_ROW = bytes.fromhex('0078085f0500000033000109')
NUMERIC_ROWS = (NUMERIC_ROW, bytes.fromhex('0078085f0500000032000109'))
ROW = bytes.fromhex('0078085f0564080032a40109')
DONOR, VICTIM, SIZE = 0x1D88EB0, 0x1D88EE0, 48
LEVEL_TABLE, FIRST, SECOND = 0xFCFAC0, 1240, 1241
LEARNSET = bytes.fromhex('6f0001cd0001360101470005e500094b010d630211fa011548001932001d360223ca0028ae002ddc0032b601370000ff')
HOOKS = ((0x1D59C10, bytes.fromhex('1b889342')),
         (0x1D62190, bytes.fromhex('22889a42')))
# shortcut: the original move animation and generic Overheat description are reused;
# add the end-of-battle money collection when its native implementation is available.


def entry(first):
    return struct.pack('<8HI', *((0x881b, 0x4293) if first else (0x8822, 0x429a)),
                       0xd003, 0xb401, 0x4801, 0x4283 if first else 0x4282,
                       0xbc01, 0x4770, MOVE)


def _references(data):
    result = set()
    for owner in (DONOR, VICTIM):
        for delta in range(SIZE):
            for bank in (0x08000000, 0x0A000000, 0x0C000000):
                pattern = struct.pack('<I', bank + owner + delta)
                offset = 0
                while (offset := data.find(pattern, offset)) >= 0:
                    result.add((offset, bank + owner + delta))
                    offset += 1
    return result


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or
            any(rom.source[at:at + 4] != expected for at, expected in HOOKS)):
        raise RomError('Make It Rain requires the verified native spread-move path')
    for at, _ in HOOKS:
        if not rom._writable(at, at + 4):
            rom.authorize(at, at + 4, 'UE55 Make It Rain spread self-drop')


def validate(project):
    rom, manager = project.rom, project.move_addition
    untouched = all(rom.read(at, 4) == before for at, before in HOOKS)
    if manager is None or not manager.active or manager.layout['count'] <= MOVE:
        return [] if untouched else [{'severity': 'error', 'message': 'Make It Rain hooks lack an expanded move table'}]
    row = rom.read(manager.offset('stats') + MOVE * 12, 12)
    if row in NUMERIC_ROWS and untouched:
        return []
    if (row != ROW or (VICTIM, VICTIM + len(entry(True)) + len(entry(False))) not in rom.allocations
            or rom.read(VICTIM, len(entry(True))) != entry(True)
            or rom.read(VICTIM + len(entry(True)), len(entry(False))) != entry(False)
            or any(rom.read(at, 4) != _bl(GBA_BASE + at, GBA_BASE + VICTIM + i * len(entry(True)))
                   for i, (at, _) in enumerate(HOOKS))
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4]):
        return [{'severity': 'error', 'message': 'Make It Rain native hooks or row differ'}]
    return []


def install(project):
    rom, manager, adapter = project.rom, project.move_addition, project.adapter
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'make_it_rain')
    at = manager.offset('stats') + MOVE * 12
    desc = manager.offset('descriptions') + (MOVE - 1) * 4
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    source_desc = int.from_bytes(rom.source[DESCRIPTIONS + (TEMPLATE - 1) * 4:
                                               DESCRIPTIONS + TEMPLATE * 4], 'little') - GBA_BASE
    authorize(rom)
    source_data = SOURCE.read_bytes()
    definition = source_data.split(b'[MOVE_MAKE_IT_RAIN]', 1)[-1].split(b'\n    [MOVE_', 1)[0]
    if (rom.sha256 != VERIFIED_SHA256 or hashlib.sha256(source_data).hexdigest() != SOURCE_SHA256
            or b'.spAtk = B_UPDATED_MOVE_DATA >= GEN_CHAMPIONS ? 2 : 1' not in definition
            or manager.layout['count'] <= MOVE
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != SOURCE_ROW
            or source['fields'] != {'power': 120, 'accuracy': 95, 'pp': 5, 'priority': 0}
            or source['type_name'] != 'STEEL' or source['target'] != 'TARGET_BOTH'
            or source['category_name'] != 'SPECIAL' or rom.read(at, 12) not in NUMERIC_ROWS
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(desc) != baseline or adapter.get_record('moves', MOVE)['name'] != '淘金潮'
            or adapter.species_offset('level_up') != LEVEL_TABLE
            or rom.pointer(LEVEL_TABLE + FIRST * 4) != DONOR or rom.pointer(LEVEL_TABLE + SECOND * 4) != VICTIM
            or rom.read(DONOR, SIZE) != LEARNSET or rom.read(VICTIM, SIZE) != LEARNSET
            or (DONOR, DONOR + SIZE) not in rom.allocations or (VICTIM, VICTIM + SIZE) not in rom.allocations
            or any(rom.read(hook, 4) != before for hook, before in HOOKS)
            or adapter._read_levels(DONOR)[0] != adapter._read_levels(VICTIM)[0]
            or adapter._read_levels(DONOR)[1] != DONOR + SIZE
            or adapter._read_levels(VICTIM)[1] != VICTIM + SIZE):
        raise RomError('Make It Rain requires the pinned move and duplicate learnsets')
    expected_refs = {(LEVEL_TABLE + FIRST * 4, GBA_BASE + DONOR),
                     (LEVEL_TABLE + SECOND * 4, GBA_BASE + VICTIM)}
    if _references(rom.data) != expected_refs:
        raise RomError('Duplicate learnsets have an unreviewed ROM or mirrored reference')
    with rom.transaction('Reuse native once-per-move self drop for Make It Rain'):
        rom.write_pointer(LEVEL_TABLE + SECOND * 4, DONOR)
        rom.release(VICTIM, VICTIM + SIZE)
        code = entry(True) + entry(False)
        rom.allocate(len(code), at=VICTIM)
        rom.write(VICTIM, code)
        for i, (hook, _) in enumerate(HOOKS):
            rom.write(hook, _bl(GBA_BASE + hook, GBA_BASE + VICTIM + i * len(entry(True))))
        rom.write(at, ROW)
        rom.write(ANIMATIONS + MOVE * 4, rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4])
        rom.write_pointer(desc, source_desc)
        errors = validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'move': MOVE, 'effect': 'damage and user special attack -2 once',
            'money_recovery': False, 'full_battle_verified': False}
