"""Use the original conditions for Champions move selection and availability."""
import hashlib
import struct

from . import champions_first_turn as first_turn
from . import native_gen9_repeat_call_bans as repeat_calls
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook


SPIT_UP, LAST_RESORT, BURN_UP, DOUBLE_SHOCK = 255, 387, 645, 979
MOVES = (SPIT_UP, LAST_RESORT, BURN_UP, DOUBLE_SHOCK)
MENU, MASK = 0x1D4F060, 0x1D4ED58
BEFORE = {MENU: bytes.fromhex('d318029a9b180533'), MASK: bytes.fromhex('039a6b00d3189b89')}
MOVES_TABLE, MOVE_SIZE = 0x1CC, 12
TYPE_CHECK, FIND_MOVE, Z_MOVE = 0x09D4B194, 0x09D4B294, 0x09D5CB64
MOVE_CONDITIONS = ((SPIT_UP, 0x76, 0), (LAST_RESORT, 0xA8, 0), (BURN_UP, 0xB9, 10), (DOUBLE_SHOCK, 0xB9, 13))
DEPENDENCIES = ((0x1D4B194, 0x1D4B1D4), (0x1D4B294, 0x1D4B2C4),
                (0x1D61E98, 0x1D61ED0), (0x1D65D7C, 0x1D65DF8),
                (0x1D65FE4, 0x1D66014), (0x1D66018, 0x1D66020),
                (0x1D5CB64, 0x1D5CC58), (0x1D5CC5C, 0x1D5CC68), (0x1D5CC6C, 0x1D5CC78),
                (0x1D4ED38, MASK), (MASK+8, 0x1D4ED76), (MENU+8, 0x1D4F080),
                (0x1D4F25C, 0x1D4F26C))
DIRECTORY = struct.Struct('<5I')
STOCK_SLEEP_MASK_RETURN = 0x09D580EB
OWNED_SLEEP_MASK_RETURN_OFFSET = 13  # Thumb return immediately after the native mask call.


def _last_resort():
    # r0 = battler. The original used-move bitfield is bits 3..6 at +8.
    # Each other occupied move slot must have been used at least once.
    return _assemble([
        ('h', 0xB5F0, 0x0004), ('ldr', 1, LAST_RESORT), *_call(FIND_MOVE),
        ('h', 0x2803), ('b', 8, 'no'), ('h', 0x0005, 0x2658, 0x4366),
        ('ldr', 3, first_turn.MONS), ('h', 0x18F6, 0x360C, 0x2330, 0x4363),
        ('ldr', 2, first_turn.BATTLE), ('h', 0x6812, 0x2A00), ('b', 0, 'no'),
        ('h', 0x18D2, 0x7A17, 0x08FF, 0x2000, 0x2100),
        ('label', 'slot'), ('h', 0x42A8), ('b', 0, 'next'),
        ('h', 0x8832, 0x2A00), ('b', 0, 'next'),
        ('h', 0x003A, 0x40C2, 0x07D2), ('b', 5, 'no'), ('h', 0x2101),
        ('label', 'next'), ('h', 0x3602, 0x3001, 0x2804), ('b', 1, 'slot'),
        ('h', 0x2001, 0x4048, 0xBDF0),
        ('label', 'no'), ('h', 0x2001, 0xBDF0),
        ('label', 'call'), ('h', 0x4718),
    ])


