"""Read the verified next108 map directory and plan bounded scene edits.

MapHeader, MapLayout and event offsets follow scripts/audit_next108_map_names.py.
All writable addresses come from a published, checked image, never a web payload.
"""
from __future__ import annotations

from base64 import b64encode
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import struct
import zlib

from . import native_champions_mega_pickup as pickups
from .adapters import decode_text
from .resources import _png_chunk, decode_bgr555_palette, lz77_decompress
from .rom import GBA_BASE
from .rom_profiles import NEXT108_SHA256


_REGION_NAMES = 0x5A147C
_CATEGORIES = ("未指定", "城镇", "城市", "野外道路／航道", "洞窟／地下", "水下", "航道", "未指定", "室内", "秘密基地")
# Name, row stride in bytes, offset to the signed (x,y) pair within the row.
_EVENTS = (("npc", 24, 4), ("warp", 8, 0), ("trigger", 16, 0), ("sign", 12, 0))
_BANK_SIZE = 512 * 32
_ATLAS_SIZE = 32 * 16
# One secondary stream has FF FF instead of a valid LZ10 prefix. Its last
# referenced tile is 1014, and the next object frame begins at 0x1557340.
_PREVIEW_BANK = 0xA62224
_PREVIEW_SHA = "19fb62ab155401d7d007ae041a514399e50bd21f89c75ffd9ef19890214c29ad"


def _pointer(rom, at, size, align=4):
    address = struct.unpack_from("<I", rom, at)[0] - GBA_BASE
    if not 0 <= address <= len(rom) - size or address % align:
        raise ValueError(f"地图指针 0x{at:08X} 越界或未对齐。")
    return address


@dataclass(frozen=True)
class _Scene:
    key: str
    name: str
    category: str
    width: int
    height: int
    grid: int
    compressed: bool
    banks: tuple[int, int]
    roots: tuple[tuple[int, int], ...]
    events: tuple[tuple[str, int, int], ...]
    reason: str
    locked: tuple[int, ...] = ()

    def writable(self):
        """Split the grid around individual locked door/trigger cells."""
        if self.reason:
            return
        cursor = self.grid
        for i in self.locked:
            at = self.grid + 2 * i
            if cursor < at:
                yield cursor, at
            cursor = at + 2
        if cursor < self.extent[1]:
            yield cursor, self.extent[1]

    @property
    def extent(self):
        return self.grid, self.grid + self.width * self.height * 2

    def summary(self, movable):
        can_move = any(site in movable for _, _, site in self.events)
        reason = self.reason
        if reason and can_move:
            reason = reason.replace("可预览和导出。", "仅可移动未锁定的事件。")
        return dict(key=self.key, name=self.name, category=self.category,
                    width=self.width, height=self.height, compressed=self.compressed,
                    gridEditable=not self.reason, editable=not self.reason or can_move, reason=reason)


def _shared_assets(ref):
    """Trace the other live owners of next108 map bytes from their ROM tables."""
    from .cries import bdpcm_size
    from .lossless_sprite_tail_batch import _footprints
    from .native_next103_species import _plan

    # Match the active (relocated) table and exclusions in audit_next108_asset_owners.
    count, = struct.unpack_from("<I", ref, 0x1D00210)
    table = _plan(count)["footprints"]
    for species, span in enumerate(_footprints(ref, table, count)):
        if species not in (0, 1199):
            yield span

    # Tone pointer cells for the eight PCM waves and two BDPCM cries that
    # intersect event arrays. Use actual wave lengths, not merged report ranges.
    for cell in (0x67614C, 0x676278, 0x676308, 0x6763C8, 0x695F1C, 0x6965DC,
                 0x69405C, 0x678AC8, 0xF4924C, 0xF49258):
        start = _pointer(ref, cell, 16)
        codec, length = struct.unpack_from("<H10xI", ref, start)
        size = bdpcm_size(length + 1) if codec == 1 else length
        yield start, start + 16 + size


