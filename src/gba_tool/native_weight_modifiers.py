"""Apply Autotomize before the original ability and held-item weight modifiers."""

import hashlib
import struct

from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call


ENTRY, EXIT, END = 0x1D5E334, 0x1D5E362, 0x1D5E38C
ENTRY_BEFORE = bytes.fromhex('00280bd0124b6a00')
EXIT_BEFORE = bytes.fromhex('3022fa205543')
EXIT_AFTER = bytes.fromhex('20000bd109e0')
SOURCE_SHA256 = '5970bc9b27c621dbd7408624a6e45c3284a31a9b2ab0d6be61b33e50a40567d1'
TERASTAL_WEIGHT = 160
STELLAR_WEIGHT = 770


def _code():
    # Native r4 holds base or projected form weight. Keep r0, the
    # effective-ability check result, until it rejoins the original branch.
    return _assemble([
        ('ldr', 3, 0x02024218), ('h', 0x681B, 0x2230, 0x436A, 0x189B, 0x7ADB),
        ('h', 0x22FA, 0x0092, 0x4353, 0x1AE4), ('b', 12, 'ability'),
        ('h', 0x2401), ('label', 'ability'), ('h', 0x2800), ('b', 0, 'item'),
        ('ldr', 3, 0x0203F000), ('h', 0x006A), ('ldr', 1, 0x09D5E33D), ('h', 0x4708),
        ('label', 'item'), ('ldr', 1, 0x09D5E351), ('h', 0x4708),
    ])


def _hook(offset):
    return struct.pack('<HHI', 0x4B00, 0x4718, GBA_BASE + offset + 1)


def _tera_weight(original, marker, stellar=False):
    from . import native_tera_shift as shift

    # Select the form base weight first, then run the exact old modifier body.
    stellar_path = []
    if stellar:
        from .native_terastal_species import TERAFORM_ZERO

        stellar_path = [
            ('ldr', 1, TERAFORM_ZERO), ('h', 0x428A), ('b', 1, 'check_terastal'),
            ('ldr', 4, STELLAR_WEIGHT), ('b', 14, 'native'), ('label', 'check_terastal'),
        ]
    return _assemble([
        ('h', 0xB501, 0x2D03), ('b', 8, 'native'), ('h', 0x2258, 0x436A),
        ('ldr', 3, shift.MONS), ('h', 0x189B, 0x881A), ('ldr', 1, shift.SPECIES),
        ('h', 0x428A), ('b', 1, 'native'), ('h', 0x6D1A), ('ldr', 1, shift.forms.TRANSFORMED),
        ('h', 0x420A), ('b', 1, 'native'), ('h', 0x006A), ('ldr', 3, shift.ABILITIES),
        ('h', 0x5A9A), ('ldr', 1, shift.SHIFT), ('h', 0x428A), ('b', 0, 'native'),
        *stellar_path,
        ('h', 0x0028, 0x2102), *_call(marker), ('h', 0x2800), ('b', 0, 'native'),
        ('h', 0x2400 | TERASTAL_WEIGHT), ('label', 'native'), ('h', 0xBC01, 0xBC08, 0x469E),
        ('ldr', 3, original | 1), ('h', 0x4718), ('label', 'call'), ('h', 0x4718),
    ]) + struct.pack('<II', original, marker)


def _weight_marker(rom, at):
    from .native_mega_z_weights import modifier_fallback
    from .native_next103_mega_routes import previous_weight

    at = modifier_fallback(rom, previous_weight(rom, at))
    base = _code()
    if (at, at + len(base)) in rom.allocations and rom.read(at, len(base)) == base:
        return 0
    end = dict(rom.allocations).get(at, at)
    stellar = end - at == len(_tera_weight(0, 0, True))
    size = len(_tera_weight(0, 0, stellar))
    if at < 0 or at & 3 or (at, at + size) not in rom.allocations:
        raise RomError('Weight modifiers require an owned Terastal lookup wrapper')
    original, marker = struct.unpack('<II', rom.read(at + size - 8, 8))
    old = original - GBA_BASE
    if (rom.read(at, size) != _tera_weight(original, marker, stellar) or (old, old + len(base)) not in rom.allocations
            or rom.read(old, len(base)) != base):
        raise RomError('Weight modifiers require the complete native and Terastal weight runtime')
    from .native_tera_shift import verify_form_state
    verify_form_state(rom, marker)
    return marker


