"""Share native Sap Sipper, Tailwind and Charge mechanics for two wind abilities."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .gimmighoul_evolution import _assemble as _assemble_native
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256

RIDER, POWER = 349, 352
HOOKS = (0x1D46734, 0x1D468F8, 0x1D47984, 0x1D66500)
BEFORE = tuple(bytes.fromhex(x) for x in (
    '572b45d00cd80b2b', '1c88050606902d0e', '3800fef799f80028', '0371136804331360'))
# Exactly the 17 unconditional windMove entries in the pinned SV move source.
# Sandsear Storm is explicitly bound to original UE55 row 926 (热砂风暴).
MOVES = (16, 18, 59, 177, 196, 201, 239, 257, 314, 366, 542, 572, 584, 910, 924, 925, 926)
WIND_TABLE = struct.pack('<18H', *MOVES, 0xFFFF)
DESCRIPTIONS = {RIDER: '受到风的招式或吹起顺风时攻击提高，并免疫风的招式。',
                POWER: '受到风的招式或吹起顺风时，进入充电状态。'}


def _assemble(instructions):
    data = bytearray(_assemble_native(instructions))
    pos = 0
    for kind, *args in instructions:
        if kind == 'b' and args[0] == 14:
            delta = struct.unpack_from('<H', data, pos)[0] & 255
            delta = delta - 256 if delta & 128 else delta
            struct.pack_into('<H', data, pos, 0xE000 | (delta & 0x7FF))
        pos += 2 * len(args) if kind == 'h' else 4 if kind == 'bl' else 0 if kind == 'label' else 2
    return bytes(data)


def _jump(target):
    return [('h', 0xB401), ('ldr', 0, target | 1), ('h', 0x4686, 0xBC01, 0x4770)]


def _call(target):
    return [('ldr', 3, target | 1), ('bl', 'call')]


def charge():
    # The existing electric-power multiplier and move-end code consume this state.
    return _assemble([
        ('h', 0xB50F, 0x0081), ('ldr', 2, 0x020242AC), ('h', 0x1852, 0x6813),
        ('ldr', 1, 0x200), ('h', 0x430B, 0x6013, 0x211C, 0x4348),
        ('ldr', 1, 0x020242BC), ('h', 0x1840, 0x2122, 0x7481, 0xBD0F),
    ])


def apply(charge_at):
    # r0 is a battler on the newly windy side. Reject fainted/suppressed users.
    return _assemble([
        ('h', 0xB530, 0x0004, 0x2358, 0x4343), ('ldr', 2, 0x02024084),
        ('h', 0x18D3, 0x8D1B, 0x2B00), ('b', 0, 'done'),
        ('h', 0x2100, 0x0020), *_call(0x09D45ABC), ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x0060), ('ldr', 1, 0x0203F000), ('h', 0x5A0D),
        ('ldr', 0, RIDER), ('h', 0x4285), ('b', 1, 'power'),
        ('ldr', 3, 0x02024474), ('h', 0x2211, 0x769A, 0x0020, 0x2102, 0x2200),
        *_call(0x09D6C63C), ('b', 14, 'done'),
        ('label', 'power'), ('ldr', 0, POWER), ('h', 0x4285), ('b', 1, 'done'),
        ('h', 0x0020), *_call(charge_at),
        ('label', 'done'), ('h', 0xBD30), ('label', 'call'), ('h', 0x4718),
    ])


def entry(index, table_at, charge_at, apply_at, bypass):
    if index == 0:
        return _assemble([
            ('ldr', 3, 0x0203F008), ('h', 0x881B, 0xB40F),
            ('ldr', 0, RIDER), ('h', 0x4283), ('b', 1, 'old'),
            ('ldr', 0, 0x020241EA), ('h', 0x8800, 0x28C9), ('b', 0, 'old'),
            ('ldr', 1, 366), ('h', 0x4288), ('b', 0, 'old'), ('ldr', 1, table_at),
            *_call(0x09D5F040), ('h', 0x2800), ('b', 0, 'old'),
            ('h', 0xBC0F), *_jump(0x09D48554),
            ('label', 'old'), ('h', 0xBC0F, 0x2B57), ('b', 0, 'absorb'),
            ('b', 8, 'high'), ('h', 0x2B0B), *_jump(0x09D4673C),
            ('label', 'absorb'), *_jump(0x09D467C4),
            ('label', 'high'), *_jump(0x09D46754),
            ('label', 'call'), ('h', 0x4718),
        ])
    if index == 1:
        return _assemble([
            ('ldr', 3, 0x0203F008), ('h', 0x881C, 0x0605, 0x9006, 0x0E2D, 0xB40F),
            ('ldr', 0, POWER), ('h', 0x4284), ('b', 1, 'done'),
            ('h', 0x2E00), ('b', 0, 'done'),
            ('ldr', 0, 0x020241EA), ('h', 0x8800), ('ldr', 1, table_at),
            *_call(0x09D5F040), ('h', 0x2800), ('b', 0, 'done'),
            ('h', 0xB440), ('ldr', 6, 0x0202420B), *_call(bypass),
            ('h', 0xBC40), ('b', 1, 'done'), ('h', 0x0038), *_call(charge_at),
            ('label', 'done'), ('h', 0xBC0F), *_jump(0x09D46900),
            ('label', 'call'), ('h', 0x4718),
        ])
    if index == 2:
        return _assemble([
            ('h', 0x0038), *_call(0x09D45ABC), ('h', 0xB40F, 0x2800), ('b', 0, 'done'),
            ('h', 0x0078), ('ldr', 1, 0x0203F000), ('h', 0x5A09),
            ('ldr', 0, RIDER), ('h', 0x4281), ('b', 1, 'done'),
            ('h', 0x0038), *_call(0x09D380C2), ('h', 0x2109, 0x4348),
            ('ldr', 1, 0x02024218), ('h', 0x6809, 0x1840, 0x30C0, 0x78C0, 0x0940),
            ('b', 0, 'done'), ('h', 0x0038), *_call(apply_at),
            ('label', 'done'), ('h', 0xBC0F, 0x2800), *_jump(0x09D4798C),
            ('label', 'call'), ('h', 0x4718),
        ])
    if index == 3:
        return _assemble([
            # The 8B absolute jump stole r3. Rebuild the native packed setter value.
            ('h', 0x7903, 0x2103, 0x438B, 0x7822, 0x400A, 0x4313, 0x7103),
            ('ldr', 2, 0x02024214), ('h', 0x6813, 0x3304, 0x6013, 0xB5FF),
            ('h', 0x7820), *_call(0x09D380C2), ('h', 0x0005, 0x2400),
            ('label', 'loop'), ('ldr', 0, 0x0202406C), ('h', 0x7800, 0x4284),
            ('b', 2, 'done'), ('h', 0x0020), *_call(0x09D380C2), ('h', 0x42A8),
            ('b', 1, 'next'), ('h', 0x0020), *_call(apply_at),
            ('label', 'next'), ('h', 0x3401), ('b', 14, 'loop'),
            ('label', 'done'), ('h', 0xBCFF, 0xB001), *_jump(0x09D66508),
            ('label', 'call'), ('h', 0x4718),
        ])
    raise RomError('Unknown wind ability hook')


def hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def authorize(rom):
    from .move_addition import STATS, NAMES, DESCRIPTIONS as OLD_DESCRIPTIONS
    old = rom.source
    description = struct.unpack_from('<I', old, OLD_DESCRIPTIONS + 925 * 4)[0] - GBA_BASE
    if (rom.sha256 != VERIFIED_SHA256
            or any(old[at:at + 8] != expected for at, expected in zip(HOOKS, BEFORE))
            or old[STATS + 926 * 12:STATS + 927 * 12] != bytes.fromhex('12640450051e080012100109')
            or decode_text(old[NAMES + 926 * 13:NAMES + 927 * 13]).strip() != '热砂风暴'
            or decode_text(old[description:description + 100]) != '用强风席卷热沙进行攻击，{换行}有时会让对手烧伤。'):
        raise RomError('Wind abilities require verified native hooks and the exact original Sandsear Storm row')
    for at in HOOKS:
        if not rom._writable(at, at + 8):
            rom.authorize(at, at + 8, 'UE55 wind immunity, hit, entry and Tailwind paths')


def _parts(bypass, base):
    # One allocation has deterministic offsets and a single shared list/helper pair.
    chunks = [WIND_TABLE, charge()]
    charge_at = base + len(WIND_TABLE)
    apply_at = base + sum(map(len, chunks))
    chunks.append(apply(charge_at))
    offsets = []
    for index in range(4):
        offsets.append(sum(map(len, chunks)))
        chunks.append(entry(index, base, charge_at, apply_at, bypass))
    return b''.join(chunks), offsets


def validate(project):
    try:
        rom = project.rom
        raw = tuple(rom.read(at, 8) for at in HOOKS)
        if raw == BEFORE:
            return []
        from .spicy_spray import bypass_address
        _, offsets = _parts(bypass_address(project), GBA_BASE)
        base = struct.unpack_from('<I', raw[0], 4)[0] - 1 - offsets[0]
        payload, offsets = _parts(bypass_address(project), base)
        target = base - GBA_BASE
        if ((target, target + len(payload)) not in rom.allocations
                or rom.read(target, len(payload)) != payload
                or any(value != hook(target + off) for value, off in zip(raw, offsets))):
            raise RomError('Wind ability hooks or shared allocation differ')
        for ident, name in ((RIDER, '乘风'), (POWER, '风力发电')):
            if (project.ability_addition.record_width != 'added_ids_u16'
                    or decode_text(rom.read(project.ability_addition.layout['names'] + 13 * ident, 13)) != name):
                raise RomError('Wind ability full-width identity differs')
            text = rom.pointer(project.ability_addition.layout['descriptions'] + 4 * ident)
            expected = encode_text(DESCRIPTIONS[ident])
            if ((text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected)):
                raise RomError('Wind ability description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Wind abilities: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    if tuple(rom.read(at, 8) for at in HOOKS) != BEFORE:
        raise RomError('Wind abilities need untouched native hooks')
    from .spicy_spray import bypass_address
    bypass = bypass_address(project)
    texts = []
    with rom.transaction('Reuse native wind absorption, Tailwind and Charge'):
        placeholder, _ = _parts(bypass, GBA_BASE)
        target = _allocate_best(rom, len(placeholder), 0, len(rom.data))
        payload, offsets = _parts(bypass, GBA_BASE + target)
        rom.write(target, payload)
        for at, off in zip(HOOKS, offsets):
            rom.write(at, hook(target + off))
        texts = []
        for ident, description in DESCRIPTIONS.items():
            encoded = encode_text(description)
            text = _allocate_best(rom, len(encoded), 0, len(rom.data))
            rom.write(text, encoded)
            rom.write_pointer(project.ability_addition.layout['descriptions'] + 4 * ident, text)
            texts.append(text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'code': target, 'hooks': [target + off for off in offsets], 'text': texts,
            'bytes': len(payload) + sum(len(encode_text(x)) for x in DESCRIPTIONS.values())}
