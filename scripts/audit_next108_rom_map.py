"""Recheck next108 map structures and regenerate the workbench's address data."""

import argparse
from bisect import bisect_right
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gba_tool import compressed_map_rows, wild_encounters
from gba_tool.analysis import _pointer_words
from gba_tool.gui_choices import MOVE_EFFECT_NAMES
from gba_tool.move_addition import ANIMATIONS
from gba_tool.native_champions_mega_pickup import GROUP_LENGTHS, MAP_GROUPS, UNUSED_ARRAYS
from gba_tool.resources import ResourceError, lz77_stream_size
from gba_tool.rom import GBA_BASE, RomImage
from gba_tool.web_engine_reference import move_effect_script_slot
from gba_tool.web_rom_map import IMAGE_ROLES
from audit_next108_native_code import native_code_spans, thumb_target

REPORT = ROOT / "src/gba_tool/data/next108_rom_map.json"
MAP_SOURCE = "地图组目录 0x00A54698 与布局目录 0x00CFD124"
WILD_SOURCE = "src/gba_tool/wild_encounters.py"
MAP_LAYOUTS = 0xCFD124
# Long routes in this release reach 140 cells on either axis.
MAX_MAP_AXIS = 140
GENERATED = {
    "地图", "遇敌", "说明文本", "字节扫描", "补充核验", "压缩格式", "地图细目", "图像细目",
    "引擎分派", "招式动画", "卡带启动", "地图对象图像", "地图事件脚本", "原生 Thumb 追踪",
    "训练家对战", "地图存储", "招式动画图像",
    "扩展数据", "地图对象动画", "压缩流扫描", "字库", "联机镜像",
    "地图图块动画", "地图门与特效", "原生文本库", "训练家图像", "快捷聊天与画框", "图像比对",
}
IMAGE_FIELDS = ("codec", "decodedBytes", "streamEnd", "width", "height", "frameWidth", "frameHeight", "frameCount")
AUDIT_SOURCE = {
    "label": "next108 地址核验",
    "path": "scripts/audit_next108_rom_map.py",
    "note": "读取原生目录，核对连续填充。普通 LZ10 扫描要求严格解码，末标记超长的图像另行复核。",
    "url": "https://github.com/pret/pokeemerald/blob/9103e529c2fbdd7add4a1ff3350c6c1f92112c42/include/global.fieldmap.h",
}
DETAIL_SOURCES = (
    {"label": "区域名、传送与图集",
     "path": "scripts/audit_next108_map_names.py",
     "note": "用标准版地图组、区域名目录和原生图集结构核对。"},
    {"label": "图像与原生引用",
     "path": "scripts/audit_next108_asset_owners.py",
     "note": "从标准工程回放提取精灵图、图标、脚印和调色板的引用。"},
    {"label": "招式动画命令格式",
     "path": "scripts/research_move_addition.py",
     "note": "读取 next108 原生动画入口与命令分派，并沿已验证的操作码跟踪分支。",
     "url": "https://github.com/pret/pokeemerald/blob/master/asm/macros/battle_anim_script.inc"},
    {"label": "卡带启动和中断分派",
     "path": "pret/pokeemerald/src/crt0.s",
     "url": "https://github.com/pret/pokeemerald/blob/master/src/crt0.s"},
    {"label": "Game Freak ROM 数据索引布局",
     "path": "pret/pokeemerald/src/rom_header_gf.c",
     "url": "https://github.com/pret/pokeemerald/blob/master/src/rom_header_gf.c"},
    {"label": "地图对象图形与帧结构",
     "path": "pret/pokeemerald/include/global.fieldmap.h",
     "note": "从 next108 的原生对象图形查询跟踪描述符、帧指针和 4bpp 像素。",
     "url": "https://github.com/pret/pokeemerald/blob/master/include/global.fieldmap.h"},
    {"label": "地图事件脚本与对话",
     "path": "scripts/audit_next108_field_scripts.py",
     "note": "按游戏的事件指针、命令参数与控制流定位脚本，按字表核对对话文本。"},
    {"label": "原生 Thumb 指令与字面量",
     "path": "scripts/audit_next108_native_code.py",
     "note": "从启动代码、命令分派和有界跳转表追踪 Thumb 指令与字面量。回调按静态指令、指针和函数序言识别，未逐项实机验证。"},
    {"label": "训练家资料与对战队伍",
     "path": "scripts/audit_next108_trainers.py",
     "note": "核对原生训练家索引、成员指针、图像、调色板和动画引用。"},
    {"label": "训练家背面图与动画",
     "path": "scripts/audit_next108_trainer_backs.py",
     "note": "从精灵模板、图像目录和动画序列交叉核对背面图帧。"},
    {"label": "历史图像与压缩格式",
     "path": "scripts/audit_next108_archived_graphics.py",
     "note": "比对现用资源的解码数据、双帧轮廓和压缩前段。无匹配的压缩流只标注格式，单列末标记超出的长度。"},
    {"label": "菜单、图鉴与事件文本",
     "path": "scripts/audit_next108_messages.py",
     "note": "按索引、脚本操作数、游戏字表和终止符核对原生文本。"},
    {"label": "地图图块动画",
     "path": "scripts/audit_next108_tileset_anims.py",
     "note": "沿图集的动画目录复核图块帧、目标位置和长度。"},
    {"label": "地图门与特效",
     "path": "scripts/audit_next108_field_frames.py",
     "note": "核对开合步骤、音效目录、地图特效模板、天气图块和帧指针。"},
    {"label": "快捷聊天、装饰品、信纸和画框",
     "path": "scripts/audit_next108_minigame.py",
     "note": "核对词组目录、飞翔目的地、装饰品、华丽大赛对手与画框、界面背景图块。"},
    {"label": "招式动画图像与调色板",
     "path": "scripts/audit_next108_animation_graphics.py",
     "note": "按原生加载和卸载目录追踪图像与调色板指针，核对 LZ10 边界。"},
    {"label": "地图共用图块与旧版布局目录",
     "path": "scripts/audit_next108_map_storage.py",
     "note": "按地图头、新旧布局目录、图集与共用 LZ 目录核对指针和图块大小。"},
    {"label": "地图对象动画和树果树",
     "path": "scripts/audit_next108_extra_graphics.py",
     "note": "从对象描述符、动画命令和帧表核对 4bpp 像素，排除与现有资源冲突的帧。"},
    {"label": "原生字库与中文双字节索引",
     "path": "scripts/audit_next108_fonts.py",
     "note": "按字形读取例程、字库指针和字表定位字形与字宽。无读取入口的变体仅标注结构。"},
    {"label": "联机客户端残留镜像",
     "path": "scripts/audit_next108_embedded.py",
     "note": "核对镜像头、搬运常量、解码长度及联机文本，不代表联机功能可用。"},
    {"label": "升级招式、对战开拓区、旧表、调色板、发音与文本库",
     "path": "scripts/audit_next108_extra_data.py",
     "note": "复核招式与成员索引、颜色查表指令、游戏字表、词组发音读取点及迁移前后的物种表和进化条件。"},
)


