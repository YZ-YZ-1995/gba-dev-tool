"""Reuse the existing Shed Shell switch exemption for Champions Run Away."""
import struct

from .ability_summary_text import matches_text
from .adapters import decode_text, encode_text
from .dragonize import _allocate_best
from .rocky_payload import _bl, _bl_target
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .thermal_exchange import veneer
from .recompressed_front267_recovery import TAIL, END

ABILITY = 50
HOOK = 0x1D4F32A
BEFORE = bytes.fromhex('8e2801d1')
DESCRIPTION = '必定能从野生战斗中逃走，也能不受束缚替换。'


def entry():
    words = [0xbc08, 0x46c0, 0xb40f, 0x288e, 0xd00b,
             0x4b09, 0x0060, 0x5a1b, 0x2b32, 0xd109,
             0x0020, 0x2101, 0x4b06, 0, 0, 0x2800, 0xd002,
             0xbc0f, 0x4b04, 0x4718, 0xbc0f, 0x4b04, 0x4718,
             0x4718]
    # The shared native ability check applies ability suppression before exempting the battler.
    words[13:15] = struct.unpack('<HH', _bl(26, 46))
    result = struct.pack('<24H4I', *words, 0x0203f000, 0x09d45abd,
                         0x09d4f32f, 0x09d4f333)
    return result


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+4] != BEFORE:
        raise RomError('Champions Run Away requires the verified switch path')
    rom.authorize(HOOK, HOOK+4, 'UE55 Shed Shell switch exemption')


def validate(project):
    rom = project.rom
    try:
        raw = rom.read(HOOK, 4)
        if raw == BEFORE:
            return []
        if (rom.read(0x1D4F2D8, HOOK-0x1D4F2D8) != rom.source[0x1D4F2D8:HOOK]
                or rom.read(HOOK+4, 0x1D4F3E4-HOOK-4) != rom.source[HOOK+4:0x1D4F3E4]):
            raise RomError('Native switch predicate changed outside its exemption hook')
        near = _bl_target(GBA_BASE + HOOK, raw) - GBA_BASE
        near_code = rom.read(near, 12)
        target = struct.unpack('<I', near_code[8:])[0] - GBA_BASE - 1
        payload = entry()
        expected = encode_text(DESCRIPTION)
        if ((near, near+12) not in rom.allocations or near_code != veneer(GBA_BASE + target)
                or (target, target+len(payload)) not in rom.allocations
                or rom.read(target, len(payload)) != payload):
            raise RomError('Run Away switch code differs from its allocations')
        names = project.ability_addition.layout['names']
        if decode_text(rom.read(names + 13*ABILITY, 13)) != '逃跑':
            raise RomError('Run Away ability ID differs')
        text = rom.pointer(project.ability_addition.layout['descriptions'] + 4*ABILITY)
        if ((text, text+len(expected)) not in rom.allocations
                or text != target+len(payload) or not matches_text(rom, text, expected)):
            raise RomError('Run Away description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Champions Run Away: {error}'}]


def install(project):
    rom = project.rom
    authorize(rom)
    if rom.read(HOOK, 4) != BEFORE:
        raise RomError('Run Away needs the untouched Shed Shell switch path')
    names = project.ability_addition.layout['names']
    if decode_text(rom.read(names + 13*ABILITY, 13)) != '逃跑':
        raise RomError('Run Away ability ID differs')
    with rom.transaction('Reuse Shed Shell switch exemption for Champions Run Away'):
        payload = entry()
        description = encode_text(DESCRIPTION)
        # shortcut: this installer requires the reviewed 267 sprite tail; extend the pool only after reviewing other pointer rules.
        target = _allocate_best(rom, len(payload)+len(description), TAIL, END)
        rom.release(target, target+len(payload)+len(description))
        rom.allocate(len(payload), 4, at=target)
        text = target + len(payload)
        rom.allocate(len(description), 4, at=text)
        near = _allocate_best(rom, 12, HOOK+4-(1<<22), HOOK+4+(1<<22))
        rom.write(target, payload)
        rom.write(near, veneer(GBA_BASE + target))
        rom.write(HOOK, _bl(GBA_BASE+HOOK, GBA_BASE+near))
        rom.write(text, description)
        rom.write_pointer(project.ability_addition.layout['descriptions']+4*ABILITY, text)
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return near, target, text
