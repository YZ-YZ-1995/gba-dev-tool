"""Check native next103 Mega routes and exercise the three images in mGBA."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from release_tools import write_json
from build_next102_permanent_mega import MEGA_TARGETS as LEGACY_MEGA_TARGETS
from gba_tool.adapters import decode_text
from gba_tool.native_tatsugiri_pose import POSES, SPECIES as TATSUGIRI, STORAGE, TAG
from research_ue56_warp import Session
from test_compact_item_save_mgba import flash_bytes, inventory, latest_complete
from test_mega_profile_art_mgba import ordinary_assets
from test_native_mega_feraligatr_mgba import MONS, PARTY, choosing, halfword, pulse, snapshot
from test_next36_mega_mgba import TOGGLE_MEGA, await_frames, open_move_menu
from test_next37_ability_update_mgba import write
from test_next42_kubfu_mgba import CANCEL, CONFIRM, SOUTH, await_scene, boot_flash, field_ready, idle, position
from test_next90_terastal_selection_mgba import modes
from test_next97_mega_abilities_mgba import (
    DEFENSE, HEATRAN, NEUTRAL_STAGE, RECORDED_ABILITY, SP_ATTACK, SPLASH, WATER_GUN,
    play_turn, stage, start_heatran,
)
from test_next102_permanent_mega_mgba import (
    ARCHIVE, ARCHIVE_SHA, GARCHOMP, MEGA_GARCHOMP, SAND_ATTACK,
    _battle, _classic, _leave, _prepare, _record, _remove_held_stone, _save, _stats,
)
from test_ogerpon_mask_summary_mgba import MAIN
from test_ogerpon_mask_art_mgba import DISPLAY_NAMES, visible
from test_oinkologne_pc_mgba import BOX_SIZE, PC_MAIN, STORAGE_PTR, open_pc
from test_zero_to_hero_mgba import RIGHT


RAICHU = 26
NEW_SPECIES = tuple(range(1320, 1367))
GBA_BASE = 0x08000000
POKEDEX = 0x6D448
EVOLUTIONS = 0x1D0020C
ABILITY_TABLE = 0x1D73A50
BASE_STATS = 0x1BC
SPECIES_NAMES = 0x144
ICON_TABLE = 0x138
FRONT, BACK, NORMAL, SHINY = 0x128, 0x12C, 0x130, 0x134
TYPE_AND_STAT_BYTES = 8
DEX_ENTRY_BYTES = 2


def _table(image, pointer, stride, count):
    offset = struct.unpack_from('<I', image, pointer)[0] - GBA_BASE
    assert 0 <= offset and offset + stride * count <= len(image), (hex(pointer), hex(offset), count)
    return memoryview(image)[offset:offset + stride * count]


def _manifest_rows(document):
    rows = tuple(document['forms'])
    assert tuple(sorted(row['species'] for row in rows)) == NEW_SPECIES, 'Mega identities must be unique and complete'
    assert len({(row['base_species'], row['stone']) for row in rows}) == len(rows)
    assert all(row['base_species'] < NEW_SPECIES[0] for row in rows)
    return rows


def _evolution_row(table, species):
    return tuple(struct.iter_unpack('<4H', table[species * 40:(species + 1) * 40]))


def verify_tables(image, forms, *, permanent):
    """Independently read all converted identities from the live ROM tables."""
    count = NEW_SPECIES[-1] + 1
    assert len(image) == 0x2000000
    assert image[0xBD] == (-sum(image[0xA0:0xBD]) - 0x19) & 255
    assert struct.unpack_from('<I', image, EVOLUTIONS + 4)[0] == count
    evolutions = _table(image, EVOLUTIONS, 40, count)
    stats = _table(image, BASE_STATS, 28, count)
    abilities = _table(image, ABILITY_TABLE, 6, count)
    names = _table(image, SPECIES_NAMES, 11, count)
    dex = _table(image, POKEDEX, DEX_ENTRY_BYTES, count - 1)
    item_table = _table(image, 0xD7490, 44, max(form['stone'] for form in forms) + 1)
    art = [(pointer, stride, _table(image, pointer, stride, count)) for pointer, stride in
           ((FRONT, 8), (BACK, 8), (NORMAL, 8), (SHINY, 8), (ICON_TABLE, 4))]
    by_stone = {}
    for form in forms:
        by_stone.setdefault(form['stone'], set()).add(form['species'])
    for target in sorted(LEGACY_MEGA_TARGETS | {252, 942, 943}):
        reversion, = [row for row in _evolution_row(evolutions, target) if row[0] == 0xFF]
        assert reversion[1] == int(permanent and target in LEGACY_MEGA_TARGETS), (target, reversion)
    cases = []
    for form in forms:
        species, base, stone = (form[field] for field in ('species', 'base_species', 'stone'))
        routes = _evolution_row(evolutions, base)
        forward = [slot for slot, (method, param, target, _) in enumerate(routes)
                   if (method, param, target) == (0xFB, stone, species)]
        assert len(forward) == 1, (base, stone, species, routes)
        if form['route_slot'] is not None and form['route_slot'] >= 0:
            assert forward == [form['route_slot']], (base, species, forward, form['route_slot'])
        assert not any((method, param, target) == (0xFB, stone, base) for method, param, target, _ in routes)
        revert = [row for row in _evolution_row(evolutions, species) if row[0] == 0xFF]
        assert revert == [(0xFF, int(permanent), base, 0)], (species, revert)
        assert bytes(stats[species * 28:species * 28 + TYPE_AND_STAT_BYTES]) == bytes(form['stats']), species
        assert struct.unpack_from('<3H', abilities, species * 6) == (form['ability'],) * 3, species
        national = struct.unpack_from('<H', dex, (species - 1) * DEX_ENTRY_BYTES)[0]
        assert national == form['national_dex'] == struct.unpack_from('<H', dex, (base - 1) * DEX_ENTRY_BYTES)[0], species
        name = decode_text(bytes(names[species * 11:(species + 1) * 11]))
        assert name == form['name'], (species, name)
        assert item_table[stone * 44 + 18] == 139
        assert struct.unpack_from('<I', item_table, stone * 44 + 40)[0] in by_stone[stone], stone
        for pointer, stride, table in art:
            address = struct.unpack_from('<I', table, species * stride)[0]
            if pointer == ICON_TABLE and address >> 25 == 6:
                assert image[address & 0x1FFFFFF] == 0x10, (species, hex(address))
            else:
                assert GBA_BASE <= address < GBA_BASE + len(image), (species, hex(pointer), hex(address))
            if pointer in (NORMAL, SHINY):
                assert address == form['art']['normal' if pointer == NORMAL else 'shiny'], (species, hex(address))
        cases.append({'species': species, 'source': base, 'stone': stone, 'forward_slot': forward[0],
                      'returns_to': base, 'reversion_parameter': revert[0][1], 'dex': national,
                      'ability': form['ability'], 'name': name})
    return cases


def _sample_cases(forms):
    raichu = sorted((row for row in forms if row['base_species'] == RAICHU), key=lambda row: row['stone'])
    tatsugiri, = [row for row in forms if row['base_species'] == TATSUGIRI]
    heatran, = [row for row in forms if row['base_species'] == HEATRAN]
    assert [row['stone'] for row in raichu] == [805, 806]
    assert [row['ability'] for row in raichu] == [164, 99]
    assert tatsugiri['ability'] == 332 and heatran['ability'] == 195
    for label, row in zip(('raichu-x', 'raichu-y'), raichu, strict=True):
        yield label, row, 0, 113
    for pose, tag in zip(POSES, (0, TAG + 1, TAG + 2), strict=True):
        yield f'tatsugiri-{pose}', tatsugiri, tag, 150
    yield 'heatran', heatran, 0, 43
    garchomp_z, = [row for row in forms if row['base_species'] == GARCHOMP]
    yield 'garchomp-z', garchomp_z, 0, SAND_ATTACK


def _identity(raw):
    # Native gifted party records leave the optional checksum word at zero.
    # Validate their actual save format through the subsequent native Flash load.
    pid, trainer = struct.unpack_from('<II', raw)
    species, item, experience = struct.unpack_from('<HHI', raw, 32)
    assert species and raw[19] & 3 == 2, (species, raw[19])
    return {'species': species, 'item': item, 'experience': experience, 'pid': pid, 'trainer': trainer,
            'name': decode_text(raw[8:18]), 'tag': struct.unpack_from('<H', raw, STORAGE)[0],
            'moves': list(struct.unpack_from('<4H', raw, 44)), 'pps': list(raw[52:56])}


def _write_pose(game, tag):
    record = bytearray(_record(game, 0))
    struct.pack_into('<H', record, STORAGE, tag)
    struct.pack_into('<H', record, 28, sum(struct.unpack_from('<24H', record, 32)) & 0xFFFF)
    write(game, PARTY, bytes(record))


def _trigger(game, form, status_move):
    # Fixtures naturally learn the status move so the engine approves it again
    # after a real Flash reload.
    moves = struct.unpack('<4H', game.read(MONS + 12, 8))
    assert status_move in moves, (status_move, moves)
    slot = moves.index(status_move)
    open_move_menu(game)
    pulse(game, TOGGLE_MEGA)
    assert modes(game) == 4, snapshot(game)
    if slot & 1:
        pulse(game, RIGHT)
    if slot & 2:
        pulse(game, SOUTH)
    pulse(game, CONFIRM, 1)
    await_frames(game, lambda: choosing(game), 6500, 'action after confirmed Mega', advance=True)
    game.run(40)
    active = snapshot(game)
    assert active['party_species'] == active['stats'][0] == form['species'], active
    assert active['ability'] == form['ability'] and active['types'] == list(form['stats'][6:8]), active
    assert tuple(active['stats'][1:]) == _stats(_record(game, 0)), active
    return active


def _battle_art(game, species):
    oracle = dict(zip(DISPLAY_NAMES, ordinary_assets(game.payload, species), strict=True))
    matches = visible(game, oracle, {'back'})
    return matches['back']


def _case(game, flash, form, tag, status_move, *, permanent):
    initial, backup = _prepare(game, flash, species=form['base_species'], stone=form['stone'])
    if tag:
        _write_pose(game, tag)
        initial = _record(game, 0)
    original = _identity(initial)
    assert original['tag'] == tag
    before = _battle(game)
    assert before['party_species'] == before['stats'][0] == form['base_species'], before
    evolved = _trigger(game, form, status_move)
    picture = _battle_art(game, form['species'])
    transformed = _identity(_record(game, 0))
    assert transformed['pid'] == original['pid'] and transformed['tag'] == tag, transformed
    assert transformed['item'] == form['stone'] and transformed['moves'] == original['moves']
    if form['base_species'] == TATSUGIRI:
        assert stage(game, SP_ATTACK) == NEUTRAL_STAGE + 1
        assert halfword(game, RECORDED_ABILITY) == form['ability']
    _leave(game)
    returned = _record(game, 0)
    after = _identity(returned)
    assert _record(game, 1) == backup
    assert after['species'] == (form['species'] if permanent else form['base_species']), after
    assert after['pid'] == transformed['pid'] and after['tag'] == tag and after['item'] == form['stone'], after
    assert _stats(returned) == (tuple(evolved['party_stats']) if permanent else _stats(initial)), after
    return {'before': before, 'transformed': evolved, 'field': after, 'pose_tag': tag, 'battle_picture': picture}


def _water_compaction_control(game, form):
    before = start_heatran(game, HEATRAN, form['stone'], 35, 0, SPLASH, 15, WATER_GUN)
    assert before['stats'][0] == HEATRAN and stage(game, DEFENSE) == NEUTRAL_STAGE
    # This fixture uses an opponent that stays in its ordinary form and waits
    # for the native battle script to actually execute Water Gun.
    after = play_turn(game, mega=True, foe_move=WATER_GUN)
    defense = stage(game, DEFENSE)
    assert after['stats'][0] == form['species'] and after['ability'] == form['ability']
    assert defense == NEUTRAL_STAGE + 2 and before['hp'][0] > after['hp'][0]
    return {'species': form['species'], 'ability': form['ability'], 'damage': before['hp'][0] - after['hp'][0],
            'defense_stage_change': defense - NEUTRAL_STAGE, 'actual_enemy_move': WATER_GUN}


def _primal_control(game, flash):
    groudon, primal, red_orb = 405, 943, 345
    original, backup = _prepare(game, flash, species=groudon, stone=red_orb)
    active = _battle(game)
    assert active['party_species'] == active['stats'][0] == primal, active
    _leave(game)
    after = _record(game, 0)
    identity = _identity(after)
    assert identity['species'] == groudon and identity['item'] == red_orb
    assert _stats(after) == _stats(original) and _record(game, 1) == backup
    return {'battle_species': primal, 'field_species': groudon}


def _pc_round_trip(game, record):
    # Keep the archived save intact. The disposable emulator uses one cleared
    # fixture slot so the real deposit and withdrawal menus need no long scroll.
    storage = game.word(STORAGE_PTR)
    target = storage + 4
    write(game, storage, b'\0')
    write(game, target, bytes(BOX_SIZE))
    open_pc(game, mode=1)
    for _ in range(5):
        pulse(game, CONFIRM, 130)
        if any(game.read(target, BOX_SIZE)):
            break
    boxed = game.read(target, BOX_SIZE)
    assert (boxed[:52] == record[:52] and boxed[56:] == record[56:BOX_SIZE]
            and all(after >= before for before, after in zip(record[52:56], boxed[52:56], strict=True))), (
        'native box deposit changed more than the normal PP restoration'
    )
    for _ in range(5):
        if game.word(MAIN) != PC_MAIN and idle(game):
            break
        pulse(game, CANCEL, 150)
    await_scene(game, lambda: field_ready(game) and idle(game), 1200, 'return from deposit menu')
    open_pc(game)
    for _ in range(6):
        pulse(game, CONFIRM, 100)
        if not any(game.read(target, BOX_SIZE)):
            break
    assert not any(game.read(target, BOX_SIZE)), 'the native withdraw menu left the Mega in the box'
    before, after = _identity(record), _identity(_record(game, 1))
    before.pop('pps')
    after.pop('pps')
    assert before == after, 'native box withdrawal changed the Mega identity'
    assert _stats(_record(game, 1)) == _stats(record), 'box withdrawal lost the Mega stats'
    return {'placed_and_withdrawn': True, 'species': after['species'], 'tag': after['tag']}


def _continue_permanent(game, flash, form):
    _remove_held_stone(game, stone=form['stone'])
    retained, other = _record(game, 0), _record(game, 1)
    identity = _identity(retained)
    assert identity['species'] == form['species'] and identity['item'] == 0
    checkpoint, expected_inventory = position(game), inventory(game)
    saved = _save(game, latest_complete(flash)[0])
    return retained, other, checkpoint, expected_inventory, saved


def _cold_permanent(game, form, saved_state):
    retained, other, checkpoint, expected_inventory, flash = saved_state
    boot_flash(game, flash)
    assert flash_bytes(game) == flash and position(game) == checkpoint
    assert _record(game, 0) == retained and _record(game, 1) == other
    assert inventory(game) == expected_inventory
    second = _battle(game)
    assert second['party_species'] == second['stats'][0] == form['species'] and second['item'] == 0, second
    assert second['ability'] == form['ability'] and second['types'] == list(form['stats'][6:8]), second
    _leave(game)
    assert _identity(_record(game, 0)) == _identity(retained) and _record(game, 1) == other
    return {'saved_counter': latest_complete(flash)[0], 'cold_record': _identity(retained),
            'next_battle': second, 'pc': _pc_round_trip(game, retained)}


def verify(image, digest, document, edition, *, archive=ARCHIVE, archive_sha=ARCHIVE_SHA, structure_only=False):
    image, archive = Path(image), Path(archive)
    payload, source = image.read_bytes(), archive.read_bytes()
    assert sha256(payload).hexdigest() == digest and sha256(source).hexdigest() == archive_sha
    forms = _manifest_rows(document)
    permanent = edition == 'permanent'
    tables = verify_tables(payload, forms, permanent=permanent)
    result = {'status': 'pass', 'edition': edition, 'rom_sha256': digest, 'archive_sha256': archive_sha,
              'validated_routes': tables, 'structure_only': structure_only}
    if structure_only:
        return result

    flash = source[:0x20000]
    cases = {}
    result.update({'emulator': 'mGBA libretro', 'battles': cases})
    with TemporaryDirectory(prefix=f'next103-{edition}-') as folder:
        folder = Path(folder)
        fixture = folder / 'candidate.gba'
        fixture.write_bytes(payload)
        game = Session(fixture, folder)
        try:
            result['legacy_mega'] = _classic(game, flash, MEGA_GARCHOMP if permanent else GARCHOMP)
        finally:
            game.close()
        if permanent:
            game = Session(fixture, folder)
            try:
                result['primal_control'] = _primal_control(game, flash)
            finally:
                game.close()
        for label, form, tag, status_move in _sample_cases(forms):
            game = Session(fixture, folder)
            try:
                cases[label] = _case(game, flash, form, tag, status_move, permanent=permanent)
                saved_state = (_continue_permanent(game, flash, form)
                               if permanent and label in ('raichu-y', 'tatsugiri-stretchy') else None)
            finally:
                game.close()
            if saved_state is not None:
                game = Session(fixture, folder)
                try:
                    cases[label]['persistence'] = _cold_permanent(game, form, saved_state)
                finally:
                    game.close()
        game = Session(fixture, folder)
        try:
            heatran, = [form for form in forms if form['base_species'] == HEATRAN]
            result['water_compaction'] = _water_compaction_control(game, heatran)
        finally:
            game.close()
        if edition != 'standard':
            from verify_next103_modifier import verify_modifier

            portraits = tuple(form['species'] for label, form, _, _ in _sample_cases(forms)
                              if label in ('raichu-x', 'raichu-y', 'tatsugiri-curly'))
            result['modifier'] = verify_modifier(fixture, archive=archive, archive_sha=archive_sha, species=portraits)
            assert result['modifier']['rom_sha256'] == digest
    assert image.read_bytes() == payload and archive.read_bytes() == source
    result['archive_unchanged'] = True
    return result


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--edition', choices=('standard', 'modifier', 'permanent'), required=True)
    parser.add_argument('--archive', type=Path, default=ARCHIVE)
    parser.add_argument('--archive-sha', default=ARCHIVE_SHA)
    parser.add_argument('--structure-only', action='store_true')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    report = verify(args.rom, args.sha256, json.loads(args.manifest.read_bytes()), args.edition,
                    archive=args.archive, archive_sha=args.archive_sha, structure_only=args.structure_only)
    if args.report:
        write_json(args.report, report)
    print(json.dumps(report, ensure_ascii=True))
