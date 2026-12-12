"""Apply M-D's single-target Commander redirection at move execution."""

from . import native_commander as commander
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError, RomImage
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


LABEL = 'Official rules: redirect M-D Commander single targets'
HOOK = 0x1D5D70C
BEFORE = bytes.fromhex('1878fff725fc2888')
CHECK_MOVE = 0x09D5CF5C
SELECT_SCRIPT = 0x09D5D714
ASSIGN_SCRIPT = 0x09D5D718
FAIL = 0x082D9F1A
FAIL_BEFORE = bytes.fromhex('0203392000337c420202200f124000284e8a2d08')
FAIL_SCRIPT = b'\0\x28' + FAIL.to_bytes(4, 'little')
REDIRECT_JUMP = bytes.fromhex('004a1047')


def _program(state, fail):
    # r4 points to attacker and target; r7 holds the dynamic target kind.
    return _assemble([
        ('h', 0x2F00), ('b', 0, 'selected'), ('h', 0x2F04), ('b', 1, 'original'),
        ('label', 'selected'), ('h', 0x7860, 0x2803), ('b', 8, 'original'),
        *_call(state), ('h', 0x2101, 0x4208), ('b', 0, 'original'),
        ('h', 0x7860, 0x2102, 0x4048, 0xB401), *_call(state),
        ('h', 0x2110, 0x4208, 0xBC01), ('b', 0, 'original'),
        ('h', 0x7821, 0x4288), ('b', 0, 'fail'), ('h', 0x7060),
        ('label', 'original'), ('h', 0x7820), *_call(CHECK_MOVE),
        ('h', 0x8828), *_jump(SELECT_SCRIPT),
        ('label', 'fail'), *_call(CHECK_MOVE), ('ldr', 0, fail), *_jump(ASSIGN_SCRIPT),
        ('label', 'call'), ('h', 0x4718),
    ])


def _payload(state, at):
    size = len(_program(state, 0))
    return _program(state, GBA_BASE + at + size) + FAIL_SCRIPT


def _hook(at):
    return REDIRECT_JUMP + (GBA_BASE + at + 1).to_bytes(4, 'little')


def _state(rom):
    entry = rom.pointer(commander.ENTRY + 4) - 1
    marker = entry + len(commander.entry(0))
    state = rom.pointer(marker + len(commander.MAGIC))
    expected = commander.state()
    if (rom.read(commander.ENTRY, 8) != commander.patch(commander.ENTRY, entry)
            or rom.read(marker, len(commander.MAGIC)) != commander.PRIVATE_POSE_MAGIC
            or rom.read(state, len(expected)) != expected):
        raise RomError('M-D Commander requires the installed Commander state reader')
    return GBA_BASE + state


def authorize(rom):
    fail = FAIL - GBA_BASE
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 8] != BEFORE
            or rom.read(fail, len(FAIL_BEFORE)) != FAIL_BEFORE):
        raise RomError('M-D Commander requires the pinned turn dispatcher and native failure script')
    if not rom._writable(HOOK, HOOK + 8):
        rom.authorize(HOOK, HOOK + 8, 'M-D Commander move target')


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 8) != BEFORE:
        raise RomError('M-D Commander move target dispatcher already changed')
    state = _state(rom)
    size = len(_payload(state, 0))
    with rom.transaction(LABEL):
        at = _allocate_best(rom, size, 0, len(rom.source))
        rom.write(at, _payload(state, at))
        rom.write(HOOK, _hook(at))
        return verify(rom.data)


def verify(image):
    rom = RomImage(image)
    at = rom.pointer(HOOK + 4) - 1
    payload = _payload(_state(rom), at)
    if (at & 3 or rom.read(HOOK, 8) != _hook(at) or rom.read(at, len(payload)) != payload
            or rom.read(FAIL - GBA_BASE, len(FAIL_BEFORE)) != FAIL_BEFORE):
        raise RomError('M-D Commander target runtime differs')
    return {'offset': HOOK, 'runtime': at, 'bytes': len(payload), 'extra_ram': 0}
