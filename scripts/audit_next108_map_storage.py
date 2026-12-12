"""Verify the shared tileset streams and directly referenced map layouts."""

from collections import defaultdict
import struct

from audit_next108_map_names import MAP_LAYOUTS, MAP_SOURCE, map_catalog, pointer, row_streams, verify_standard
from audit_next108_rom_map import MAX_MAP_AXIS, span
from gba_tool.resources import decode_4bpp_tiles, lz77_stream_size
from gba_tool.shared_tileset_windows import CALLS, START, WINDOW_BYTES, _bl, _data, _entry


LEGACY_LAYOUTS = 0xACF3F8
SHARED_SOURCE = "src/gba_tool/shared_tileset_windows.py · 地图布局、图集和 DMA 加载器读回"


def map_labels(maps, keys):
    return [{"group": group, "id": index, "name": maps[group, index][3]} for group, index in sorted(keys)]


def shared_tileset_spans(rom, maps):
    manifest = _data()
    directory, code = manifest["directory"], manifest["code"]
    banks, chunks = manifest["banks"], manifest["chunks"]
    loader = _entry(directory)
    if (rom[code:code + len(loader)] != loader
            or any(rom[at:at + 4] != _bl(at, code) for at in CALLS)
            or len(banks) != 6 or len(chunks) != 11):
        raise ValueError("共用图集读取器与分块清单不一致")

    owners = defaultdict(set)
    for index, bank in enumerate(banks):
        desc = bank["descriptor"]
        covered = chunks[index:index + 6]
        if (rom[desc:desc + 2] != b"\x01\x01"
                or pointer(rom, desc + 4, 24, 4) != directory + index * 4
                or covered[-1]["end"] - covered[0]["start"] != WINDOW_BYTES):
            raise ValueError("共用图集窗口指针或大小不一致")
        for group, identifier, header, layout, *_ in bank["maps"]:
            key = group, identifier
            if (key not in maps or maps[key][1] != header
                    or pointer(rom, header, 24, 4) != layout
                    or pointer(rom, layout + 20, 24, 4) != desc):
                raise ValueError("共用图集缺少对应地图布局引用")
            for chunk_index in range(index, index + 6):
                owners[chunk_index].add(key)

    all_maps = map_labels(maps, set().union(*owners.values()))
    yield dict(span(directory, directory + len(chunks) * 4, "data", "共用副图集压缩块指针表",
                    SHARED_SOURCE, "六个副图集各读取连续六个块。相邻图集复用重叠块。"),
               family="maps", maps=all_maps)
    yield dict(span(code, code + len(loader), "code", "共用副图集读取程序",
                    SHARED_SOURCE, "地图图块 DMA 载入时依次解压窗口内六个块。"),
               family="maps", maps=all_maps)

    payload = bytes.fromhex(manifest["payload"])
    for index, chunk in enumerate(chunks):
        start, end = chunk["destination"], chunk["destination_end"]
        decoded = chunk["end"] - chunk["start"]
        if (pointer(rom, directory + index * 4, 4, 4) != start
                or rom[start:end] != payload[start - START:end - START]
                or int.from_bytes(rom[start + 1:start + 4], "little") != decoded):
            raise ValueError("共用副图集压缩块长度或内容不一致")
        stream_end = start + lz77_stream_size(rom[start:end], max_output_size=decoded)
        yield dict(span(start, stream_end, "assets", "共用副图集压缩像素块", SHARED_SOURCE),
                   family="maps", codec="LZ10", decodedBytes=decoded, maps=map_labels(maps, owners[index]))

    for row in manifest["saved"]:
        start = row["destination"]
        size = row["end"] - row["start"]
        if size != 13 * 32:
            continue
        if (pointer(rom, row["pointer"], size, 4) != start or
                rom[start:start + size] != payload[start - START:start - START + size]):
            raise ValueError("迁移后的原生地图色盘引用或内容不一致")
        yield dict(span(start, start + size, "assets", "地图图集调色板存储块",
                        SHARED_SOURCE, "迁移后保留的 13 个 RGB555 色盘。"),
                   family="images", codec="RGB555")


