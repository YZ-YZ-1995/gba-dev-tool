"""Trace the next108 Chinese decoder and the font tables used by the text renderer."""

import struct

from gba_tool.adapters import _charmap
from gba_tool.rom import GBA_BASE


CHINESE = "文本读取 0x5878 → 0x01F00270 → 0x0064C324 与 src/gba_tool/data/charmap.txt"
NATIVE = "原生字形读取 0x6478–0x6926 的图块与字宽指针"
LEADS = tuple(i for i in range(1, 0x1F) if i not in (6, 0x1B))
STRIDE = 64


def _row(start, end, kind, label, source, note):
    return dict(start=start, end=end, kind=kind, label=label, source=source, note=note, family="text")


def _chinese(rom):
    # The hook normalizes lead bytes by skipping 06 and 1B, then combines
    # the two bytes and shifts the resulting slot index left by six.
    if (rom[0x5878:0x5884] != bytes.fromhex("3068014b9f46c0467002f009")
            or rom[0x1F00290:0x1F0029C] != bytes.fromhex("01498f46a004f00924c36408")
            or rom[0x64C324:0x64C364] != bytes.fromhex(
                "03780130012b2bdb1e2b29dc062b27d01b2b25d0017801303060062b03db1b2b"
                "00db013b013b013b1b02c91889012078002802d00248012306e00248022303e0")
            or struct.unpack_from("<II", rom, 0x64C364) != (0x08E3CF64, 0x08EAAF64)
            or rom[0x64C36C:0x64C398] != bytes.fromhex(
                "10b4034ca64610bc70b5024eb7460000e75b000890680008"
                "3060181cf83801b40148864601bcf74684580008")
            or rom[0x6542E5:0x6542E7] != bytes((12, 10))):
        raise ValueError("中文编码分派或字库指针不符")
    yield _row(0x64C324, 0x64C364, "code", "中文双字节字形索引", CHINESE,
               "高字节为 01–1E，跳过 06 和 1B。每页 256 个槽位，每槽 64 B。")
    yield _row(0x64C364, 0x64C36C, "data", "中文字库指针", CHINESE,
               "依次指向文件偏移 0x00E3CF64 和 0x00EAAF64。")
    yield _row(0x64C36C, 0x64C37A, "code", "中文字形绘制跳转", CHINESE, "转至原生字形读取例程 0x6890。")
    yield _row(0x64C37C, 0x64C384, "data", "中文字形绘制与返回地址", CHINESE, "返回值 0x08005BE7，绘制入口 0x08006890。")
    yield _row(0x64C384, 0x64C394, "code", "单字节文本回退分支", CHINESE, "回到原生命令判断 0x5884。")
    yield _row(0x64C394, 0x64C398, "data", "单字节文本回退地址", CHINESE, "读取值 0x08005884。")
    glyphs = _charmap()[0]
    for index, width in enumerate((12, 10)):
        slot = 0x64C364 + 4 * index
        base = struct.unpack_from("<I", rom, slot)[0] - GBA_BASE
        for page, lead in enumerate(LEADS):
            # Two glyph tails contain a field script and another structure.
            # Omit the entire affected slot, even where its first tiles survive.
            count = 94 if lead == 0x1E else 247
            if (index, lead) in ((0, 0x1C), (1, 0x1E)):
                count -= 1
            chars = "".join(glyphs[bytes((lead, low))] for low in range(count))
            start = base + page * 256 * STRIDE
            end = start + count * STRIDE
            # Each glyph consists of four 8×8, 2-bit tiles. Only indices
            # 1/2/3 (ink, shadow, background) occur in the verified banks.
            bank = rom[start:end]
            if (len(chars) != count or len(bank) != count * STRIDE
                    or any((value >> shift) & 3 == 0 for value in set(bank) for shift in (0, 2, 4, 6))
                    or any(bank[i:i + STRIDE] == b"\xff" * STRIDE for i in range(0, len(bank), STRIDE))):
                raise ValueError(f"中文字形或字表不符：{start:#x}")
            label = f"中文字库 · 字宽 {width} · {lead:02X}00–{lead:02X}{count - 1:02X}"
            note = (f"指针 0x{slot:08X}。从「{chars[0]}」至「{chars[-1]}」共 {count} 字，"
                    "每字 16 × 16 像素，四块 8 × 8 的 2bpp 图块。按低字节 × 64 定位。")
            yield dict(_row(start, end, "assets", label, CHINESE, note),
                       glyphs=chars, firstCode=lead << 8, stride=STRIDE, codec="2bpp")


