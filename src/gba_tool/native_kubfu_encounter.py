"""Offer a postgame Kubfu encounter at the original Meteor Falls sign."""

import hashlib
import re
import struct

from .adapters import encode_text
from .dragonize import _allocate_best
from .native_champions_mega_pickup import MAP_GROUPS, _map_flag_claims
from . import native_encounter_flags
from .resources import _decode_lz77
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .validation import rom_proof


MAP = (0, 29)
POSITION = (7, 64)
HEADER, EVENTS, SIGN = 0x4827E4, 0x9CFC70, 0x9CFBE0
SCRIPT_FIELD = SIGN + 8
ORIGINAL_SCRIPT = 0x1F2625
ORIGINAL_SIGN = bytes.fromhex('0f00b3281f08090302')
SPECIES, LEVEL = 1034, 30
GAME_CLEAR, LEGACY_CLAIMED, CLAIMED = 0x864, 0x67E, native_encounter_flags.KUBFU
SCRIPT_RESULT, GET_BATTLE_OUTCOME, CAUGHT = 0x800D, 0xB7, 7
PROMPT = '听说瀑布边有一只熊徒弟在练拳。{换行}要去看看吗？'
TRAINER_ID = LEGACY_CLAIMED - 0x500
CLAIM_CHECK_OPERAND = 18
COMPRESSED_START, COMPRESSED_END = 0x9A6840, 0x9AA142
COMPRESSED_COINCIDENCE = 0x9A956B
DEPENDENCIES = (
    (HEADER, HEADER + 28, '1b79faee7d554413361001338d91a869b8e45563bea6491baa6b16115f0b8e41'),
    (EVENTS, EVENTS + 20, '129c1a4adc0f87ad46bb9eac955204df9c9c9dc4ba5974a887e8a264dc54b796'),
    (SIGN, EVENTS, 'bb992203986727609b276abb36f1b65eabcacf172831bfb19c094b01d95a60c7'),
    (ORIGINAL_SCRIPT, ORIGINAL_SCRIPT + 9, 'e16aad3716cedc342297c2e4b5a820fce80ea8de62496035368470c878e11129'),
    (0x3FBEE4, 0x3FBF00, '0be4f51bf75910d6d211df2eae2beaf4162c5927d0e0aba22090c3e05cec0a59'),
    (0x1865CAC, 0x1865CF0, 'c178f53eb7ec33139ade5ef8d2be838eb529d35136faca140028e31c2d72b0bf'),
    (0x1874A00, 0x1874C33, 'fbca15437f297c31712509eff861a1e04aac9d97e417973081d997870456565d'),
    (0x1DB67C, 0x1DBA08, 'bb220bfeaa03ddd76aca61f8357a96a3353aec3d7fde3f93135241207f62c300'),
    (COMPRESSED_START, COMPRESSED_END, 'd904c54890c1897fadaeea860b77b6952c49e89be9acafab58bba1b5037cb5e3'),
)


def _word(pointer):
    return struct.pack('<I', GBA_BASE + pointer)


def _program(entry, text, *, flag=CLAIMED):
    script = bytearray(ORIGINAL_SIGN[:-1])
    branches = []

    def compare_branch(condition, target):
        script.extend((0x06, condition))
        branches.append((len(script), target))
        script.extend(bytes(4))

    # Continue after the exact original sign, using standard postgame flags
    # and the game's existing yes/no message and wild-battle commands.
    script.extend(struct.pack('<BH', 0x2B, GAME_CLEAR))
    compare_branch(0, 'done')
    script.extend(struct.pack('<BH', 0x2B, flag))
    compare_branch(1, 'done')
    script.extend(b'\x0f\x00' + _word(text) + b'\x09\x05')
    script.extend(struct.pack('<BHH', 0x21, SCRIPT_RESULT, 1))
    compare_branch(1, 'encounter')
    done = len(script)
    script.extend(b'\x6b\x02')

    encounter = len(script)
    script.extend(b'\x69' + struct.pack('<BHBH', 0xB6, SPECIES, LEVEL, 0) + b'\xb7')
    script.extend(struct.pack('<BHH', 0x26, SCRIPT_RESULT, GET_BATTLE_OUTCOME))
    script.extend(struct.pack('<BHH', 0x21, SCRIPT_RESULT, CAUGHT))
    compare_branch(1, 'claim')
    script.extend(b'\x6b\x02')

    claim = len(script)
    script.extend(struct.pack('<BH', 0x29, flag) + b'\x6b\x02')
    labels = {'done': done, 'encounter': encounter, 'claim': claim}
    for at, target in branches:
        script[at:at + 4] = _word(entry + labels[target])
    return bytes(script)


def _native(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[SCRIPT_FIELD:SCRIPT_FIELD + 4] != _word(ORIGINAL_SCRIPT)
            or rom.source[ORIGINAL_SCRIPT:ORIGINAL_SCRIPT + 9] != ORIGINAL_SIGN):
        raise RomError('Kubfu encounter requires the original Meteor Falls sign')


def _literal_sites(data, command, value):
    needle = re.escape(struct.pack('<BH', command, value))
    return {match.start() for match in re.finditer(needle, data)}


