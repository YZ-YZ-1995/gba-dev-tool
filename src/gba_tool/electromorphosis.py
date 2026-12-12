"""Reuse the native Charge volatile state for Electromorphosis."""
import struct
from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .thermal_exchange import veneer

ABILITY = 355
HOOK = 0x1D469AA
BEFORE = bytes.fromhex('31d8f12c')
DESCRIPTION = '受到攻击时进入充电状态。'


def entry(bypass):
    # Reuse the shared native substitute-bypass helper before setting Charge.
    words = [0xbc08, 0x46c0]  # restore the veneer-saved r3
    labels, branches, literals = {}, [], []
    def emit(*values): words.extend(values)
    def label(name): labels[name] = len(words) * 2
    def branch(cond, name):
        branches.append((len(words), cond, name)); emit(0)
    def literal(reg, val):
        literals.append((len(words), reg, val)); emit(0)
    def jump(dest):
        # Each destination replaces r3 before reading it or returns immediately.
        literal(3, dest | 1); emit(0x4718)
    emit(0xb40f); literal(0, ABILITY); emit(0x4284); branch(1, 'legacy')
    emit(0x2e00); branch(0, 'done')  # no trigger after fainting
    emit(0xb440); literal(6, 0x0202420b)
    call = len(words); emit(0, 0, 0xbc40)
    branch(1, 'done')
    literal(0, 0x020242ac)
    emit(0x00b9, 0x1840, 0x6801, 0x2280, 0x0092, 0x4311, 0x6001)
    literal(0, 0x020242bc)
    emit(0x00f9, 0x1bc9, 0x0089, 0x1840, 0x2222, 0x7482)
    label('done'); emit(0xbc0f); jump(0x09d4854c)
    label('legacy'); emit(0xbc0f, 0x2cf5); branch(8, 'high')
    emit(0x2cf1); jump(0x09d469ae)
    label('high'); jump(0x09d46a10)
    label('substitute'); literal(3, bypass | 1); emit(0x4718)
    words[call:call+2] = struct.unpack('<HH', _bl(call * 2, labels['substitute']))
    for pos, cond, name in branches:
        delta = labels[name] - (pos * 2 + 4)
        if delta % 2 or not -256 <= delta <= 254: raise RomError('Charge branch out of range')
        words[pos] = 0xd000 | cond << 8 | ((delta // 2) & 0xff)
    if len(words) % 2: emit(0x46c0)
    data = bytearray(struct.pack('<' + 'H' * len(words), *words))
    for pos, reg, val in literals:
        off = len(data) - ((pos * 2 + 4) & ~3)
        if off % 4 or not 0 <= off <= 1020: raise RomError('Charge literal out of range')
        struct.pack_into('<H', data, pos * 2, 0x4800 | reg << 8 | off // 4)
        data.extend(struct.pack('<I', val))
    return bytes(data)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+4] != BEFORE:
        raise RomError('Electromorphosis requires the verified hit dispatcher')
    rom.authorize(HOOK, HOOK+4, 'UE55 Electromorphosis hit dispatcher')


def validate(project):
    rom = project.rom
    try:
        hook = rom.read(HOOK, 4)
        if hook == BEFORE: return []
        near = _bl_target(GBA_BASE + HOOK, hook) - GBA_BASE
        raw = rom.read(near, 12)
        target = struct.unpack('<I', raw[8:])[0] - GBA_BASE - 1
        from .spicy_spray import bypass_address
        payload = entry(bypass_address(project))
        if ((near, near+12) not in rom.allocations or raw != veneer(GBA_BASE + target)
                or (target, target+len(payload)) not in rom.allocations or rom.read(target, len(payload)) != payload):
            raise RomError('Electromorphosis code differs from its allocations')
        names = project.ability_addition.layout['names']
        if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names+13*ABILITY, 13)) != '电力转换':
            raise RomError('Electromorphosis ID does not match')
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ABILITY)
        expected = encode_text(DESCRIPTION)
        if (text, text+len(expected)) not in rom.allocations or not matches_text(rom, text, expected):
            raise RomError('Electromorphosis description differs')
        return []
    except (RomError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Electromorphosis: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 4) != BEFORE:
        raise RomError('Electromorphosis needs the untouched hit dispatcher')
    names = project.ability_addition.layout['names']
    if project.ability_addition.record_width != 'added_ids_u16' or decode_text(rom.read(names+13*ABILITY, 13)) != '电力转换':
        raise RomError('Electromorphosis ID does not match')
    with rom.transaction('Reuse native Charge for Electromorphosis'):
        from .spicy_spray import bypass_address
        payload = entry(bypass_address(project))
        target = _allocate_best(rom, len(payload), 0, len(rom.data))
        near = _allocate_best(rom, 12, HOOK+4-(1<<22), HOOK+4+(1<<22))
        rom.write(target, payload)
        rom.write(near, veneer(GBA_BASE + target))
        rom.write(HOOK, _bl(GBA_BASE+HOOK, GBA_BASE+near))
        description = encode_text(DESCRIPTION)
        text = _allocate_best(rom, len(description), 0, len(rom.data))
        rom.write(text, description)
        rom.write_pointer(project.ability_addition.layout['descriptions'] + 4*ABILITY, text)
        issues = validate(project)
        if issues: raise RomError(issues[0]['message'])
    return near, target, text
