"""Offer six postgame wild encounters through original Hoenn map events."""

from dataclasses import dataclass
import struct

from . import native_encounter_flags
from .adapters import encode_text
from .dragonize import _allocate_best
from .native_champions_mega_pickup import MAP_GROUPS
from .native_gimmighoul_chest import _branch, _compare, _message, _word
from .native_kubfu_encounter import GAME_CLEAR
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256


@dataclass(frozen=True)
class Encounter:
    species: int
    name: str
    level: int
    x: int
    y: int
    flag: int
    former_slot: int
    original_species: int


FLAGS = native_encounter_flags.PARADOX
METEOR = (
    Encounter(1301, '故勒顿', 72, 4, 37, FLAGS[0], 0xB5DEA6, 294),
    Encounter(1314, '破空焰', 75, 8, 37, FLAGS[1], 0x9CE5EA, 660),
    Encounter(1315, '猛雷鼓', 75, 14, 37, FLAGS[2], 0x9C8B96, 121),
)
MAUVILLE = (
    Encounter(1302, '密勒顿', 72, 28, 34, FLAGS[3], 0x9C0BAE, 28),
    Encounter(1316, '铁磐岩', 75, 35, 34, FLAGS[4], 0x9D19FA, 132),
    Encounter(1317, '铁头壳', 75, 33, 37, FLAGS[5], 0xA29BA6, 475),
)
# Map group 24. Both original event roots have exactly one pointer reference.
SITES = ((0, 0x483EC0, 0x9D3640, METEOR), (53, 0x48448C, 0xA72C78, MAUVILLE))
BACKGROUND = struct.Struct('<HHBBHI')
PROMPT_OPERAND = 21


def _prompt(encounter):
    return encode_text(f'发现了{encounter.name}的踪迹。{{换行}}要靠近看看吗？')


def _program(at, text, encounter, *, prepare=None):
    offer = b'\x69' + _message(text, 5) + _compare(1)
    setup = struct.pack('<BHBH', 0xB6, encounter.species, encounter.level, 0)
    ready = b'' if prepare is None else struct.pack('<BI', 0x23, prepare) + _compare(1)
    battle = b'\xb7' + struct.pack('<BHH', 0x26, 0x800D, 0xB7) + _compare(7)
    finish = at + 18 + len(offer) + 6 + len(setup) + len(ready) + 6 * bool(ready) + len(battle) + 6 + 3
    return (struct.pack('<BH', 0x2B, GAME_CLEAR) + _branch(0, finish)
            + struct.pack('<BH', 0x2B, encounter.flag) + _branch(1, finish)
            + offer + _branch(5, finish) + setup + ready + (_branch(5, finish) if ready else b'')
            + battle + _branch(5, finish)
            + struct.pack('<BH', 0x29, encounter.flag) + b'\x6b\x02')


def _original_events(rom, map_index, header, original, owner):
    number = rom.pointer(rom.pointer(MAP_GROUPS + 4 * 24) + 4 * map_index)
    expected = rom.source[header:header + 28]
    current = rom.read(header, 28)
    events = rom.source[original:original + 20]
    if (number != header or expected[4:8] != _word(original) or current[4:8] != _word(owner)
            or current[:4] != expected[:4] or current[8:] != expected[8:]
            or rom.source.count(_word(original)) != 1 or rom.data.count(_word(owner)) != 1
            or rom.read(original, 20) != events):
        raise RomError(f'Stationary encounter map 24/{map_index} has different events')
    layouts = rom.pointer(header)
    width, height = struct.unpack('<II', rom.read(layouts, 8))
    grid = rom.pointer(layouts + 12)
    for start, size in ((layouts, 24), (grid, 2 * width * height)):
        if rom.read(start, size) != rom.source[start:start + size]:
            raise RomError(f'Stationary encounter map 24/{map_index} has different terrain')
    for kind, stride in enumerate((24, 8, 16, BACKGROUND.size)):
        start = rom.pointer(original + 4 + kind * 4)
        size = events[kind] * stride
        if size and rom.read(start, size) != rom.source[start:start + size]:
            raise RomError(f'Stationary encounter map 24/{map_index} has different original events')
    start = rom.pointer(original + 16)
    return events, rom.read(start, events[3] * BACKGROUND.size)


