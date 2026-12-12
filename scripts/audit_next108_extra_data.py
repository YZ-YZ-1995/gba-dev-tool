"""Audit next108 data tables, message banks and palette lookups."""

from collections import defaultdict
from struct import unpack_from

from audit_next108_field_scripts import text_end
from audit_next108_map_names import verify_standard
from audit_next108_rom_map import pointer, span
from gba_tool.native_next103_species import FIRST_ID
from gba_tool.native_trainer_integrity import LEARNSET_ROOT, TABLES


def level_spans(rom, editor):
    count, = unpack_from("<I", rom, 0x1D00210)
    base = pointer(rom, LEARNSET_ROOT, count * 4, 4)
    if count != 1367 or base is None or base != pointer(rom, 0x6930C, count * 4, 4):
        raise ValueError("升级招式目录与原生引用不符")
    owners = defaultdict(list)
    for identifier in range(count):
        start = pointer(rom, base + 4 * identifier, 3)
        if start is None:
            raise ValueError("升级招式指针越界")
        for at in range(start, min(start + 128 * 3, len(rom) - 2), 3):
            move, level = unpack_from("<HB", rom, at)
            if (move, level) == (0, 255):
                owners[start, at + 3].append(identifier)
                break
            if not 1 <= move <= 1006 or level > 100:
                raise ValueError(f"升级招式或等级无效：0x{at:08X}")
        else:
            raise ValueError("升级招式列表未终止")

    refs = [r for r in editor["references"] if not r.get("levelData")] if editor is not None else []
    existing = {(r["id"], r["start"], r["end"]) for r in refs if r["table"] == "level_up"}
    for (start, end), ids in sorted(owners.items()):
        # The original report already locates two sample lists. Retain their labels.
        if not any((identifier, start, end) in existing for identifier in ids):
            yield span(start, end, "data", "宝可梦升级招式数据", "原生升级招式目录 0x000693A0 与 0x0006930C",
                       f"内部编号 {'、'.join(map(str, ids))}。{(end - start) // 3 - 1} 条，每条为 2 B 招式号和 1 B 等级，00 00 FF 终止。")
        for identifier in ids:
            if editor is not None and (identifier, start, end) not in existing:
                refs.append(dict(table="level_up", id=identifier, label="升级招式数据", start=start, end=end,
                                 cell=base + 4 * identifier, shared=len(ids) > 1, levelData=True))
    if editor is not None:
        editor["references"] = refs


def frontier_spans(rom):
    source = "对战开拓区初始化 0x00194D48，成员与训练家目录指针 0x00194D5C、0x00194D64"
    members = pointer(rom, 0x194D5C, 882 * 16, 4)
    directory = pointer(rom, 0x194D64, 300 * 52, 4)
    if (members != 0x5D97BC or directory != members - 300 * 52
            or rom[0x194D4E:0x194D56] != bytes.fromhex("0449044808607047")):
        raise ValueError("对战开拓区训练家目录不符")
    first = cursor = 0x5CED2E
    maximum = 0
    for at in range(directory, members, 52):
        if (pointer(rom, at + 48, 2, 2) != cursor
                or 0xFF not in rom[at + 4:at + 12] or rom[at] > 71):
            raise ValueError(f"对战开拓区训练家记录不符：0x{at:08X}")
        for cell in range(cursor, directory, 2):
            index, = unpack_from("<H", rom, cell)
            if index == 0xFFFF and cell > cursor:
                cursor = cell + 2
                break
            maximum = max(maximum, index)
        else:
            raise ValueError("对战开拓区候选编号列表未终止")
    if maximum != 881 or cursor != directory - 2:
        raise ValueError("对战开拓区候选编号或目录边界不符")
    yield span(directory, members, "data", "对战开拓区训练家资料", source,
               "300 条，每条 52 B。含训练家名称和台词，+48 为候选成员编号列表指针。")
    yield span(first, cursor, "data", "对战开拓区候选成员编号列表", source,
               "按训练家目录依次读取 300 组，每个编号 2 B，以 FFFF 结束。编号从 0 开始。")
    # The integrity check covers 881 rows. Seven pools also reference index 881.
    last = members + maximum * 16
    species, *fields = unpack_from("<5H4BH", rom, last)
    if not 0 < species < 1367 or max(fields[:4]) > 1006 or fields[-3] >= 25 or fields[-1]:
        raise ValueError("对战开拓区末条候选成员结构不符")
    yield span(last, last + 16, "data", "对战开拓区候选成员 · 881", source,
               "候选列表引用的末条记录，位于原生校验的 881 条记录之后。")


