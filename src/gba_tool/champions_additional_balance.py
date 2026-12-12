"""Apply pinned Champions move values and learnset removals."""

import hashlib

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ROWS = (
    (182, '守住', 'pp', 10, 5),
    (198, '骨棒乱打', 'power', 25, 30),
    (201, '沙暴', 'pp', 10, 5),
    (400, '暗袭要害', 'pp', 15, 20),
    (442, '铁头', 'chance', 30, 20),
    (539, '暗黑爆破', 'power', 85, 90),
    (544, '齿轮飞盘', 'power', 50, 60),
    (544, '齿轮飞盘', 'accuracy', 85, 90),
    (585, '月亮之力', 'chance', 30, 10),
    (588, '王者盾牌', 'pp', 10, 5),
    (596, '尖刺防守', 'pp', 10, 5),
    (623, '迎头一击', 'power', 90, 100),
    (624, '碉堡', 'pp', 10, 5),
    (625, '缝影', 'power', 80, 90),
    (640, '掷锚', 'power', 80, 90),
    (643, '火焰鞭', 'power', 80, 90),
    (648, '净化', 'pp', 20, 5),
    (649, '觉醒之舞', 'power', 90, 100),
    (651, '热带踢', 'power', 70, 85),
    (653, '鸟嘴加农炮', 'power', 100, 120),
    (653, '鸟嘴加农炮', 'pp', 15, 5),
    (655, '龙锤', 'power', 90, 100),
    (658, '陷阱甲壳', 'pp', 5, 10),
    (746, '狙击', 'power', 80, 85),
    (755, '电喙', 'power', 85, 80),
    (756, '鳃咬', 'power', 85, 80),
    (770, '苹果酸', 'power', 80, 90),
    (771, '万有引力', 'power', 80, 90),
    (775, '拦堵', 'pp', 10, 5),
    (902, '星碎', 'power', 120, 110),
    (906, '克命爪', 'chance', 50, 30),
    (907, '屏障猛攻', 'power', 70, 90),
    (915, '冰山风', 'power', 100, 120),
    (922, '群魔乱舞', 'power', 60, 65),
)

# Nintendo 1.2.0 learnset removals, mapped to verified UE55 identities.
LEARNSET_SOURCE = SOURCE.parents[1] / 'sv-champions' / 'champions-primary-supplement.json'
LEARNSET_SOURCE_SHA256 = 'dc635ef0b6be80bf39e0e4a1c2a9366b215edf119e45d86c11fe7856aec3c779'
LEARNSET_REMOVALS = (
    (186, '蚊香蛙皇', 1, '拍击', 'level_up', 1),
    (1312, '铝钢桥龙', 368, '金属爆炸', 'level_up', 60),
    (1312, '铝钢桥龙', 243, '镜面反射', 'egg', None),
)


def install(project):
    if (project.rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256):
        raise RomError('Champions balance requires the verified ROM and pinned move data')
    for ident, name, field, before, _ in ROWS:
        row = project.adapter.get_record('moves', ident)
        if row['name'].strip() != name or row[field] != before:
            raise RomError('Existing move identity or value differs: ' + name + ' ' + field)
    with project.rom.transaction('Apply additional Champions move values'):
        for ident, _, field, _, after in ROWS:
            project.adapter.update_record('moves', ident, {field: after})
        for ident, name, field, _, after in ROWS:
            row = project.adapter.get_record('moves', ident)
            if row['name'].strip() != name or row[field] != after:
                raise RomError('Champions move readback differs: ' + name + ' ' + field)
    return len(ROWS)


def install_flip_turn_contact(project):
    data = SOURCE.read_bytes()
    if project.rom.sha256 != VERIFIED_SHA256 or hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise RomError('Flip Turn requires the verified ROM and pinned move data')
    definition = data.split(b'[MOVE_FLIP_TURN]', 1)[1].split(b'\n    [MOVE_', 1)[0]
    row = project.adapter.get_record('moves', 889)
    if (b'.makesContact = TRUE' not in definition or row['name'].strip() != '快速折返'
            or row['effect'] != 0x23 or row['flags'] != 0x32):
        raise RomError(f'Flip Turn contact mapping differs: {row["name"]!r}, effect={row["effect"]}, flags={row["flags"]}')
    project.adapter.update_record('moves', 889, {'flags': row['flags'] | 1})
    return 889


def install_learnset_removals(project):
    rom, adapter = project.rom, project.adapter
    if (rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(LEARNSET_SOURCE.read_bytes()).hexdigest() != LEARNSET_SOURCE_SHA256):
        raise RomError('Champions learnsets require the verified ROM and pinned Nintendo evidence')

    changes = []
    for species, name, move, move_name, table, level in LEARNSET_REMOVALS:
        if (adapter.get_record('species', species)['name'].strip() != name
                or adapter.get_record('moves', move)['name'].strip() != move_name):
            raise RomError(f'Champions learnset identity differs for {name} and {move_name}')
        moves = adapter.get_record(table, species)['moves']
        matches = [row for row in moves if (row['move'] if table == 'level_up' else row) == move]
        if not matches:
            continue
        expected = {'move': move, 'level': level} if table == 'level_up' else move
        if matches != [expected]:
            raise RomError(f'Champions learnset source differs for {name} and {move_name}')
        changes.append((species, move, table, level, [row for row in moves if row != expected]))

    if not changes:
        return []
    with rom.transaction('Apply Nintendo 1.2.0 Champions learnset removals'):
        for species, _, table, _, retained in changes:
            adapter.update_record(table, species, {'moves': retained})
        for species, _, table, _, retained in changes:
            if adapter.get_record(table, species)['moves'] != retained:
                raise RomError(f'Champions learnset readback differs for species {species}')
    return [{'species': species, 'move': move, 'table': table, 'level': level}
            for species, move, table, level, _ in changes]
