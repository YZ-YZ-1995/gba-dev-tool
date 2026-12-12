"""Follow next108 field graphics and surviving legacy species animation indices."""

from collections import defaultdict
from itertools import pairwise
import struct

from audit_next108_rom_map import pointer, span


OBJECT_SOURCE = "地图对象读取 0x0008E694、扩展分派 0x014A2BCE 与动画帧索引"
BERRY_SOURCE = "树果树更新程序 0x0008E5F4 与三个阶段目录指针 0x0008E688–0x0008E690"
ANIMATIONS = {0x5090AC: 1, 0x5090B0: 20, 0x509100: 20, 0x5091A0: 20, 0x5092E8: 20}
SHAPES = {
    # OAM and subsprite tables, indexed by the dimensions of a 4bpp frame.
    (16, 16): (0x5094FC, 0x50954C), (16, 32): (0x509514, 0x5095A0),
    (32, 32): (0x50951C, 0x5095F4), (64, 64): (0x509524, 0x5096D4),
}


def _image(start, width, height, label, source, note):
    size = width * height // 2
    return dict(span(start, start + size, "assets", label, source, note),
                width=width, height=height, codec="4bpp", decodedBytes=size)


def _animations(rom, limits):
    commands = {}
    for table, count in ANIMATIONS.items():
        largest = -1
        for cell in range(table, table + count * 4, 4):
            start = pointer(rom, cell, 8, 4)
            if start is None or not 0x5089FC <= start < 0x5090AC:
                raise ValueError("地图对象动画命令指针不符")
            for at in range(start, start + 20, 4):
                index, flags = struct.unpack_from("<hH", rom, at)
                if index == -2 and flags == 0 and at > start:
                    commands[start] = at + 4
                    break
                if not 0 <= index <= 8 or not flags & 63 or flags >= 256:
                    raise ValueError("地图对象动画帧号或时长不符")
                largest = max(largest, index)
            else:
                raise ValueError("地图对象动画循环命令缺失")
        limits[table] = largest + 1
        yield span(table, table + count * 4, "data", "地图对象动画命令指针", OBJECT_SOURCE,
                   f"已核对 {count} 个入口，最大帧索引为 {largest}。")
    for start, end in sorted(commands.items()):
        yield span(start, end, "data", "地图对象循环动画命令", OBJECT_SOURCE,
                   "每条 4 B，含帧号、时长和翻转标志，末条返回首帧。")


