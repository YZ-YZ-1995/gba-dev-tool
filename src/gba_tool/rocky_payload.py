"""Reuse native type-specific power and attacking-stat modifiers."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .gimmighoul_evolution import _assemble
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

ABILITY_ID = 351
HOOK = 0x1D5F0D6
BEFORE = bytes.fromhex('a32b00d1')
DESCRIPTION = '岩石属性的招式威力会提高。'
SIZE = 68
FIRE_MANE_ID = 386
FIRE_DESCRIPTION = '火属性的招式威力会提高。'
FIRE_SIZE = 36
FIRE_STAT_DESCRIPTION = '使用火属性招式时，攻击或特攻会提高。'
FIRE_STAT_HOOK = 0x1D5F938
FIRE_STAT_BEFORE = bytes.fromhex('6200d35a0004000c')
FIRE_STAT_DEPENDENCIES = (
    (0x1D5F870, 0x1D5F896),  # Type at sp+0x10 and Attack or Sp. Atk selection.
    (0x1D5F910, FIRE_STAT_HOOK),  # Original effective-ability gate and raw ability table load.
    (0x1D5FAEE, 0x1D5FAF2),  # Existing 1.5 attacking-stat modifier.
    (0x1D5FB04, 0x1D5FB08),  # Full-width ability table literal.
    (0x1D5FB18, 0x1D5FB60),  # Existing continuation for sunny partner abilities.
    (0x1D5E2C8, 0x1D5E2DE),  # Native half-down stat modifier application.
)


def _bl(at, target):
    delta = target - at - 4
    if delta % 2 or not -(1 << 22) <= delta < 1 << 22:
        raise RomError('Rocky Payload code is outside Thumb BL range')
    return struct.pack('<HH', 0xF000 | ((delta >> 12) & 0x7FF),
                       0xF800 | ((delta >> 1) & 0x7FF))


def _bl_target(at, data):
    first, second = struct.unpack('<HH', data)
    if first & 0xF800 != 0xF000 or second & 0xF800 != 0xF800:
        raise RomError('Rocky Payload hook is not a Thumb BL')
    delta = ((first & 0x7FF) << 12) | ((second & 0x7FF) << 1)
    if delta & (1 << 22):
        delta -= 1 << 23
    return at + 4 + delta


def code():
    # Preserve the old comparison flags and r0 when resuming the native switch.
    words = [0xB401, 0, 0x4283, 0xD109, 0x2D05, 0xD103,
             0, 0x4686, 0xBC01, 0x4770, 0, 0x4686, 0xBC01, 0x4770,
             0x2BA3, 0xD103, 0, 0x4686, 0xBC01, 0x4770, 0, 0x4686, 0xBC01, 0x4770]
    literals = [ABILITY_ID, 0x09D5F29F, 0x09D5F28D, 0x09D5F0DB, 0x09D5F0DD]
    for instruction, literal in ((1, 0), (6, 1), (10, 2), (16, 3), (20, 4)):
        offset = 48 + literal * 4 - ((instruction * 2 + 4) & ~3)
        words[instruction] = 0x4800 | offset // 4
    result = struct.pack('<24H5I', *words, *literals)
    assert len(result) == SIZE
    return result


def fire_code():
    # Historical Fire Mane base-power extension, identified during upgrade.
    return struct.pack('<12H3I', 0xB401, 0x4805, 0x4283, 0xD105,
                       0x2D0A, 0xD103, 0x4803, 0x4686, 0xBC01, 0x4770,
                       0x4802, 0x4770, FIRE_MANE_ID, 0x09D5F29F, ABILITY_ID)


def fire_stat_code():
    return _assemble([
        ('h', *struct.unpack('<4H', FIRE_STAT_BEFORE)),
        ('h', 0xB402), ('ldr', 1, FIRE_MANE_ID), ('h', 0x428B), ('b', 1, 'legacy'),
        ('h', 0x9905, 0x290A), ('b', 1, 'legacy'),  # Effective move type after saving r1.
        ('ldr', 1, 0x09D5FAEF), ('h', 0x468E, 0xBC02, 0x4770),
        ('label', 'legacy'), ('ldr', 1, 0x09D5F941), ('h', 0x468E, 0xBC02, 0x4770),
    ])


def fire_stat_hook(target):
    # r2 is initialized by the first displaced instruction.
    return struct.pack('<HHI', 0x4A00, 0x4710, GBA_BASE + target + 1)


def _fire_stat_dependencies(rom):
    from . import champions_flash_fire

    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[FIRE_STAT_HOOK:FIRE_STAT_HOOK + 8] != FIRE_STAT_BEFORE):
        raise RomError('Fire Mane requires the verified native attacking-stat path')
    for start, end in FIRE_STAT_DEPENDENCIES:
        native = rom.source[start:end]
        live = rom.read(start, end-start)
        hook = champions_flash_fire.HOOK
        before = champions_flash_fire.BEFORE
        if start <= hook < end and rom.read(hook, len(before)) != before:
            champions_flash_fire.owner(rom)
            at = hook-start
            live = live[:at] + before + live[at+len(before):]
        if live != native:
            raise RomError('Fire Mane requires the verified native attacking-stat path')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 4] != BEFORE:
        raise RomError('Rocky Payload requires the verified UE55 power-dispatch instructions')
    rom.authorize(HOOK, HOOK + 4, 'UE55 Rocky Payload power dispatch')
    if not rom._writable(FIRE_STAT_HOOK, FIRE_STAT_HOOK + 8):
        rom.authorize(FIRE_STAT_HOOK, FIRE_STAT_HOOK + 8, 'Fire Mane attacking-stat dispatch')


def _power_owner(rom):
    at = _bl_target(GBA_BASE + HOOK, rom.read(HOOK, 4)) - GBA_BASE
    actual = rom.read(at, SIZE)
    expected = code()
    if (at, at + SIZE) not in rom.allocations or actual[4:] != expected[4:]:
        raise RomError('Rocky Payload code differs from its complete registered allocation')
    if actual[:4] == expected[:4]:
        return at, False
    extension = _bl_target(GBA_BASE + at, actual[:4]) - GBA_BASE
    if ((extension, extension + FIRE_SIZE) not in rom.allocations
            or rom.read(extension, FIRE_SIZE) != fire_code()):
        raise RomError('Fire Mane power extension differs from its registered allocation')
    return at, True


def _stat_owner(rom):
    raw = rom.read(FIRE_STAT_HOOK, 8)
    if raw == FIRE_STAT_BEFORE:
        return False
    at = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    payload = fire_stat_code()
    if (raw != fire_stat_hook(at) or (at, at + len(payload)) not in rom.allocations
            or rom.read(at, len(payload)) != payload):
        raise RomError('Fire Mane attacking-stat hook or its complete allocation differs')
    _fire_stat_dependencies(rom)
    return True


def _check_identity(project, ability, name):
    names = project.ability_addition.layout['names']
    if (project.adapter.ability_count <= ability
            or decode_text(project.rom.read(names + 13 * ability, 13)) != name):
        raise RomError(f'Ability ID {ability} is missing or has a different name')


def _check_text(project, ability, description):
    rom = project.rom
    descriptions = project.ability_addition.layout['descriptions']
    text = rom.pointer(descriptions + 4 * ability)
    expected = encode_text(description)
    if (text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected):
        raise RomError(f'Ability ID {ability} description differs from its registered text')


def validate(project):
    rom = project.rom
    try:
        stat = _stat_owner(rom)
        if rom.read(HOOK, 4) == BEFORE:
            if stat:
                raise RomError('Fire Mane stat hook requires native Rocky Payload ownership')
            return []
        _, power = _power_owner(rom)
        if stat and power:
            raise RomError('Fire Mane cannot have both power and attacking-stat hooks')
        if stat or power:
            _check_identity(project, FIRE_MANE_ID, '火焰鬃毛')
            _check_text(project, FIRE_MANE_ID, FIRE_STAT_DESCRIPTION if stat else FIRE_DESCRIPTION)
        _check_identity(project, ABILITY_ID, '搬岩')
        _check_text(project, ABILITY_ID, DESCRIPTION)
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Rocky Payload: {error}'}]


def install(project):
    rom = project.rom
    if rom.sha256 != VERIFIED_SHA256 or rom.read(HOOK, 4) != BEFORE:
        raise RomError('Rocky Payload requires the untouched verified power dispatch')
    names = project.ability_addition.layout['names']
    if project.adapter.ability_count <= ABILITY_ID or decode_text(rom.read(names + 13 * ABILITY_ID, 13)) != '搬岩':
        raise RomError('Rocky Payload ID 351 is missing or has a different name')
    description = encode_text(DESCRIPTION)
    with rom.transaction('Reuse native type boost for Rocky Payload'):
        lower, upper = HOOK + 4 - (1 << 22), HOOK + 4 + (1 << 22)
        at = None
        pools = [(a, b) for a, b, _ in rom.free_ranges] + rom.recycled_ranges
        for start, end in pools:
            cursor = (max(start, lower) + 3) & ~3
            end = min(end, upper)
            for a, b in sorted(rom.allocations) + [(end, end)]:
                if b <= cursor:
                    continue
                if cursor + SIZE <= min(a, end):
                    at = rom.allocate(SIZE, 4, at=cursor)
                    break
                if cursor < b:
                    cursor = (b + 3) & ~3
            if at is not None:
                break
        if at is None:
            raise RomError('No approved space within Thumb branch reach for Rocky Payload')
        text = rom.allocate(len(description))
        rom.write(at, code())
        rom.write(text, description)
        rom.write(HOOK, _bl(GBA_BASE + HOOK, GBA_BASE + at))
        descriptions = project.ability_addition.layout['descriptions']
        rom.write_pointer(descriptions + 4 * ABILITY_ID, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return at


def _install_fire_stat(project, *, upgrade):
    from .dragonize import _allocate_best

    rom = project.rom
    issues = validate(project)
    if issues:
        raise RomError(issues[0]['message'])
    if rom.read(HOOK, 4) == BEFORE or rom.read(FIRE_STAT_HOOK, 8) != FIRE_STAT_BEFORE:
        raise RomError('Fire Mane requires installed Rocky Payload and an untouched stat hook')
    at, power = _power_owner(rom)
    if power != upgrade:
        raise RomError('Fire Mane power owner has the wrong version for this operation')
    _fire_stat_dependencies(rom)
    _check_identity(project, FIRE_MANE_ID, '火焰鬃毛')
    authorize(rom)
    with rom.transaction('Use native attacking-stat boost for Fire Mane'):
        payload = fire_stat_code()
        extension = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(extension, payload)
        if upgrade:
            rom.write(at, code()[:4])
        description = encode_text(FIRE_STAT_DESCRIPTION)
        text = _allocate_best(rom, len(description), 0, len(rom.data))
        rom.write(text, description)
        descriptions = project.ability_addition.layout['descriptions']
        rom.write_pointer(descriptions + 4 * FIRE_MANE_ID, text)
        rom.write(FIRE_STAT_HOOK, fire_stat_hook(extension))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return extension


def install_fire_mane(project):
    return _install_fire_stat(project, upgrade=False)


def upgrade_fire_mane_stat(project):
    """Move an exactly recognized legacy installation to the attacking-stat path."""
    return _install_fire_stat(project, upgrade=True)