def _font_variants(rom):
    # Compare against the layout actually referenced by the reader at 0x6730.
    # The other two banks have no observed direct reader in this release.
    def slots(base):
        for index in range(512):
            start = base + (index // 8) * 512 + (index % 8) * 32
            yield rom[start:start + 32] + rom[start + 256:start + 288]

    reference = list(slots(0x66C8E4))
    widths = rom[0x6748E4:0x674AE4]
    for base, shared in ((0x65C4E4, 79), (0x6646E4, 65)):
        data = list(slots(base))
        end = base + 512 * STRIDE
        sizes = rom[end:end + 512]
        if (sum(map(any, data)) != 269 or any(any(a) != any(b) for a, b in zip(data, reference))
                or sum(a == b and any(a) for a, b in zip(data, reference)) != shared
                or sum(a == b for a, b in zip(sizes, widths)) != 508 or max(sizes) > 10):
            raise ValueError(f"字库变体的字形或字宽布局不符：{base:#x}")
        source = "与 0x0066C8E4 原生字库和 0x006748E4 字宽表逐槽比较"
        note = (f"512 个槽位中，269 个非空槽位置完全对应，其中 {shared} 个非空字形逐像素相同。"
                "508 个字宽相同。仅核对布局，未确认当前读取入口。")
        yield dict(_row(base, end, "assets", "字库变体图块", source, note), codec="2bpp", confidence="layout")
        yield dict(_row(end, end + 512, "data", "字库变体字宽表", source, note), confidence="layout")


def font_spans(rom):
    """Call after verifying the standard release fingerprint in annotate()."""
    yield from _chinese(rom)
    for pixels_at, widths_at, expected in (
        (0x66C4, 0x66CC, 0x62BAE4), (0x64F4, 0x64FC, 0x633CE4),
        (0x65DC, 0x65E4, 0x63BEE4), (0x67D0, 0x67D8, 0x6440E4),
        (0x68BC, 0x68C4, 0x64C2E4), (0x6794, 0x679C, 0x66C8E4),
    ):
        pixels = struct.unpack_from("<I", rom, pixels_at)[0] - GBA_BASE
        widths = struct.unpack_from("<I", rom, widths_at)[0] - GBA_BASE
        if pixels != expected or widths != pixels + 512 * STRIDE or max(rom[widths:widths + 512]) > 16:
            raise ValueError(f"原生字库或字宽表不符：{pixels_at:#x}")
        note = f"字形指针 0x{pixels_at:08X}，字宽指针 0x{widths_at:08X}。"
        spans = [(pixels, widths)]
        if pixels == 0x64C2E4:
            # Slots 1 and 2 contain the Chinese lookup routine and literals.
            spans = [(pixels, pixels + STRIDE), (pixels + 3 * STRIDE, widths)]
        for start, end in spans:
            layout = "每行 8 字，上下半字分行存储。" if pixels_at == 0x6794 else "每字占连续 64 B。"
            yield dict(_row(start, end, "assets", "原生字库图块", NATIVE,
                            note + "原表含 512 个字形槽位。" + layout), codec="2bpp")
        yield _row(widths, widths + 512, "data", "原生字宽表", NATIVE, note + "每个字形对应 1 B。")
    for first, second, expected in ((0x64BC, 0x668C, 0x6544E4), (0x65A4, 0x6884, 0x6584E4)):
        if any(struct.unpack_from("<I", rom, at)[0] != GBA_BASE + expected for at in (first, second)):
            raise ValueError("定宽字库图块指针不符")
        note = f"指针 0x{first:08X} 和 0x{second:08X}。字宽 8，每行 16 字，下半字距上半字 256 B。"
        yield dict(_row(expected, expected + 512 * 32, "assets", "定宽字库图块", NATIVE, note), codec="2bpp")
    yield from _font_variants(rom)
