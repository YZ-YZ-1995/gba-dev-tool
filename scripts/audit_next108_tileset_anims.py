"""Resolve next108 tileset animation transfers from map layouts and Thumb loaders."""

from collections import defaultdict
from itertools import pairwise
import struct

from audit_next108_map_names import map_catalog
from audit_next108_rom_map import pointer, span


SOURCE = "地图布局 → 主副图集 +20 → 动画分派 0x009EA100 → 图块传输队列 0x000A0980"
OLD_SOURCE = "原生图块动画读取 0x000A1394–0x000A1868，按索引及传输长度核对"
VRAM = 0x06000000


def _check(rom, at, pattern):
    expected = bytes.fromhex(pattern)
    if rom[at:at + len(expected)] != expected:
        raise ValueError(f"图块动画原生指令不符：{at:#x}")


def _field_updates(rom):
    source = "地图图块配对选择 0x0009DA30、坐标偏移与写入 0x0009DA88"
    _check(rom, 0x9DA7C, "281c183030bc02bc0847")
    _check(rom, 0x9DAB6, "0020205630180121615679186288eaf714fc")
    _check(rom, 0x9DADE, "042028563018052169567918ea88eaf700fc")
    for literal in (0x9DB30, 0x9DB54, 0x9DB78):
        start = pointer(rom, literal, 32, 4)
        if start is None:
            raise ValueError("地图成对图块指针无效")
        for i, offsets in enumerate(((0, 0, 0, 1), (0, -1, 0, 0), (0, 0, 1, 0), (-1, 0, 0, 0))):
            x, y, first, dx, dy, second = struct.unpack_from("<bbHbbH", rom, start + i * 8)
            if ((x, y, dx, dy) != offsets or not 0x250 <= first <= 0x25A
                    or second != first + (8 if i < 2 else 1)):
                raise ValueError("地图成对图块位移或编号不符")
        yield span(start, start + 32, "data", "地图成对图块替换表", source,
                   f"指针位置 0x{literal:08X}。四组相邻图块，每组含两个有符号坐标偏移及对应图块编号。")

    _check(rom, 0x9E162, "0749600040180088fff76dfaea1e01219140")
    _check(rom, 0x9E19A, "0849600040180088fff777fa0004ea1e")
    table = 0x5103C8
    if (any(pointer(rom, at, 40, 2) != table for at in (0x9E140, 0x9E180, 0x9E1BC))
            or [v for v in struct.unpack_from("<20H", rom, table) if v] != list(range(0x4001, 0x400B))):
        raise ValueError("地图坐标与变量编号不符")
    yield span(table, table + 40, "data", "地图坐标行与变量对照表",
               "地图坐标检查 0x0009E108、变量写入 0x0009E14C 与读取 0x0009E184",
               "横坐标 3 至 13 对应变量的各位。纵坐标 6 至 19 用作表下标，跳过编号为零的行。")


def _dispatcher(rom):
    _check(rom, 0xA0A6E, "034c00f003f810bc01bc0047204701a19e08")
    _check(rom, 0x9EA100, "ffb5128847480068006900281ad04669002e17d0f77b002421017118")
    _check(rom, 0x9EA144, "37480068406900281ad04669002e17d0f77b002421017118")
    _check(rom, 0x9EA1B8, "4a8901263e40012e01d0104005e012b4111c174c00f028f812bc8a890c680d89")
    _check(rom, 0x9EA208, "37b580000019006808496d0149195201074c00f001f837bd2047")
    _check(rom, 0x9EA224, "18730302e17b2e08147b0302000000050000000681090a08")
    _check(rom, 0xA0980, "70b5041c0d1c1204160c0f4b18781328")
    yield span(0x9EA100, 0x9EA188, "code", "主副图集动画分派", SOURCE,
               "从布局 +16、+20 取主副图集。按各图集动画目录首条的末字节读取记录数。")
    yield span(0x9EA188, 0x9EA206, "code", "图集动画帧选择与换色", SOURCE,
               "按标志切换后备记录，通过掩码或取余选择帧。色盘分支单独拷贝。")
    yield span(0x9EA208, 0x9EA222, "code", "图集动画图块传输", SOURCE,
               "查帧指针后将目标图块号与图块数分别乘以 32，调用传输队列。")
    yield span(0x9EA224, 0x9EA23C, "data", "图集动画地址常量", SOURCE,
               "地图、取余函数、色盘缓冲、调色板 RAM、显存与图块传输入口。")