# First glyph through final FF, excluding any padding before or after the bank.
# Index entries specify the address of the first pointer, count and record stride.
TEXT_BANKS = (
    (0x24419A, 0x248D2F, 340, "组队对话", ((0x5DCFD8, 330, 4),)),
    (0x281C3D, 0x28AECA, 280, "电视节目与采访", ((0x58D1A0, 25, 4), (0x58D27C, 66, 4), (0x58D394, 182, 4))),
    (0x2A96DA, 0x2B6002, 310, "宝可梦拟声对白与训练家来电", ((0x60E3B8, 205, 8),)),
    (0x2B6EEC, 0x2C3E14, 401, "学徒对话与赛事播报",
     ((0x60D1D0, 92, 4), (0x60D350, 22, 4), (0x610EF0, 272, 4), (0x611334, 15, 4))),
    (0x1607ABF, 0x160D7CA, 409, "旧版图鉴描述", ()),
)


def message_spans(rom):
    for start, end, count, title, indexes in TEXT_BANKS:
        addresses = set()
        at = start
        while at < end:
            if rom[at] in (0, 255):
                at += 1
                continue
            addresses.add(at)
            at = text_end(rom, at)
            if at is None:
                raise ValueError(f"{title}字表或控制码不符")
        if at != end or len(addresses) != count:
            raise ValueError(f"{title}文本条数或末尾不符")
        for table, size, stride in indexes:
            stop = table + size * stride
            if any(pointer(rom, cell, 1) not in addresses for cell in range(table, stop, stride)):
                raise ValueError(f"{title}指针未指向已核对的文本首字节")
            yield span(table, stop, "data", title + "文本索引", f"标准版文本区 0x{start:08X} 逐条回读",
                       f"{size} 条，每条 {stride} B，前 4 B 为文本指针。")
        source = "游戏字表与文本索引 " + "、".join(f"0x{table:08X}" for table, _, _ in indexes)
        if not indexes:
            source = "相邻图鉴描述与游戏字表，区内含“废弃文本”“可用文本”字样"
        note = f"{count} 条，按游戏字表与 FF 终止符核对，含记录间隔。"
        note += (f"索引中 {sum(n for _, n, _ in indexes)} 条指针指向此区。" if indexes
                 else "仅确认文本内容，未确认当前图鉴仍引用这些记录。")
        yield span(start, end, "data", title + "文本区", source, note)


