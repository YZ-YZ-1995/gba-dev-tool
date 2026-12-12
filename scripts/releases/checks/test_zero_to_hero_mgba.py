"""Switch Palafin out and back in through mGBA's original battle menus."""

import struct
import sys


sys.path.insert(0, 'src')

from gba_tool import native_zero_to_hero as hero

from test_revival_blessing_mgba import A, DOWN, INPUT, MENU_CURSOR, MENU_HEAP, STATE, byte, halfword, pulse

RIGHT = 7


def snapshot(session):
    heap = session.word(hero.BATTLE)
    return {
        'frame': session.frame,
        'menu': byte(session, INPUT),
        'menu_cursor': byte(session, MENU_CURSOR),
        'party_slot': halfword(session, hero.INDEXES),
        'hero_mask': halfword(session, heap + hero.STATE) if 0x02000000 <= heap < 0x02040000 else None,
        'stats': list(struct.unpack('<6H', session.read(hero.MONS, 12))),
        'hp': halfword(session, hero.MONS + 0x28),
        'max_hp': halfword(session, hero.MONS + 0x2C),
    }


def wait_for(session, predicate, frames, *, advance_dialog=False):
    for frame in range(frames):
        if predicate():
            return
        session.run(1, (A,) if advance_dialog and frame % 65 < 4 else ())
    raise AssertionError(f'Battle menu transition timed out: {snapshot(session)}')


def run_switch(session, expected_slot):
    pulse(session, DOWN, wait=12)
    pulse(session, A, wait=55)
    wait_for(session, lambda: session.word(MENU_HEAP) and byte(session, INPUT) == 0x16, 240)
    session.run(45)
    if byte(session, MENU_CURSOR) != 1:
        pulse(session, RIGHT, wait=20)
    assert byte(session, MENU_CURSOR) == 1, snapshot(session)
    pulse(session, A, wait=55)
    pulse(session, A, wait=110)
    wait_for(session, lambda: halfword(session, hero.INDEXES) == expected_slot
             and byte(session, INPUT) == 0x12, 1800, advance_dialog=True)
    session.run(20)
    return snapshot(session)