def _source(rom):
    if (rom.sha256 != VERIFIED_SHA256
            or hashlib.sha256(rom.source[ENTRY:END]).hexdigest() != SOURCE_SHA256):
        raise RomError('Weight modifiers require the original native modifier routine')


def authorize(rom):
    _source(rom)
    for start, before in ((ENTRY, ENTRY_BEFORE), (EXIT, EXIT_BEFORE)):
        if not rom._writable(start, start + len(before)):
            rom.authorize(start, start + len(before), 'Correct the native battle weight modifier order')


def native_dependencies(rom):
    opening = rom.read(ENTRY, len(ENTRY_BEFORE))
    closing = rom.read(EXIT, len(EXIT_AFTER))
    if opening == ENTRY_BEFORE and closing == EXIT_BEFORE:
        return {}
    _source(rom)
    at = rom.pointer(ENTRY + 4) - 1
    original = rom.source
    if (opening != _hook(at) or closing != EXIT_AFTER
            or rom.read(ENTRY + 8, EXIT - ENTRY - 8) != original[ENTRY + 8:EXIT]
            or rom.read(EXIT + 6, END - EXIT - 6) != original[EXIT + 6:END]):
        raise RomError('Weight modifiers require both exact hooks and the complete runtime')
    _weight_marker(rom, at)
    return {ENTRY: ENTRY_BEFORE, EXIT: EXIT_BEFORE}


def _verify_tera_marker(rom, marker):
    from . import native_syrup_bomb as syrup, native_tera_shift as shift
    if shift.owner(rom).get('form_state') != marker or syrup.tera_clear_marker(rom) != marker:
        raise RomError('Terastal weight requires its tracked entry and native lifecycle clear')


def validate(project):
    try:
        rom = project.rom
        if native_dependencies(rom):
            marker = _weight_marker(rom, rom.pointer(ENTRY + 4) - 1)
            if marker:
                _verify_tera_marker(rom, marker)
            from .native_mega_z_weights import verify
            verify(rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if native_dependencies(rom) or rom.read(ENTRY, END - ENTRY) != rom.source[ENTRY:END]:
        raise RomError('Weight modifiers require the unmodified native tail')
    code = _code()
    with rom.transaction('Apply Autotomize before abilities and items with a 0.1 kg minimum'):
        at = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(at, code)
        rom.write(ENTRY, _hook(at))
        rom.write(EXIT, EXIT_AFTER)
        native_dependencies(rom)
    return {'entry': ENTRY, 'exit': EXIT, 'code': at, 'runtime_bytes': len(code), 'extra_ram': 0}


def install_terapagos(project):
    from . import native_gen9_battle_weights as weights, native_syrup_bomb as syrup, native_tera_shift as shift

    rom = project.rom
    authorize(rom)
    if not native_dependencies(rom) or rom.read(weights.TABLE + 2 * shift.SPECIES, 2) != b'\x41\0':
        raise RomError('Terastal weight requires the original 6.5 kg species weight and installed modifiers')
    original = rom.pointer(ENTRY + 4) - 1
    if _weight_marker(rom, original):
        raise RomError('Terastal weight is already installed')
    with rom.transaction('Use Terastal Terapagos weight in the native battle calculation'):
        state = shift.track_forms(rom)
        clear = syrup.track_tera_lifecycle(rom, state['marker'])
        code = _tera_weight(GBA_BASE + original, state['marker'])
        at = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(at, code)
        rom.write(ENTRY, _hook(at))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'species': shift.SPECIES, 'ordinary_weight': 65, 'terastal_weight': TERASTAL_WEIGHT,
            'code': at, 'state': state, 'lifecycle': clear,
            'runtime_bytes': len(code) + state['bytes'] + clear['bytes'], 'extra_ram': 0}
