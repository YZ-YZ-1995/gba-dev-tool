"""Cross-check the trainer back sprites against both of their native frame directories."""

import struct

from audit_next108_archived_graphics import unpack_image
from gba_tool.rom import GBA_BASE


COORDS, PALETTES, TEMPLATES, SHEETS, ANIMS = 0x1D79AB4, 0x1D79AE4, 0x1D79B44, 0x1D79CE4, 0x1D894E8
SOURCE = "训练家背面图读取 0x6A144、0x5DFD4、0x5DFDC 与 references/ue56-pret/src/pokemon.c"


def _span(start, end, label, note, **fields):
    return dict(start=start, end=end, label=label, source=SOURCE, note=note,
                kind="assets" if "codec" in fields else "data", family="images", **fields)


def _ptr(rom, at):
    return struct.unpack_from("<I", rom, at)[0] - GBA_BASE


def trainer_back_spans(rom):
    if (rom[0x6A144:0x6A14C] != bytes.fromhex("084a60000019c000")
            or rom[0x31ACB0:0x31ACB8] != bytes.fromhex("000100c000280000")):
        raise ValueError("训练家背面图模板读取或 64×64 OAM 不符")
    for directory, stride, pointers, old, label in (
        (COORDS, 4, (0x5B634, 0x5B768), 0x305D2C, "坐标表"),
        (PALETTES, 8, (0x5DFDC, 0x5CBDC), None, "调色板目录"),
        (TEMPLATES, 24, (0x6A168,), 0x329DF8, "精灵模板"),
        (SHEETS, 8, (0x5DFD4, 0x18D098), 0x305D4C, "图像目录"),
        (ANIMS, 4, (0x6A16C,), 0x305D0C, "动画目录"),
    ):
        if any(_ptr(rom, at) != directory for at in pointers):
            raise ValueError(f"训练家背面图{label}读取指针不符")
        yield _span(directory, directory + 12 * stride, f"训练家背面图{label}",
                    f"读取指针 0x{pointers[0]:08X}，编号 0–11，每项 {stride} 字节。")
        if old is not None and rom[old:old + stride * 8] == rom[directory:directory + stride * 8]:
            yield _span(old, old + stride * 8, f"训练家背面图{label}（旧表）",
                        f"与 0x{directory:08X} 前 8 项逐字节相同，未确认当前调用。")

    for index, palette in enumerate((0x305B60, 0x3021E0, 0xD77480, 0xD774A8, 0xD66130, 0xD66458,
                                     0x1D894C0, 0x1D89498, 0x1598880, 0x15988C0, 0x1598900, 0x1598940)):
        count = 5 if index in (2, 3) else 4
        template = TEMPLATES + index * 24
        table = _ptr(rom, template + 12)
        pixels = _ptr(rom, SHEETS + index * 8)
        if (struct.unpack_from("<6I", rom, template) !=
                (0xFFFF, 0x0831ACB0, 0, GBA_BASE + table, 0x082FF618, 0x08039BB5)
                or struct.unpack_from("<HH", rom, SHEETS + index * 8 + 4) != (count * 2048, index)
                or not 0 <= pixels <= len(rom) - count * 2048
                or not 0 <= table <= len(rom) - count * 8):
            raise ValueError(f"训练家背面图 {index} 模板或图像目录不符")
        yield _span(table, table + count * 8, "训练家背面图帧指针",
                    f"编号 {index}，精灵模板 0x{template:08X}，共 {count} 帧。")
        for frame in range(count):
            start = pixels + frame * 2048
            at = table + frame * 8
            if struct.unpack_from("<II", rom, at) != (GBA_BASE + start, 2048):
                raise ValueError(f"训练家背面图 {index} 帧表与图像目录不一致")
            yield _span(start, start + 2048, f"训练家背面图 · 编号 {index} · 第 {frame + 1} 帧",
                        f"图像目录 0x{SHEETS + index * 8:08X}，帧指针 0x{at:08X}，共 {count} 帧。",
                        codec="4bpp", width=64, height=64)

        if struct.unpack_from("<II", rom, PALETTES + index * 8) != (GBA_BASE + palette, index):
            raise ValueError(f"训练家背面图 {index} 调色板目录不符")
        result = unpack_image(rom, palette, palette + 41)
        if (result is None or len(result[0]) != 32
                or result[1:] != ((41, 16) if index == 1 else (40, 0))):
            raise ValueError(f"训练家背面图 {index} 调色板长度不符")
        _, used, extra = result
        note = f"调色板目录 0x{PALETTES + index * 8:08X}，解压后 16 色。"
        if extra:
            note += f"末标记完整展开多出 {extra} B，按声明长度 32 B 截取。"
        yield _span(palette, palette + used, f"训练家背面图调色板 · 编号 {index}",
                    note, codec="LZ10", decodedBytes=32)

        slot = index if index < 8 else index - 4
        pair = 0x305CCC + slot * 8
        seq = 0x305C24 + (0, 1, 3, 4, 5, 6, 2, 1)[slot] * 24
        commands = list(struct.iter_unpack("<HH", rom[seq:seq + 24]))
        if (_ptr(rom, ANIMS + index * 4) != pair or _ptr(rom, pair + 4) != seq
                or _ptr(rom, pair) != (0x2FF538 if count == 5 else 0x2FF540)
                or commands[-1] != (0xFFFF, 0)
                or {frame for frame, _ in commands[:-1]} != set(range(count))):
            raise ValueError(f"训练家背面图 {index} 动画帧引用不符")
    if rom[0x2FF538:0x2FF548] != bytes.fromhex("00000000ffff000003000000ffff0000"):
        raise ValueError("训练家背面图静止帧命令不符")
    yield _span(0x2FF538, 0x2FF548, "训练家背面图静止帧命令", "两组各 8 字节，引用帧索引 0 和 3。")
    yield _span(0x305C24, 0x305CCC, "训练家背面图动画命令", "7 组，每组 5 条帧命令及 1 条结束命令。")
    yield _span(0x305CCC, 0x305D0C, "训练家背面图动画指针", "8 组静止与动作指针，编号 8–11 复用编号 4–7。")