def _map_banks(rom):
    maps, _ = map_catalog(bytes(rom))
    banks = defaultdict(list)
    for (group, number), (_, header, _, name) in maps.items():
        layout = pointer(rom, header, 24, 4)
        if layout is None:
            continue
        for role, field in enumerate((16, 20)):
            tileset = pointer(rom, layout + field, 24, 4)
            if tileset is None or rom[tileset:tileset + 2] != bytes((1, role)):
                continue
            bank = pointer(rom, tileset + 20, 16, 4)
            if bank is not None:
                banks[bank].append(dict(group=group, id=number, name=name))
    return banks


def _records(rom, tables):
    banks = _map_banks(rom)
    # These nine records no longer have a direct tileset owner. The original
    # code reads the same frame tables and eight VRAM slots. Slot 1 matches
    # the live single-entry replacement except for the record count.
    retired = 0x9EA290
    if (retired in banks or 0x6D1394 not in banks
            or rom[retired + 16:retired + 31] != rom[0x6D1394:0x6D1394 + 15]
            or pointer(rom, 0xA1468, 32, 4) != 0x515824
            or pointer(rom, 0xA1490, 8, 4) != 0x515964):
        raise ValueError("替换前后的图集动画目录不符")
    banks[retired] = []
    for bank, maps in sorted(banks.items()):
        count = rom[bank + 15]
        if not 1 <= count <= 32 or bank + count * 16 > len(rom):
            raise ValueError("图集动画记录数越界")
        for at in range(bank, bank + count * 16, 16):
            shift, threshold, mask, phase, tile, limit, blocks, flags, total = struct.unpack_from(
                "<4B3H2B", rom, at + 4)
            if (total != count or mask != (1 << shift) - 1 or phase > mask
                    or flags not in (0, 1, 2, 4, 13, 16) or tile + blocks > 1024 or blocks == 0):
                raise ValueError(f"图集动画记录不符：{at:#x}")
            if flags & 2:
                # This entry points into Thumb code, not an aligned image directory.
                if at != 0x9EA6D0 or pointer(rom, at, 1) != 0xA1659:
                    raise ValueError("图集换色分支指针不符")
                continue
            if flags & 8 and (threshold != 11 or at + 16 >= bank + count * 16 or rom[at + 30] != 16):
                raise ValueError("图集动画后备帧记录不符")
            frames = limit if flags & 1 else limit + 1
            table = pointer(rom, at, frames * 4, 4)
            if table is None or not 1 <= frames <= 12 or (not (flags & 1) and limit & frames):
                raise ValueError(f"图集动画帧索引不符：{at:#x}")
            if bank == retired and at != bank + 16:
                if table != 0x515824 or struct.unpack_from("<I", rom, 0x515804 + phase * 4)[0] != VRAM + tile * 32:
                    raise ValueError("旧图集动画目标不符")
            tables[table].add((frames, blocks * 32, at))
        # A descriptor within a PCM sample is also used by the engine.
        # Preserve that sample's annotation, while following its frame pointers.
        if bank == 0x6CDFFC:
            continue
        label = "图集动画调度表" if maps else "旧图集动画调度表"
        note = f"{count} 条记录，每条 16 B，含帧表指针、更新时序、目标图块与传输数量。"
        if not maps:
            note += "与原生读取器交叉核对，未见现用图集直接引用。"
        elif bank == 0x9EA6D0:
            note += "换色分支原始指针为 0x080A1659，未按图像目录解析。"
        row = span(bank, bank + count * 16, "data", label, SOURCE, note)
        if maps:
            row["maps"] = maps
        yield row


