"""Identify the sprite sheets and palettes loaded by next108 battle animations."""

import struct

from gba_tool.resources import ResourceError, lz77_stream_size
from gba_tool.rom import GBA_BASE


def animation_graphic_spans(rom, span):
    first_tag = 10000
    sheets, palettes = 0x1D3353C, 0x1D340B4
    load_literals = struct.unpack_from("<2I", rom, 0xA3D74)
    unload_literals = struct.unpack_from("<2I", rom, 0xA3DD0)
    if (tuple(word + first_tag * 8 - GBA_BASE for word in load_literals) != (sheets, palettes)
            or unload_literals != (GBA_BASE + sheets, (-first_tag) & 0xFFFFFFFF)):
        raise ValueError("招式动画图像加载和卸载目录锚点不符")
    source = "next108 原生动画命令 0x000A3D24、0x000A3D8C 与 8 字节图像／调色板目录"
    seen = set()
    for table, count, sheet, label in (
            (sheets, 367, True, "招式动画精灵图"),
            (palettes, 366, False, "招式动画调色板")):
        yield span(table, table + count * 8, "data", f"{label}指针表", source,
                   f"共 {count} 条，单条 8 B。")
        for i in range(count):
            cell = table + i * 8
            pointer, a, b = struct.unpack_from("<IHH", rom, cell)
            start = pointer - GBA_BASE
            tag = first_tag + (46 if not sheet and i == 47 else i)
            if (not 0 <= start <= len(rom) - 4 or start % 4
                    or (b != tag if sheet else (a, b) != (tag, 0))):
                raise ValueError(f"招式动画图像目录条目不符：{cell:#x}")
            size = int.from_bytes(rom[start+1:start+4], "little")
            if rom[start] != 0x10 or not 0 < size <= 0xFFFF:
                continue
            try:
                # Size in the LZ header controls decoding, while the table reserves sprite memory.
                end = start + lz77_stream_size(rom[start:start+4+size+(size+7)//8], max_output_size=size)
            except ResourceError:
                continue
            key = start, end, label
            if key not in seen:
                seen.add(key)
                yield span(start, end, "assets", f"{label}（LZ10）", source, f"解压后 {size} B。")
