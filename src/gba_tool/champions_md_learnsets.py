"""Add Champions learnsets to the native move reminder."""

from hashlib import sha256
import json
from pathlib import Path
import struct

from . import dex_alias_guard, teaching_extra, teaching_legacy
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .table_compaction import _holes
from .wind_abilities import _assemble, _call


NOTICE = 'https://news.pokemon-home.com/en/page/877.html'
PAIRS = (
    (244, '自我暗示', (
        (65, 65, '胡地'), (121, 121, '宝石海星'), (122, 122, '魔墙人偶'),
        (355, 303, '大嘴娃'), (359, 334, '七夕青鸟'), (385, 351, '飘浮泡泡'),
        (376, 359, '阿勃梭鲁'), (460, 407, '罗丝雷朵'), (514, 461, '玛狃拉'),
        (532, 479, '洛托姆'), (955, 479, '加热洛托姆'), (956, 479, '清洗洛托姆'),
        (957, 479, '结冰洛托姆'), (958, 479, '旋转洛托姆'), (959, 479, '切割洛托姆'),
        (563, 510, '酷豹'), (571, 518, '梦梦蚀'), (584, 531, '差不多娃娃'),
        (616, 563, '死神棺'), (738, 685, '胖甜妮'), (833, 780, '老翁龙'),
        (1273, 979, '弃世猴'),
    )),
    (303, '偷懒', ((553, 500, '炎武王'),)),
    (355, '羽栖', ((15, 15, '大针蜂'), (688, 635, '三首恶龙'))),
    (366, '顺风', ((640, 587, '电飞鼠'),)),
    (472, '奇妙空间', ((197, 197, '月亮伊布'),)),
    (583, '嬉闹', (
        (134, 134, '水伊布'), (135, 135, '雷伊布'), (136, 136, '火伊布'),
        (196, 196, '太阳伊布'), (197, 197, '月亮伊布'),
        (523, 470, '叶伊布'), (524, 471, '冰伊布'),
    )),
)

# Wonder Room is already available to Umbreon through native TM slot 70.
ADDITIONS = tuple(sorted((species, move) for move, _, rows in PAIRS if move != 472
                         for species, _, _ in rows))
DATA = b''.join(struct.pack('<2H', *row) for row in (*ADDITIONS, (0, 0)))
MC_SOURCE = ('https://github.com/smogon/pokemon-showdown/blob/'
             'd3de52a17868aa22e6f5af251a68b86f573b75b1/data/mods/champions/learnsets.ts')
MC_ROWS = (
    (498, 445, '烈咬陆鲨', ((332, '燕返'), (525, '龙尾'))),
    (1085, 876, '爱管侍', ((273, '祈愿'), (356, '重力'), (361, '治愈之愿'), (1004, '精神噪音'))),
    (1111, 812, '轰擂金刚猩', ((38, '舍身冲撞'), (264, '真气拳'))),
    (1114, 815, '闪焰王牌', ((189, '掷泥'), (479, '击落'))),
    (1117, 818, '千面避役', ((244, '自我暗示'), (314, '空气利刃'), (410, '真空波'), (479, '击落'))),
    (1155, 853, '八爪武师', ((183, '音速拳'), (480, '山岚摔'), (973, '泼冷水'))),
    (1164, 863, '喵头目', ((44, '咬住'), (282, '拍落'), (283, '蛮干'), (332, '燕返'))),
    (1166, 865, '葱游兵', ((163, '劈开'), (297, '羽毛舞'), (332, '燕返'))),
    (1178, 876, '爱管侍', ((47, '唱歌'), (273, '祈愿'), (1001, '魅诱之声'))),
    (1292, 998, '戟脊龙', ((524, '冰息'),)),
)
MC_ADDITIONS = tuple((species, move) for species, _, _, moves in MC_ROWS for move, _ in moves)
MC_DATA = b''.join(struct.pack('<2H', *row) for row in (*sorted(ADDITIONS + MC_ADDITIONS), (0, 0)))
MC_PROFILE_ROWS = (
    (397, 373, '暴飞龙', ((46, '吼叫'), (163, '劈开'), (189, '掷泥'), (332, '燕返'), (355, '羽栖'), (366, '顺风'))),
    (821, 768, '具甲武者', ((400, '暗袭要害'), (458, '二连击'), (971, '虫扑'), (973, '泼冷水'))),
    (1150, 849, '颤弦蝾螈', ((192, '电磁炮'), (451, '充电光束'), (508, '换挡'), (972, '起草'), (1004, '精神噪音'))),
    (1151, 849, '颤弦蝾螈', ((451, '充电光束'), (570, '抛物面充电'), (602, '磁场操控'), (972, '起草'), (1004, '精神噪音'))),
    (1172, 871, '啪嚓海胆', ((220, '分担痛楚'), (451, '充电光束'))),
    (1225, 931, '怒鹦哥', ((642, '猛扑'),)),
)
MC_PROFILE_ADDITIONS = tuple((species, move) for species, _, _, moves in MC_PROFILE_ROWS for move, _ in moves)
MC_PROFILE_DATA = b''.join(struct.pack('<2H', *row)
                           for row in (*sorted(ADDITIONS + MC_ADDITIONS + MC_PROFILE_ADDITIONS), (0, 0)))
