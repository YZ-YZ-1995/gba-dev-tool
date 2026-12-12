"""Apply the consecutive-use rule in the active native selection readers."""

import struct

from . import native_gen9_repeat_call_bans as call_bans, native_repeat_limit
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump


MENU, MASK = 0x1D4F164, 0x1D4EE50
HOOKS = {MENU: bytes.fromhex('63430199cb185333'), MASK: bytes.fromhex('8f430dd058227243')}
MENU_DENY, MASK_DENY, MASK_NO_TORMENT = 0x09D4F180, 0x09D4EEDE, 0x09D4EE70
LAST_PRINTED = 0x02024240
AFTER_SLEEP_CALL = bytes.fromhex('290081430800')
DEPENDENCIES = (
    (0x3FB4C, 0x3FB54), (0x3FECC, 0x3FED4), (0x1D4F162, MENU),
    (MENU + 8, 0x1D4F18A), (0x1D4F262, 0x1D4F26C), (0x1D4F2C0, 0x1D4F2C4),
    (0x1D4EE4E, MASK), (MASK + 8, 0x1D4EE74), (0x1D4EEDE, 0x1D4EEE2),
)


def predicate():
    # r0 is the proposed move and r1 the battler. Called moves keep the
    # command that was printed, while a switched battler has a cleared entry.
    return _assemble([
        ('h', 0x2903), ('b', 8, 'allow'), ('h', 0x0049), ('ldr', 2, LAST_PRINTED),
        ('h', 0x5A51, 0x4288), ('b', 1, 'allow'),
        ('ldr', 2, native_repeat_limit.MOVES[0]), ('h', 0x4290), ('b', 0, 'deny'),
        ('ldr', 2, native_repeat_limit.MOVES[1]), ('h', 0x4290), ('b', 0, 'deny'),
        ('label', 'allow'), ('h', 0x2000, 0x4770), ('label', 'deny'), ('h', 0x2001, 0x4770),
    ])


def menu_code(check):
    return _assemble([
        ('h', 0xB407, 0x0028, 0x0021), *_call(check), ('h', 0x2800, 0xBC07), ('b', 1, 'deny'),
        ('h', 0x2358, *struct.unpack('<4H', HOOKS[MENU])), *_jump(GBA_BASE + MENU + 8),
        ('label', 'deny'), *_jump(MENU_DENY), ('label', 'call'), ('h', 0x4718),
    ])


def mask_code(check, sleep_return):
    # The real upper mask uses bit 7 for its full Torment check. The original
    # caller's LR is at SP+0x2c before our three-register save. Sleep Talk uses
    # this same full mask for its random call and must retain the stock rules.
    return _assemble([
        ('h', 0xB407, 0x0638), ('b', 5, 'original'), ('h', 0x990E), ('ldr', 0, sleep_return),
        ('h', 0x4281), ('b', 0, 'original'), ('h', 0x9804, 0x0031), *_call(check),
        ('h', 0x2800), ('b', 1, 'deny'),
        ('label', 'original'), ('h', 0xBC07, 0x438F), ('b', 0, 'no_torment'),
        ('h', 0x2258, 0x4372), *_jump(GBA_BASE + MASK + 8),
        ('label', 'no_torment'), *_jump(MASK_NO_TORMENT),
        ('label', 'deny'), ('h', 0xBC07), *_jump(MASK_DENY),
        ('label', 'call'), ('h', 0x4718),
    ])


def _program(at, sleep_return):
    base = GBA_BASE + at
    common = predicate()
    menu = menu_code(base)
    return common + menu + mask_code(base, sleep_return), (at + len(common), at + len(common) + len(menu))


def _hook(at):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + at + 1)


def _sleep_return(rom):
    address = call_bans._owner(rom)[call_bans.SLEEP_MASK]
    payload = call_bans.sleep_mask_code()
    if payload.count(AFTER_SLEEP_CALL) != 1:
        raise RomError('Repeat selection cannot identify the Sleep Talk continuation')
    return (address + payload.index(AFTER_SLEEP_CALL)) | 1


def _dependencies(rom):
    if (rom.sha256 != VERIFIED_SHA256 or any(rom.source[site:site + 8] != old for site, old in HOOKS.items())
            or any(rom.read(a, b - a) != rom.source[a:b] for a, b in DEPENDENCIES)):
        raise RomError('Repeat selection requires the active native move menu and availability readers')
    if rom.pointer(0x1D4F2C0) != 0x2DB089 or rom.read(0x2DB089, 4) != b'\x11\xaa\x00\x44':
        raise RomError('Native repeat selection message differs')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or any(rom.source[site:site + 8] != old for site, old in HOOKS.items()):
        raise RomError('Repeat selection requires the original native hook sites')
    for site in HOOKS:
        if not rom._writable(site, site + 8):
            rom.authorize(site, site + 8, 'Active consecutive-use move selection')


def owner(rom):
    if all(rom.read(site, 8) == old for site, old in HOOKS.items()):
        return None
    _dependencies(rom)
    at = rom.pointer(MENU + 4) - len(predicate()) - 1
    payload, addresses = _program(at, _sleep_return(rom))
    if (at < 0 or at % 4 or (at, at + len(payload)) not in rom.allocations
            or rom.read(at, len(payload)) != payload
            or any(rom.read(site, 8) != _hook(target) for site, target in zip(HOOKS, addresses, strict=True))):
        raise RomError('Active repeat selection guards differ from their complete owner')
    return at


def validate(project):
    try:
        owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Consecutive-use selection: ' + str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if (owner(rom) is not None or all(rom.read(site, 4) == old for site, old in native_repeat_limit.HOOKS)
            or native_repeat_limit.validate(project)):
        raise RomError('Active repeat selection requires the existing reviewed repeat rules')
    for ident, name, _ in native_repeat_limit.DESCRIPTIONS:
        if project.adapter.get_record('moves', ident)['name'].strip() != name:
            raise RomError('Active repeat move identity differs')
    sleep_return = _sleep_return(rom)
    size = len(_program(0, sleep_return)[0])
    with rom.transaction('Apply both consecutive-use moves to active player, CPU, and Palace selection'):
        at = _allocate_best(rom, size, 0, len(rom.data))
        payload, addresses = _program(at, sleep_return)
        rom.write(at, payload)
        for site, target in zip(HOOKS, addresses, strict=True):
            rom.write(site, _hook(target))
        if owner(rom) != at:
            raise RomError('Active repeat selection guard did not resolve')
    return {'moves': list(native_repeat_limit.MOVES), 'runtime': at, 'bytes': size, 'extra_ram': 0}
