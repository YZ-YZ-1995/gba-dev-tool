"""Verify next108 chat, story, mail, fly map, decoration and painting resources."""

from hashlib import sha256
from struct import unpack_from

from audit_next108_field_scripts import text_end
from audit_next108_map_names import verify_standard
from audit_next108_rom_map import pointer, span, union
from gba_tool.adapters import decode_text
from gba_tool.resources import lz77_decompress, lz77_stream_size


def _check(ok, what):
    if not ok:
        raise ValueError(f"next108 {what}与原生读取结构不符")


def _text(rom, cell):
    at = pointer(rom, cell, 1)
    end = text_end(rom, at) if at is not None else None
    _check(end, f"文本指针 0x{cell:08X}")
    return at, end


def _text_bank(rom, cells, start, stop, label, source):
    """Check the pointed strings in order, including only 00/FF between consecutive slots."""
    end = start
    for i, cell in enumerate(cells):
        at, after = _text(rom, cell)
        _check(end <= at < after <= stop and (i or at == start) and not rom[end:at].strip(b"\0\xff"), label)
        end = after
    _check(end == stop, label)
    return span(start, stop, "data", label, source, f"{len(cells)} 条，逐条核对指针、字表和 FF 终止符，含槽间 00 或 FF。")


def chat_spans(rom):
    source = "快捷聊天读取 0x0011EA92、0x0011F47A 与 src/easy_chat.c"
    table, names, letters = 0x59D004, 0x59E5D4, 0x59E46C
    counts = (202, 27, 109, 63, 42, 75, 63, 60, 69, 69, 69, 78, 45, 54, 45, 42, 36, 29, 154, 200, 33, 251)
    _check(pointer(rom, 0x11EAA0, 176) == table and pointer(rom, 0x11F420, 88) == names
           and pointer(rom, 0x11F4BC, 360) == letters and rom[0x11F532:0x11F536] == bytes.fromhex("1a2ba1dd"),
           "快捷聊天目录")
    yield span(table, table + 176, "data", "快捷聊天词组目录", source, "22 组，每组 8 B，含指针、总条数及启用数。")
    yield span(names, names + 88, "data", "快捷聊天分类名指针", source)
    codes = set()
    for group, count in enumerate(counts):
        cell = table + group * 8
        size, enabled = unpack_from("<HH", rom, cell + 4)
        indexed = group in (0, 18, 19, 21)
        length = count * (2 if indexed else 12)
        base = pointer(rom, cell, length, 4)
        _check(size == count and base is not None and 0x597E9C <= base <= table - length, "快捷聊天词组")
        start, end = _text(rom, names + group * 4)
        name = decode_text(rom[start:end])
        if indexed:
            ids = set(unpack_from(f"<{count}H", rom, base))
            _check(len(ids) == count == enabled and 0 < min(ids) and max(ids) < 512, "快捷聊天编号")
            fmt = "每项 2 B，直接列出招式或物种编号"
        else:
            ids = set(range(count))
            records = range(base, base + length, 12)
            order, flags = zip(*(unpack_from("<II", rom, at + 4) for at in records))
            _check(set(order) == ids and set(flags) <= {0, 1} and sum(flags) == enabled, "快捷聊天排序与启用位")
            fmt = "每项 12 B，依次为文本指针、排序编号与启用标志"
            # Six translations moved outside the original string bank. Do not count the old bytes.
            for a, b in union(_text(rom, at) for at in records):
                yield span(a, b, "data", f"快捷聊天词条文本 · {name}", source, f"词组 {group}，来自 0x{base:08X}。")
        codes.update((group << 9) | index for index in ids)
        yield span(base, base + length, "data", f"快捷聊天词组 · {name}", source,
                   f"指针 0x{cell:08X}。{count} 项，启用 {enabled} 项。{fmt}。")

    cursor = table + 176
    for index in range(45):
        cell = letters + index * 8
        count, = unpack_from("<I", rom, cell + 4)
        _check(0 < count <= 262 and pointer(rom, cell, count * 2) == cursor, "快捷聊天索引指针")
        words = unpack_from(f"<{count}H", rom, cursor)
        pos = 0
        while pos < count:
            if words[pos] == 0xFFFF:
                _check(pos + 3 < count and words[pos + 1] == 2, "快捷聊天同名词")
                pos += 2
            _check(words[pos] in codes, "快捷聊天词码")
            pos += 1
        label = ("符号" if not index else chr(64 + index)) if index < 27 else f"保留组 {index}"
        note = "原生循环读取第 0–26 组。" if index < 27 else "词码与边界已核对，当前排序循环未读此组。"
        yield span(cursor, cursor + count * 2, "data", f"快捷聊天排序索引 · {label}", source,
                   f"指针 0x{cell:08X}，共 {count} 个半字。{note}")
        cursor += count * 2
    _check(cursor == letters - 2, "快捷聊天索引终点")
    yield span(letters, names, "data", "快捷聊天排序目录", source, "45 项，每项为索引指针与半字数。")
    for i, (at, count, label) in enumerate(((0x59E62C, 4, "个人简介"), (0x59E634, 6, "开战"),
                                          (0x59E640, 6, "获胜"), (0x59E64C, 6, "落败"))):
        _check(pointer(rom, 0x11F264 + 8 * i, count * 2) == at
               and set(unpack_from(f"<{count}H", rom, at)) <= codes, "快捷聊天初始词码")
        yield span(at, at + count * 2, "data", f"快捷聊天默认用语 · {label}", source)


