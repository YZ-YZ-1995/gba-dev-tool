"""Reuse the native battle RNG for Fickle Beam's occasional double power."""
import struct

from . import dragonize, gen9, native_temper_flare
from .adapters import encode_text
from .gimmighoul_evolution import _assemble
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

MOVE = 994
ROW = bytes.fromhex('005010640500000032000109')
DESCRIPTION = '有时会发出两倍威力的光束。'
ACCURACY_COMMAND, ACCURACY_NATIVE = 0x1D77124, 0x09D48D05
CURSOR, CURRENT_MOVE, DYNAMIC_POWER, BATTLE = 0x02024214, 0x020241EA, 0x02024400, 0x02024218
ACCURACY_SCRIPT = 0x09D060B7
ACCURACY_BYTES = bytes.fromhex('015e8a2d080000')
CUE = bytes.fromhex('10ab00124000')  # Stock “集中了力量！” and its normal wait.
STRING_SLOT, STRING_ADDRESS = 0x5CC4EC, 0x085CAB37
STRING = bytes.fromhex('fd0ffe059a10a1089e087908923cff')
EVIDENCE = ((0x1D5FF0C, 'f0b51500002289b01e000eab1f88b44b03900491'),
            (0x1D5FF42, 'fef75dfb0f9b00900193'),
            (0x1D604DC, '0191039900913100fff712fd'),
            (0x1D6EE58, '002301930b9b3a000093210033000298f1f750f8'))


def code(old, *, collision=False, action_roll=False):
    prefix = [('h', 0x0C1C, 0xB401)]
    if collision:
        prefix += [('ldr', 0, 965), ('h', 0x4285), ('b', 0, 'collision'),
                   ('ldr', 0, 966), ('h', 0x4285), ('b', 1, 'ordinary'),
                   ('label', 'collision'), ('h', 0x2F40), ('b', 9, 'ordinary'),
                   ('h', 0x2485), ('label', 'ordinary')]
    if action_roll:
        random_power = [('ldr', 0, DYNAMIC_POWER), ('h', 0x8800, 0x28A0), ('b', 1, 'normal')]
    else:
        random_power = [('h', 0xB40E, 0x2064), ('ldr', 3, 0x09D4536D), ('bl', 'call'),
                        ('h', 0x281E, 0xBC0E), ('b', 2, 'normal')]
    return _assemble(prefix + [
        ('ldr', 0, MOVE), ('h', 0x4285), ('b', 1, 'normal'),
        # Parent damage caller passes zero for AI estimates and one for battle execution.
        ('h', 0x9818, 0x2800), ('b', 0, 'normal'),
        *random_power, ('h', 0x24A0),
        ('label', 'normal'), ('ldr', 0, native_temper_flare.MOVE), ('h', 0x4285),
        ('ldr', 3, old + 8 | 1), ('h', 0x4718),
    ] + ([] if action_roll else [('label', 'call'), ('h', 0x4718)]))


def _action(cue):
    return _assemble([
        ('h', 0xB510), ('ldr', 4, CURSOR), ('h', 0x6820), ('ldr', 1, ACCURACY_SCRIPT),
        ('h', 0x4288), ('b', 1, 'stock'),
        ('ldr', 0, CURRENT_MOVE), ('h', 0x8800), ('ldr', 1, MOVE),
        ('h', 0x4288), ('b', 1, 'stock'),
        # Parental Bond goes back through accuracy for its second strike.
        ('ldr', 0, BATTLE), ('h', 0x6800, 0x30F5, 0x7800, 0x2103, 0x4008, 0x2801),
        ('b', 0, 'stock'),
        ('h', 0x2064), ('ldr', 3, 0x09D4536D), ('bl', 'call'),
        # Reuse Magnitude's native per-action dynamic base power. The original
        # accuracy paths may return repeatedly, so move the boosted hit's
        # copied command to its own cursor, outside the once-per-action gate.
        ('ldr', 1, DYNAMIC_POWER), ('h', 0x281E), ('b', 2, 'ordinary'),
        ('h', 0x20A0, 0x8008), ('ldr', 0, cue), ('h', 0x6020, 0xBD10),
        ('label', 'ordinary'), ('h', 0x2050, 0x8008),
        ('ldr', 0, cue + len(CUE)), ('h', 0x6020),
        ('label', 'stock'), ('h', 0xBC10, 0xBC08, 0x469E),
        ('ldr', 3, ACCURACY_NATIVE), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ])


def action_payload(address):
    script = address + len(_action(0))
    return (_action(script) + CUE + ACCURACY_BYTES
            + struct.pack('<BI', 0x28, ACCURACY_SCRIPT + len(ACCURACY_BYTES)), script)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[ACCURACY_COMMAND:ACCURACY_COMMAND + 4] != struct.pack('<I', ACCURACY_NATIVE)
            or rom.source[STRING_SLOT:STRING_SLOT + 4] != struct.pack('<I', STRING_ADDRESS)
            or rom.source[STRING_ADDRESS - GBA_BASE:STRING_ADDRESS - GBA_BASE + len(STRING)] != STRING):
        raise RomError('Fickle Beam requires verified native accuracy and battle text')
    if not rom._writable(ACCURACY_COMMAND, ACCURACY_COMMAND + 4):
        rom.authorize(ACCURACY_COMMAND, ACCURACY_COMMAND + 4, 'Fickle Beam once-per-action accuracy preparation')


