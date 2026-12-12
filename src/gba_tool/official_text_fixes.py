"""Clarify the audited item and move descriptions in the current release."""

from .adapters import encode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, TABLE_REFERENCES
from .move_addition import DESCRIPTION_REFERENCES
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


TRANSACTION = 'Official rules: clarify item and move descriptions'

ITEMS = (
    ((801,), '效果待实现', '集齐10份后，\n可兑换庆祝之铠。'),
    ((802,), '效果待实现', '集齐10份后，\n可兑换咒术之铠。'),
    ((803,), '集齐999枚后\n索财灵升级时\n进化。', '索财灵升级进化时\n会消耗999枚。'),
    ((813,), '劈斩司令击倒3只\n带此物的同类后\n升级进化。',
     '劈斩司令亲手击倒\n3只带此物的野生\n同类后升级进化。'),
    (tuple(range(815, 833)), '使用50枚\n赋予太晶属性。',
     '50枚改太晶属性。\n太乐巴戈斯勿用。\n厄诡碰按面具属性'),
    ((833,), '无场地加成时消耗\n激活特性，提升\n最高能力至换下。',
     '无对应晴天或电场\n消耗以发动特性，\n战斗结束后返还。'),
    ((834,), '防止特性被更改、\n压制或忽略。', '防止特性被更改、\n压制或忽略。\n变身仍复制特性。'),
    ((836,), '对手能力提高时，\n一次性复制本次\n全部能力提升。',
     '复制对方能力提升\n仅一次。培育屋\n可学兼容蛋招式。'),
    ((839,), '部分连续招式\n打四到五次。', '随机多段打4至5次\n鼠数儿打4至10次\n部分仅判首击。'),
    ((845, 846, 847), '厄诡碰携带后\n改变属性和特性，\n棘藤棒变同属性。',
     '厄诡碰变换形态。\n棘藤棒同面具属性\n招式威力×1.2。'),
    ((850,), '能增加HP值。', 'HP努力值加10。'),
    ((851,), '能增加攻击力值。', '攻击努力值加10。'),
    ((852,), '能增加防御值。', '防御努力值加10。'),
    ((853,), '能增加特殊攻击。', '特攻努力值加10。'),
    ((854,), '能增加特殊防御。', '特防努力值加10。'),
    ((855,), '能增加速度值。', '速度努力值加10。'),
    ((863,), '使用50枚\n赋予星晶属性。', '50枚赋予星晶。\n厄诡碰不能使用。'),
)

MOVES = (
    ((947,), '逐次判定命中，连续攻击最多十次。',
     '逐段判定，最多10段。\n连续攻击或骰子只判首击。'),
    ((970,), '降雪五回合，冰属性宝可梦的防御提高。',
     '降雪5回合，冰系防御升。\n持冰冷岩石时持续8回合。'),
    ((979,), '需有电属性，击中后失去。', '需电属性，命中后失去。\n太晶化或星晶化时保留。'),
    ((990,), '使对手沾上糖浆，三回合内每回合结束时速度降低。',
     '3回合内，每回合末降速。\n重复命中不延长。'),
    ((992,), '蓄力提高特攻。雨天立即攻击。',
     '蓄力升特攻，雨天即攻。\n伞或强雨下超级日光例外。'),
    ((1004,), '使对手在两回合内无法回复体力。',
     '封锁回复体力2回合。\n重复命中不延长。'),
)


def _descriptions(rom):
    items = rom.pointer(TABLE_REFERENCES[1])
    moves = rom.pointer(DESCRIPTION_REFERENCES[0])
    for rows, kind in ((ITEMS, 'items'), (MOVES, 'moves')):
        for ids, old, new in rows:
            cells = [items + ident * ITEM_STRIDE + 20 if kind == 'items' else moves + (ident - 1) * 4
                     for ident in ids]
            yield kind, ids, cells, encode_text(old), encode_text(new)


def install(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Official descriptions require the verified base ROM')
    rows = tuple(_descriptions(rom))
    for kind, ids, cells, old, new in rows:
        if (len(new) > 122 or any(not rom._writable(cell, cell + 4)
                                  or rom.read(rom.pointer(cell), len(old)) != old for cell in cells)):
            raise RomError(f'Unexpected starting description for {kind} {ids}')

    descriptions = {'items': [], 'moves': [], 'allocated_bytes': 0}
    with rom.transaction(TRANSACTION):
        for kind, ids, cells, _, text in rows:
            at = _allocate_best(rom, len(text), 0, len(rom.data))
            rom.write(at, text)
            for cell in cells:
                rom.write_pointer(cell, at)
            descriptions[kind].extend(ids)
            descriptions['allocated_bytes'] += len(text)
        for kind, ids, cells, _, text in rows:
            if any(rom.read(rom.pointer(cell), len(text)) != text for cell in cells):
                raise RomError(f'Description write failed for {kind} {ids}')
    return descriptions
