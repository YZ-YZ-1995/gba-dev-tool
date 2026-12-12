"""Catch each encounter and verify that real native Pokédex data closes it."""

import struct

from test_next42_kubfu_mgba import CANCEL, CONFIRM, ENEMY, PARTY_COUNT, RIGHT, SOUTH, STATE, await_scene, choosing, field_ready, flag, idle, position, text_pointer
from test_native_mega_feraligatr_mgba import INPUT, PARTY, halfword, pulse
from research_ue56_grass import native_fields

from gba_tool import native_dex_encounters as feature, native_dex_legacy_flags as dex


def caught(game, site, *, seen=False):
    saveblock = game.word(dex.SB2_POINTER)
    if game.word(saveblock + dex.SIGNATURE) != dex.MAGIC:
        return False
    count = site.dex - 906
    offset = (dex.SEEN if seen else dex.CAUGHT) + count // 8
    return bool(game.read(saveblock + offset, 1)[0] & (1 << (count % 8)))


def prompt(payload, site):
    def ptr(at):
        return struct.unpack_from('<I', payload, at)[0] - 0x08000000

    event = ptr(site.field)
    record = ptr(event + 16) + 12 * (payload[event + 3] - 1)
    return ptr(ptr(record + 8) + feature.PROMPT_OPERAND) + 0x08000000


def warp(game, site):
    x, y, _ = site.approach
    game.inject_script(b'\x39' + struct.pack('<BBBHH', *site.map_id, 255, x, y) + b'\x02')
    game.run(220)
    assert position(game) == (x, y, *site.map_id) and idle(game), game.status()


def show(game, site):
    x, y, facing = site.approach
    assert position(game) == (x, y, *site.map_id)
    pulse(game, facing, 20)
    assert position(game) == (x, y, *site.map_id)
    pulse(game, CONFIRM, 65)


def game_clear(game):
    game.inject_script(struct.pack('<BHB', 0x29, feature.GAME_CLEAR, 2))
    game.run(25)
    assert flag(game, feature.GAME_CLEAR)


def site_battle(game, site, message):
    show(game, site)
    assert text_pointer(game) == message and not caught(game, site), game.status()
    game.run(200)
    await_scene(game, lambda: choosing(game), 5200, f'{site.name} action selection', period=65)
    wild = native_fields(game.payload, game.read(ENEMY, 100))
    assert (wild['species'], wild['level']) == (site.species, site.level)
    return wild


def catch(game, site):
    game.run(120)
    for key, delay in ((RIGHT, 25), (CONFIRM, 110)):
        pulse(game, key, delay)
    assert game.read(INPUT, 1) == b'\x15'
    for key, delay in ((RIGHT, 60), (CONFIRM, 50), (CONFIRM, 320)):
        pulse(game, key, delay)
    assert halfword(game, 0x02024208) == 1
    await_scene(game, lambda: field_ready(game) and idle(game), 7500, f'captured {site.name}', period=70)
    assert game.read(PARTY_COUNT, 1) == b'\x02'
    member = native_fields(game.payload, game.read(PARTY + 100, 100))
    assert (member['species'], member['level']) == (site.species, site.level)
    assert caught(game, site)
    return member


def suppress(game, site, message):
    show(game, site)
    assert idle(game) and text_pointer(game) != message, game.status()


def fixture(game):
    game.restore(STATE.read_bytes())
    game.run(3)
    game.inject_script(b'\x79' + struct.pack('<HBHIIB', 25, 100, 0, 0, 0, 0) + b'\x02')
    game.run(25)
    game.inject_script(b'\x44\x01\x00\x01\x00\x02')
    game.run(25)
    # The original New Mauville door may already be unlocked in a real save.
    game.inject_script(struct.pack('<BHHB', 0x16, 0x40BA, 1, 2))
    game.run(25)


def test_one(game, site, *, flee):
    fixture(game)
    warp(game, site)
    message = prompt(game.payload, site)
    assert not flag(game, feature.GAME_CLEAR) and not caught(game, site)
    suppress(game, site, message)
    game_clear(game)
    show(game, site)
    assert text_pointer(game) == message
    game.run(200)
    await_scene(game, lambda: idle(game), 800, 'declined postgame encounter', key=CANCEL)
    assert not caught(game, site)
    if flee:
        site_battle(game, site, message)
        game.run(120)
        for key in (RIGHT, SOUTH, CONFIRM):
            pulse(game, key, 28)
        await_scene(game, lambda: field_ready(game) and idle(game), 5200, 'fled postgame encounter')
        assert not caught(game, site)
    seen_before_capture = caught(game, site, seen=True)
    wild = site_battle(game, site, message)
    member = catch(game, site)
    suppress(game, site, message)
    return {'species': site.species, 'dex': site.dex, 'map': site.map_id, 'position': site.position,
            'wild': wild, 'captured': member, 'closed_after_natural_capture': True,
            'flee_reopened': flee, 'seen_before_capture': seen_before_capture}