def span(start, end, kind, label, source, note=""):
    row = {"start": start, "end": end, "kind": kind, "label": label, "source": source}
    if note:
        row["note"] = note
    return row


def pointer(rom, at, size, alignment=1):
    if not 0 <= at <= len(rom) - 4:
        return None
    offset = struct.unpack_from("<I", rom, at)[0] - GBA_BASE
    if 0 <= offset <= len(rom) - size and offset % alignment == 0:
        return offset
    return None


def row_streams(rom, start, width, height):
    list_end = start + 12 + height * 4
    if list_end > len(rom) or struct.unpack_from("<IIHH", rom, start) != (
            compressed_map_rows.MAGIC, width * height * 2, width, height):
        return None
    limit = start + width * height * 2
    streams = [(start, list_end)]
    for at in range(start + 12, list_end, 4):
        target = pointer(rom, at, 4, 4)
        if target is None or not list_end <= target < limit:
            return None
        if int.from_bytes(rom[target + 1:target + 4], "little") != width * 2:
            return None
        try:
            length = lz77_stream_size(rom[target:limit], max_output_size=width * 2)
        except ResourceError:
            return None
        streams.append((target, target + length))
    runs = union(streams)
    if all(after - before <= 3 for (_, before), (after, _) in zip(runs, runs[1:])):
        return runs[-1][1]
    return None


def map_spans(rom):
    yield span(MAP_GROUPS, MAP_GROUPS + len(GROUP_LENGTHS) * 4, "data", "地图组指针目录", MAP_SOURCE)
    seen_layouts = set()
    tilesets = set()
    for group, count in enumerate(GROUP_LENGTHS):
        table = pointer(rom, MAP_GROUPS + group * 4, count * 4, 4)
        if table is None:
            continue
        yield span(table, table + count * 4, "data", "组内地图指针表", MAP_SOURCE)
        for index in range(count):
            header = pointer(rom, table + index * 4, 28, 4)
            if header is None:
                continue
            yield span(header, header + 28, "data", "地图头", MAP_SOURCE)
            events = pointer(rom, header + 4, 20, 4)
            if events is not None:
                yield span(events, events + 20, "data", "地图事件目录", MAP_SOURCE)
                for slot, (width, label) in enumerate((
                        (24, "地图人物与物件"), (8, "地图传送点"), (16, "坐标触发事件"), (12, "地图背景事件"))):
                    n = rom[events + slot]
                    records = pointer(rom, events + 4 + slot * 4, n * width, 2)
                    if n and records is not None and (group, index, slot) not in UNUSED_ARRAYS:
                        yield span(records, records + n * width, "data", label, MAP_SOURCE)

            scripts = pointer(rom, header + 8, 1)
            if scripts is not None:
                for at in range(scripts, min(scripts + 7 * 5 + 1, len(rom)), 5):
                    if rom[at] == 0:
                        yield span(scripts, at + 1, "data", "地图脚本入口表", MAP_SOURCE)
                        break
                    if not 1 <= rom[at] <= 7 or pointer(rom, at + 1, 1) is None:
                        break

            connections = pointer(rom, header + 12, 8, 4)
            if connections is not None:
                n = struct.unpack_from("<I", rom, connections)[0]
                records = pointer(rom, connections + 4, n * 12, 4)
                if n <= 32 and (n == 0 or records is not None):
                    yield span(connections, connections + 8, "data", "地图连接目录", MAP_SOURCE)
                    if n:
                        yield span(records, records + n * 12, "data", "相邻地图连接记录", MAP_SOURCE)

            layout = pointer(rom, header, 24, 4)
            identifier = struct.unpack_from("<H", rom, header + 18)[0]
            slot = MAP_LAYOUTS + (identifier - 1) * 4
            if layout is None or identifier == 0 or pointer(rom, slot, 24, 4) != layout:
                continue
            yield span(slot, slot + 4, "data", "地图布局指针表", MAP_SOURCE)
            if layout in seen_layouts:
                continue
            seen_layouts.add(layout)
            width, height = struct.unpack_from("<II", rom, layout)
            if not 0 < width <= MAX_MAP_AXIS or not 0 < height <= MAX_MAP_AXIS:
                continue
            yield span(layout, layout + 24, "data", "地图布局结构", MAP_SOURCE)
            border = pointer(rom, layout + 8, 8, 2)
            if border is not None:
                yield span(border, border + 8, "data", "地图边界图块", MAP_SOURCE)
            grid = pointer(rom, layout + 12, width * height * 2, 2)
            if grid is not None:
                compressed = rom[grid:grid + 4] == b"LZM1"
                end = row_streams(rom, grid, width, height) if compressed else grid + width * height * 2
                if end:
                    label = "地图图块与碰撞网格（行压缩）" if compressed else "地图图块与碰撞网格"
                    yield span(grid, end, "data", label, MAP_SOURCE, f"地图 {group}/{index} · {width} × {height} 格")
            for field in (layout + 16, layout + 20):
                target = pointer(rom, field, 24, 4)
                if target is not None:
                    tilesets.add(target)
    for tileset in sorted(tilesets):
        image = pointer(rom, tileset + 4, 4, 4)
        if rom[tileset] not in (0, 1) or rom[tileset + 1] not in (0, 1) or image is None:
            continue
        yield span(tileset, tileset + 24, "data", "地图图集结构", MAP_SOURCE)
        if rom[tileset]:
            try:
                end = image + lz77_stream_size(rom[image:image + 0x10000], max_output_size=0x10000)
            except ResourceError:
                continue
            yield span(image, end, "assets", "地图图集压缩图像", MAP_SOURCE)


