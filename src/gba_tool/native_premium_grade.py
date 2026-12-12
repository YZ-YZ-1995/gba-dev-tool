"""Run Mega Tatsugiri's entry ability through the native self-stat script."""

import struct

from . import native_mega_profile_abilities as profiles
from .ability_addition import RECORD_HOOK
from .adapters import encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble


ABILITY = profiles.TATSUGIRI_ABILITY
NAME = '特上'
DESCRIPTION = '出场时，\n特攻提高一级。'
ENTRY = 0x1D47B12
BEFORE = bytes.fromhex('0cd8eb2b01d100f098fc')
PLACEHOLDER = bytes.fromhex('14451100')


def _entry():
    return _assemble([
        # Preserve the flags left by the preceding native comparison.
        ('b', 8, 'high'), ('h', 0x2BEB), ('b', 0, 'native_235'),
        ('ldr', 2, 0x09D47B1D), ('h', 0x4710),
        ('label', 'native_235'), ('ldr', 2, 0x09D4844D), ('h', 0x4710),
        ('label', 'high'), ('h', 0xB401), ('ldr', 0, ABILITY),
        ('h', 0x4283, 0xBC01), ('b', 0, 'boost'),
        ('ldr', 2, 0x09D47B2F), ('h', 0x4710),
        # Enter the same self-stat script as Intrepid Sword with Sp. Atk +1.
        ('label', 'boost'), ('h', 0x2214), ('ldr', 3, 0x02024474),
        ('ldr', 0, 0x09D48467), ('h', 0x4700),
    ])


def _record(prior):
    return _assemble([
        ('ldr', 3, ABILITY), ('h', 0x4299), ('b', 1, 'prior'),
        ('h', 0x9B07, 0x2B09), ('b', 0, 'prior'),
        ('ldr', 3, 0x09D4849F), ('h', 0x4718),
        ('label', 'prior'), ('ldr', 3, prior), ('h', 0x4718),
    ])


def _entry_hook(target):
    return bytes.fromhex('014a1047c046') + struct.pack('<I', GBA_BASE + target + 1)


def _record_hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1)


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[ENTRY:ENTRY+len(BEFORE)] != BEFORE:
        raise RomError('Premium Grade requires the verified switch-in dispatcher')
    if not rom._writable(ENTRY, ENTRY+len(BEFORE)):
        rom.authorize(ENTRY, ENTRY+len(BEFORE), 'Premium Grade native entry dispatch')


def _cells(project):
    layout = project.ability_addition.layout
    return layout['names'] + 13*ABILITY, layout['descriptions'] + 4*ABILITY


def matches_record_hook(rom, prior):
    raw = rom.read(ENTRY, len(BEFORE))
    if raw == BEFORE:
        return False
    start = struct.unpack_from('<I', raw, 6)[0] - GBA_BASE - 1
    entry = _entry()
    record = start + len(entry)
    payload = entry + _record(GBA_BASE + prior + 1)
    return (start >= 0 and start % 4 == 0 and raw == _entry_hook(start)
            and rom.read(RECORD_HOOK, 8) == _record_hook(record)
            and (start, start+len(payload)) in rom.allocations
            and rom.read(start, len(payload)) == payload)


def validate(project):
    rom = project.rom
    try:
        if rom.read(ENTRY, len(BEFORE)) == BEFORE:
            if profiles.updated(rom):
                raise RomError('Updated Mega profiles require the Premium Grade runtime')
            return []
        name, desc = _cells(project)
        text = rom.pointer(desc)
        payload = encode_text(DESCRIPTION)
        if (project.ability_addition.record_width != 'added_ids_u16'
                or project.ability_addition.validate()
                or rom.read(name, 13) != encode_text(NAME, 13)
                or (text, text+len(payload)) not in rom.allocations
                or rom.read(text, len(payload)) != payload
                or not profiles.updated(rom)):
            raise RomError('Premium Grade entry, ability text or Mega profile differs')
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': 'Premium Grade: ' + str(error)}]
    return []


def install(project):
    rom = project.rom
    name, desc = _cells(project)
    source_name = PLACEHOLDER*3 + b'\xff'
    if (rom.read(ENTRY, len(BEFORE)) != BEFORE or rom.read(name, 13) != source_name
            or rom.read(desc, 4) != PLACEHOLDER
            or project.ability_addition.record_width != 'added_ids_u16'
            or project.ability_addition.validate()):
        raise RomError('Premium Grade requires its unused stock slot and native ability runtime')
    ordinary = rom.pointer(0x1D73A50)
    if (ABILITY,) in struct.iter_unpack('<H', rom.read(ordinary, project.adapter.species_count*6)):
        raise RomError('Premium Grade slot is used by an ordinary species')
    prior = rom.pointer(RECORD_HOOK+4)
    entry = _entry()
    payload = entry + _record(GBA_BASE + prior)
    description = encode_text(DESCRIPTION)
    with rom.transaction('Apply Champions M-D Mega abilities for Heatran and Tatsugiri'):
        authorize(rom)
        runtime = _allocate_best(rom, len(payload), 0, len(rom.data))
        text = _allocate_best(rom, len(description), 0, len(rom.data))
        rom.write(runtime, payload)
        rom.write(text, description)
        rom.write(name, encode_text(NAME, 13))
        rom.write_pointer(desc, text)
        rom.write(ENTRY, _entry_hook(runtime))
        rom.write(RECORD_HOOK, _record_hook(runtime+len(entry)))
        result = profiles.install(project)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {**result, 'ability': ABILITY, 'name': NAME, 'entry': ENTRY,
            'allocated_bytes': len(payload)+len(description)}