def _condition(last_resort):
    # r0 = move, r1 = battler. Return 1 when the base move cannot be selected.
    return _assemble([
        ('h', 0x2903), ('b', 8, 'allowed'), ('h', 0x2800 | SPIT_UP), ('b', 0, 'stockpile'),
        ('ldr', 2, LAST_RESORT), ('h', 0x4290), ('b', 0, 'last_resort'),
        ('ldr', 2, BURN_UP), ('h', 0x4290), ('b', 0, 'fire'),
        ('ldr', 2, DOUBLE_SHOCK), ('h', 0x4290), ('b', 1, 'allowed'),
        ('h', 0x0008, 0x210D), ('b', 14, 'type'),
        ('label', 'fire'), ('h', 0x0008, 0x210A),
        ('label', 'type'), ('h', 0xB500), *_call(TYPE_CHECK), ('h', 0x2101, 0x4048, 0xBD00),
        ('label', 'last_resort'), ('h', 0x0008), ('ldr', 3, last_resort | 1), ('h', 0x4718),
        ('label', 'stockpile'), ('ldr', 3, first_turn.BATTLE), ('h', 0x681B, 0x2B00), ('b', 0, 'allowed'),
        ('h', 0x2230, 0x434A, 0x189B, 0x3320, 0x7A9B, 0x079B), ('b', 1, 'allowed'),
        ('h', 0x2001, 0x4770), ('label', 'allowed'), ('h', 0x2000, 0x4770),
        ('label', 'call'), ('h', 0x4718),
    ])


def _base_z_move():
    # Only the Max conversion bypasses Spit Up's stockpile requirement.
    # Native Z eligibility handles both typed crystals and Eevee's signature
    # Last Resort conversion. Preserve its one write to the battle script state.
    return _assemble([
        ('h', 0x2800 | SPIT_UP), ('b', 0, 'base'),
        ('ldr', 2, first_turn.BATTLE), ('h', 0x6812, 0x2A00), ('b', 0, 'base'),
        ('h', 0xB530, 0x0014, 0x34EC, 0x8825), *_call(Z_MOVE),
        ('h', 0x8025, 0x4241, 0x4148, 0xBD30),
        ('label', 'base'), ('h', 0x2001, 0x4770),
        ('label', 'call'), ('h', 0x4718),
    ])


def _check(condition, gimmick):
    return _assemble([
        ('h', 0xB503), *_call(condition), ('h', 0x2800, 0xBC03), ('b', 0, 'allowed'),
        ('h', 0xBC08, 0x469E), ('ldr', 3, gimmick | 1), ('h', 0x4718),
        ('label', 'allowed'), ('h', 0x2000, 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])


def _menu(check, message):
    return _assemble([
        ('h', 0xB507, 0x0028, 0x0021), *_call(check),
        ('h', 0x2800, 0xBC07, 0xBC08, 0x469E), ('b', 0, 'native'),
        ('ldr', 3, message), *_jump(0x09D4F262),
        # The absolute hook uses r3, so recover its original battler offset.
        ('label', 'native'), ('h', 0x2358, 0x4363, *struct.unpack('<4H', BEFORE[MENU])),
        *_jump(GBA_BASE+MENU+8), ('label', 'call'), ('h', 0x4718),
    ])


def _mask(check, sleep_return):
    return _assemble([
        ('h', *struct.unpack('<4H', BEFORE[MASK]), 0xB50F, 0x9909, 0x0649), ('b', 5, 'native'),
        # Sleep Talk calls the older mask with all eight bits enabled. Its
        # battle effect still validates what it calls when it executes.
        ('h', 0x9A10), ('ldr', 1, sleep_return), ('h', 0x428A), ('b', 0, 'native'),
        ('h', 0x0018, 0x0031), *_call(check), ('h', 0x2800), ('b', 0, 'native'),
        ('h', 0x2001, 0x40A8, 0x4304),
        ('label', 'native'), ('h', 0x9B04, 0x469E, 0xBC0F, 0xB001), *_jump(GBA_BASE+MASK+8),
        ('label', 'call'), ('h', 0x4718),
    ])


def _dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or any(rom.source[at:at+8] != stock for at, stock in BEFORE.items())
            or any(rom.read(a, b-a) != rom.source[a:b] for a, b in DEPENDENCIES)):
        raise RomError('Conditional moves require the verified native selection and effect paths')
    table = rom.pointer(MOVES_TABLE)
    if any(rom.pointer(site) != table for site in (0x1D5CC58, 0x1D66014)):
        raise RomError('Conditional move checks and the native effects disagree on the move table')
    for move, effect, kind in MOVE_CONDITIONS:
        row = rom.read(table+MOVE_SIZE*move, MOVE_SIZE)
        if (row[0], row[2], row[9]) != (effect, kind, kind):
            raise RomError(f'Conditional move {move} differs from its original battle effect')
    menu, _, _, _, check, _, _ = first_turn.owner(rom)
    message = GBA_BASE + menu + 4 + len(first_turn.menu_code(GBA_BASE+check, 0))
    sleep_return = STOCK_SLEEP_MASK_RETURN
    if rom.read(repeat_calls.SLEEP_MASK, len(repeat_calls.BEFORE[2])) != repeat_calls.BEFORE[2]:
        sleep_return = repeat_calls._owner(rom)[repeat_calls.SLEEP_MASK] + OWNED_SLEEP_MASK_RETURN_OFFSET
    return message, sleep_return


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[at:at+8] != stock for at, stock in BEFORE.items()):
        raise RomError('Conditional moves require the verified native selection sites')
    for at in BEFORE:
        if not rom._writable(at, at+8):
            rom.authorize(at, at+8, 'Native Champions conditional move selection')