def encounter_spans(rom, species_count):
    root = wild_encounters.HEADERS
    stride = wild_encounters.HEADER_STRIDE
    end = root + wild_encounters.HEADER_COUNT * stride
    if rom[end:end + 4] != b"\xff\xff\0\0":
        return
    yield span(root, end + 4, "data", "野外遇敌地图目录", WILD_SOURCE)
    labels = ("草丛与地面", "水面", "碎岩", "钓鱼")
    for header in range(root, end, stride):
        for slot, ((_, count), label) in enumerate(zip(wild_encounters.KINDS, labels)):
            info = pointer(rom, header + 4 + slot * 4, 8, 4)
            if info is None or rom[info] == 0:
                continue
            records = pointer(rom, info + 4, count * 4, 4)
            if records is None:
                continue
            if all(1 <= low <= high <= 100 and 0 < species < species_count
                   for low, high, species in struct.iter_unpack("<BBH", rom[records:records + count * 4])):
                yield span(info, info + 8, "data", f"{label}遇敌率与指针", WILD_SOURCE)
                yield span(records, records + count * 4, "data", f"{label}遇敌槽位", WILD_SOURCE)


def text_spans(rom, tables):
    for table, tag, within, label in (
            ("abilities", "特性说明指针", 0, "特性说明文本"),
            ("moves", "招式说明指针", 0, "招式说明文本"),
            ("items", "道具资料", 20, "道具说明文本"),
            ("dex", "全国图鉴资料", 16, "图鉴描述文本")):
        for row in tables[table]:
            if row["label"] != tag:
                continue
            for at in range(row["start"] + within, row["end"], row["stride"]):
                target = pointer(rom, at, 1)
                if target is not None:
                    end = rom.find(b"\xff", target, target + 4096)
                    if target < end:
                        yield span(target, end + 1, "data", label, f"{tag} · FF 终止")


def union(intervals):
    result = []
    for start, end in sorted(intervals):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def bounds(rows):
    return ((r["start"], r["end"]) for r in rows)


def overlaps(intervals):
    starts = [start for start, _ in intervals]

    def check(row):
        previous = bisect_right(starts, row["end"] - 1) - 1
        return previous >= 0 and intervals[previous][1] > row["start"]

    return check


def gaps(intervals, size):
    start = 0
    for first, end in intervals:
        if start < first:
            yield start, first
        start = end
    if start < size:
        yield start, size


def compact(rows, audit):
    groups = defaultdict(list)
    for row in rows:
        key = row["kind"], row["label"], row["source"], row.get("note", "")
        groups[key].append((row["start"], row["end"]))
    return [dict(span(start, end, *key), audit=audit)
            for key, intervals in groups.items() for start, end in union(intervals)]


def scan_lz10(rom, intervals):
    """Locate complete compressed streams in gaps. This does not establish their owner."""
    for start, end in intervals:
        at = (start + 3) & ~3
        while at + 4 <= end:
            header, = struct.unpack_from("<I", rom, at)
            size = header >> 8
            if header & 255 == 0x10 and 128 <= size <= 0x40000 and size % 32 == 0:
                try:
                    length = lz77_stream_size(rom[at:min(end, at + 4 + size * 2)], max_output_size=size)
                except ResourceError:
                    pass
                else:
                    # Require back-references and meaningful compression, not a run of literal tokens.
                    if length < size:
                        yield dict(span(at, at + length, "data", "LZ10 压缩流", "标准 ROM 对齐扫描与严格解码",
                                        "只确认压缩格式和流边界。资源用途、读取入口及占用状态仍待核验。"),
                                   codec="LZ10", decodedBytes=size, audit="压缩流扫描")
                        at = (at + length + 3) & ~3
                        continue
            at += 4


def literal_clues(rom, native, unknown):
    """Keep address-shaped words as leads, never as proof of ownership."""
    starts = [r["start"] for r in unknown]
    for row in native:
        if row["label"] != "Thumb 字面量":
            continue
        for cell in range(row["start"], row["end"], 4):
            value, = struct.unpack_from("<I", rom, cell)
            if not GBA_BASE <= value < 0x0E000000:
                continue
            offset = (value - GBA_BASE) % 0x02000000
            index = bisect_right(starts, offset) - 1
            if index >= 0 and offset < unknown[index]["end"]:
                unknown[index].setdefault("literalClues", []).append([cell, value])