def direct_layout_spans(rom, maps):
    layouts = defaultdict(set)
    exceptions = defaultdict(set)
    for key, (_, header, _, _) in maps.items():
        layout = pointer(rom, header, 24, 4)
        identifier = struct.unpack_from("<H", rom, header + 18)[0]
        slot = MAP_LAYOUTS + (identifier - 1) * 4
        if layout is None or identifier == 0 or pointer(rom, slot, 24, 4) == layout:
            continue
        layouts[layout].add(key)
        exceptions[identifier].add(layout)

    for layout, keys in sorted(layouts.items()):
        width, height = struct.unpack_from("<II", rom, layout)
        border = pointer(rom, layout + 8, 8, 2)
        grid = pointer(rom, layout + 12, width * height * 2, 2)
        if (not 0 < width <= MAX_MAP_AXIS or not 0 < height <= MAX_MAP_AXIS or border is None or grid is None
                or any(pointer(rom, layout + field, 24, 4) is None for field in (16, 20))):
            raise ValueError("地图头直连布局未通过结构核验")
        compressed = rom[grid:grid + 4] == b"LZM1"
        end = row_streams(rom, grid, width, height) if compressed else grid + width * height * 2
        if end is None:
            raise ValueError("地图头直连网格的压缩边界不一致")
        note = f"{width} × {height} 格。从所属地图头直接读取布局指针。"
        suffix = "（行压缩）" if compressed else ""
        for start, stop, label in ((layout, layout + 24, "地图布局结构"),
                                   (border, border + 8, "地图边界图块"),
                                   (grid, end, "地图图块与碰撞网格" + suffix)):
            yield dict(span(start, stop, "data", label, MAP_SOURCE, note),
                       family="maps", maps=map_labels(maps, keys))

    first, last = 8, 561
    linked = {pointer(rom, header, 24, 4) for _, header, _, _ in maps.values()}
    for index, identifier in enumerate(range(first, last + 1)):
        target = pointer(rom, LEGACY_LAYOUTS + index * 4, 24, 4)
        current = pointer(rom, MAP_LAYOUTS + (identifier - 1) * 4, 24, 4)
        if target is None or target != current and target not in exceptions.get(identifier, ()):
            raise ValueError("旧地图布局指针表的对应槽位不符")
        if target == current and target not in linked:
            yield from unlinked_layout(rom, identifier, target)
    yield dict(span(LEGACY_LAYOUTS, LEGACY_LAYOUTS + (last - first + 1) * 4, "data",
                    "旧地图布局指针目录", MAP_SOURCE,
                    "连续 554 个槽位对应布局 8–561。552 个槽位与当前目录相同，另两个由原地图头引用核对。"),
               family="maps")


def unlinked_layout(rom, identifier, layout):
    """Only accept a complete in-place block shared by the two layout directories."""
    # Entries 469–471 lie in a repurposed graphics area and have stale pointers.
    if 469 <= identifier <= 471:
        return
    width, height = struct.unpack_from("<II", rom, layout)
    if not (0 < width <= MAX_MAP_AXIS and 0 < height <= MAX_MAP_AXIS):
        return
    length = 2 * width * height
    grid = pointer(rom, layout + 12, length, 2)
    border = pointer(rom, layout + 8, 8, 2)
    if (grid is None or border != grid - 8 or (grid + length + 3) & ~3 != layout
            or rom[grid:grid + 4] == b"LZM1"):
        return
    for field, secondary in ((16, 0), (20, 1)):
        tileset = pointer(rom, layout + field, 24, 4)
        if tileset is None or rom[tileset:tileset + 2] != bytes((1, secondary)):
            return
    slot = MAP_LAYOUTS + 4 * (identifier - 1)
    source = f"新旧地图布局目录 0x{slot:08X} 和 0x{LEGACY_LAYOUTS + 4 * (identifier - 8):08X}"
    note = f"布局 {identifier}，{width} × {height} 格。已核对边界、网格、主副图集，未发现直接关联的地图头。"
    for start, end, label in ((slot, slot + 4, "地图布局目录项"), (layout, layout + 24, "地图布局结构"),
                              (border, grid, "地图边界图块"), (grid, grid + length, "地图图块与碰撞网格")):
        yield dict(span(start, end, "data", label, source, note), family="maps")


