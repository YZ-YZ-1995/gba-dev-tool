"""Supersweet Syrup: one native entry effect per side/party slot per battle.

Rules are pinned to pokeemerald-expansion 201cbf9668b92cf66eabff8ba31aeef5314f6a1a.
The fixed-ABI Thumb helper is built by scripts/build_native_helpers.py.
The normal native stat command owns immunities, reflection and stage bounds.
"""
import hashlib
from pathlib import Path
import struct

from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

ABILITY = 373
HOOK = 0x1D47B08
BEFORE = bytes.fromhex('0e22ff32934200d1')
DESCRIPTION = '每场战斗首次出场时，使对手闪避降低一级。'
HELPERS = (
    ('activate', 218, '93e149ade998208df5a8283c8001d721df1247477821705102f15d859c987765'),
)
# Entry eligibility, native alive/side ABI, real u16 party-index consumers,
# generic stat command and presentation, and the complete stat-change function.
DEPENDENCIES = (
    (0x1D47972, 0x1D47984, 'e3a700a40713ea56e9599ab7b43bd441a3527b48110716d49850694c793417b0'),
    (0x1D47984, 0x1D47B08, '13178f686c326728fbaefadcc584cd40906d1e36f5abdbd1cbb2ed6ffad2a314'),
    (0x1D45ABC, 0x1D45B54, 'e1f2a8b0a33bb2acd80b7709f75219742d37947bfce44497246bda8ce6d54cdd'),
    (0x1D5B0A4, 0x1D5B0D8, '7d1b54a6c806f0095c3caa1dd84f2f10190e23731785f2d407a0be92dfab2daf'),
    (0x1D380C2, 0x1D380C6, 'ff2764710e6ba98474fd80ab1a276a4b1ce58b26abc16752960b15067aed7057'),
    (0x1D38104, 0x1D38108, '8fd0b6d800e3bddd5c18947dc92f4494eb588b611648666871aa955deeb10d4e'),
    (0xA6A30, 0xA6A48, 'f0b966713eff727ce16be3175cb990aa23bffa783ae03a4b1ad48e3d80a38484'),
    (0x4C9BC, 0x4C9C6, '5c75172696a8dc4120257abd0e77a088f9f62933660b4830334a33c398adca08'),
    (0x4CA8C, 0x4CA96, '360cc37286bf1606604c5be023d79d5d681d1f51acaec252fac99a58ea5fb18b'),
    (0x4CACC, 0x4CAD0, 'b403009780f66d2e16c013fef10c2e686dffb39260b0e5e8e9a2e620bdd1519b'),
    (0x1D53BE8, 0x1D53C24, '2a391e0c99092d0abfaf1dadbff8fe3460f3199bb806ea512c485d7f26d081be'),
    (0x1D52D00, 0x1D52DA8, 'e3ee0dd8e03fc6b91d1bf5725c2006894928783fadb5da16457ea6eee7920f8b'),
    (0x1D774A4, 0x1D774A8, '48feef267a1bc9b351e36676accd5d6bada0fcc39fd6b95e0d1f0362d5c8fe18'),
    (0x1D47EB0, 0x1D47EC4, 'd9c4bb74e9486477b3ea6e75d0e0d0f3218919d7e93c5fb8731898ffef744273'),
    (0x1D06DF4, 0x1D06E0A, '3a212fdd639b254e72ea2ae3c95b876dd7c4ca9ba2c562672c24c3f9f1e6d00b'),
    (0x1D06D6F, 0x1D06D76, 'b9f6802e75867b38e52dab6d52c99c40f3e2c285940e03ce8a19b1ddada7205b'),
    (0x1D6C63C, 0x1D6C940, '3d521ef82e2b2076be5861df2f123d7992cac322cf3eb8a0286fbc98419cece7'),
)