MC_ROSTER_ROWS = (
    (40, 40, '胖可丁', (
        (220, '分担痛楚'), (244, '自我暗示'), (264, '真气拳'), (282, '拍落'),
        (283, '蛮干'), (352, '水之波动'), (585, '月亮之力'),
    )),
    (53, 53, '猫老大', (
        (38, '舍身冲撞'), (46, '吼叫'), (104, '影子分身'), (220, '分担痛楚'),
        (244, '自我暗示'), (282, '拍落'), (283, '蛮干'), (332, '燕返'), (352, '水之波动'),
    )),
    (83, 83, '大葱鸭', ((972, '起草'),)),
    (122, 122, '魔墙人偶', ((259, '无理取闹'), (451, '充电光束'))),
    (368, 317, '吞食兽', (
        (38, '舍身冲撞'), (282, '拍落'), (352, '水之波动'), (499, '清除之烟'), (748, '大快朵颐'),
    )),
    (726, 673, '坐骑山羊', ((46, '吼叫'), (189, '掷泥'), (283, '蛮干'))),
    (866, 53, '猫老大', (
        (38, '舍身冲撞'), (46, '吼叫'), (104, '影子分身'), (109, '奇异之光'),
        (163, '劈开'), (174, '诅咒'), (244, '自我暗示'), (282, '拍落'),
        (283, '蛮干'), (332, '燕返'), (352, '水之波动'), (479, '击落'),
    )),
    (1129, 828, '狐大盗', ((46, '吼叫'), (104, '影子分身'), (623, '迎头一击'), (972, '起草'))),
)
MC_ROSTER_ADDITIONS = tuple((species, move) for species, _, _, moves in MC_ROSTER_ROWS for move, _ in moves)
MC_ROSTER_DATA = b''.join(struct.pack('<2H', *row)
                          for row in (*sorted(ADDITIONS + MC_ADDITIONS + MC_PROFILE_ADDITIONS
                                              + MC_ROSTER_ADDITIONS), (0, 0)))
