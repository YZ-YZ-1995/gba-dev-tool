"""Use the native battle party picker and HP controller for Revival Blessing."""

import struct
from types import SimpleNamespace

from . import gen9, native_last_respects, native_metronome_bans
from .adapters import encode_text
from .dragonize import _allocate_best
from .move_addition import ANIMATIONS, DESCRIPTIONS
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call

MOVE, TEMPLATE = 950, 273
EFFECT = 0x1D04738
COMMAND = 0x1D77470
MENU = 0x1B8A7C
ARENA = 0x5C2E0
HOOKS = {
    EFFECT: bytes.fromhex('6fa22d08'),
    COMMAND: bytes.fromhex('a92dd509'),
    MENU: bytes.fromhex('f0b5474680b4f8f767fc0006'),
    ARENA: bytes.fromhex('8021c90208400028'),
}
NUMERIC_ROW = bytes.fromhex('000000000100000032000209')
ROW = bytes.fromhex('7c0000000100100002000209')
DESCRIPTION = '使一只濒死的队友复活，并恢复一半最大HP。'
INVALID_TARGET = '请选择濒死的队友。'
WISH_SCRIPT, WISH_COMMAND = 0x082DA26F, 0x09D52DA9
FAIL_SCRIPT, MOVE_END = 0x082D9F1C, 0x082D8A4E
CURRENT_MOVE, SCRIPT = 0x020241EA, 0x02024214
ATTACKER, ACTIVE = 0x0202420B, 0x02024064
BATTLE_FLAGS, EXEC = 0x02022FEC, 0x02024068
BATTLE_STRUCT, MENU_OWNER = 0x0202449C, 0x020244B8
PLAYER, ENEMY, RESPONSE = 0x020244EC, 0x02024744, 0x02023864
MENU_EXIT = 0x0203CEE8
POSITIONS, PARTY_INDEXES, BATTLER_COUNT = 0x02024076, 0x0202406E, 0x0202406C
ABSENT, SCRIPTING_BATTLER = 0x02024210, 0x0202448B
GET_MON_DATA, MARK_EXEC = 0x0806A519, 0x0803F801
MAGIC = b'REVIVE1\0'

# These stable native routines are called through their original entry points.
# The two core hook windows are restored in the comparison after installation.
DEPENDENCIES = (
    (0x4CF10, 0x4CF88),                 # Choose party member and mark controller
    (0x33EA0, 0x33EDC),                # EmitChoosePokemon
    (0x33900, 0x33940),                # EmitSetMonData
    (0x5C2AC, 0x5C338),                # Player selection, including Arena
    (0x597CC, 0x598A4),                # Open party menu and return selection
    (0x1B89AC, 0x1B89F0),             # Native menu initialization
    (0x1B8A7C, 0x1B8AF8),             # Original switch confirmation
    (0x1B8F38, 0x1B8F6C),             # Map display slot to battle party index
    (0x1B9030, 0x1B90D0),             # Reorder and restore party around the menu
    (0x2DA26F, 0x2DA27B),             # Original Wish script and PP reduction
)

EQ, NE, LO, HS, AL = 0, 1, 3, 2, 14


def h(*words):
    return 'h', *words


def literal(register, value):
    return 'ldr', register, value


def branch(condition, label):
    return 'b', condition, label


def label(name):
    return 'label', name


def mov(dst, value):
    return 0x2000 | dst << 8 | value


def copy(dst, src):
    return 0x1C00 | src << 3 | dst


def cmp(reg, value):
    return 0x2800 | reg << 8 | value


def compare(left, right):
    return 0x4280 | right << 3 | left


def add(dst, left, right):
    return 0x1800 | right << 6 | left << 3 | dst


def addi(reg, value):
    return 0x3000 | reg << 8 | value


def lsl(dst, src, bits):
    return bits << 6 | src << 3 | dst


def lsr(dst, src, bits):
    return 0x0800 | bits << 6 | src << 3 | dst


