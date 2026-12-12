"""Reuse native turn-local stat history, confusion and Heal Block timers."""
import hashlib
import struct

from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

MOVES = (1001, 1004)
TEMPLATE = 52  # Ember's effect-18 secondary metadata and damage script.
NAMES = ('魅诱之声', '精神噪音')
HOOKS = (0x1D64024, 0x1D5A560)
BEFORE = tuple(bytes.fromhex(x) for x in ('074b587806f054f9', '3649d8051bd53d48'))
NUMERIC = tuple(bytes.fromhex(x) for x in ('005017640a00000032000109', '004b0e640a00000032000109'))
ROWS = tuple(bytes((18,)) + r[1:5] + bytes((100,)) + r[6:] for r in NUMERIC)
DESCRIPTIONS_ZH = ('若对手本回合提高过能力，会使其混乱。', '使对手在两回合内无法回复体力。')
# Native Heal Block's message followed by a normal secondary-effect return.
MESSAGE = bytes.fromhex('10ea011240003f')
AROMA_SOURCE = 0x1D0773A
AROMA_MESSAGE = bytes.fromhex('39200010b4011240003f')
AROMA_DEPENDENCIES = ((0x1D571A2, 0x1D571D2), (0x1D57308, 0x1D57314),
                      (0x1D07739, 0x1D07744), (0x1D4B03C, 0x1D4B050),
                      (0x131118, 0x131120), (0x1D73A54, 0x1D73A60))
DEPENDENCIES = (
    (0x1D64014, 0x1D6404C, '743a6a65e1055221b2e57842a9ebc6e4b39c753c79d4a113916ee5769a1496a4'),
    (0x1D5A560, 0x1D5A59E, 'd37039fe860d44189edd38234e27a80702b0b66bcc9d1b047ae7e032ca7d9b9b'),
    (0x1D5A380, 0x1D5A414, 'f1fbca78a12a9d59282d47db5be7bebb8165a65cbee06af42bebeee0faa51159'),
    (0x1D5A2D0, 0x1D5A354, '421b1b8484b080643acbd059e5e9486d231583a7b59f23546bd99281926f6a81'),
    (0x1D61904, 0x1D6193C, '9ee969662cc0227fc128b8072999a5c0106862ee40968f001eef0270fe708db2'),
    (0x1D5B0A4, 0x1D5B0D8, '7d1b54a6c806f0095c3caa1dd84f2f10190e23731785f2d407a0be92dfab2daf'),
    (0x1D4CE9E, 0x1D4CEB8, '4a43cb46299c156dcf0b823195ed3e30a0e9782457d61193788c4d36b9a764aa'),
    (0x1D4C99A, 0x1D4C9D4, '392df8c046b24f9c44d54111a3fc2164a9c2969fb70de555de9e8c232d19b9c7'),
)


def setup():
    return _assemble([
        ('h', 0xB40F), ('ldr', 0, 0x020241EA), ('h', 0x8800),
        ('ldr', 1, MOVES[0]), ('h', 0x4288), ('b', 0, 'effect'),
        ('ldr', 1, MOVES[1]), ('h', 0x4288), ('b', 1, 'old'),
        ('label', 'effect'),
        ('ldr', 4, 0x100),
        # Original helper checks Substitute, then writes r4 to its u16 effect field.
        ('label', 'old'), ('h', 0xBC0F), ('ldr', 3, 0x0202420B), ('h', 0x7858),
        *_call(0x09D6A2D4), *_jump(0x09D6402C),
        ('label', 'call'), ('h', 0x4718),
    ])


