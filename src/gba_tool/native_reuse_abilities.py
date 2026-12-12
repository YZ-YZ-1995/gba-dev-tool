"""Reuse native Stall/Mold Breaker and Levitate/Beast Boost for two additions."""
import hashlib
import struct

from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

MIGHT, EELEVATE = 371, 385
HOOKS = (0x1D497C0, 0x1D4B38C, 0x1D4B430, 0x1D45A88, 0x1D67154)
BEFORE = tuple(bytes.fromhex(x) for x in (
    'fcf77cf900239842', '6200d35a1a2bf7d1', '04241a28eed10fe0', 'bed05023ff339c42',
    '00231c001d000232'))
RECORD = 0x1D67188
RECORD_BEFORE, RECORD_AFTER = bytes.fromhex('995c'), bytes.fromhex('995a')
DESCRIPTIONS = {
    MIGHT: '变化招式在同优先度内最后使出，并忽略可忽略的对手特性。',
    EELEVATE: '飘浮而不受地面招式和地面陷阱影响，击倒对手后最高能力提高。',
}
DEPENDENCIES = (
    (0x1D459DC, 0x1D45ABC, '85418bb59875560d884e3f4dea03cedd42deb42c7157e0f2045c56378d521c02'),
    (0x1D497B8, 0x1D497E0, 'bc6e213ffd19cadddfda06f453345624aadcc9cc1ac344b509801eb87c46efaf'),
    (0x1D4B33C, 0x1D4B3E8, 'eddad981a9a11307f7c531155cd99fb820f6e9cb8d68173ad45bf6364882ef3d'),
    (0x1D4B3E8, 0x1D4B464, 'a055b2a149c0d203669f09b89e73b404d9bb2b95dcdc6884b5cfc6d06459bbb0'),
    (0x1D67058, 0x1D671D8, 'b74c905e5733c02f557c635506a3497285139b4c5ace745ad2d0b4b42859fc3a'),
    (0x1D499C4, 0x1D49C24, '008712b6f3ad00d2c9690284d2d33d7cc68279b1c9c331cd1ce84cd785134683'),
)


