"""Execute next90's native type-changing move commands in Unicorn."""

from hashlib import sha256
import struct

from gba_tool.native_terastal import BATTLE_POINTER, MONS, STELLAR, TERA_STORAGE_START
from gba_tool.native_terastal_type_lock import ATTACKER, CURRENT_MOVE, SCRIPT, TARGET
from gba_tool.rom import GBA_BASE
from test_native_revival_blessing import call, get, put
from test_native_tera_shell import fixture

INTERPRETER, SCRIPT_BUFFER = 0x0803DE18, 0x0203C000
RESULT, TYPE_DATA, FAILURE = 0x0202427C, 0x21, 0x082D9F1A


def _begin(image, actor=0, target=1):
    cpu = fixture(image)
    put(cpu, ATTACKER, actor, '<B')
    put(cpu, TARGET, target, '<B')
    return cpu


def _tera(cpu, battler, encoded, original=(6, 7)):
    position = get(cpu, 0x02024076 + battler, '<B')
    slot = get(cpu, 0x0202406E + 2 * battler, '<H')
    base = get(cpu, BATTLE_POINTER) + TERA_STORAGE_START + 16 * (position & 1)
    cpu.mem_write(base, bytes((slot + 1, encoded, *original, 9)))


def _instruction(cpu, code):
    cpu.mem_write(SCRIPT_BUFFER, code)
    put(cpu, SCRIPT, SCRIPT_BUFFER)
    call(cpu, INTERPRETER, end=INTERPRETER + 0x12)
    return get(cpu, SCRIPT)


def _types(cpu, battler):
    at = MONS + 88 * battler + TYPE_DATA
    third = get(cpu, get(cpu, BATTLE_POINTER) + 0x30 * battler + 7, '<B') & 31
    return tuple(cpu.mem_read(at, 2)) + (third,)


def _moves(image):
    cases = []
    for move, kind, unlocked in ((487, 0x4E, (11, 11, 11)), (751, 0x4E, (14, 14, 14)),
                                  (567, 0x32, (10, 14, 7)), (571, 0x32, (10, 14, 12))):
        for encoded in (0, 11, STELLAR + 1):
            cpu = _begin(image)
            start = get(cpu, BATTLE_POINTER)
            cpu.mem_write(MONS + 88 + TYPE_DATA, b'\x0A\x0E')
            put(cpu, start + 0x37, 9, '<B')
            put(cpu, CURRENT_MOVE, move, '<H')
            if encoded:
                _tera(cpu, 1, encoded)
            after = _instruction(cpu, struct.pack('<BBBI', 0x83, kind, 0, FAILURE))
            assert after == (FAILURE if encoded else SCRIPT_BUFFER + 7)
            assert _types(cpu, 1) == ((10, 14, 9) if encoded else unlocked)
            cases.append((move, encoded))
    return cases


def _transform(image):
    cases = []
    for actor, target in ((0, 1), (1, 2), (2, 3), (3, 0)):
        for subject, encoded, expected in ((actor, 0, (25, (10, 10), 0)),
                                           (actor, 11, (25, (2, 2), 0)),
                                           (target, 11, (25, (6, 7), 0)),
                                           (actor, STELLAR + 1, (132, (2, 2), 32)),
                                           (target, STELLAR + 1, (25, (6, 7), 0))):
            cpu = _begin(image, actor, target)
            at, foe = MONS + 88 * actor, MONS + 88 * target
            put(cpu, at, 132, '<H')
            put(cpu, foe, 25, '<H')
            cpu.mem_write(at + TYPE_DATA, b'\x02\x02')
            cpu.mem_write(foe + TYPE_DATA, b'\x0A\x0A')
            if encoded:
                _tera(cpu, subject, encoded)
            assert _instruction(cpu, b'\x9b\x3d') == SCRIPT_BUFFER + 1
            assert (get(cpu, at, '<H'), _types(cpu, actor)[:2], get(cpu, RESULT, '<B')) == expected
            cases.append((actor, target, subject, encoded))
    return cases


def _roost_and_tar_shot(image):
    cases = []
    for encoded in (0, 11, STELLAR + 1):
        cpu = _begin(image)
        base = get(cpu, BATTLE_POINTER)
        cpu.mem_write(MONS + TYPE_DATA, b'\x04\x02')
        put(cpu, MONS + 0x28, 100, '<H')
        put(cpu, base + 7, 9, '<B')
        if encoded:
            _tera(cpu, 0, encoded)
        _instruction(cpu, struct.pack('<BBBI', 0x83, 0x2B, 0, FAILURE))
        assert get(cpu, 0x020241F0, '<i') == -80
        assert _types(cpu, 0)[:2] == ((4, 2) if encoded else (4, 4))
        cases.append(('roost', encoded))

        cpu = _begin(image)
        base = get(cpu, BATTLE_POINTER)
        if encoded:
            _tera(cpu, 1, encoded)
        after = _instruction(cpu, struct.pack('<BBBBI', 0x83, 0xB4, 0, 1, FAILURE))
        assert get(cpu, base + 0x2B, '<B') & 16 == (0 if encoded else 16)
        if encoded:
            at = after - GBA_BASE
            assert image[at:at + 10] == struct.pack('<BIBI', 0x41, 0x09D05FF6, 0x28, 0x082D8A4E)
        else:
            assert after == SCRIPT_BUFFER + 8
        cases.append(('tar-shot', encoded))
    return cases


def verify(image):
    return {'status': 'pass', 'rom_sha256': sha256(image).hexdigest(),
            'type_change_cases': _moves(image), 'transform_cases': _transform(image),
            'roost_and_tar_shot': _roost_and_tar_shot(image)}
