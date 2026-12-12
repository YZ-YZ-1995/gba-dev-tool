"""Carry the original Fire boost through the native Mega battle state."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump, hook

ABILITY, LEGACY = 18, 274
HOOK = 0x1D5FB1C
BEFORE = bytes.fromhex('e6f71af8002822d0')
DESCRIPTION = '免疫火属性招式并提升火力。{换行}已获火力在超级进化后保留。'
NATIVE = (
    (0x1D45ABC, 0x1D45AE8),  # Native effective ability predicate.
    (0x1D467DC, 0x1D46810),  # Native Fire absorption sets the boost bit.
    (0x1D5BA2C, 0x1D5BA78),  # Native Mega confirmation records the original party slot.
    (0x1D5E2B2, 0x1D5E2C8),  # Native fixed-point modifier multiplication.
    (0x1D5F95C, 0x1D5F964), (0x1D5F996, 0x1D5F99E), (0x1D5FA26, 0x1D5FA3C),
    (0x1D5FB18, HOOK), (HOOK+len(BEFORE), 0x1D5FB60),
)


def _entry(mega):
    return _assemble([
        # Native attacker r4, attacking-stat modifier r6 and type at the
        # caller's sp+0x10 are already available.
        ('h', 0xB40F, 0x9808, 0x280A), ('b', 1, 'weather'),
        ('ldr', 3, 0x020244A8), ('h', 0x681B, 0x2B00), ('b', 0, 'weather'),
        ('h', 0x685B, 0x2B00), ('b', 0, 'weather'),
        ('h', 0x00A2, 0x5C98, 0x07C0), ('b', 5, 'weather'),
        *_call(mega), ('h', 0x2800), ('b', 0, 'weather'),
        ('h', 0x0030, 0x21C0, 0x0149), *_call(0x09D5E2B2), ('h', 0x0006),
        ('label', 'weather'), *_call(0x09D45B54), ('h', 0xB001, 0xBC0E, 0x2800),
        ('b', 0, 'skip_weather'), *_jump(0x09D5FB24),
        ('label', 'skip_weather'), *_jump(0x09D5FB6A),
        ('label', 'call'), ('h', 0x4718),
    ])


def _mega():
    return _assemble([
        # Read the same original party mask used by the native Mega commit.
        ('h', 0xB500, 0x0020), *_call(0x080A6A30), ('ldr', 3, 0x0203F014),
        ('h', 0x681B, 0x2B00), ('b', 0, 'no'),
        ('h', 0x2801), ('b', 0, 'enemy'),
        ('h', 0x785A, 0x0892), ('b', 14, 'index'),
        ('label', 'enemy'), ('h', 0x789A),
        ('label', 'index'), ('h', 0x0060), ('ldr', 1, 0x0202406E),
        ('h', 0x5A08, 0x2806), ('b', 2, 'no'),
        ('h', 0x2101, 0x4081, 0x420A), ('b', 0, 'no'),
        # Both native ability IDs already consume the same bit. Keep the
        # original suppression rules and only supply the lost Mega modifier.
        ('h', 0x0060), ('ldr', 1, 0x0203F000), ('h', 0x5A08, 0x2800 | ABILITY),
        ('b', 0, 'no'), ('ldr', 1, LEGACY), ('h', 0x4288), ('b', 0, 'no'),
        ('h', 0x0020, 0x2100), *_call(0x09D45ABC), ('h', 0xBD00),
        ('label', 'no'), ('h', 0x2000, 0xBD00),
        ('label', 'call'), ('h', 0x4718),
    ])


def _native(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+len(BEFORE)] != BEFORE
            or any(rom.read(start, end-start) != rom.source[start:end] for start, end in NATIVE)):
        raise RomError('Flash Fire requires the verified native boost and Mega paths')


def _description_slot(rom):
    names = rom.pointer(0x1C0)
    for ident, name in ((ABILITY, '引火'), (LEGACY, '燃烧之魂')):
        if decode_text(rom.read(names+13*ident, 13)) != name:
            raise RomError('Flash Fire or its native variant ability ID differs')
    return rom.pointer(0x1C4)+4*ABILITY


def authorize(rom):
    _native(rom)
    if not rom._writable(HOOK, HOOK+len(BEFORE)):
        rom.authorize(HOOK, HOOK+len(BEFORE), 'UE55 native attacking-stat weather call')


def owner(rom):
    """Authenticate the exact native dependencies, modifier and text."""
    _native(rom)
    at = rom.pointer(HOOK+4)-1
    span = len(_entry(0))
    mega_at = rom.pointer(at+span)
    mega, text = _mega(), encode_text(DESCRIPTION)
    text_at = rom.pointer(_description_slot(rom))
    if ((at, at+span+4) not in rom.allocations or rom.read(at, span) != _entry(GBA_BASE+mega_at)
            or rom.read(HOOK, len(BEFORE)) != hook(at)
            or (mega_at, mega_at+len(mega)) not in rom.allocations or rom.read(mega_at, len(mega)) != mega
            or (text_at, text_at+len(text)) not in rom.allocations or not matches_text(rom, text_at, text)):
        raise RomError('Flash Fire boost code or description differs')
    return at, mega_at, text_at


def validate(project):
    try:
        if project.rom.read(HOOK, len(BEFORE)) != BEFORE:
            owner(project.rom)
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Champions Flash Fire: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    slot = _description_slot(rom)
    native_slot = struct.unpack_from('<I', rom.source, 0x1C4)[0]-GBA_BASE+4*ABILITY
    if rom.read(HOOK, len(BEFORE)) != BEFORE or rom.read(slot, 4) != rom.source[native_slot:native_slot+4]:
        raise RomError('Flash Fire needs the untouched weather call and description')
    span = len(_entry(0))
    mega, text = _mega(), encode_text(DESCRIPTION)
    with rom.transaction('Preserve the native Flash Fire boost through Mega Evolution'):
        at = _allocate_best(rom, span+4, 0, len(rom.data))
        mega_at = _allocate_best(rom, len(mega), 0, len(rom.data))
        text_at = _allocate_best(rom, len(text), 0, len(rom.data))
        rom.write(at, _entry(GBA_BASE+mega_at))
        rom.write_pointer(at+span, mega_at)
        rom.write(mega_at, mega)
        rom.write(text_at, text)
        rom.write(HOOK, hook(at))
        rom.write_pointer(slot, text_at)
        owner(rom)
    return {'ability': ABILITY, 'payload': at, 'bytes': span+4+len(mega)+len(text)+len(BEFORE), 'extra_ram': 0}
