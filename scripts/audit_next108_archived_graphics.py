"""Compare unassigned graphics with pointer-backed images, without assigning live owners."""

from collections import defaultdict
import re
from struct import unpack_from

from audit_next108_map_storage import paired_icon_frames
from audit_next108_rom_map import bounds, gaps, pointer, span, union
from gba_tool.repacked_sprites15e78_recovery import _full
from gba_tool.resources import ResourceError, _decode_lz77


HEADER = re.compile(rb"\x10(?:\x00[\x08\x10]|\x20\x00)\x00")
KINDS = {"front_sprite": "正面精灵图", "back_sprite": "背面精灵图",
         "normal_palette": "普通调色板", "shiny_palette": "异色调色板"}


def unpack_image(rom, start, end):
    """Validate all distances and source reads before examining the complete last token."""
    size = int.from_bytes(rom[start + 1:start + 4], "little")
    if size not in (32, 2048, 4096):
        return None
    data = rom[start:min(end, start + 4 + size * 2)]
    try:
        pixels, length = _decode_lz77(data, size, allow_overrun=True)
    except ResourceError:
        return None
    declared, full, consumed = _full(data[:length])
    if declared != size or pixels != full[:size] or consumed != length:
        raise ValueError(f"图像压缩流边界不一致：0x{start:08X}")
    return pixels, length, len(full) - size


def active_images(rom, images):
    copies = defaultdict(list)
    for image in images:
        if image.get("codec") != "LZ10" or image.get("decodedBytes") not in (32, 2048, 4096):
            continue
        for owner in image.get("owners", ()):
            if owner["table"] != "species" or owner["kind"] not in KINDS:
                continue
            at = image["start"]
            value, = unpack_from("<I", rom, owner["pointerOffset"])
            if not 0x08000000 <= value < 0x0E000000 or value % len(rom) != at:
                raise ValueError("用于像素比对的现用图像指针不符")
            pixels, _ = _decode_lz77(rom[at:image["end"]], image["decodedBytes"], allow_overrun=True)
            if len(pixels) != image["decodedBytes"]:
                raise ValueError("用于像素比对的解码长度不符")
            copies[pixels].append((at, owner))
    return copies


def image_candidates(rom, intervals):
    for start, end in intervals:
        cursor = start
        for match in HEADER.finditer(rom, start, end):
            at = match.start()
            if at % 4 or at < cursor:
                continue
            result = unpack_image(rom, at, end)
            if result is None:
                continue
            pixels, length, extra = result
            if len(pixels) == 32:
                colors = unpack_from("<16H", pixels)
                if max(colors) >= 0x8000 or len(set(colors)) < 4:
                    continue
            elif length >= len(pixels) or len(set(pixels)) < 16:
                continue
            cursor = at + length
            yield at, cursor, pixels, extra


def icon_bank_spans(rom, intervals, images, names):
    """Check complete 4bpp icon pairs, including relocated copies outside the bank."""
    # In each byte, zero nibbles stand for transparent pixels.
    mask = bytes((0x10 if v & 0xF0 else 0) | int(bool(v & 15)) for v in range(256))
    tiles, outlines, anchors = {}, defaultdict(dict), set()
    for image in images:
        at = image["start"]
        if (image.get("codec") != "4bpp" or image.get("frameCount") != 2
                or image["end"] - at != 1024):
            continue
        for owner in image.get("owners", ()):
            if owner["table"] != "species" or owner["kind"] != "icon":
                continue
            if pointer(rom, owner["pointerOffset"], 1024, 4) != at:
                raise ValueError("图标比对使用的原生指针不符")
            anchors.add(at)
            data = rom[at:at + 1024]
            tiles.setdefault(data, (at, owner))
            shape = data.translate(mask)
            if any(shape[128:384]) and any(shape[512:]):
                outlines[shape[128:384]].setdefault(shape, (at, owner))

    anchored = {0x113E800, 0x1141000, 0x117EC00} <= anchors
    for left, right in intervals:
        if right - left < 1024:
            continue
        shapes = rom[left:right].translate(mask)
        cursor = left
        for start in range((left + 3) & ~3, right - 1023, 4):
            if start < cursor:
                continue
            offset = start - left
            # Index by the center of frame one, then compare all 2,048 pixels.
            index = outlines.get(shapes[offset + 128:offset + 384])
            match = index and index.get(shapes[offset:offset + 1024])
            in_bank = anchored and start % 1024 == 0 and 0x1100000 <= start < 0x1184400
            if not match and not in_bank:
                continue
            data = rom[start:start + 1024]
            info = dict(family="images", codec="4bpp", decodedBytes=1024, width=32, height=64,
                        frameWidth=32, frameHeight=32, frameCount=2, audit="图像比对")
            if data in tiles or match:
                active, owner = tiles.get(data, match)
                name = names[str(owner['id'])]
                source = f"现用图标指针 0x{owner['pointerOffset']:08X} 与两帧图块比对"
                if data in tiles:
                    label = f"双帧小图标副本 · {name}"
                    note = f"与 0x{active:08X} 的两帧图块逐字节相同。"
                else:
                    label = f"双帧小图标 · 与{name}轮廓相同"
                    note = f"与 0x{active:08X} 的两帧逐像素比较，透明区域完全相同，颜色索引有差异。"
                note += "未确认此图标当前的引用或归属。"
            elif paired_icon_frames(data):
                label = "双帧小图标结构"
                source = "现用图标库 0x01100000 的 1,024 B 槽距与两帧轮廓核验"
                note = "两幅 32 × 32 像素图的轮廓及颜色分布相符。未确认归属或现用引用。"
                info["confidence"] = "layout"
            else:
                continue
            cursor = start + 1024
            yield dict(span(start, cursor, "assets", label, source, note), **info)


