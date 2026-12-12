"""Glaive Rush reuses native hit, No Guard and damage paths.

Four volatile battler bits occupy the already allocated battle-party tail's
reserved halfword. They expire before the holder's next action, including an
unsuccessful move, item use or failed escape, and before a new occupant is copied
into a battler slot. No party data or persistent save storage is added.
"""
import hashlib
import struct

from . import battle_party_tail, gen9
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

MOVE = 949
HOOKS = (0x1D77120, 0x1D77254, 0x45868, 0x1D5A6A4,
         0x1D4884C, 0x1D541D0, 0x1D6002C)
BEFORE = tuple(bytes.fromhex(s) for s in (
    '0d78d509', '05c90408', '0006000e0c4ac100', '9b185b684d4e002b',
    '3078632100f0b2ff', '3021274a63781068', '0f9b83420cd00123'))
REGISTERS = (None, None, 3, 6, 3, 0, 3)
ROW = bytes.fromhex('007810640500000033000009')
DESCRIPTION = '攻击后，至下次行动前受到的攻击必中且伤害加倍。'
DEPENDENCIES = (
    (0x1D5A68C, 0x1D5A6AC, '7736eb4e3c11271c2e60cee7f75a8dcbca418335130f38ede5928930270fadbd'),
    (0x1D4881C, 0x1D488A4, '4c2136b5fd4c11701541729abbce1e8ec881d8f1008e21ee3d00c5599d5d6ba7'),
    (0x1D54138, 0x1D54280, 'c3a8339986c2376af1f6a8f69f93a97e0e47e759450c20e516e713f34b68979b'),
    (0x1D6000C, 0x1D6005A, 'f9c21062ecd0609322dc5ba04ba24ec4b32ed547aa83016a4e1c7834f8edc97e'),
    (0x1D5E2C8, 0x1D5E2DE, '6dc71e04ca516bca943b58cf4d42e0988ba1bcfd9938da306e4895b37c0ec965'),
    (0x45868, 0x458B4, '07f6144dbd4ebe5d56ee10a6b7d9231a291cd2ffe06102d294c529c9a543724c'),
    (0x4C904, 0x4C934, '600ae4782f6a15850052228acba0dd2f4956175b754024c362381f0572af0de1'),
    (0x1D5780C, 0x1D57878, '3ec74385e9e961036976aa6dfa252bc95fcc64393929526deb34fb47154f485f'),
)


def probe():
    # r0 battler -> r0 zero/nonzero. Only caller-saved registers are changed.
    return _assemble([
        ('h', 0x2803), ('b', 8, 'zero'), ('ldr', 3, 0x02024218),
        ('h', 0x681B, 0x2B00), ('b', 0, 'zero'),
        ('ldr', 2, battle_party_tail.PADDING), ('h', 0x189B, 0x2201, 0x4082,
                                                0x8818, 0x4010, 0x4770),
        ('label', 'zero'), ('h', 0x2000, 0x4770),
    ])


def mutate():
    # r0 battler, r1 0=clear/1=set. Preserve all other 15 tail bits.
    return _assemble([
        ('h', 0x2803), ('b', 8, 'done'), ('ldr', 3, 0x02024218),
        ('h', 0x681B, 0x2B00), ('b', 0, 'done'),
        ('ldr', 2, battle_party_tail.PADDING), ('h', 0x189B, 0x2201, 0x4082,
                                                0x8818, 0x2900),
        ('b', 0, 'clear'), ('h', 0x4310), ('b', 14, 'store'),
        ('label', 'clear'), ('h', 0x4390),
        ('label', 'store'), ('h', 0x8018), ('label', 'done'), ('h', 0x4770),
    ])