def paired_icon_frames(data):
    pixels = decode_4bpp_tiles(data, 32, 64)

    def foreground(frame):
        return {(x, y): color for y, row in enumerate(frame) for x, color in enumerate(row) if color}

    first, second = foreground(pixels[:32]), foreground(pixels[32:])
    if not all(64 <= len(frame) <= 512 for frame in (first, second)):
        return False
    for dx in range(-1, 2):
        for dy in range(-3, 4):
            shifted = {(x + dx, y + dy): color for (x, y), color in first.items()}
            shared = shifted.keys() & second.keys()
            area = len(shifted) + len(second) - len(shared)
            if (100 * len(shared) >= 65 * area
                    and 100 * sum(shifted[p] == second[p] for p in shared) >= 40 * area):
                return True
    return False


def legacy_icon_spans(rom, images, names):
    delta = 0x680E00
    anchors = set()
    for image in images:
        active = image["start"]
        start = active - delta
        if (image.get("codec") != "4bpp" or image.get("frameCount") != 2
                or image["end"] - active != 1024 or not 0xA7F200 <= start <= 0xACCAE4 - 1024
                or (start - 0xA7F200) % 1024):
            continue
        owners = [owner for owner in image.get("owners", ()) if owner["kind"] == "icon"
                  and owner["table"] == "species" and str(owner["id"]) in names]
        if not owners or rom[start:start + 1024] != rom[active:active + 1024]:
            continue
        for owner in owners:
            value, = struct.unpack_from("<I", rom, owner["pointerOffset"])
            if value != owner["pointerValue"] or (value - 0x08000000) % len(rom) != active:
                raise ValueError("旧版小图标比对使用的原生指针不符")
        anchors.add(start)
        name = names[str(owners[0]["id"])]
        source = "next108 标准版与现用小图标原生指针逐字节比对"
        note = f"旧版小图标的两个 32 × 32 像素帧与现用数据 0x{active:08X} 完全相同。"
        yield dict(span(start, start + 1024, "assets", f"旧版宝可梦小图标 · {name}", source, note),
                   family="images", codec="4bpp", decodedBytes=1024,
                   width=32, height=64, frameWidth=32, frameHeight=32, frameCount=2)

    # Only reconstruct the bank flanked by verified map records and the end of
    # the Gen V sequence. Identical, pointer-backed copies anchor its stride.
    if len(anchors) < 40 or not {0xA8B600, 0xAA1A00, 0xAB8E00} <= anchors:
        return
    for dex in range(387, 650):
        start = 0xA7F200 + (dex - 387) * 1024
        if start in anchors:
            continue
        # Some slots have been overwritten. Check the two silhouettes independently
        # of the palette and reject fragments even inside the regular sequence.
        if not paired_icon_frames(rom[start:start + 1024]):
            continue
        identifier = dex + 53
        if struct.unpack_from("<H", rom, 0x1FB7B00 + 2 * (identifier - 1))[0] != dex:
            raise ValueError("旧图标槽位与全国编号不符")
        note = (f"图标库内有 {len(anchors)} 个与现用图标相同的定位点。按每槽 1,024 B 推测对应全国编号 "
                f"{dex}（{names[str(identifier)]}）。两帧轮廓相符，未确认归属或现用引用。")
        yield dict(span(start, start + 1024, "assets", f"旧版双帧小图标 · 推定槽位 {dex}",
                        "旧图标库 0x00A7F200 · 现用图标比对与双帧轮廓核验", note),
                   family="images", codec="4bpp", decodedBytes=1024, width=32, height=64,
                   frameWidth=32, frameHeight=32, frameCount=2, confidence="layout")


def map_storage_spans(rom, images=(), names=None):
    verify_standard(rom)
    maps, _ = map_catalog(rom)
    yield from shared_tileset_spans(rom, maps)
    yield from direct_layout_spans(rom, maps)
    yield from legacy_icon_spans(rom, images, names or {})
