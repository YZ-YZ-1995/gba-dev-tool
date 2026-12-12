"""Verify the terminal glyph of each revised line in the native mGBA menus."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool.adapters import encode_text
from gba_tool.official_move_fixes import COMEUPPANCE_TEXT, GLAIVE_TEXT
from gba_tool.official_text_fixes import ITEMS, MOVES
from research_ue56_warp import Session, rgb_frame
from test_item_icons_ui_mgba import pointer
from test_native_mega_feraligatr_mgba import choosing
from test_native_revival_blessing import call, put
from test_next36_mega_mgba import (
    GET_MON_DATA, PARTY, SET_MON_DATA, STATE, await_frames, gift, party_cpu,
)
from test_next37_ability_update_mgba import write
from test_next42_kubfu_mgba import RIGHT
from test_next87_mega_abilities import _battle_summary
from test_next91_terastal_text_mgba import _panels
from test_ogerpon_mask_summary_mgba import A, key, open_summary


MOVE_TEXT = {ids[0]: text for ids, _, text in MOVES}
MOVE_TEXT.update({949: GLAIVE_TEXT, 981: COMEUPPANCE_TEXT})


def _lines(text):
    return text.replace('{换行}', '\n').splitlines()


def _hide_terminals(image, text_locations):
    hidden = bytearray(image)
    for start, text in text_locations:
        payload = encode_text(text)
        assert image[start:start + len(payload)] == payload, (hex(start), text)
        for line in _lines(text):
            glyph = encode_text(line[-1])[:-1]
            end = start + len(encode_text(line)) - 1
            hidden[end - len(glyph):end] = encode_text(' ')[:-1] * len(glyph)
            start = end + 1
    return hidden


def _set_move(game, move, state):
    game.restore(state)
    game.frame = 0
    game.run(3)
    gift(game, 25, 15)
    cpu = party_cpu(game.payload, game.read(PARTY, 100), 25, 0)
    data = 0x0203C000
    for field, value in ((13, move), (17, 30)):
        put(cpu, data, value)
        call(cpu, SET_MON_DATA, PARTY, field, data)
    assert call(cpu, GET_MON_DATA, PARTY, 13, 0) == move
    write(game, PARTY, bytes(cpu.mem_read(PARTY, 100)))


def _move_frames(path, scratch):
    game = Session(path, scratch)
    state = STATE.read_bytes()
    frames = {}
    try:
        for move in MOVE_TEXT:
            _set_move(game, move, state)
            open_summary(game)
            for button in (RIGHT, RIGHT, A):
                key(game, button)
            frames[move, 'field'] = rgb_frame(*game.last)

            _set_move(game, move, state)
            gift(game, 27, 15)
            game.inject_script(b'\xb6' + struct.pack('<HBH', 129, 2, 0) + b'\xb7\x02')
            game.run(330)
            await_frames(game, lambda: choosing(game), 3000, 'open battle action menu', advance=True)
            game.run(40)
            _battle_summary(game)
            for button in (RIGHT, RIGHT, A):
                key(game, button)
            frames[move, 'battle'] = rgb_frame(*game.last)
        return frames
    finally:
        game.close()


def _move_proof(image, masked, scratch):
    full, short = (_move_frames(path, scratch) for path in (image, masked))
    result = {}
    for identity, frame in full.items():
        move, menu = identity
        unprinted = short[identity]
        lines = []
        for (top, bottom), text in zip(((120, 139), (139, 157)), _lines(MOVE_TEXT[move])):
            points = []
            for y in range(top, bottom):
                for x in range(84, 238):
                    offset = (y * 240 + x) * 3
                    if frame[offset:offset + 3] != unprinted[offset:offset + 3]:
                        points.append((x, y))
            assert len(points) >= (20 if text[-1] == '。' else 8), (move, menu, text, points)
            lines.append(max(x for x, _ in points))
        result.setdefault(move, {})[menu] = lines
    return result


def _item_proof(image, masked):
    distinct = tuple(ids[0] for ids, _, _ in ITEMS)
    full, short = (_panels(path, distinct) for path in (image, masked))
    result = {}
    for ids, _, text in ITEMS:
        item = ids[0]
        result[item] = {}
        for menu in ('bag', 'shop'):
            lines, missing = (frames[item][menu]['lines'] for frames in (full, short))
            assert len(lines) == len(missing) == len(_lines(text)), (item, menu, lines, missing)
            assert all(a['right'] > b['right'] and a['right'] <= 103 for a, b in zip(lines, missing)), (
                item, menu, lines, missing,
            )
            result[item][menu] = [line['right'] for line in lines]
    return result


def verify(image, digest):
    image = Path(image)
    payload = image.read_bytes()
    assert sha256(payload).hexdigest() == digest
    item_table, move_table = (pointer(payload, offset) for offset in (0xD7490, 0x1C3EFC))
    item_locations = []
    for ids, _, text in ITEMS:
        starts = {pointer(payload, item_table + item * 44 + 20) for item in ids}
        assert len(starts) == 1, (ids, starts)
        item_locations.append((starts.pop(), text))
    move_locations = [(pointer(payload, move_table + (move - 1) * 4), text)
                      for move, text in MOVE_TEXT.items()]
    with TemporaryDirectory(prefix='official-text-mgba-') as temporary:
        scratch = Path(temporary)
        masked = scratch / 'hidden-terminals.gba'
        masked.write_bytes(_hide_terminals(payload, item_locations + move_locations))
        return {'status': 'pass', 'rom_sha256': digest,
                'moves': _move_proof(image, masked, scratch),
                'items': _item_proof(image, masked)}
