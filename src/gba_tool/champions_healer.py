"""Apply Champions Healer's 50% rate through its original end-turn handler."""

from .ability_addition import DESCRIPTION_REFERENCES, NAME_REFERENCES
from .adapters import decode_text, encode_text
from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


ABILITY = 131
HOOK = 0x1D46344
BEFORE, AFTER = bytes.fromhex('1d28'), bytes.fromhex('3128')
TEXT = 0x1D01BF8
TEXT_DIGIT = TEXT + 15
DESCRIPTION = '每回合结束时，有50%几率{换行}解除队友的异常状态'
OLD_TEXT = encode_text(DESCRIPTION.replace('50%', '30%'))
NEW_TEXT = encode_text(DESCRIPTION)
DEPENDENCIES = (
    (0x1D46134, 0x1D4613A),  # Healer's ability case.
    (0x1D4631C, HOOK),       # Living partner, status condition and native RNG.
    (HOOK+2, 0x1D46382),    # Native success branch and status update.
)


def authorize(rom):
    if (rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+2] != BEFORE
            or rom.source[TEXT:TEXT+len(OLD_TEXT)] != OLD_TEXT):
        raise RomError('Champions Healer requires the verified native ability and description')
    for start, end, label in ((HOOK, HOOK+2, 'Champions Healer threshold'),
                              (TEXT_DIGIT, TEXT_DIGIT+1, 'Champions Healer description digit')):
        if not rom._writable(start, end):
            rom.authorize(start, end, label)


def _require_description(rom, text):
    names = rom.pointer(NAME_REFERENCES[0])
    if (decode_text(rom.read(names+13*ABILITY, 13)) != '治愈之心'
            or any(rom.pointer(rom.pointer(at)+4*ABILITY) != TEXT for at in DESCRIPTION_REFERENCES)
            or rom.read(TEXT, len(text)) != text):
        raise RomError('Champions Healer ability or description differs')


def active(rom):
    code = rom.read(HOOK, 2)
    if code == BEFORE:
        if rom.read(TEXT, len(NEW_TEXT)) == NEW_TEXT:
            raise RomError('Champions Healer text requires the updated rate')
        return False
    if code != AFTER or any(rom.read(a, b-a) != rom.source[a:b] for a, b in DEPENDENCIES):
        raise RomError('Champions Healer end-turn handling differs')
    _require_description(rom, NEW_TEXT)
    return True


def validate(project):
    try:
        active(project.rom)
    except RomError as error:
        return [{'severity': 'error', 'message': str(error)}]
    return []


def install(project):
    rom = project.rom
    authorize(rom)
    if active(rom):
        raise RomError('Champions Healer is already installed')
    _require_description(rom, OLD_TEXT)
    # The Champions client text gives 50%. Comparing a 0–99 roll with
    # <= 49 retains the original random draw and all eligibility checks.
    with rom.transaction('Use the Champions Healer rate and update its description'):
        rom.write(HOOK, AFTER)
        rom.write(TEXT_DIGIT, NEW_TEXT[TEXT_DIGIT-TEXT:TEXT_DIGIT-TEXT+1])
        active(rom)
    return {'ability': ABILITY, 'chance_percent': 50, 'runtime_bytes': 0, 'changed_bytes': 2}