def _helper(index):
    name, size, digest = HELPERS[index]
    try:
        data = (Path(__file__).with_name('data') / ('supersweet_syrup_' + name + '.bin')).read_bytes()
    except OSError as error:
        raise RomError('Supersweet Syrup fixed-ABI helper is unavailable') from error
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise RomError('Supersweet Syrup fixed-ABI helper differs')
    return data


def entry(activate, script):
    return _assemble([
        # The jump uses r2, leaving the actual u16 ability in r3 intact.
        ('h', 0xB401), ('ldr', 0, ABILITY), ('h', 0x4283), ('b', 0, 'ours'),
        ('h', 0xBC01, 0x220E, 0x32FF, 0x4293), ('b', 0, 'equal'),
        *_jump(0x09D47B12), ('label', 'equal'), *_jump(0x09D47B10),
        ('label', 'ours'), ('h', 0xBC01, 0xB40F, 0x0038),
        ('ldr', 1, script), *_call(activate), ('h', 0x2800, 0xBC0F),
        ('b', 0, 'no'), *_jump(0x09D48548),
        ('label', 'no'), *_jump(0x09D48470), ('label', 'call'), ('h', 0x4718),
    ])


def script(base):
    # Ability activation does not execute a move's attack-cancel/Protect/
    # Substitute gates. Command 89 argument 00 uses BS_TARGET and normal
    # externally caused stat changes; it does not bypass native immunities.
    out = bytearray(bytes.fromhex('3a416f6dd009'))
    out.extend(bytes.fromhex('2e0c42020200'))
    loop = base + len(out)
    next_pointer = len(out)+1
    out.extend(b'\xE1' + b'\0'*4)
    out.extend(bytes.fromhex('2e8e44020297'))
    routine_pointer = len(out) + 1
    out.extend(b'\x41' + b'\0' * 4)
    out.extend(bytes.fromhex('2f0c42020201'))
    out.extend(b'\x28' + struct.pack('<I', loop))
    struct.pack_into('<I', out, next_pointer, base+len(out))
    out.append(0x3F)
    routine = base + len(out)
    struct.pack_into('<I', out, routine_pointer, routine)
    failed = routine + 11
    out.extend(b'\x89\x00' + struct.pack('<I', failed))
    out.extend(b'\x28' + struct.pack('<I', 0x09D06DF4))
    out.append(0x3C)
    return bytes(out)


def _parts(base):
    first = entry(0, 0)
    activate = (len(first) + 3) & ~3
    bytecode = activate + len(_helper(0))
    out = bytearray(entry(base + activate, base + bytecode))
    out.extend(b'\0' * (activate-len(out)))
    out.extend(_helper(0))
    out.extend(script(base+bytecode))
    return bytes(out), {'activate': activate, 'script': bytecode}


def hook(target):
    return bytes.fromhex('004a1047') + struct.pack('<I', GBA_BASE + target + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+8] != BEFORE:
        raise RomError('Supersweet Syrup requires the verified native entry branch')
    if not rom._writable(HOOK, HOOK+8):
        rom.authorize(HOOK, HOOK+8, 'Supersweet Syrup native entry and party-state owner')


def _identities(project):
    if (project.ability_addition.record_width != 'added_ids_u16'
            or project.ability_addition.validate()
            or decode_text(project.rom.read(project.ability_addition.layout['names']+13*ABILITY, 13)) != '甘露之蜜'):
        raise RomError('Supersweet Syrup full-width ability identity differs')


