"""Compare the actual Rare Candy menu with a battle that earns experience."""

from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[3]

STATE = ROOT / 'artifacts/emulator/geometry-night-warp-1/after.state'

BAG_ITEMS = 0x02039DD8


def start(session):
    session.restore(STATE.read_bytes())
    session.frame = 0
    session.run(3)
    # Enable the original late-game level cap in this private fixture.
    for flags in (range(0x867, 0x86B), (*range(0x86B, 0x86F), 0x864)):
        session.inject_script(b''.join(b'\x29' + struct.pack('<H', value) for value in flags) + b'\x02')
        session.run(25)