def _protected(ref):
    """Checksum-covered grids and event neighbors owned by native mechanisms."""
    from . import (native_bloodmoon_encounter, native_charcadet_trade, native_dex_encounters,
                   native_dlc_end_encounters, native_dlc_evolution_sites, native_gimmighoul_chest,
                   native_gimmighoul_chest_sites, native_kubfu_encounter, native_ogerpon_mask_pickup,
                   native_paradox_encounters, native_prism_scale, native_special_item_pickup)

    # DuplicateMap* recoveries validate canonical grids byte for byte.
    locked_grids = {0xA08220, 0xA7C644, 0x459750, 0xA53984, 0x430D30,
                    0x429508, 0x42E688, 0xAEEF00}
    locked_maps = {(24, n) for n, *_ in native_paradox_encounters.SITES}
    for site in (*native_dex_encounters.SITES, *native_dlc_end_encounters.SITES,
                 *native_dlc_evolution_sites.SITES, native_bloodmoon_encounter.SITE):
        locked_maps.add(site.map_id)

    # Mirror Herb Day Care, Prism Scale shop and native pickup validators.
    shop = native_prism_scale.SHOP_ACTOR
    spans = [(0x533EA0, 0x533EDC), (shop, shop + 24), *_shared_assets(ref)]
    for name, ranges in vars(pickups).items():
        if name.endswith("DEPENDENCIES"):
            spans.extend(ranges)
    spans.extend((a, b) for a, b, _ in (*pickups.booster.DEPENDENCIES, *native_kubfu_encounter.DEPENDENCIES))
    spans.extend(native_ogerpon_mask_pickup.DEPENDENCIES)
    for ranges in native_special_item_pickup.MAP_EVIDENCE.values():
        spans.extend(ranges)
    for checks in (native_charcadet_trade.DEPENDENCIES, native_gimmighoul_chest.DEPENDENCIES,
                   *(site.checks for site in native_gimmighoul_chest_sites.SITES)):
        spans.extend((a, a + length) for a, length, _ in checks)

    for path in Path(__file__).with_name("data").glob("native*padding*.json"):
        manifest = json.loads(path.read_bytes())
        spans.extend((row["start"], row["end"]) for row in manifest.get("dependencies", ()))
    for path in Path(__file__).with_name("data").glob("compressed_map_rows*.json"):
        for row in json.loads(path.read_bytes()).get("rows", ()):
            spans.extend((item["start"], item["end"]) for item in row.get("owner_data", ()))

    # Relocated event arrays and the original records they depend on must stay
    # identical even on maps where the grid itself is protected independently.
    locked_events = locked_maps | {
        native_charcadet_trade.MAP, native_gimmighoul_chest.MAP, native_ogerpon_mask_pickup.MAP,
        pickups.booster.MAP, (22, 0), (15, 13),
        *(item.map_id for item in pickups.EVENT_TABLES),
        *(site.map_id for site in native_gimmighoul_chest_sites.SITES),
        *(items[0].map_id for items in native_special_item_pickup.MAP_EVIDENCE),
    }
    # A sorted, merged set of alternating start and end boundaries keeps each
    # of the ten thousand event checks logarithmic.
    bounds = []
    for a, b in sorted(spans):
        if bounds and a <= bounds[-1]:
            bounds[-1] = max(bounds[-1], b)
        else:
            bounds.extend((a, b))
    return locked_grids, locked_maps, bounds, {f"{g}/{n}" for g, n in locked_events}


def _overlaps(bounds, start, end):
    i = bisect_right(bounds, start)
    return i % 2 or i < bisect_left(bounds, end)


