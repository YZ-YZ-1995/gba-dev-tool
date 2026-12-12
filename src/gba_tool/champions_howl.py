"""Keep native Howl's two recipients and fix their ability checks."""
import hashlib
import struct

from . import good_as_gold
from .champions_move_balance import SOURCE, SOURCE_SHA256
from .dragonize import _allocate_best
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .wind_abilities import _assemble, _jump


MOVE, SOUNDPROOF = 336, 43
HOOK = 0x1D466A0
BEFORE = bytes.fromhex('2b2b01d001f052ff')
ROW = bytes.fromhex('020000002800100008110209')
CURRENT_MOVE, ATTACKER, LAST_ABILITY = 0x020241EA, 0x0202420B, 0x0203F008
DESCRIPTION = '提高自己和场上同伴的攻击。'
DEPENDENCIES = (
    (0x1D466A8, 0x1D466D2),  # Native sound membership and ability-block script.
    (0x1D59520, 0x1D595A8),  # Original Howl partner selection during MoveEnd.
    (0x1D59E30, 0x1D59E34),  # Howl's second native stat-script entry.
    (0x1D0601C, 0x1D0609E),  # Original self and target stat scripts.
)


def code():
    # Both checks only see the ability the donor engine already resolved for
    # this recipient. Suppression and native Soundproof messaging still apply.
    return _assemble([
        ('h', 0xB407), ('ldr', 0, LAST_ABILITY), ('h', 0x8803),
        ('ldr', 0, CURRENT_MOVE), ('h', 0x8800), ('ldr', 1, MOVE), ('h', 0x4288), ('b', 1, 'legacy'),
        ('ldr', 0, ATTACKER), ('h', 0x7801, 0x7842, 0x4291), ('b', 0, 'self'),
        # The existing Good as Gold wrapper treats target=SELF as exempt.
        # Howl retains that row and changes target for its second native pass.
        ('ldr', 0, good_as_gold.ABILITY), ('h', 0x4283), ('b', 0, 'blocked'), ('b', 14, 'legacy'),
        ('label', 'self'), ('h', 0x2B00 | SOUNDPROOF), ('b', 0, 'clear'),
        ('label', 'legacy'), ('h', 0x2B00 | SOUNDPROOF), ('b', 0, 'sound'),
        ('label', 'clear'), ('h', 0xBC07), *_jump(0x09D4854D),
        ('label', 'sound'), ('h', 0xBC07), *_jump(0x09D466A9),
        ('label', 'blocked'), ('h', 0xBC07), *_jump(0x09D466C3),
    ])


def hook(at):
    return bytes.fromhex('004b1847') + struct.pack('<I', GBA_BASE+at+1)


def _dependencies(project):
    rom = project.rom
    for start, end in DEPENDENCIES:
        if rom.read(start, end-start) != rom.source[start:end]:
            raise RomError(f'Howl native dependency differs at {start:#x}')
    if (rom.read(0x1D04550, 4) != bytes.fromhex('6960d009')
            or MOVE not in project.native_move_traits._read('sound')['members']):
        raise RomError('Howl requires its native self script and sound classification')
    if good_as_gold.validate(project):
        raise RomError('Howl requires the exact existing Good as Gold dispatch')


def authorize(rom):
    if rom.sha256 != VERIFIED_SHA256 or rom.source[HOOK:HOOK+8] != BEFORE:
        raise RomError('Howl requires the verified native Soundproof path')
    if not rom._writable(HOOK, HOOK+8):
        rom.authorize(HOOK, HOOK+8, 'Howl user and partner ability checks')


def validate(project):
    rom, adapter = project.rom, project.adapter
    if rom.read(HOOK, 8) == BEFORE:
        return []
    try:
        at = rom.pointer(HOOK+4)-1
        payload = code()
        if (at & 3 or (at, at+len(payload)) not in rom.allocations
                or rom.read(at, len(payload)) != payload or rom.read(HOOK, 8) != hook(at)):
            raise RomError('Howl complete allocated runtime or dispatch differs')
        _dependencies(project)
        row = adapter.get_record('moves', MOVE)
        if (row['name'] != '长嚎' or row['description'] != DESCRIPTION
                or rom.read(adapter.move_offset('stats')+12*MOVE, 12) != ROW):
            raise RomError('Howl move identity or description differs')
        return []
    except (RomError, ValueError, struct.error) as error:
        return [{'severity': 'error', 'message': f'Howl: {error}'}]


def install(project):
    rom, adapter = project.rom, project.adapter
    authorize(rom)
    _dependencies(project)
    if (hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA256
            or rom.read(HOOK, 8) != BEFORE
            or rom.read(adapter.move_offset('stats')+12*MOVE, 12) != ROW
            or adapter.get_record('moves', MOVE)['name'] != '长嚎'):
        raise RomError('Howl requires the pinned source and original move row')
    with rom.transaction('Fix native Howl ability checks for user and partner'):
        payload = code()
        at = _allocate_best(rom, len(payload), 0, len(rom.data))
        rom.write(at, payload)
        rom.write(HOOK, hook(at))
        adapter.update_record('moves', MOVE, {'description': DESCRIPTION})
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'move': MOVE, 'payload': at, 'bytes': len(payload), 'extra_ram': 0}