def approves_action(rom):
    entry = rom.pointer(ACCURACY_COMMAND)
    if entry == ACCURACY_NATIVE - GBA_BASE:
        return False
    at = entry - 1
    payload, _ = action_payload(GBA_BASE + at)
    if (rom.sha256 != VERIFIED_SHA256 or at % 4 or (at, at + len(payload)) not in rom.allocations
            or rom.read(at, len(payload)) != payload):
        raise RomError('Fickle Beam action script or allocation differs')
    for start, end in ((ACCURACY_SCRIPT - GBA_BASE - 1, ACCURACY_SCRIPT - GBA_BASE + len(ACCURACY_BYTES)),
                       (STRING_SLOT, STRING_SLOT + 4),
                       (STRING_ADDRESS - GBA_BASE, STRING_ADDRESS - GBA_BASE + len(STRING)),
                       (0x1D604E8, 0x1D604F4),
                       (0x53E34, 0x53E3C), (0x53EA8, 0x53EAC)):
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError('Fickle Beam native hit, text or dynamic power dependency differs')
    return True


def upgrade_action_cue(project):
    rom = project.rom
    authorize(rom)
    old = rom.pointer(native_temper_flare.HOOK + 4) - 1
    previous = rom.pointer(old + 4) - 1
    before = code(GBA_BASE + old, collision=True)
    after = code(GBA_BASE + old, collision=True, action_roll=True)
    if (rom.read(ACCURACY_COMMAND, 4) != struct.pack('<I', ACCURACY_NATIVE)
            or native_temper_flare.validate(project) or rom.read(previous, len(before)) != before):
        raise RomError('Fickle Beam requires the existing verified shared move power owner')
    with rom.transaction('Show the heightened Fickle Beam and use its roll throughout the action'):
        cue_size = len(action_payload(GBA_BASE)[0])
        cue_at = dragonize._allocate_best(rom, cue_size, 0, len(rom.data))
        payload, _ = action_payload(GBA_BASE + cue_at)
        rom.write(cue_at, payload)
        rom.write_pointer(ACCURACY_COMMAND, cue_at + 1)
        rom.release(previous, previous + len(before))
        power_at = dragonize._allocate_best(rom, len(after), 0, len(rom.data))
        rom.write(power_at, after)
        rom.write(old, native_temper_flare.hook(GBA_BASE + power_at))
        if native_temper_flare.validate(project) or not approves_action(rom):
            raise RomError('Fickle Beam action update did not resolve')
    return {'move': MOVE, 'cue': cue_at, 'power': power_at,
            'net_bytes': cue_size + len(after) - len(before)}


def validate_extension(rom, old, descriptions):
    expected = native_temper_flare.entry()
    raw = rom.read(old, 8)
    if raw == expected[:8]:
        return False
    if raw[:4] != bytes.fromhex('004c2047'):
        raise RomError('Fickle Beam power extension hook differs')
    at = struct.unpack('<I', raw[4:])[0] - GBA_BASE - 1
    program = code(GBA_BASE + old)
    text = encode_text(DESCRIPTION)
    desc = rom.pointer(descriptions + (MOVE - 1) * 4)
    stats = rom.pointer(0x1CC)
    if ((at, at + len(program)) not in rom.allocations or rom.read(at, len(program)) != program):
        from .native_collision_course import validate_extension as validate_collision
        if not validate_collision(rom, old, at, descriptions):
            raise RomError('Fickle Beam extension helper differs')
    if (rom.read(stats + MOVE * 12, 12) != ROW
            or (desc, desc + len(text)) not in rom.allocations or rom.read(desc, len(text)) != text):
        raise RomError('Fickle Beam power extension or description differs')
    return True


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'fickle_beam')
    if (rom.sha256 != VERIFIED_SHA256 or manager.layout['count'] <= MOVE
            or source['fields'] != {'power': 80, 'accuracy': 100, 'pp': 5, 'priority': 0}
            or source['type_name'] != 'DRAGON' or source['category_name'] != 'SPECIAL'
            or source['reference_effect'] != 'EFFECT_FICKLE_BEAM'
            or any(rom.source[at:at + len(bytes.fromhex(expected))] != bytes.fromhex(expected)
                   for at, expected in EVIDENCE)
            or rom.read(manager.offset('stats') + MOVE * 12, 12) != ROW
            or rom.read(ANIMATIONS + MOVE * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or project.adapter.get_record('moves', MOVE)['name'].strip() != '随机光'
            or rom.pointer(manager.offset('descriptions') + (MOVE - 1) * 4)
            != int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
            or native_temper_flare.validate(project)):
        raise RomError('Fickle Beam pinned numeric slot or existing power dispatch differs')
    raw = rom.read(native_temper_flare.HOOK, 8)
    old = struct.unpack('<I', raw[4:])[0] - GBA_BASE - 1
    if raw != native_temper_flare.hook(GBA_BASE + old) or rom.read(old, len(native_temper_flare.entry())) != native_temper_flare.entry():
        raise RomError('Temper Flare helper is absent or modified')
    with rom.transaction('Reuse battle RNG for Fickle Beam'):
        program = code(GBA_BASE + old)
        at = dragonize._allocate_best(rom, len(program), 0, len(rom.data))
        rom.write(at, program)
        rom.write(old, native_temper_flare.hook(GBA_BASE + at))
        text = encode_text(DESCRIPTION)
        desc = dragonize._allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(desc, text)
        rom.write_pointer(manager.offset('descriptions') + (MOVE - 1) * 4, desc)
        if native_temper_flare.validate(project):
            raise RomError('Fickle Beam extension failed validation')
    return {'move': MOVE, 'helper': at, 'power': '80; 160 on a native 30% roll',
            'description': desc, 'full_battle_verified': False}

