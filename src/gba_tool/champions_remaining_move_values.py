"""Apply verified Champions changes to existing move records."""

import hashlib

from .champions_move_balance import SOURCE, SOURCE_SHA256
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ROWS = (
    (74, '生长', 'type', 0, 12),
    (152, '蟹钳锤', 'accuracy', 90, 95),
    (762, '捕兽夹', 'type', 12, 8),
)

# Official December 2 balance notice: https://news.pokemon-home.com/en/page/877.html
DECEMBER_ROWS = (
    (103, '刺耳声', 'accuracy', 85, 100),
    (157, '岩崩', 'accuracy', 90, 95),
    (157, '岩崩', 'chance', 30, 20),
    (211, '钢翼', 'accuracy', 90, 100),
    (319, '金属音', 'accuracy', 85, 100),
    (524, '冰息', 'accuracy', 90, 100),
)


def install(project):
    if (project.rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256):
        raise RomError('Champions move values require the verified ROM and pinned move data')
    return _update(project, ROWS, 'Apply remaining Champions move values')


def install_december(project):
    if project.rom.sha256 != VERIFIED_SHA256:
        raise RomError('December Champions move values require the verified ROM')
    return _update(project, DECEMBER_ROWS, 'Apply the announced December Champions move values')


def _update(project, rows, label):
    for ident, name, field, before, _ in rows:
        row = project.adapter.get_record('moves', ident)
        if row['name'].strip() != name or row[field] != before:
            raise RomError(f'Existing move identity or value differs: {name} {field}')
    with project.rom.transaction(label):
        for ident, _, field, _, after in rows:
            project.adapter.update_record('moves', ident, {field: after})
        for ident, name, field, _, after in rows:
            row = project.adapter.get_record('moves', ident)
            if row['name'].strip() != name or row[field] != after:
                raise RomError(f'Champions move readback differs: {name} {field}')
    return len(rows)
