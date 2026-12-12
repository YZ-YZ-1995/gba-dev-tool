"""Read next108 menu strings, dialogue operands and surviving Pokédex text."""

from collections import defaultdict
import re

from audit_next108_field_scripts import STD_START, text_end
from audit_next108_map_names import verify_standard
from audit_next108_rom_map import bounds, overlaps, pointer, span, union
from gba_tool.adapters import _charmap


# The menu printer uses additional codes for buttons, alignment, fonts and sounds.
# Sizes include the FC prefix and the command byte.
CONTROL_SIZE = {1: 3, 2: 3, 3: 3, 4: 5, 6: 3, 8: 3, 9: 2, 11: 4, 16: 4,
                17: 3, 19: 3, 23: 2, 24: 2}
TOKEN_IDS = {
    0xF7: range(6), 0xF8: (0, 1, 10, 12), 0xFD: range(1, 7),
    0xF9: (4, 5, 7, 8, 9, 11, 0xD1, 0xD3, 0xD4, 0xDD, 0xE1, 0xE4, 0xE6, 0xE7,
           0xE9, 0xEB, 0xED, 0xEF, 0xF6, 0xF7, 0xF9, 0xFB),
}


def extended_end(rom, start, limit):
    """Check a whole message without treating a control argument as a glyph."""
    glyphs = _charmap()[0]
    limit = min(limit, len(rom), start + 4096)
    at = start
    while at < limit:
        op = rom[at]
        if op == 0xFF:
            return at + 1 if rom[start:at].strip(b"\0") else None
        if op == 0xFC or op in TOKEN_IDS:
            if at + 1 >= limit:
                return None
            arg = rom[at + 1]
            size = CONTROL_SIZE.get(arg) if op == 0xFC else (2 if arg in TOKEN_IDS[op] else None)
            if not size or at + size > limit or 0xFF in rom[at + 2:at + size]:
                return None
            at += size
        elif at + 2 <= limit and bytes(rom[at:at + 2]) in glyphs:
            at += 2
        elif bytes(rom[at:at + 1]) in glyphs:
            at += 1
        else:
            return None
    return None


# Each bank stops at its last terminator. Leave undecoded strings and intervening
# binary tables out, even if a text pointer goes to a neighbouring byte.
MENU_BANKS = (
    (0x5E821B, 0x5E841F, 27, 0x90A4, "游戏版本、人名与存档提示"),
    (0x5E8453, 0x5E917F, 212, 0x2FB44, "启动、图鉴与物品菜单"),
    (0x5E91C0, 0x5E91FA, 6, 0x1AB738, "背包分类"),
    (0x5E9210, 0x5EA1CD, 176, 0xDFD24, "树果、商店与招式学习提示"),
    (0x5EA1E8, 0x5EC641, 580, 0x1FEB4, "宝可梦信息、装饰、电脑与邮件菜单"),
    (0x5EC650, 0x5ECF9E, 133, 0x9F1CC, "词组、时钟与点数兑换"),
    (0x5ECFA6, 0x5EDFD6, 203, 0x1F268, "训练家卡片、通信与对战设施"),
    (0x5EE14B, 0x5EE6BF, 86, 0xB130, "对战结果与通信提示"),
    (0x5EE7BF, 0x5EE83B, 5, 0x178A70, "事件加载提示"),
    (0x5EE84C, 0x5EE8B8, 4, 0x177AF8, "图鉴范围与玩家信息"),
    (0x5EE8EA, 0x5EEDDA, 107, 0x7C160, "交换、词组与联机菜单"),
    (0x5EEDEC, 0x5EFCDB, 158, 0x18710, "神秘礼物、无线通信与其他菜单"),
)


def menu_spans(rom):
    for start, end, count, cell, title in MENU_BANKS:
        starts = set()
        at = start
        while at < end:
            if rom[at] in (0, 255):
                at += 1
                continue
            starts.add(at)
            at = extended_end(rom, at, end)
            if at is None:
                raise ValueError(f"{title}字表或控制码不符")
        if len(starts) != count or pointer(rom, cell, 1) not in starts or rom[end - 1] != 255:
            raise ValueError(f"{title}指针、数量或末尾不符")
        yield span(start, end, "data", title + "文本区", f"原生文本引用 0x{cell:08X} 与游戏字表",
                   f"{count} 条，逐条核对字表、控制码和 FF 终止符，含记录间的 00 或 FF。")

    for table, count, label in ((0x5E9180, 16, "物品使用场景"), (0x5E91FC, 5, "背包分类"),
                                (0x5EEDDC, 4, "联机玩家"), (0x5EFD50, 5, "树果硬度")):
        stop = table + 4 * count
        for at in range(table, stop, 4):
            target = pointer(rom, at, 1)
            if (target is None or not (0x5E821B <= target < 0x5EFCDB or target == 0x9C12B0)
                    or extended_end(rom, target, target + 128) is None):
                raise ValueError(f"{label}文本指针不符")
        yield span(table, stop, "data", label + "文本指针表", "next108 标准版逐槽读回",
                   f"{count} 个 4 B 文本指针。")