def _animation(rom, cell, start, frames, label, source):
    table = start + len(frames) * 8
    _check(pointer(rom, cell, len(frames) * 4) == table, label)
    for i, frame in enumerate(frames):
        at = start + i * 8
        _check(pointer(rom, table + 4 * i, 8) == at and unpack_from("<4H", rom, at) == (frame, 5, 65535, 0), label)
    return span(start, table + len(frames) * 4, "data", label, source,
                f"{len(frames)} 组单帧动画，帧指针表 0x{table:08X}。")


def marking_spans(rom):
    source = "宝可梦标记创建 0x0011FF94、单帧读取 0x00120084 与 src/mon_markings.c"
    _check(pointer(rom, 0x11FFB0, 32) == 0x59E65C and pointer(rom, 0x120050, 2048) == 0x59E67C
           and pointer(rom, 0x12009C, 128) == 0x59E67C,
           "宝可梦标记图像")
    yield span(0x59E65C, 0x59E67C, "assets", "宝可梦标记调色板", source)
    yield dict(span(0x59E67C, 0x59EE7C, "assets", "宝可梦标记图像", source, "四种标记的 16 种组合，每帧 128 B。"),
               family="images", codec="4bpp", frameCount=16, frameWidth=32, frameHeight=8)
    for cell, oam, start, frames, label in ((0x11FE98, 0x11FEA0, 0x59EE8C, range(10), "菜单符号"),
                                            (0x11FE88, 0x11FE84, 0x59EF04, (0, 64), "菜单窗口"),
                                            (0x12005C, 0x120058, 0x59EF24, range(0, 64, 4), "标记组合")):
        at = pointer(rom, oam, 8)
        _check(at in (0x59EE7C, 0x59EE84, 0x59EF1C), "标记对象属性")
        yield span(at, at + 8, "data", f"宝可梦标记对象属性 · {label}", source)
        yield _animation(rom, cell, start, frames, f"宝可梦标记动画 · {label}", source)


def story_spans(rom):
    source = "说书人读取 0x00120E9C、0x00121144 与 src/mauville_old_man.c"
    _check(pointer(rom, 0x120E9C, 576) == pointer(rom, 0x121144, 576) == 0x59F048
           and pointer(rom, 0x121140, 4) == 0x59F288 and unpack_from("<I", rom, 0x59F288) == (36,), "故事目录")
    records = range(0x59F048, 0x59F288, 16)
    _check(len({rom[at] for at in records}) == 36 and all(
        2 <= rom[at] <= 50 and rom[at+1] in (1, 2) and rom[at+2:at+4] == b"\0\0" for at in records), "故事条件")
    yield span(0x59F048, 0x59F28C, "data", "紫堇市说书人故事目录", source,
               "36 项，每项 16 B，含统计项编号、触发下限和标题、行为、正文指针。末尾 4 B 为条数。")
    cells = [at + i for at in records for i in (4, 8, 12)]
    yield _text_bank(rom, cells, 0x28E930, 0x290112, "紫堇市说书人故事文本", source)


