"""Add Paldean Pokémon to proven existing Hoenn land tables."""

from dataclasses import dataclass
from functools import lru_cache
import struct

from .native_coastal_encounters import _refs, _word
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256
from .word_scan import rom_range_words


@dataclass(frozen=True)
class LandSlot:
    area: tuple[int, int]
    location: str
    table: int
    info_field: int
    slot: int
    stock: int
    species: int
    name: str

    @property
    def field(self):
        return self.table + self.slot * 4 + 2


SLOTS = (
    LandSlot((24, 4), '卡绿隧道', 0x550DEC, 0xE17E80, 6, 370, 1251, '小锻匠'),
    LandSlot((24, 7), '石之洞窟 1F', 0x550E24, 0xE17E94, 6, 236, 1226, '盐石宝'),
    LandSlot((24, 9), '石之洞窟 B2F', 0x550FA4, 0xE17F20, 4, 66, 1263, '晶光芽'),
    LandSlot((24, 1), '流星瀑布 1F 内室', 0x55211C, 0xE1836C, 2, 674, 1227, '盐石垒'),
    LandSlot((24, 52), '新紫堇', 0x551E2C, 0xE182E0, 4, 100, 1259, '噗隆隆'),
)
EXTRA_SLOTS = (
    LandSlot((0, 19), '104 号道路', 0x550924, 0xE17D90, 7, 48, 1222, '迷你芙'),
    LandSlot((0, 29), '114 号道路', 0x550B88, 0xE17E08, 11, 358, 1242, '原野水母'),
    LandSlot((24, 15), '送神火山 1F', 0x550E94, 0xE17EBC, 5, 377, 1265, '墓仔狗'),
    LandSlot((24, 21), '送神火山外部', 0x55164C, 0xE180B0, 3, 660, 1256, '下石鸟'),
    LandSlot((24, 43), '冠军之路 1F', 0x550ECC, 0xE17ED0, 6, 64, 1228, '盐石巨灵'),
)
INLAND_SLOTS = (
    LandSlot((24, 8), '石之洞窟 B1F', 0x550E5C, 0xE17EA8, 5, 66, 1247, '虫滚泥'),
    LandSlot((24, 86), '熔岩队藏身处 1F', 0x5527D0, 0xE18510, 3, 74, 1229, '炭小侍'),
    LandSlot((24, 87), '熔岩队藏身处 2F 第一房', 0x552808, 0xE18524, 6, 74, 1249, '飘飘雏'),
    LandSlot((24, 88), '熔岩队藏身处 2F 第二房', 0x552840, 0xE18538, 4, 74, 1245, '热辣娃'),
    LandSlot((24, 94), '幻影之塔 1F', 0x552990, 0xE185B0, 6, 27, 1240, '纳噬草'),
    LandSlot((24, 46), '浅滩洞穴低潮入口', 0x552318, 0xE183D0, 3, 341, 1268, '走鲸'),
    LandSlot((24, 48), '浅滩洞穴低潮楼梯房', 0x552224, 0xE18394, 3, 341, 1290, '凉脊龙'),
    LandSlot((24, 53), '新紫堇内部', 0x5512A0, 0xE17FD4, 2, 652, 1232, '光蚪仔'),
)
PROGRESSION_SLOTS = (
    LandSlot((24, 4), '卡绿隧道', 0x550DEC, 0xE17E80, 7, 50, 1215, '布拨'),
    LandSlot((24, 4), '卡绿隧道', 0x550DEC, 0xE17E80, 10, 797, 1220, '狗仔包'),
    LandSlot((24, 7), '石之洞窟 1F', 0x550E24, 0xE17E94, 8, 41, 1211, '团珠蛛'),
    LandSlot((24, 8), '石之洞窟 B1F', 0x550E5C, 0xE17EA8, 9, 95, 1213, '豆蟋蟀'),
    LandSlot((24, 15), '送神火山 1F', 0x550E94, 0xE17EBC, 7, 377, 1236, '偶叫獒'),
    LandSlot((24, 21), '送神火山外部', 0x55164C, 0xE180B0, 4, 411, 1238, '滋汁鼹'),
)
HABITAT_SLOTS = (
    LandSlot((24, 9), '石之洞窟 B2F', 0x550FA4, 0xE17F20, 8, 41, 1244, '毛崖蟹'),
    LandSlot((24, 9), '石之洞窟 B2F', 0x550FA4, 0xE17F20, 9, 95, 1262, '拖拖蚓'),
    LandSlot((24, 0), '流星瀑布入口', 0x552098, 0xE18358, 1, 41, 1218, '一对鼠'),
    LandSlot((26, 0), '狩猎地带西北区', 0x551F3C, 0xE1831C, 9, 643, 1261, '摩托蜥'),
    LandSlot((26, 12), '狩猎地带东北区', 0x55277C, 0xE184FC, 7, 165, 1267, '缠红鹤'),
    LandSlot((26, 13), '狩猎地带东南区', 0x5526F8, 0xE184E8, 7, 164, 1225, '怒鹦哥'),
    LandSlot((24, 46), '浅滩洞穴低潮入口', 0x552318, 0xE183D0, 7, 341, 1234, '电海燕'),
)
DLC_PROGRESSION_SLOTS = (
    LandSlot((24, 15), '送神火山 1F', 0x550E94, 0xE17EBC, 8, 377, 1306, '斯魔茶'),
    LandSlot((24, 18), '送神火山 4F', 0x5515A4, 0xE18074, 8, 361, 1157, '怖思壶'),
    LandSlot((24, 22), '送神火山山顶', 0x551684, 0xE180C4, 8, 361, 1001, '永恒之花'),
    LandSlot((24, 29), '海底洞窟第二房', 0x551AA8, 0xE181DC, 8, 42, 1274, '土王'),
    LandSlot((24, 43), '冠军之路 1F', 0x550ECC, 0xE17ED0, 9, 357, 678, '劈斩司令'),
    LandSlot((24, 44), '冠军之路 B1F', 0x551FC0, 0xE18330, 9, 42, 1186, '铝钢龙'),
)
PARADOX_HOENN_SLOTS = (
    LandSlot((24, 98), '沙漠地下道', 0x552A70, 0xE18600, 10, 132, 1283, '沙铁皮'),
    LandSlot((24, 98), '沙漠地下道', 0x552A70, 0xE18600, 11, 132, 1278, '雄伟牙'),
    LandSlot((24, 107), '流星瀑布大吾洞窟', 0x552D10, 0xE186F0, 4, 827, 1281, '振翼发'),
    LandSlot((24, 100), '工匠之穴 1F', 0x552AE0, 0xE18628, 8, 235, 1282, '爬地翅'),
    LandSlot((24, 49), '浅滩洞穴低潮下层', 0x55225C, 0xE183A8, 9, 346, 1285, '铁包袱'),
    LandSlot((24, 43), '冠军之路 1F', 0x550ECC, 0xE17ED0, 8, 64, 1289, '铁荆棘'),
)
PARADOX_HOENN_LATE_SLOTS = (
    LandSlot((24, 98), '沙漠地下道', 0x552A70, 0xE18600, 5, 333, 1284, '铁辙迹'),
    LandSlot((24, 107), '流星瀑布大吾洞窟', 0x552D10, 0xE186F0, 2, 827, 1287, '铁脖颈'),
    LandSlot((24, 107), '流星瀑布大吾洞窟', 0x552D10, 0xE186F0, 3, 827, 1299, '轰鸣月'),
    LandSlot((24, 100), '工匠之穴 1F', 0x552AE0, 0xE18628, 9, 235, 1300, '铁武者'),
    LandSlot((24, 100), '工匠之穴 1F', 0x552AE0, 0xE18628, 10, 235, 1286, '铁臂膀'),
    LandSlot((24, 45), '冠军之路 B2F', 0x552014, 0xE18344, 3, 371, 1280, '猛恶菇'),
    LandSlot((24, 81), '天空之柱 3F', 0x552688, 0xE184C0, 8, 827, 1279, '吼叫尾'),
    LandSlot((24, 84), '天空之柱 5F', 0x5526C0, 0xE184D4, 7, 827, 1288, '铁毒蛾'),
)
WOOPER_SLOT = LandSlot((24, 9), '石之洞窟 B2F', 0x550FA4, 0xE17F20, 5, 63, 194, '乌波')
ALL_SLOTS = (SLOTS + EXTRA_SLOTS + INLAND_SLOTS + PROGRESSION_SLOTS + HABITAT_SLOTS
             + DLC_PROGRESSION_SLOTS + PARADOX_HOENN_SLOTS + PARADOX_HOENN_LATE_SLOTS + (WOOPER_SLOT,))