def _dependencies(project):
    from . import battle_party_tail as tail, guard_dog, clear_amulet, native_ally_abilities
    from . import wind_abilities, native_stat_abilities, orichalcum_pulse
    from . import native_stat_copy as stat_copy
    rom = project.rom
    if not tail.approved_extension(rom) or tail.validate(project):
        raise RomError('Supersweet Syrup requires the complete 130-byte native battle tail')
    replacements = []
    for owner, at, before in ((guard_dog, guard_dog.HOOKS[0], guard_dog.BEFORE[0]),
                              (clear_amulet, clear_amulet.HOOK, clear_amulet.BEFORE),
                              (native_ally_abilities, native_ally_abilities.HOOKS[3], native_ally_abilities.BEFORE[3]),
                              (wind_abilities, wind_abilities.HOOKS[2], wind_abilities.BEFORE[2]),
                              (native_stat_abilities, native_stat_abilities.HOOKS[2], native_stat_abilities.BEFORE[2]),
                              (orichalcum_pulse, orichalcum_pulse.HOOKS[0], orichalcum_pulse.BEFORE[0]),
                              (stat_copy, stat_copy.WRITER, stat_copy.BEFORE[0])):
        if rom.read(at, len(before)) != before:
            if owner.validate(project):
                raise RomError('Supersweet Syrup native stat owner differs')
            replacements.append((at, before))
    for start, end, digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Supersweet Syrup native source dependency differs')
        current = bytearray(rom.read(start, end-start))
        for at, before in replacements:
            if start <= at and at+len(before) <= end:
                current[at-start:at-start+len(before)] = before
        if hashlib.sha256(current).hexdigest() != digest:
            raise RomError('Supersweet Syrup native live dependency differs')


def _owned(rom):
    raw = rom.read(HOOK, 8)
    target = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    if target < 0 or target & 3 or raw != hook(target):
        raise RomError('Supersweet Syrup hook differs')
    program, offsets = _parts(GBA_BASE + target)
    if ((target, target+len(program)) not in rom.allocations
            or rom.read(target, len(program)) != program):
        raise RomError('Supersweet Syrup complete owned runtime differs')
    return target, program, offsets


def approved_references(rom):
    """Only pointer values inside the complete exact registered runtime."""
    if rom.read(HOOK, 8) == BEFORE:
        return {}
    try:
        from . import battle_party_tail as tail
        if rom.sha256 != VERIFIED_SHA256 or not tail.approved_extension(rom):
            return {}
        target, program, _ = _owned(rom)
        result = {HOOK+4: GBA_BASE+target+1}
        for offset in range(len(program)-3):
            value = struct.unpack_from('<I', program, offset)[0]
            if 0x08000000 <= value < 0x0E000000 and (value & 0x01FFFFFF) < len(rom.data):
                result[target+offset] = value
        return result
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    from .ability_summary_text import matches_text
    try:
        rom = project.rom
        if rom.read(HOOK, 8) == BEFORE:
            return []
        authorize(rom)
        _owned(rom)
        _identities(project)
        _dependencies(project)
        at = rom.pointer(project.ability_addition.layout['descriptions']+4*ABILITY)
        expected = encode_text(DESCRIPTION)
        if (at, at+len(expected)) not in rom.allocations or not matches_text(rom, at, expected):
            raise RomError('Supersweet Syrup description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Supersweet Syrup: '+str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 8) != BEFORE:
        raise RomError('Supersweet Syrup entry hook has already changed')
    _identities(project)
    _dependencies(project)
    with rom.transaction('Reuse native evasion lowering once per battle party slot for Supersweet Syrup'):
        placeholder, _ = _parts(GBA_BASE)
        at = _allocate_best(rom, len(placeholder), 0, len(rom.data))
        program, offsets = _parts(GBA_BASE+at)
        rom.write(at, program)
        rom.write(HOOK, hook(at))
        encoded = encode_text(DESCRIPTION)
        text = _allocate_best(rom, len(encoded), 0, len(rom.data))
        rom.write(text, encoded)
        rom.write_pointer(project.ability_addition.layout['descriptions']+4*ABILITY, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'ability': ABILITY, 'code': at, 'code_bytes': len(program), 'text': text,
            'bytes': len(program)+len(encoded), 'offsets': offsets,
            'heap_offset': 0x12C, 'heap_mask': 0x0FFF, 'bespoke_aroma_message': False}
