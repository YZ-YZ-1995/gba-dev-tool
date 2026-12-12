"""Add four SV level-up moves while preserving every previous level-up entry."""
import hashlib
import json
import struct

from . import gen9, gen9_learnsets
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

# Species, source symbol, move ID, source symbol, level, old list, new list.
ROWS = (
    (106, 'HITMONLEE', 940, 'MOVE_AXE_KICK', 50, 0x1d84b92, 0x1d74324),
    (128, 'TAUROS', 960, 'MOVE_RAGING_BULL', 35, 0x1d84754, 0x1d74364),
    (228, 'HOUNDOUR', 981, 'MOVE_COMEUPPANCE', 37, 0x1d8334d, 0x1d74394),
    (483, 'HONCHKROW', 981, 'MOVE_COMEUPPANCE', 65, 0x1d80c7a, 0x1568f88),
)


def _source_rows(rom, at):
    rows = []
    for i in range(128):
        loc = at + 3*i
        move = struct.unpack_from('<H', rom.source, loc)[0]
        if move == 65535 or (move == 0 and rom.source[loc+2] == 255):
            return rows
        if not 1 <= move < 938:
            raise RomError(f'Invalid original level move at {loc:X}')
        rows.append((move, rom.source[loc+2]))
    raise RomError('Original level-up list has no terminator')


def _payload(rom, spec):
    _, _, move, _, level, old, _ = spec
    rows = _source_rows(rom, old)
    if any(known == move for known, _ in rows):
        raise RomError('Original level list unexpectedly contains the new move')
    at = next((i for i, (_, old_level) in enumerate(rows) if old_level > level), len(rows))
    rows.insert(at, (move, level))
    return b''.join(struct.pack('<HB', *row) for row in rows) + b'\x00\x00\xff'


def _evidence():
    pinned = json.loads(gen9_learnsets._checked(gen9_learnsets.LEARNSETS_PATH,
                                                gen9_learnsets.LEARNSETS_SHA256))
    path = 'tools/learnset_helpers/porymoves_files/sv.json'
    sv = json.loads(gen9_learnsets._checked(gen9_learnsets.ROOT/'references/ue56-upstream'/path,
                                            pinned['source_sha256'][path]))
    moves = gen9.load_pack()['moves']
    for _, species, move, symbol, level, _, _ in ROWS:
        if (moves[move - 938]['source_symbol'] != symbol
                or [row for row in sv[species]['LevelMoves'] if row['Move'] == symbol]
                != [{'Level': level, 'Move': symbol}]):
            raise RomError(f'Pinned SV identity or learning level differs for {species}')


def approved_references(rom, adapter):
    if rom.sha256 != VERIFIED_SHA256 or adapter.species_count < 1200:
        return {}
    table = adapter.species_offset('level_up')
    approved = {}
    for spec in ROWS:
        species, _, _, _, _, _, target = spec
        payload = _payload(rom, spec)
        cell = table + 4*species
        if (rom.pointer(cell) != target or (target, target+len(payload)) not in rom.allocations
                or rom.read(target, len(payload)) != payload):
            return {}
        approved[cell] = GBA_BASE + target
    return approved


def validate(project):
    try:
        rom, adapter = project.rom, project.adapter
        table = adapter.species_offset('level_up')
        pointers = [rom.pointer(table + 4*spec[0]) for spec in ROWS]
        if pointers == [spec[5] for spec in ROWS]:
            return []
        if len(approved_references(rom, adapter)) != len(ROWS):
            raise RomError('Batch level-up lists, pointers or allocations differ')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Legacy batch level-up: ' + str(error)}]


def install(project, expected_working_sha256):
    rom, adapter = project.rom, project.adapter
    if rom.sha256 != VERIFIED_SHA256 or hashlib.sha256(rom.data).hexdigest() != expected_working_sha256:
        raise RomError('Batch level-up requires the reviewed ROM state')
    _evidence()
    table = adapter.species_offset('level_up')
    before = rom.read(table, 1200*4)
    for spec in ROWS:
        species, _, _, _, _, old, target = spec
        cell = table + 4*species
        original = _source_rows(rom, old)
        actual = adapter.get_record('level_up', species)['moves']
        if (rom.pointer(cell) != old or actual != [{'move': move, 'level': level} for move, level in original]
                or rom.read(target, len(_payload(rom, spec))) != b'\xff'*len(_payload(rom, spec))):
            raise RomError(f'Original level-up record or destination differs for {species}')
    with rom.transaction('Add four SV level-up moves to legacy species'):
        for spec in ROWS:
            species, _, _, _, _, _, target = spec
            payload = _payload(rom, spec)
            rom.allocate(len(payload), at=target)
            rom.write(target, payload)
            rom.write_pointer(table + 4*species, target)
        expected = bytearray(before)
        for species, _, _, _, _, _, target in ROWS:
            struct.pack_into('<I', expected, species*4, GBA_BASE + target)
        if rom.read(table, len(before)) != expected or validate(project):
            raise RomError('Batch changed an unrelated level-up pointer or failed readback')
    return {'species': len(ROWS), 'assignments': len(ROWS)}
