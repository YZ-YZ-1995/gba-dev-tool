"""Trace native map names and the records used by each map in next108 Standard."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import struct

from audit_next108_rom_map import MAP_LAYOUTS, MAP_SOURCE, MAX_MAP_AXIS, pointer, row_streams
from gba_tool import wild_encounters
from gba_tool.adapters import _charmap
from gba_tool.native_champions_mega_pickup import GROUP_LENGTHS, MAP_GROUPS, UNUSED_ARRAYS
from gba_tool.resources import ResourceError, lz77_decompress, lz77_stream_size
from gba_tool.rom import GBA_BASE


STANDARD_SHA = "eb08d184c73b67a568feebb811a436e7add79ca42610e4dd44e3e41be222523e"
REGION_NAMES, REGION_COUNT = 0x5A147C, 213
REGION_SOURCE = "原生地图区域索引 0x00123CA4；名称读取 0x00124584；区域表 0x005A147C"
ATLAS_SOURCE = "原生世界地图资源载入 0x00122DF4–0x00122EC8；pret/pokeemerald src/region_map.c"
FIELD_SOURCE = f"{MAP_SOURCE}；pret/pokeemerald include/global.fieldmap.h"
SCRIPT_SOURCE = f"{MAP_SOURCE}；pret/pokeemerald src/script.c"
ENCOUNTER_SOURCE = "原生遇敌目录 0x00E17D50；src/gba_tool/wild_encounters.py"
TILESET_SOURCE = "当前地图布局主／副图集指针；pret/pokeemerald include/global.fieldmap.h、src/fieldmap.c"
EVENTS = ((24, "地图人物与物件"), (8, "地图传送点"), (16, "坐标触发事件"), (12, "地图背景事件"))
MAP_TYPES = ("未指定", "城镇", "城市", "野外道路／航道", "洞窟／地下", "水下", "航道", "未指定", "室内", "秘密基地")
DIRECTIONS = {1: "南", 2: "北", 3: "西", 4: "东", 5: "潜水", 6: "浮出水面"}
SCRIPT_TYPES = {1: "加载布局后", 2: "逐帧条件", 3: "地图过渡", 4: "传送入图条件",
                5: "进入或恢复地图", 6: "潜水传送", 7: "返回地图"}
ATLAS_STREAMS = (
    (0x122E14, 0x59F77C, 14912, "世界地图背景图块", "丰缘世界地图的 233 个 8×8 图块，8 位索引色"),
    (0x122E60, 0x5A04E0, 4096, "世界地图背景排列", "背景图块排列，解压后为 64 × 64 个索引单元"),
    (0x122EA8, 0x59F60C, 256, "世界地图小光标图像", "普通视图光标，4 位索引色"),
    (0x122EC4, 0x59F650, 1536, "世界地图大光标图像", "放大视图光标，4 位索引色"),
)


def game_string(rom, start):
    """Follow the game's longest-glyph decode rules and locate the terminator."""
    mapping = _charmap()[0]
    limit = min(start + 128, len(rom))
    at, chars = start, []
    while at < limit and rom[at] != 255:
        for width in (5, 2, 1):
            glyph = rom[at:at + width]
            if len(glyph) == width and glyph in mapping:
                chars.append(mapping[glyph])
                at += width
                break
        else:
            return None
    if at < limit:
        return "".join(chars).strip(), at + 1
    return None


def map_catalog(rom):
    # The original code reads MapHeader+0x14, indexes stride 8 and reads +4 as a name
    # pointer. The last accepted ID is 0xD4 (compare immediate at 0x124584).
    if (pointer(rom, 0x123D54, REGION_COUNT * 8, 4) != REGION_NAMES
            or pointer(rom, 0x12459C, REGION_COUNT * 8, 4) != REGION_NAMES
            or rom[0x124584:0x124586] != bytes.fromhex("d429")):
        raise ValueError("原生地图区域表读取锚点不符")
    regions = {}
    for section in range(REGION_COUNT):
        at = REGION_NAMES + section * 8
        name_ptr = pointer(rom, at + 4, 1)
        text = game_string(rom, name_ptr) if name_ptr is not None else None
        regions[section] = at, name_ptr, text

    maps = {}
    for group, count in enumerate(GROUP_LENGTHS):
        table = pointer(rom, MAP_GROUPS + 4 * group, count * 4, 4)
        if table is None:
            raise ValueError(f"地图组 {group} 的目录地址无效")
        for number in range(count):
            slot = table + number * 4
            header = pointer(rom, slot, 28, 4)
            if header is None or rom[header + 20] not in regions:
                raise ValueError(f"地图 {group}/{number} 的地图头或区域编号无效")
            section = rom[header + 20]
            region = regions[section][2]
            if region is None:
                raise ValueError(f"地图 {group}/{number} 的区域名称无法由游戏字表解码")
            name = region[0] or f"区域 {section}（地图名为空）"
            maps[group, number] = (slot, header, section, name)

    anchors = {(0, 9): "未白镇", (0, 15): "暮水镇", (0, 18): "103号公路",
               (0, 25): "110号公路", (0, 33): "118号公路", (0, 37): "122号航道"}
    if any(maps[key][3] != name for key, name in anchors.items()):
        raise ValueError("核验用城镇或公路名称与地图区域表不符")
    return maps, regions


