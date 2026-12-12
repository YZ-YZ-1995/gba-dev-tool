"""Replay the actual Flash Fire and Stalwart battles in isolated mGBA sessions."""

import ctypes

import struct

from research_ue56_warp import Session
from test_native_mega_feraligatr_mgba import MONS, PARTY, choosing, snapshot
from test_native_revival_blessing import call, put
from test_next36_mega_mgba import GET_MON_DATA, SET_MON_DATA, STATE, await_frames, gift, party_cpu

HOUNDOOM, MEGA_HOUNDOOM, STONE, DURALUDON, SNORLAX = 229, 921, 323, 1186, 143

OPPONENT, SUBSTITUTE_HP, BATTLE_RESOURCES = MONS+88, 0x020242E2, 0x020244A8


def write(session, at, data):
    ctypes.memmove(session.locate(at, len(data)), data, len(data))


def battle(session, species, stone, level, ability_slot, attack, foe_level, foe_move):
    session.restore(STATE.read_bytes())
    session.frame = 0
    session.run(3)
    gift(session, species, level, stone)
    gift(session, 25, 15)
    cpu = party_cpu(session.payload, session.read(PARTY, 100), species, stone)
    field_value = 0x0203C000
    fields = [(46, ability_slot)]
    for i in range(4):
        fields.extend(((13+i, attack), (17+i, 30)))
    for field, value in fields:
        put(cpu, field_value, value)
        call(cpu, SET_MON_DATA, PARTY, field, field_value)
        assert call(cpu, GET_MON_DATA, PARTY, field, 0) == value
    write(session, PARTY, bytes(cpu.mem_read(PARTY, 100)))
    if stone:
        session.inject_script(b'\x44'+struct.pack('<HH', 120, 1)+b'\x02')
        session.run(25)
    session.inject_script(b'\xb6'+struct.pack('<HBH', SNORLAX, foe_level, 0)+b'\xb7\x02')
    session.run(330)
    await_frames(session, lambda: choosing(session), 2400, 'first action', advance=True)
    write(session, OPPONENT+12, struct.pack('<4H4B', *([foe_move]*4), *([32]*4)))
    return snapshot(session)
