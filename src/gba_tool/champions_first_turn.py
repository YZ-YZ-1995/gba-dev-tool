"""Use the native first-turn flag when choosing Fake Out and First Impression."""

import hashlib
from pathlib import Path
import struct

from . import champions_encore_priority as encore
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


MOVES = (252, 623)
MENU, MASK, ACTION, PRIORITY = 0x1D4F058, 0x1D4EF2C, 0x3E33C, 0x1D497F0
HOOKS = {MENU: bytes.fromhex('1d8058236343019a'), MASK: bytes.fromhex('0135042d00d011e7'),
         ACTION: bytes.fromhex('0c4a0d490b785820'), PRIORITY: bytes.fromhex('564fa04210d00c23')}
ATTACKER, CURRENT, MONS, DISABLE = 0x0202420B, 0x020241EA, 0x02024084, 0x020242BC
BATTLE, GIMMICKS, BATTLE_FLAGS = 0x02024218, 0x0203F014, 0x02022FEC
SELECTION_FAILED = bytes.fromhex('11e5003e')
DEPENDENCIES = ((0x505F8, 0x5063E), (0x1D047C8, 0x1D047CC), (0x1D055DF, 0x1D055F6),
                (0x1D77328, 0x1D7732C), (0x1D74830, 0x1D74834), (0x3E160, 0x3E186),
                (0x1D4F0A4, 0x1D4F0D8), (0x1D5C38C, 0x1D5C3C0), (0x1D5CC78, 0x1D5CCF0),
                (0x1D66C84, 0x1D66CAA), (0x1D6AAC4, 0x1D6AAE8))
RULES = Path(__file__).resolve().parents[2] / 'references/ue56-upstream/src/battle_util.c'
RULES_SHA256 = '7aa77ee929a02edebd76f388213d4d70d9d3aa7a1e65eebe1a2409d7300a4273'


def forbidden(gimmick):
    # R0 is the move and R1 is the battler. Reuse the byte read by opcode 82.
    return _assemble([
        ('h', 0x2903), ('b', 8, 'allowed'), ('h', 0x2800 | MOVES[0]), ('b', 0, 'flag'),
        ('ldr', 2, MOVES[1]), ('h', 0x4290), ('b', 1, 'allowed'),
        ('label', 'flag'), ('h', 0x221C, 0x434A), ('ldr', 3, DISABLE),
        ('h', 0x189B, 0x7D9A, 0x2A00), ('b', 1, 'allowed'),
        ('ldr', 3, gimmick | 1), ('h', 0x4718),
        ('label', 'allowed'), ('h', 0x2000, 0x4770),
    ])


def unconverted(z_check):
    # A usable Max move can begin as a regular slot ID before the original
    # Max conversion. Read exactly the active or selected native bits used by
    # the old menu. Legacy Z selection is identified by its own pending bits.
    return _assemble([
        ('h', 0xB510, 0x0004), ('ldr', 2, BATTLE), ('h', 0x6812, 0x2A00), ('b', 0, 'pending'),
        ('h', 0x322B, 0x2330, 0x434B, 0x5CD2, 0x2306, 0x421A), ('b', 1, 'converted'),
        ('label', 'pending'), ('ldr', 0, GIMMICKS), ('h', 0x6800, 0x2800), ('b', 0, 'ordinary'),
        ('h', 0x2201, 0x4211), ('b', 1, 'opponent'),
        ('h', 0x7802, 0x2902), ('b', 1, 'shifted'), ('h', 0x08D2),
        ('label', 'shifted'), ('h', 0x2307, 0x401A, 0x2A03), ('b', 0, 'converted'),
        ('h', 0x2A01), ('b', 1, 'ordinary'), ('b', 14, 'z_link'),
        ('label', 'opponent'), ('h', 0x0002, 0x32FF, 0x7852, 0x2310, 0x421A), ('b', 0, 'ordinary'),
        ('h', 0x2301, 0x408B, 0x2202, 0x405A, 0x4313, 0x7B02, 0x0712, 0x0F12, 0x421A),
        ('b', 1, 'ordinary'),
        ('label', 'z_link'), ('ldr', 2, BATTLE_FLAGS), ('h', 0x7812, 0x2302, 0x421A),
        ('b', 0, 'check_crystal'), ('h', 0x1840, 0x7A00, 0x2800), ('b', 0, 'ordinary'),
        ('label', 'check_crystal'), ('h', 0x0020, 0xBC10, 0xBC08, 0x469E),
        ('ldr', 3, z_check | 1), ('h', 0x4718),
        ('label', 'ordinary'), ('h', 0x2001, 0xBD10), ('label', 'converted'), ('h', 0x2000, 0xBD10),
    ])