def legacy_species_spans(rom):
    # The next103 expansion preserved all pre-existing rows at the new addresses.
    # Only accept full copies, never partial matches or a run of identical bytes.
    for old, active, stride, bias, label in (
            (0x1110C00, 0x1FBC5F0, 28, 0, "宝可梦基础资料"),
            (0x1119C60, 0x1FB2590, 8, 0, "背面精灵图指针"),
            (0x1D863BC, 0x1FB5048, 8, 0, "正面精灵图指针"),
            (0xF250FC, 0x1FAEAD0, 11, 0, "宝可梦名称"),
            (0xF2B2F4, 0x1FC5B74, 6, 0, "宝可梦特性编号"),
            (0xF453C4, 0x1FD58F0, 8, 0, "普通调色板指针"),
            (0xF289B4, 0x1FD83A8, 8, 0, "异色调色板指针"),
            (0x1D7E960, 0x1FDCD9C, 4, 0, "背面精灵图坐标"),
            (0xF2D1E4, 0x1FDF854, 4, 0, "正面精灵图坐标"),
            (0x1753324, 0x1FDE2F8, 4, 0, "脚印指针"),
            (0x17A0000, 0x1FE0DB0, 4, 0, "宝可梦图标指针"),
            (0xF51630, 0x1FB7B00, 2, 1, "全国图鉴映射"),
            (0x1D2AD04, 0x1FE230C, 2, 1, "地区图鉴映射"),
            (0x1D89518, 0x1FE2DB8, 1, 0, "战斗浮空高度"),
            (0x1D89F68, 0x1FE3DC0, 1, 1, "正面动画延迟"),
            (0xFCFAC0, 0x1FDAE60, 4, 0, "升级招式指针"),
            (0xF1ABFC, 0x1FA3FF0, 16, 0, "学习器兼容位图"),
            (0xF1FE7C, 0x1FA9560, 16, 0, "教学招式兼容位图")):
        length = (FIRST_ID - bias) * stride
        if rom[old:old + length] != rom[active:active + length]:
            raise ValueError(f"迁移前后{label}不一致")
        yield span(old, old + length, "data", f"旧版{label}副本", "src/gba_tool/native_next103_species.py",
                   f"内部编号 {bias}–{FIRST_ID - 1}，每行 {stride} B。逐字节等于现用表 0x{active:08X} 的对应行。")


def legacy_evolutions(rom):
    """Verify each of the five slots, including the 47 separate Mega form IDs."""
    old = next(dest for cell, _, _, dest in TABLES if cell == 0x6D140)
    stride = 40
    count, = unpack_from("<I", rom, 0x1D00210)
    active = pointer(rom, 0x6D140, count * stride, 4)
    if (old + FIRST_ID * stride != 0xFCFAC0 or count != 1367 or active != 0x1FF1BF0
            or pointer(rom, 0x1D0020C, count * stride, 4) != active):
        raise ValueError("进化表读取入口或边界不符")
    changed, targets = set(), []
    for offset in range(0, FIRST_ID * stride, 8):
        previous = unpack_from("<4H", rom, old + offset)
        current = unpack_from("<4H", rom, active + offset)
        if previous == current:
            continue
        identifier = offset // stride
        method, item, target, reserved = current
        if (method != 251 or not item or reserved
                or previous not in ((0, 0, 0, 0), (method, item, identifier, 0))):
            raise ValueError(f"旧进化条件与现用表不符：{identifier}")
        changed.add(identifier)
        targets.append(target)
    if len(changed) != 46 or sorted(targets) != list(range(FIRST_ID, count)):
        raise ValueError("进化表的新形态编号或行数不符")
    return span(old, old + FIRST_ID * stride, "data", "旧版进化条件表",
                "迁移记录 native_trainer_integrity.py 与现用进化表指针 0x0006D140、0x01D0020C",
                "每行 5 槽，共 1,320 行。与现表 0x01FF1BF0 相比，1,274 行一致，"
                "另 46 行相差 47 个进化槽，现表的目标为编号 1320–1366。编辑请用现用表。")