PYROAR_REMINDER_MOVES = ((38, '舍身冲撞'), (46, '吼叫'), (189, '掷泥'), (488, '蓄能焰袭'))
MB_ROSTER_ROWS = (
    (45, 45, '霸王花', ((491, '酸液炸弹'),)),
    (211, 211, '千针鱼', (
        (38, '舍身冲撞'), (174, '诅咒'), (180, '怨恨'), (220, '分担痛楚'), (917, '毒千针'),
    )),
    (279, 254, '蜥蜴王', (
        (38, '舍身冲撞'), (46, '吼叫'), (264, '真气拳'), (332, '燕返'),
        (407, '龙之俯冲'), (410, '真空波'), (525, '龙尾'), (967, '断尾'),
    )),
    (282, 257, '火焰鸡', (
        (38, '舍身冲撞'), (46, '吼叫'), (136, '飞膝踢'), (189, '掷泥'),
        (264, '真气拳'), (282, '拍落'), (410, '真空波'),
    )),
    (285, 260, '巨沼怪', (
        (46, '吼叫'), (264, '真气拳'), (282, '拍落'), (392, '水流环'), (479, '击落'), (913, '波动冲'),
    )),
    (355, 303, '大嘴娃', (
        (38, '舍身冲撞'), (207, '虚张声势'), (223, '爆裂拳'), (282, '拍落'), (305, '剧毒牙'),
    )),
    (400, 376, '巨金怪', (
        (38, '舍身冲撞'), (153, '大爆炸'), (189, '掷泥'), (207, '虚张声势'),
        (244, '自我暗示'), (264, '真气拳'), (325, '暗影拳'), (332, '燕返'), (356, '重力'),
    )),
    (451, 398, '姆克鹰', ((143, '神鸟猛击'), (207, '虚张声势'), (314, '空气利刃'), (366, '顺风'))),
    (571, 518, '梦梦蚀', ((104, '影子分身'), (451, '充电光束'))),
    (598, 545, '蜈蚣王', ((458, '二连击'), (491, '酸液炸弹'), (971, '虫扑'), (972, '起草'))),
    (613, 560, '头巾混混', (
        (38, '舍身冲撞'), (46, '吼叫'), (162, '愤怒门牙'), (174, '诅咒'), (180, '怨恨'),
        (223, '爆裂拳'), (259, '无理取闹'), (282, '拍落'), (283, '蛮干'), (479, '击落'), (525, '龙尾'),
    )),
    (657, 604, '麻麻鳗鱼王', (
        (109, '奇异之光'), (162, '愤怒门牙'), (264, '真气拳'), (268, '充电'),
        (282, '拍落'), (305, '剧毒牙'), (525, '龙尾'), (642, '猛扑'),
    )),
    (721, 668, '火炎狮', PYROAR_REMINDER_MOVES),
    (740, 687, '乌贼王', (
        (104, '影子分身'), (180, '怨恨'), (244, '自我暗示'), (259, '无理取闹'),
        (282, '拍落'), (332, '燕返'), (356, '重力'), (458, '二连击'), (642, '猛扑'),
    )),
    (742, 689, '龟足巨铠', ((458, '二连击'), (973, '泼冷水'), (982, '水波刀'))),
    (744, 691, '毒藻龙', ((180, '怨恨'), (189, '掷泥'), (491, '酸液炸弹'))),
    (999, 668, '火炎狮', PYROAR_REMINDER_MOVES),
    (1016, 904, '万针鱼', ((38, '舍身冲撞'), (174, '诅咒'), (180, '怨恨'), (220, '分担痛楚'))),
    (1163, 861, '长毛巨魔', ((264, '真气拳'), (575, '抛下狠话'))),
    (1171, 870, '列阵兵', ((244, '自我暗示'), (282, '拍落'), (283, '蛮干'), (458, '二连击'), (642, '猛扑'))),
    (1266, 972, '墓扬犬', ((207, '虚张声势'),)),
    (1273, 979, '弃世猴', ((223, '爆裂拳'), (259, '无理取闹'), (480, '山岚摔'))),
    (1294, 1000, '赛富豪', ((325, '暗影拳'),)),
)
MB_ROSTER_ADDITIONS = tuple((species, move) for species, _, _, moves in MB_ROSTER_ROWS for move, _ in moves)
MB_ROSTER_DATA = b''.join(struct.pack('<2H', *row)
                          for row in (*sorted(ADDITIONS + MC_ADDITIONS + MC_PROFILE_ADDITIONS
                                              + MC_ROSTER_ADDITIONS + MB_ROSTER_ADDITIONS), (0, 0)))
MAGIC = b'MDLEARN1'
LINKED_MAGIC = b'MDLEARN2'
MA_MANIFEST = Path(__file__).with_name('data') / 'champions_ma_reminder.json'
MA_SHA256 = '668f269805b1f6e6c3071b80e357c56817af1ca97888faa449fe5f8b252cd925'
MA_PROFILES_MANIFEST = MA_MANIFEST.with_name('champions_ma_forms_reminder.json')
MA_PROFILES_SHA256 = 'e9ee3942c6d8fefd17084f981f22696b82a63f0ee00b75e6e9e2be72db61d00e'
SV_PAYLOAD = MA_MANIFEST.with_name('sv_next81_reminder.bin')
SV_SHA256 = '3371f760b09e78416d8c0b008f51c63e38ac3cf9f7c94543afbb4ef53a344e7c'
MD_MANIFEST = MA_MANIFEST.with_name('champions_md_reminder.json')
MD_SHA256 = '8738b7455378898f56f61fb9d44ad14765e29a64750e92d4d30b043739bffdce'
MD_SOURCE = ('https://github.com/smogon/pokemon-showdown/blob/'
             'fa76963dc18f29769c412915476caec2864aff5a/data/mods/champions/learnsets.ts')
MENU_ENTRY = GBA_BASE + teaching_legacy.ADDRESS + 233
LEGAL_ENTRY = GBA_BASE + teaching_legacy.ADDRESS + 129
LEGAL_FIELD = 0x1F019B0
MENU_CAPACITY = 24


def _next_chunk(linked):
    if not linked:
        return ()
    # A zero species ends the chunk, with the next ROM pointer in its second word.
    return ('label', 'chunk'), ('h', 0x687F, 0x2F00), ('b', 1, 'loop'), ('b', 14, 'done')


