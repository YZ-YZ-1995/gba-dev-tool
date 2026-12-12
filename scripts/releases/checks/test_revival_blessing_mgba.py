"""Run Revival Blessing from the real action and party menus in isolated mGBA."""

from pathlib import Path

import sys


sys.path.insert(0, 'src')

STATE = Path(__file__).resolve().parents[3] / 'artifacts/emulator/geometry-night-warp-1/after.state'
INPUT = 0x02023064

MENU_HEAP = 0x0203CEC4
MENU_CURSOR = 0x0203CED1

A, B, DOWN = 8, 0, 5


def halfword(session, at):
    return int.from_bytes(session.read(at, 2), 'little')


def byte(session, at):
    return session.read(at, 1)[0]


def pulse(session, key, *, wait=14):
    session.run(4, (key,))
    session.run(wait)