def _parse_scene(ref, group, number, group_slot, header_slot, protected):
    header = _pointer(ref, header_slot, 28)
    layout = _pointer(ref, header, 24)
    w, h = struct.unpack_from("<II", ref, layout)
    if not (0 < w <= 140 and 0 < h <= 140):
        raise ValueError("地图尺寸不受支持。")
    grid = _pointer(ref, layout + 12, 2 * w * h, 2)
    banks = tuple(_pointer(ref, layout + field, 24) for field in (16, 20))
    section = ref[header + 20]
    at = _pointer(ref, _REGION_NAMES + section * 8 + 4, 1, 1)
    name = decode_text(ref[at:at + 128]).strip() or f"区域 {section}"
    kind = ref[header + 23]
    category = _CATEGORIES[kind] if kind < len(_CATEGORIES) else f"类型 {kind}"
    roots = [(group_slot, 4), (header_slot, 4), (header, 8), (layout, 24),
             (banks[0], 24), (banks[1], 24)]
    events = []
    missing_events = (group, number) == (15, 13)  # Directory consists entirely of FF.
    if not missing_events and ref[header + 4:header + 8] != bytes(4):
        directory = _pointer(ref, header + 4, 20)
        roots.append((directory, 20))
        for slot, (kind, stride, xy) in enumerate(_EVENTS):
            count = ref[directory + slot]
            if not count or (group, number, slot) in pickups.UNUSED_ARRAYS:
                continue
            base = _pointer(ref, directory + 4 + slot * 4, count * stride, 2)
            events.extend((kind, i, base + stride * i + xy) for i in range(count))
    compressed = ref[grid:grid + 4] == b"LZM1"
    reason = ""
    locked = ()
    grids, maps, bounds, _ = protected
    if compressed:
        reason = "行压缩地图受工程校验保护，可预览和导出。"
    elif missing_events:
        reason = "事件目录无效，仅可预览和导出。"
    elif grid in grids:
        reason = "共用地图受空间回收校验保护，可预览和导出。"
    elif (group, number) in maps:
        reason = "原生遭遇或拾取事件依赖此地图，可预览和导出。"
    elif _overlaps(bounds, grid, grid + 2 * w * h):
        locked = tuple(i for i in range(w * h) if _overlaps(bounds, grid + 2 * i, grid + 2 * i + 2))
        if len(locked) == w * h:
            reason = "地图受原生事件或空间校验保护，可预览和导出。"
            locked = ()
    return _Scene(f"{group}/{number}", name, category, w, h, grid, compressed,
                  banks, tuple(roots), tuple(events), reason, locked)


@lru_cache(maxsize=1)
def _directory(ref):
    if sha256(ref).hexdigest() != NEXT108_SHA256:
        raise ValueError("场景地图需要经过指纹核验的 next108 标准版工程。")
    protected = _protected(ref)
    scenes = {}
    owners = Counter()
    shared = defaultdict(list)
    for group, length in enumerate(pickups.GROUP_LENGTHS):
        group_slot = pickups.MAP_GROUPS + 4 * group
        table = _pointer(ref, group_slot, 4 * length)
        for number in range(length):
            try:
                scene = _parse_scene(ref, group, number, group_slot, table + 4 * number, protected)
            except ValueError:
                # Some unused directory entries have no valid layout.
                continue
            scenes[scene.key] = scene
            shared[scene.grid].append(scene.key)
            owners.update(site for _, _, site in scene.events)

    _, _, bounds, locked_events = protected
    movable = set()
    for scene in scenes.values():
        if scene.key in locked_events:
            continue
        for kind, _, site in scene.events:
            if owners[site] > 1 or _overlaps(bounds, site, site + 4):
                continue
            # Do not move hidden items, clone entries or special off-map events.
            if (kind == "sign" and ref[site + 5] > 4) or (kind == "npc" and ref[site - 2]):
                continue
            x, y = struct.unpack_from("<hh", ref, site)
            if 0 <= x < scene.width and 0 <= y < scene.height:
                movable.add(site)
    return scenes, shared, movable


def regions(checkpoint):
    """Exact fixed-size grid and coordinate ranges available to journal replay."""
    scenes, _, movable = _directory(bytes(checkpoint))
    extents = {span for scene in scenes.values() for span in scene.writable()}
    extents.update((at, at + 4) for at in movable)
    return sorted(extents)


def _reference(rom, reference):
    ref = bytes(rom if reference is None else reference)
    if len(rom) != len(ref):
        raise ValueError("当前 ROM 尺寸与地图基准不符。")
    return ref


