"""Add a Chest Form Gimmighoul encounter in the Abandoned Ship."""

import hashlib
import re
import struct

from . import gimmighoul_evolution as evolution, native_gimmighoul_coin_cap as cap
from .adapters import encode_text
from .dragonize import _allocate_best
from .item_numbering import current_id
from .native_champions_mega_pickup import BACKGROUND, MAP_GROUPS, _map_flag_claims
from . import native_encounter_flags
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .species_addition import reference_map


MAP, POSITION = (24, 63), (7, 2)
HEADER, ORIGINAL_EVENTS = 0x4845A4, 0x536A9C
EVENTS_FIELD = HEADER + 4
EVENTS_SIZE = 20 + BACKGROUND.size
LEVEL, REWARD = 25, 50
LEGACY_CLAIMED, CLAIMED = 0x65C, native_encounter_flags.CAPTAIN
RESULT, REWARD_COUNT = 0x800D, 0x8008
BATTLE_OUTCOME, WON, CAUGHT = 0xB7, 1, 7
PROMPT = '柜台下有个旧宝箱。{换行}要打开看看吗？'
RECEIVED = '收下了宝箱里的索财灵硬币。'

# The only trainer-opcode look-alike spans two registered ability halfwords.
ABILITY_MATCH = 0xF2CF92
ABILITY_MATCH_BYTES = bytes.fromhex('5c015c01')
ABILITY_SPECIES = 1221
DEPENDENCIES = (
    (HEADER, 28, '2401d88553551f276f826ca8f9f2d5f3ec5ef23a437eb2ca683b93bff1dc91e8'),
    (0x536A5C, 68, '9d9059f2acd136eb5dfaa27bf64050d8e5b085d16810b003ae733f18a5a547e2'),
    (0x440650, 24, 'c9d293a56f5a49dd9985aa7274f0af7cc2cf64b47130b054f6a4cb1369506fca'),
    (0x4405D0, 126, '1474644e37e27a13041ca876be160f6fc060f7b647f8265ef946a45078fc287d'),
    (0x1DB67C, 908, 'bb220bfeaa03ddd76aca61f8357a96a3353aec3d7fde3f93135241207f62c300'),
    (0x3FBEE4, 28, '0be4f51bf75910d6d211df2eae2beaf4162c5927d0e0aba22090c3e05cec0a59'),
    (0x1865CAC, 68, 'c178f53eb7ec33139ade5ef8d2be838eb529d35136faca140028e31c2d72b0bf'),
    (0x1874A00, 563, 'fbca15437f297c31712509eff861a1e04aac9d97e417973081d997870456565d'),
)


def _word(offset):
    return struct.pack('<I', GBA_BASE + offset)


def _branch(condition, destination):
    return bytes((0x06, condition)) + _word(destination)


def _compare(value, variable=RESULT):
    return struct.pack('<BHH', 0x21, variable, value)


def _message(pointer, mode):
    return b'\x0f\0' + _word(pointer) + bytes((9, mode))


def _encounter(at, prompt, reward, *, flag=CLAIMED, level=LEVEL):
    battle = (
        struct.pack('<BHBH', 0xB6, evolution.SPECIES, level, 0) + b'\xb7'
        + struct.pack('<BHH', 0x26, RESULT, BATTLE_OUTCOME)
        + _compare(WON) + _branch(1, reward)
        + _compare(CAUGHT) + _branch(1, reward)
    )
    prompt_commands = b'\x69' + _message(prompt, 5) + _compare(1)
    finish = at + 3 + 6 + len(prompt_commands) + 6 + len(battle)
    return (
        struct.pack('<BH', 0x2B, flag) + _branch(1, finish)
        + prompt_commands + _branch(5, finish) + battle + b'\x6b\x02'
    )