def image_details(rows, images, rom, inside_usable):
    by_extent = {(r["start"], r["end"]): r for r in rows if r["kind"] == "assets"}
    for image in images:
        start, end = image["start"], image["end"]
        if not 0 <= start < end <= len(rom) or inside_usable(image):
            raise ValueError(f"图像区段越界或与可分配空间重叠：{start:#x}")
        digest = sha256(rom[start:end]).hexdigest()
        if image.get("sha256", digest) != digest:
            raise ValueError(f"图像区段指纹不匹配：{start:#x}")
        owners = image["owners"]
        for owner in owners:
            offset = owner["pointerOffset"]
            value = owner["pointerValue"]
            if (owner["table"] not in ("species", "items") or owner["kind"] not in IMAGE_ROLES
                    or not 0 <= offset <= len(rom) - 4 or not GBA_BASE <= value < 0x0E000000
                    or ((value - GBA_BASE) & 0x01FFFFFF) != start
                    or struct.unpack_from("<I", rom, offset)[0] != value):
                raise ValueError(f"图像指针不匹配：{offset:#x}")
            if (selector := owner.get("selectorOffset")) is not None:
                if not 0 <= selector < len(rom) or rom[selector] != owner.get("selectorValue"):
                    raise ValueError(f"调色板索引不匹配：{selector:#x}")
        row = by_extent.get((start, end))
        new = row is None
        if new:
            label = "、".join(dict.fromkeys(IMAGE_ROLES[owner["kind"]] for owner in owners))
            row = dict(span(start, end, "assets", label, "next108 原生资源表与指针读回"), audit="图像细目")
        row.update((key, image[key]) for key in IMAGE_FIELDS if key in image)
        row.update(owners=owners, family="images")
        if new:
            yield row


def add_family(row):
    if "family" in row:
        return
    label = row.get("label", "")
    if row.get("audit") in ("地图", "遇敌") or "遇敌" in label:
        row["family"] = "maps"
    elif any(word in label for word in ("M4A", "PCM", "叫声", "音轨", "音色", "歌曲", "音频")):
        row["family"] = "audio"
    elif any(word in label for word in ("精灵图", "图标", "调色板", "脚印", "图集")):
        row["family"] = "images"
    elif any(word in label for word in ("脚本", "解释器", "分发表")):
        row["family"] = "scripts"
    elif any(word in label for word in ("文本", "对话", "文字")):
        row["family"] = "text"


def refine_candidates(info, covered, rom):
    raw = [row for row in info["segments"] if not row.get("refined")] + info.get("originalOverlaps", [])
    blocked = overlaps(covered)
    available = list(gaps(covered, len(rom)))
    ends = [end for _, end in available]
    kept, refined, originals = [], [], []
    for row in raw:
        if not blocked(row):
            kept.append(row)
            continue
        originals.append(row)
        for i in range(bisect_right(ends, row["start"]), len(available)):
            start, end = available[i]
            if start >= row["end"]:
                break
            start, end = max(start, row["start"]), min(end, row["end"])
            if end - start >= info["minimum"]:
                refined.append(dict(row, start=start, end=end, refined=True))
    if refined:
        refined.sort(key=lambda row: row["start"])
        starts = [row["start"] for row in refined]
        hits = [0] * len(refined)
        for _, target in _pointer_words(rom):
            i = bisect_right(starts, target) - 1
            if i >= 0 and target < refined[i]["end"]:
                hits[i] += 1
        for row, count in zip(refined, hits):
            row["note"] = f"扣除已定位的资源后仍连续为 FF。与区间内地址值相同的字节位置有 {count} 处。"
    segments = sorted(kept + refined, key=lambda row: row["start"])
    info.update(segments=segments, bytes=sum(end - start for start, end in bounds(segments)),
                originalOverlaps=sorted(originals, key=lambda row: row["start"]))
    return segments


def effect_dispatch(editor, rom):
    table = "engine_move_effects"
    image = RomImage(rom)
    slots = {identifier: location for identifier in sorted(MOVE_EFFECT_NAMES)
             if (location := move_effect_script_slot(image, identifier))}
    references = [r for r in editor.get("references", ()) if not r.get("effectDispatch")]
    for identifier, (cell, entry) in slots.items():
        references.append({"table": table, "id": identifier, "start": cell, "end": cell + 4,
                           "label": f"效果脚本指针 · 指向 0x{entry:08X}", "effectDispatch": True})
    editor["references"] = references
    editor["recordNames"].setdefault(table, {}).update(
        (str(identifier), MOVE_EFFECT_NAMES[identifier]) for identifier in slots)
    source = "src/gba_tool/web_engine_reference.py · next108 原生分派读回"
    for start, end in union((cell, cell + 4) for cell, _ in slots.values()):
        yield dict(span(start, end, "data", "招式效果脚本指针表", source,
                        "引擎按效果编号取 4 字节的游戏卡带指针，跳到共用战斗脚本。"),
                   audit="引擎分派", family="scripts")


