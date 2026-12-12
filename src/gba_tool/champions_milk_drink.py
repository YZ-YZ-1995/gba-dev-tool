"""Use the native ally chooser and half-HP recovery for Champions Milk Drink."""

import hashlib
from pathlib import Path
import struct

from .adapters import encode_text
from .dragonize import _allocate_best
from .good_as_gold import ABILITY as GOOD_AS_GOLD
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


MOVE, ACUPRESSURE = 208, 367
OPCODE, NATIVE_HALF_HEAL = 0x1D7730C, 0x080500E9
STOCK_ROW = bytes.fromhex('190000000a00100008000200')
ALLY_ROW = bytes.fromhex('1a0000000a00120008000200')
SELECTOR = 0x12
STOCK_TEXT = '恢复一半的HP。'
DESCRIPTION = '恢复自己或同伴一半的最大HP。'
MAGIC = b'MILKALLY'
CURRENT, ATTACKER, POSITIONS = 0x020241EA, 0x0202420B, 0x02024076
BATTLE, MONS, SCRIPT, RESULT = 0x02024218, 0x02024084, 0x02024214, 0x0202427C
HALF_FAILURE, IMMUNITY, HEAL_BLOCK = 0x09D05C5E, 0x082DB61F, 0x09D076F3
CHECK_ABILITY = 0x09D497B9
SOURCE = Path(__file__).resolve().parents[2] / 'references/scarlet-violet/src_data_moves_info.h'
SOURCE_SHA256 = '31c841954be8ca3f24b48c49dc447cd90678c9530045f7c43772dcaea95ade1f'
DEPENDENCIES = (
    (0x500E8, 0x50164),     # Native half recovery, target selector and failure.
    (0x1D045AC, 0x1D045B4), # Existing self and Heal Pulse effect pointers.
    (0x1D05C33, 0x1D05C6B), # The original paired recovery scripts and failure.
    (0x1D56F96, 0x1D56FC2), # Caster's native Heal Block gate and timer packing.
    (0x1D076F3, 0x1D07706), # Native Heal Block failure and PP handling.
    (0x2DB61F, 0x2DB62F),   # Native status immunity message and PP handling.
)


def dispatch(guard):
    # The half-heal command has no incoming arguments. Pass the selected ally
    # and the caster to the guard when Milk Drink uses the existing ally mode.
    return _assemble([
        ('ldr', 3, CURRENT), ('h', 0x881B, 0x2B00 | MOVE), ('b', 1, 'native'),
        ('ldr', 3, ATTACKER), ('h', 0x7858, 0x7819, 0x4288), ('b', 0, 'native'),
        ('ldr', 3, guard), ('h', 0x4718),
        ('label', 'native'), ('ldr', 3, NATIVE_HALF_HEAL), ('h', 0x4718),
    ])


def guard_code():
    # Refuse stale enemy or fainted targets. Read the same target Heal Block
    # bits as the stock caster check, and use the native effective ability
    # predicate so the effect respects suppression and ability bypass.
    return _assemble([
        ('h', 0xB510, 0x0004), ('ldr', 3, POSITIONS),
        ('h', 0x5C5A, 0x5D18, 0x4050, 0x07C0), ('b', 4, 'failure'),
        ('h', 0x2258, 0x4362), ('ldr', 3, MONS),
        ('h', 0x189A, 0x8D12, 0x2A00), ('b', 0, 'failure'),
        ('h', 0x0020), ('ldr', 1, GOOD_AS_GOLD), *_call(CHECK_ABILITY),
        ('h', 0x2800), ('b', 1, 'gold'),
        ('ldr', 3, BATTLE), ('h', 0x681B, 0x2230, 0x4362, 0x189B, 0x785B, 0x069B, 0x0F5B),
        ('b', 1, 'heal_block'),
        ('h', 0xBC10, 0xBC08, 0x469E), ('ldr', 3, NATIVE_HALF_HEAL), ('h', 0x4718),
        ('label', 'failure'), ('ldr', 0, HALF_FAILURE), ('b', 14, 'script'),
        ('label', 'heal_block'), ('ldr', 0, HEAL_BLOCK), ('b', 14, 'script'),
        ('label', 'gold'), ('ldr', 3, RESULT), ('h', 0x7818, 0x2208, 0x4310, 0x7018),
        ('ldr', 0, IMMUNITY), ('label', 'script'), ('ldr', 3, SCRIPT), ('h', 0x6018, 0xBD10),
        ('label', 'call'), ('h', 0x4718),
    ])


