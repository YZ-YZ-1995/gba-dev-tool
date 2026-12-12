"""Apply Ogerpon's mask bonus through the native base-power calculation."""

from contextlib import nullcontext
import struct

from . import punching_glove
from .adapters import decode_text
from .dragonize import VENEER_SIZE, _allocate_best, veneer
from .item_addition import ITEM_STRIDE, item_layout
from .native_ogerpon_masks import EFFECT, MASKS, PARAM, SPECIES
from .ogerpon_display import NAME as DISPLAY_NAME
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


HOOK = 0x1D5F40C
BEFORE = bytes.fromhex('09f04af9')
MONS, GET_EFFECT, MULTIPLY = 0x02024084, 0x09D686A5, 0x09D5E2B3
MASK_MULTIPLIER = 0x1333  # Native UQ4.12 representation of 1.2.
DEPENDENCIES = (
    (0x1D5F408, HOOK),            # Actual attacker and effective held-item query.
    (0x1D5F414, 0x1D5F418),       # Result enters the original held-effect switch.
    (0x1D686A4, 0x1D68748),       # Native held-item suppressions.
    (0x1D5E2B2, 0x1D5E2C8),       # Native rounded UQ4.12 multiplication.
    (0x1D5F854, 0x1D5F858),       # Existing 1.2 multiplier literal.
)


def entry():
    # The veneer saves r3. The replacement call keeps the original effect in
    # r0 and adjusts the caller's accumulated power modifier in r4.
    return _assemble([
        ('h', 0xBC08, 0x46C0, 0xB501),  # Restore r3, then save attacker and caller LR.
        *_call(GET_EFFECT), ('h', 0x2800 | EFFECT), ('b', 1, 'done'),
        ('h', 0xB40F, 0x9804, 0x2158, 0x4348), ('ldr', 1, MONS), ('h', 0x5A08),
        ('ldr', 1, SPECIES), ('h', 0x4288), ('b', 1, 'restore_effect'),
        ('h', 0x0020), ('ldr', 1, MASK_MULTIPLIER), *_call(MULTIPLY), ('h', 0x0004),
        ('label', 'restore_effect'), ('h', 0xBC0F),
        ('label', 'done'), ('h', 0xB001, 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 4] != BEFORE:
        raise RomError('Ogerpon mask power requires the verified native held-effect call')
    if not rom._writable(HOOK, HOOK + 4):
        rom.authorize(HOOK, HOOK + 4, 'Ogerpon mask power in the native item phase')


def _dependencies(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + 4] != BEFORE:
        raise RomError('Ogerpon mask power requires the verified native held-effect call')
    for start, end in DEPENDENCIES:
        if rom.read(start, end - start) != rom.source[start:end]:
            raise RomError(f'Ogerpon mask power native dependency differs at {start:#x}')
    names = rom.pointer(0x144)
    name = decode_text(rom.read(names + SPECIES * 11, 11)).strip()
    if (name not in ('Ogerpon', '厄诡椪', DISPLAY_NAME)
            or not any(start == names and end >= names + 11 * (SPECIES + 1) for start, end in rom.allocations)):
        raise RomError('Ogerpon mask power species identity differs')
    table, count = item_layout(rom)
    rows = rom.read(table, (800 + count) * ITEM_STRIDE)
    marked = {item for item, effect in enumerate(rows[18::ITEM_STRIDE]) if effect == EFFECT}
    if marked != set(MASKS):
        raise RomError('Ogerpon mask power requires exclusive prepared mask rows')
    for item, (name, _, _) in MASKS.items():
        at = item * ITEM_STRIDE
        if (decode_text(rows[at:at + 14]) != name or struct.unpack_from('<HHBB', rows, at + 14)
                != (item, 0, EFFECT, PARAM)):
            raise RomError(f'Ogerpon mask power item record differs for {item}')
    glove = punching_glove
    glove_item = glove.ITEM * ITEM_STRIDE + 18
    stock_glove = (rom.read(glove.CONTACT_HOOK, 8) == glove.CONTACT_BEFORE
                   and rom.read(glove.POWER_HOOK, 4) == glove.POWER_BEFORE
                   and rows[glove_item:glove_item + 2] == b'\0\0')
    if not stock_glove and not glove.approved_references(rom):
        raise RomError('Ogerpon mask power requires the complete Punching Glove owner')


def _owner(rom):
    _dependencies(rom)
    near = _bl_target(GBA_BASE + HOOK, rom.read(HOOK, 4)) - GBA_BASE
    raw_veneer = rom.read(near, VENEER_SIZE)
    runtime = rom.pointer(near + 8) - 1
    payload = entry()
    if (near % 4 or runtime % 4 or (near, near + VENEER_SIZE) not in rom.allocations
            or raw_veneer != veneer(GBA_BASE + runtime)
            or (runtime, runtime + len(payload)) not in rom.allocations
            or rom.read(runtime, len(payload)) != payload):
        raise RomError('Ogerpon mask power owner or veneer differs')
    return near, runtime


def approved_references(rom):
    if rom.read(HOOK, 4) == BEFORE:
        return {}
    try:
        near, runtime = _owner(rom)
        return {near + 8: GBA_BASE + runtime + 1}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    rom = project.rom
    if rom.read(HOOK, 4) == BEFORE:
        return []
    try:
        _owner(rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]


def install(project):
    """Install after the enclosing mask package has prepared its item rows."""
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 4) != BEFORE:
        raise RomError('Ogerpon mask power requires the original held-effect call')
    _dependencies(rom)
    payload = entry()
    lower = max(0, HOOK + 4 - (1 << 22))
    upper = min(len(rom.data), HOOK + 4 + (1 << 22))
    transaction = (rom.transaction('Add the native Ogerpon mask power bonus')
                   if rom._pending is None else nullcontext())
    with transaction:
        near = _allocate_best(rom, VENEER_SIZE, lower, upper)
        runtime = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(near, veneer(GBA_BASE + runtime))
        rom.write(runtime, payload)
        rom.write(HOOK, _bl(GBA_BASE + HOOK, GBA_BASE + near))
        _owner(rom)
    return {'hook': HOOK, 'near': near, 'runtime': runtime, 'bytes': VENEER_SIZE + len(payload)}