def word_sound_spans(rom):
    source = "词组分派 0x0017C7F4、音高查询 0x0017C7DC 与六槽读回 0x0017C858"
    # The upper seven bits choose a group and the low nine index 48-byte rows.
    if (rom[0x17C844:0x17C84C] != bytes.fromhex("5000801800010918")
            or rom[0x17C872:0x17C87C] != bytes.fromhex("f000296b0a181078ff28")
            or rom[0x17C8A2:0x17C8A8] != bytes.fromhex("0136052ee4dd")
            or pointer(rom, 0x17C854, 88) != 0x60A168):
        raise ValueError("词组发音读取或分派不符")
    groups = [pointer(rom, 0x60A168 + i * 4, 48, 4) for i in (*range(1, 18), 20)]
    if None in groups or groups[0] != 0x5FE468 or any(
            a >= b or (b - a) % 48 for a, b in zip(groups, groups[1:] + [0x60A168])):
        raise ValueError("词组发音索引不符")
    for cell, start, size, name in (
            (0x17C830, 0x5F5494, 412, "宝可梦词组"),
            (0x17C838, 0x5FA1D8, 355, "招式词组"),
            (0x60A16C, 0x5FE468, 1008, "通用词组"),
            (0x17C80C, 0x60A3AC, 1, "无效词组占位")):
        end = start + size * 48
        if pointer(rom, cell, size * 48) != start or any(x > 51 and x != 255 for x in rom[start:end:8]):
            raise ValueError("词组发音槽位不符")
        if size in (412, 355):
            if unpack_from("<I", rom, start - 4)[0] != size:
                raise ValueError("词组发音条数不符")
            yield span(start - 4, start, "data", name + "发音条数", source, f"{size} 条。")
        yield dict(span(start, end, "data", name + "发音表", source,
                        f"{size} 条，每词 6 个 8 B 的发音槽，首字节为音节编号，FF 表示跳过。"), family="audio")
    yield dict(span(0x60A168, 0x60A1C0, "data", "词组发音指针表", source,
                    "22 组，0、18、19、21 组由原生代码单独分派。"), family="audio")
    pitches = [pointer(rom, at, 2, 2) for at in range(0x60A320, 0x60A3AC, 4)]
    if (pointer(rom, 0x17C7F0, 140) != 0x60A320 or pointer(rom, 0x17C8B8, 208) != 0x60A3DC
            or None in pitches or pitches[0] != 0x60A1C0
            or any(a >= b for a, b in zip(pitches, pitches[1:] + [0x60A320]))):
        raise ValueError("词组发音参数表不符")
    for start, end, name in ((0x60A1C0, 0x60A320, "音高序列"), (0x60A320, 0x60A3AC, "音高序列指针"),
                             (0x60A3DC, 0x60A4AC, "音节基础时长")):
        yield dict(span(start, end, "data", "词组发音" + name, source), family="audio")


def palette_lookup(rom):
    # The reader takes the upper four bits of each RGB555 channel, then
    # adds the bank index scaled by 0x2000. The next literal is a RAM pointer.
    size = 6 * 4096 * 2
    start = pointer(rom, 0xAB810, size, 4)
    if (start != 0x54014C or pointer(rom, 0xACB78, 4) != start + size
            or rom[0xAB7B8:0xAB7C2] != bytes.fromhex("1549 8a46 009a 1006 c512")
            or rom[0xAB7CC:0xAB7F4] != bytes.fromhex(
                "0388 1b04 580c 0f21 0840 990c f022 1140 0843 db0c "
                "f022 1201 111c 0b40 1843 4000 4019 5044 0088 2080")
            or max(rom[start + 1:start + size:2]) >= 0x80):
        raise ValueError("调色板转换指令、表边界或颜色值不符")
    return span(start, start + size, "data", "调色板颜色转换表",
                "Thumb 查表 0x000AB7B8–0x000AB7F2，基址字面量 0x000AB810，后继引用 0x000ACB78",
                "6 组，每组 4,096 个 16 位 RGB555 颜色值。取原色各通道高 4 位组成 12 位索引，按组偏移 0x2000 B 查表。")


def extra_data_spans(rom, editor=None):
    verify_standard(rom)
    yield palette_lookup(rom)
    yield from legacy_species_spans(rom)
    yield legacy_evolutions(rom)
    yield from word_sound_spans(rom)
    yield from frontier_spans(rom)
    yield from message_spans(rom)
    yield from level_spans(rom, editor)
