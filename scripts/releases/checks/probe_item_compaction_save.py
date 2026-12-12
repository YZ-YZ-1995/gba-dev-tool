"""Probe a future item-ID remap in synthetic Flash without changing a game ROM."""

import struct

import research_ue56_save_stream as native

POCKETS = ((0x0203D030, 100), (0x0203D288, 32), (0x0203D308, 130),
           (0x0203D510, 50), (0x0203D1C0, 50))
PC = native.SB1 + 0x498

SLOT = struct.Struct('<HH')

SAVE, LOAD = 0x152700, 0x152DD0


def encode_slots(rows, slots, key):
    assert len(rows) <= slots
    data = b''.join(SLOT.pack(item, count ^ key) for item, count in rows)
    return data + SLOT.pack(0, key) * (slots - len(rows))


def rows_at(machine, address, slots, key):
    return [(item, encoded ^ key)
            for item, encoded in SLOT.iter_unpack(machine.read(address, slots * SLOT.size)) if item]
