"""Copy compatible party Egg Moves at the Route 117 Day Care table."""

import struct

from .adapters import encode_text
from .dragonize import _allocate_best
from .native_champions_mega_pickup import MAP_GROUPS
from .native_stat_copy import ITEM, recognized
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


MAP, POSITION = (22, 0), (10, 5)
HEADER, ORIGINAL_EVENTS = 0x483E88, 0x533EC8
FIELD = HEADER + 4
PARTY, PARTY_END = 0x020244EC, 0x020244EC + 6 * 100
GET_DATA, KNOWS_MOVE = 0x0806A518, 0x081B6D44
EGG_MOVES, GIVE_MOVE = 0x080703C8, 0x0806912C
RESULT, RESULT_ADDRESS = 0x800D, 0x020375F0
EGG = 412
TEXT = (
    '要让持有模仿香草的宝可梦{换行}向队友学习蛋招式吗？',
    '队伍里有宝可梦学会了蛋招式。',
    '没有可以学会的蛋招式。',
)


def _donor():
    # r0 is the recipient; r1 is a candidate move from its Egg Move list.
    return _assemble([
        ('h', 0xB570, 0x1C0D), *_call(KNOWS_MOVE), ('h', 0x2800), ('b', 1, 'no'),
        ('ldr', 4, PARTY), ('ldr', 6, PARTY_END),
        ('label', 'scan'), ('h', 0x1C20, 0x2141, 0x2200), *_call(GET_DATA),
        ('h', 0x2800), ('b', 0, 'next'), ('ldr', 1, EGG), ('h', 0x4288), ('b', 0, 'next'),
        ('h', 0x1C20, 0x1C29), *_call(KNOWS_MOVE), ('h', 0x2800), ('b', 1, 'done'),
        ('label', 'next'), ('h', 0x3464, 0x42B4), ('b', 3, 'scan'),
        ('label', 'no'), ('h', 0x2000), ('label', 'done'), ('h', 0xBD70),
        ('label', 'call'), ('h', 0x4718),
    ])