def action(clear_at):
    return _assemble([
        ('h', 0xB507), ('ldr', 0, 0x0202420B), ('h', 0x7800, 0x2100),
        *_call(clear_at), ('h', 0xBC07, 0xBC08, 0x469E),
        ('ldr', 3, 0x09D5780D), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def switch(clear_at):
    return _assemble([
        ('h', 0xB507), ('ldr', 0, 0x02024068), ('h', 0x6800, 0x2800),
        ('b', 1, 'done'), ('ldr', 0, 0x02024214), ('h', 0x6800, 0x7840),
        *_call(0x0803F3CC), ('h', 0x2100), *_call(clear_at),
        ('label', 'done'), ('h', 0xBC07, 0xBC08, 0x469E),
        ('ldr', 3, 0x0804C905), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def other_action(clear_at):
    return _assemble([
        ('h', 0xB507, 0x2100), *_call(clear_at),
        ('h', 0xBC07, 0xBC08, 0x469E, 0x0600, 0x0E00),
        ('ldr', 2, 0x020242BC), ('h', 0x00C1),
        # The original leaf has no saved LR: this tail must preserve it.
        ('ldr', 3, 0x08045871), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def mark(set_at):
    return _assemble([
        ('h', 0xB40F), ('ldr', 0, 0x020241EA), ('h', 0x8800),
        ('ldr', 1, MOVE), ('h', 0x4288), ('b', 1, 'done'),
        ('ldr', 0, 0x0202420B), ('h', 0x7800, 0x2101), *_call(set_at),
        ('label', 'done'), ('h', 0xBC0F, 0x189B, 0x685B),
        ('ldr', 6, 0x02024218), ('h', 0x2B00), *_jump(0x09D5A6AC),
        ('label', 'call'), ('h', 0x4718),
    ])


def accuracy(probe_at):
    return _assemble([
        ('h', 0xB40F, 0x7870), *_call(probe_at), ('h', 0x2800),
        ('b', 0, 'old'), ('h', 0xBC0F), *_jump(0x09D48896),
        ('label', 'old'), ('h', 0xBC0F, 0x7830, 0x2163),
        *_call(0x09D497B8), *_jump(0x09D48854),
        ('label', 'call'), ('h', 0x4718),
    ])


def ohko(probe_at):
    return _assemble([
        ('h', 0xB40F, 0x7860), *_call(probe_at), ('h', 0x2800),
        ('b', 0, 'old'), ('h', 0xBC0F), *_jump(0x09D54204),
        ('label', 'old'), ('h', 0xBC0F, 0x2130), ('ldr', 2, 0x02024218),
        ('h', 0x7863, 0x6810), *_jump(0x09D541D8),
        ('label', 'call'), ('h', 0x4718),
    ])


def damage(probe_at):
    return _assemble([
        ('h', 0xB40F, 0x0030), *_call(probe_at), ('h', 0x2800),
        ('b', 0, 'unchanged'), ('h', 0x0064), ('label', 'unchanged'),
        ('h', 0xBC0F, 0x9B0F, 0x4283), ('b', 0, 'skip_random'),
        ('h', 0x2301), *_jump(0x09D60034),
        ('label', 'skip_random'), *_jump(0x09D6004C),
        ('label', 'call'), ('h', 0x4718),
    ])


def parts(base=GBA_BASE):
    codes = [probe(), mutate()]
    clear = base+len(codes[0])
    codes += [action(clear), switch(clear), other_action(clear), mark(clear),
              accuracy(base), ohko(base), damage(base)]
    offsets, pos = [], 0
    for code in codes:
        offsets.append(pos)
        pos += len(code)
    return b''.join(codes), (*offsets, pos)


def hook(target, register=3):
    return struct.pack('<HHI', 0x4800 | register << 8, 0x4700 | register << 3,
                       GBA_BASE+target+1)


def expected_hooks(base):
    offsets = parts(GBA_BASE+base)[1]
    return tuple(struct.pack('<I', GBA_BASE+base+off+1) if reg is None
                 else hook(base+off, reg)
                 for off, reg in zip(offsets[2:9], REGISTERS))


def _dependencies(rom):
    if not battle_party_tail.approved_extension(rom):
        raise RomError('Glaive Rush requires the complete 0x130 battle-party tail')
    for start, end, digest in DEPENDENCIES:
        data = bytearray(rom.read(start, end-start))
        for at, old in zip(HOOKS, BEFORE):
            if start <= at and at+len(old) <= end:
                data[at-start:at-start+len(old)] = old
        if start == 0x4C904 and data[:8] != rom.source[start:start+8]:
            from . import native_shed_tail
            if not native_shed_tail.approved_references(rom):
                raise RomError('Glaive Rush requires the complete Shed Tail switch owner')
            data[:8] = rom.source[start:start+8]
        if start == 0x4C904:
            from . import native_stat_copy as stat_copy
            at, before = stat_copy.SWITCH, stat_copy.BEFORE[1]
            if rom.read(at, len(before)) != before:
                if dict(stat_copy.native_dependency_hooks(rom)).get(at) != before:
                    raise RomError('Glaive Rush requires the complete stat-copy switch owner')
                data[at-start:at-start+len(before)] = before
        if start <= 0x1D5426C < end:
            if rom.pointer(0x1D5426C) != rom.pointer(0x1CC):
                raise RomError('Glaive Rush OHKO move-table root differs')
            data[0x1D5426C-start:0x1D54270-start] = rom.source[0x1D5426C:0x1D54270]
        if (hashlib.sha256(rom.source[start:end]).hexdigest() != digest
                or hashlib.sha256(data).hexdigest() != digest):
            raise RomError('Glaive Rush native dependency differs at '+hex(start))
    if (rom.read(0x4CAAC, 16) != bytes.fromhex('68400202144202026440020284400202')
            or rom.read(0x1D5A7E0, 4) != bytes.fromhex('18420202')):
        raise RomError('Glaive Rush native state roots differ')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or tuple(rom.source[a:a+len(b)] for a, b in zip(HOOKS, BEFORE)) != BEFORE):
        raise RomError('Glaive Rush requires the verified native engine')
    for at, before in zip(HOOKS, BEFORE):
        if not rom._writable(at, at+len(before)):
            rom.authorize(at, at+len(before), 'UE55 Glaive Rush native volatile paths')


def _installed(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.read(rom.pointer(0x1CC)+MOVE*12, 12) != ROW
            or rom.read(ANIMATIONS+MOVE*4, 4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]):
        raise RomError('Glaive Rush source, numeric row or animation differs')
    base = rom.pointer(HOOKS[0])-1-parts()[1][2]
    payload, offsets = parts(GBA_BASE+base)
    if ((base, base+len(payload)) not in rom.allocations
            or rom.read(base, len(payload)) != payload
            or tuple(rom.read(a, len(b)) for a, b in zip(HOOKS, BEFORE)) != expected_hooks(base)):
        raise RomError('Glaive Rush complete owned runtime or move description differs')
    desc = rom.pointer(rom.pointer(0x1C3EFC)+(MOVE-1)*4)
    text = encode_text(DESCRIPTION)
    if (desc, desc+len(text)) not in rom.allocations or rom.read(desc, len(text)) != text:
        raise RomError('Glaive Rush owned description differs')
    _dependencies(rom)
    return base


def approved_native_dependency(rom):
    """Permit exact hook normalization only for the complete owned feature."""
    if tuple(rom.read(a, len(b)) for a, b in zip(HOOKS, BEFORE)) == BEFORE:
        return False
    _installed(rom)
    return True


def normalized_native_bytes(rom, start, end):
    data = bytearray(rom.read(start, end-start))
    if approved_native_dependency(rom):
        for at, before in zip(HOOKS, BEFORE):
            if start <= at and at+len(before) <= end:
                data[at-start:at-start+len(before)] = before
    return bytes(data)


def recognize(rom, ident, row, animation):
    if (ident != MOVE or row != ROW
            or animation != rom.source[ANIMATIONS+4:ANIMATIONS+8]):
        return False
    try:
        _installed(rom)
        return True
    except (RomError, ValueError, struct.error):
        return False


def valid_description(rom, ident, row, start, end):
    if not recognize(rom, ident, row, rom.read(ANIMATIONS+ident*4, 4)):
        return False
    _installed(rom)
    return (start == rom.pointer(rom.pointer(0x1C3EFC)+(MOVE-1)*4)
            and end == start+len(encode_text(DESCRIPTION)))


def validate(project):
    try:
        rom, manager = project.rom, project.move_addition
        if tuple(rom.read(a, len(b)) for a, b in zip(HOOKS, BEFORE)) == BEFORE:
            return []
        if (manager.layout['count'] <= MOVE
                or not recognize(rom, MOVE, rom.read(manager.offset('stats')+MOVE*12, 12),
                                 rom.read(ANIMATIONS+MOVE*4, 4))):
            raise RomError('Glaive Rush move or runtime differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Glaive Rush: '+str(error)}]


def install(project):
    rom, manager = project.rom, project.move_addition
    source = next(x for x in gen9.load_pack()['moves'] if x['key'] == 'glaive_rush')
    row_at, desc = manager.offset('stats')+MOVE*12, manager.offset('descriptions')+(MOVE-1)*4
    baseline = struct.unpack_from('<I', rom.source, DESCRIPTIONS)[0]-GBA_BASE
    authorize(rom)
    _dependencies(rom)
    if (source['fields'] != {'power': 120, 'accuracy': 100, 'pp': 5, 'priority': 0}
            or source['reference_effect'] != 'EFFECT_HIT'
            or source['type_name'] != 'DRAGON' or source['category_name'] != 'PHYSICAL'
            or project.adapter.get_record('moves', MOVE)['name'] != '巨剑突击'
            or rom.read(row_at, 12) != ROW or rom.pointer(desc) != baseline
            or tuple(rom.read(a, len(b)) for a, b in zip(HOOKS, BEFORE)) != BEFORE
            or rom.read(ANIMATIONS+MOVE*4, 4) != rom.source[ANIMATIONS+4:ANIMATIONS+8]):
        raise RomError('Glaive Rush requires its untouched numeric slot')
    with rom.transaction('Reuse native hit accuracy damage and action cleanup for Glaive Rush'):
        at = _allocate_best(rom, len(parts()[0]), 0, len(rom.data))
        payload, offsets = parts(GBA_BASE+at)
        rom.write(at, payload)
        text = encode_text(DESCRIPTION)
        text_at = _allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(text_at, text)
        for hook_at, data in zip(HOOKS, expected_hooks(at)):
            rom.write(hook_at, data)
        rom.write_pointer(desc, text_at)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'payload': at, 'description': text_at,
            'bytes': len(payload)+len(text), 'runtime_bytes': len(payload), 'extra_ram': 0,
            'reserved_tail': {'offset': battle_party_tail.PADDING, 'mask': 15},
            'limitations': ['borrowed original basic attack animation',
                            'full natural battle and hardware not tested']}