def entry(index):
    if index == 0:
        return _assemble([
            *_call(0x09D45ABC), ('h', 0xB40F, 0x2800), ('b', 0, 'done'),
            ('h', 0x0061), ('ldr', 2, 0x0203F000), ('h', 0x5A8A),
            ('ldr', 0, EELEVATE), ('h', 0x4282), ('b', 1, 'might'),
            ('h', 0x2D1A), ('b', 0, 'float'), ('h', 0x2DE0), ('b', 1, 'done'),
            ('label', 'float'), ('ldr', 5, EELEVATE), ('b', 14, 'done'),
            ('label', 'might'), ('ldr', 0, MIGHT), ('h', 0x4282), ('b', 1, 'done'),
            ('h', 0x2D64), ('b', 1, 'done'),
            # Only these two callers query Stall for actual move ordering.
            # The original function saved its caller LR 12B above our 16B push.
            ('h', 0x9A07), ('ldr', 0, 0x09D49B05), ('h', 0x4282), ('b', 0, 'chosen'),
            ('ldr', 0, 0x09D49B13), ('h', 0x4282), ('b', 1, 'done'),
            # That caller's saved third argument is ignoreChosenMoves. Other
            # speed sorts must not inherit the status-move-only delay.
            ('label', 'chosen'), ('h', 0x9A0A, 0x2A00), ('b', 1, 'done'),
            ('ldr', 2, 0x0202449C),
            ('h', 0x6812, 0x1912, 0x3280, 0x7810, 0x2803), ('b', 8, 'done'),
            ('h', 0x2158, 0x4361), ('ldr', 2, 0x02024084),
            ('h', 0x1852, 0x0040, 0x1812, 0x8990, 0x210C, 0x4348),
            ('ldr', 1, 0x0804E9F0), ('h', 0x6809, 0x1809, 0x7A88, 0x2802),
            ('b', 1, 'done'), ('ldr', 5, MIGHT),
            ('label', 'done'), ('h', 0xBC0F, 0x2300, 0x4298), *_jump(0x09D497C8),
            ('label', 'call'), ('h', 0x4718),
        ])
    if index == 1:
        return _assemble([
            ('h', 0x0062), ('ldr', 3, 0x0203F000), ('h', 0x5AD3, 0xB401),
            ('ldr', 0, EELEVATE), ('h', 0x4283), ('b', 1, 'old'), ('h', 0x231A),
            ('label', 'old'), ('h', 0xBC01, 0x2B1A), ('b', 1, 'ground'),
            *_jump(0x09D4B394), ('label', 'ground'), *_jump(0x09D4B384),
        ])
    if index == 2:
        return _assemble([
            ('h', 0x2404, 0xB402), ('ldr', 1, EELEVATE), ('h', 0x4288, 0xBC02),
            ('b', 0, 'float'), ('h', 0x281A), ('b', 1, 'ground'),
            ('label', 'float'), *_jump(0x09D4B458),
            ('label', 'ground'), *_jump(0x09D4B414),
        ])
    if index == 3:
        return _assemble([
            ('h', 0xB407), ('ldr', 0, MIGHT), ('h', 0x4284), ('b', 1, 'old'),
            ('h', 0x9804, 0x210C, 0x4348), ('ldr', 1, 0x0804E9F0),
            ('h', 0x6809, 0x1809, 0x7A88, 0x2802), ('b', 1, 'old'),
            ('h', 0xBC07), *_jump(0x09D45A08),
            ('label', 'old'), ('h', 0xBC07, 0x2C68), ('b', 0, 'breaker'),
            ('h', 0x2350, 0x33FF, 0x429C), *_jump(0x09D45A90),
            ('label', 'breaker'), *_jump(0x09D45A08),
        ])
    if index == 4:
        instructions = [
            ('h', 0xB403, 0x0043), ('ldr', 1, 0x0203F000), ('h', 0x5A5B),
            ('ldr', 1, EELEVATE), ('h', 0x428B), ('b', 1, 'old'),
            ('h', 0x2400, 0x8855),
        ]
        # Preserve the native stat slots, while resolving equal values in the
        # modern Attack / Defense / Sp.Atk / Sp.Def / Speed order for Eelevate.
        for offset, stat in ((4, 1), (8, 3), (10, 4), (6, 2)):
            instructions += [('h', 0x8800 | (offset // 2) << 6 | 2 << 3 | 3, 0x42AB),
                             ('b', 9, 'next' + str(stat)), ('h', 0x001D, 0x2400 | stat),
                             ('label', 'next' + str(stat))]
        return _assemble(instructions + [
            ('h', 0xBC03, 0x2305), *_jump(0x09D67172),
            ('label', 'old'), ('h', 0xBC03, 0x2300, 0x001C, 0x001D, 0x3202),
            *_jump(0x09D6715C),
        ])
    raise RomError('Unknown native reuse hook')


def _parts():
    offsets, data = [], bytearray()
    for i in range(len(HOOKS)):
        offsets.append(len(data))
        data.extend(entry(i))
    return bytes(data), offsets


def hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[a:a + 8] != x for a, x in zip(HOOKS, BEFORE))
            or rom.source[RECORD:RECORD + 2] != RECORD_BEFORE):
        raise RomError('Native reuse abilities require the verified native dispatchers')
    for a, size in [(a, 8) for a in HOOKS] + [(RECORD, 2)]:
        if not rom._writable(a, a + size):
            rom.authorize(a, a + size, 'UE55 Mycelium Might and Eelevate native checks')


