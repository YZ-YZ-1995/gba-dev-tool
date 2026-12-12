"""Read door animation, weather and field effect frames from the next108 map renderer."""

from collections import defaultdict
from hashlib import sha256
import struct

from gba_tool.rom import GBA_BASE


DOORS = "地图门图块匹配 0x8A6A0、帧拷贝 0x8A400、调色板读取 0x8A438 与门音效选择 0x8A930"
EFFECTS = "地图特效模板目录 0x5059F8、精灵模板、动画命令与帧表"
SHAPES = {0x5094EC: (8, 8), 0x5094F4: (16, 8), 0x5094FC: (16, 16), 0x509504: (32, 8),
          0x50950C: (64, 32), 0x509514: (16, 32), 0x50951C: (32, 32)}


def _ptr(rom, at):
    return struct.unpack_from("<I", rom, at)[0] - GBA_BASE


def _span(start, end, label, source, note, **fields):
    pixels = "codec" in fields
    return dict(start=start, end=end, label=label, source=source, note=note,
                kind="assets" if pixels else "data", family="images" if pixels else "maps", **fields)


def _doors(rom):
    if (rom[0x8A400:0x8A40C] != bytes.fromhex("00b5021cd07802280ad14988")
            or rom[0x8A6B4:0x8A6BC] != bytes.fromhex("0c3250680028f6d1")
            or any(_ptr(rom, at) != 0x9F633C for at in (0x8A87C, 0x8A8A8, 0x8A8D4, 0x8A90C))
            or _ptr(rom, 0x8A950) != 0x497174):
        raise ValueError("地图门读取器或目录指针不符")
    for at, expected, offsets in (
        (0x8A770, 0x496F8C, (-1, 0, 256, 512)), (0x8A7FC, 0x496FA0, (512, 256, 0, -1)),
        (0x8A7C8, 0x496FB4, (-1, 0, 512, 1024)), (None, 0x496FC8, (1024, 512, 0, -1)),
    ):
        if at is not None and _ptr(rom, at) != expected:
            raise ValueError("地图门动画步骤指针不符")
        steps = list(struct.iter_unpack("<hh", rom[expected:expected + 20]))
        if steps != [(4, x) for x in offsets] + [(0, 0)]:
            raise ValueError("地图门动画步骤不符")
        yield _span(expected, expected + 20, "地图门开合动画步骤", DOORS,
                    f"四步，每步时长 4。帧偏移 {offsets}，−1 表示恢复地图图块。"
                    + (f"指针 0x{at:08X}。" if at is not None else "双宽逆序表，未确认当前调用。"))
    original, expanded = 0x497174, 0x9F633C
    if rom[original:original + 53 * 12] != rom[expanded:expanded + 53 * 12]:
        raise ValueError("地图门图形与音效目录不一致")
    for start, count, label in ((original, 53, "地图门音效查询目录"), (expanded, 57, "地图门图形查询目录")):
        end = start + count * 12
        if rom[end:end + 12] != bytes(12):
            raise ValueError("地图门目录终止项不符")
        yield _span(start, end + 12, label, DOORS, f"{count} 条 12 B 记录和空终止项。前 53 条在两个目录中相同。")
    images, palettes = defaultdict(list), defaultdict(list)
    for at in range(expanded, expanded + 57 * 12, 12):
        tile, sound, size = struct.unpack_from("<HBB", rom, at)
        pixels, palette = _ptr(rom, at + 4), _ptr(rom, at + 8)
        length = 3 * (512 if size == 2 else 256)
        if (not 0 < tile < 1024 or sound > 2 or size > 2 or pixels % 4 or palette % 4
                or not 0 <= pixels < len(rom) - length or not 0 <= palette <= len(rom) - 8
                or max(rom[palette:palette + 8]) > 15):
            raise ValueError(f"地图门动画记录不符：{at:#x}")
        images[pixels, length].append(f"0x{tile:03X}（目录 0x{at:08X}）")
        palettes[palette].append(f"0x{tile:03X}")
    for (start, length), ids in images.items():
        width = 32 if length == 1536 else 16
        yield _span(start, start + length, "地图门开合动画图块", DOORS, "复合图块 " + "、".join(ids) + "。",
                    codec="4bpp", width=width, height=32, frameCount=3)
    for start, ids in palettes.items():
        yield _span(start, start + 8, "地图门图块调色板编号", DOORS, "复合图块 " + "、".join(ids) + "。")


