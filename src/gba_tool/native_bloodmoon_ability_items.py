"""Keep the original ability-item refusal for single-ability Bloodmoon Ursaluna."""

import struct

from . import native_bloodmoon_ursaluna as form
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .wind_abilities import _assemble, _call


ENTRY, BASELINE = 0xC60D28, 0x09F00DD1
FIELD = ENTRY + 4
PARTY, CHOICE, RESULT = 0x020244EC, 0x020375E0, 0x020375F2
CONSUMERS = {
    0xF7F0D0: bytes.fromhex('8b7f010480210480060006009f41860902'),
    0x186419F: bytes.fromhex('23290dc608210d8002000601e1418609210d8001000601f0418609'),
}


def _program(tag):
    # The common script checks result 1 before it mutates the mon or removes the item.
    return _assemble([
        ('h', 0xB500), ('ldr', 0, CHOICE), ('h', 0x8800, 0x2805), ('b', 8, 'stock'),
        ('h', 0x2164, 0x4348), ('ldr', 1, PARTY), ('h', 0x1840), *_call(tag),
        ('h', 0x2800), ('b', 0, 'stock'), ('ldr', 1, RESULT), ('h', 0x2001, 0x8008, 0xBD00),
        ('label', 'stock'), *_call(BASELINE), ('h', 0xBD00), ('label', 'call'), ('h', 0x4718),
    ])


def authorize(rom):
    if rom.source[ENTRY:ENTRY + 8] != bytes.fromhex('00480047d10df009'):
        raise RomError('Bloodmoon ability items require the verified shared eligibility entry')
    if not rom._writable(FIELD, FIELD + 4):
        rom.authorize(FIELD, FIELD + 4, 'Refuse native ability items for single-ability Bloodmoon Ursaluna')


def _check(rom):
    if (rom.read(ENTRY, 4) != bytes.fromhex('00480047')
            or any(rom.read(at, len(data)) != data for at, data in CONSUMERS.items())):
        raise RomError('Native ability-item script differs from the reviewed common route')
    item_rows = rom.pointer(0x1C8)
    if any(rom.read(item_rows + 44 * item + 28, 4) != struct.pack('<I', 0x08F7F111)
           for item in (646, 741)):
        raise RomError('Ability Capsule or Ability Patch no longer uses the shared script')


def owner(rom):
    active = rom.pointer(FIELD)
    if GBA_BASE + active == BASELINE:
        return None
    _check(rom)
    tag = form.routes(rom).get('tag')
    if tag is None:
        raise RomError('Bloodmoon ability items need the saved form tag')
    at = active - 1
    code = _program(tag)
    if at % 4 or (at, at + len(code)) not in rom.allocations or rom.read(at, len(code)) != code:
        raise RomError('Bloodmoon ability-item owner differs')
    return at


def validate(project):
    try:
        owner(project.rom)
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    _check(rom)
    tag = form.routes(rom).get('tag')
    if tag is None or owner(rom) is not None:
        raise RomError('Bloodmoon ability items need a new saved form and the original eligibility route')
    code = _program(tag)
    with rom.transaction('Keep Ability Capsule and Patch when used on single-ability Bloodmoon Ursaluna'):
        at = _allocate_best(rom, len(code), 0, len(rom.data))
        rom.write(at, code)
        rom.write_pointer(FIELD, at + 1)
        if owner(rom) != at:
            raise RomError('Bloodmoon ability-item callback did not resolve')
    return {'items': [646, 741], 'runtime_bytes': len(code), 'owner': at}