def move_animation_spans(editor, rom, callbacks):
    count, commands_at = 1030, 0x525E98
    source = "原生动画分派 0x000A3CE4 与入口读取 0x000A3B56；pret/pokeemerald 动画命令格式"
    if (pointer(rom, 0xA3A44, count * 4, 4) != ANIMATIONS
            or pointer(rom, 0xA3D14, 48 * 4, 4) != commands_at
            or rom[0xA3B56:0xA3B60] != bytes.fromhex("0098504400680d490860")
            or rom[0xA3CE6:0xA3CF4] != bytes.fromhex("0b4c0b4800680078800000190068")):
        raise ValueError("招式动画入口或原生动画分派不符")
    dispatch = [pointer(rom, commands_at + op * 4, 2) for op in range(48)]
    if (dispatch[0] != 0xA3D25 or dispatch[8] != 0xA3FC5 or dispatch[-1] != 0xA5C45
            or any(target is None or not (0xA3D25 <= target <= 0xA5C45 and target & 1)
                   for target in dispatch)):
        raise ValueError("招式动画命令指针表不符")

    def in_scripts(at):
        # shortcut: follow the two verified next108 script regions, extend when new targets are audited.
        return at is not None and (0x2C0000 <= at < 0x2E0000 or 0x1D0BB18 <= at < 0x1D2A400)

    width = (3, 3, 7, 7, 2, 1, 1, 1, 1, 3, 2, 2, 3, 1, 5, 1, 4, 9, 6, 5, 2, 1, 1, 1,
             2, 4, 2, 7, 6, 5, 3, 6, 1, 8, 2, 2, 5, 4, 7, 7, 2, 1, 2, 2, 2, 2, 2, 1)
    branches = {0x0E: (1,), 0x11: (1, 5), 0x12: (2,), 0x13: (1,), 0x21: (4,), 0x24: (1,)}
    arguments = {0x02: 6, 0x03: 6, 0x1F: 5}
    targets = [pointer(rom, ANIMATIONS + index * 4, 1) for index in range(count)]
    if not all(in_scripts(target) for target in targets):
        raise ValueError("招式动画入口越界")
    pending = list(set(targets))
    commands = {}
    rejected = set()
    callers = defaultdict(set)
    while pending:
        at = pending.pop()
        if at in commands or at in rejected:
            continue
        if not in_scripts(at) or (opcode := rom[at]) >= len(width):
            rejected.add(at)
            continue
        end = at + width[opcode]
        if opcode in arguments:
            argc = rom[at + arguments[opcode]]
            operand = pointer(rom, at + 1, 4 if opcode == 2 else 2, 4 if opcode == 2 else 1)
            if argc > 8 or operand is None or (opcode != 2 and not operand & 1):
                rejected.add(at)
                continue
            end += 2 * argc
        if not in_scripts(end - 1):
            rejected.add(at)
            continue
        next_commands = [pointer(rom, at + offset, 1) for offset in branches.get(opcode, ())]
        if opcode not in (0x08, 0x0F, 0x11, 0x13):
            next_commands.append(end)
        commands[at] = end, next_commands
        for target in next_commands:
            callers[target].add(at)
        pending.extend(next_commands)

    pending = list(rejected)
    while pending:
        invalid = pending.pop()
        for caller in callers[invalid] - rejected:
            rejected.add(caller)
            pending.append(caller)

    verified = {}
    pending = list(set(targets) - rejected)
    while pending:
        at = pending.pop()
        if at not in verified:
            verified[at], next_commands = commands[at]
            pending.extend(next_commands)
    locations = sorted(verified.items())
    if any(end > next_at for (_, end), (next_at, _) in zip(locations, locations[1:])):
        raise ValueError("招式动画命令范围重叠")

    # 03 and 1F call CreateTask directly. 02 creates a sprite, copying template+20 to sprite+28.
    if (rom[0xA3F1C:0xA3F24] != bytes.fromhex("301c391c05f046f8")
            or rom[0xA5842:0xA584A] != bytes.fromhex("301c012103f0b3fb")
            or rom[0xA3EAA:0xA3EB2] != bytes.fromhex("381c211c63f7d1f8")
            or rom[0x7098:0x709C] != bytes.fromhex("fff730ff")
            or rom[0x6F72:0x6F76] != bytes.fromhex("4869f861")):
        raise ValueError("招式动画任务或精灵回调读取点不符")
    templates = set()
    for at in verified:
        if rom[at] not in arguments:
            continue
        slot = at + 1
        if rom[at] == 2:
            template = pointer(rom, slot, 24, 4)
            if template is None:
                raise ValueError(f"招式动画精灵模板越界：0x{at:08X}")
            templates.add(template)
            slot = template + 20
        callback = thumb_target(struct.unpack_from("<I", rom, slot)[0])
        if callback is None or not 0x3A4 <= callback < len(rom) - 1:
            raise ValueError(f"招式动画回调无效：0x{slot:08X}")
        callbacks.add(callback)
    for start in sorted(templates):
        yield span(start, start + 24, "data", "招式动画精灵模板", source,
                   "动画命令 02 引用的 24 字节模板。0x00006F72 读取模板 +20 的 Thumb 回调指针。")

    references = [row for row in editor.get("references", ()) if not row.get("animationDispatch")]
    move_names = editor["recordNames"]["moves"]
    for index, target in enumerate(targets):
        if str(index) not in move_names:
            continue
        cell = ANIMATIONS + index * 4
        references.append({"table": "moves", "id": index, "start": cell, "end": cell + 4,
                           "label": f"招式动画指针 · 指向 0x{target:08X}", "animationDispatch": True})
        if target in verified:
            references.append({"table": "moves", "id": index, "start": target, "end": verified[target],
                               "label": "招式动画脚本入口", "animationDispatch": True})
    editor["references"] = references
    yield span(ANIMATIONS, ANIMATIONS + count * 4, "data", "招式动画脚本指针表", source)
    yield span(commands_at, commands_at + len(dispatch) * 4, "data", "招式动画命令分发表", source)
    for start, end in union(verified.items()):
        yield span(start, end, "data", "招式动画脚本命令", source)


def boot_spans(rom):
    if (rom[:4] != bytes.fromhex("7f0000ea")
            or struct.unpack_from("<II", rom, 0x100) != (3, 2)
            or rom[0x108:0x128].rstrip(b"\0") != b"pokemon emerald version"
            or struct.unpack_from("<4I", rom, 0x238) != (0x03007E40, 0x03007FA0, 0x03007FFC, 0x080003A5)
            or rom[0x398:0x39C] != bytes.fromhex("1eff2fe1")
            or rom[0x42E:0x432] != bytes.fromhex("014b1847")):
        raise ValueError("next108 卡带启动和数据索引锚点不符")
    loader = "next108 ARM 启动指令读回；pret/pokeemerald/src/crt0.s"
    entry = "启动字面量 0x00000244 · Thumb 入口 0x080003A5"
    yield span(0x100, 0x204, "data", "Game Freak ROM 数据索引头",
               "next108 卡带数据结构；pret/pokeemerald/src/rom_header_gf.c",
               "包含版本、语言、精灵图和招式等资料表的指针，以及存档字段偏移。")
    yield span(0x204, 0x238, "code", "GBA 启动例程", loader,
               "设置 IRQ 与系统模式的栈，登记硬件中断入口，切换到 Thumb 游戏主入口。")
    yield span(0x238, 0x248, "data", "GBA 启动地址常量", loader)
    yield span(0x248, 0x39C, "code", "GBA 硬件中断分派例程", loader)
    yield span(0x39C, 0x3A4, "data", "GBA 中断分派地址常量", loader)
    yield span(0x3A4, 0x432, "code", "游戏主入口初始化", entry)
    yield span(0x434, 0x438, "data", "游戏主入口跳转地址常量", entry)