def _learn(donor, egg_moves=EGG_MOVES):
    # The native reader writes at most sixteen halfwords. The last stack word
    # counts moves that the original writer actually accepted.
    return _assemble([
        ('h', 0xB5F0, 0xB089, 0x1C04, 0x2000, 0x9008, 0x1C20, 0x210C, 0x2200),
        *_call(GET_DATA), ('ldr', 1, ITEM), ('h', 0x4288), ('b', 1, 'done'),
        ('h', 0x1C20, 0x212D, 0x2200), *_call(GET_DATA), ('h', 0x2800), ('b', 1, 'done'),
        ('h', 0x1C20, 0x4669), *_call(egg_moves), ('h', 0x1C06, 0x466D),
        ('label', 'next'), ('h', 0x2E00), ('b', 0, 'done'),
        ('h', 0x882F, 0x1C20, 0x1C39), *_call(donor), ('h', 0x2800), ('b', 0, 'advance'),
        ('h', 0x1C20, 0x1C39), *_call(GIVE_MOVE), ('h', 0x42B8), ('b', 1, 'advance'),
        ('h', 0x9808, 0x3001, 0x9008),
        ('label', 'advance'), ('h', 0x3502, 0x3E01), ('b', 14, 'next'),
        ('label', 'done'), ('h', 0x9808, 0xB009, 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def _bloodmoon_reader(tag, start):
    from .native_bloodmoon_ursaluna import EGG_MOVES as BLOODMOON_MOVES

    entry = [('h', 0xB530, 0x0004, 0x000D), *_call(tag), ('h', 0x2800), ('b', 0, 'stock')]
    body = [
        ('h', 0x2000 | len(BLOODMOON_MOVES), 0x0002),
        ('label', 'copy'), ('h', 0x880B, 0x802B, 0x3102, 0x3502, 0x3A01), ('b', 1, 'copy'),
        ('h', 0xBD30), ('label', 'stock'), ('h', 0x0020, 0x0029, 0xBC30, 0xBC08, 0x469E),
        ('ldr', 3, EGG_MOVES | 1), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ]
    size = len(_assemble([*entry, ('ldr', 1, 0), *body]))
    data = struct.pack(f'<{len(BLOODMOON_MOVES)}H', *BLOODMOON_MOVES)
    return _assemble([*entry, ('ldr', 1, start + size), *body]) + data


def _party(learn):
    return _assemble([
        ('h', 0xB570, 0x2506, 0x2600), ('ldr', 4, PARTY),
        ('label', 'scan'), ('h', 0x1C20), *_call(learn),
        ('h', 0x1836, 0x3464, 0x3D01), ('b', 1, 'scan'),
        ('ldr', 0, RESULT_ADDRESS), ('h', 0x8006, 0xBD70),
        ('label', 'call'), ('h', 0x4718),
    ])


def _word(at):
    return struct.pack('<I', GBA_BASE + at)


def _event(original, at, script):
    return original[:3] + b'\x01' + original[4:16] + _word(at + 20) + struct.pack(
        '<HHBBH', *POSITION, 0, 0, 0) + _word(script)


def _script(at, code, texts):
    def message(text, kind):
        return b'\x0f\x00' + _word(text) + bytes((9, kind))

    decline = at + 44
    fail = decline + 2
    return (b'\x69' + message(texts[0], 5)
            + struct.pack('<BHHBB', 0x21, RESULT, 1, 0x06, 5) + _word(decline)
            + b'\x23' + _word(code + 1)
            + struct.pack('<BHHBB', 0x21, RESULT, 0, 0x06, 1) + _word(fail)
            + message(texts[1], 4) + b'\x6b\x02' + message(texts[2], 4) + b'\x6b\x02')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[FIELD:FIELD + 4] != _word(ORIGINAL_EVENTS)
            or rom.source[ORIGINAL_EVENTS:ORIGINAL_EVENTS + 4] != b'\x01\x02\x00\x00'):
        raise RomError('Mirror Herb learning requires the verified Route 117 Day Care')
    if not rom._writable(FIELD, FIELD + 4):
        rom.authorize(FIELD, FIELD + 4, 'Route 117 Day Care egg-move table interaction')


def _dependencies(project):
    from .native_paldean_wooper_teaching import EGG_ENTRY, egg_owner

    rom = project.rom
    group, number = MAP
    if (rom.pointer(rom.pointer(MAP_GROUPS + 4 * group) + 4 * number) != HEADER
            or rom.read(HEADER, 4) + rom.read(HEADER + 8, 20) != rom.source[HEADER:FIELD] + rom.source[HEADER + 8:HEADER + 28]
            or not recognized(rom, ITEM) or project.egg_expansion.validate()):
        raise RomError('Mirror Herb learning requires its native map, item and egg tables')
    egg_owner(rom)
    for start, end in ((0x533EA0, 0x533EDC), (0xA653D0, 0xA653D8), (0x1DB708, 0x1DB70C),
                       (0x9934C, 0x9935C), (0x6A518, 0x6A520), (0x1B6D44, 0x1B6D72),
                       (0x6912C, 0x69188), (0x6918C, 0x691B0), (EGG_ENTRY + 8, 0x703E0)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Mirror Herb learning native dependency differs at {start:#x}')
    if rom.pointer(0x69188) != project.adapter.move_offset('stats') + 4:
        raise RomError('Mirror Herb move writer has a mismatched PP table')


def _owned(rom, at, data):
    if (at, at + len(data)) not in rom.allocations or rom.read(at, len(data)) != data:
        raise RomError(f'Mirror Herb learning payload differs at {at:#x}')


def _owner(project):
    rom = project.rom
    _dependencies(project)
    events = rom.pointer(FIELD)
    script = rom.pointer(events + 28)
    texts = (rom.pointer(script + 3), rom.pointer(script + 38), rom.pointer(script + 48))
    party = rom.pointer(script + 21) - 1
    learn = rom.pointer(party + len(_party(0)) - 8) - 1
    donor = rom.pointer(learn + len(_learn(0)) - 8) - 1
    egg_moves = rom.pointer(learn + _learn(0).index(struct.pack('<I', EGG_MOVES | 1))) + GBA_BASE
    if egg_moves != EGG_MOVES | 1:
        from .native_bloodmoon_ursaluna import routes

        tag = routes(rom).get('tag')
        if not tag or not egg_moves & 1:
            raise RomError('Mirror Herb Bloodmoon reader is missing its saved form')
        reader = egg_moves - 1
        _owned(rom, reader - GBA_BASE, _bloodmoon_reader(tag, reader))
    for at, data in ((events, _event(rom.source[ORIGINAL_EVENTS:ORIGINAL_EVENTS + 20], events, script)),
                     (script, _script(script, party, texts)), (party, _party(GBA_BASE + learn)),
                     (learn, _learn(GBA_BASE + donor, egg_moves)), (donor, _donor())):
        _owned(rom, at, data)
    for at, message in zip(texts, TEXT):
        _owned(rom, at, encode_text(message))
    return events, script, party, texts


def validate(project):
    try:
        if project.rom.pointer(FIELD) != ORIGINAL_EVENTS:
            _owner(project)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(project)
    if rom.pointer(FIELD) != ORIGINAL_EVENTS:
        raise RomError('Route 117 Day Care already has a different event table')

    def place(data):
        at = _allocate_best(rom, len(data), 0, len(rom.data))
        rom.write(at, data)
        return at

    with rom.transaction('Teach compatible party Egg Moves with Mirror Herb at the Day Care'):
        donor = place(_donor())
        learn = place(_learn(GBA_BASE + donor))
        party = place(_party(GBA_BASE + learn))
        texts = tuple(place(encode_text(message)) for message in TEXT)
        script = _allocate_best(rom, len(_script(0, party, texts)), 0, len(rom.data))
        rom.write(script, _script(script, party, texts))
        events = _allocate_best(rom, 32, 0, len(rom.data))
        rom.write(events, _event(rom.source[ORIGINAL_EVENTS:ORIGINAL_EVENTS + 20], events, script))
        rom.write_pointer(FIELD, events)
        if _owner(project) != (events, script, party, texts):
            raise RomError('Mirror Herb learning event readback differs')
    return {'item': ITEM, 'map': MAP, 'position': POSITION, 'events': events,
            'script': script, 'party': party, 'texts': texts}


def install_bloodmoon(project):
    from .native_bloodmoon_ursaluna import check_teaching_moves, routes

    rom = project.rom
    tag = routes(rom).get('tag')
    if not tag or rom.pointer(FIELD) == ORIGINAL_EVENTS:
        raise RomError('Bloodmoon Egg Moves require the saved form and Mirror Herb table')
    check_teaching_moves(project)
    _, _, party, _ = _owner(project)
    learn = rom.pointer(party + len(_party(0)) - 8) - 1
    stock = struct.pack('<I', EGG_MOVES | 1)
    field = learn + _learn(0).index(stock)
    if rom.read(field, 4) != stock:
        raise RomError('Mirror Herb table already has an alternate Egg Move reader')
    with rom.transaction('Teach Bloodmoon Ursaluna its Egg Moves with Mirror Herb'):
        at = _allocate_best(rom, len(_bloodmoon_reader(tag, 0)), 0, len(rom.data))
        rom.write(at, _bloodmoon_reader(tag, GBA_BASE + at))
        rom.write_pointer(field, at + 1)
        _owner(project)
    return {'reader': GBA_BASE + at + 1}