def catalog(rom, *, reference=None):
    scenes, _, movable = _directory(_reference(rom, reference))
    return [scene.summary(movable) for scene in scenes.values()]


def _lookup(rom, key, reference):
    ref = _reference(rom, reference)
    scenes, shared, movable = _directory(ref)
    if not isinstance(key, str) or key not in scenes:
        raise ValueError("找不到已核验的地图。")
    scene = scenes[key]
    if any(rom[at:at + length] != ref[at:at + length] for at, length in scene.roots):
        raise ValueError("地图目录、布局、图集或事件指针已变更，请核对当前工程。")
    return scene, [k for k in shared[scene.grid] if k != key], movable


def _cells(rom, scene):
    a, b = scene.extent
    w, h = scene.width, scene.height
    if not scene.compressed:
        return list(struct.unpack_from(f"<{w * h}H", rom, a))
    if struct.unpack_from("<4sIHH", rom, a) != (b"LZM1", w * h * 2, w, h):
        raise ValueError("地图行压缩头不符。")
    cells = []
    for y in range(h):
        start = _pointer(rom, a + 12 + y * 4, 4)
        if not a + 12 + h * 4 <= start < b:
            raise ValueError("地图行数据超出布局。")
        row = lz77_decompress(rom[start:b], max_output_size=w * 2)
        if len(row) != w * 2:
            raise ValueError("地图行解压宽度不符。")
        cells.extend(struct.unpack(f"<{w}H", row))
    return cells


def _graphics(rom, bank):
    src = _pointer(rom, bank + 4, 4)
    if bank == _PREVIEW_BANK:
        damaged = rom[src:0x1557340]
        if src != 0x1555634 or sha256(damaged).hexdigest() != _PREVIEW_SHA:
            raise ValueError("副图集与已核对的预览流不符。")
        # Only repair the header in the preview buffer. Exactly 504 tiles
        # decode, consuming 7417 bytes and leaving 19 zero bytes before the
        # next independent asset. Never offer these tiles to the paint tools.
        raw = lz77_decompress(b"\x10\x00" + damaged[2:], max_output_size=504 * 32)
    elif not rom[bank]:
        raw = rom[src:src + _BANK_SIZE]
    elif rom[src] == 0x10:
        raw = lz77_decompress(rom[src:src + 0x10000], max_output_size=0x10000)
    else:
        # next108 shared secondary windows point to six consecutive LZ10 slots.
        from .shared_tileset_windows import _data
        directory = _data()["directory"]
        if not directory <= src < directory + 24:
            raise ValueError("无法解码地图图集。")
        chunks = [_pointer(rom, src + i * 4, 4) for i in range(6)]
        raw = b"".join(lz77_decompress(rom[p:p + 0x10000], max_output_size=_BANK_SIZE) for p in chunks)
        if len(raw) != _BANK_SIZE:
            raise ValueError("共享图块窗口长度不符。")
    return raw[:_BANK_SIZE].ljust(_BANK_SIZE, b"\0")


