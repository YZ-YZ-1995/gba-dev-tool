"""Apply Stalwart at the native Substitute hit predicate."""
import hashlib
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook

ABILITY = 340
HOOK = 0x1D6A304
BEFORE = bytes.fromhex('97212878dff756fa')
START, END = 0x1D6A2D4, 0x1D6A33C
NATIVE = '0865174d6aeb00be9c8b3751e405b425f70283efa931cf41f240480f6b768749'
DESCRIPTION = '无视吸引招式的效果和目标的替身。'


def _entry():
    return _assemble([
        # r4 is the target and r5 points to gBattlerAttacker. Retain the
        # original Infiltrator check and its self-target exception.
        ('h', 0x7828, 0x42A0), ('b', 0, 'native'),
        ('ldr', 1, ABILITY), *_call(0x09D497B8),
        ('h', 0x2800), ('b', 1, 'bypass'),
        ('label', 'native'), ('h', 0x2197, 0x7828), *_call(0x09D497B8),
        *_jump(0x09D6A30C),
        ('label', 'bypass'), *_jump(0x09D6A2E8),
        ('label', 'call'), ('h', 0x4718),
    ])


def _native(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(rom.source[START:END]).hexdigest() != NATIVE
            or rom.read(START, HOOK-START) != rom.source[START:HOOK]
            or rom.read(HOOK+8, END-HOOK-8) != rom.source[HOOK+8:END]):
        raise RomError('Stalwart requires the verified native Substitute check')


def _description_slot(rom):
    names = rom.pointer(0x1C0)
    for ability, name in ((ABILITY, '坚毅'), (151, '穿透')):
        if decode_text(rom.read(names+13*ability, 13)) != name:
            raise RomError('Stalwart or Infiltrator ability ID differs')
    return rom.pointer(0x1C4)+4*ABILITY


def authorize(rom):
    _native(rom)
    if not rom._writable(HOOK, HOOK+8):
        rom.authorize(HOOK, HOOK+8, 'UE55 native Substitute ability gate')


def owner(rom):
    """Authenticate the entire installed code, original guard and owned text."""
    _native(rom)
    at = rom.pointer(HOOK+4) - 1
    entry, text = _entry(), encode_text(DESCRIPTION)
    text_at = rom.pointer(_description_slot(rom))
    combined = (at, text_at+len(text)) in rom.allocations
    separate = (at, text_at) in rom.allocations and (text_at, text_at+len(text)) in rom.allocations
    if (not (combined or separate)
            or text_at != at+len(entry)
            or rom.read(HOOK, 8) != hook(at)
            or rom.read(at, len(entry)) != entry
            or not matches_text(rom, text_at, text)):
        raise RomError('Stalwart Substitute code or description differs')
    return at


def validate(project):
    try:
        if project.rom.read(HOOK, 8) != BEFORE:
            owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Champions Stalwart: {error}'}]


def _split_allocation(rom, at, entry, text):
    text_at = at+len(entry)
    rom.release(at, text_at+len(text))
    rom.allocate(len(entry), 4, at=at)
    rom.allocate(len(text), 4, at=text_at)
    rom.write(at, entry)
    rom.write(text_at, text)


def upgrade_description(project):
    """Split the reviewed prototype allocation in-place, preserving ROM bytes."""
    rom = project.rom
    at = owner(rom)
    entry, text = _entry(), encode_text(DESCRIPTION)
    if (at, at+len(entry)+len(text)) not in rom.allocations:
        return False
    with rom.transaction('Make the existing Stalwart description a catalog allocation'):
        _split_allocation(rom, at, entry, text)
        owner(rom)
    return True


def install(project):
    rom = project.rom
    authorize(rom)
    slot = _description_slot(rom)
    native_slot = struct.unpack_from('<I', rom.source, 0x1C4)[0]-GBA_BASE+4*ABILITY
    if (rom.read(HOOK, 8) != BEFORE
            or rom.read(slot, 4) != rom.source[native_slot:native_slot+4]):
        raise RomError('Stalwart needs the untouched ability gate and description')
    entry, text = _entry(), encode_text(DESCRIPTION)
    size = len(entry)+len(text)
    with rom.transaction('Apply Champions Stalwart to the native Substitute check'):
        at = _allocate_best(rom, size, 0, len(rom.data))
        _split_allocation(rom, at, entry, text)
        rom.write(HOOK, hook(at))
        rom.write_pointer(slot, at+len(entry))
        owner(rom)
    return {'ability': ABILITY, 'payload': at, 'bytes': size+8, 'extra_ram': 0}