def atlas_ranges(rom):
    for literal, offset, output_size, label, note in ATLAS_STREAMS:
        if (pointer(rom, literal, 4, 4) != offset or rom[offset] != 0x10
                or int.from_bytes(rom[offset + 1:offset + 4], "little") != output_size):
            raise ValueError(f"世界地图资源指针或解压尺寸不符：{label}")
        size = lz77_stream_size(rom[offset:offset + 0x10000], max_output_size=output_size)
        yield offset, offset + size, "assets", label, note, ATLAS_SOURCE

    palette = pointer(rom, 0x122E90, 64, 4)
    if palette != 0x59F73C or rom[0x122E84:0x122E8A] != bytes.fromhex("024870216022"):
        raise ValueError("世界地图背景调色板加载指令不符")
    yield (palette, 0x59F77C, "assets", "世界地图背景调色板",
           "背景使用的 RGB555 调色板数据。原生拷贝长度 96 B，末 32 B 落在紧邻的图块压缩流中。", ATLAS_SOURCE)

    for literal, expected, length, label in (
            (0x5A1C00, 0x59F5EC, 32, "世界地图光标调色板"),
            (0x1242E0, 0x5A084C, 128, "世界地图男主角定位图像"),
            (0x1242E4, 0x5A082C, 32, "世界地图男主角定位调色板"),
            (0x124370, 0x5A08EC, 128, "世界地图女主角定位图像"),
            (0x124374, 0x5A08CC, 32, "世界地图女主角定位调色板")):
        if pointer(rom, literal, length, 4) != expected:
            raise ValueError(f"世界地图玩家定位资源指针不符：{label}")
        yield (expected, expected + length, "assets", label, "世界地图光标或玩家定位精灵资源",
               f"原生精灵资源指针 0x{literal:08X}；pret/pokeemerald src/region_map.c")

    grid = pointer(rom, 0x1238A8, 28 * 15, 4)
    if grid != 0x5A096C or max(rom[grid:grid + 28 * 15]) != REGION_COUNT:
        raise ValueError("世界地图区域格网不符")
    yield (grid, grid + 28 * 15, "data", "世界地图区域索引网格",
           "28 × 15 格，光标选中的格子返回区域 ID；213 表示无区域",
           "原生世界地图光标读取 0x0012386C；区域索引字面量 0x001238A8")


def verify_standard(rom):
    if len(rom) != 0x2000000 or sha256(rom).hexdigest() != STANDARD_SHA:
        raise ValueError("ROM 指纹与 next108 标准版不一致")


def grid_words(rom, layout):
    width, height = struct.unpack_from("<II", rom, layout)
    if not 0 < width <= MAX_MAP_AXIS or not 0 < height <= MAX_MAP_AXIS:
        return None
    grid = pointer(rom, layout + 12, width * height * 2, 2)
    if grid is None:
        return None
    if rom[grid:grid + 4] == b"LZM1":
        end = row_streams(rom, grid, width, height)
        if end is None:
            return None
        cells = b"".join(lz77_decompress(rom[struct.unpack_from("<I", rom, cell)[0] - GBA_BASE:end],
                                         max_output_size=width * 2)
                         for cell in range(grid + 12, grid + 12 + height * 4, 4))
    else:
        cells = rom[grid:grid + width * height * 2]
    border = pointer(rom, layout + 8, 8, 2)
    if border is not None:
        cells += rom[border:border + 8]
    return {word & 0x03FF for (word,) in struct.iter_unpack("<H", cells) if word != 0x03FF}


