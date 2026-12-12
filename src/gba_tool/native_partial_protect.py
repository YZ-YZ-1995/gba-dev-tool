"""Give two Gen 9 protective moves the verified native Protect behavior."""

from . import gen9
from .move_addition import ANIMATIONS, STATS
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256

TEMPLATE = 182
SOURCE_ROW = bytes.fromhex('220000000a00100400030201')
MOVES = (
    (939, 'silk_trap', '线阱', 6),
    (995, 'burning_bulwark', '火焰守护', 10),
)


def row_for(typ):
    row = bytearray(SOURCE_ROW)
    row[2] = typ
    return bytes(row)


def install(project):
    """Reuse Protect without allocating code or replacing another move."""
    rom, manager = project.rom, project.move_addition
    pack = {row['key']: row for row in gen9.load_pack()['moves']}
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout['count'] <= MOVES[-1][0]
            or rom.source[STATS + TEMPLATE * 12:STATS + (TEMPLATE + 1) * 12] != SOURCE_ROW):
        raise RomError('Protect adaptation requires the verified ROM and existing move table')
    stats, descriptions = manager.offset('stats'), manager.offset('descriptions')
    protect_desc = rom.pointer(descriptions + (TEMPLATE - 1) * 4)
    default_desc = rom.pointer(descriptions)
    for ident, key, name, typ in MOVES:
        source = pack[key]
        numeric = bytes((0, 0, typ, 0, 10, 0, 0, 4, 0x32, 0, 2, 9))
        if (source['name'] != name or source['reference_effect'] != 'EFFECT_PROTECT'
                or source['target'] != 'TARGET_USER' or source['category_name'] != 'STATUS'
                or source['fields'] != {'power': 0, 'accuracy': 0, 'pp': 10, 'priority': 4}
                or project.adapter.get_record('moves', ident)['name'].strip() != name
                or rom.read(stats + ident * 12, 12) != numeric
                or rom.read(ANIMATIONS + ident * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
                or rom.pointer(descriptions + (ident - 1) * 4) != default_desc):
            raise RomError(f'{name} source or numeric-only move slot differs')
    with rom.transaction('Give Gen 9 protective moves the native Protect effect'):
        # shortcut: contact-triggered Speed loss/burn are absent until dedicated protection reactions exist.
        for ident, _, name, typ in MOVES:
            rom.write(stats + ident * 12, row_for(typ))
            rom.write(ANIMATIONS + ident * 4,
                      rom.source[ANIMATIONS + TEMPLATE * 4:ANIMATIONS + (TEMPLATE + 1) * 4])
            rom.write_pointer(descriptions + (ident - 1) * 4, protect_desc)
            if manager.template_for(ident) != TEMPLATE or rom.read(stats + ident * 12, 12) != row_for(typ):
                raise RomError(f'{name} protect adaptation verification failed')
    return {'moves': [entry[0] for entry in MOVES], 'retaliation': 'not implemented'}
