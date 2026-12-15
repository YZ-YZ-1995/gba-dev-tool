"""Trainer battle portraits and throw-animation frames for the next108 project.

The address and overlap evidence lives in scripts/audit_next108_trainers.py
and scripts/audit_next108_trainer_backs.py. Never derive a writable address or
stream capacity from a browser payload or an already edited image.
"""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import re
from struct import unpack_from

from .adapters import decode_text
from .resources import (
    _decode_lz77, decode_4bpp_tiles, decode_bgr555_palette, encode_4bpp_tiles,
    encode_bgr555_palette, lz77_decompress,
)
from .rom import GBA_BASE
from .rom_profiles import NEXT108_SHA256


_FRONT, _COLORS = 0x101BE90, 0x101C660
_BACK, _BACK_COLORS, _TEMPLATES = 0x1D79CE4, 0x1D79AE4, 0x1D79B44
# Compressed streams overlapping item icons, map objects or species art.
# Front 71 is also covered by the project's retired owner [0x367BA0, 0x36EF80).
_SHARED = {0x1195054, 0x132E31C, 0x14C22DC, 0x1307170, 0x12E7250, 0x1406860, 0x36A8F8}


@dataclass(frozen=True)
class _Frame:
    key: str
    name: str
    pixels: int
    size: int
    palette: int
    palette_size: int
    frame_count: int = 1
    aliases: tuple[str, ...] = ()

    @property
    def compressed(self):
        return self.frame_count == 1

    @property
    def editable(self):
        return self.pixels not in _SHARED

    @property
    def palette_editable(self):
        return self.editable and self.palette not in _SHARED

    def summary(self):
        return dict(key=self.key, name=self.name, aliases=list(self.aliases),
                    group="正面" if self.compressed else "背面", editable=self.editable)

    def notice(self):
        notes = []
        if self.pixels == 0x36A8F8:
            notes.append("图像与工程空间回收区域重叠，仅可预览和导出。")
        elif not self.editable:
            notes.append("图像与其他资源重叠，仅可预览和导出。")
        elif not self.palette_editable:
            notes.append("调色板与其他资源重叠，仅可编辑像素。")
        # Two front palettes are also referenced by the back animation table.
        if self.palette in (0x305B60, 0x3021E0):
            back = 0 if self.palette == 0x305B60 else 1
            notes.append(f"正面 {71 + back:03d} 与背面 {back:02d} 的 4 帧共用调色板。")
        elif not self.compressed:
            notes.append(f"调色板由该人物的 {self.frame_count} 帧共用。")
        if len(self.aliases) > 1:
            notes.append(f"共用此图的训练家包括{'、'.join(self.aliases[:3])}等。")
        return "".join(notes)


def _ptr(rom, at):
    return unpack_from("<I", rom, at)[0] - GBA_BASE


def _decode(rom, start, capacity, length):
    # Some stock streams finish with a token extending past the declared
    # length. Count the complete token but render only the declared bytes.
    raw, used = _decode_lz77(rom[start:start + capacity], length, allow_overrun=True)
    if len(raw) != length:
        raise ValueError("训练家图片或调色板的解压长度异常。")
    return raw, used


def _aliases(rom):
    names = defaultdict(dict)
    for at in range(0x10019F8, 0x10019F8 + 0xE380, 40):
        if rom[at] > 3 or not 1 <= rom[at + 32] <= 6 or 255 not in rom[at + 4:at + 16]:
            continue
        name = decode_text(rom[at + 4:at + 16]).strip()
        if name and "{" not in name:
            names[rom[at + 3]][name] = None
    return names


@lru_cache(maxsize=1)
def _index(reference):
    if sha256(reference).hexdigest() != NEXT108_SHA256:
        raise ValueError("人物图片编辑需要已核验的 next108 标准工程。")
    frames = {}
    directories = [
        (0x5DF78, 0x5DF84), (0x5DFD4, 0x5DFE0), (0x6A168, 0x6A170),
        (_FRONT, _COLORS + 250 * 8), (_BACK_COLORS, _TEMPLATES + 12 * 24),
        (_BACK, _BACK + 12 * 8),
    ]
    for index in range(12):
        count = 5 if index in (2, 3) else 4
        table = _ptr(reference, _TEMPLATES + index * 24 + 12)
        directories.append((table, table + count * 8))
        palette = _ptr(reference, _BACK_COLORS + index * 8)
        palette_size = _decode(reference, palette, 41, 32)[1]
        for number in range(count):
            key = f"back:{index}:{number}"
            name = f"训练家背面 · {index:02d} · 第 {number + 1} 帧"
            start = _ptr(reference, table + number * 8)
            frames[key] = _Frame(key, name, start, 2048, palette, palette_size, count)
    names = _aliases(reference)
    for index in range(250):
        key = f"front:{index}"
        aliases = tuple(names[index])
        name = f"训练家正面 · {index:03d}" + (f" · {aliases[0]}" if aliases else "")
        start = _ptr(reference, _FRONT + index * 8)
        palette = _ptr(reference, _COLORS + index * 8)
        size = _decode(reference, start, 2308, 2048)[1]
        palette_size = _decode(reference, palette, 41, 32)[1]
        frames[key] = _Frame(key, name, start, size, palette, palette_size, aliases=aliases)
    return frames, directories