def tileset_evidence(rom):
    verify_standard(rom)
    maps, _ = map_catalog(rom)
    used = defaultdict(set)
    owners = defaultdict(list)
    layouts = {}
    for (group, number), (_, header, _, name) in maps.items():
        layout = pointer(rom, header, 24, 4)
        identifier = struct.unpack_from("<H", rom, header + 18)[0]
        if layout is None or not identifier or pointer(rom, MAP_LAYOUTS + (identifier - 1) * 4, 24, 4) != layout:
            continue
        if layout not in layouts:
            layouts[layout] = grid_words(rom, layout)
        words = layouts[layout]
        for field, base in ((16, 0), (20, 512)):
            tileset = pointer(rom, layout + field, 24, 4)
            if tileset is None or rom[tileset:tileset + 2] != bytes((1, int(base != 0))):
                continue
            owners[tileset].append({"group": group, "id": number, "name": name})
            if words:
                used[tileset].update(index - base for index in words if base <= index < base + 512)

    ranges = {}

    def add(start, end, kind, label, note, tileset):
        identity = start, end, kind, label
        if identity not in ranges:
            ranges[identity] = {"start": start, "end": end, "kind": kind, "label": label, "note": note,
                                "source": TILESET_SOURCE, "family": "maps", "maps": []}
        ranges[identity]["maps"].extend(owners[tileset])

    for tileset in sorted(owners):
        secondary = rom[tileset + 1]
        role = "副图集" if secondary else "主图集"
        palette = pointer(rom, tileset + 8, 13 * 32 if secondary else 6 * 32, 2)
        if palette is not None:
            first, last = (6, 13) if secondary else (0, 6)
            start, end = palette + first * 32, palette + last * 32
            if all(value <= 0x7FFF for (value,) in struct.iter_unpack("<H", rom[start:end])):
                add(start, end, "assets", "地图图集调色板", f"{role} RGB555 色盘 {first}–{last - 1}", tileset)

        metatiles = pointer(rom, tileset + 12, 16, 2)
        attributes = pointer(rom, tileset + 16, 2, 2)
        if metatiles is None or attributes is None:
            continue
        count, remainder = divmod(attributes - metatiles, 16)
        end = attributes + count * 2
        if remainder or not 0 < count <= 512 or end > len(rom) or max(used[tileset], default=0) >= count:
            continue
        # The adjacent arrays must have matching row counts and decode as native
        # behaviors/layers. Unknown extension attributes are left unclassified.
        if any(word & 0x0F00 or word >> 12 > 2 for (word,) in struct.iter_unpack("<H", rom[attributes:end])):
            continue
        add(metatiles, attributes, "assets", "地图复合图块定义",
            f"{role} {count} 条，每条由 8 个小图块索引与翻转／配色标志组成", tileset)
        add(attributes, end, "data", "地图复合图块属性",
            f"{role} {count} 条，每条为地形行为与绘制层", tileset)

    for row in ranges.values():
        distinct = {(entry["group"], entry["id"]): entry for entry in row["maps"]}
        row["maps"] = [distinct[key] for key in sorted(distinct)]
    return {"sha256": STANDARD_SHA, "ranges": [ranges[key] for key in sorted(ranges)]}