def _effects(rom):
    table = 0x5059F8
    if any(_ptr(rom, at) != table for at in (0x8D4EC, 0x154270, 0x1543D4, 0x155E48)):
        raise ValueError("地图特效精灵模板目录指针不符")
    yield _span(table, table + 37 * 4, "地图特效精灵模板指针表", EFFECTS,
                "由 0x8D4EC、0x154270、0x1543D4、0x155E48 指向。共 37 个槽位。")
    for script, record, tag, palette in (
            (0x2DBB29, 0x50C9C0, 0x1004, 0x4F77B8), (0x2DBC2C, 0x50C9C8, 0x1005, 0x4F77D8),
            (0x2DBC6D, 0x50D580, 0x100D, 0x4FACB8), (0x2DBC9B, 0x50D6A0, 0x100F, 0x4FBAD8)):
        pixels = _ptr(rom, record)
        if (rom[script - 1] != 7 or _ptr(rom, script) != record or struct.unpack_from("<I", rom, record + 4)[0] != tag
                or pixels != palette or max(struct.unpack_from("<16H", rom, pixels)) > 0x7FFF):
            raise ValueError("地图特效调色板不符")
        info = f"脚本指针 0x{script:08X}，调色板标签 0x{tag:04X}。"
        yield _span(record, record + 8, "地图特效调色板指针与标签", EFFECTS, info)
        yield _span(pixels, pixels + 32, "地图特效调色板", EFFECTS, info, codec="BGR555")
    seen = set()
    images = defaultdict(list)
    for index in range(37):
        template = _ptr(rom, table + index * 4)
        if not 0x50C9FC <= template <= 0x50D6BC or template % 4:
            raise ValueError("地图特效模板位置不符")
        oam, anim, frames, affine, callback = (_ptr(rom, template + offset) for offset in range(4, 24, 4))
        note = f"地图特效 {index}，模板 0x{template:08X}。"
        if not 0 < callback < len(rom) or not callback & 1:
            raise ValueError("地图特效回调位置不符")
        yield _span(template, template + 24, "地图特效精灵模板", EFFECTS, note + f"回调指针 0x{GBA_BASE + callback:08X}。")
        if index == 21:
            if frames != -GBA_BASE or affine != 0x50D284:
                raise ValueError("地图特效仿射模板不符")
            continue  # Affine-only effect, no direct frame table.
        if oam not in SHAPES or affine != 0x2EC6A8 or not 0x50C9D8 <= anim < template:
            raise ValueError(f"地图特效模板不符：{template:#x}")
        width, height = SHAPES[oam]
        size = width * height // 2
        # Four sizes share one constant animation. Effect 28 reuses 24's two animations.
        limit = 0x50C9DC if index < 4 else {28: 0x50D3AC, 36: 0x50D6B4}.get(index, template)
        commands = {_ptr(rom, slot) for slot in range(anim, limit, 4)}
        if not commands or min(commands) < 0x50C9D0 or max(commands) >= anim:
            raise ValueError("地图特效命令位置不符")
        count = 0
        for start in sorted(commands):
            for at in range(start, anim, 4):
                frame, flags = struct.unpack_from("<hH", rom, at)
                if frame in (-2, -1):
                    break
                if frame == -3:  # Loop counter.
                    continue
                if not 0 <= frame <= 8 or not flags & 63:
                    raise ValueError("地图特效帧号或时长不符")
                count = max(count, frame + 1)
            else:
                raise ValueError("地图特效命令未终止")
        if anim not in seen:
            yield _span(min(commands), limit, "地图特效动画命令与入口表", EFFECTS,
                        note + f"入口表 0x{anim:08X}，最大帧索引 {count - 1}。")
            seen.add(anim)
        if not count or not 0x50C9DC <= frames <= 0x50D6B4:
            raise ValueError("地图特效帧表不符")
        yield _span(frames, frames + count * 8, "地图特效图像帧指针", EFFECTS,
                    note + f"{count} 条指针与长度，每条 8 B。")
        for frame in range(count):
            cell = frames + frame * 8
            start = _ptr(rom, cell)
            if (not 0x4D0000 <= start <= 0x4FBCF8 - size or struct.unpack_from("<I", rom, cell + 4)[0] != size):
                raise ValueError(f"地图特效帧地址或长度不符：{cell:#x}")
            if index == 36:
                continue  # References the start of an existing 64×64 object image.
            images[start, width, height].append(note + f"帧索引 {frame}，指针 0x{cell:08X}。")
    for (start, width, height), notes in images.items():
        yield _span(start, start + width * height // 2, "地图特效图像帧", EFFECTS, "".join(notes),
                    codec="4bpp", width=width, height=height)