def _original_loaders(rom, tables):
    # These two transfer routines choose a frame with index & 3 and copy
    # 128 bytes from it. No current map assignment is inferred from this.
    for at, target in ((0xA149C, 0x06005400), (0xA14FC, 0x06007400)):
        _check(rom, at, "c021890201400548890b0918086804498022")
        if (pointer(rom, at + 28, 16, 4) != 0x515D8C
                or struct.unpack_from("<I", rom, at + 32)[0] != target):
            raise ValueError("原生四帧图块动画指针不符")
        tables[0x515D8C].add((4, 128, at + 28))

    for literal, table, destination in (
        (0xA13E4, 0x515344, 0x4C00), (0xA13EC, 0x515364, 0x5000),
        (0xA146C, 0x515804, 0x5000), (0xA14F4, 0x5161BC, 0x5C00),
    ):
        addresses = tuple(VRAM + destination + index * 128 for index in range(8))
        if pointer(rom, literal, 32, 4) != table or struct.unpack_from("<8I", rom, table) != addresses:
            raise ValueError("图块动画显存目标表不符")
        yield span(table, table + 32, "data", "图块动画显存目标表", OLD_SOURCE,
                   f"原生字面量 0x{literal:08X}。8 个目标，从 0x{addresses[0]:08X} 起间隔 128 B。")

    _check(rom, 0xA181C, "124ac02189020140890b891808681049102245f2")
    table = pointer(rom, 0xA1868, 16, 4)
    if table != 0x52487C or pointer(rom, 0xA18DC, 16, 4) != table:
        raise ValueError("图块动画调色板表不符")
    yield span(table, table + 16, "data", "图块动画调色板指针", OLD_SOURCE,
               "原生换色例程 0x000A1818 以低两位选取四组颜色之一。")
    for index in range(4):
        at = pointer(rom, table + 4 * index, 32, 4)
        if at != 0xD85640 + 32 * index or max(struct.unpack_from("<16H", rom, at)) >= 0x8000:
            raise ValueError("图块动画调色板不符")
        yield dict(span(at, at + 32, "assets", "图块动画调色板", OLD_SOURCE,
                        f"索引 {index}，16 个 BGR555 颜色。"), codec="BGR555", decodedBytes=32)


def _frame_data(rom, tables):
    images = defaultdict(list)
    for table, refs in sorted(tables.items()):
        shapes = {(count, size) for count, size, _ in refs}
        if len(shapes) != 1:
            raise ValueError("共享图块动画帧表的读取长度不一致")
        count, size = shapes.pop()
        source = OLD_SOURCE if table == 0x515D8C else SOURCE
        at = min(ref[2] for ref in refs)
        yield span(table, table + 4 * count, "data", "图集动画帧指针表", source,
                   f"引用位置 0x{at:08X}，共 {count} 个指针槽。每次传输 {size} B。")
        for index in range(count):
            cell = table + 4 * index
            pixels = pointer(rom, cell, size, 4)
            if pixels is None:
                raise ValueError(f"图集动画帧指针无效：{cell:#x}")
            images[pixels, pixels + size].append((table, index))
    for (start, end), refs in sorted(images.items()):
        source = OLD_SOURCE if refs[0][0] == 0x515D8C else SOURCE
        notes = "、".join(f"0x{table:08X}[{index}]" for table, index in refs)
        yield dict(span(start, end, "assets", "图集动画图块帧", source,
                        f"{(end - start) // 32} 个 8 × 8 图块。帧表与索引 {notes}。"),
                   codec="4bpp", decodedBytes=end - start)


def tile_animation_spans(rom):
    tables = defaultdict(set)
    rows = [*_field_updates(rom), *_dispatcher(rom), *_records(rom, tables),
            *_original_loaders(rom, tables), *_frame_data(rom, tables)]
    rows.sort(key=lambda row: row["start"])
    if any(a["end"] > b["start"] for a, b in pairwise(rows)):
        raise ValueError("图集动画记录或帧边界重叠")
    for row in rows:
        yield dict(row, family="maps")
