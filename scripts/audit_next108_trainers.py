"""Read trainer descriptors and team data from verified next108 native references."""

from collections import defaultdict
import struct

from audit_next108_rom_map import pointer, span
from gba_tool.native_trainer_integrity import TABLES, TRAINER_ROOT
from audit_next108_archived_graphics import unpack_image


SOURCE = "原生训练家资料表读取 0x000619D4；src/gba_tool/native_trainer_integrity.py"
GRAPHIC_SOURCE = "训练家资料 +3 → 0x000619D0 → 图像与调色板读取 0x0005DF38，LZ10 逐条解码"
ANIMATION_SOURCE = "训练家精灵模板动画读取 0x0006A1A8 与坐标读取 0x0006696C"
# Retain the existing asset annotations wherever an encoded stream shares
# bytes with an item icon, map object or species image. Audit the pointer
# and full decode in the descriptor, without assigning the stream twice.
SHARED_STREAMS = {
    0x1195054: "道具图标调色板", 0x132E31C: "地图对象图像帧", 0x14C22DC: "地图对象图像帧",
    0x1307170: "宝可梦正面图像", 0x12E7250: "宝可梦正面图像", 0x1406860: "宝可梦正面图像",
}


def _graphic_rows(rom, cell, index, tag, declared, image):
    size = 2048 if image else 32
    label = "训练家对战图像" if image else "训练家对战调色板"
    start = pointer(rom, cell, 4, 4)
    if start is None:
        raise ValueError(f"训练家图像资源指针无效：{cell:#x}")
    result = unpack_image(rom, start, len(rom))
    if result is None or len(result[0]) != size:
        raise ValueError(f"训练家资源解码长度不符：{cell:#x}")
    _, used, extra = result
    detail = f"标记号 {tag}。"
    if image and declared != size:
        detail += "描述符标称 4,096 B，LZ10 头仅声明 2,048 B。"
    if extra:
        detail += f"末标记完整展开后超出 {extra} B，核验时裁剪至 {size:,} B。"
    if start in SHARED_STREAMS:
        detail += f"压缩流与{SHARED_STREAMS[start]}有交叠，仅标注本条引用。"
    note = f"压缩流 0x{start:08X}，占 {used} B，解码 {size:,} B。{detail}"
    yield span(cell, cell + 8, "data", f"{label}描述符 · {index}", GRAPHIC_SOURCE, note)
    if start not in SHARED_STREAMS:
        dimensions = dict(width=64, height=64) if image else dict(paletteColors=16)
        yield dict(span(start, start + used, "assets", f"{label} · {index}", GRAPHIC_SOURCE,
                        f"描述符 0x{cell:08X}。{detail}"), codec="LZ10", decodedBytes=size, **dimensions)


