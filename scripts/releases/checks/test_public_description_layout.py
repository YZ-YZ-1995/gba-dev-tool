"""Verify each distinct revised description in the native mGBA detail panes."""

from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from gba_tool.adapters import encode_text
from gba_tool.native_terastal_items import KEY_POCKET, KEY_SLOTS, ORDINARY_SLOTS
from research_ue56_warp import Session, rgb_frame
from test_ability_summary_text_mgba import GET_PARTY_ABILITY, X_RANGE, ROW_RANGES, extent, pixel, shape
from test_item_icons_ui_mgba import BAG, MAIN_CALLBACK, MART, assert_displayed, pointer, record, setup
from test_native_mega_feraligatr_mgba import choosing
from test_native_revival_blessing import call, put
from test_next36_mega_mgba import GET_MON_DATA, PARTY, SET_MON_DATA, STATE, await_frames, gift, party_cpu
from test_next37_ability_update_mgba import write
from test_next42_kubfu_mgba import CONFIRM, RIGHT, SOUTH, START, pulse
from test_next50_dlc_evolution_sites_mgba import inject
from test_next87_mega_abilities import _battle_summary
from test_ogerpon_mask_summary_mgba import A, DOWN, key, open_summary
from test_shop_descriptions_mgba import SCRIPT, _open_buy


PANES = {
    'moves': (range(84, 240), (range(120, 139), range(139, 157)), 237),
    'abilities': (range(X_RANGE.start, 240), ROW_RANGES, 235),
    'items': (range(2, 110), tuple(range(y, y + 13) for y in (106, 122, 138)), 103),
}


def _frame(game):
    assert game.last[1:3] == (240, 160)
    return rgb_frame(*game.last)


def _items(game, ids, fixture):
    frames = {}
    for item in ids:
        setup(game, fixture)
        inject(game, struct.pack('<BHH', 0x44, item, 1))
        pulse(game, START, 42)
        pulse(game, CONFIRM, 80)
        _, pocket = record(game.payload, item)
        slots, count = {1: (ORDINARY_SLOTS, 100), KEY_POCKET: (KEY_SLOTS, 50)}[pocket]
        listed = [ident for ident, _ in struct.iter_unpack('<HH', game.read(slots, count * 4)) if ident]
        for _ in range(pocket - 1):
            pulse(game, RIGHT, 36)
        for _ in range(listed.index(item)):
            pulse(game, SOUTH, 45)
        assert_displayed(game, item, BAG)
        frames[item, 'bag'] = _frame(game)

    for start in range(0, len(ids), 3):
        subset = ids[start:start + 3]
        setup(game, fixture)
        inventory = struct.pack('<4H', *subset, *([0] * (4 - len(subset))))
        game.inject_script(b'\x86' + struct.pack('<I', SCRIPT + 6) + b'\x02' + inventory + b'\0\x02')
        game.run(240)
        _open_buy(game)
        for index, item in enumerate(subset):
            if index:
                pulse(game, SOUTH, 45)
            assert game.word(MAIN_CALLBACK) == MART
            assert_displayed(game, item, MART)
            frames[item, 'shop'] = _frame(game)
    return frames


def _start_battle(game):
    gift(game, 27, 15)
    game.inject_script(b'\xb6' + struct.pack('<HBH', 129, 2, 0) + b'\xb7\x02')
    game.run(330)
    await_frames(game, lambda: choosing(game), 3000, 'open battle action menu', advance=True)
    game.run(40)
    _battle_summary(game)


def _party(game, ids, fixture, *, moves, species_by_ability):
    frames = {}
    for start in range(0, len(ids), 4):
        group = ids[start:start + 4]
        species = 25 if moves else species_by_ability[group[0]]
        setup(game, fixture)
        gift(game, species, 15)
        if moves:
            cpu = party_cpu(game.payload, game.read(PARTY, 100), species, 0)
            data = 0x0203C000
            for index, move in enumerate(group):
                for field, value in ((13 + index, move), (17 + index, 30)):
                    put(cpu, data, value)
                    call(cpu, SET_MON_DATA, PARTY, field, data)
                assert call(cpu, GET_MON_DATA, PARTY, 13 + index, 0) == move
            write(game, PARTY, bytes(cpu.mem_read(PARTY, 100)))
        else:
            for ident in group[1:]:
                gift(game, species_by_ability[ident], 15)
            cpu = party_cpu(game.payload, game.read(PARTY, len(group) * 100), species, 0)
            for index, ident in enumerate(group):
                assert call(cpu, GET_PARTY_ABILITY, PARTY + index * 100) == ident, (index, ident)

        checkpoint = game.state()
        for menu in ('field', 'battle'):
            if menu == 'field':
                open_summary(game)
            else:
                game.restore(checkpoint)
                game.run(3)
                _start_battle(game)
            if moves:
                for button in (RIGHT, RIGHT, A):
                    key(game, button)
            for index, ident in enumerate(group):
                if index:
                    key(game, DOWN)
                frames[ident, menu] = _frame(game)
    return frames


