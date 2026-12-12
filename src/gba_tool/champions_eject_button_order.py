"""Use effective Speed to order simultaneous Eject Buttons in doubles."""

import struct

from .champions_eject_button_pivots import BUTTON, HOLD_EFFECT
from .dragonize import _allocate_best
from .item_addition import ITEM_STRIDE, item_layout
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


HOOK = 0x1D59888
BEFORE = bytes.fromhex('002206200ff088fb')
COUNT, ATTACKER, TARGET, TURN_ORDER = 0x0202406C, 0x0202420B, 0x0202420C, 0x0202407E
RESULT_FLAGS, SPECIAL_STATUSES = 0x0202427C, 0x0202437C
RESUME, TRY_ITEM, HOLD, SPEED = 0x09D59891, 0x09D68FA1, 0x09D686A5, 0x09D5E3C1
DEPENDENCIES = (
    (0x1D5986A, HOOK),       # Native move-end scan and target selection.
    (HOOK+8, 0x1D598A6),    # Success exits after the first activation.
    (0x1D59BB0, 0x1D59BB8), # Native battler order and count references.
    (0x1D68FA0, 0x1D68FB4), # Dispatcher takes the battler in r1.
    (0x1D68F0E, 0x1D68F2C), # Item's result flags and recorded damage checks.
    (0x1D68F8C, 0x1D68F98), # Associated result, target and damage globals.
    (0x1D686A4, 0x1D686B8), # Effective held item getter.
    (0x1D5E3C0, 0x1D5E3D4), # Effective Speed calculation before turn-order rules.
)


def selector():
    # r0: untried battler bitmask. Among effective Buttons, select the
    # fastest holder. Native turn order breaks equal Speed ties.
    return _assemble([
        ('h', 0xB5F0, 0xB081, 0x0007, 0x2400, 0x2500, 0x2604),
        ('label', 'next'), ('ldr', 2, TURN_ORDER), ('h', 0x5D11),
        ('ldr', 3, ATTACKER), ('h', 0x781B, 0x4299), ('b', 0, 'advance'),
        ('h', 0x2001, 0x4088, 0x4207), ('b', 0, 'advance'),
        # The per-target marker is 0xFFFF after immunity or a miss. It is
        # independent of the result byte left by the final spread target.
        ('ldr', 2, SPECIAL_STATUSES), ('h', 0x2014, 0x4348, 0x1812, 0x6850, 0x2800),
        ('b', 0, 'advance'), ('ldr', 2, 0xFFFF), ('h', 0x4290), ('b', 0, 'advance'),
        ('h', 0x9100, 0x0008, 0x2101), *_call(HOLD),
        ('h', 0x2800 | HOLD_EFFECT), ('b', 1, 'advance'),
        ('h', 0x9800, 0x2100, 0x2201), *_call(SPEED),
        ('h', 0x42A8), ('b', 9, 'advance'), ('h', 0x0005, 0x9E00),
        ('label', 'advance'), ('h', 0x3401, 0x2C04), ('b', 3, 'next'),
        ('h', 0x0030, 0xB001, 0xBDF0), ('label', 'call'), ('h', 0x4718),
    ])