def ball_graphic_spans(rom):
    count = 32
    width = count * 8
    sprites = pointer(rom, 0x1D0, width, 4)
    palettes = pointer(rom, 0x1D4, width, 4)
    if (sprites, palettes) != (0x1F09AA4, 0x1F099A4):
        raise ValueError("精灵球战斗图像目录指针不符")
    source = "Game Freak 数据索引 0x000001D0 与 0x000001D4；next108 原生资源结构与 LZ10"
    yield span(sprites, sprites + width, "data", "战斗精灵球图像指针表", source, "共 32 条，单条 8 B。")
    yield span(palettes, palettes + width, "data", "战斗精灵球调色板指针表", source, "共 32 条，单条 8 B。")
    for slot in range(0, width, 8):
        sprite_size, sprite_tag = struct.unpack_from("<HH", rom, sprites + slot + 4)
        palette_tag, reserved = struct.unpack_from("<HH", rom, palettes + slot + 4)
        if sprite_size != 384 or palette_tag != sprite_tag or reserved:
            raise ValueError(f"精灵球战斗图像目录条目不符：{slot // 8}")
        for table, size, label in ((sprites, sprite_size, "战斗精灵球压缩图像"),
                                   (palettes, 32, "战斗精灵球压缩调色板")):
            start = pointer(rom, table + slot, 4, 4)
            if start is None or rom[start:start + 4] != bytes((0x10,)) + size.to_bytes(3, "little"):
                raise ValueError(f"精灵球战斗图像 LZ10 头不符：{slot // 8}")
            end = start + lz77_stream_size(rom[start:start + 1024], max_output_size=size)
            yield span(start, end, "assets", label, source, f"LZ10 解压后 {size} B。")