def menu_code(table, *, linked=False):
    # R0 is a party record, R1 is the output list or NULL for a presence test.
    duplicate_checks = []
    for offset in (44, 46, 48, 50):
        duplicate_checks.extend((
            ('h', 0x882B | (offset // 2 << 6), 0x4293),
            ('b', 0, 'next'),
        ))
    return _assemble([
        ('h', 0xB5F0, 0x0005, 0x000E), *_call(MENU_ENTRY),
        ('h', 0x0004, 0x2E00), ('b', 1, 'start'),
        ('h', 0x2C00), ('b', 1, 'done'),
        ('label', 'start'), ('ldr', 7, table),
        ('label', 'loop'), ('h', 0x883A, 0x2A00), ('b', 0, 'chunk' if linked else 'done'),
        ('h', 0x8C28, 0x4290), ('b', 1, 'next'),
        ('h', 0x887A), *duplicate_checks,
        ('h', 0x2E00), ('b', 1, 'store'),
        ('h', 0x2401), ('b', 14, 'done'),
        ('label', 'store'), ('h', 0x2C00 | MENU_CAPACITY), ('b', 2, 'done'),
        ('h', 0x0063, 0x52F2, 0x3401),
        ('label', 'next'), ('h', 0x3704), ('b', 14, 'loop'),
        ('label', 'done'), ('h', 0x0020, 0xBDF0),
        *_next_chunk(linked),
        ('label', 'call'), ('h', 0x4718),
    ])


def legal_code(table, *, linked=False):
    # Preserve every original answer. The extra-teaching mask uses bit 2.
    return _assemble([
        ('h', 0xB5F0, 0x0004, 0x000D, 0x0016), *_call(LEGAL_ENTRY),
        ('h', 0x2800), ('b', 1, 'done'),
        ('h', 0x0776), ('b', 5, 'done'),
        ('h', 0x8C24), ('ldr', 7, table),
        ('label', 'loop'), ('h', 0x883A, 0x2A00), ('b', 0, 'chunk' if linked else 'done'),
        ('h', 0x42A2), ('b', 1, 'next'),
        ('h', 0x887A, 0x42AA), ('b', 0, 'valid'),
        ('label', 'next'), ('h', 0x3704), ('b', 14, 'loop'),
        ('label', 'valid'), ('h', 0x2004),
        ('label', 'done'), ('h', 0xBDF0),
        *_next_chunk(linked),
        ('label', 'call'), ('h', 0x4718),
    ])


def _menu_owner(table, *, linked=False):
    return menu_code(table, linked=linked) + (LINKED_MAGIC if linked else MAGIC) + struct.pack('<I', table)


def _old_layout(rom):
    bundle = rom.pointer(0x6E0B8) - 257
    bit_reference = teaching_extra.READER.index(struct.pack('<I', 0x09F10400))
    bits = rom.pointer(bundle + 104 + bit_reference)
    expected_bundle = teaching_legacy._bundle(bundle, bits, teaching_legacy.ADDRESS)
    expected_hooks = teaching_legacy._hooks(bundle, teaching_legacy.ADDRESS)
    cell = expected_bundle.index(struct.pack('<I', MENU_ENTRY), 256, 344)
    return bundle, cell, expected_bundle, expected_hooks


def _validate_identities(project):
    rom, adapter = project.rom, project.adapter
    from .native_next103_species import grown_layout
    if (rom.sha256 != VERIFIED_SHA256
            or (adapter.species_count != 1320 and grown_layout(rom) is None)):
        raise RomError('Champions learnset extension requires the verified species layout')
    dex = dex_alias_guard._mapping(rom)
    for move, name, rows in PAIRS:
        if adapter.get_record('moves', move)['name'].strip() != name:
            raise RomError(f'Champions learnset move identity differs for {move}')
        for species, national, expected_name in rows:
            native_name = adapter.get_record('species', species)['name'].strip()
            native_dex = struct.unpack('<H', rom.read(dex + (species - 1) * 2, 2))[0]
            if (native_name, native_dex) != (expected_name, national):
                raise RomError(f'Champions learnset species identity differs for {species}')
    if (adapter.get_record('tm_moves', 70)['move'] != 472
            or not adapter.get_record('tm', 197)['compatible'][70]):
        raise RomError('Existing Umbreon Wonder Room compatibility differs')


def _validate_profile_identities(project, rows):
    rom, adapter = project.rom, project.adapter
    dex = dex_alias_guard._mapping(rom)
    for species, national, name, moves in rows:
        record = adapter.get_record('species', species)
        number = struct.unpack('<H', rom.read(dex + 2 * (species - 1), 2))[0]
        if (number, record['name'].strip()) != (national, name):
            raise RomError(f'Champions reminder species identity differs for {species}')
        for move, move_name in moves:
            if adapter.get_record('moves', move)['name'].strip() != move_name:
                raise RomError(f'Champions reminder move identity differs for {move}')


def table_data(rom, table):
    for payload in (DATA, MC_DATA, MC_PROFILE_DATA, MC_ROSTER_DATA, MB_ROSTER_DATA):
        if (table, table + len(payload)) in rom.allocations and rom.read(table, len(payload)) == payload:
            return payload
    raise RomError('Champions reminder move table differs')


def ma_rows():
    raw = MA_MANIFEST.read_bytes()
    if sha256(raw).hexdigest() != MA_SHA256:
        raise RomError('Champions M-A reminder manifest differs')
    return json.loads(raw)


def ma_profiles():
    raw = MA_PROFILES_MANIFEST.read_bytes()
    if sha256(raw).hexdigest() != MA_PROFILES_SHA256:
        raise RomError('Champions M-A mapped reminder manifest differs')
    return json.loads(raw)


def sv_payload():
    data = SV_PAYLOAD.read_bytes()
    if sha256(data).hexdigest() != SV_SHA256:
        raise RomError('Scarlet/Violet reminder manifest differs')
    return data


def md_profiles():
    raw = MD_MANIFEST.read_bytes()
    if sha256(raw).hexdigest() != MD_SHA256:
        raise RomError('Champions M-D reminder manifest differs')
    return json.loads(raw)


def _mapped_rows(profiles):
    return [(row['native_id'], row['national'], row['name'], row['pairs']) for row in profiles]


def _mapped_payload(profiles):
    return b''.join(struct.pack('<HH', row['native_id'], move)
                    for row in profiles for move, _ in row['pairs'])


def _ma_payload(rows):
    pairs = list(struct.iter_unpack('<HH', MB_ROSTER_DATA[:-4]))
    pairs.extend((species, move) for species, _, _, moves in rows for move, _ in moves)
    if len(set(pairs)) != len(pairs):
        raise RomError('Champions reminder contains duplicate rows')
    return b''.join(struct.pack('<HH', *pair) for pair in sorted(pairs))


def _linked_regions(rom, table, payload):
    regions = []
    allocations = dict(rom.allocations)
    while payload:
        size = allocations.get(table, table) - table
        if table < 0 or table % 4 or size < 12 or size % 4 or size - 8 > len(payload):
            raise RomError('Champions reminder chunk allocation differs')
        data = rom.read(table, size)
        if data[:-4] != payload[:size - 8] + b'\0' * 4:
            raise RomError('Champions reminder chunk data differs')
        regions.append((table, data))
        payload = payload[size - 8:]
        next_pointer, = struct.unpack_from('<I', data, size - 4)
        if payload and not next_pointer:
            raise RomError('Champions reminder chunk chain length differs')
        table = next_pointer - GBA_BASE
    return regions, table + GBA_BASE


def _owner(project, bundle, cell, expected_bundle, expected_hooks, *, include_regions=False):
    rom = project.rom
    def operand(offset):
        target = rom.pointer(offset)
        if target < 1 or target % 4 != 1:
            raise RomError('Champions reminder Thumb pointer differs')
        return target - 1

    menu_live = operand(bundle + cell)
    legal_live = operand(LEGAL_FIELD)
    from .native_tauros_teaching import unwrap
    menu, legal, form_programs = unwrap(project, menu_live, legal_live)
    signature = menu + len(menu_code(0))
    linked = rom.read(signature, len(MAGIC)) != MAGIC
    if linked:
        signature = menu + len(menu_code(0, linked=True))
        if rom.read(signature, len(LINKED_MAGIC)) != LINKED_MAGIC:
            raise RomError('Champions reminder owner signature differs')
    table = rom.pointer(signature + len(MAGIC))
    rows = ma_rows() if linked else ()
    data = MB_ROSTER_DATA if linked else table_data(rom, table)
    table_regions = [(table, data)]
    profiles = ()
    sv_regions = []
    md = ()
    if linked:
        table_regions, next_pointer = _linked_regions(rom, table, _ma_payload(rows))
        final_link = table_regions[-1][0] + len(table_regions[-1][1]) - 4
        if next_pointer:
            profiles = ma_profiles()
            extra_regions, end = _linked_regions(rom, next_pointer - GBA_BASE, _mapped_payload(profiles))
            mapped_tail_link = extra_regions[-1][0] + len(extra_regions[-1][1]) - 4
            table_regions.extend(extra_regions)
            if end:
                sv_regions, end = _linked_regions(rom, end - GBA_BASE, sv_payload())
                sv_tail_link = sv_regions[-1][0] + len(sv_regions[-1][1]) - 4
                table_regions.extend(sv_regions)
            if end:
                md = md_profiles()
                md_regions, end = _linked_regions(rom, end - GBA_BASE, _mapped_payload(md))
                if end:
                    raise RomError('Champions M-D reminder chain has unexpected entries')
                table_regions.extend(md_regions)
    programs = [(menu, _menu_owner(GBA_BASE + table, linked=linked)),
                (legal, legal_code(GBA_BASE + table, linked=linked))]
    for start, payload in programs:
        if (start, start + len(payload)) not in rom.allocations or rom.read(start, len(payload)) != payload:
            raise RomError('Champions reminder program or move table differs')
    expected_menu = bytearray(expected_bundle)
    struct.pack_into('<I', expected_menu, cell, GBA_BASE + menu_live + 1)
    expected_legal = expected_hooks[0x1F019AC][:4] + struct.pack('<I', GBA_BASE + legal_live + 1)
    from .native_dlc_evolution_sites import normalize_tutor_dispatch
    actual_bundle, _ = normalize_tutor_dispatch(rom, bundle, rom.read(bundle, len(expected_bundle)))
    if (actual_bundle != bytes(expected_menu)
            or rom.read(0x1F019AC, 8) != expected_legal
            or any(rom.read(at, len(data)) != data for at, data in expected_hooks.items()
                   if at != 0x1F019AC)):
        raise RomError('Champions reminder changes unrelated native bytes')
    _validate_identities(project)
    if data != DATA:
        _validate_profile_identities(project, MC_ROWS)
    if len(data) >= len(MC_PROFILE_DATA):
        _validate_profile_identities(project, MC_PROFILE_ROWS)
    if len(data) >= len(MC_ROSTER_DATA):
        _validate_profile_identities(project, MC_ROSTER_ROWS)
    if data == MB_ROSTER_DATA:
        _validate_profile_identities(project, MB_ROSTER_ROWS)
    if linked:
        _validate_profile_identities(project, rows)
    if profiles:
        _validate_profile_identities(project, _mapped_rows(profiles))
    if md:
        _validate_profile_identities(project, _mapped_rows(md))
    if include_regions:
        return [*programs, *table_regions, *form_programs]
    owners = {'menu': menu, 'legal': legal, 'table': table}
    if linked:
        owners.update(final_link=final_link, mapped=bool(profiles))
    if profiles:
        owners.update(mapped_tail_link=mapped_tail_link, sv=bool(sv_regions))
    if sv_regions:
        owners.update(sv_tail_link=sv_tail_link, md=bool(md))
    return owners


def recognizes_legacy_extension(project, bundle, expected_bundle, expected_hooks):
    """Authenticate only the two replaced operands, leaving all other owners intact."""
    cell = expected_bundle.index(struct.pack('<I', MENU_ENTRY), 256, 344)
    return _owner(project, bundle, cell, expected_bundle, expected_hooks, include_regions=True)


def validate(project):
    # The legacy validator recognizes this exact extension and its older layouts.
    return teaching_extra.validate(project)


def install(project):
    rom = project.rom
    if teaching_extra.validate(project):
        raise RomError('Champions learnsets require the complete original reminder extension')
    bundle, cell, expected_bundle, expected_hooks = _old_layout(rom)
    if (rom.read(bundle, len(expected_bundle)) != expected_bundle
            or any(rom.read(site, len(data)) != data for site, data in expected_hooks.items())):
        raise RomError('Champions learnsets require the unchanged reminder entry points')
    _validate_identities(project)
    with rom.transaction('Apply the December 2 Pokémon Champions learnsets'):
        table = _allocate_best(rom, len(DATA), 0, len(rom.data))
        rom.write(table, DATA)
        menu_code_data = _menu_owner(GBA_BASE + table)
        legality_code_data = legal_code(GBA_BASE + table)
        menu = _allocate_best(rom, len(menu_code_data), 0, len(rom.data))
        legal = _allocate_best(rom, len(legality_code_data), 0, len(rom.data))
        rom.write(menu, menu_code_data)
        rom.write(legal, legality_code_data)
        rom.write_pointer(bundle + cell, menu + 1)
        rom.write_pointer(LEGAL_FIELD, legal + 1)
        issues = teaching_extra.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'source': NOTICE, 'added': len(ADDITIONS), 'already_available': 1,
            'owners': {'menu': menu, 'legal': legal, 'table': table},
            'bytes': len(DATA) + len(menu_code_data) + len(legality_code_data), 'extra_ram': 0}


def _extend_mc(project, old, new, label):
    rom = project.rom
    if teaching_extra.validate(project):
        raise RomError('Champions M-C learnsets require the existing validated reminder')
    layout = _old_layout(rom)
    owners = _owner(project, *layout)
    previous = owners['table']
    if table_data(rom, previous) != old:
        raise RomError('The required Champions reminder data revision differs')
    # The form fields identify the import targets before their IDs are written to the reminder.
    adapter = project.adapter
    if new == MC_DATA and [adapter.get_record('species', i)['gender_ratio'] for i in (1085, 1178)] != [0, 254]:
        raise RomError('Champions M-C Indeedee form identities differ')
    if new == MC_PROFILE_DATA and [adapter.get_record('species', i)['abilities'][1] for i in (1150, 1151)] != [57, 58]:
        raise RomError('Champions M-C Toxtricity form identities differ')
    if new == MC_ROSTER_DATA and [adapter.get_record('species', i)['types'] for i in (53, 866)] != [[0, 0], [17, 17]]:
        raise RomError('Champions M-C Persian form identities differ')
    if new == MB_ROSTER_DATA:
        if adapter.get_record('species', 211)['types'] != [11, 3]:
            raise RomError('Champions M-B Qwilfish form differs')
        if [adapter.get_record('species', i)['gender_ratio'] for i in (721, 999)] != [0, 191]:
            raise RomError('Champions M-B Pyroar forms differ')
    with rom.transaction(label):
        rom.release(previous, previous + len(old))
        table = _allocate_best(rom, len(new), 0, len(rom.data))
        rom.write(table, new)
        rom.write(owners['menu'], _menu_owner(GBA_BASE + table))
        rom.write(owners['legal'], legal_code(GBA_BASE + table))
        owners = _owner(project, *layout)
        issues = teaching_extra.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'source': MC_SOURCE, 'added': (len(new) - len(old)) // 4, 'table_bytes': len(new),
            'bytes_added': len(new) - len(old), 'extra_ram': 0, 'owners': owners}