TABLES = {}
for _site in ALL_SLOTS:
    TABLES.setdefault(_site.table, []).append(_site)
HEADER_MIRROR_DELTA = 0xBA9AD4
INFO_MIRROR_DELTA = 0x1100000


@lru_cache(maxsize=1)
def _check_source(source):
    for site, *_ in TABLES.values():
        info = site.table + 48
        field = site.info_field
        shadow = field + HEADER_MIRROR_DELTA
        header = source[field-4:field+16]
        clone = info + INFO_MIRROR_DELTA
        # Both header copies point at the original encounter info. The copied info is inert.
        if (header[:2] != bytes(site.area)
                or header != source[shadow-4:shadow+16]
                or header[4:8] != _word(info)
                or source[info:info+8] != source[clone:clone+8]
                or source[info+4:info+8] != _word(site.table)
                or _refs(source, info) != [field, shadow]
                or _refs(source, site.table) != [info + 4, clone + 4]
                or any(rom_range_words(source, clone, clone + 8))):
            raise RomError(f'{site.location} native land references differ')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('The cave encounters require the verified original ROM')
    _check_source(rom.source)
    for site in ALL_SLOTS:
        if not rom._writable(site.field, site.field + 2):
            rom.authorize(site.field, site.field + 2, f'{site.location} land species')