def _award(at, received, *, flag=CLAIMED, coin=None):
    coin = evolution.COIN if coin is None else coin
    initialize = struct.pack('<BHH', 0x16, REWARD_COUNT, 0)
    add_one = struct.pack('<BHH', 0x44, coin, 1) + _compare(0)
    increment = struct.pack('<BHH', 0x17, REWARD_COUNT, 1)
    loop = increment + _compare(REWARD, REWARD_COUNT) + _branch(5, at + len(initialize))
    claim = at + len(initialize) + len(add_one) + 6 + len(loop)
    message = _message(received, 4)
    finish = claim + 3 + 5 + 6 + len(message)
    return (
        initialize + add_one + _branch(1, claim) + loop
        + struct.pack('<BH', 0x29, flag) + _compare(0, REWARD_COUNT) + _branch(1, finish)
        + message + b'\x6b\x02'
    )


def _events(original, at, script, *, position=POSITION):
    event = bytearray(original)
    event[3] = 1
    event[16:20] = _word(at + 20)
    return bytes(event) + struct.pack('<HHBBHI', *position, 0, 0, 0, script + GBA_BASE)


def _check_legacy_flag(rom, scripts):
    references = reference_map(rom.source)['species_abilities']
    roots = {rom.pointer(site) - displacement for site, displacement in references.items()}
    if len(roots) != 1:
        raise RomError('Gimmighoul chest flag has an unverified trainer-code look-alike')
    abilities = roots.pop()
    if (abilities + 6 * ABILITY_SPECIES != ABILITY_MATCH
            or not any(start == abilities and end >= ABILITY_MATCH + 6 for start, end in rom.allocations)
            or rom.read(ABILITY_MATCH, 4) != ABILITY_MATCH_BYTES):
        raise RomError('Gimmighoul chest flag coincidence is outside the registered ability table')
    trainer = re.escape(struct.pack('<H', LEGACY_CLAIMED - 0x500))
    for data, expected_trainer in ((rom.source, set()), (rom.data, {ABILITY_MATCH})):
        if _map_flag_claims(data, (LEGACY_CLAIMED,))[LEGACY_CLAIMED]:
            raise RomError('Gimmighoul chest flag already has a map event')
        if ({match.start() for match in re.finditer(rb'\x5c[\x00-\x3f]' + trainer, data)} != expected_trainer
                or any(bytes((command,)) + struct.pack('<H', LEGACY_CLAIMED - 0x500) in data
                       for command in (0x60, 0x61, 0x62))):
            raise RomError('Gimmighoul chest flag already has a trainer event')
        for command in (0x29, 0x2A, 0x2B):
            needle = re.escape(struct.pack('<BH', command, LEGACY_CLAIMED))
            found = {match.start() for match in re.finditer(needle, data)}
            expected = set()
            if data is rom.data:
                expected = {at + match.start() for at, payload in scripts
                            for match in re.finditer(needle, payload)}
            if found != expected:
                raise RomError('Gimmighoul chest flag already has a script event')


def _dependencies(project, *, events=ORIGINAL_EVENTS, scripts=(), flag=CLAIMED):
    rom = project.rom
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[EVENTS_FIELD:EVENTS_FIELD + 4] != _word(ORIGINAL_EVENTS)
            or rom.pointer(rom.pointer(MAP_GROUPS + 4 * MAP[0]) + 4 * MAP[1]) != HEADER):
        raise RomError('Gimmighoul chest requires the original Abandoned Ship Captain’s Office')
    if rom.source.count(_word(ORIGINAL_EVENTS)) != 1 or rom.data.count(_word(events)) != 1:
        raise RomError('Gimmighoul chest event table has an unreviewed consumer')
    for start, size, digest in DEPENDENCIES:
        source = rom.source[start:start + size]
        current = rom.read(start, size)
        if start == HEADER:
            current = current[:4] + _word(ORIGINAL_EVENTS) + current[8:]
        if hashlib.sha256(source).hexdigest() != digest or source != current:
            raise RomError(f'Gimmighoul chest native dependency differs at {start:#x}')
    if project.adapter.get_record('species', evolution.SPECIES)['stats'] != [45, 30, 70, 10, 75, 70]:
        raise RomError('Gimmighoul chest requires the original Chest Form')
    if evolution.validate(project):
        raise RomError('Gimmighoul chest requires the installed coin evolution')
    cap._owner(rom)
    if flag == LEGACY_CLAIMED:
        _check_legacy_flag(rom, scripts)
    else:
        native_encounter_flags.assert_available(rom, (flag,), scripts)


