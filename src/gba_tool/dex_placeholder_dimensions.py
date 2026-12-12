"""Use unused native dex rows for known dimensions without writing dex flags."""
import struct

from . import dex_alias_guard as guard
from .rom import RomError
from .adapters import encode_text

FIRST, LAST = 908, 959
# shortcut: only existing rows fit; expand the table and save format for all species.
GUARD = bytes.fromhex('e3239b00984223d20d000400')
DIMENSIONS = (
    (15,312), (4,98), (10,307), (16,3265), (5,61), (12,215), (18,619),
    (5,102), (10,1200), (3,40), (10,165), (2,10), (10,175), (3,25),
    (4,65), (9,410), (3,18), (3,23), (3,109), (5,149), (3,65), (6,119),
    (14,482), (6,24), (4,160), (6,1050), (23,2400), (6,105), (15,850),
    (16,620), (3,4), (12,1130), (4,36), (14,386), (5,160), (11,610),
    (2,7), (7,272), (6,6), (12,60), (9,330), (19,580), (13,790), (3,30),
    (9,150), (2,10), (3,35), (2,15), (19,900), (4,89), (7,591), (7,1128),
)
# https://github.com/PokeAPI/pokeapi/blob/master/data/v2/csv/pokemon_species_names.csv
GENERA = ('魔术师', '火鳄', '火鳄', '歌手', '小鸭', '习艺', '舞者', '猪', '猪',
          '线球', '陷阱', '蝗虫', '蝗虫', '鼠', '鼠', '押掌', '成对', '家族',
          '小狗', '狗', '橄榄', '橄榄', '橄榄', '鹦鹉', '岩盐', '岩盐', '岩盐',
          '小火星', '火战士', '火剑士', '电蝌蚪', '电蛙', '海燕', '军舰鸟',
          '小辈', '大佬', '毒鼠', '毒猴', '滚草', '滚草', '木耳', '木耳',
          '埋伏', '热辣', '热辣', '滚动', '滚动', '褶边', '鸵鸟', '锤炼', '锤子', '锤子')


def _row(rom, number, genus=False):
    pos = guard.DEX_TABLE + number * guard.ROW_SIZE
    data = bytearray(rom.source[pos:pos + guard.ROW_SIZE])
    data[:guard.PLACEHOLDER_FIELDS] = rom.source[guard.DEX_TABLE:guard.DEX_TABLE + guard.PLACEHOLDER_FIELDS]
    if genus:
        encoded = encode_text(GENERA[number - FIRST])
        if len(encoded) > 12:
            raise RomError(f'Pokédex category {number} exceeds its native field')
        data[:12] = encoded.ljust(12, b'\0')
    struct.pack_into('<HH', data, 12, *DIMENSIONS[number - FIRST])
    return bytes(data)


def validate(project):
    rom = project.rom
    try:
        from . import native_dex_entries
        if native_dex_entries.recognize(rom):
            return native_dex_entries.validate(project)
        from . import dex_starter_rows, native_dex_packed
        packed = native_dex_packed.recognize(rom)
        def live_row(number):
            if packed:
                return native_dex_packed.unpack(rom.read(guard.DEX_TABLE + number * 28, 28))
            return rom.read(guard.DEX_TABLE + number * guard.ROW_SIZE, guard.ROW_SIZE)
        extended = dex_starter_rows.recognize(rom)
        if (rom.read(guard.CODE, 12) != GUARD and not extended) or rom.read(guard.MASK, 2) != guard.NEW_MASK:
            raise RomError('The expanded temporary dex guard differs')
        table = guard._mapping(rom)
        old = struct.unpack('<1199H', rom.read(table, 1199 * 2))
        if any(n >= (dex_starter_rows.FIRST if extended else FIRST) for n in old):
            raise RomError('A preexisting species uses a guarded dex number')
        expected = ((*range(906, 908), *range(FIRST, LAST + 1), *((960,) * 66)) if extended
                    else (960, 960, *range(FIRST, LAST + 1), *((960,) * 66)))
        if struct.unpack('<120H', rom.read(table + 1199 * 2, 240)) != expected:
            raise RomError('New-species temporary dex mappings differ')
        if extended:
            for number in (906, 907):
                if live_row(number) != dex_starter_rows.row(rom, number):
                    raise RomError(f'Starter Pokédex row {number} differs')
        first_row = live_row(FIRST)
        has_genera = first_row == _row(rom, FIRST, True)
        for number in range(FIRST, LAST + 1):
            if live_row(number) != _row(rom, number, has_genera):
                raise RomError(f'Temporary Pokédex row {number} differs')
        sentinel = live_row(guard.SENTINEL)
        original = rom.source[guard.PLACEHOLDER:guard.PLACEHOLDER + guard.ROW_SIZE]
        generic = rom.source[guard.DEX_TABLE:guard.DEX_TABLE + guard.PLACEHOLDER_FIELDS] + original[guard.PLACEHOLDER_FIELDS:]
        if sentinel not in (original, generic):
            raise RomError('The shared dex placeholder differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Pokédex dimensions: {error}'}]


def install(project):
    rom = project.rom
    guard.authorize(rom)
    if not guard.matches(project) or rom.read(guard.CODE, 12) != guard.AFTER:
        raise RomError('The original complete temporary dex guard is required')
    table = guard._mapping(rom)
    old = struct.unpack('<1199H', rom.read(table, 1199 * 2))
    if any(n >= FIRST for n in old):
        raise RomError('A preexisting species uses a guarded dex number')
    for number in range(FIRST, LAST + 1):
        pos = guard.DEX_TABLE + number * guard.ROW_SIZE
        if rom.read(pos, guard.ROW_SIZE) != rom.source[pos:pos + guard.ROW_SIZE]:
            raise RomError(f'Pokédex row {number} is already in use')
    with rom.transaction('Use native temporary Pokédex rows with known dimensions'):
        rom.write(guard.CODE, GUARD)
        for number in range(FIRST, LAST + 1):
            rom.write(table + (guard.FIRST + number - 906 - 1) * 2, struct.pack('<H', number))
            rom.write(guard.DEX_TABLE + number * guard.ROW_SIZE, _row(rom, number))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'species': len(DIMENSIONS), 'first_national': FIRST, 'last_national': LAST,
            'independent_dex_records': False}


def install_categories(project):
    rom = project.rom
    guard.authorize(rom)
    issues = validate(project)
    if issues:
        raise RomError(issues[0]['message'])
    for number in range(FIRST, LAST + 1):
        if rom.read(guard.DEX_TABLE + number * guard.ROW_SIZE, guard.ROW_SIZE) != _row(rom, number):
            raise RomError('Pokédex categories have already been installed')
    with rom.transaction('Use existing Pokédex category fields for new species'):
        for number in range(FIRST, LAST + 1):
            rom.write(guard.DEX_TABLE + number * guard.ROW_SIZE, _row(rom, number, True))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'species': len(GENERA), 'first_national': FIRST, 'last_national': LAST}
