"""Identify the surviving Colosseum link image and its interrupted loader."""

import struct

from audit_next108_rom_map import pointer, span
from gba_tool.resources import _decode_lz77


HEADER = 0x9AA144
DECOMPRESS = 0x9C095C
LAUNCH = 0x9C0A8C
CONSTANTS = 0x9C0B10
END = 0x9C0B20
SOURCE = "联机镜像头 0x009AA144、搬运地址常量 0x009C0B10 与 LZ10 解码核验"


def embedded_spans(rom):
    if (pointer(rom, 0x16CE88, 192, 4) != HEADER or pointer(rom, 0x1BF510, 192, 4) != HEADER
            or rom[HEADER:HEADER + 4] != bytes.fromhex("2e0000ea")
            or rom[HEADER + 4:HEADER + 0xA0] != rom[4:0xA0]
            or rom[HEADER + 0xAC:HEADER + 0xB3] != b"TEST01\x96"
            or rom[HEADER + 0xC0:HEADER + 0xC8] != bytes.fromhex("1200a0e300f029e1")
            or struct.unpack_from("<4I", rom, 0x9AA238) != (0x03007E60, 0x03007FA0, 0x03007FFC, 0x02000241)
            or rom[0x9AA378:0x9AA37C] != bytes.fromhex("1eff2fe1")
            or rom[0x9AA3BE:0x9AA3C4] != bytes.fromhex("00f01bf8fee7")):
        raise ValueError("联机程序镜像头或启动入口不符")
    # DMA copies the trailing ARM code into IWRAM. The launcher then copies
    # the packed stream to the end of EWRAM before decoding at 0x02000000.
    base = 0x02000000
    destination = 0x03000000
    if (struct.unpack_from("<3I", rom, 0x9AA3D8) != (
            base + DECOMPRESS - HEADER, destination + END - DECOMPRESS, destination)
            or struct.unpack_from("<I", rom, 0x9AA3C4)[0] != destination + LAUNCH - DECOMPRESS
            or rom[DECOMPRESS:DECOMPRESS + 8] != bytes.fromhex("0dc0a0e1f0df2de9")
            or rom[LAUNCH - 4:LAUNCH + 4] != bytes.fromhex("1eff2fe10dc0a0e1")
            or rom[0x9C0AF4:0x9C0AF8] != bytes.fromhex("98ffffeb")
            or rom[0x9C0B04:CONSTANTS] != bytes.fromhex("0fe0a0e115ff2fe1010000ea")
            or rom[END - 8:END] != bytes.fromhex("30681be91eff2fe1")):
        raise ValueError("联机镜像搬运地址或 ARM 入口不符")
    last, first = struct.unpack_from("<II", rom, CONSTANTS)
    start, end = HEADER + first - base, HEADER + last - base
    if (start, end) != (0x9AA524, 0x9C0918):
        raise ValueError("联机镜像压缩区边界不符")
    decoded, used = _decode_lz77(rom[start:end], 0x20A34)
    # In the game's English alphabet A..Z occupy BB..D4. Both the link and
    # the trade error messages name the other endpoint in this exact window.
    title = bytes(0xBB + ord(ch) - ord("A") for ch in "COLOSSEUM")
    if (used != end - start or len(decoded) != 0x20A34 or decoded[:4] != rom[HEADER:HEADER + 4]
            or decoded[0xAC:0xB3] != b"AXVE01\x96"
            or decoded[0x100:0x104] != bytes.fromhex("8d850002")
            or decoded[0x203DB:0x20445].count(title) != 2):
        raise ValueError("联机镜像长度、程序入口或联机文本不符")

    # Stop at the map records, even though they lie inside the outer image.
    for a, b, kind, label in (
        (HEADER, 0x9AA204, "data", "联机程序外层镜像头"),
        (0x9AA204, 0x9AA238, "code", "联机程序 ARM 启动入口"),
        (0x9AA238, 0x9AA248, "data", "联机程序栈与入口常量"),
        (0x9AA248, 0x9AA37C, "code", "联机程序 ARM 中断分派"),
        (0x9AA37C, 0x9AA380, "data", "联机程序中断表地址"),
        (0x9AA384, 0x9AA3C4, "code", "联机程序 Thumb 搬运入口"),
        (0x9AA3C4, 0x9AA3E4, "data", "联机程序搬运地址常量"),
        (0x9AA3E4, 0x9AA424, "code", "联机程序复位与寄存器跳转例程"),
        (DECOMPRESS, LAUNCH, "code", "联机程序 ARM 解压例程"),
        (LAUNCH, CONSTANTS, "code", "联机程序 ARM 搬运与启动例程"),
        (CONSTANTS, CONSTANTS + 8, "data", "联机程序压缩流首尾地址"),
        (CONSTANTS + 8, END, "code", "联机程序 ARM 返回指令"),
    ):
        yield span(a, b, kind, label, SOURCE, "联机客户端残留。外层镜像内 0x009AA424 起已有地图事件，未验证可运行性。")
    yield dict(span(start, end, "data", "Pokémon Colosseum 联机客户端压缩镜像", SOURCE,
                    "残留 LZ10 镜像。解压后包含 AXVE 程序头，联机和交换提示均指向 COLOSSEUM。未验证可运行性。"),
               codec="LZ10", decodedBytes=len(decoded))