def fly_spans(rom):
    source = "飞翔地图读取 0x00124ABC、0x00124ED8 与 src/region_map.c"
    places = (*range(9, 16), *range(9), *range(16, 50))
    heals = (1, *range(14, 20), *range(3, 12), *([0] * 34))
    _check(pointer(rom, 0x124ED8, 150) == 0x5A1E3C and all(
        unpack_from("<3B", rom, 0x5A1E3C + i * 3) == (0, place, heals[i]) for i, place in enumerate(places)),
        "飞翔目的地")
    yield span(0x5A1E3C, 0x5A1ED2, "data", "飞翔目的地表", source,
               "50 项，每项 3 B，依次为地图组号、地图号和回复地点编号。后 34 项按地图直接定位。")
    _check(pointer(rom, 0x124AD0, 8) == 0x5A1F10 and pointer(rom, 0x5A1F10, 32) == 0x5A1D48
           and pointer(rom, 0x124ABC, 4) == 0x5A1D68, "飞翔图标图像")
    yield span(0x5A1F10, 0x5A1F18, "data", "飞翔图标调色板指针与标签", source)
    yield span(0x5A1D48, 0x5A1D68, "assets", "飞翔图标调色板", source)
    stream = rom[0x5A1D68:0x5A1E3A]
    _check(lz77_stream_size(stream) == len(stream) and len(lz77_decompress(stream)) == 448, "飞翔图标图块")
    yield dict(span(0x5A1D68, 0x5A1E3A, "assets", "飞翔图标图块", source),
               codec="LZ10", decodedBytes=448, family="images")
    _check(pointer(rom, 0x124B90, 24) == pointer(rom, 0x124CB4, 24) == 0x5A1F7C
           and pointer(rom, 0x5A1F80, 8) == 0x5A1F20, "飞翔图标模板")
    yield span(0x5A1F7C, 0x5A1F94, "data", "飞翔图标精灵模板", source)
    yield span(0x5A1F20, 0x5A1F28, "data", "飞翔图标对象属性", source)
    yield _animation(rom, 0x5A1F84, 0x5A1F28, (0, 1, 3, 5, 6, 8, 10), "飞翔图标动画", source)


def mail_spans(rom):
    source = "信纸读取 0x00121768、0x001217CC、0x00121898 与 src/mail.c"
    _check(all(pointer(rom, cell, 240) == 0x59F2B8 for cell in (0x121768, 0x1217CC, 0x121898))
           and pointer(rom, 0xD7490, 133 * 44) == 0xF387C0, "邮件图形目录")
    yield span(0x59F2B8, 0x59F3A8, "data", "信纸图形目录", source,
               "12 项，每项 20 B，含调色板、图块及排列指针。图块长度按实际解码流核对。")
    for i in range(12):
        cell = 0x59F2B8 + 20 * i
        item = 0xF387C0 + 44 * (121 + i)
        name = decode_text(rom[item:item + 14])
        palette = 0xDBE818 + 32 * i
        _check(name.endswith("邮件") and pointer(rom, cell, 32) == palette
               and max(unpack_from("<16H", rom, palette)) < 0x8000, "邮件调色板")
        yield span(palette, palette + 32, "assets", f"信纸调色板 · {name}", source)
        for offset, label in ((4, "图块"), (8, "图块排列")):
            at = pointer(rom, cell + offset, 4, 4)
            _check(at is not None and 0xDBE998 <= at < 0xDC0711, "邮件图块指针")
            stream = rom[at:0xDC0711]
            size = lz77_stream_size(stream, max_output_size=2048)
            data = lz77_decompress(stream[:size], max_output_size=2048)
            if offset == 4:
                tiles = len(data) // 32
                _check(len(data) == tiles * 32, "邮件图块长度")
            else:
                _check(len(data) == 1280 and max(x & 1023 for x in unpack_from("<640H", data)) < tiles, "邮件图块排列")
            yield dict(span(at, at + size, "assets", f"信纸{label} · {name}", source,
                            f"道具 {121+i}，图形指针 0x{cell+offset:08X}。"),
                       family="images", codec="LZ10", decodedBytes=len(data))