def _weather(rom):
    source = "天气调色板读取 0x000AC400、图块指针与 src/field_weather_effect.c"
    if (any(_ptr(rom, cell) != 0x54C250 for cell in (0xAB2D8, 0xAC41C, 0xAC434))
            or rom[0xAC400:0xAC40C] != bytes.fromhex("0648074d291c10223af23cfe")
            or max(rom[0x54C250:0x54C270]) > 2):
        raise ValueError("天气调色板映射表或读取入口不符")
    yield _span(0x54C250, 0x54C270, "天气调色板映射类型", source,
                "背景和精灵各 16 个调色板，每个编号对应 1 B 颜色映射类型。")
    # Independently packed graphics/weather/*.png from ue56-upstream-201cbf96:
    # shared, cloud and sandstorm BGR555 palettes, then nine 4bpp images in ROM order.
    if sha256(rom[0x54C270:0x54FB50]).hexdigest() != "fd9a1d98b835746d831c8bb8c4fb38b863374d69a983fe5ba6d6c00d673e02b5":
        raise ValueError("天气图块或调色板与参考资源不符")
    for cell, start, name in ((0xAB06C, 0x54C270, "雾、雨雪等共用"),
                              (0xAC618, 0x54C290, "云"), (0xAE7B4, 0x54C2B0, "沙暴")):
        if _ptr(rom, cell) != start:
            raise ValueError("天气调色板指针不符")
        yield _span(start, start + 32, f"天气调色板 · {name}", source,
                    f"16 色，指针 0x{cell:08X}。", codec="BGR555", paletteColors=16)
    # Snow uses a pair of SpriteFrameImage entries in the template instead of a tagged sheet.
    if _ptr(rom, 0xAD1B8) != 0x54FC8C or _ptr(rom, 0x54FC98) != 0x54FC64:
        raise ValueError("天气雪花帧表不符")
    start = 0x54C2D0
    for ref, cell, tag, width, height, name in (
            (0xAE364, 0x54FD70, 0x1203, 64, 64, "斜雾"),
            (0xADD28, 0x54FD30, 0x1201, 64, 64, "水平雾"),
            (0xAC614, 0x54FB5C, 0x1200, 64, 64, "云"),
            (None, 0x54FC64, 0, 8, 8, "雪花 1"),
            (None, 0x54FC6C, 0, 8, 8, "雪花 2"),
            (0xAEA7C, 0x54FDF8, 0x1205, 8, 16, "气泡"),
            (0xADF68, 0x54FD38, 0x1202, 64, 128, "火山灰"),
            (0xACD74, 0x54FC54, 0x1206, 16, 192, "雨滴"),
            (0xAE7B0, 0x54FDDC, 0x1204, 64, 80, "沙暴")):
        size = width * height // 2
        if ((ref and _ptr(rom, ref) != cell)
                or struct.unpack_from("<IHH", rom, cell) != (GBA_BASE + start, size, tag)):
            raise ValueError(f"天气图块指针、长度或标签不符：{name}")
        note = f"指针记录 0x{cell:08X}，图块起点 0x{start:08X}，长度 {size} B。"
        yield _span(cell, cell + 8, f"天气图块指针 · {name}", source, note)
        yield _span(start, start + size, f"天气图块 · {name}", source, note,
                    codec="4bpp", width=width, height=height, decodedBytes=size)
        start += size


def field_frame_spans(rom):
    yield from _doors(rom)
    yield from _effects(rom)
    yield from _weather(rom)