def accepts(row, current):
    sites = TABLES.get(row['payload'])
    if sites is None:
        return False
    allowed = {site.slot: site.species for site in sites}
    return all(species in (stock, allowed.get(slot))
               for slot, (species, (_, _, stock)) in enumerate(zip(current, row['slots'], strict=True)))


def install(project, *, expand=False):
    if expand:
        return _install(project, EXTRA_SLOTS, 'Extend Paldean encounters to five additional Hoenn land tables')
    return _install(project, SLOTS, 'Add five Paldean native cave and factory encounters')


def install_inland(project):
    return _install(project, INLAND_SLOTS, 'Add eight Paldean species to existing Hoenn land habitats')


def install_progression(project):
    return _install(project, PROGRESSION_SLOTS, 'Bring six Paldean evolution lines to earlier Hoenn areas')


def install_habitats(project):
    return _install(project, HABITAT_SLOTS, 'Add seven Paldean encounters to caves and the Safari Zone')


def install_dlc_progression(project):
    return _install(project, DLC_PROGRESSION_SLOTS, 'Add six wild progression encounters in Hoenn')


def install_paradox_hoenn(project):
    return _install(project, PARADOX_HOENN_SLOTS, 'Add six repeatable Paradox encounters to Hoenn caves')


def install_paradox_hoenn_late(project):
    return _install(project, PARADOX_HOENN_LATE_SLOTS, 'Complete Hoenn habitats for repeatable Paradox Pokémon')


def _install(project, sites, label):
    encounters = project.wild_encounters
    rom = project.rom
    records = []
    for site in sites:
        row = encounters._tables.get(site.table)
        if not row or row['maps'] != [site.area]:
            raise RomError(f'{site.location} original land table differs')
        current = encounters._species(row)
        lo, hi, original = row['slots'][site.slot]
        if (original != site.stock or current[site.slot] != original or current.count(original) < 2
                or site.species in current or site.species > encounters._native_maximum()
                or project.adapter.get_record('species', site.species)['name'].strip() != site.name):
            raise RomError(f'{site.location} duplicate slot or species identity differs')
        records.append({'map': site.area, 'location': site.location, 'species': site.species,
                        'name': site.name, 'levels': (lo, hi), 'offset': site.field})
    with rom.transaction(label):
        for site in sites:
            rom.write(site.field, struct.pack('<H', site.species))
        for issue in encounters.validate():
            if issue['severity'] == 'error':
                raise RomError(issue['message'])
    return records