def install_mc(project):
    return _extend_mc(project, DATA, MC_DATA, 'Extend the native move reminder with Pokémon Champions M-C learnsets')


def install_mc_profiles(project):
    return _extend_mc(project, MC_DATA, MC_PROFILE_DATA, 'Expand the native move reminder for more M-C Pokémon')


def install_mc_roster(project):
    return _extend_mc(project, MC_PROFILE_DATA, MC_ROSTER_DATA, 'Complete the M-C recruit move reminder rows')


def install_mb_roster(project):
    return _extend_mc(project, MC_ROSTER_DATA, MB_ROSTER_DATA, 'Complete the M-B recruit move reminder rows')


def _install_chunks(rom, payload):
    pools = [(start, end) for start, end, _ in rom.free_ranges] + rom.recycled_ranges
    holes = [((start + 3) & ~3, end & ~3) for start, end in _holes(pools, rom.allocations)]
    chunks = []
    for start, end in sorted(holes, key=lambda hole: hole[1] - hole[0]):
        # Spend smaller usable holes first to preserve room for indivisible assets.
        capacity = end - start - 8
        if capacity < 4:
            continue
        data, payload = payload[:capacity], payload[capacity:]
        chunks.append((rom.allocate(len(data) + 8, at=start), data))
        if not payload:
            break
    if payload:
        raise RomError('Approved fragments cannot fit the linked reminder data')
    addresses = [GBA_BASE + start for start, _ in chunks] + [0]
    for index, (start, data) in enumerate(chunks):
        rom.write(start, data + struct.pack('<II', 0, addresses[index + 1]))
    return addresses[0], len(chunks)


