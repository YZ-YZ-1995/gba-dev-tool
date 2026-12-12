"""Share the native effectiveness multiplier for two Gen 9 signature moves."""
import struct

from . import dragonize, gen9, native_fickle_beam as fickle, native_temper_flare as temper
from .adapters import encode_text
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .duplicate_map4517_recovery import START as MAP_START, END as MAP_END
from .near_move_text_recovery import START as TEXT_START, END as TEXT_END
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVES = ((965, 'collision_course', '全开猛撞', bytes.fromhex('006401640500000033000009'), 'FIGHTING', 'PHYSICAL'),
         (966, 'electro_drift', '闪电猛冲', bytes.fromhex('00640d640500000033000109'), 'ELECTRIC', 'SPECIAL'))
DESCRIPTION = '效果绝佳时，招式威力提高。'
# shortcut: the default animations and Metronome behavior remain until dedicated support exists.


def _allocate(rom, size, *, text=False):
    # This recovery only accepts reviewed static-icon references into the block.
    protected = [(MAP_START, MAP_END)]
    if text:
        protected.append((TEXT_START, TEXT_END))
    protected = [(start, end) for start, end in protected
                 if any(a <= start and end <= b for a, b in rom.recycled_ranges)]
    if not protected:
        return dragonize._allocate_best(rom, size, 0, len(rom.data))
    windows, lower = [], 0
    for start, end in sorted(protected):
        windows.append((lower, start))
        lower = end
    windows.append((lower, len(rom.data)))
    for lower, upper in reversed(windows):
        try:
            return dragonize._allocate_best(rom, size, lower, upper)
        except RomError as error:
            if str(error) != 'No approved space fits Dragonize':
                raise
    raise RomError('No approved space fits Dragonize')


def validate_extension(rom, old, at, descriptions):
    program = fickle.code(GBA_BASE + old, collision=True, action_roll=fickle.approves_action(rom))
    if ((at, at + len(program)) not in rom.allocations or rom.read(at, len(program)) != program
            or any(rom.read(site, len(bytes.fromhex(expected))) != bytes.fromhex(expected)
                   for site, expected in fickle.EVIDENCE)):
        return False
    stats = rom.pointer(0x1CC)
    text = encode_text(DESCRIPTION)
    pointers = [rom.pointer(descriptions + (move - 1) * 4) for move, *_ in MOVES]
    if (pointers[0] != pointers[1] or (pointers[0], pointers[0] + len(text)) not in rom.allocations
            or rom.read(pointers[0], len(text)) != text):
        return False
    return all(rom.read(stats + move * 12, 12) == row
               and rom.read(ANIMATIONS + move * 4, 4) == rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
               for move, _, _, row, _, _ in MOVES)


def install(project):
    rom, manager = project.rom, project.move_addition
    pack = {row['key']: row for row in gen9.load_pack()['moves']}
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout['count'] <= MOVES[-1][0]
            or any(rom.source[site:site + len(bytes.fromhex(expected))] != bytes.fromhex(expected)
                   or rom.read(site, len(bytes.fromhex(expected))) != bytes.fromhex(expected)
                   for site, expected in fickle.EVIDENCE)
            or temper.validate(project)):
        raise RomError('Collision moves require the verified existing power dispatch')
    old = struct.unpack('<I', rom.read(temper.HOOK + 4, 4))[0] - GBA_BASE - 1
    raw = rom.read(old, 8)
    if raw[:4] != bytes.fromhex('004c2047'):
        raise RomError('Existing Fickle Beam extension is absent')
    previous = struct.unpack('<I', raw[4:])[0] - GBA_BASE - 1
    original = fickle.code(GBA_BASE + old)
    if ((previous, previous + len(original)) not in rom.allocations
            or rom.read(previous, len(original)) != original):
        raise RomError('Existing Fickle Beam helper is not the exact original version')
    data = rom.data
    for mirror in (GBA_BASE, 0x0A000000, 0x0C000000):
        for offset in range(len(original)):
            needle = struct.pack('<I', mirror + previous + offset)
            start = 0
            while (start := data.find(needle, start)) >= 0:
                if mirror != GBA_BASE or offset != 1 or start != old + 4:
                    raise RomError('Existing Fickle Beam helper has an unreviewed reference')
                start += 1
    baseline = struct.unpack_from('<I', rom.source, DESCRIPTIONS)[0] - GBA_BASE
    descriptions = manager.offset('descriptions')
    for move, key, name, row, typ, category in MOVES:
        source = pack[key]
        if (source['name'] != name or source['fields'] != {'power': 100, 'accuracy': 100, 'pp': 5, 'priority': 0}
                or source['type_name'] != typ or source['category_name'] != category
                or source['reference_effect'] != 'EFFECT_COLLISION_COURSE'
                or project.adapter.get_record('moves', move)['name'].strip() != name
                or rom.read(manager.offset('stats') + move * 12, 12) != row
                or rom.read(ANIMATIONS + move * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
                or rom.pointer(descriptions + (move - 1) * 4) != baseline):
            raise RomError(f'{name} numeric slot or pinned source differs')
    with rom.transaction('Reuse type effectiveness for two signature moves'):
        rom.release(previous, previous + len(original))
        program = fickle.code(GBA_BASE + old, collision=True)
        at = _allocate(rom, len(program))
        rom.write(at, program)
        rom.write(old, temper.hook(GBA_BASE + at))
        text = encode_text(DESCRIPTION)
        text_at = _allocate(rom, len(text), text=True)
        rom.write(text_at, text)
        for move, *_ in MOVES:
            rom.write_pointer(descriptions + (move - 1) * 4, text_at)
        errors = temper.validate(project)
        if errors:
            raise RomError(errors[0]['message'])
    return {'moves': [move for move, *_ in MOVES], 'helper': at, 'description': text_at,
            'allocation_bytes': len(program) + len(text), 'released_bytes': len(original),
            'limitations': ['default animations', 'Metronome ban not implemented',
                            'multiple modifier rounding not exhaustively verified']}