def _definitions(rom, scene, used):
    """Only offer documented adjacent tables or IDs already used in this layout."""
    result = {}
    for n, bank in enumerate(scene.banks):
        definitions = _pointer(rom, bank + 12, 16, 2)
        attributes = _pointer(rom, bank + 16, 2, 2)
        count, rem = divmod(attributes - definitions, 16)
        slots = {v % 512 for v in used if v // 512 == n and v != 1023}
        if not rem and 0 < count <= 512 and attributes + count * 2 <= len(rom):
            for i in range(count):
                attr, = struct.unpack_from("<H", rom, attributes + 2 * i)
                if attr & 0xFF00 in (0, 0x1000, 0x2000):
                    slots.add(i)
        for i in sorted(slots):
            at = definitions + 16 * i
            if at + 16 <= len(rom) and n * 512 + i != 1023:
                words = struct.unpack_from("<8H", rom, at)
                if any(words) or n * 512 + i in used:
                    result[n * 512 + i] = words
    return result


def _paintable(scene, definitions):
    if _PREVIEW_BANK in scene.banks:
        return {i for i, words in definitions.items() if not any(word & 512 for word in words)}
    return set(definitions)


def _first_frames(rom, scene):
    """Apply initial tile transfers (see audit_next108_tileset_anims.py)."""
    raw = bytearray(b"".join(_graphics(rom, bank) for bank in scene.banks))
    for bank in scene.banks:
        if not any(rom[bank + 20:bank + 24]):
            continue
        directory = _pointer(rom, bank + 20, 16)
        count = rom[directory + 15]
        if not 1 <= count <= 32 or directory + count * 16 > len(rom):
            raise ValueError("地图动画目录边界无效。")
        for at in range(directory, directory + count * 16, 16):
            tile, _, blocks, flags = struct.unpack_from("<3HB", rom, at + 8)
            if flags & 0x12:  # Palette callback or alternate frames.
                continue
            if blocks == 0 or tile + blocks > 1024:
                raise ValueError("地图动画图块越界。")
            table = _pointer(rom, at, 4)
            start = _pointer(rom, table, blocks * 32)
            raw[tile * 32:(tile + blocks) * 32] = rom[start:start + blocks * 32]
    return raw


def _atlas(rom, scene, definitions):
    """Composite the two 2×2 sub-tile layers into one 8-bit indexed PNG."""
    raw = _first_frames(rom, scene)
    palette = bytearray()
    for bank, low, high in zip(scene.banks, (0, 6), (6, 13)):
        offset = _pointer(rom, bank + 8, high * 32, 2)
        palette += rom[offset + low * 32:offset + high * 32]
    colors = bytes(c for rgb in decode_bgr555_palette(palette) for c in rgb).ljust(256 * 3, b"\0")

    @lru_cache(maxsize=None)
    def tile(word):
        offset = (word & 1023) * 32
        base = (word >> 12) * 16
        indices = bytes(base + value if value else 0
                        for pair in raw[offset:offset + 32] for value in (pair & 15, pair >> 4))
        rows = [indices[i:i + 8] for i in range(0, 64, 8)]
        if word & 0x400:
            rows = [row[::-1] for row in rows]
        if word & 0x800:
            rows.reverse()
        return rows

    stride = _ATLAS_SIZE + 1  # PNG filter 0 per scanline
    pixels = bytearray(stride * _ATLAS_SIZE)
    for index, words in definitions.items():
        for quadrant in range(4):
            x = index % 32 * 16 + quadrant % 2 * 8
            y = index // 32 * 16 + quadrant // 2 * 8
            start = y * stride + x + 1
            for under, over in zip(tile(words[quadrant]), tile(words[4 + quadrant])):
                pixels[start:start + 8] = bytes(b or a for a, b in zip(under, over))
                start += stride
    header = struct.pack(">IIBBBBB", _ATLAS_SIZE, _ATLAS_SIZE, 8, 3, 0, 0, 0)
    data = (b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", header) + _png_chunk(b"PLTE", colors)
            + _png_chunk(b"IDAT", zlib.compress(pixels, 3)) + _png_chunk(b"IEND", b""))
    return "data:image/png;base64," + b64encode(data).decode("ascii")


def _warp_destination(rom, ref, group, number, warp):
    """Link only static targets with a visible landing in the live map."""
    if group >= 127 or number >= 127 or warp == 255:
        return None
    try:
        target, _, _ = _lookup(rom, f"{group}/{number}", ref)
    except ValueError:
        return None
    for kind, index, site in target.events:
        if kind == "warp" and index == warp:
            x, y = struct.unpack_from("<hh", rom, site)
            if 0 <= x < target.width and 0 <= y < target.height:
                # Coordinates may move independently of the source event.
                # Resolve them in the destination editor when following a link.
                return dict(key=target.key, name=target.name, warp=warp)
            break
    return None


def _events(rom, scene, movable, ref):
    result = []
    for kind, index, at in scene.events:
        x, y = struct.unpack_from("<hh", rom, at)
        if not (0 <= x < scene.width and 0 <= y < scene.height):
            continue
        destination = None
        if kind == "npc":
            label = f"人物／物件 {rom[at - 4]} · 图像 {rom[at - 3]}"
        elif kind == "warp":
            warp, target, group = rom[at + 5:at + 8]
            destination = _warp_destination(rom, ref, group, target, warp)
            label = f"传送点 {index}"
            if not destination:
                if (group, target) == (127, 127):
                    label += " → 动态目的地"
                elif (group, target, warp) == (255, 255, 255):
                    label += " → 未定义目的地"
                else:
                    label += f" → {group}/{target} · 落点 {warp} 不可用"
        elif kind == "trigger":
            label = f"坐标触发 {index}"
        else:
            label = f"背景事件 {index}"
        event = dict(x=x, y=y, kind=kind, label=label, index=index, movable=at in movable)
        if destination:
            event["destination"] = destination
        result.append(event)
    return result


def detail(rom, key, *, reference=None):
    ref = _reference(rom, reference)
    scene, shared, movable = _lookup(rom, key, ref)
    cells = _cells(rom, scene)
    definitions = _definitions(rom, scene, {cell & 1023 for cell in cells})
    notice = ""
    if _PREVIEW_BANK in scene.banks:
        notice = "副图集的压缩头异常，预览可能与游戏画面有差异。相关图块仅供查看，原图集保持不变。"
    return dict(scene.summary(movable), cells=cells, atlas=_atlas(rom, scene, definitions), notice=notice,
                tiles=sorted(_paintable(scene, definitions)), events=_events(rom, scene, movable, ref),
                shared=shared, offset=scene.grid, locked=list(scene.locked))


def edits(rom, key, payload, *, reference=None):
    """Plan grid words and event coordinate pairs. No raw offsets are accepted."""
    scene, _, movable = _lookup(rom, key, reference)
    if not isinstance(payload, dict):
        raise ValueError("请提交地图网格。")
    cells = payload.get("cells")
    moves = payload.get("moves", [])
    if (not isinstance(cells, list) or len(cells) != scene.width * scene.height
            or any(type(cell) is not int or not 0 <= cell <= 65535 for cell in cells)):
        raise ValueError("地图网格长度或单元格数值不符。")
    old = _cells(rom, scene)
    writes = []
    if scene.reason and (old != cells or not moves):
        raise ValueError("此地图的网格受保护，无法修改。")
    if old != cells:
        definitions = _definitions(rom, scene, {cell & 1023 for cell in old})
        valid = _paintable(scene, definitions)
        for i, (before, after) in enumerate(zip(old, cells)):
            if before != after and (before & 1023 not in valid or after & 1023 not in valid):
                raise ValueError(f"第 {i + 1} 格包含只读图块或无效编号。")
        raw = struct.pack(f"<{len(cells)}H", *cells)
        if raw.startswith(b"LZM1"):
            raise ValueError("地图开头与行压缩标记冲突。")
        if any(old[i] != cells[i] for i in scene.locked):
            raise ValueError("此次修改包含与其他资源共用或受工程校验保护的格子。")
        for start, end in scene.writable():
            data = raw[start - scene.grid:end - scene.grid]
            if rom[start:end] != data:
                writes.append((start, data))

    sites = {(kind, i): at for kind, i, at in scene.events if at in movable}
    if not isinstance(moves, list) or len(moves) > len(sites):
        raise ValueError("事件移动列表格式或数量有误。")
    for move in moves:
        if (not isinstance(move, dict) or not isinstance(move.get("kind"), str)
                or any(type(move.get(field)) is not int for field in ("index", "x", "y"))):
            raise ValueError("请提供事件类型、编号和整数坐标。")
        at = sites.pop((move["kind"], move["index"]), None)
        if at is None:
            raise ValueError("事件不存在、不可移动或提交了重复编号。")
        x, y = move["x"], move["y"]
        if not (0 <= x < scene.width and 0 <= y < scene.height):
            raise ValueError("事件坐标超出当前地图。")
        xy = struct.pack("<hh", x, y)
        if rom[at:at + 4] != xy:
            writes.append((at, xy))
    return writes