def object_graphic_spans(rom):
    primary, alternate, frame_end = 0x505620, 0x5059DC, 0x509100
    source = "原生对象图形读取 0x0008E694；ObjectEventGraphicsInfo 与 SpriteFrameImage"
    if (rom[0x8E6C4:0x8E6D2] != bytes.fromhex("ee2900d905210348890009180868")
            or rom[0x8E6B6:0x8E6BE] != bytes.fromhex("0249800d40180068")
            or pointer(rom, 0x8E6D8, 239 * 4, 4) != primary
            or pointer(rom, 0x8E6C0, 7 * 4, 4) != alternate):
        raise ValueError("地图对象图形的原生目录读取不符")

    def row(start, end, kind, label, note="", **details):
        return dict(span(start, end, kind, label, source, note), audit="地图对象图像", family="images", **details)

    def identifiers_text(identifiers):
        return "、".join(sorted(identifiers, key=lambda value: tuple(map(int, value.split("/")))))

    descriptors = defaultdict(set)
    for start, count, label in ((primary, 239, "地图对象图形指针表"),
                                (alternate, 7, "地图对象图形 69 号变体指针表")):
        yield row(start, start + count * 4, "data", label, f"{count} 条指针，每条 4 B。")
        for index in range(count):
            at = pointer(rom, start + index * 4, 36, 4)
            if at is None:
                raise ValueError(f"地图对象图形目录条目无效：{start:#x}/{index}")
            descriptors[at].add(str(index) if start == primary else f"69/{index}")

    frame_tables = defaultdict(list)
    for at, identifiers in sorted(descriptors.items()):
        width, height = struct.unpack_from("<HH", rom, at + 8)
        oam = pointer(rom, at + 16, 8, 4)
        anim = pointer(rom, at + 24, 4, 4)
        frames = pointer(rom, at + 28, 8, 4)
        affine = pointer(rom, at + 32, 4, 4)
        if (not 8 <= width <= 128 or not 8 <= height <= 128 or width % 8 or height % 8
                or None in (oam, anim, frames, affine)):
            raise ValueError(f"地图对象图形描述符结构不符：{at:#x}")
        ids = identifiers_text(identifiers)
        note = f"图形编号 {ids}，显示尺寸 {width} × {height} 像素。帧表 0x{frames:08X}。"
        yield row(at, at + 36, "data", f"地图对象图形描述符 · {ids}", note)
        frame_tables[frames].append((width, height, identifiers))

    def pixel_frame(cell, shapes):
        size, reserved = struct.unpack_from("<HH", rom, cell + 4)
        pixels = pointer(rom, cell, size, 4)
        return (pixels, size) if not reserved and size in shapes and pixels is not None else None

    originals = sorted(at for at in frame_tables if alternate + 7 * 4 <= at < frame_end)
    limits = dict(zip(originals, originals[1:] + [frame_end]))
    images = defaultdict(set)
    for at, records in sorted(frame_tables.items()):
        shapes = defaultdict(list)
        for width, height, identifiers in records:
            shapes[width * height // 2].append((width, height, identifiers))
        # shortcut: only extend through bounded native frame tables, follow animation indices to cover relocated tables.
        limit = limits.get(at, at + 8)
        end = at
        for cell in range(at, limit - 7, 8):
            if (frame := pixel_frame(cell, shapes)) is None:
                break
            pixels, size = frame
            if cell != at and not 0x480000 <= pixels < primary:
                break
            end = cell + 8
            for width, height, identifiers in shapes[size]:
                images[(pixels, pixels + size, width, height)].update(identifiers)
        if end > at:
            yield row(at, end, "data", "地图对象动画帧指针", f"核对 {(end - at) // 8} 条。每条含图像地址与长度。")
    for (start, end, width, height), ids in sorted(images.items()):
        yield row(start, end, "assets", "地图对象图像帧",
                  f"图形编号 {identifiers_text(ids)}，8 × 8 图块，4bpp 索引色。",
                  width=width, height=height)


def annotate(report, rom, supplements, maps=(), images=()):
    from audit_next108_animation_graphics import animation_graphic_spans
    from audit_next108_archived_graphics import archived_graphic_spans
    from audit_next108_embedded import embedded_spans
    from audit_next108_extra_data import extra_data_spans
    from audit_next108_extra_graphics import extra_graphic_spans
    from audit_next108_fonts import font_spans
    from audit_next108_field_frames import field_frame_spans
    from audit_next108_field_scripts import field_script_spans
    from audit_next108_map_storage import map_storage_spans
    from audit_next108_messages import message_table_spans
    from audit_next108_minigame import minigame_spans
    from audit_next108_tileset_anims import tile_animation_spans
    from audit_next108_trainer_backs import trainer_back_spans
    from audit_next108_trainers import trainer_graphics_spans, trainer_spans

    standard = report["rom"]
    if len(rom) != standard["bytes"] or sha256(rom).hexdigest() != standard["sha256"]:
        raise ValueError("ROM 指纹与 next108 标准版地址图不一致")
    original = [r for r in report["ranges"] if r["kind"] != "unknown" and r.get("audit") not in GENERATED]
    usable = report["usable"]["segments"]
    inside_usable = overlaps(union(bounds(usable)))
    tables = report["editor"]["tables"]
    species = next(row for row in tables["species"] if row["label"] == "宝可梦基础资料")
    species_count = (species["end"] - species["start"]) // species["stride"]
    item_count = max(row["firstId"] + (row["end"] - row["start"]) // row["stride"]
                     for row in tables["items"] if row["label"] == "道具资料")
    verified = {(r["start"], r["end"], r["kind"], r["label"]) for r in supplements}
    field_scripts = [dict(row, audit="地图事件脚本") for row in field_script_spans(rom)
                     if (row["start"], row["end"], row["kind"], row["label"]) not in verified]
    map_storage = map_storage_spans(rom, images, report["editor"]["recordNames"]["species"])
    animation_callbacks = set()
    added = (compact(map_spans(rom), "地图")
             + compact(encounter_spans(rom, species_count), "遇敌")
             + compact(text_spans(rom, tables), "说明文本")
             + list(effect_dispatch(report["editor"], rom))
             + compact(move_animation_spans(report["editor"], rom, animation_callbacks), "招式动画")
             + compact(animation_graphic_spans(rom, span), "招式动画图像")
             + compact(boot_spans(rom), "卡带启动")
             + compact(ball_graphic_spans(rom), "卡带启动")
             + list(object_graphic_spans(rom)) + field_scripts
             + [dict(row, audit="训练家对战") for row in trainer_spans(rom, species_count=species_count, item_count=item_count)]
             + [dict(row, audit="训练家图像") for row in trainer_graphics_spans(rom)]
             + [dict(row, audit="训练家图像") for row in trainer_back_spans(rom)]
             + [dict(row, audit="地图图块动画") for row in tile_animation_spans(rom)]
             + [dict(row, audit="地图门与特效") for row in field_frame_spans(rom)]
             + [dict(row, audit="快捷聊天与画框") for row in minigame_spans(rom)]
             + [dict(row, audit="地图存储") for row in map_storage]
             + [dict(row, audit="字库") for row in font_spans(rom)]
             + [dict(row, audit="联机镜像") for row in embedded_spans(rom)]
             + [dict(row, audit="扩展数据") for row in extra_data_spans(rom, report["editor"])])
    named = [r for r in original if r["kind"] != "patched"]
    def format_only(row):
        return row.get("confidence") == "format" or row.get("role") == "lz10" or row.get("audit") == "压缩格式"

    semantic = [r for r in supplements if not format_only(r)]
    formats = [dict(r, kind="data") for r in supplements if format_only(r)]
    map_rows = [dict(row, audit="地图细目") for row in maps]
    for row in (*added, *semantic, *formats, *map_rows):
        if row["kind"] not in ("assets", "code", "data") or not 0 <= row["start"] < row["end"] <= len(rom):
            raise ValueError(f"地址证据越界或分类无效：{row}")
        if "sha256" in row and sha256(rom[row["start"]:row["end"]]).hexdigest() != row["sha256"]:
            raise ValueError(f"区段证据指纹不匹配：{row}")
    described = {(row["start"], row["end"], row["kind"]) for row in map_rows}
    added = [r for r in added if (r["start"], r["end"], r["kind"]) not in described]
    inferred = [r for r in added if r.get("confidence") == "layout"]
    additions = [r for r in added + compact(semantic, "补充核验") + map_rows
                 if r.get("confidence") != "layout" and not inside_usable(r)]
    additions.extend(image_details(named + additions, images, rom, inside_usable))
    # Old frame pointers may survive a relocation. Never let them supersede a current resource.
    occupied = overlaps(union(bounds(named + additions + formats + usable + report["candidates"]["segments"])))
    additions.extend(dict(r, audit="地图对象动画") for r in extra_graphic_spans(rom) if not occupied(r))
    messages = message_table_spans(rom, named + additions + formats + inferred + usable + report["candidates"]["segments"])
    additions.extend(dict(r, audit="原生文本库") for r in messages)
    known = union(bounds(named + additions))
    inside_known = overlaps(union(known + list(bounds(usable))))
    encoded = compact((r for r in formats if not inside_known(r)), "压缩格式")
    encoded.extend(r for r in inferred if not inside_known(r))
    blocked_code = [r for r in named + additions + encoded if r["kind"] != "code" or r.get("audit") == "地图事件脚本"]
    blocked_code += usable + report["candidates"]["segments"]
    native = compact(native_code_spans(rom, excluded=union(bounds(blocked_code)), animation_callbacks=animation_callbacks,
                                       documented=union(known + list(bounds(encoded)))), "原生 Thumb 追踪")
    additions.extend(r for r in native if not inside_usable(r))
    known = union(known + list(bounds(additions)))
    inside_known = overlaps(union(known + list(bounds(usable))))
    encoded = [r for r in encoded if not inside_known(r)]
    reserved = union(known + list(bounds(encoded + usable + report["candidates"]["segments"])))
    neighbors = {r["start"]: r["label"] for r in named + additions
                 if r.get("codec") == "LZ10" and (r.get("owners") or r.get("audit") == "训练家图像")}
    archived = list(archived_graphic_spans(rom, reserved, images, report["editor"]["recordNames"]["species"], neighbors))
    copies = [r for r in archived if r.get("confidence") != "layout"]
    additions.extend(copies)
    known = union(known + list(bounds(copies)))
    encoded.extend(r for r in archived if r.get("confidence") == "layout")
    reserved = union(reserved + list(bounds(archived)))
    encoded.extend(scan_lz10(rom, gaps(reserved, len(rom))))
    covered = union(known + list(bounds(encoded)))
    candidates = refine_candidates(report["candidates"], covered, rom)
    # Byte runs describe what is stored there. Only the project ledger supplies allocatable space.
    unallocated = union(covered + list(bounds(usable + candidates)))
    fills = []
    index = 0
    for match in re.finditer(rb"\x00{256,}|\xff{256,}", rom):
        while index < len(unallocated) and unallocated[index][1] <= match.start():
            index += 1
        start, end = match.span()
        value = rom[start]
        for item in range(index, len(unallocated)):
            a, b = unallocated[item]
            if a >= end:
                break
            if a - start >= 256:
                fills.append(span(start, a, "padding", f"连续 {value:02X} 字节", "标准 ROM 逐字节核验"))
            start = max(start, b)
        if end - start >= 256:
            fills.append(span(start, end, "padding", f"连续 {value:02X} 字节", "标准 ROM 逐字节核验"))
    padding = compact(fills, "字节扫描")
    classified = union(covered + list(bounds(padding)))
    unknown = []
    uniform = []
    for start, end in gaps(union(classified + list(bounds(usable + candidates))), len(rom)):
        value = rom[start]
        if end - start > 1 and value in (0, 255) and rom.count(value, start, end) == end - start:
            uniform.append(dict(span(start, end, "padding", f"连续 {value:02X} 字节", "标准 ROM 逐字节核验",
                                     "整个区段由同一字节构成。分配时须核对工程的可分配区间。"), audit="字节扫描"))
        else:
            unknown.append({"start": start, "end": end, "kind": "unknown",
                            "preview": rom[start:min(start + 12, end)].hex(" ").upper()})
    literal_clues(rom, native, unknown)
    padding.extend(uniform)
    classified = union(classified + list(bounds(uniform)))
    report["ranges"] = sorted(original + additions + encoded + padding + unknown,
                              key=lambda r: (r["start"], r["end"], r["kind"], r.get("label", "")))
    for row in report["ranges"]:
        add_family(row)
    report["stats"].update(namedRecords=len(named) + len(additions),
                           knownBytes=sum(end - start for start, end in known),
                           encodedBytes=sum(end - start for start, end in union(bounds(encoded))),
                           classifiedBytes=sum(end - start for start, end in classified),
                           unknownRanges=len(unknown), unknownBytes=sum(end - start for start, end in bounds(unknown)))
    report["notes"] = [
        "可分配空间以工程清单为准。FF 候选已扣除已定位的 ROM 内容。",
        "核准空白池剩 13,211 B，已回收空间剩 3,384 B。",
        "ROM 已达 32 MiB 构建上限。单次分配须落在同一空段内并满足对齐要求。",
    ]
    sources = {source["path"]: source for source in report["sources"]}
    sources.update((source["path"], source) for source in (AUDIT_SOURCE, *DETAIL_SOURCES))
    report["sources"] = list(sources.values())
    return report


def read_evidence(path, fingerprint):
    evidence = json.loads(path.read_bytes())
    if evidence.get("sha256", evidence.get("rom_sha256")) != fingerprint:
        raise ValueError(f"证据指纹不匹配：{path}")
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", action="append", type=Path, default=[],
                        help="complete set of JSON files to replace supplemental evidence for this ROM")
    parser.add_argument("--map-details", action="append", type=Path, default=[],
                        help="verified map and area records (may be repeated)")
    parser.add_argument("--image-owners", type=Path, help="verified images and their native pointer records")
    parser.add_argument("--write", action="store_true", help="update the bundled address data")
    args = parser.parse_args()
    report = json.loads(REPORT.read_bytes())
    fingerprint = report["rom"]["sha256"]
    supplements = [row for path in args.evidence for row in read_evidence(path, fingerprint)["ranges"]]
    if not args.evidence:
        supplements = [r for r in report["ranges"] if r.get("audit") in {"补充核验", "压缩格式"}]
    maps = [row for path in args.map_details for row in read_evidence(path, fingerprint)["ranges"]]
    if not args.map_details:
        maps = [r for r in report["ranges"] if r.get("audit") == "地图细目"]
    images = (read_evidence(args.image_owners, fingerprint)["spans"] if args.image_owners else
              [r for r in report["ranges"] if "owners" in r])
    annotate(report, (ROOT / report["rom"]["file"]).read_bytes(), supplements, maps, images)
    print(json.dumps(report["stats"], ensure_ascii=False))
    if args.write:
        REPORT.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