def install_ma_roster(project):
    rom = project.rom
    if teaching_extra.validate(project):
        raise RomError('Champions M-A learnsets require the existing validated reminder')
    layout = _old_layout(rom)
    owners = _owner(project, *layout)
    previous = owners['table']
    if table_data(rom, previous) != MB_ROSTER_DATA:
        raise RomError('The required Champions reminder data revision differs')
    payload = _ma_payload(ma_rows())
    menu_size = len(_menu_owner(0, linked=True))
    legal_size = len(legal_code(0, linked=True))
    with rom.transaction('Add M-A recruit moves to the native reminder'):
        rom.release(previous, previous + len(MB_ROSTER_DATA))
        rom.release(owners['menu'], owners['menu'] + len(_menu_owner(0)))
        rom.release(owners['legal'], owners['legal'] + len(legal_code(0)))
        menu = _allocate_best(rom, menu_size, 0, len(rom.data))
        legal = _allocate_best(rom, legal_size, 0, len(rom.data))
        table, chunks = _install_chunks(rom, payload)
        rom.write(menu, _menu_owner(table, linked=True))
        rom.write(legal, legal_code(table, linked=True))
        rom.write_pointer(layout[0] + layout[1], menu + 1)
        rom.write_pointer(LEGAL_FIELD, legal + 1)
        issues = teaching_extra.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'added': (len(payload) - len(MB_ROSTER_DATA) + 4) // 4, 'chunks': chunks,
            'table_bytes': len(payload) + chunks * 8, 'runtime_bytes': menu_size + legal_size,
            'extra_ram': 0, 'owners': {'menu': menu, 'legal': legal, 'table': table - GBA_BASE}}