def _capture(path, scratch, fixture, groups, species_by_ability):
    game = Session(path, scratch)
    try:
        panels = {}
        for kind, ids in groups.items():
            if not ids:
                continue
            panels[kind] = (_items(game, ids, fixture) if kind == 'items' else
                            _party(game, ids, fixture, moves=kind == 'moves', species_by_ability=species_by_ability))
        return panels
    finally:
        game.close()


def _difference(before, after, xs, ys):
    return {(x, y) for y in ys for x in xs
            if pixel(before, x, y) != pixel(after, x, y)}


def _inputs(payload, changes):
    assert changes.keys() <= PANES.keys(), changes.keys()
    tables = {kind: pointer(payload, cell) for kind, cell in (
        ('moves', 0x1C3EFC), ('abilities', 0x1C4), ('items', 0xD7490),
    )}
    descriptions = {}
    replacements = {}
    for kind, rows in changes.items():
        by_text = {}
        for ident, source in rows.items():
            ident = int(ident)
            text = source.replace('\r\n', '\n').replace('{换行}', '\n')
            lines = text.split('\n')
            assert 1 <= len(lines) <= len(PANES[kind][1]) and all(line.strip() == line and line for line in lines), (
                kind, ident, text,
            )
            cell = tables[kind] + {'moves': (ident - 1) * 4, 'abilities': ident * 4, 'items': ident * 44 + 20}[kind]
            start = pointer(payload, cell)
            encoded = encode_text(text)
            assert payload[start:start + len(encoded)] == encoded, (kind, ident, text)
            previous = replacements.setdefault(start, lines)
            assert previous == lines, (kind, ident, previous, lines)
            by_text.setdefault(text, (ident, lines))
        descriptions[kind] = dict(by_text.values())
    return descriptions, replacements


def _variant(payload, descriptions, mode):
    result = bytearray(payload)
    for start, lines in descriptions.items():
        glyphs = [encode_text(line[-1])[:-1] for line in lines]
        if mode == 'short':
            for line, glyph in zip(lines, glyphs, strict=True):
                cursor = start + len(encode_text(line)) - 1
                result[cursor - len(glyph):cursor] = b'\0' * len(glyph)
                start = cursor + 1
        else:
            replacement = b'\xfe'.join(glyphs if mode == 'tail' else [b''] * len(lines)) + b'\xff'
            result[start:start + len(replacement)] = replacement
    return result


def verify(image, digest, changes):
    """Verify a path and digest against {kind: {entry ID: replacement text}}."""
    payload = Path(image).read_bytes()
    assert sha256(payload).hexdigest() == digest
    descriptions, replacements = _inputs(payload, changes)
    result = {'status': 'pass', 'rom_sha256': digest}
    if not replacements:
        return result
    groups = {kind: list(rows) for kind, rows in descriptions.items()}
    fixture = STATE.read_bytes()

    species_by_ability = dict(zip(groups.get('abilities', ()), range(1200, 1320)))
    assert len(species_by_ability) == len(groups.get('abilities', ()))
    patched_fixture = bytearray(payload)
    table = pointer(payload, 0xFF21CC)
    for ability, species in species_by_ability.items():
        struct.pack_into('<3H', patched_fixture, table + species * 6, *([ability] * 3))

    with TemporaryDirectory(prefix='public-description-layout-') as directory:
        scratch = Path(directory)
        captures = []
        for mode in ('full', 'short', 'tail', 'blank'):
            path = scratch / f'{mode}.gba'
            path.write_bytes(patched_fixture if mode == 'full' else _variant(patched_fixture, replacements, mode))
            captures.append(_capture(path, scratch, fixture, groups, species_by_ability))
        full, short, tail, blank = captures
        failures = []
        for kind, panels in full.items():
            xs, ys, limit = PANES[kind]
            result[kind] = {}
            for (ident, menu), frame in panels.items():
                key = ident, menu
                glyphs = []
                for index, line in enumerate(descriptions[kind][ident]):
                    ink = _difference(frame, short[kind][key], xs, ys[index])
                    reference = _difference(tail[kind][key], blank[kind][key], xs, ys[index])
                    bounds = extent(ink) if ink else None
                    if not ink or not reference or shape(ink) != shape(reference) or bounds[2] > limit:
                        failures.append((kind, ident, menu, index + 1, line, bounds))
                    glyphs.append(bounds)
                result[kind].setdefault(ident, {})[menu] = glyphs
    assert not failures, failures
    return result