def alu(operation, dst, rhs):
    return 0x4000 | operation << 6 | rhs << 3 | dst


def load(dst, base, offset=0):
    return 0x6800 | (offset // 4) << 6 | base << 3 | dst


def load8(dst, base, offset=0):
    return 0x7800 | offset << 6 | base << 3 | dst


def load16(dst, base):
    return 0x8800 | base << 3 | dst


def store(src, base):
    return 0x6000 | base << 3 | src


def store8(src, base, offset=0):
    return 0x7000 | offset << 6 | base << 3 | src


def tail(address):
    return literal(3, address | 1), h(0x4718)


def call_return():
    return label('call'), h(0x4718)


def script_branch(address):
    return b'\x28' + struct.pack('<I', address)


def script_at(address):
    dispatch = struct.pack('<BBIHI', 0x2A, 0, CURRENT_MOVE, MOVE, address + 17)
    body = b'\x00\x02\x03\xD4\xD4'
    animate = b'\x09\x0A'
    send_out = bytes.fromhex('4c0a4d0a730a4e0a003a520a')
    return dispatch + script_branch(WISH_SCRIPT) + body + animate + script_branch(MOVE_END) + animate + send_out + script_branch(MOVE_END)


# Script labels are offsets from script_at's dispatch.
BEGIN, WAIT, SUCCESS, SEND_OUT = 20, 21, 22, 29


def range_code(mapper):
    # r0 battler -> r0 party base, r1 first index, r2 exclusive end.
    return _assemble([
        h(0xB510), *_call(mapper), h(copy(4, 0), mov(1, 0), mov(2, 6), mov(3, 1), alu(0, 0, 3)),
        branch(EQ, 'player'), literal(0, ENEMY), branch(AL, 'side'),
        label('player'), literal(0, PLAYER),
        label('side'), literal(3, BATTLE_FLAGS), h(load(3, 3)), literal(1, 0x400040),
        h(alu(8, 3, 1)), branch(NE, 'split'),
        h(mov(1, 1), alu(8, 4, 1)), branch(EQ, 'full'),
        literal(1, 0x8000), h(alu(8, 3, 1)), branch(EQ, 'full'),
        label('split'), h(mov(1, 2), alu(8, 4, 1)), branch(EQ, 'first'),
        h(mov(1, 3), 0xBD10), label('first'), h(mov(2, 3)),
        label('full'), h(mov(1, 0), 0xBD10), *call_return(),
    ])


def eligible_code():
    # Only an occupied, fainted, non-Egg party entry is eligible.
    return _assemble([
        h(0xB510, copy(4, 0), mov(1, 0x39)), *_call(GET_MON_DATA), h(cmp(0, 0)), branch(NE, 'no'),
        h(copy(0, 4), mov(1, 0x0B)), *_call(GET_MON_DATA), h(cmp(0, 0)), branch(EQ, 'no'),
        h(copy(0, 4), mov(1, 0x2D)), *_call(GET_MON_DATA), h(cmp(0, 0)), branch(NE, 'no'),
        h(mov(0, 1), 0xBD10), label('no'), h(mov(0, 0), 0xBD10), *call_return(),
    ])


def candidate_code(ranges, eligible):
    # r0 battler, r1 requested index or 6 to scan for eligibility.
    # r0 returned index or 6 (no target); r1 returned address of the mon.
    return _assemble([
        h(0xB5F0, copy(4, 1)), *_call(ranges), h(copy(5, 0), copy(6, 2), cmp(4, 6)), branch(EQ, 'scan'),
        h(compare(4, 1)), branch(LO, 'no'), h(compare(4, 6)), branch(HS, 'no'),
        h(copy(6, 4), addi(6, 1)), branch(AL, 'try'),
        label('scan'), h(copy(4, 1)),
        label('try'), h(mov(7, 100), alu(13, 7, 4), add(7, 7, 5), copy(0, 7)),
        *_call(eligible), h(cmp(0, 0)), branch(NE, 'found'),
        h(addi(4, 1), compare(4, 6)), branch(LO, 'try'),
        label('no'), h(mov(0, 6), 0xBDF0),
        label('found'), h(copy(0, 4), copy(1, 7), 0xBDF0), *call_return(),
    ])


def sendout_code(mapper, success, sendout):
    # Only the user's own fainted on-field partner can be sent out again.
    return _assemble([
        h(0xB5F0, copy(4, 0), copy(5, 1)), literal(7, SCRIPT), literal(0, success), h(store(0, 7)),
        literal(0, BATTLE_FLAGS), h(load(0, 0), mov(1, 1), alu(8, 0, 1)), branch(EQ, 'done'),
        literal(0, POSITIONS), h(0x5D00, mov(1, 2), alu(1, 0, 1)), *_call(0x080A6A55),
        h(copy(6, 0)), literal(1, BATTLER_COUNT), h(load8(1, 1), compare(6, 1)), branch(HS, 'done'),
        h(lsl(0, 6, 1)), literal(1, PARTY_INDEXES), h(add(0, 0, 1), load16(0, 0), compare(0, 5)),
        branch(NE, 'done'),
        h(copy(0, 4)), *_call(mapper), h(copy(4, 0), copy(0, 6)), *_call(mapper),
        h(compare(0, 4)), branch(NE, 'done'),
        literal(0, ABSENT), h(load8(1, 0), mov(2, 1), alu(2, 2, 6), alu(14, 1, 2), store8(1, 0)),
        literal(0, BATTLE_STRUCT), h(load(0, 0), add(0, 0, 6), addi(0, 0x5C), store8(5, 0)),
        literal(0, SCRIPTING_BATTLER), h(store8(6, 0)), literal(0, sendout), h(store(0, 7)),
        label('done'), h(0xBDF0), *call_return(),
    ])


def revive_code(sendout):
    # r0 attacker, r1 selected party index, r2 native Pokemon address.
    # Request 0x2A uses a party mask and consumes an unsigned 16-bit HP value.
    return _assemble([
        h(0xB5F0, 0xB082, copy(4, 0), copy(5, 1), copy(0, 2), mov(1, 0x3A)),
        *_call(GET_MON_DATA), h(lsr(0, 0, 1)), branch(NE, 'hp'),
        h(mov(0, 1)),                         # 1 max HP is legal in UE56
        label('hp'), h(0xA901, 0x8008, 0x9100),
        literal(0, ACTIVE), h(store8(4, 0), mov(0, 0), mov(1, 0x2A), mov(2, 1), alu(2, 2, 5), mov(3, 2)),
        literal(6, 0x08033901), ('bl', 'emit'),
        h(copy(0, 4)), *_call(MARK_EXEC),
        h(copy(0, 4), copy(1, 5)), *_call(sendout),
        h(0xB002, 0xBDF0), label('emit'), h(0x4730), *call_return(),
    ])


def select_code(wait, candidates, revive):
    # r0 attacker, r1 6 for a new request or the picked index for a reply.
    return _assemble([
        h(0xB5F0, copy(4, 0), copy(5, 1)), *_call(candidates),
        h(copy(6, 0), copy(7, 1), cmp(6, 6)), branch(EQ, 'fail'),
        h(cmp(5, 6)), branch(NE, 'revive'),
        literal(0, BATTLE_FLAGS), h(load(0, 0), mov(1, 2), alu(8, 0, 1)),
        branch(NE, 'ask'), literal(1, POSITIONS), h(0x5D09, mov(2, 1), alu(8, 1, 2)),
        branch(NE, 'revive'),
        literal(2, 0x400000), h(alu(8, 0, 2)), branch(EQ, 'ask'),
        h(cmp(1, 2)), branch(EQ, 'revive'),
        label('ask'), literal(0, SCRIPT), literal(1, wait), h(store(1, 0)),
        literal(0, ACTIVE), h(store8(4, 0), lsl(1, 4, 9)), literal(0, RESPONSE),
        h(add(0, 0, 1), mov(1, 0), store8(1, 0), mov(0, 6)),
        *_call(0x0804CF11), h(0xBDF0),
        label('revive'), h(copy(0, 4), copy(1, 6), copy(2, 7)), *_call(revive), h(0xBDF0),
        label('fail'), literal(0, SCRIPT), literal(1, FAIL_SCRIPT), h(store(1, 0), 0xBDF0),
        *call_return(),
    ])


def dispatch_code(begin, wait, select):
    return _assemble([
        literal(0, CURRENT_MOVE), h(load16(0, 0)), literal(1, MOVE), h(compare(0, 1)),
        branch(NE, 'wish'), literal(2, SCRIPT), h(load(0, 2)), literal(1, begin), h(compare(0, 1)),
        branch(EQ, 'ready'), literal(1, wait), h(compare(0, 1)), branch(NE, 'wish'),
        label('ready'), literal(3, EXEC), h(load(3, 3), cmp(3, 0)), branch(NE, 'busy'),
        h(0xB510), literal(1, wait), h(compare(0, 1)), branch(EQ, 'reply'),
        literal(0, ATTACKER), h(load8(0, 0), mov(1, 6)), branch(AL, 'go'),
        label('reply'), literal(0, ATTACKER), h(load8(0, 0), lsl(1, 0, 9)),
        literal(3, RESPONSE), h(add(3, 3, 1), load8(1, 3), cmp(1, 0x22)),
        branch(NE, 'fail'), h(load8(1, 3, 1), cmp(1, 6)), branch(HS, 'fail'),
        label('go'), *_call(select), h(0xBD10),
        label('fail'), literal(1, FAIL_SCRIPT), h(store(1, 2), 0xBD10),
        label('busy'), h(0x4770), label('wish'), *tail(WISH_COMMAND), *call_return(),
    ])


def menu_scope(wait, ordinary):
    return [
        literal(0, CURRENT_MOVE), h(load16(0, 0)), literal(1, MOVE), h(compare(0, 1)),
        branch(NE, ordinary), literal(0, SCRIPT), h(load(0, 0)), literal(1, wait),
        h(compare(0, 1)), branch(NE, ordinary),
    ]


def menu_code(wait, ranges, eligible, message):
    return _assemble([
        *menu_scope(wait, 'switch'), literal(0, ATTACKER), h(load8(0, 0)),
        literal(1, MENU_OWNER), h(load8(1, 1), compare(0, 1)), branch(NE, 'switch'),
        h(0xB570, copy(4, 0)), *_call(0x081B1355), h(copy(5, 0), cmp(5, 6)),
        branch(HS, 'invalid'), *_call(0x081B8F39), h(copy(6, 0), copy(0, 4)), *_call(ranges),
        h(compare(6, 1)), branch(LO, 'invalid'), h(compare(6, 2)), branch(HS, 'invalid'),
        h(mov(0, 100), alu(13, 0, 5)), literal(1, PLAYER), h(add(0, 0, 1)),
        *_call(eligible), h(cmp(0, 0)), branch(EQ, 'invalid'),
        literal(1, MENU_EXIT), h(store8(6, 1, 1), mov(0, 1), store8(0, 1), 0xBD70),
        label('invalid'), literal(0, 0x02021FC4), literal(1, message), *_call(0x08008EE1),
        h(mov(0, 0), 0xBD70),
        # Replay the displaced native prologue with its cursor call and frame.
        label('switch'), h(0xB5F0, 0x4647, 0xB480), *_call(0x081B1355), h(lsl(0, 0, 24)),
        *tail(0x081B8A89), *call_return(),
    ])


def arena_code(wait):
    # Only this scoped request bypasses the Arena's automatic next slot.
    return _assemble([
        h(0xB407), *menu_scope(wait, 'normal'), h(0xBC07), *tail(0x0805C331),
        label('normal'), h(0xBC07, 0x2180, 0x02C9, 0x4008, 0x2800), branch(EQ, 'manual'),
        *tail(0x0805C2EB), label('manual'), *tail(0x0805C331),
    ])


BLOCKS = ('script', 'ranges', 'eligible', 'candidate', 'sendout', 'revive',
          'select', 'menu', 'arena', 'message', 'description', 'dispatcher')


def blobs(address, mapper):
    script = address['script']
    wait = script + WAIT
    data = {
        'script': script_at(script),
        'ranges': range_code(mapper),
        'eligible': eligible_code(),
        'candidate': candidate_code(address['ranges'], address['eligible']),
        'sendout': sendout_code(mapper, script + SUCCESS, script + SEND_OUT),
        'revive': revive_code(address['sendout']),
        'select': select_code(wait, address['candidate'], address['revive']),
        'menu': menu_code(wait, address['ranges'], address['eligible'], address['message']),
        'arena': arena_code(wait),
        'message': encode_text(INVALID_TARGET),
        'description': encode_text(DESCRIPTION),
    }
    directory = MAGIC + struct.pack(f'<{len(BLOCKS)}I', *(address[name] for name in BLOCKS))
    data['dispatcher'] = dispatch_code(script + BEGIN, wait, address['select']) + directory
    return data


def redirect(address, size):
    return b'\x00\x4B\x18\x47' + struct.pack('<I', address | 1) + b'\xC0\x46' * ((size - 8) // 2)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Revival Blessing source fingerprint differs')
    entry = next(move for move in gen9.load_pack()['moves'] if move['key'] == 'revival_blessing')
    if (entry['fields'] != {'power': 0, 'accuracy': 0, 'pp': 1, 'priority': 0}
            or entry['type_name'] != 'NORMAL' or entry['category_name'] != 'STATUS'
            or entry['target'] != 'TARGET_USER' or entry['reference_effect'] != 'EFFECT_REVIVAL_BLESSING'):
        raise RomError('Revival Blessing source rule differs')
    for site, original in HOOKS.items():
        if rom.source[site:site + len(original)] != original:
            raise RomError('Revival Blessing source hook differs')
        if not rom._writable(site, site + len(original)):
            rom.authorize(site, site + len(original), 'Native Revival Blessing party selection')


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256:
        raise RomError('Revival Blessing source fingerprint differs')
    bans = native_metronome_bans
    if (MOVE not in bans.ADDED or rom.read(bans.HOOK, 4) == bans.CALL
            or bans.validate(SimpleNamespace(rom=rom))):
        raise RomError('Revival Blessing requires the existing native Metronome rejection list')
    for start, end in DEPENDENCIES:
        current = bytearray(rom.read(start, end - start))
        for site in (MENU, ARENA):
            if start <= site < end:
                current[site - start:site - start + len(HOOKS[site])] = HOOKS[site]
        if current != rom.source[start:end]:
            raise RomError(f'Revival Blessing native dependency differs at {start:#x}')
    return GBA_BASE + native_last_respects._owner(rom) + native_last_respects.MAPPER_OFFSET


def _owner(rom):
    mapper = _dependencies(rom)
    dispatcher = rom.pointer(COMMAND) - 1
    prefix_size = len(dispatch_code(0, 0, 0))
    directory = rom.read(dispatcher + prefix_size, len(MAGIC) + 4 * len(BLOCKS))
    if not directory.startswith(MAGIC):
        raise RomError('Revival Blessing runtime directory differs')
    address = dict(zip(BLOCKS, struct.unpack_from(f'<{len(BLOCKS)}I', directory, len(MAGIC))))
    if address['dispatcher'] != GBA_BASE + dispatcher or len(set(address.values())) != len(address):
        raise RomError('Revival Blessing runtime addresses differ')
    for name, data in blobs(address, mapper).items():
        start = address[name] - GBA_BASE
        if start % 4 or (start, start + len(data)) not in rom.allocations or rom.read(start, len(data)) != data:
            raise RomError(f'Revival Blessing owned {name} differs')
    cell = rom.pointer(0x1C3EFC) + (MOVE - 1) * 4
    anim = ANIMATIONS + MOVE * 4
    animation = ANIMATIONS + TEMPLATE * 4
    if (rom.pointer(EFFECT) + GBA_BASE != address['script']
            or rom.read(MENU, len(HOOKS[MENU])) != redirect(address['menu'], len(HOOKS[MENU]))
            or rom.read(ARENA, len(HOOKS[ARENA])) != redirect(address['arena'], len(HOOKS[ARENA]))
            or rom.read(rom.pointer(0x1CC) + MOVE * 12, 12) != ROW
            or rom.pointer(cell) + GBA_BASE != address['description']
            or rom.read(anim, 4) != rom.source[animation:animation + 4]):
        raise RomError('Revival Blessing native hooks or move row differ')
    return address, cell


def approved_references(rom):
    try:
        address, cell = _owner(rom)
        animation = struct.unpack_from('<I', rom.source, ANIMATIONS + TEMPLATE * 4)[0]
        return {COMMAND: address['dispatcher'] | 1, EFFECT: address['script'],
                MENU + 4: address['menu'] | 1, ARENA + 4: address['arena'] | 1,
                cell: address['description'], ANIMATIONS + MOVE * 4: animation}
    except (RomError, ValueError, struct.error):
        return {}


def recognize(rom, ident, row, animation):
    native = ANIMATIONS + TEMPLATE * 4
    return (ident == MOVE and row == ROW and animation == rom.source[native:native + 4]
            and bool(approved_references(rom)))


def validate(project):
    rom = project.rom
    if all(rom.read(site, len(original)) == original for site, original in HOOKS.items()):
        return []
    try:
        _owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Revival Blessing: {error}'}]


def install(project):
    rom, moves = project.rom, project.move_addition
    authorize(rom)
    mapper = _dependencies(rom)
    row = moves.offset('stats') + MOVE * 12
    cell = moves.offset('descriptions') + (MOVE - 1) * 4
    anim = ANIMATIONS + MOVE * 4
    animation = ANIMATIONS + TEMPLATE * 4
    default_description = struct.unpack_from('<I', rom.source, DESCRIPTIONS)[0]
    if (moves.layout['count'] <= MOVE or rom.read(row, 12) != NUMERIC_ROW
            or project.adapter.get_record('moves', MOVE)['name'].strip() != '复生祈祷'
            or rom.read(anim, 4) != rom.source[ANIMATIONS + 4:ANIMATIONS + 8]
            or rom.pointer(cell) + GBA_BASE != default_description
            or not all(rom.read(site, len(original)) == original for site, original in HOOKS.items())):
        raise RomError('Revival Blessing requires the original numeric move and owner hooks')
    geometry = blobs(dict.fromkeys(BLOCKS, 0), mapper)
    with rom.transaction('Revival Blessing from native party selection and HP controller'):
        address = {}
        for name in sorted(BLOCKS, key=lambda key: len(geometry[key]), reverse=True):
            size = len(geometry[name])
            if size > 256:
                raise RomError(f'Revival Blessing {name} needs a larger ROM allocation')
            address[name] = GBA_BASE + _allocate_best(rom, size, 0, len(rom.source))
        for name, data in blobs(address, mapper).items():
            rom.write(address[name] - GBA_BASE, data)
        rom.write_pointer(EFFECT, address['script'] - GBA_BASE)
        rom.write_pointer(COMMAND, address['dispatcher'] - GBA_BASE + 1)
        rom.write(MENU, redirect(address['menu'], len(HOOKS[MENU])))
        rom.write(ARENA, redirect(address['arena'], len(HOOKS[ARENA])))
        rom.write(row, ROW)
        rom.write(anim, rom.source[animation:animation + 4])
        rom.write_pointer(cell, address['description'] - GBA_BASE)
        _owner(rom)
    return {'move': MOVE, 'addresses': address,
            'runtime_bytes': sum(map(len, geometry.values())), 'extra_ram': 0}