def _events(at, events, backgrounds, encounters, scripts):
    header = events[:3] + bytes((events[3] + len(encounters),)) + events[4:16] + _word(at + 20)
    return header + backgrounds + b''.join(
        BACKGROUND.pack(encounter.x, encounter.y, 0, 0, 0, GBA_BASE + script)
        for encounter, script in zip(encounters, scripts)
    )


def _identities(rom, installed):
    names = rom.pointer(0x144)
    for encounter in (*METEOR, *MAUVILLE):
        at = encounter.former_slot
        original = struct.pack('<H', encounter.original_species)
        expected = original if installed else struct.pack('<H', encounter.species)
        if (rom.source[at:at + 2] != original or rom.read(at, 2) != expected
                or rom.read(names + 11 * encounter.species, 11) != encode_text(encounter.name, 11)):
            raise RomError(f'Stationary encounter species or former grass slot differs for {encounter.species}')
    for start, end in ((0x1DB67C, 0x1DBA08), (0x1865CAC, 0x1865CF0), (0x1874A00, 0x1874C33)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError('Stationary encounter native script dispatch differs')


def _owned(rom, at, expected):
    if (at, at + len(expected)) not in rom.allocations or rom.read(at, len(expected)) != expected:
        raise RomError(f'Stationary encounter payload ownership differs at {at:#x}')


def _verify(rom):
    _identities(rom, True)
    records = []
    for map_index, header, original, encounters in SITES:
        at = rom.pointer(header + 4)
        events, backgrounds = _original_events(rom, map_index, header, original, at)
        scripts = [rom.pointer(at + 20 + len(backgrounds) + BACKGROUND.size * i + 8)
                   for i in range(len(encounters))]
        _owned(rom, at, _events(at, events, backgrounds, encounters, scripts))
        for encounter, script in zip(encounters, scripts):
            text = rom.pointer(script + PROMPT_OPERAND)
            payload = _program(script, text, encounter)
            _owned(rom, text, _prompt(encounter))
            _owned(rom, script, payload)
            records.append((script, payload))
    native_encounter_flags.assert_available(rom, FLAGS, records)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Stationary encounters require the verified original ROM')
    for _, header, original, _ in SITES:
        if rom.source[header + 4:header + 8] != _word(original):
            raise RomError('Stationary encounter original root differs')
        rom.authorize(header + 4, header + 8, 'Verified Hoenn stationary encounter map root')


def validate(project):
    try:
        rom = project.rom
        if any(rom.pointer(header + 4) != original for _, header, original, _ in SITES):
            _verify(rom)
        return []
    except (RomError, ValueError, IndexError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Stationary encounters: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _identities(rom, False)
    native_encounter_flags.assert_available(rom, FLAGS)
    report = []
    with rom.transaction('Place six Scarlet/Violet stationary encounters in postgame Hoenn'):
        for map_index, header, original, encounters in SITES:
            events, backgrounds = _original_events(rom, map_index, header, original, original)
            scripts = []
            for encounter in encounters:
                message = _prompt(encounter)
                text = _allocate_best(rom, len(message), 0, len(rom.data))
                script = _allocate_best(rom, len(_program(0, 0, encounter)), 0, len(rom.data))
                rom.write(text, message)
                rom.write(script, _program(script, text, encounter))
                rom.write(encounter.former_slot, struct.pack('<H', encounter.original_species))
                scripts.append(script)
                report.append({'species': encounter.species, 'level': encounter.level,
                               'map': (24, map_index), 'position': (encounter.x, encounter.y),
                               'flag': encounter.flag, 'script': script, 'text': text,
                               'former_grass_slot': encounter.former_slot})
            at = _allocate_best(rom, 20 + len(backgrounds) + BACKGROUND.size * len(scripts), 0, len(rom.data))
            rom.write(at, _events(at, events, backgrounds, encounters, scripts))
            rom.write_pointer(header + 4, at)
        _verify(rom)
        issues = project.wild_encounters.validate()
        if issues:
            raise RomError(issues[0]['message'])
    return report