def decoration_spans(rom):
    source = "装饰品目录 0x0000014C、0x00127C5C 与 include/decoration.h"
    table = 0x5A5C08
    _check(pointer(rom, 0x14C, 121 * 32) == pointer(rom, 0x127C5C, 121 * 32) == table, "装饰品目录")
    cursor = 0x5A4514
    for i in range(121):
        at = table + i * 32
        permission, shape, category, price = unpack_from("<BBBH", rom, at + 17)
        end = text_end(rom, at + 1)
        _check(rom[at] == i and end and end <= at + 17 and permission < 5 and shape < 10 and category < 8,
               "装饰品字段")
        name = decode_text(rom[at + 1:end])
        start = pointer(rom, at + 24, 1)
        _check(start is not None and (i or start == 0x5A4748) and pointer(rom, at + 28, 2) == cursor, "装饰品说明或图块")
        yield span(at, at + 32, "data", f"秘密基地装饰品 {i} · {name}", source,
                   f"类别 {category}，价格 {price}。说明 0x{start:08X}，图形编号表 0x{cursor:08X}。")
        if not i:
            continue  # Slot 0 points to the same text and metatile as slot 1.
        # Sprite decorations store one object number regardless of their footprint.
        count = 1 if permission == 4 else (1, 2, 3, 8, 4, 2, 3, 8, 9, 6)[shape]
        label = "对象编号" if permission == 4 else "地图图块编号"
        yield span(cursor, cursor + 2 * count, "data", f"装饰品{label} · {name}", source,
                   f"装饰品 {i}，指针 0x{at+28:08X}，共 {count} 个半字。")
        cursor += 2 * count
    _check(cursor == 0x5A4748, "装饰品图块终点")
    yield _text_bank(rom, range(table + 56, table + 121 * 32, 32), 0x5A4748, 0x5A5BFC, "装饰品说明文本", source)


def _rle(rom, start, expected):
    """Require complete BIOS RLUnComp packets without overrunning the declared output."""
    _check(start is not None and 0 <= start <= len(rom) - 4
           and unpack_from("<I", rom, start)[0] == (expected << 8 | 0x30), "画框 RLE 头")
    at = start + 4
    out = bytearray()
    while len(out) < expected:
        _check(at < len(rom), "画框 RLE 标记")
        flag = rom[at]
        at += 1
        size = 1 if flag >= 128 else flag + 1
        _check(at + size <= len(rom), "画框 RLE 数据")
        out.extend(rom[at:at + size] * ((flag & 127) + 3 if flag >= 128 else 1))
        at += size
    _check(len(out) == expected, "画框 RLE 长度")
    return at, bytes(out)


