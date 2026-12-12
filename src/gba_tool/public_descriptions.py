"""Read and install the reviewed Chinese descriptions for the published catalog."""

import json
from pathlib import Path

from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, TABLE_REFERENCES
from .move_addition import DESCRIPTION_REFERENCES
from .rom import RomError


LABEL = 'Official rules: localize the added catalog'
PREVIOUS = 'b65323e918fde80e31c7899d554e6c9f1a360f12169e50b8f7285096c6a6d336'
CATALOG = Path(__file__).with_name('data') / 'public_descriptions.json'
IDS = {
    'moves': set(range(938, 1007)),
    'abilities': {195, 332, *range(342, 388)},
    'items': {245, 246, *range(769, 800), *range(801, 864)},
}


def entries(rom):
    data = json.loads(CATALOG.read_text(encoding='utf-8'))
    if set(data) != set(IDS):
        raise RomError('The reviewed description catalog is incomplete')
    layouts = {
        'moves': (rom.pointer(0x148), 13, rom.pointer(DESCRIPTION_REFERENCES[0]) - 4, 4),
        'abilities': (rom.pointer(0x1C0), 13, rom.pointer(0x1C4), 4),
        'items': (rom.pointer(TABLE_REFERENCES[1]), ITEM_STRIDE, rom.pointer(TABLE_REFERENCES[1]) + 20, ITEM_STRIDE),
    }
    for kind, group in data.items():
        names, stride, descriptions, step = layouts[kind]
        seen = set()
        for row in group:
            ident, name, prior, text = (row[key] for key in ('id', 'name', 'old', 'new'))
            if ident in seen or ident not in IDS[kind]:
                raise RomError(f'Unexpected or repeated description record: {kind} {ident}')
            seen.add(ident)
            width = 14 if kind == 'items' else 13
            actual = decode_text(rom.read(names + stride * ident, width)).strip()
            lines = text.split('\n')
            max_lines = 3 if kind == 'items' else 2
            if actual != name or len(lines) > max_lines or any(not line.strip() for line in lines) or '{' in text:
                raise RomError(f'Description identity or line count differs: {kind} {ident} {name}')
            old, new = encode_text(prior), encode_text(text)
            if old == new or len(new) > 122:
                raise RomError(f'Empty or oversized description edit: {kind} {ident} {name}')
            yield kind, ident, descriptions + step * ident, old, new, text


def install(project):
    from hashlib import sha256

    rom = project.rom
    if sha256(rom.data).hexdigest() != PREVIOUS:
        raise RomError('Catalog localization requires the exact preceding standard ROM')
    groups = {}
    rows = list(entries(rom))
    for kind, ident, cell, old, new, _ in rows:
        if rom.read(rom.pointer(cell), len(old)) != old or not rom._writable(cell, cell + 4):
            raise RomError(f'Prior game description differs: {kind} {ident}')
        groups.setdefault(new, []).append(cell)
    if not groups:
        raise RomError('The reviewed catalog has no changes')

    size = sum((len(text) + 3) & ~3 for text in groups)
    with rom.transaction(LABEL):
        cursor = _allocate_best(rom, size, 0, len(rom.data))
        # Reserve once, then allocate each distinct string at its own text pointer.
        rom.release(cursor, cursor + size)
        for new, cells in groups.items():
            start = rom.allocate(len(new), at=cursor)
            rom.write(start, new)
            for cell in cells:
                rom.write_pointer(cell, start)
            cursor += (len(new) + 3) & ~3
    return verify(rom)


def verify(rom):
    results = {kind: {} for kind in IDS}
    for kind, ident, cell, _, expected, text in entries(rom):
        if rom.read(rom.pointer(cell), len(expected)) != expected:
            raise RomError(f'Game text did not match its reviewed description: {kind} {ident}')
        results[kind][ident] = text
    return results