def _dispatch_program(guard):
    return dispatch(GBA_BASE+guard+1) + MAGIC + struct.pack('<I', guard)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or rom.source[OPCODE:OPCODE+4] != struct.pack('<I', NATIVE_HALF_HEAL)
            or hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256):
        raise RomError('Champions Milk Drink requires the verified native scripts and target rules')
    if not rom._writable(OPCODE, OPCODE+4):
        rom.authorize(OPCODE, OPCODE+4, 'Champions Milk Drink ally recovery gate')


def _locations(project):
    rom, adapter = project.rom, project.adapter
    for start, end in DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Milk Drink native recovery dependency differs at {start:#x}')
    stats = adapter.move_offset('stats')
    if rom.read(stats+ACUPRESSURE*12+6, 1) != bytes((SELECTOR,)):
        raise RomError('Milk Drink native self-or-ally chooser identity differs')
    return stats+MOVE*12, adapter.move_offset('descriptions')+(MOVE-1)*4


def _owner(project):
    rom = project.rom
    row, description = _locations(project)
    gate = rom.pointer(OPCODE)-1
    marker = gate + len(dispatch(0))
    if gate % 4 or rom.read(marker, len(MAGIC)) != MAGIC:
        raise RomError('Milk Drink ally recovery dispatcher differs')
    guard = struct.unpack('<I', rom.read(marker+len(MAGIC), 4))[0]
    for start, payload in ((gate, _dispatch_program(guard)), (guard, guard_code()),
                           (rom.pointer(description), encode_text(DESCRIPTION))):
        if (start, start+len(payload)) not in rom.allocations or rom.read(start, len(payload)) != payload:
            raise RomError('Milk Drink ally recovery runtime or description differs')
    if rom.read(row, len(ALLY_ROW)) != ALLY_ROW:
        raise RomError('Milk Drink native move record differs')
    return gate, description


def approved_references(project):
    try:
        gate, description = _owner(project)
        return {OPCODE: GBA_BASE+gate+1, description: GBA_BASE+project.rom.pointer(description)}
    except (RomError, ValueError, struct.error):
        return {}


def validate(project):
    try:
        if project.rom.read(OPCODE, 4) != struct.pack('<I', NATIVE_HALF_HEAL):
            _owner(project)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    row, description = _locations(project)
    original = encode_text(STOCK_TEXT)
    if (rom.read(OPCODE, 4) != struct.pack('<I', NATIVE_HALF_HEAL)
            or rom.read(row, len(STOCK_ROW)) != STOCK_ROW
            or rom.read(rom.pointer(description), len(original)) != original):
        raise RomError('Milk Drink original effect, target, PP or description differs')
    check, localized = guard_code(), encode_text(DESCRIPTION)
    with rom.transaction('Use native self-or-ally recovery for Champions Milk Drink'):
        guard = _allocate_best(rom, len(check), 0, len(rom.data))
        gate_code = _dispatch_program(guard)
        gate = _allocate_best(rom, len(gate_code), 0, len(rom.data))
        text = _allocate_best(rom, len(localized), 0, len(rom.data))
        rom.write(guard, check)
        rom.write(gate, gate_code)
        rom.write(text, localized)
        rom.write(OPCODE, struct.pack('<I', GBA_BASE+gate+1))
        rom.write(row, ALLY_ROW)
        rom.write_pointer(description, text)
        _owner(project)
    return {'move': MOVE, 'target': SELECTOR, 'pp': ALLY_ROW[4],
            'runtime_bytes': len(check)+len(gate_code), 'description_bytes': len(localized)}