def painting_spans(rom):
    # Reference digests derived from the local ue56-upstream-201cbf96 archive.
    source = "华丽大赛点描循环 0x00125230 与 src/data/pointillism_points.h"
    points = rom[0x5A1F94:0x5A4514]
    _check(all(pointer(rom, cell, 9600) == 0x5A1F94 for cell in (0x1259C0, 0x125AAC))
           and unpack_from("<I", rom, 0x12524C)[0] == 3199 and max(points) < 64
           and sha256(points).hexdigest() == "caf846e9b25ded0bcd379fabe82ffeeb61a2ebc0a108ea3201f8645d5d386c67",
           "点描笔触")
    yield dict(span(0x5A1F94, 0x5A4514, "data", "华丽大赛绘画点描笔触", source,
                    "3,200 个笔触，每项 3 B。前两字节是 64 × 64 画布坐标，末字节给出方向、色彩模式与变化量。"),
               family="images")
    source = "华丽大赛画框加载 0x00130430 与 graphics/picture_frame/"
    _check(pointer(rom, 0x13046C, 256) == 0x5A989C and rom[0x2E70A0:0x2E70A8] == bytes.fromhex("15df704714df7047"),
           "画框调色板或解压入口")
    yield span(0x5A989C, 0x5A999C, "assets", "华丽大赛画框调色板", source, "原生加载长度 256 B，共 8 组 16 色。")
    decoded = sha256()
    # Interleave the tile and map bytes in category order. Lobby uses only the first 86 tiles.
    for name, cell, second in (("帅气", 0x13049C, 0x13060C), ("美丽", 0x1304B4, 0x130624),
                               ("可爱", 0x1304CC, 0x13063C), ("聪明", 0x1304EC, 0x130658),
                               ("强壮", 0x130588, 0x13067C), ("会场大厅", 0x1305B8, None)):
        count = 176 if second else 86
        for offset, label, expected in ((0, "图块", 32 * count), (4, "图块排列", 2048)):
            start = pointer(rom, cell + offset, 4, 4)
            if second:
                _check(start == pointer(rom, second + offset, 4, 4), "画框双入口")
            end, data = _rle(rom, start, expected)
            if offset:
                _check(max(v & 1023 for v in unpack_from("<1024H", data)) < count, "画框图块索引")
            decoded.update(data)
            yield dict(span(start, end, "assets", f"华丽大赛画框{label} · {name}", source,
                            f"资源指针 0x{cell+offset:08X}。{count} 个 4bpp 图块，排列为 32 × 32 格。"),
                       codec="RLE", decodedBytes=len(data), family="images")
    _check(decoded.hexdigest() == "8b0401eb15774f7fe1b352f44c0a99bf84b1b7896b895f368a3e11a926830694", "画框图块与排列")
    for cell, at, count, start, end, label in (
            (0x13017C, 0x5B07D4, 5, 0x27EA1F, 0x27EA52, "华丽大赛组别"),
            (0x1301E4, 0x5B07F4, 15, 0x27EA7F, 0x27ECB6, "博物馆画作题词")):
        source = f"题词读取 0x{cell:08X} 与 src/contest_painting.c"
        _check(pointer(rom, cell, count * 4) == at, label)
        yield span(at, at + count * 4, "data", label + "文本索引", source)
        yield _text_bank(rom, range(at, at + count * 4, 4), start, end, label + "文本", source)


def contest_opponent_spans(rom):
    source = "华丽大赛对手筛选 0x000DABC2，循环上限与记录步长 0x000DAC3A"
    start, flags = 0x5880A4, 0x5898A4
    _check(pointer(rom, 0xDABE4, 96 * 64) == pointer(rom, 0xDACB0, 96 * 64) == start
           and pointer(rom, 0xDABE8, 96) == flags
           and rom[0xDABC2:0xDABCC] == bytes.fromhex("084a084b107f8007800f")
           and rom[0xDAC3A:0xDAC44] == bytes.fromhex("4032013301355f2dc0d9"), "大赛对手读取")
    ranks = [0] * 4
    for at in range(start, flags, 64):
        ranks[rom[at + 28] & 3] += 1
        _check(0 < unpack_from("<H", rom, at)[0] <= 411
               and 255 in rom[at + 2:at + 13] and 255 in rom[at + 13:at + 21]
               and all(0 < move <= 354 for move in unpack_from("<4H", rom, at + 30))
               and rom[at + 44:at + 64] == bytes(16) + bytes.fromhex("ffff0000"), "大赛参赛记录")
    _check(ranks == [24] * 4 and set(rom[flags:flags + 96]) == {0, 2}, "大赛组别与筛选标记")
    yield span(start, flags, "data", "华丽大赛对手资料", source,
               "每项 64 B，四个等级各 24 项。核对物种、昵称、训练家名、等级和四个招式。")
    yield span(flags, flags + 96, "data", "华丽大赛对手筛选标记", source,
               "按对手编号同步读取，每项 1 B。")