def noise(script, aroma_script=None):
    aroma_target = 'blocked' if aroma_script is None else 'aroma_target'
    aroma_partner = 'blocked' if aroma_script is None else 'aroma_partner'
    aroma_feedback = [] if aroma_script is None else [
        ('label', 'aroma_target'), ('h', 0x0020), ('b', 14, 'record_aroma'),
        ('label', 'aroma_partner'), ('h', 0x2002, 0x4060),
        # Reuse the holder activation and message from the existing Aroma Veil
        # protection path. The return script leaves the successful hit intact.
        ('label', 'record_aroma'), ('h', 0x21A5), ('ldr', 3, 0x0203F008),
        ('h', 0x8019), *_call(0x08131118), ('h', 0xBCFF),
        ('ldr', 0, aroma_script), *_call(0x09D4B03C), *_jump(0x09D5A630),
    ]
    return _assemble([
        # The absolute entry jump used r3; restore the native u16 flags first.
        ('h', 0x8813, 0xB401), ('ldr', 0, 0x020241EA), ('h', 0x8800),
        ('ldr', 1, MOVES[0]), ('h', 0x4288), ('b', 1, 'noise'),
        # Check history at secondary-effect time, including boosts during damage.
        ('ldr', 0, 0x0202420C), ('h', 0x7800, 0x2130, 0x4348),
        ('ldr', 1, 0x02024218), ('h', 0x6809, 0x1808, 0x3028, 0x78C0, 0x09C0, 0xBC01),
        ('b', 1, 'old'), ('ldr', 1, 0x100), ('h', 0x438B, 0x8013), ('b', 14, 'no'),
        ('label', 'noise'),
        ('ldr', 1, MOVES[1]), ('h', 0x4288, 0xBC01), ('b', 1, 'old'),
        ('ldr', 1, 0x100), ('h', 0x420B), ('b', 0, 'old'),
        ('h', 0x438B, 0x8013, 0x2D00), ('b', 1, 'no'),
        # Native SetMoveEffect already checked Substitute, Shield Dust,
        # Covert Cloak and Sheer Force. Retain those exact native gates.
        ('h', 0xB4FF, 0x0020), *_call(0x09D5B0A4), ('h', 0x2800), ('b', 0, 'blocked'),
        ('h', 0x0020), ('ldr', 1, 0x0202420B), ('h', 0x7809, 0x22A5),
        *_call(0x09D61904), ('h', 0x2800), ('b', 1, aroma_target),
        ('h', 0x2002, 0x4060), *_call(0x09D5B0A4), ('h', 0x2800), ('b', 0, 'apply'),
        ('h', 0x2002, 0x4060), ('ldr', 1, 0x0202420B), ('h', 0x7809, 0x22A5),
        *_call(0x09D61904), ('h', 0x2800), ('b', 1, aroma_partner),
        ('label', 'apply'), ('h', 0x2030, 0x4360), ('ldr', 1, 0x02024218),
        ('h', 0x6809, 0x1809, 0x784B, 0x2238, 0x4213), ('b', 1, 'blocked'),
        # Pinned effect does not refresh an existing Heal Block timer.
        ('h', 0x2310, 0x784A, 0x431A, 0x704A, 0xBCFF),
        ('ldr', 0, script), *_call(0x09D4B03C), *_jump(0x09D5A630),
        *aroma_feedback,
        ('label', 'blocked'), ('h', 0xBCFF), ('label', 'no'), *_jump(0x09D5A616),
        # Replay all original confusion instructions, including its branch.
        ('label', 'old'), ('ldr', 1, 0x0202420B), ('h', 0x05D8), ('b', 5, 'confusion'),
        ('ldr', 0, 0xFFFFFEFF), *_jump(0x09D5A568),
        ('label', 'confusion'), *_jump(0x09D5A59E), ('label', 'call'), ('h', 0x4718),
    ])


def parts(base, *, aroma_feedback=False):
    first = setup()
    message = base + len(first) + len(noise(0, 0 if aroma_feedback else None))
    second = noise(message, message + len(MESSAGE) if aroma_feedback else None)
    return first + second + MESSAGE + (AROMA_MESSAGE if aroma_feedback else b''), (0, len(first))


def hook(at):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + at + 1)


def _dependencies(rom, installed):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Voice/Noise source fingerprint differs')
    for start, end, digest in DEPENDENCIES:
        if hashlib.sha256(rom.source[start:end]).hexdigest() != digest:
            raise RomError('Voice/Noise native source dependency differs')
        current = bytearray(rom.read(start, end - start))
        for at, before in zip(HOOKS, BEFORE):
            if installed and start <= at < end:
                current[at - start:at - start + len(before)] = before
        if start == 0x1D64014:
            offset = 0x1D64040 - start
            if struct.unpack_from('<I', current, offset)[0] != GBA_BASE + rom.pointer(0x4E9F0):
                raise RomError('Voice/Noise native move-table reference differs')
            current[offset:offset + 4] = rom.source[0x1D64040:0x1D64044]
        if start == 0x1D61904 and current[:8] != rom.source[start:start + 8]:
            from . import covert_cloak
            if not covert_cloak.recognized(rom, covert_cloak.ITEM):
                raise RomError('Voice/Noise secondary protection helper is not a complete approved owner')
            current[:8] = rom.source[start:start + 8]
        if hashlib.sha256(current).hexdigest() != digest:
            raise RomError('Voice/Noise native helper or timer dependency differs')


def authorize(rom):
    _dependencies(rom, tuple(rom.read(a, 8) for a in HOOKS) != BEFORE)
    for at in HOOKS:
        if not rom._writable(at, at + 8):
            rom.authorize(at, at + 8, 'Native conditional confusion and two-turn Heal Block')


def _aroma_dependencies(rom):
    if (rom.source[AROMA_SOURCE:AROMA_SOURCE + 6] != AROMA_MESSAGE[:6]
            or any(rom.read(start, end - start) != rom.source[start:end]
                   for start, end in AROMA_DEPENDENCIES)):
        raise RomError('Psychic Noise native Aroma Veil message or activation differs')