def activate_hit():
    # The candidate's own positive damage is verified. Lend that hit
    # result to the original dispatcher, then restore the shared byte.
    return _assemble([
        ('h', 0xB510), ('ldr', 4, RESULT_FLAGS), ('h', 0x7823, 0xB408, 0x2029, 0x4383, 0x7023),
        ('h', 0x2006, 0x2200), *_call(TRY_ITEM), ('h', 0xBC08, 0x7023, 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def dispatch(selector_at, hit_at):
    # Console test: https://www.smogon.com/forums/posts/11136512/
    # The first candidate that holds a Button opens this scan. Check each
    # candidate through the actual item dispatcher so hit eligibility and
    # the native replacement checks apply even to the fastest holder.
    return _assemble([
        ('h', 0xB5F0, 0x000C), ('ldr', 5, TARGET), ('ldr', 0, COUNT),
        ('h', 0x7800, 0x2804), ('b', 1, 'native'),
        ('h', 0x0020, 0x2101), *_call(HOLD),
        ('h', 0x2800 | HOLD_EFFECT), ('b', 1, 'native'), ('h', 0x260F),
        ('label', 'loop'), ('h', 0x0030), *_call(selector_at),
        ('h', 0x2804), ('b', 2, 'no_holder'),
        ('h', 0x0007, 0x2101, 0x4081, 0x438E, 0x702F, 0x0039),
        *_call(hit_at), ('h', 0x2800),
        ('b', 0, 'loop'), ('b', 14, 'done'),
        ('label', 'no_holder'), ('h', 0x702C, 0x2000), ('b', 14, 'done'),
        ('label', 'native'), ('h', 0x702C, 0x0021, 0x2006, 0x2200), *_call(TRY_ITEM),
        ('label', 'done'), ('h', 0xBCF0, 0xBC08, 0x469E), ('ldr', 3, RESUME), ('h', 0x4718),
        ('label', 'call'), ('h', 0x4718),
    ])


def _hook(at):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE+at+1)


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+8] != BEFORE:
        raise RomError('Champions Eject Button order requires the verified move-end dispatcher')
    for start, end in DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Champions Eject Button order native dependency differs at {start:#x}')
    items, _ = item_layout(rom)
    if rom.read(items+ITEM_STRIDE*BUTTON+18, 1) != bytes((HOLD_EFFECT,)):
        raise RomError('Champions Eject Button native item effect differs')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+8] != BEFORE:
        raise RomError('Champions Eject Button order source fingerprint differs')
    if not rom._writable(HOOK, HOOK+8):
        rom.authorize(HOOK, HOOK+8, 'Use effective Speed for multiple Eject Buttons')


def _owner(rom):
    _dependencies(rom)
    main_at = rom.pointer(HOOK+4)-1
    size = len(dispatch(0, 0))
    scan_at, hit_at = (rom.pointer(main_at+size+delta) for delta in (0, 4))
    directory = struct.pack('<2I', GBA_BASE+scan_at, GBA_BASE+hit_at)
    payloads = ((main_at, dispatch(GBA_BASE+scan_at, GBA_BASE+hit_at)+directory),
                (scan_at, selector()), (hit_at, activate_hit()))
    if rom.read(HOOK, 8) != _hook(main_at) or len({main_at, scan_at, hit_at}) != len(payloads):
        raise RomError('Champions Eject Button order hook or runtime pointers differ')
    for at, data in payloads:
        if at%4 or (at, at+len(data)) not in rom.allocations or rom.read(at, len(data)) != data:
            raise RomError('Champions Eject Button order owned runtime differs')
    return main_at, scan_at, hit_at


def approved_references(rom):
    try:
        if rom.read(HOOK, 8) == BEFORE:
            return {}
        return {HOOK+4: GBA_BASE+_owner(rom)[0]+1}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if project.rom.read(HOOK, 8) != BEFORE:
            _owner(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    if rom.read(HOOK, 8) != BEFORE:
        raise RomError('Champions Eject Button order hook has already changed')
    scan, hit, main_size = selector(), activate_hit(), len(dispatch(0, 0))+8
    with rom.transaction('Use effective Speed to order Eject Buttons'):
        scan_at = _allocate_best(rom, len(scan), 0, len(rom.data))
        main_at = _allocate_best(rom, main_size, 0, len(rom.data))
        hit_at = _allocate_best(rom, len(hit), 0, len(rom.data))
        rom.write(main_at, dispatch(GBA_BASE+scan_at, GBA_BASE+hit_at)
                  + struct.pack('<2I', GBA_BASE+scan_at, GBA_BASE+hit_at))
        rom.write(scan_at, scan)
        rom.write(hit_at, hit)
        rom.write(HOOK, _hook(main_at))
        _owner(rom)
    return {'item': BUTTON, 'runtime': [main_at, scan_at, hit_at], 'runtime_bytes': main_size+len(scan)+len(hit)}
