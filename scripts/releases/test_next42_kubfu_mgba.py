"""Read the original sign, catch Kubfu, and replay the real Flash save."""

import ctypes

import struct

from release_tools import ROOT
from test_native_mega_feraligatr_mgba import PARTY, choosing, pulse
from test_native_mega_meganium_mgba import field_ready

STATE = ROOT / 'artifacts/emulator/geometry-night-warp-1/after.state'
SAVE_1, SAVE_2 = 0x03005D8C, 0x03005D90
KEY_OFFSET = 0xAC
FLAGS = 0x1270
ENEMY = 0x02024744
PARTY_COUNT = 0x020244E9
NORTH, SOUTH, RIGHT, CONFIRM, CANCEL, START = 4, 5, 7, 8, 0, 3


def position(session):
    return struct.unpack('<HHBB', session.read(session.word(SAVE_1), 6))


def flag(session, index):
    return session.read(session.word(SAVE_1) + FLAGS + index // 8, 1)[0] >> (index % 8) & 1


def idle(session):
    status = session.status()
    return status['context_mode'] == 0 and status['script_status'] == 2 and status['context2_enabled'] == 0


def text_pointer(session):
    return int.from_bytes(bytes.fromhex(session.status()['context_data'])[:4], 'little')


def await_scene(session, condition, limit, description, *, key=CONFIRM, period=45):
    for frame in range(limit):
        if condition():
            return
        session.run(1, (key,) if frame % period < 4 else ())
    raise AssertionError((description, position(session), session.status()))


def save(session):
    pointer, size = session.core.retro_get_memory_data(0), session.core.retro_get_memory_size(0)
    assert size == 0x20000 and pointer
    original = ctypes.string_at(pointer, size)
    for key, hold, delay in ((START, 12, 180), (SOUTH, 8, 20), (SOUTH, 8, 20),
                             (CONFIRM, 12, 180), (CONFIRM, 12, 180), (CONFIRM, 12, 900)):
        session.run(hold, (key,))
        session.run(delay)
    saved = ctypes.string_at(pointer, size)
    assert saved != original, session.status()
    return saved


def boot_flash(session, data):
    pointer = session.core.retro_get_memory_data(0)
    assert session.core.retro_get_memory_size(0) == len(data) == 0x20000 and pointer
    ctypes.memmove(pointer, data, len(data))
    session.run(1800)
    for key, hold, delay in ((START, 20, 300), (START, 12, 300), (START, 12, 300), (CONFIRM, 12, 600)):
        session.run(hold, (key,))
        session.run(delay)
    assert field_ready(session) and idle(session), session.status()
