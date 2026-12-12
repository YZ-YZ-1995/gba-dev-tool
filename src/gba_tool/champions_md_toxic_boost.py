"""Route Toxic Boost to the native double-power branch under M-D rules."""

from .ability_addition import DESCRIPTION_REFERENCES, NAME_REFERENCES
from .adapters import decode_text, encode_text
from .rom import RomError, RomImage
from .rom_profiles import VERIFIED_SHA256


LABEL = 'Official rules: double Toxic Boost physical power'
ABILITY, HOOK, TEXT = 137, 0x1D5F1A4, 0x1D01CB5
BEFORE, AFTER = bytes.fromhex('7bd0'), bytes.fromhex('78d0')
DESCRIPTION = '中毒时，{换行}物理招式威力翻倍。'
OLD_TEXT = encode_text('处于中毒状态时，{换行}物攻提高50%')
NEW_TEXT = encode_text(DESCRIPTION, len(OLD_TEXT))
DEPENDENCIES = (
    (0x1D5F106, bytes.fromhex('892b3fd0bfe0')),
    (0x1D5F18A, bytes.fromhex('5822039951436c4b5b1848331b79da0901d11b0775d5059b002b')),
    (HOOK + 2, bytes.fromhex('71e0')),
    (0x1D5F298, bytes.fromhex('8024a40101e0c0246401')),
)


def _check(rom, branch, text):
    names = rom.pointer(NAME_REFERENCES[0])
    if (decode_text(rom.read(names + 13 * ABILITY, 13)) != '中毒激升'
            or any(rom.pointer(rom.pointer(at) + 4 * ABILITY) != TEXT for at in DESCRIPTION_REFERENCES)
            or rom.read(TEXT, len(text)) != text
            or rom.read(HOOK, len(branch)) != branch
            or any(rom.read(at, len(data)) != data for at, data in DEPENDENCIES)):
        raise RomError('Champions M-D Toxic Boost branch, ability or text differs')


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK + len(BEFORE)] != BEFORE
            or rom.source[TEXT:TEXT + len(OLD_TEXT)] != OLD_TEXT):
        raise RomError('Champions M-D Toxic Boost requires the verified UE55 base')
    for at, length in ((HOOK, len(BEFORE)), (TEXT, len(OLD_TEXT))):
        if not rom._writable(at, at + length):
            rom.authorize(at, at + length, LABEL)


def verify(image):
    _check(RomImage(image), AFTER, NEW_TEXT)
    return {'ability': ABILITY, 'branch': HOOK, 'description': TEXT, 'physical_power_multiplier': 2}


def install(project):
    rom = project.rom
    _check(rom, BEFORE, OLD_TEXT)
    authorize(rom)
    with rom.transaction(LABEL):
        rom.write(HOOK, AFTER)
        rom.write(TEXT, NEW_TEXT)
        _check(rom, AFTER, NEW_TEXT)
    return verify(rom.data)