def _claim_available(rom, script=None, *, flag=CLAIMED):
    if flag == CLAIMED:
        native_encounter_flags.assert_available(rom, (flag,), () if script is None else (script,))
        return
    for data, owner in ((rom.source, None), (rom.data, script)):
        if _map_flag_claims(data, (LEGACY_CLAIMED,))[LEGACY_CLAIMED]:
            raise RomError('Kubfu capture flag has an existing map-event owner')
        trainer = struct.pack('<H', TRAINER_ID)
        # The original trainer flag domain maps this slot to trainer 382.
        # Only one reviewed occurrence lies inside a complete compressed image.
        if (re.search(rb'\x5c[\x00-\x3f]' + re.escape(trainer), data)
                or _literal_sites(data, 0x60, TRAINER_ID) or _literal_sites(data, 0x62, TRAINER_ID)
                or _literal_sites(data, 0x61, TRAINER_ID) != {COMPRESSED_COINCIDENCE}):
            raise RomError('Kubfu capture flag has a trainer script user')
        for command in (0x29, 0x2A, 0x2B):
            actual = _literal_sites(data, command, LEGACY_CLAIMED)
            expected = set()
            if owner is not None:
                start, payload = owner
                expected = {start + offset for offset in _literal_sites(payload, command, LEGACY_CLAIMED)}
            if actual != expected:
                raise RomError('Kubfu capture flag has an unreviewed script user')


def _dependencies(rom, script=None, *, flag=CLAIMED):
    _native(rom)
    for start, end, digest in DEPENDENCIES:
        original = rom.source[start:end]
        current = bytearray(rom.read(start, end - start))
        if script is not None and start == SIGN:
            current[8:12] = _word(ORIGINAL_SCRIPT)
        if hashlib.sha256(original).hexdigest() != digest or current != original:
            raise RomError(f'Kubfu encounter native dependency differs at {start:#x}')
    group, number = MAP
    if (rom.pointer(rom.pointer(MAP_GROUPS + 4 * group) + 4 * number) != HEADER
            or rom.pointer(HEADER + 4) != EVENTS or rom.pointer(EVENTS + 16) != SIGN):
        raise RomError('The Route 114 sign no longer belongs to its original map')
    names = rom.pointer(0x144)
    if rom.read(names + 11 * SPECIES, 11) != encode_text('熊徒弟', 11):
        raise RomError('The original Kubfu species identity differs')
    raw = rom.read(COMPRESSED_START, COMPRESSED_END - COMPRESSED_START)
    decoded, consumed = _decode_lz77(raw, 20668)
    if len(decoded) != 20668 or consumed != len(raw):
        raise RomError('The exact reviewed compressed graphic stream differs')
    _claim_available(rom, script, flag=flag)


def authorize(rom):
    _native(rom)
    if not rom._writable(SCRIPT_FIELD, SCRIPT_FIELD + 4):
        rom.authorize(SCRIPT_FIELD, SCRIPT_FIELD + 4, 'Verified Route 114 Meteor Falls sign script pointer')


@rom_proof
def _owner(rom):
    start = rom.pointer(SCRIPT_FIELD)
    size = len(_program(0, 0))
    # Exact loadword operand in the common prefix after both flag checks.
    text = rom.pointer(start + len(ORIGINAL_SIGN) - 1 + 18 + 2)
    message = encode_text(PROMPT)
    flag = struct.unpack('<H', rom.read(start + CLAIM_CHECK_OPERAND, 2))[0]
    if flag not in (LEGACY_CLAIMED, CLAIMED):
        raise RomError('Kubfu encounter flag differs from a registered revision')
    payload = _program(start, text, flag=flag)
    if ((start, start + size) not in rom.allocations or rom.read(start, size) != payload
            or (text, text + len(message)) not in rom.allocations or rom.read(text, len(message)) != message):
        raise RomError('Kubfu encounter complete event script or prompt differs')
    _dependencies(rom, (start, payload), flag=flag)
    return start, text


def upgrade_claim_flag(rom):
    """Move only the two script operands, without touching existing save bits."""
    start, text = _owner(rom)
    if rom.read(start + CLAIM_CHECK_OPERAND, 2) == struct.pack('<H', CLAIMED):
        return []
    native_encounter_flags.assert_available(rom, (CLAIMED,))
    offsets = [start + CLAIM_CHECK_OPERAND, start + len(_program(start, text)) - 4]
    for at in offsets:
        rom.write(at, struct.pack('<H', CLAIMED))
    _owner(rom)
    return offsets


def validate(project):
    try:
        rom = project.rom
        if rom.pointer(SCRIPT_FIELD) != ORIGINAL_SCRIPT:
            _owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Kubfu encounter: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    with rom.transaction('Add a one-time postgame Kubfu encounter at Meteor Falls'):
        message = encode_text(PROMPT)
        text = _allocate_best(rom, len(message), 0, len(rom.data))
        start = _allocate_best(rom, len(_program(0, 0)), 0, len(rom.data))
        rom.write(text, message)
        rom.write(start, _program(start, text))
        rom.write_pointer(SCRIPT_FIELD, start)
        _owner(rom)
    return {'species': SPECIES, 'level': LEVEL, 'map': MAP, 'sign_position': POSITION,
            'game_clear_flag': GAME_CLEAR, 'caught_flag': CLAIMED, 'script': start, 'text': text,
            'one_time_on_capture': True, 'native_story_rewards_preserved': True}
