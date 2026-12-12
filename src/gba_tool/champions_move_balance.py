"""Apply Champions move values to the verified existing move records."""

import hashlib
from pathlib import Path

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ROWS = ((163, '劈开', 'power', 70, 80),
        (273, '祈愿', 'pp', 10, 5),
        (631, '吸取力量', 'pp', 10, 5),
        (777, '流星突击', 'power', 150, 170))
SOURCE = Path(__file__).resolve().parents[2] / 'references/scarlet-violet/src_data_moves_info.h'
SOURCE_SHA256 = '31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f'


def install(project):
    if (project.rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256):
        raise RomError('Champions balance requires the verified ROM and pinned move data')
    for ident, name, field, before, _ in ROWS:
        row = project.adapter.get_record('moves', ident)
        if row['name'].strip() != name or row[field] != before:
            raise RomError('Existing move identity or value differs: ' + name)
    with project.rom.transaction('Apply Champions move balance'):
        for ident, _, field, _, after in ROWS:
            project.adapter.update_record('moves', ident, {field: after})
        for ident, name, field, _, after in ROWS:
            row = project.adapter.get_record('moves', ident)
            if row['name'].strip() != name or row[field] != after:
                raise RomError('Champions move readback differs: ' + name)
    return [{'id': ident, 'name': name, field: after} for ident, name, field, _, after in ROWS]
