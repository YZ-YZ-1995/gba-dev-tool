"""Add Pecharunt's confusion through the native successful-poison path."""
import hashlib
import struct

from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _call, _jump

ABILITY, SPECIES = 380, 1319
HOOK = 0x1D5A2B8
BEFORE = bytes.fromhex('20003a003100fef7a3f8')
DESCRIPTION = '桃歹郎使其他宝可梦中毒时，也会使其混乱。'
DEPENDENCIES = (
    (0x1D5A294, 0x1D5A354, '9bb0f2696791951839b97672b5001598be8172f1f6e0958d7ecccb25b5c56999'),
    (0x1D58408, 0x1D5848C, 'c3eccd70e22a3f089de8d66f09e9db6f75f1fa2aa3d1a8ad34a47032d10cd709'),
    (0x1D45ABC, 0x1D45B54, 'e1f2a8b0a33bb2acd80b7709f75219742d37947bfce44497246bda8ce6d54cdd'),
    (0x1D73A54, 0x1D73A60, 'a5f2c623030fb0839f91aaf12dc6d9cbc61624e3bfbd9d77106e7968d2568f95'),
    (0x1D4B920, 0x1D4BA14, 'ef9b88e0891f31f9597ce0ce3d62872a7a3ecf60f83006348e327bc471834e8a'),
)


def entry():
    return _assemble([
        ('h', 0xB4F0, 0x0020, 0x003A, 0x0031), *_call(0x09D58408),
        ('ldr', 0, 0x0202420B), ('h', 0x7805, 0x42AC), ('b', 0, 'done'),
        ('h', 0x2358, 0x436B), ('ldr', 0, 0x02024084), ('h', 0x5A18),
        ('ldr', 1, SPECIES), ('h', 0x4288), ('b', 1, 'done'),
        ('h', 0x0028, 0x2100), *_call(0x09D45ABC),
        ('h', 0x2800), ('b', 0, 'done'),
        ('h', 0x0068), ('ldr', 1, 0x0203F000), ('h', 0x5A40),
        ('ldr', 1, ABILITY), ('h', 0x4288), ('b', 1, 'done'),
        ('h', 0x0020, 0x0029), *_call(0x09D5A2D0),
        ('h', 0x2800), ('b', 1, 'done'),
        *_call(0x09D38082),
        # Match native confusion's 2..5 turns and preserve every other volatile bit.
        ('h', 0x2158, 0x4361), ('ldr', 3, 0x02024084),
        ('h', 0x185B, 0x3350, 0x2103, 0x4008, 0x1C82, 0x7818, 0x2107, 0x4388, 0x4310, 0x7018),
        ('h', 0x0028), ('ldr', 1, ABILITY), *_call(0x09D73A54),
        # shortcut: keep the poison presentation; add a dedicated confusion popup only when needed.
        ('label', 'done'), ('h', 0xBCF0), *_jump(0x09D5A2C2),
        ('label', 'call'), ('h', 0x4718),
    ])


def hook(target):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE + target + 1) + bytes.fromhex('c046')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE:
        raise RomError('Poison Puppeteer requires the verified successful-poison dispatcher')
    if not rom._writable(HOOK, HOOK + len(BEFORE)):
        rom.authorize(HOOK, HOOK + len(BEFORE), 'UE55 Poison Puppeteer successful poison')


def _identities(project):
    addition, adapter = project.ability_addition, project.adapter
    names = addition.layout['names']
    if (addition.record_width != 'added_ids_u16'
            or decode_text(project.rom.read(names + ABILITY * 13, 13)) != '毒傀儡'
            or adapter.species_count <= SPECIES):
        raise RomError('Poison Puppeteer requires its full-width ability and Pecharunt')
    species = adapter.get_record('species', SPECIES)
    if species['name'].strip() != '桃歹郎' or species['abilities'] != [ABILITY] * 3:
        raise RomError('Poison Puppeteer restricted species identity differs')


def _dependencies(rom):
    from . import champions_freeze
    for start, end, digest in DEPENDENCIES:
        current = bytearray(rom.read(start, end - start))
        if start <= HOOK and HOOK + len(BEFORE) <= end:
            current[HOOK - start:HOOK - start + len(BEFORE)] = BEFORE
        status = champions_freeze.SET_STATUS
        before = champions_freeze.STATUS_BEFORE
        if start <= status and status + len(before) <= end:
            offset = status - start
            if current[offset:offset + len(before)] != before:
                champions_freeze._owner(rom)
                current[offset:offset + len(before)] = before
        if (hashlib.sha256(rom.source[start:end]).hexdigest() != digest
                or hashlib.sha256(current).hexdigest() != digest):
            raise RomError('Poison Puppeteer native poison/confusion dependency differs')


def validate(project):
    from .ability_summary_text import matches_text
    try:
        rom = project.rom
        raw = rom.read(HOOK, len(BEFORE))
        if raw == BEFORE:
            return []
        at = struct.unpack_from('<I', raw, 4)[0] - GBA_BASE - 1
        payload = entry()
        if (raw != hook(at) or (at, at + len(payload)) not in rom.allocations
                or rom.read(at, len(payload)) != payload):
            raise RomError('Poison Puppeteer complete owned runtime differs')
        _identities(project)
        _dependencies(rom)
        text = rom.pointer(project.ability_addition.layout['descriptions'] + ABILITY * 4)
        expected = encode_text(DESCRIPTION)
        if (text, text + len(expected)) not in rom.allocations or not matches_text(rom, text, expected):
            raise RomError('Poison Puppeteer description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Poison Puppeteer: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, len(BEFORE)) != BEFORE:
        raise RomError('Poison Puppeteer hook has already changed')
    _identities(project)
    _dependencies(rom)
    with rom.transaction('Reuse native poison success and confusion for Poison Puppeteer'):
        payload, description = entry(), encode_text(DESCRIPTION)
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        text = _allocate_best(rom, len(description), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(text, description)
        rom.write(HOOK, hook(at))
        rom.write_pointer(project.ability_addition.layout['descriptions'] + ABILITY * 4, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'ability': ABILITY, 'species': SPECIES, 'code': at, 'text': text,
            'runtime_bytes': len(payload), 'bytes': len(payload) + len(description)}
