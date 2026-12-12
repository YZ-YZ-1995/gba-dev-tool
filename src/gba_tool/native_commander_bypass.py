"""Apply Commander target checks to four native scripts without accuracy commands."""

import struct

from . import native_commander as commander
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


PSYCH_UP, HELPING_HAND, ACUPRESSURE, ALLY_SWITCH = 244, 270, 367, 502
PSYCH_SITE, PSYCH_NATIVE = 0x2D9BA4, 0x08054135
PSYCH_BEFORE = bytes.fromhex('bd1c9f2d08')
PSYCH_SCRIPT = b'\x83\x69\0' + PSYCH_BEFORE + b'\x28' + struct.pack('<I', GBA_BASE + PSYCH_SITE + 5)
HOOKS = (
    (0x1D77464, 0x08054E0D, HELPING_HAND, 0x2DA210, bytes.fromhex('000203d11c9f2d08')),
    (0x1D79FF4, 0x09D66215, ACUPRESSURE, 0x1D04BD8, bytes.fromhex('0002038369001c9f2d08')),
    (0x1D79FC8, 0x09D65C09, ALLY_SWITCH, 0x1D04D05, bytes.fromhex('00835e001a9f2d080203')),
)


def gate(state, native, move):
    actor = commander.ATTACKER if move in (HELPING_HAND, ALLY_SWITCH) else commander.TARGET
    partner = (() if move != HELPING_HAND else (
        *_call(0x080A6A45), ('h', 0x2102, 0x4048), *_call(0x080A6A55),
    ))
    # Ally Switch tests the user's binding. Helping Hand performs its own
    # native ally selection after this gate. The other two already have a target.
    mask = 0x11 if move == ALLY_SWITCH else 1
    failure = 0x082D9F1A if move == ALLY_SWITCH else 0x082D9F1C
    # Psych Up enters through this subcommand, then uses the original copy
    # opcode's five-byte script instruction so Dragon Cheer keeps its owner.
    psych = (() if move != ACUPRESSURE else (
        ('b', 0, 'target'), ('ldr', 1, PSYCH_UP), ('h', 0x4288),
    ))
    psych_native = (() if move != ACUPRESSURE else (
        ('ldr', 0, commander.CURRENT_MOVE), ('h', 0x8800), ('ldr', 1, PSYCH_UP),
        ('h', 0x4288), ('b', 1, 'regular'), ('ldr', 3, PSYCH_NATIVE), ('b', 14, 'tail'),
        ('label', 'regular'),
    ))
    return _assemble([
        ('h', 0xB50F), ('ldr', 0, commander.CURRENT_MOVE), ('h', 0x8800),
        ('ldr', 1, move), ('h', 0x4288), *psych, ('b', 1, 'native'),
        ('label', 'target'), ('ldr', 0, actor), ('h', 0x7800), *partner, *_call(state),
        ('h', 0x2100 | mask, 0x4208), ('b', 0, 'native'),
        ('ldr', 0, commander.CURSOR), ('ldr', 1, failure), ('h', 0x6001, 0xBD0F),
        ('label', 'native'), *psych_native,
        ('ldr', 3, native), ('label', 'tail'), ('h', 0x469C, 0xBC0F, 0xBC08, 0x469E, 0x4760),
        ('label', 'call'), ('h', 0x4718),
    ])


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[PSYCH_SITE:PSYCH_SITE + 5] != PSYCH_BEFORE
            or rom.source[0x1D77414:0x1D77418] != struct.pack('<I', PSYCH_NATIVE)):
        raise RomError('Commander bypass checks require the verified base ROM')
    if not rom._writable(PSYCH_SITE, PSYCH_SITE + 5):
        rom.authorize(PSYCH_SITE, PSYCH_SITE + 5, 'Commander Psych Up script branch')
    for site, original, _, effect, data in HOOKS:
        if (rom.source[site:site + 4] != struct.pack('<I', original)
                or rom.source[effect:effect + len(data)] != data):
            raise RomError('Commander bypass command or effect source differs')
        if not rom._writable(site, site + 4):
            rom.authorize(site, site + 4, 'Commander accuracy-bypass checks')


def programs(rom):
    if (rom.read(0x1D77414, 4) != struct.pack('<I', PSYCH_NATIVE)
            or rom.read(PSYCH_SITE - 3, 3) != bytes.fromhex('000203')):
        raise RomError('Commander Psych Up native copy command differs')
    state = GBA_BASE + commander.owner(rom)['state']
    for site, original, move, effect, data in HOOKS:
        if rom.read(effect, len(data)) != data:
            raise RomError(f'Commander bypass move script differs for {move}')
        yield site, gate(state, original, move)


def owner(rom):
    script = rom.pointer(PSYCH_SITE + 1)
    if (rom.read(PSYCH_SITE, 1) != b'\x28' or (script, script + len(PSYCH_SCRIPT)) not in rom.allocations
            or rom.read(script, len(PSYCH_SCRIPT)) != PSYCH_SCRIPT):
        raise RomError('Commander Psych Up script differs')
    for site, data in programs(rom):
        at = rom.pointer(site) - 1
        if at & 3 or (at, at + len(data)) not in rom.allocations or rom.read(at, len(data)) != data:
            raise RomError(f'Commander bypass runtime differs at {site:#x}')


def validate(project):
    rom = project.rom
    if (rom.read(PSYCH_SITE, 5) == PSYCH_BEFORE
            and all(rom.read(site, 4) == struct.pack('<I', original) for site, original, *_ in HOOKS)):
        return []
    try:
        owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Commander bypass: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if (rom.read(PSYCH_SITE, 5) != PSYCH_BEFORE
            or any(rom.read(site, 4) != struct.pack('<I', original) for site, original, *_ in HOOKS)):
        raise RomError('Commander bypass checks require the original command pointers')
    patches = tuple(programs(rom))
    with rom.transaction('Check Commander during native moves without accuracy commands'):
        script = _allocate_best(rom, len(PSYCH_SCRIPT), 0, len(rom.source))
        rom.write(script, PSYCH_SCRIPT)
        rom.write(PSYCH_SITE, b'\x28' + struct.pack('<I', GBA_BASE + script))
        for site, data in patches:
            at = _allocate_best(rom, len(data), 0, len(rom.source))
            rom.write(at, data)
            rom.write_pointer(site, at + 1)
        owner(rom)
    return {'moves': [PSYCH_UP, *(hook[2] for hook in HOOKS)],
            'bytes': len(PSYCH_SCRIPT) + sum(len(raw) for _, raw in patches), 'extra_ram': 0}