def evidence(rom):
    verify_standard(rom)
    maps, regions = map_catalog(rom)
    rows = {}
    owners = defaultdict(set)

    def add(start, end, kind, label, key, note="", source=FIELD_SOURCE):
        identity = (start, end, kind, label)
        if identity not in rows:
            row = {"start": start, "end": end, "kind": kind, "label": label,
                   "source": source, "family": "maps"}
            if note:
                row["note"] = note
            rows[identity] = row
        if key is not None:
            owners[identity].add(key)

    def alias(key):
        return {"group": key[0], "id": key[1], "name": maps[key][3]}

    def destination(group, number):
        key = (group, number)
        return f"{maps[key][3]} {group}/{number}" if key in maps else f"地图 {group}/{number}"

    def add_events(header, key):
        events = pointer(rom, header + 4, 20, 4)
        if events is None:
            return
        lists = []
        for slot, (width, label) in enumerate(EVENTS):
            count = rom[events + slot]
            records = pointer(rom, events + 4 + slot * 4, count * width, 2)
            if not count or records is None or (*key, slot) in UNUSED_ARRAYS:
                continue
            add(records, records + count * width, "data", label, key, f"共 {count} 条，单条 {width} B")
            lists.append(f"{label} {count} 条")
            if slot == 1:
                for at in range(records, records + count * width, width):
                    x, y, elevation, warp, target, group = struct.unpack_from("<hhBBBB", rom, at)
                    if (group, target) in maps:
                        end = f"{destination(group, target)}，落点 {warp}"
                    elif (group, target) == (127, 127):
                        end = f"动态传送，目的地由运行时保存（原始落点 {warp}）"
                    elif (group, target, warp) == (255, 255, 255):
                        end = "未定义目的地（255/255/255）"
                    else:
                        end = f"目标原始值 {group}/{target}/{warp}"
                    add(at, at + width, "data", "传送点记录", key,
                        f"坐标 ({x}, {y})，高度 {elevation} → {end}")
        add(events, events + 20, "data", "地图事件目录", key,
            "；".join(lists) or "人物、传送点、坐标触发、背景事件目录均无已核验记录")

    def add_scripts(header, key):
        scripts = pointer(rom, header + 8, 1)
        if scripts is None:
            return
        entries = []
        for at in range(scripts, min(scripts + 36, len(rom)), 5):
            tag = rom[at]
            if tag == 0:
                break
            target = pointer(rom, at + 1, 1)
            if tag not in SCRIPT_TYPES or target is None:
                return
            entries.append((tag, target))
        else:
            return
        add(scripts, at + 1, "data", "地图脚本入口表", key,
            "；".join(f"{SCRIPT_TYPES[tag]} 0x{target:08X}" for tag, target in entries) or "空脚本入口表",
            SCRIPT_SOURCE)
        for tag, start in entries:
            if tag not in (2, 4):
                continue
            pairs = []
            for cell in range(start, min(start + 8 * 128 + 2, len(rom) - 1), 8):
                left = struct.unpack_from("<H", rom, cell)[0]
                if left == 0:
                    if pairs:
                        add(start, cell + 2, "data", f"{SCRIPT_TYPES[tag]}脚本表", key,
                            f"{len(pairs)} 条变量条件，满足时跳到对应脚本地址", SCRIPT_SOURCE)
                    break
                if not 0x4000 <= left <= 0x80FF or pointer(rom, cell + 4, 1) is None:
                    break
                pairs.append(left)

    def add_connections(header, key):
        directory = pointer(rom, header + 12, 8, 4)
        if directory is None:
            return
        count = struct.unpack_from("<I", rom, directory)[0]
        records = pointer(rom, directory + 4, count * 12, 4)
        if count > 32 or (count and records is None):
            return
        add(directory, directory + 8, "data", "地图连接目录", key, f"{count} 条地图边界或潜水连接")
        if count == 0:
            return
        links = []
        for at in range(records, records + count * 12, 12):
            direction, offset, group, number = struct.unpack_from("<B3xiBB", rom, at)
            label = DIRECTIONS.get(direction, f"方向 {direction}")
            links.append(f"{label} → {destination(group, number)}（偏移 {offset:+d} 格）")
            add(at, at + 12, "data", "地图连接记录", key, links[-1])
        add(records, records + count * 12, "data", "相邻地图连接记录", key, "；".join(links))

    def add_layout(header, key):
        layout = pointer(rom, header, 24, 4)
        identifier = struct.unpack_from("<H", rom, header + 18)[0]
        slot = MAP_LAYOUTS + (identifier - 1) * 4
        if layout is None or identifier == 0 or pointer(rom, slot, 24, 4) != layout:
            return
        add(slot, slot + 4, "data", "地图布局指针表", key, f"布局 {identifier} → 0x{layout:08X}")
        width, height = struct.unpack_from("<II", rom, layout)
        if not 0 < width <= MAX_MAP_AXIS or not 0 < height <= MAX_MAP_AXIS:
            return
        dimensions = f"{width} × {height} 格"
        add(layout, layout + 24, "data", "地图布局结构", key, dimensions)
        border = pointer(rom, layout + 8, 8, 2)
        if border is not None:
            add(border, border + 8, "data", "地图边界图块", key, "2 × 2 格边界填补图块")
        grid = pointer(rom, layout + 12, width * height * 2, 2)
        if grid is not None:
            compressed = rom[grid:grid + 4] == b"LZM1"
            end = row_streams(rom, grid, width, height) if compressed else grid + width * height * 2
            if end:
                label = "地图图块与碰撞网格（行压缩）" if compressed else "地图图块与碰撞网格"
                add(grid, end, "data", label, key, f"{dimensions}，每格保存图块索引、碰撞与高度")
        for field in (layout + 16, layout + 20):
            tileset = pointer(rom, field, 24, 4)
            if tileset is None or rom[tileset] not in (0, 1) or rom[tileset + 1] not in (0, 1):
                continue
            image = pointer(rom, tileset + 4, 4, 4)
            if image is None:
                continue
            role = "副图集" if rom[tileset + 1] else "主图集"
            add(tileset, tileset + 24, "data", "地图图集结构", key, f"{role}，引用图像、调色板与复合图块")
            if rom[tileset]:
                try:
                    size = lz77_stream_size(rom[image:image + 0x10000], max_output_size=0x10000)
                except ResourceError:
                    continue
                add(image, image + size, "assets", "地图图集压缩图像", key, f"{role}的 LZ77 图块像素")

    add(REGION_NAMES, REGION_NAMES + REGION_COUNT * 8, "data", "地图区域名称与坐标目录", None,
        "共 213 条，每条 8 B，保存世界地图坐标、尺寸与区域名称指针", REGION_SOURCE)
    for start, end, kind, label, note, source in atlas_ranges(rom):
        add(start, end, kind, label, None, note, source)
    for key, (slot, header, section, name) in maps.items():
        entry, name_ptr, (_, name_end) = regions[section]
        x, y, width, height = rom[entry:entry + 4]
        add(entry, entry + 8, "data", "地图区域目录记录", key,
            f"区域 {section}，世界地图 ({x}, {y})，范围 {width} × {height}", REGION_SOURCE)
        add(name_ptr, name_end, "data", "地图区域名称文本", key, name, REGION_SOURCE)
        add(slot, slot + 4, "data", "组内地图指针", key, f"地图头 0x{header:08X}")
        map_type = rom[header + 23]
        category = MAP_TYPES[map_type] if map_type < len(MAP_TYPES) else f"类型 {map_type}"
        music, layout_id = struct.unpack_from("<HH", rom, header + 16)
        add(header, header + 28, "data", "地图头", key,
            f"{category}，区域 {section}，布局 {layout_id}，BGM 编号 {music}")
        add_events(header, key)
        add_scripts(header, key)
        add_connections(header, key)
        add_layout(header, key)

    root = wild_encounters.HEADERS
    stride = wild_encounters.HEADER_STRIDE
    limit = root + wild_encounters.HEADER_COUNT * stride
    if rom[limit:limit + 4] != b"\xff\xff\0\0":
        raise ValueError("野外遇敌目录终止记录不符")
    for at in range(root, limit, stride):
        key = tuple(rom[at:at + 2])
        if key not in maps:
            continue
        add(at, at + stride, "data", "野外遇敌地图记录", key,
            "地图编号及草丛与地面、水面、碎岩、钓鱼四个遇敌入口", ENCOUNTER_SOURCE)
        labels = ("草丛与地面", "水面", "碎岩", "钓鱼")
        for i, ((_, slots), label) in enumerate(zip(wild_encounters.KINDS, labels)):
            info = pointer(rom, at + 4 + i * 4, 8, 4)
            if info is None or rom[info] == 0:
                continue
            records = pointer(rom, info + 4, slots * 4, 4)
            if records is None or not all(1 <= low <= high <= 100 and 0 < species <= 1319
                    for low, high, species in struct.iter_unpack("<BBH", rom[records:records + slots * 4])):
                continue
            add(info, info + 8, "data", f"{label}遇敌率与指针", key,
                f"遭遇率原始值 {rom[info]}，槽位表 0x{records:08X}", ENCOUNTER_SOURCE)
            add(records, records + slots * 4, "data", f"{label}遇敌槽位", key,
                f"共 {slots} 个槽位，每条含最低等级、最高等级和宝可梦编号", ENCOUNTER_SOURCE)

    for identity, row in rows.items():
        if identity in owners:
            row["maps"] = [alias(key) for key in sorted(owners[identity])]
    return {"sha256": STANDARD_SHA, "ranges": [rows[key] for key in sorted(rows)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path, help="next108 Standard ROM")
    parser.add_argument("--output", type=Path, help="write evidence JSON to this path")
    parser.add_argument("--tilesets-only", action="store_true", help="write tileset palettes and metatile evidence")
    args = parser.parse_args()
    audit = tileset_evidence if args.tilesets_only else evidence
    data = json.dumps(audit(args.rom.read_bytes()), ensure_ascii=False, separators=(",", ":"))
    if args.output:
        args.output.write_text(data + "\n", encoding="utf-8")
    else:
        print(data)


if __name__ == "__main__":
    main()