def quiz_spans(rom):
    base = 0x1847662
    start = cursor = 0x1847B34
    source = "题库索引 0x01847662 与逐题文本边界核对"
    for index in range(154):
        at = base + index * 8
        if (rom[at:at + 2] != b"\x0f\0" or pointer(rom, at + 2, 1) != cursor
                or rom[at + 6] != 9 or rom[at + 7] > 1):
            raise ValueError(f"题库第 {index + 1} 项的指针或标记不符")
        end = text_end(rom, cursor)
        if end is None:
            raise ValueError("题库文本未终止")
        if index in (54, 153):
            # Two native script entries split the question strings in the middle.
            if end != (0x18486AA if index == 54 else 0x184A4C5):
                raise ValueError("题库文本区末尾不符")
            yield span(start, end, "data", "宝可梦判断题文本", source,
                       f"题号 {1 if index == 54 else 56}–{index + 1}，以 FF 终止。")
            start = cursor = 0x18486BE
        else:
            if rom[end:end + 2] != b"\0\0":
                raise ValueError("题目分隔字节不符")
            cursor = end + 2
    yield span(base, base + 154 * 8, "data", "宝可梦判断题文本索引", source,
               "154 条，每条 8 B。+2 为题目指针，末字节为 0 或 1。")


def dex_spans(rom):
    # These strings are interleaved with unrelated binary assets. Match only
    # aligned English sentences, with two or three line breaks and the same tail.
    pattern = rb"[\xbb-\xd4][\x00\x1b\xa1-\xee\xfe]{36,192}\xff\xff\xfe\xff"
    entries = [m for m in re.compile(pattern).finditer(rom, 0xAC124C, 0xACA478)
               if not m.start() % 4 and m.group()[:-3].count(0xFE) in (2, 3)]
    if len(entries) != 264 or entries[0].start() != 0xAC124C or entries[-1].end() != 0xACA478:
        raise ValueError("英文图鉴文本条数或边界不符")
    for match in entries:
        yield span(match.start(), match.end() - 3, "data", "英文图鉴描述文本",
                   "标准版英文字符、分行与 FF FF FE FF 结尾核对",
                   "只标注首个 FF 为止的描述。未确认现用图鉴引用，未计入相邻的二进制数据。")


EVENT_REGIONS = ((0x1DBA08, 0x2C9000), (0x1800000, 0x18D0000))


def indexed_dialogue_spans(rom):
    for base, count, title in (
            (0x587C50, 80, "华丽大赛招式与表演"), (0x587DB4, 18, "华丽大赛表演结果"),
            (0x587F08, 11, "华丽大赛动作类别"), (0x58BB9C, 23, "通信菜单说明"),
            (0x58D150, 20, "电视节目访谈"), (0x58D204, 30, "电视节目访谈"),
            (0x58D384, 4, "电视节目赛后采访"), (0x58D66C, 9, "电视节目赛后采访"),
            (0x60F020, 21, "图鉴收集评价"), (0x611D40, 28, "对战开拓区台词"),
            (0x613C80, 126, "对战金字塔楼层提示")):
        stop = base + count * 4
        messages = []
        for at in range(base, stop, 4):
            target = pointer(rom, at, 1)
            if target is None or not 0x250000 <= target < 0x2C9000 or not (end := text_end(rom, target)):
                raise ValueError(f"{title}指针或文本不符：0x{at:08X}")
            messages.append((target, end))
        yield span(base, stop, "data", title + "文本索引", "标准版文本指针逐槽读回",
                   f"{count} 个 4 B 指针，分别按字表核对至 FF。")
        # A table can repeat a pointer or point into the suffix of another string.
        # Join only strings separated entirely by short runs of padding.
        groups = []
        for start, end in union(messages):
            if groups and start - groups[-1][1] < 256 and not rom[groups[-1][1]:start].strip(b"\0\xff"):
                groups[-1][1] = end
            else:
                groups.append([start, end])
        for start, end in groups:
            yield span(start, end, "data", title + "文本", f"文本索引 0x{base:08X}",
                       "由索引指向，按游戏字表及 FF 终止符核对，含记录间的 00 或 FF。")


def dialogue_spans(rom, blocked):
    # loadword 0, <pointer> + callstd (message handlers) or message + waitmessage.
    # These operands can be decoded without asserting reachability of the script.
    calls = (2, 3, 4, 5, 6, 9, 10)
    for op, offset in zip(calls, (2, 1, 0, 0, 0, 0, 0)):
        target = pointer(rom, STD_START + op * 4, 8)
        if target is None or rom[target + offset:target + offset + 5] != bytes([0xDF if op == 10 else 0x67, 0, 0, 0, 0]):
            raise ValueError("公共对话脚本入口不符")
    messages = defaultdict(list)
    pattern = re.compile(rb"\x0F\x00....\x09[\x02-\x06\x09\x0A]|\x67....\x66", re.DOTALL)
    for low, high in EVENT_REGIONS:
        for match in pattern.finditer(rom, low, high):
            cell = match.start() + (2 if rom[match.start()] == 15 else 1)
            start = pointer(rom, cell, 2)
            if start is None or not any(a <= start < b for a, b in EVENT_REGIONS):
                continue
            end = extended_end(rom, start, len(rom))
            if end and not blocked({"start": start, "end": end}):
                messages[start, end].append(cell)
    previous_end = 0
    for (start, end), cells in sorted(messages.items()):
        if end == previous_end:
            continue
        previous_end = end
        yield span(start, end, "data", "对话命令引用文本", f"对话指针 0x{cells[0]:08X} 与游戏字表",
                   f"核对到 {len(cells)} 处对话命令参数及 FF 终止符，未验证脚本可达性。")


def message_table_spans(rom, existing=()):
    verify_standard(rom)
    occupied = union(bounds(existing))
    blocked = overlaps(occupied)
    banks = [row for read in (menu_spans, quiz_spans, dex_spans, indexed_dialogue_spans)
             for row in read(rom) if not blocked(row)]
    yield from banks
    yield from dialogue_spans(rom, overlaps(union(occupied + list(bounds(banks)))))