def _identities(project):
    if project.ability_addition.record_width != 'added_ids_u16':
        raise RomError('Native reuse abilities require full-width added ability records')
    names = project.ability_addition.layout['names']
    for i, name in ((MIGHT, '菌丝之力'), (EELEVATE, '鳗鳗高升')):
        if decode_text(project.rom.read(names + i * 13, 13)) != name:
            raise RomError('Native reuse ability identity differs')


def _dependencies(project):
    rom = project.rom
    for start, end, digest in DEPENDENCIES:
        data = bytearray(rom.read(start, end - start))
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Native reuse ability source dependency differs')
        for at, before in list(zip(HOOKS, BEFORE)) + [(RECORD, RECORD_BEFORE)]:
            if start <= at and at + len(before) <= end:
                data[at - start:at - start + len(before)] = before
        from . import ability_shield
        shield_at = ability_shield.HOOKS[0]
        if start <= shield_at and shield_at + 8 <= end and rom.read(shield_at, 8) != ability_shield.BEFORE[0]:
            if ability_shield.approved_native_dependency(rom):
                data[shield_at - start:shield_at - start + 8] = ability_shield.BEFORE[0]
        if start <= 0x1D671A8 < end:
            if rom.pointer(0x1D671A8) != project.move_addition.offset('stats'):
                raise RomError('Native reuse ability move-table reference differs')
            data[0x1D671A8 - start:0x1D671AC - start] = rom.source[0x1D671A8:0x1D671AC]
        if hashlib.sha256(data).hexdigest() != digest:
            raise RomError('Native reuse ability live dependency differs')
    if (rom.pointer(0x4E9F0) != project.move_addition.offset('stats')
            or rom.read(0x131118, 8) != bytes.fromhex('004b1847553ad709')
            or rom.read(0x1D73A54, 12) != bytes.fromhex('014b4000c15270470af00302')):
        raise RomError('Native reuse ability full-width recording dependency differs')


def validate(project):
    from .ability_summary_text import matches_text
    try:
        rom = project.rom
        raw = tuple(rom.read(a, 8) for a in HOOKS)
        if raw == BEFORE and rom.read(RECORD, 2) == RECORD_BEFORE:
            return []
        at = struct.unpack_from('<I', raw[0], 4)[0] - GBA_BASE - 1
        payload, offsets = _parts()
        if ((at, at + len(payload)) not in rom.allocations
                or rom.read(at, len(payload)) != payload
                or any(x != hook(at + off) for x, off in zip(raw, offsets))
                or rom.read(RECORD, 2) != RECORD_AFTER):
            raise RomError('Native reuse ability hooks or complete runtime differ')
        _identities(project)
        _dependencies(project)
        for i, text in DESCRIPTIONS.items():
            a, expected = rom.pointer(project.ability_addition.layout['descriptions'] + i * 4), encode_text(text)
            if (a, a + len(expected)) not in rom.allocations or not matches_text(rom, a, expected):
                raise RomError('Native reuse ability description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Native reuse abilities: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if (tuple(rom.read(a, 8) for a in HOOKS) != BEFORE
            or rom.read(RECORD, 2) != RECORD_BEFORE):
        raise RomError('Native reuse ability hooks have already changed')
    _identities(project)
    _dependencies(project)
    with rom.transaction('Reuse Stall, Mold Breaker, Levitate and Beast Boost for new abilities'):
        payload, offsets = _parts()
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        for a, offset in zip(HOOKS, offsets):
            rom.write(a, hook(at + offset))
        rom.write(RECORD, RECORD_AFTER)
        texts = []
        for i, text in DESCRIPTIONS.items():
            data = encode_text(text)
            a = _allocate_best(rom, len(data), 0, len(rom.data))
            rom.write(a, data)
            rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * i, a)
            texts.append(a)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'abilities': [MIGHT, EELEVATE], 'code': at, 'text': texts,
            'runtime_bytes': len(payload), 'bytes': len(payload) + sum(len(encode_text(t)) for t in DESCRIPTIONS.values())}