def _runtime_variant(rom):
    raw = rom.read(HOOKS[0], 8)
    at = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
    _dependencies(rom, True)
    for aroma_feedback in (False, True):
        payload, offsets = parts(GBA_BASE + at, aroma_feedback=aroma_feedback)
        if ((at, at + len(payload)) in rom.allocations and rom.read(at, len(payload)) == payload
                and all(rom.read(a, 8) == hook(at + off) for a, off in zip(HOOKS, offsets))):
            if aroma_feedback:
                _aroma_dependencies(rom)
            return at, len(payload), aroma_feedback
    raise RomError('Voice/Noise hooks or complete owned runtime differ')


def _runtime(rom):
    return _runtime_variant(rom)[0]


def recognize(rom, ident, row, animation, descriptions):
    if ident not in MOVES or tuple(rom.read(a, 8) for a in HOOKS) == BEFORE:
        return False
    try:
        index = MOVES.index(ident)
        _runtime(rom)
        text = rom.pointer(descriptions + (ident - 1) * 4)
        expected = encode_text(DESCRIPTIONS_ZH[index])
        return (row == ROWS[index]
                and animation == rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
                and (text, text + len(expected)) in rom.allocations
                and rom.read(text, len(expected)) == expected)
    except (RomError, IndexError, ValueError, struct.error):
        return False


def validate(project):
    try:
        rom, manager = project.rom, project.move_addition
        if tuple(rom.read(a, 8) for a in HOOKS) == BEFORE:
            return []
        _runtime(rom)
        for index, ident in enumerate(MOVES):
            if (project.adapter.get_record('moves', ident)['name'] != NAMES[index]
                    or not recognize(rom, ident, rom.read(manager.offset('stats') + ident * 12, 12),
                                     rom.read(ANIMATIONS + ident * 4, 4), manager.offset('descriptions'))
                    or any(ident not in project.native_move_traits.layout[name]['members']
                           for name in ('sound', 'sheer_force'))):
                raise RomError('Voice/Noise move identity, row, description or native traits differ')
        return []
    except (RomError, IndexError, KeyError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Voice/Noise: ' + str(error)}]


def install(project):
    rom, manager, traits = project.rom, project.move_addition, project.native_move_traits
    authorize(rom)
    baseline = int.from_bytes(rom.source[DESCRIPTIONS:DESCRIPTIONS + 4], 'little') - GBA_BASE
    if tuple(rom.read(a, 8) for a in HOOKS) != BEFORE:
        raise RomError('Voice/Noise hooks have already changed')
    for index, ident in enumerate(MOVES):
        if (manager.layout['count'] <= ident
                or project.adapter.get_record('moves', ident)['name'] != NAMES[index]
                or rom.read(manager.offset('stats') + ident * 12, 12) != NUMERIC[index]
                or rom.pointer(manager.offset('descriptions') + (ident - 1) * 4) != baseline
                or rom.read(ANIMATIONS + ident * 4, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
                or ident not in traits.layout['sound']['members']):
            raise RomError('Voice/Noise requires the exact sound-enabled numeric slots')
    with rom.transaction('Reuse native conditional confusion and two-turn Heal Block'):
        traits.extend({'sheer_force': list(MOVES)})
        payload, _ = parts(GBA_BASE)
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        payload, offsets = parts(GBA_BASE + at)
        rom.write(at, payload)
        for hook_at, off in zip(HOOKS, offsets):
            rom.write(hook_at, hook(at + off))
        texts = []
        for index, ident in enumerate(MOVES):
            rom.write(manager.offset('stats') + ident * 12, ROWS[index])
            text = encode_text(DESCRIPTIONS_ZH[index])
            text_at = _allocate_best(rom, len(text), 0, len(rom.data))
            rom.write(text_at, text)
            rom.write_pointer(manager.offset('descriptions') + (ident - 1) * 4, text_at)
            texts.append(text_at)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'moves': list(MOVES), 'code': at, 'runtime_bytes': len(payload), 'texts': texts,
            'bytes': len(payload) + sum(len(encode_text(s)) for s in DESCRIPTIONS_ZH),
            'limitations': ['default animation', 'Aroma Veil prevention has no separate popup']}


def upgrade_aroma_feedback(project):
    rom = project.rom
    authorize(rom)
    previous, old_size, upgraded = _runtime_variant(rom)
    _aroma_dependencies(rom)
    if upgraded:
        raise RomError('Psychic Noise already reports Aroma Veil')
    with rom.transaction('Report Aroma Veil when it prevents Psychic Noise healing block'):
        size = len(parts(GBA_BASE, aroma_feedback=True)[0])
        rom.release(previous, previous + old_size)
        at = _allocate_best(rom, size, 0, len(rom.data))
        payload, offsets = parts(GBA_BASE + at, aroma_feedback=True)
        rom.write(at, payload)
        for hook_at, offset in zip(HOOKS, offsets):
            rom.write(hook_at, hook(at + offset))
        if _runtime_variant(rom) != (at, size, True):
            raise RomError('Psychic Noise Aroma Veil upgrade did not resolve')
    return {'move': MOVES[1], 'runtime': at, 'runtime_bytes': size, 'net_bytes': size - old_size}