def _programs(addresses, message, sleep_return):
    check, condition, last_resort, gimmick, crystal = (GBA_BASE+a for a in addresses)
    return (_check(condition, gimmick), _condition(last_resort), _last_resort(),
            first_turn.unconverted(crystal), _base_z_move(),
            DIRECTORY.pack(*addresses)+_menu(check, message), _mask(check, sleep_return))


def owner(rom):
    message, sleep_return = _dependencies(rom)
    menu = rom.pointer(MENU+4)-1-DIRECTORY.size
    mask = rom.pointer(MASK+4)-1
    addresses = DIRECTORY.unpack(rom.read(menu, DIRECTORY.size))
    if rom.read(MENU, 8) != hook(menu+DIRECTORY.size) or rom.read(MASK, 8) != hook(mask):
        raise RomError('Conditional-move hook differs')
    for at, data in zip((*addresses, menu, mask), _programs(addresses, message, sleep_return), strict=True):
        if at & 3 or (at, at+len(data)) not in rom.allocations or rom.read(at, len(data)) != data:
            raise RomError('Conditional-move runtime differs from its full registration')
    return (*addresses, menu, mask)


def validate(project):
    try:
        if any(project.rom.read(at, 8) != stock for at, stock in BEFORE.items()):
            owner(project.rom)
        return []
    except (RomError, struct.error, ValueError) as error:
        return [{'severity': 'error', 'message': f'Champions conditional moves: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    message, sleep_return = _dependencies(rom)
    source = first_turn.RULES.read_bytes()
    if (hashlib.sha256(source).hexdigest() != first_turn.RULES_SHA256
            or any(source.count(rule) != 2 for rule in (b'B_SPIT_UP_SELECTABLE', b'B_MOVES_THAT_REMOVE_TYPE',
                                                       b'B_LAST_RESORT_SELECTABLE'))):
        raise RomError('Pinned Champions conditional-move rules differ')
    if any(rom.read(at, 8) != stock for at, stock in BEFORE.items()):
        raise RomError('Conditional-move selection sites are already occupied')
    with rom.transaction('Apply original stockpile, typing and move-history rules to Champions selection'):
        parts = _programs((0,)*5, message, sleep_return)
        addresses = tuple(_allocate_best(rom, len(part), 0, len(rom.data)) for part in parts)
        for at, data in zip(addresses, _programs(addresses[:5], message, sleep_return), strict=True):
            rom.write(at, data)
        rom.write(MENU, hook(addresses[-2]+DIRECTORY.size))
        rom.write(MASK, hook(addresses[-1]))
        owner(rom)
    return {'moves': list(MOVES), 'bytes': sum(map(len, parts))+16, 'extra_ram': 0}