def trainer_graphics_spans(rom):
    """Follow the trainer picture index independently of the repeating sprite tag."""
    count, slots = 250, 93
    artwork, palettes, animations, coords = (
        pointer(rom, literal, count * stride, 4)
        for literal, stride in ((0x5DF78, 8), (0x5DF80, 8), (0x6A1BC, 4), (0x66A38, 4))
    )
    if ((artwork, palettes, animations, coords) != (0x101BE90, 0x101C660, 0x101CE30, 0x101D218)
            or pointer(rom, 0x61AC4, 40, 4) != 0x10019F8
            or rom[0x619D0:0x619E8] != bytes.fromhex("3c4a198888004018c0008018c0788046394e3178fcf7a8fa")
            or rom[0x5DF4C:0x5DF52] != bytes.fromhex("e4000a4aa218")
            or rom[0x5DF62:0x5DF70] != bytes.fromhex("d6f751fd06482418201cd6f70efb")
            or rom[0x6A1A8:0x6A1B2] != bytes.fromhex("0448a10009180868a860")
            or rom[0x6696C:0x6697C] != bytes.fromhex("324942469000401800780824241aa404")):
        raise ValueError("训练家图像、调色板、动画或坐标的原生读取不符")

    directory, command = 0x3051F8, 0x2FF538
    if (any(pointer(rom, directory + i * 4, 8, 4) != command for i in range(slots))
            or rom[command:command + 8] != bytes.fromhex("00000000ffff0000")):
        raise ValueError("训练家共用动画指令或引用不符")
    for index in range(count):
        image_cell, palette_cell = artwork + index * 8, palettes + index * 8
        declared, tag = struct.unpack_from("<HH", rom, image_cell + 4)
        palette_tag, reserved = struct.unpack_from("<HH", rom, palette_cell + 4)
        if (not 0 <= tag < slots or palette_tag != tag or reserved
                or pointer(rom, animations + index * 4, 4, 4) != directory + tag * 4
                or declared != (4096 if tag in (50, 51, 54, 56, 64, 85) else 2048)
                or struct.unpack_from("<BBH", rom, coords + index * 4) != (8, declared // 2048, 0)):
            raise ValueError(f"训练家图像索引 {index} 的标记号、标称长度或坐标记录不符")
        for cell, image in ((image_cell, True), (palette_cell, False)):
            for row in _graphic_rows(rom, cell, index, tag, declared, image):
                yield dict(row, family="images")

    for start, length, name, note in (
        (animations, count * 4, "训练家对战动画指针表", "250 个图像索引按标记号复用 93 个动画槽。"),
        (coords, count * 4, "训练家对战图像坐标表",
         "250 条，每条 4 B。绘制例程按首字节计算纵坐标，次字节与描述符标称长度对应。"),
        (directory, slots * 4, "训练家对战动画槽位", "93 个指针均指向 0x002FF538。"),
        (command, 8, "训练家对战共用动画命令", "显示帧 0 后结束。"),
    ):
        yield dict(span(start, start + length, "data", name, ANIMATION_SOURCE, note), family="images")


def trainer_spans(rom, *, species_count, item_count):
    _, directory, length, _ = next(entry for entry in TABLES if entry[0] == TRAINER_ROOT)
    if (pointer(rom, TRAINER_ROOT, length, 4) != directory
            or rom[0x619D4:0x619DE] != bytes.fromhex("88004018c0008018c078")):
        raise ValueError("训练家资料表原生读取不符")

    teams = defaultdict(list)
    for trainer, at in enumerate(range(directory, directory + length, 40)):
        flags = rom[at]
        count = rom[at + 32]
        if flags > 3 or not 1 <= count <= 6 or 0xFF not in rom[at + 4:at + 16]:
            continue
        stride = 16 if flags & 1 else 8
        size = stride * count
        start = pointer(rom, at + 36, size, 4)
        if start is None:
            continue
        members = (struct.unpack_from("<4H", rom, cell) for cell in range(start, start + size, stride))
        if not all(1 <= level <= 100 and 0 < species < species_count and (not flags & 2 or item < item_count)
                   for _, level, species, item in members):
            continue
        yield span(at, at + 40, "data", f"训练家对战资料 · {trainer}", SOURCE,
                   f"队伍 {count} 位成员，指针指向 0x{start:08X}。")
        teams[start, start + size, stride, flags].append(trainer)

    for (start, end, stride, flags), ids in sorted(teams.items()):
        count = (end - start) // stride
        text = f"编号 {'、'.join(map(str, ids))}，{count} 位成员，单条 {stride} B。"
        text += "含自定义招式。" if flags & 1 else ""
        text += "含携带道具。" if flags & 2 else ""
        yield span(start, end, "data", "训练家队伍成员", SOURCE, text)

    frontier = 0x5D97BC
    _, _, length, _ = next(entry for entry in TABLES if entry[:2] == (None, frontier))
    if (pointer(rom, 0x194D5C, length, 4) != frontier
            or rom[0x194D48:0x194D4E] != bytes.fromhex("034904480860")):
        raise ValueError("对战开拓区成员表原生读取不符")
    end = frontier + length
    for species, *fields in struct.iter_unpack("<5H4BH", rom[frontier:end]):
        if not 0 < species < species_count or fields[-3] >= 25 or fields[-1] != 0:
            raise ValueError("对战开拓区队伍条目结构不符")
    yield span(frontier, end, "data", "对战开拓区候选成员",
               "对战开拓区初始化 0x00194D48；src/gba_tool/native_trainer_integrity.py",
               f"原生校验覆盖 {length // 16} 条，每条 16 B，含物种、招式、道具索引与性格。")
