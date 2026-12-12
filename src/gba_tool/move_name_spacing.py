"""Remove the legacy leading spaces from the native fixed-width move names."""

from hashlib import sha256
from struct import unpack_from

from .adapters import decode_text
from .capacity import new_id_count
from .move_addition import NAMES, _matches
from .rom import GBA_BASE, RomError, RomImage
from .rom_profiles import VERIFIED_SHA256


NEXT86_SHA256 = 'a1037c781d1c8f3e140132c9dda37fae71f75543b535ddbd2aaad05dd6383ac5'
NAME_SIZE, MOVE_COUNT = 13, 1007
FIRST, END = 745, 938


def _table(source, image):
    references = _matches(source, NAMES)
    bases = {unpack_from('<I', image, site)[0] - GBA_BASE for site in references}
    if len(references) != 57 or len(bases) != 1:
        raise RomError('Native move name references differ')
    base, = bases
    end = base + NAME_SIZE * MOVE_COUNT
    if not 0 <= base < end <= len(image):
        raise RomError('Native move name table is outside ROM')
    return base, image[base:end]


def _trim(table):
    rows = [table[at:at + NAME_SIZE] for at in range(0, len(table), NAME_SIZE)]
    if [move for move, row in enumerate(rows) if row.startswith(b'\0')] != list(range(FIRST, END)):
        raise RomError('Legacy move name prefixes differ')
    for move in range(FIRST, END):
        row = rows[move]
        end = row.find(b'\xff')
        if end <= 1 or row[1] == 0:
            raise RomError(f'Move {move} does not have a single space before a terminated name')
        trimmed = row[1:end + 1] + row[end:]
        if decode_text(trimmed) != decode_text(row)[1:]:
            raise RomError(f'Trimming move {move} would change its displayed name')
        rows[move] = trimmed
    return b''.join(rows)


def install(project):
    rom, adapter = project.rom, project.adapter
    base, table = _table(rom.source, rom.data)
    if adapter.move_count != MOVE_COUNT or adapter.move_offset('names') != base:
        raise RomError('Expanded move name table layout differs')
    trimmed = _trim(table)
    start, end = FIRST * NAME_SIZE, END * NAME_SIZE
    with rom.transaction('Remove one leading space from each affected move name'):
        rom.write(base + start, trimmed[start:end])
    return {'table_offset': base, 'first_move': FIRST, 'last_move': END - 1,
            'trimmed_names': END - FIRST, 'allocated_bytes': 0}


def verify(baseline_path, image_path, digest):
    source = (baseline_path.parent / 'project/base.gba').read_bytes()
    baseline, image = baseline_path.read_bytes(), image_path.read_bytes()
    assert sha256(source).hexdigest() == VERIFIED_SHA256
    assert sha256(baseline).hexdigest() == NEXT86_SHA256 and sha256(image).hexdigest() == digest
    assert len(source) == len(baseline) == len(image)
    assert all(938 + new_id_count(RomImage(data), 'moves') == MOVE_COUNT for data in (baseline, image))
    base, before = _table(source, baseline)
    new_base, after = _table(source, image)
    assert new_base == base and after == _trim(before)
    assert all(not decode_text(after[at:at + NAME_SIZE]).startswith(' ')
               for at in range(0, len(after), NAME_SIZE))
    return {'status': 'pass', 'rom_sha256': digest, 'baseline_sha256': NEXT86_SHA256,
            'table_offset': base, 'native_references': 57, 'names_checked': MOVE_COUNT,
            'record_width': NAME_SIZE, 'trimmed_names': END - FIRST, 'first_move': FIRST,
            'last_move': END - 1}