def requires_base_move():
    # Both base moves deal damage. A pending Z selection only bypasses this
    # check if the original effective crystal belongs to the move's type.
    return _assemble([
        ('h', 0xB530, 0x0005, 0x000C, 0x0008, 0x2100), *_call(0x09D686A4),
        ('h', 0x2899), ('b', 1, 'regular'), ('h', 0x0020), *_call(0x09D6AAC4),
        ('h', 0x2DFC), ('b', 0, 'normal'), ('h', 0x2806), ('b', 14, 'result'),
        ('label', 'normal'), ('h', 0x2800), ('label', 'result'), ('b', 1, 'regular'),
        ('h', 0x2000, 0xBD30), ('label', 'regular'), ('h', 0x2001, 0xBD30),
        ('label', 'call'), ('h', 0x4718),
    ])


def menu_code(check, message):
    return _assemble([
        ('ldr', 3, CURRENT), ('h', 0x801D, 0xB507, 0x0028, 0x0021), *_call(check),
        ('h', 0x2800, 0xBC07, 0xBC08, 0x469E), ('b', 0, 'original'),
        ('ldr', 3, message), *_jump(0x09D4F262),
        ('label', 'original'), ('h', 0x2358, 0x4363, 0x9A01), *_jump(GBA_BASE + MENU + 8),
        ('label', 'call'), ('h', 0x4718),
    ])


def mask_code(check):
    # Original frame SP+0x10 is the requested limitations mask. Its bit 6
    # is set by native complete-selection callers but clear for narrow queries.
    return _assemble([
        ('h', 0xB50F, 0x9B09, 0x065B), ('b', 5, 'next'),
        ('h', 0x9806, 0x0031), *_call(check), ('h', 0x2800), ('b', 0, 'next'),
        ('h', 0x2001, 0x40A8, 0x4304),
        ('label', 'next'), ('h', 0xBC0F, 0xBC08, 0x469E, 0x3501, 0x2D04), ('b', 0, 'end'),
        *_jump(0x09D4ED58), ('label', 'end'), *_jump(0x09D4EF34), ('label', 'call'), ('h', 0x4718),
    ])


def action_code(check):
    # Resolving the actual move after Encore can invalidate a selection that
    # was legal in the menu. Enter the original Struggle setup including its
    # hit marker and target, then return here once with MOVE_STRUGGLE.
    return _assemble([
        ('h', 0xB507), ('ldr', 1, ATTACKER), ('h', 0x7809), ('ldr', 0, CURRENT), ('h', 0x8800),
        *_call(check), ('h', 0x2800, 0xBC07, 0xBC08, 0x469E), ('b', 0, 'original'),
        ('ldr', 6, ATTACKER), *_jump(0x0803E160),
        ('label', 'original'), ('ldr', 2, MONS), ('ldr', 1, ATTACKER), ('h', 0x780B, 0x2058),
        *_jump(GBA_BASE + ACTION + 8), ('label', 'call'), ('h', 0x4718),
    ])


def priority_code(check):
    # The existing Encore wrapper has already resolved the move in R6. Use
    # that same move for first-turn legality in ordering and Upper Hand only.
    return _assemble([
        ('h', 0xB507, 0x9A0B),
        ('ldr', 3, encore.ORDER_RETURNS[0]), ('h', 0x429A), ('b', 0, 'chosen'),
        ('ldr', 3, encore.ORDER_RETURNS[1]), ('h', 0x429A), ('b', 0, 'chosen'),
        ('ldr', 3, encore.UPPER_HAND_RETURN), ('h', 0x429A), ('b', 1, 'original'),
        ('label', 'chosen'), ('h', 0x0030, 0x0029), *_call(check), ('h', 0x2800), ('b', 0, 'original'),
        ('h', 0x26A5),
        ('label', 'original'), ('h', 0xBC07, 0xBC08, 0x469E), ('ldr', 7, 0x09D4994C),
        ('h', 0x683F, 0x42A0), ('b', 0, 'without_gale_wings'),
        ('h', 0x230C), *_jump(GBA_BASE + PRIORITY + 8),
        ('label', 'without_gale_wings'), *_jump(0x09D49818), ('label', 'call'), ('h', 0x4718),
    ])


def menu_block(at, check):
    message = GBA_BASE + at + 4 + len(menu_code(check, 0))
    return struct.pack('<I', check | 1) + menu_code(check, message) + SELECTION_FAILED


