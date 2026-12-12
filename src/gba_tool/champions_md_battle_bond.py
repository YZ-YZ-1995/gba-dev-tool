"""Apply modern Battle Bond through UE55's native knockout command."""

import struct

from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError, RomImage
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


LABEL = 'Official rules: apply Champions Battle Bond on a knockout'
ABILITY, SPECIES = 210, 1011
COMMAND, HOOK = 0x1D64C6C, 0x1D64C9C
BEFORE = bytes.fromhex('1f4b21781f4e204f')
KO_SCRIPT, COMMAND_SLOT = 0x1D07065, 0x1D7A0D0
MONS, ACTOR, PARTY_INDEXES, GIMMICKS = 0x02024084, 0x0202420B, 0x0202406E, 0x0203F014
PARTY_FLAGS = 0x104
SCRIPTING, SCRIPT_CURSOR = 0x02024474, 0x02024214
DESCRIPTION = '击倒对手后，双攻和速度\n各升一级。每场限一次。'


def _entry(script):
    return _assemble([
        # The stock command already rejected Transform, the wrong species and suppressed abilities.
        ('h', 0x7826, 0x2058, 0x4370), ('ldr', 3, MONS), ('h', 0x181B, 0x8D18, 0x2800),
        ('b', 0, 'return'), ('h', 0x7867, 0x0038), *_call(0x080A6A30), ('h', 0x42A8),
        ('b', 0, 'return'), ('h', 0x2058, 0x4378), ('ldr', 3, MONS),
        ('h', 0x181B, 0x8D18, 0x2800), ('b', 1, 'return'),
        ('h', 0x0038), *_call(0x09D52A3A), ('h', 0x2800), ('b', 0, 'return'),
        # The original pair of side masks survives switching. Check both before setting a bit.
        ('ldr', 0, PARTY_INDEXES), ('h', 0x0071, 0x5A41, 0x2905), ('b', 8, 'return'),
        ('ldr', 2, GIMMICKS), ('h', 0x6812, 0x2A00), ('b', 0, 'return'),
        ('ldr', 3, PARTY_FLAGS), ('h', 0x18D2, 0x1952, 0x7813, 0x2001, 0x4088, 0x4203),
        ('b', 1, 'return'), ('h', 0x4303, 0x7013, 0x0030, 0x2100 | ABILITY), *_call(0x08131119),
        ('ldr', 0, SCRIPTING), ('h', 0x75C6), ('ldr', 0, script), *_call(0x09D4B03C),
        ('label', 'return'), *_jump(0x09D64D0C), ('label', 'call'), ('h', 0x4718),
    ])


def _script(at):
    # Use the native Berserk per-stat routine so stage caps and other stage logic still apply.
    tail = at + 6 + 3 * 11 + 1
    data = bytearray(bytes.fromhex('3a416f6dd009'))
    for change in (0x11, 0x14, 0x13):
        data.extend(bytes.fromhex('2e8e440202') + bytes((change,)) + b'\x41' + struct.pack('<I', tail))
    data.extend(bytes.fromhex('3c89415960d00928f46dd009'))
    return bytes(data)


def _payload(at):
    script = GBA_BASE + at + len(_entry(0))
    return _entry(script) + _script(script)


def _slot(rom):
    return rom.pointer(0x1C4) + 4 * ABILITY


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 8] != BEFORE
            or rom.source[COMMAND_SLOT:COMMAND_SLOT + 4] != struct.pack('<I', GBA_BASE + COMMAND + 1)):
        raise RomError('Battle Bond requires the verified native knockout command')
    if not rom._writable(HOOK, HOOK + 8):
        rom.authorize(HOOK, HOOK + 8, 'UE55 native Battle Bond knockout command')


def install(project):
    rom = project.rom
    authorize(rom)
    if (rom.read(HOOK, 8) != BEFORE
            or rom.read(COMMAND, HOOK - COMMAND) != rom.source[COMMAND:HOOK]
            or rom.read(COMMAND_SLOT, 4) != rom.source[COMMAND_SLOT:COMMAND_SLOT + 4]
            or rom.read(KO_SCRIPT, 8) != rom.source[KO_SCRIPT:KO_SCRIPT + 8]
            or decode_text(rom.read(rom.pointer(0x1C0) + 13 * ABILITY, 13)) != '牵绊变身'):
        raise RomError('Native Battle Bond identity or knockout route differs')
    text = encode_text(DESCRIPTION)
    with rom.transaction(LABEL):
        at = _allocate_best(rom, len(_payload(0)), 0, len(rom.data))
        wording = _allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(at, _payload(at))
        rom.write(HOOK, hook(at))
        rom.write(wording, text)
        rom.write_pointer(_slot(rom), wording)
    return verify(rom.data)


def verify(image):
    rom = RomImage(image)
    payload, wording = rom.pointer(HOOK + 4) - 1, rom.pointer(_slot(rom))
    expected = _payload(payload)
    text = encode_text(DESCRIPTION)
    if (rom.read(HOOK, 8) != hook(payload) or rom.read(payload, len(expected)) != expected
            or rom.read(wording, len(text)) != text):
        raise RomError('Battle Bond replacement or description differs')
    return {'ability': ABILITY, 'species': SPECIES, 'command': COMMAND_SLOT,
            'hook': HOOK, 'payload': payload, 'text': wording}
