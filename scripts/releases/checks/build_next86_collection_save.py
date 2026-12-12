"""Populate a separate next86 save using the ROM's own Flash reader and writer."""

import research_ue56_save_stream as native

BOX_SIZE, BOX_COUNT, SLOTS = 80, 14, 30
BOX_START = native.STORAGE + 4


def snapshot(machine):
    return tuple(machine.read(start, size) for start, size in ((native.SB1, 0x3D88), (native.SB2, 0xF2C),
                 (native.STORAGE, 0x83D0), (native.EXTRA, sum(0xFF0 - count for count in native.SIZES))))