def sprite_prefixes(rom, intervals, images, names, neighbors):
    """Do not count a shared final byte twice or treat the prefix as a whole image."""
    prefixes = {}
    for image in images:
        if image.get("codec") != "LZ10" or image.get("decodedBytes") not in (2048, 4096):
            continue
        for owner in image.get("owners", ()):
            if owner["table"] == "species" and owner["kind"] in ("front_sprite", "back_sprite"):
                prefixes.setdefault(rom[image["start"]:image["end"] - 1], (image, owner))
    for left, stop in intervals:
        if stop not in neighbors:
            continue
        for match in HEADER.finditer(rom, left, stop):
            start = match.start()
            if start % 4 or rom[start:stop] not in prefixes:
                continue
            image, owner = prefixes[rom[start:stop]]
            reference = image["start"]
            size = image["decodedBytes"]
            try:
                current, used = _decode_lz77(rom[reference:image["end"]], size)
                previous, read = _decode_lz77(rom[start:stop + 1], size)
            except ResourceError:
                continue
            if used != stop + 1 - start or read != used or previous[:-1] != current[:-1]:
                continue
            label = f"{KINDS[owner['kind']]}压缩前段 · {names[str(owner['id'])]}"
            source = f"物种图像指针 0x{owner['pointerOffset']:08X} 与相邻图像边界"
            note = (f"与 0x{reference:08X} 前 {stop - start:,} B 相同。完整流的最后一字节计入"
                    f" 0x{stop:08X} 的{neighbors[stop]}。本段不能独立解压，未确认现用引用。")
            yield dict(span(start, stop, "assets", label, source, note), audit="图像比对", family="images")
            break


def archived_graphic_spans(rom, reserved, images, names, neighbors):
    copies = active_images(rom, images)
    intervals = list(gaps(reserved, len(rom)))
    fragments = list(icon_bank_spans(rom, intervals, images, names))
    fragments.extend(sprite_prefixes(rom, intervals, images, names, neighbors))
    yield from fragments
    intervals = gaps(union(reserved + list(bounds(fragments))), len(rom))
    candidates = list(image_candidates(rom, intervals))

    def adjacent(a, b):
        return 0 <= b - a <= 8 and not any(rom[a:b])

    for index, (start, end, pixels, extra) in enumerate(candidates):
        size = len(pixels)
        # A 32-byte header and a few literal bytes alone do not establish a palette.
        paired = (index > 0 and adjacent(candidates[index - 1][1], start)
                  or index + 1 < len(candidates) and adjacent(end, candidates[index + 1][0]))
        if size == 32 and not paired:
            continue
        matches = copies.get(pixels)
        info = dict(audit="图像比对", codec="LZ10", decodedBytes=size)
        note = f"压缩流消耗 {end - start:,} B，声明输出 {size:,} B。"
        if extra:
            note += f"末标记完整展开多出 {extra} B，按声明长度截取并复核。"
        if matches:
            active, owner = matches[0]
            kind = KINDS[owner["kind"]]
            name = names[str(owner["id"])]
            source = f"现用{kind}指针 0x{owner['pointerOffset']:08X} 与解码结果逐字节比对"
            label = f"{kind}数据副本 · {name}"
            note += f"声明范围内与 0x{active:08X} 的{kind}完全相同。"
            if len(matches) > 1:
                note += f"有 {len(matches)} 项匹配，仅列首项。"
            note += "未确认此副本仍被引用。"
            info["family"] = "images"
        else:
            if size != 32 and not extra:
                continue  # The regular strict scanner handles these.
            if size != 32 and not paired and (any(pixels[:8]) or any(pixels[-8:])):
                continue
            label = "LZ10 压缩流 · RGB555 色盘结构" if size == 32 else "LZ10 压缩流 · 末标记超长"
            source = "标准版对齐扫描，两种末标记处理方式复核输入边界"
            note += ("与邻近压缩流相接，16 个色值均为 15 位。" if size == 32 else
                     "仅确认压缩流结构，未通过严格的末标记长度检查。")
            note += "未确认资源用途及归属。"
            info["confidence"] = "layout"
        yield dict(span(start, end, "assets" if matches else "data", label, source, note), **info)
