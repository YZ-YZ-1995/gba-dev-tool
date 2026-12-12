"""Exercise next36 Mega selection, switching, and field restoration in mGBA."""

from pathlib import Path
import struct

from mega_battle_fixture import mega_cpu
from test_native_mega_feraligatr_mgba import INPUT, PARTY, pulse, snapshot

from test_native_revival_blessing import call, put

STATE = Path(__file__).resolve().parents[3] / 'artifacts/emulator/geometry-night-warp-1/after.state'
CONFIRM, TOGGLE_MEGA = 8, 3
KEY_STONE, BACKUP, OPPONENT = 120, 27, 129
PARTY_SIZE = 100

GET_MON_DATA, SET_MON_DATA = 0x0806A518, 0x0806ACAC


def await_frames(session, predicate, frames, step, *, advance=False):
    for frame in range(frames):
        if predicate():
            return
        session.run(1, (CONFIRM,) if advance and frame % 60 < 4 else ())
    raise AssertionError((step, snapshot(session)))


def gift(session, species, level, item=0):
    command = b'\x79' + struct.pack('<HBHIIB', species, level, item, 0, 0, 0) + b'\x02'
    session.inject_script(command)
    session.run(25)


def party_cpu(payload, party, species, stone):
    cpu, _ = mega_cpu(payload, species, stone)
    cpu.mem_write(PARTY, party)
    put(cpu, 0x02022FEC, 0)
    return cpu


def open_move_menu(session):
    for _ in range(4):
        pulse(session, CONFIRM, 35)
        if session.read(INPUT, 1) == b'\x14':
            return
    raise AssertionError(('move selection', snapshot(session)))


def assert_party_unchanged(session, original):
    party = session.read(PARTY, PARTY_SIZE)
    # Move PP and current HP are the only fields expected to change before the KO.
    assert party[:52] == original[:52] and party[56:86] == original[56:86]
    assert party[88:] == original[88:], (party.hex(), original.hex())