def regions(checkpoint):
    """Exact image and palette spans, excluding alignment bytes and shared data."""
    frames, _ = _index(bytes(checkpoint))
    spans = set()
    for frame in frames.values():
        if frame.editable:
            spans.add((frame.pixels, frame.pixels + frame.size))
        if frame.palette_editable:
            spans.add((frame.palette, frame.palette + frame.palette_size))
    return sorted(spans)


def _checked(rom, reference):
    if reference is None:
        reference = rom
    frames, directories = _index(bytes(reference))
    if len(rom) != len(reference) or any(rom[a:b] != reference[a:b] for a, b in directories):
        raise ValueError("训练家图片目录或帧指针已改变，请先核对工程。")
    return frames


def catalog(rom, *, reference=None):
    return [frame.summary() for frame in _checked(rom, reference).values()]


def _read(rom, key, reference):
    frames = _checked(rom, reference)
    if not isinstance(key, str) or key not in frames:
        raise ValueError("找不到此人物图片。")
    frame = frames[key]
    if frame.compressed:
        image = _decode(rom, frame.pixels, frame.size, 2048)[0]
    else:
        image = rom[frame.pixels:frame.pixels + frame.size]
    colors = _decode(rom, frame.palette, frame.palette_size, 32)[0]
    return frame, image, colors


def detail(rom, key, *, reference=None):
    frame, image, colors = _read(rom, key, reference)
    return dict(**frame.summary(), width=64, height=64, offset=frame.pixels,
                capacity=frame.size, codec="LZ10" if frame.compressed else "4bpp",
                pixels=[v for row in decode_4bpp_tiles(image, 64, 64) for v in row],
                palette=["#" + bytes(rgb).hex() for rgb in decode_bgr555_palette(colors)],
                paletteEditable=frame.palette_editable, notice=frame.notice())


def _compress(raw, capacity, label):
    """Shortest BIOS LZ10 stream for a 32 or 2048-byte resource, without padding.

    Greedy compression can need more than the original slot even for a single
    changed pixel. Include the flag byte in the cost at every eighth token.
    Keep matches at least two bytes behind the cursor for VRAM decompression.
    """
    size = len(raw)
    costs = [[(0, 0)] * 8 for _ in range(size + 1)]
    distances = [0] * size
    for at in reversed(range(size)):
        for length in range(min(18, size - at), 2, -1):
            match = raw.rfind(raw[at:at + length], 0, at + length - 2)
            if match >= 0:
                distances[at] = at - match
                break
        else:
            length = 1
        for bit in range(8):
            nxt = (bit + 1) % 8
            cost, step = 1 + costs[at + 1][nxt][0], 1
            for count in range(3, length + 1):
                candidate = 2 + costs[at + count][nxt][0]
                if candidate < cost:
                    cost, step = candidate, count
            costs[at][bit] = cost + (bit == 0), step

    packed = bytearray(b"\x10" + size.to_bytes(3, "little"))
    at = 0
    while at < size:
        flags = len(packed)
        packed.append(0)
        for bit in range(8):
            if at == size:
                break
            step = costs[at][bit][1]
            if step == 1:
                packed.append(raw[at])
            else:
                packed[flags] |= 128 >> bit
                word = (step - 3) << 12 | (distances[at] - 1)
                packed.extend(word.to_bytes(2, "big"))
            at += step
    if len(packed) > capacity:
        raise ValueError(f"{label}压缩后需要 {len(packed)} B，原空间仅 {capacity} B，请减少细节后重试。")
    if lz77_decompress(packed, max_output_size=size) != raw:
        raise ValueError(f"{label}压缩回读不一致。")
    return bytes(packed)


def _palette(values, original):
    if (not isinstance(values, list) or len(values) != 16 or
            any(not isinstance(v, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", v) for v in values)):
        raise ValueError("调色板需要 16 个 #RRGGBB 颜色。")
    colors = bytearray(encode_bgr555_palette([bytes.fromhex(v[1:]) for v in values]))
    for at in range(1, 32, 2):
        colors[at] |= original[at] & 0x80
    if colors[:2] != original[:2]:
        raise ValueError("不能替换第 0 号透明色。")
    return bytes(colors)


def edits(rom, key, payload, *, reference=None):
    """Return bounded replacements only after validating both requested changes."""
    frame, image, colors = _read(rom, key, reference)
    if not frame.editable:
        raise ValueError("该图片与其他资源重叠，仅可预览和导出。")
    pixels = payload.get("pixels") if isinstance(payload, dict) else None
    if (not isinstance(pixels, list) or len(pixels) != 4096
            or any(type(v) is not int or not 0 <= v < 16 for v in pixels)):
        raise ValueError("人物图片需要 64 × 64 个像素，每个像素使用 0–15 的整数色号。")
    data = encode_4bpp_tiles([pixels[i:i + 64] for i in range(0, 4096, 64)])
    changes = []
    if data != image:
        changes.append((frame.pixels, _compress(data, frame.size, "图像") if frame.compressed else data))
    if "palette" in payload:
        palette = _palette(payload["palette"], colors)
        if palette != colors:
            if not frame.palette_editable:
                raise ValueError("该调色板与其他资源重叠，不能修改。")
            changes.append((frame.palette, _compress(palette, frame.palette_size, "调色板")))
    return changes
