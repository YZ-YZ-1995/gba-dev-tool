"""Reuse the native Metronome membership check for the Gen 9 banned moves."""
import struct

from .gimmighoul_evolution import _assemble
from .rocky_payload import _bl
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

TABLE = 0x1D76FD4
HOOK = 0x1D53D58
CALL = bytes.fromhex('0bf072f9')
ORIGINAL = (165, 102, 243, 68, 194, 197, 203, 182, 166, 214, 168, 343, 264,
            266, 270, 289, 271, 274, 448, 383, 382, 119, 364, 415, 495, 516,
            553, 554, 511, 501, 476, 547, 548, 555, 144, 469, 557, 606, 607,
            621, 593, 578, 591, 588, 617, 561, 596, 592, 614, 615, 173, 267,
            652, 562, 634, 546, 659, 666, 624, 653, 658, 675, 673, 674, 914)
ADDED = (939, 943, 944, 945, 947, 950, 951, 954, 955, 960, 961, 964, 965,
         966, 967, 968, 969, 970, 971, 972, 973, 974, 975, 976, 977, 979,
         981, 983, 984, 985, 986, 987)
NAMES = ('线阱', '上菜', '喷射拳', '辣椒精华', '鼠数儿', '复生祈祷', '盐腌', '描绘',
         '甩肉', '怒牛', '淘金潮', '大灾难', '全开猛撞', '闪电猛冲', '断尾', '冷笑话',
         '大扫除', '雪景', '虫扑', '起草', '泼冷水', '强力钻', '双光束', '愤怒之拳',
         '铠农炮', '电光双击', '复仇', '灼热暴冲', '黑暗暴冲', '剧毒暴冲', '格斗暴冲', '魔法暴冲')
SHARED_SUFFIX = struct.pack('<6H', *ORIGINAL[60:], 0xFFFF)


def _check_references(data, source):
    hits = []
    for bank in (9, 11, 13):
        for high in (0x6F, 0x70):
            needle = bytes((high, 0xD7, bank))
            at = data.find(needle)
            while at >= 0:
                low = data[at - 1] if at else -1
                if (high == 0x6F and low >= 0xD4) or (high == 0x70 and 0 <= low < 0x4C):
                    hits.append(at - 1)
                at = data.find(needle, at + 1)
    # This word is inside an original 0x100-byte uncompressed sprite sheet.
    if (hits != [0x4CE890] or source[0x506E24:0x506E2C] != bytes.fromhex('b8e74c0800010000')
            or data[0x506E24:0x506E2C] != source[0x506E24:0x506E2C]
            or data[0x4CE7B8:0x4CE8B8] != source[0x4CE7B8:0x4CE8B8]):
        raise RomError('Metronome source table has an unexpected direct reference')


def _check_allocations(rom):
    if any(a < end and start < b for a, b in rom.allocations
           for start, end in ((HOOK, HOOK + 4), (TABLE, TABLE + 120))):
        raise RomError('Metronome hook or table overlaps an allocation')


def payload():
    # r1 already points to TABLE; subtract sorted one-byte gaps until r0 <= 0.
    code = _assemble([('h', 0x3114), ('label', 'loop'), ('h', 0x780B, 0x3101, 0x1AC0),
                      ('b', 8, 'loop'), ('b', 0, 'found'), ('h', 0x2000, 0x4770),
                      ('label', 'found'), ('h', 0x2001, 0x4770)])
    members = sorted((*ORIGINAL, *ADDED))
    gaps = [b - a for a, b in zip([0, *members], members)]
    if len(code) != 20 or any(not 1 <= gap <= 254 for gap in gaps):
        raise RomError('Metronome list cannot use the verified compact encoding')
    # 255 ends the search above the native maximum move ID (currently 1006).
    return code + bytes((*gaps, 255))


def authorize(rom):
    source = rom.source
    if (rom.sha256 != VERIFIED_SHA256 or source[HOOK:HOOK+4] != CALL
            or source[TABLE:TABLE+132] != struct.pack('<66H', *ORIGINAL, 0xFFFF)
            or source[0x1D53D40:0x1D53D48] != bytes.fromhex('184d194c0835b600')):
        raise RomError('Metronome native source differs')
    _check_references(source, source)
    _check_allocations(rom)
    for start, end in ((HOOK, HOOK + 4), (TABLE, TABLE + 120)):
        if not rom._writable(start, end):
            rom.authorize(start, end, 'Verified native Metronome list and call')


def validate(project):
    rom = project.rom
    try:
        if rom.read(HOOK, 4) == CALL:
            return []
        _check_references(rom.data, rom.source)
        _check_allocations(rom)
        data = payload()
        if (rom.read(HOOK, 4) != _bl(GBA_BASE + HOOK, GBA_BASE + TABLE)
                or rom.read(TABLE, len(data)) != data
                or rom.read(TABLE + 120, len(SHARED_SUFFIX)) != SHARED_SUFFIX
                or struct.unpack('<I', rom.read(0x1D53DAC, 4))[0] >= 1242):
            raise RomError('Metronome compact list or shared suffix differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    _check_references(rom.data, rom.source)
    if (rom.read(HOOK, 4) != CALL
            or rom.read(TABLE, 132) != struct.pack('<66H', *ORIGINAL, 0xFFFF)):
        raise RomError('Metronome source hook or list is already modified')
    for move, name in zip(ADDED, NAMES):
        if project.adapter.get_record('moves', move)['name'].strip() != name:
            raise RomError(f'Metronome banned move {move} is not {name}')
    data = payload()
    if len(data) > 120:
        raise RomError('Metronome compact list overlaps the shared suffix')
    with rom.transaction('Extend native Metronome banned move list'):
        rom.write(TABLE, data)
        rom.write(HOOK, _bl(GBA_BASE + HOOK, GBA_BASE + TABLE))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'added': ADDED, 'old_count': len(ORIGINAL), 'bytes': len(data)}
