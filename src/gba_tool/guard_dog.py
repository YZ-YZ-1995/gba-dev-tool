"""Reuse native Intimidate stages and Suction Cups checks for Guard Dog."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .gimmighoul_evolution import _assemble
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY = 350
HOOKS = (0x1D6C690, 0x1D551E4, 0x1D5102C)
BEFORE = (bytes.fromhex('9a7e9d4b1970f839'), bytes.fromhex('002814d020680e4f'),
          bytes.fromhex('f8f7c4fb0028e0d1'))
DESCRIPTION = '受到威吓时攻击提高，不会被强制替换。'


def code(index):
    jump = lambda target: [('h', 0xB401), ('ldr', 0, target | 1),
                           ('h', 0x4686, 0xBC01, 0x4770)]
    if index == 0:
        return _assemble([
            ('ldr', 3, 0x02024474), ('h', 0xB403, 0x7E9A),
            ('ldr', 0, ABILITY), ('h', 0x4284),
            ('b', 1, 'old'), ('h', 0x2A91), ('b', 1, 'old'),
            ('ldr', 0, 0x02024218), ('h', 0x6800, 0x30FF, 0x7D40, 0x2120, 0x4208),
            ('b', 0, 'old'), ('h', 0x2211, 0x769A),
            ('label', 'old'), ('h', 0xBC03), ('ldr', 3, 0x02022F58),
            ('h', 0x7019, 0x39F8), *jump(0x09D6C698),
        ])
    if index == 1:
        return _assemble([
            ('h', 0x2800), ('b', 1, 'yes'), ('h', 0x2E15), ('b', 1, 'no'),
            ('h', 0xB40E, 0x0028), ('ldr', 1, 0x0202420B), ('h', 0x7809),
            ('ldr', 2, ABILITY), ('ldr', 3, 0x09D61905), ('bl', 'call'),
            ('h', 0xBC0E, 0x2800), ('b', 0, 'no'),
            # The native jumpifability command records r6 as the displayed ability.
            ('ldr', 6, ABILITY), ('label', 'yes'), ('h', 0x6820),
            ('ldr', 7, 0x0203F008), *jump(0x09D551EC),
            ('label', 'no'), *jump(0x09D55212),
            ('label', 'call'), ('h', 0x4718),
        ])
    if index == 2:
        return _assemble([
            ('h', 0xB41E, 0x0004), ('ldr', 3, 0x09D497B9), ('bl', 'call'),
            ('h', 0x2800), ('b', 1, 'done'),
            ('h', 0x0020), ('ldr', 1, ABILITY), ('ldr', 3, 0x09D497B9), ('bl', 'call'),
            ('label', 'done'), ('h', 0xBC1E, 0x2800), ('b', 1, 'blocked'),
            *jump(0x09D51034), ('label', 'blocked'), *jump(0x09D50FF6),
            ('label', 'call'), ('h', 0x4718),
        ])
    raise RomError('Unknown Guard Dog native hook')


def entry(index):
    return code(index)


def hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[at:at + 8] != old for at, old in zip(HOOKS, BEFORE)):
        raise RomError('Guard Dog requires the verified native Intimidate and forced-switch checks')
    for at in HOOKS:
        if not rom._writable(at, at + 8):
            rom.authorize(at, at + 8, 'UE55 Guard Dog native ability checks')


def validate(project):
    try:
        rom = project.rom
        actual = tuple(rom.read(at, 8) for at in HOOKS)
        if actual == BEFORE:
            return []
        for index, raw in enumerate(actual):
            target = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
            expected = entry(index)
            if (raw != hook(target) or (target, target + len(expected)) not in rom.allocations
                    or rom.read(target, len(expected)) != expected):
                raise RomError('Guard Dog hook or allocated code differs')
        names = project.ability_addition.layout['names']
        if (project.ability_addition.record_width != 'added_ids_u16'
                or decode_text(rom.read(names + 13 * ABILITY, 13)) != '看门犬'):
            raise RomError('Guard Dog requires its full-width ability identity')
        expected = encode_text(DESCRIPTION)
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        if ((text, text + len(expected)) not in rom.allocations
                or not matches_text(rom, text, expected)):
            raise RomError('Guard Dog description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Guard Dog: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    names = project.ability_addition.layout['names']
    if (tuple(rom.read(at, 8) for at in HOOKS) != BEFORE
            or project.ability_addition.record_width != 'added_ids_u16'
            or decode_text(rom.read(names + 13 * ABILITY, 13)) != '看门犬'):
        raise RomError('Guard Dog needs untouched hooks and its added ability ID')
    targets = []
    with rom.transaction('Reuse native Intimidate and Suction Cups for Guard Dog'):
        for index, hook_at in enumerate(HOOKS):
            payload = entry(index)
            target = _allocate_best(rom, len(payload), 0, len(rom.data))
            rom.write(target, payload)
            rom.write(hook_at, hook(target))
            targets.append(target)
        description = encode_text(DESCRIPTION)
        text = rom.allocate(len(description))
        rom.write(text, description)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'code': targets, 'text': text, 'bytes': sum(len(entry(i)) for i in range(len(HOOKS))) + len(description)}