def install_ma_profiles(project):
    rom = project.rom
    if teaching_extra.validate(project):
        raise RomError('Champions mapped profiles require the existing validated reminder')
    owners = _owner(project, *_old_layout(rom))
    if 'final_link' not in owners or owners['mapped']:
        raise RomError('Champions mapped profiles require the next62 reminder rows')
    profiles = ma_profiles()
    for row in profiles:
        native = project.adapter.get_record('species', row['native_id'])
        if any(native[field] != value for field, value in row['identity_proof'].items()):
            raise RomError(f"Champions mapped reminder form differs for {row['native_id']}")
    payload = _mapped_payload(profiles)
    new = set(struct.iter_unpack('<HH', payload))
    if len(new) * 4 != len(payload) or new.intersection(struct.iter_unpack('<HH', _ma_payload(ma_rows()))):
        raise RomError('Champions mapped reminder contains duplicate rows')
    with rom.transaction('Add mapped Champions M-A moves to the native reminder'):
        table, chunks = _install_chunks(rom, payload)
        rom.write_pointer(owners['final_link'], table - GBA_BASE)
        issues = teaching_extra.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'added': len(new), 'species_profiles': len(profiles), 'chunks': chunks,
            'allocated_bytes': len(payload) + chunks * 8, 'tail_link': owners['final_link'], 'extra_ram': 0}