def hook(at):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + at + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[at:at + 8] != before for at, before in HOOKS.items()):
        raise RomError('Champions first-turn moves require the verified native action paths')
    for site in HOOKS:
        if not rom._writable(site, site + 8):
            rom.authorize(site, site + 8, 'Champions first-turn moves')


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.read(a, b - a) != rom.source[a:b] for a, b in DEPENDENCIES):
        raise RomError('Champions first-turn native command, move script or Struggle setup differs')
    stats = rom.pointer(0x1CC)
    if any(rom.read(stats + move * 12, 1) != b'\xa0' or rom.read(stats + move * 12 + 2, 1) != kind
           for move, kind in zip(MOVES, (b'\0', b'\x06'))):
        raise RomError('Champions first-turn move IDs or common native effect differ')
    encore.owner(rom)


def owner(rom):
    _dependencies(rom)
    menu = rom.pointer(MENU + 4) - 5
    mask = rom.pointer(MASK + 4) - 1
    action = rom.pointer(ACTION + 4) - 1
    priority = rom.pointer(PRIORITY + 4) - 1
    check = rom.pointer(menu) - 1
    gimmick = rom.pointer(check + len(forbidden(GBA_BASE)) - 4) - 1
    crystal = rom.pointer(gimmick + len(unconverted(GBA_BASE)) - 4) - 1
    absolute = GBA_BASE + check
    for site, at in ((MENU, menu + 4), (MASK, mask), (ACTION, action), (PRIORITY, priority)):
        if rom.read(site, 8) != hook(at):
            raise RomError('Champions first-turn entry differs')
    for at, raw in ((menu, menu_block(menu, absolute)), (mask, mask_code(absolute)),
                    (action, action_code(absolute)), (priority, priority_code(absolute)),
                    (check, forbidden(GBA_BASE + gimmick)),
                    (gimmick, unconverted(GBA_BASE + crystal)), (crystal, requires_base_move())):
        if at & 3 or (at, at + len(raw)) not in rom.allocations or rom.read(at, len(raw)) != raw:
            raise RomError('Champions first-turn runtime differs')
    return menu, mask, action, priority, check, gimmick, crystal


def approved_references(rom):
    if rom.read(PRIORITY, 8) == HOOKS[PRIORITY]:
        return {}
    try:
        _, _, _, priority, check, _, _ = owner(rom)
        compare = struct.pack('<I', encore.UPPER_HAND_RETURN)
        offset = priority_code(GBA_BASE + check).index(compare)
        return {priority + offset: encore.UPPER_HAND_RETURN}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    if all(rom.read(at, 8) == before for at, before in HOOKS.items()):
        return []
    try:
        owner(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'First-turn moves: {error}'}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    rules = RULES.read_bytes()
    if (hashlib.sha256(rules).hexdigest() != RULES_SHA256
            or b'!IsBattlersFirstTurn(battler) && GetConfig(B_FIRST_TURN_MOVE) >= GEN_CHAMPIONS' not in rules):
        raise RomError('Pinned Champions first-turn rule differs')
    if any(rom.read(at, 8) != before for at, before in HOOKS.items()):
        raise RomError('Champions first-turn hooks are already occupied')
    with rom.transaction('Apply Champions first-turn move selection'):
        crystal = requires_base_move()
        crystal_at = _allocate_best(rom, len(crystal), 0, len(rom.data))
        gimmick = unconverted(GBA_BASE + crystal_at)
        gimmick_at = _allocate_best(rom, len(gimmick), 0, len(rom.data))
        predicate = forbidden(GBA_BASE + gimmick_at)
        check = _allocate_best(rom, len(predicate), 0, len(rom.data))
        absolute = GBA_BASE + check
        mask, action, priority = mask_code(absolute), action_code(absolute), priority_code(absolute)
        menu_at = _allocate_best(rom, len(menu_block(0, absolute)), 0, len(rom.data))
        mask_at = _allocate_best(rom, len(mask), 0, len(rom.data))
        action_at = _allocate_best(rom, len(action), 0, len(rom.data))
        priority_at = _allocate_best(rom, len(priority), 0, len(rom.data))
        data = menu_block(menu_at, absolute)
        for at, raw in ((menu_at, data), (mask_at, mask), (action_at, action), (check, predicate),
                        (priority_at, priority), (gimmick_at, gimmick), (crystal_at, crystal)):
            rom.write(at, raw)
        for site, at in ((MENU, menu_at + 4), (MASK, mask_at), (ACTION, action_at), (PRIORITY, priority_at)):
            rom.write(site, hook(at))
        owner(rom)
    return {'moves': list(MOVES), 'bytes': sum(map(len, (data, mask, action, priority, predicate, gimmick, crystal))),
            'extra_ram': 0}