def screen_spans(rom):
    """Bound tilemaps by their native layer copies and DMA transfer sizes."""
    source = "界面背景图块复制 0x00078302、0x00079836 与显存搬运 0x0007B710–0x0007BA64"
    _check(rom[0x78302:0x78310] == bytes.fromhex("0749802212010220002389f776fb")
           and rom[0x78324:0x78332] == bytes.fromhex("0849802212010320002389f765fb")
           and rom[0x79840:0x79848] == rom[0x798C8:0x798D0] == bytes.fromhex("0f20009011200190")
           and rom[0x79850:0x79854] == bytes.fromhex("88f742fe")
           and rom[0x798D8:0x798DC] == bytes.fromhex("88f7fefd"), "界面背景复制大小")
    for destination, control, count, vram, length in (
            (0x7B774, 0x7B778, 0x7B77C, 0x06002800, 4096),
            (0x7B7EC, 0x7B7F0, 0x7B7F4, 0x06002800, 2048),
            (0x7BA90, 0x7BA84, 0x7BA88, 0x06009000, 4096),
            (0x7B8E4, 0x7B8D8, 0x7B8E8, 0x06009000, 256),
            (0x7B900, 0x7B904, 0x7B908, 0x06009000, 256)):
        _check(unpack_from("<I", rom, destination)[0] == vram
               and unpack_from("<I", rom, control)[0] == 0x040000D4
               and unpack_from("<I", rom, count)[0] == 0x80000000 | (length // 2), "背景显存搬运长度")
    for cell, at, count, maximum, banks in (
            (0x799D8, 0x32C6C0, 255, 49, {0}), (0x79880, 0x32C8BE, 255, 14, {0}),
            (0x78320, 0x32CABC, 1024, 79, {1}), (0x78348, 0x32D2BC, 1024, 95, {2}),
            (0x7B7E8, 0x32FFC0, 1024, 79, {0, 2}), (0x7B720, 0x3369A0, 2048, 125, {0, 2}),
            (0x7BA8C, 0x331F60, 2048, 150, {0, 3})):
        entries = unpack_from(f"<{count}H", rom, at)
        _check(pointer(rom, cell, count * 2) == at and max(v & 1023 for v in entries) == maximum
               and {v >> 12 for v in entries} == banks, "背景图块索引")
        yield dict(span(at, at + count * 2, "assets", "界面背景图块排列", source,
                        f"读取指针 0x{cell:08X}。共 {count} 格，每格 2 B，最大图块编号 {maximum}。"),
                   family="images")
    _check(rom[0x7B878:0x7B884] == bytes.fromhex("154b164ca125ad011549164e")
           and unpack_from("<4I", rom, 0x7B8D0) == (0x08332F60, 0x06004000, 0x040000D4, 0x80000800)
           and pointer(rom, 0x7B9C0, 0x2840) == 0x332F60, "界面图块搬运")
    yield dict(span(0x332F60, 0x3357A0, "assets", "界面背景图块", source,
                    "0x0007B878 取 0xA1 × 64 B，分批写入显存 0x06004000。"), family="images")
    for at, cell, second in ((0x3357A0, 0x7B8E0, 0x7B9D0), (0x3358A0, 0x7B8FC, 0x7B9EC)):
        _check(pointer(rom, cell, 256) == pointer(rom, second, 256) == at, "界面图块排列双入口")
        yield dict(span(at, at + 256, "assets", "界面背景图块排列", source,
                        f"读取指针 0x{cell:08X}、0x{second:08X}。搬运 128 个半字至 0x06009000。"),
                   family="images")


def minigame_spans(rom):
    verify_standard(rom)
    yield from chat_spans(rom)
    yield from marking_spans(rom)
    yield from story_spans(rom)
    yield from mail_spans(rom)
    yield from fly_spans(rom)
    yield from decoration_spans(rom)
    yield from painting_spans(rom)
    yield from contest_opponent_spans(rom)
    yield from screen_spans(rom)