def install_sv(project):
    rom = project.rom
    if teaching_extra.validate(project):
        raise RomError('Scarlet/Violet lessons require the complete native reminder')
    owners = _owner(project, *_old_layout(rom))
    if 'mapped_tail_link' not in owners or owners['sv']:
        raise RomError('Scarlet/Violet lessons require the existing mapped Champions reminder rows')
    payload = sv_payload()
    pairs = tuple(struct.iter_unpack('<HH', payload))
    if (pairs != tuple(sorted(set(pairs)))
            or set(pairs).intersection(struct.iter_unpack('<HH', _ma_payload(ma_rows())))
            or set(pairs).intersection(struct.iter_unpack('<HH', _mapped_payload(ma_profiles())))):
        raise RomError('Scarlet/Violet reminder contains duplicate rows')
    with rom.transaction('Add Scarlet/Violet lessons to the native move reminder'):
        table, chunks = _install_chunks(rom, payload)
        rom.write_pointer(owners['mapped_tail_link'], table - GBA_BASE)
        issues = teaching_extra.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'added': len(pairs), 'species': len({species for species, _ in pairs}), 'chunks': chunks,
            'allocated_bytes': len(payload) + chunks * 8, 'tail_link': owners['mapped_tail_link'], 'extra_ram': 0}


def install_md(project):
    rom = project.rom
    if teaching_extra.validate(project):
        raise RomError('Champions M-D learnsets require the complete native reminder')
    owners = _owner(project, *_old_layout(rom))
    if 'sv_tail_link' not in owners or owners['md']:
        raise RomError('Champions M-D learnsets require the existing Scarlet/Violet reminder rows')
    profiles = md_profiles()
    payload = _mapped_payload(profiles)
    pairs = tuple(struct.iter_unpack('<HH', payload))
    previous = _ma_payload(ma_rows()) + _mapped_payload(ma_profiles()) + sv_payload()
    if (not pairs or pairs != tuple(sorted(set(pairs)))
            or set(pairs).intersection(struct.iter_unpack('<HH', previous))):
        raise RomError('Champions M-D reminder contains duplicate rows')
    _validate_profile_identities(project, _mapped_rows(profiles))
    with rom.transaction('Add Champions M-D recruit moves to the native reminder'):
        table, chunks = _install_chunks(rom, payload)
        rom.write_pointer(owners['sv_tail_link'], table - GBA_BASE)
        issues = teaching_extra.validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'source': MD_SOURCE, 'added': len(pairs), 'species': len(profiles), 'chunks': chunks,
            'allocated_bytes': len(payload) + chunks * 8, 'tail_link': owners['sv_tail_link'],
            'table': table - GBA_BASE, 'extra_ram': 0}
