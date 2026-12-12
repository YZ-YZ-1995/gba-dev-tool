"""Apply the Champions full-paralysis probability through the native RNG."""

import hashlib
from pathlib import Path

from .rom import RomError
from .rom_profiles import VERIFIED_SHA256


START = 0x1D5708A
HOOK = 0x1D5709E
END = 0x1D570AA
PREFIX = bytes.fromhex('5822039951438e4b5b184c331b785b0600d4b5e0')
BEFORE = bytes.fromhex('6420eef764f9182800d9afe0')
AFTER = bytes.fromhex('0820eef764f9002800d9afe0')
RULES = (Path(__file__).resolve().parents[2]
         / 'references/ue56-upstream/src/battle_move_resolution.c')
RULES_SHA256 = 'cc0a6af0c37621759fa633ab131e82c608ed032b52b1b5be25daa63dda1eb9de'


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[START:END] != PREFIX + BEFORE:
        raise RomError('Champions paralysis requires the verified native action check')
    rom.authorize(HOOK, HOOK + 2, 'Champions paralysis RNG divisor')
    rom.authorize(HOOK + 6, HOOK + 8, 'Champions paralysis RNG threshold')


def validate(project):
    raw = project.rom.read(START, END - START)
    if raw in (PREFIX + BEFORE, PREFIX + AFTER):
        return []
    return [{'severity': 'error', 'message': 'Champions paralysis action check differs'}]


def install(project):
    rom = project.rom
    authorize(rom)
    rules = RULES.read_bytes()
    if (hashlib.sha256(rules).hexdigest() != RULES_SHA256
            or b'RandomWeighted(RNG_PARALYSIS, (GetConfig(B_PARALYSIS_CHANCE) >= GEN_CHAMPIONS ? 7 : 3), 1)' not in rules
            or rom.read(START, END - START) != PREFIX + BEFORE):
        raise RomError('Champions paralysis rule or original action check differs')
    with rom.transaction('Use one out of eight full-paralysis rolls'):
        rom.write(HOOK, AFTER[:2])
        rom.write(HOOK + 6, AFTER[6:8])
        if validate(project):
            raise RomError('Champions paralysis readback differs')
    return {'blocked_rolls': 1, 'rolls': 8}