def _owner(project):
    rom = project.rom
    events = rom.pointer(EVENTS_FIELD)
    script = rom.pointer(events + 28)
    prompt = rom.pointer(script + 12)
    reward = rom.pointer(script + 48)
    received = rom.pointer(reward + 53)
    flag = struct.unpack('<H', rom.read(script + 1, 2))[0]
    if flag not in (LEGACY_CLAIMED, CLAIMED):
        raise RomError('Gimmighoul chest flag differs from a registered revision')
    encounter = _encounter(script, prompt, reward, flag=flag)
    award = _award(reward, received, flag=flag, coin=current_id(rom, evolution.COIN))
    payloads = (
        (events, _events(rom.source[ORIGINAL_EVENTS:ORIGINAL_EVENTS + 20], events, script)),
        (script, encounter), (reward, award),
        (prompt, encode_text(PROMPT)), (received, encode_text(RECEIVED)),
    )
    for at, payload in payloads:
        if (at, at + len(payload)) not in rom.allocations or rom.read(at, len(payload)) != payload:
            raise RomError('Gimmighoul chest map, script or text differs from its registered allocation')
    _dependencies(project, events=events, scripts=((script, encounter), (reward, award)), flag=flag)
    return events, script, reward, prompt, received


def upgrade_claim_flag(project):
    """Move only the two script operands, without touching existing save bits."""
    rom = project.rom
    _, script, reward, _, _ = _owner(project)
    if rom.read(script + 1, 2) == struct.pack('<H', CLAIMED):
        return []
    native_encounter_flags.assert_available(rom, (CLAIMED,))
    offsets = [script + 1, reward + 38]
    for at in offsets:
        rom.write(at, struct.pack('<H', CLAIMED))
    _owner(project)
    return offsets


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[EVENTS_FIELD:EVENTS_FIELD + 4] != _word(ORIGINAL_EVENTS):
        raise RomError('Gimmighoul chest requires the verified Abandoned Ship map')
    rom.authorize(EVENTS_FIELD, EVENTS_FIELD + 4, 'Verified Abandoned Ship Captain’s Office events pointer')


def validate(project):
    try:
        if project.rom.pointer(EVENTS_FIELD) != ORIGINAL_EVENTS:
            _owner(project)
        return []
    except (RomError, ValueError, IndexError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Gimmighoul chest: {error}'}]


def install(project):
    rom = project.rom
    coin = current_id(rom, evolution.COIN)
    if rom.pointer(EVENTS_FIELD) != ORIGINAL_EVENTS:
        raise RomError('Gimmighoul chest requires the original map event pointer')
    _dependencies(project)
    authorize(rom)
    with rom.transaction('Add a Gimmighoul coin chest on the Abandoned Ship'):
        events, script, reward, prompt, received = [
            _allocate_best(rom, size, 0, len(rom.data)) for size in (
                EVENTS_SIZE, len(_encounter(0, 0, 0)), len(_award(0, 0)),
                len(encode_text(PROMPT)), len(encode_text(RECEIVED)),
            )
        ]
        original = rom.read(ORIGINAL_EVENTS, 20)
        rom.write(events, _events(original, events, script))
        rom.write(script, _encounter(script, prompt, reward))
        rom.write(reward, _award(reward, received, coin=coin))
        rom.write(prompt, encode_text(PROMPT))
        rom.write(received, encode_text(RECEIVED))
        rom.write_pointer(EVENTS_FIELD, events)
        _owner(project)
    return {'map': MAP, 'position': POSITION, 'species': evolution.SPECIES, 'level': LEVEL,
            'coin': coin, 'coins': REWARD, 'flag': CLAIMED, 'events': events,
            'encounter': script, 'reward': reward, 'text': [prompt, received]}