def _objects(rom):
    primary = pointer(rom, 0x8E6D8, 239 * 4, 4)
    extra = pointer(rom, 0x14A2C10, 240 * 36, 4)
    if (primary != 0x505620 or extra != 0x39CF00
            or rom[0x14A2BCE:0x14A2BE2] != bytes.fromhex("4e2806d1081c0e49c20080188000401804331847")):
        raise ValueError("地图对象扩展分派或表首不符")
    limits = {}
    yield from _animations(rom, limits)
    # The extended lookup multiplies the secondary index by 36. Slots 0 and 1
    # have inconsistent headers. Stop at the last structurally verified slot.
    descriptors = [(pointer(rom, primary + i * 4, 36, 4), f"图形 {i}") for i in range(239)]
    descriptors.extend((extra + i * 36, f"扩展图形 {i}") for i in range(2, 240))
    frames = defaultdict(list)
    for at, owner in descriptors:
        if at is None:
            raise ValueError("地图对象图形描述符地址无效")
        table = pointer(rom, at + 28, 8, 4)
        if table is None:
            raise ValueError("地图对象帧目录地址无效")
        entries = frames[table]
        animation = pointer(rom, at + 24, 4, 4)
        size, width, height = struct.unpack_from("<HHH", rom, at + 6)
        if extra <= at < extra + 240 * 36:
            shape = (pointer(rom, at + 16, 8, 4), pointer(rom, at + 20, 4, 4))
            if (SHAPES.get((width, height)) != shape or size != width * height // 2
                    or pointer(rom, at + 32, 4, 4) != 0x2EC6A8 or animation not in limits):
                raise ValueError(f"扩展对象图形描述符不符：{at:#x}")
            yield span(at, at + 36, "data", f"地图对象图形描述符 · {owner}", OBJECT_SOURCE,
                       f"{width} × {height} 像素。动画指针表 0x{animation:08X}，帧表 0x{table:08X}。")
        if animation in limits and size == width * height // 2:
            entries.append((owner, width, height, limits[animation]))

    images = defaultdict(list)
    for start, stop in pairwise(sorted(frames) + [len(rom)]):
        for owner, width, height, count in frames[start]:
            # Some actors only supply a subset of the shared animation frames.
            # Never infer a frame across the next table or a mismatching cell.
            size = width * height // 2
            for cell in range(start, min(start + count * 8, stop - 7), 8):
                pixels = pointer(rom, cell, size, 4)
                if pixels is None or struct.unpack_from("<I", rom, cell + 4)[0] != size:
                    break
                images[pixels, width, height].append((cell, owner, (cell - start) // 8))

    # Pointers surviving a repack can overlap other frames. Discard both
    # interpretations; the caller also excludes existing non-graphic evidence.
    conflicts = set()
    previous, end = None, 0
    for current in sorted(images):
        pixels, width, height = current
        if pixels < end:
            conflicts.update((previous, current))
        if pixels + width * height // 2 > end:
            previous, end = current, pixels + width * height // 2
    cells = set()
    for (pixels, width, height), refs in sorted(images.items()):
        if (pixels, width, height) in conflicts:
            continue
        for cell, owner, index in refs:
            if cell not in cells:
                yield span(cell, cell + 8, "data", "地图对象动画帧指针", OBJECT_SOURCE,
                           f"{owner}，帧索引 {index}。指针指向 0x{pixels:08X}，标称长度 {width * height // 2} B。")
                cells.add(cell)
        note = "、".join(f"{owner} 的第 {index + 1} 帧（指针 0x{cell:08X}）" for cell, owner, index in refs)
        yield _image(pixels, width, height, "地图对象图像帧", OBJECT_SOURCE, note)


def _berries(rom):
    stages, frames, colors = (pointer(rom, at, 43 * 4, 4) for at in (0x8E688, 0x8E68C, 0x8E690))
    if ((stages, frames, colors) != (0x50C908, 0x50C7B0, 0x50C85C)
            or rom[0x8E65A:0x8E668] != bytes.fromhex("0c4820180068f8600b4824182068")):
        raise ValueError("树果树图形读取器不符")
    for table, label in ((stages, "生长阶段"), (frames, "动画帧目录"), (colors, "调色板编号")):
        yield span(table, table + 43 * 4, "data", f"树果树{label}指针表", BERRY_SOURCE, "43 条原生指针。")
    owners = defaultdict(list)
    for i in range(43):
        table = pointer(rom, frames + i * 4, 77, 4)
        if (table is None or not 0x50BE48 <= table <= 0x50C758 or (table - 0x50BE48) % 80
                or pointer(rom, colors + i * 4, 5) != table + 72
                or pointer(rom, stages + i * 4, 5) != 0x50C7AA):
            raise ValueError("树果树目录配对不符")
        owners[table].append(str(i + 1))
    if len(owners) != 30 or rom[0x50C7AA:0x50C7AF] != bytes((61, 61, 62, 62, 62)):
        raise ValueError("树果树共用图形编号不符")
    yield span(0x50C7AA, 0x50C7AF, "data", "树果树生长阶段图形编号", BERRY_SOURCE, "五个阶段共用图形 61、62。")
    for table, ids in sorted(owners.items()):
        note = f"树果序号 {'、'.join(ids)}。"
        # The ordinary object table already records the first cell of the shared table.
        start = table + 8 if table == 0x50BE48 else table
        yield span(start, table + 72, "data", "树果树动画帧指针", BERRY_SOURCE, note + "原表共 9 条，每条 8 B。")
        yield span(table + 72, table + 77, "data", "树果树阶段调色板编号", BERRY_SOURCE, note + "每阶段 1 B。")
        for i in range(9):
            height = 16 if i < 3 else 32
            cell = table + i * 8
            pixels = pointer(rom, cell, 8 * height, 4)
            group = (table - 0x50BE48) // 80
            expected = 0x4E9E98 + 128 * i if i < 3 else 0x4EA018 + (group * 6 + i - 3) * 256
            if pixels != expected or struct.unpack_from("<I", rom, cell + 4)[0] != 8 * height:
                raise ValueError("树果树图像帧地址或长度不符")
            if i >= 3 or table == 0x50BE48:
                yield _image(pixels, 16, height, "树果树图像帧", BERRY_SOURCE,
                             ("所有树果共用。" if i < 3 else note) + f"帧索引 {i}，指针 0x{cell:08X}。")


def _window_borders(rom):
    source = "窗口样式索引 0x00098758 与图块、调色板载入 0x00098800"
    table = 0x51021C
    if (rom[0x98758:0x98768] != bytes.fromhex("00b50006000e132806d8c00001494018")
            or rom[0x98800:0x9881A] != bytes.fromhex("e4006119096890225200331c69f79af804356419206841462022")
            or any(pointer(rom, at, 160, 4) != table for at in (0x9876C, 0x98778, 0x98828))):
        raise ValueError("窗口边框读取入口或目录不符")
    yield span(table, table + 160, "data", "窗口边框图像与调色板指针表", source,
               "样式索引 0 至 19，每条 8 B。图块占 288 B，调色板占 32 B。")
    for index in range(20):
        cell = table + index * 8
        image = pointer(rom, cell, 288, 4)
        palette = pointer(rom, cell + 4, 32, 4)
        if (image != 0x50E87C + 288 * index or palette != 0x50FEFC + 32 * index
                or max(struct.unpack_from("<16H", rom, palette)) >= 0x8000):
            raise ValueError("窗口边框图块或调色板不符")
        note = f"窗口样式索引 {index}，指针记录 0x{cell:08X}。"
        yield _image(image, 24, 24, "窗口边框图块", source, note + "九个 8 × 8 图块。")
        yield dict(span(palette, palette + 32, "assets", "窗口边框调色板", source, note),
                   codec="BGR555", paletteColors=16, decodedBytes=32)


def _legacy_species_animations(rom):
    source = "旧物种目录 0x00309AAC、动画入口 0x00308CBC 与逐帧命令核对"
    commands, entries, directory, end = 0x305F68, 0x308CBC, 0x309AAC, 0x30A118
    starts = [commands]
    for at in range(commands, entries, 4):
        frame, duration = struct.unpack_from("<HH", rom, at)
        if (frame, duration) == (0xFFFF, 0) and at > starts[-1]:
            starts.append(at + 4)
        elif frame > 3 or not 1 <= duration <= 63:
            raise ValueError("旧物种动画帧号、时长或终止命令不符")
    if len(starts) != 478 or starts[-1] != entries or rom[0x2FF538:0x2FF540] != bytes.fromhex("00000000ffff0000"):
        raise ValueError("旧物种动画命令边界或静止帧不符")
    # Every non-static pointer consumes the next complete sequence in ROM order.
    groups, targets = [], []
    for cell in range(entries, directory, 4):
        target = pointer(rom, cell, 8, 4)
        if target == 0x2FF538:
            groups.append(cell)
        else:
            targets.append(target)
    if targets != starts[:-1] or len(groups) != 415:
        raise ValueError("旧物种动画入口与帧命令未能逐项对应")
    # IDs 252–276 share one animation. ID 385 has four one-frame form animations
    # in place of the usual leading pointer to the common static command.
    forms = 0x3098C8
    for index in range(4):
        cmd = pointer(rom, forms + index * 4, 8, 4)
        if cmd is None or struct.unpack_from("<4H", rom, cmd) != (index, 1, 0xFFFF, 0):
            raise ValueError("旧物种多形态动画不符")
    expected = groups[:252] + [groups[252]] * 25 + groups[253:361] + [forms] + groups[361:386]
    if [pointer(rom, cell, 4, 4) for cell in range(directory, end, 4)] != expected:
        raise ValueError("旧物种动画目录指针不符")
    yield span(commands, entries, "data", "旧物种动画帧命令", source,
               "477 组。每条 4 B，含帧索引和时长，组末为 FF FF 00 00。未确认当前游戏调用。")
    yield span(entries, directory, "data", "旧物种动画入口表", source,
               "892 个指针，415 个指向共用静止帧 0x002FF538，其余逐一指向完整动画。部分入口已无对应目录项。")
    # The next word, 0xFF3099C4, is not a ROM pointer. Leave it and later reused data out.
    yield span(directory, end, "data", "旧物种动画目录残段", source,
               "仅保留编号 0 至 410 的 411 项有效指针。252 至 276 共用入口，385 有四个形态。未确认当前游戏调用。")


def extra_graphic_spans(rom):
    """Yield structurally verified references; caller excludes occupied ranges."""
    for group in (_objects, _berries, _window_borders, _legacy_species_animations):
        for row in group(rom):
            yield dict(row, family="images")
